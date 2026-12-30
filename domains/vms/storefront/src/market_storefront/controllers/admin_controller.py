"""The administrator's handlers of the storefront's identities, deals and capacity, and the
site's report of capacity it returned."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

import injected_time
from arkhai_vms_listings.reconciler import (
    ReconciliationScope,
    closed_available_listing_ids,
    stale_open_listing_ids,
)
from compute_delivery import site_reason
from compute_provisioning_client import RefusalError
from core_storefront import identity_lifecycle
from core_storefront.identity_authority import (
    IdentityAuthorityError,
    StorefrontIdentityAuthority,
)
from core_storefront.models.system_models import IdentityRetirementRequest, IdentityStatusResponse
from core_storefront.stage_log import stage_event
from fastapi import Depends, HTTPException, Query, Request
from market_authenticated_requests import body_as
from market_capacity_publication import (
    CapacityAdminRouteError,
    CapacityAdminRouteService,
    CapacityBindingError,
    PublicationBinding,
    SiteProjectionState,
    remote_site_clients,
)
from market_deal_lifecycle_contracts.models import EvidenceItem
from market_deal_servicing.evidence import EvidenceSession, in_transaction
from market_identity import Identity, RotationRequest, canonical_json
from market_resource_pools_contracts.backing import (
    CapacityNotAdmittedError,
    admitted_backing,
)
from market_storefront_kit import LifecycleRouteError, StorefrontLifecycleRouteService

import market_storefront.container as _container
from market_storefront import lifecycle as _lifecycle
from market_storefront.admission import admitted_request, site_peer_principals
from market_storefront.generated import models as generated
from market_storefront.models.capacity_admin_models import (
    CapacityReleasedEventRequest,
    FulfillmentEventResponse,
    InterruptDealRequest,
    InterruptDealResponse,
    ReleaseReservationsResponse,
    ReserveCapacityRequest,
    ReserveCapacityResponse,
)
from market_storefront.services.capacity_client import (
    site_capacity_buckets,
    site_pool_projection,
)
from market_storefront.services.shape_feasibility import vm_shape_feasibility

logger = logging.getLogger(__name__)
# Site-ledger reservation states that still hold capacity.
_INTERRUPTIBLE_HELD_STATES = frozenset({"reserved", "leased", "releasing"})

#: The evidence ID prefix of a splitter interruption's record, its operation key
#: after it.
_SPLITTER_INTERRUPT = "splitter-interrupt:"


#: Fields `ReserveCapacityResponse` cannot be built without.
#:
#: Deliberately not `resource_id`: `kit/site`'s reserve route strips physical
#: identity from every reservation response, so requiring it asked the site
#: authority for something it is designed never to return.
_REQUIRED_RESERVATION_FIELDS = ("capacity_reservation_id",)


def require_reservation_fields(
    reserved: Mapping[str, Any], *, site_id: str
) -> None:
    """Refuse a reservation payload this response cannot be built from.

    A `502`, not a `500`: the site authority returned something this storefront
    cannot use, which is a bad gateway rather than this service faulting. The
    payload's keys are reported because the useful question is what the
    authority *did* send -- a fungible pool reservation legitimately has no
    resource of its own to name, and whether it should carry one is a contract
    question this error surfaces instead of hiding.
    """
    missing = [f for f in _REQUIRED_RESERVATION_FIELDS if f not in reserved]
    if not missing:
        return
    raise HTTPException(
        status_code=502,
        detail=(
            f"site {site_id!r} returned a reservation without "
            f"{', '.join(missing)}; payload carried {sorted(reserved)}. This "
            "response requires those fields, so either the authority omitted "
            "them or the two disagree on the reservation shape."
        ),
    )


class AdminController:
    """What the administrator's operations on deals and capacity act through, each
    collaborator read from the container per request."""

    def __init__(
        self,
        db=Depends(lambda: _container.resolved_sqlite_client),  # noqa: B008
        capacity_runtime=Depends(  # noqa: B008
            lambda: _container.resolved_capacity_runtime
        ),
        site_projections=Depends(  # noqa: B008
            lambda: _container.resolved_site_projections
        ),
    ) -> None:
        self._db = db
        self._capacity_runtime = capacity_runtime
        self._site_projections = site_projections

    async def interrupt_deal(
        self,
        escrow_uid: str,
        body: InterruptDealRequest,
        actor: Identity,
    ) -> InterruptDealResponse:
        """Interrupt a hosted negotiation or a splitter-backed escrow.

        Hosted callers select preemption or failure explicitly. Preemption
        requires the accepted right; failure ends delivery and files a case.
        Splitter-backed escrows retain their separate on-chain declaration.
        """
        thread = await self._db.load_negotiation_thread_row(negotiation_id=escrow_uid)
        if thread is not None and thread.get("agreement_bytes") is not None:
            lifecycle = getattr(_container.resolved_settlement_composition, "lifecycle", None)
            if lifecycle is not None:
                agreement, _ = lifecycle.accepted(escrow_uid)
                if agreement["settlement"]["settlement"]["schema"] == "arkhai.payments.v1":
                    if body.interrupted_at_utc is not None or body.seller_amount is not None or body.refund_amount is not None:
                        raise HTTPException(status_code=400, detail="Hosted interruption accepts no at or payout amounts")
                    try:
                        result = await lifecycle.interrupt(
                            escrow_uid, actor=actor, operation_key=body.operation_key,
                            reason=body.reason, interruption_kind=body.interruption_kind, dry_run=body.dry_run,
                        )
                    except (KeyError, ValueError) as exc:
                        raise HTTPException(status_code=409, detail=str(exc)) from exc
                    return InterruptDealResponse(
                        escrow_uid=escrow_uid, listing_id=agreement["listing_id"],
                        status="dry_run" if body.dry_run else result.outcome.status,
                        interrupted_at_utc=self._interrupt_time(None),
                        settlement_action=result.settlement_action,
                        lifecycle_outcome=result.outcome.model_dump(mode="json"),
                        delivery=result.delivery.model_dump(mode="json"),
                    )
        escrow = await self._db.load_escrow(escrow_uid=escrow_uid)
        if escrow is None:
            raise HTTPException(
                status_code=404,
                detail=f"Unknown escrow {escrow_uid!r}",
            )
        # A splitter interruption is recognised by its operation key, as a
        # hosted one is: an applied one is answered from its record before
        # anything that governs only a new interruption, so a repeat after a
        # later write truncates nothing again.
        request_facts = {
            "escrow_uid": escrow_uid,
            "administrator": actor.model_dump(mode="json"),
            **body.model_dump(mode="json", exclude={"dry_run", "operation_key"}),
        }
        interrupt_key = body.operation_key or hashlib.sha256(canonical_json(request_facts)).hexdigest()
        negotiation_id = str(escrow["negotiation_id"])
        if not body.dry_run:
            recorded = await self._recorded_interrupt(negotiation_id, interrupt_key)
            if recorded is not None:
                if recorded["request"] != request_facts:
                    raise HTTPException(
                        status_code=409, detail="interruption operation key changes content"
                    )
                return InterruptDealResponse.model_validate(recorded["answer"])
        listing_id = await self._db.get_listing_id_by_escrow_uid(escrow_uid=escrow_uid)
        if not listing_id:
            raise HTTPException(
                status_code=404,
                detail=f"No listing found for escrow {escrow_uid!r}",
            )
        listing = await self._db.load_listing(listing_id=listing_id)
        if listing is None:
            raise HTTPException(
                status_code=404,
                detail=f"Listing {listing_id!r} not found",
            )
        thread = await self._db.load_negotiation_thread_row(
            negotiation_id=escrow["negotiation_id"]
        )
        if not self._deal_is_interruptible(thread=thread):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Deal is not marked interruptible/splitter-backed; "
                    "refusing spot interruption."
                ),
            )

        interrupted_at = self._interrupt_time(body.interrupted_at_utc)
        reservation = await self._find_live_reservation_for_escrow(escrow_uid)
        if reservation is None:
            raise HTTPException(
                status_code=404,
                detail=f"No live reservation found for escrow {escrow_uid!r}",
            )
        capacity_reservation_id = str(reservation["capacity_reservation_id"])

        truncated: dict[str, Any] | None = None
        if not body.dry_run:
            from market_storefront.services.capacity_client import (
                capacity_binding_for_listing,
            )

            binding = await capacity_binding_for_listing(self._db, listing_id)
            truncated = await self._runtime().truncate_lease(
                binding,
                capacity_reservation_id=capacity_reservation_id,
                lease_end_utc=interrupted_at,
            )
            if truncated is None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Reservation {capacity_reservation_id!r} is no longer held "
                        "and could not be interrupted"
                    ),
                )
            await self._db.update_escrow(
                escrow_uid=escrow_uid,
                reason=body.reason or "interruptible_preemption",
            )
            stage_event(
                "admin",
                "deal_interrupted",
                escrow_uid=escrow_uid,
                listing_id=listing_id,
                capacity_reservation_id=capacity_reservation_id,
                interrupted_at_utc=interrupted_at,
                reason=body.reason,
                seller_amount=body.seller_amount,
                refund_amount=body.refund_amount,
                settlement_action="splitter_declaration_pending",
            )

        answer = InterruptDealResponse(
            escrow_uid=escrow_uid,
            status="dry_run" if body.dry_run else "interrupted",
            capacity_reservation_id=capacity_reservation_id,
            listing_id=listing_id,
            interrupted_at_utc=interrupted_at,
            lease_truncated=not body.dry_run,
            settlement_action="splitter_declaration_pending",
            seller_amount=body.seller_amount,
            refund_amount=body.refund_amount,
            reservation=truncated or reservation,
        )
        if not body.dry_run:
            await self._record_interrupt(
                negotiation_id,
                interrupt_key,
                {"request": request_facts, "answer": answer.model_dump(mode="json")},
            )
        return answer

    async def _recorded_interrupt(self, negotiation_id: str, key: str) -> dict[str, Any] | None:
        """The splitter interruption recorded under ``key``, its request and answer."""

        def read(conn):  # type: ignore[no-untyped-def]
            items = EvidenceSession(conn).read(negotiation_id).items
            return next(
                (item for item in items if item.evidence_id == _SPLITTER_INTERRUPT + key), None
            )

        item = await in_transaction(self._db.db_path, read)
        return None if item is None else json.loads(item.body)

    async def _record_interrupt(self, negotiation_id: str, key: str, record: dict[str, Any]) -> None:
        item = EvidenceItem(
            evidence_id=_SPLITTER_INTERRUPT + key,
            kind="administrator_interrupt",
            classification="seller_assertion",
            recorded_at=injected_time.now(),
            body=base64.b64encode(canonical_json(record)),
        )
        await in_transaction(
            self._db.db_path, lambda conn: EvidenceSession(conn).put(negotiation_id, item)
        )

    @staticmethod
    def _json_object(value: Any) -> dict[str, Any]:
        if isinstance(value, dict):
            return value
        if isinstance(value, str) and value.strip():
            try:
                parsed = json.loads(value)
            except (json.JSONDecodeError, TypeError):
                return {}
            return parsed if isinstance(parsed, dict) else {}
        return {}

    @staticmethod
    def _interrupt_time(value: str | None) -> str:
        if not value:
            dt = injected_time.now_datetime()
        else:
            raw = value.strip()
            if raw.endswith("Z"):
                raw = raw[:-1] + "+00:00"
            try:
                dt = datetime.fromisoformat(raw)
            except ValueError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "interrupted_at_utc must be an ISO-8601 UTC timestamp "
                        "or omitted"
                    ),
                ) from exc
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            else:
                dt = dt.astimezone(timezone.utc)
        return dt.strftime("%Y-%m-%d %H:%M:%S")

    def _deal_is_interruptible(self, *, thread: dict[str, Any] | None) -> bool:
        """Whether the deal's committed plan made it interruptible.

        Acceptance records the interruptible term when the escrow it accepted
        is splitter-gated, so the deal's terms decide, never the listing as it
        now stands or the chain address configuration as it is now.
        """
        plan = self._json_object((thread or {}).get("settlement_plan"))
        service_terms = plan.get("service_terms")
        return isinstance(service_terms, dict) and isinstance(
            service_terms.get("interruptible"), dict
        )

    async def _find_live_reservation_for_escrow(
        self,
        escrow_uid: str,
    ) -> dict[str, Any] | None:

        capacity = self._capacity()
        for client in remote_site_clients(capacity).values():
            try:
                rows = await client.list_reservations(escrow_uid=escrow_uid)
            except Exception as exc:
                logger.warning(
                    "[ADMIN] Could not list reservations for escrow %s: %s",
                    escrow_uid,
                    exc,
                )
                continue
            held = [
                row for row in rows if row.get("state") in _INTERRUPTIBLE_HELD_STATES
            ]
            if held:
                return held[0]
        return None

    def _runtime(self) -> Any:
        if self._capacity_runtime is None:
            raise RuntimeError("capacity runtime is unavailable")
        return self._capacity_runtime

    def _projections(self) -> SiteProjectionState:
        if self._site_projections is None:
            raise RuntimeError("site projection state is unavailable")
        return self._site_projections

    async def _reservation_binding(
        self,
        *,
        site_id: str,
        capacity_reservation_id: str,
    ) -> PublicationBinding:
        """Resolve one reservation's binding through its supplied authority and
        durable listing."""
        from market_storefront.services.capacity_client import (
            capacity_binding_for_listing,
        )

        try:
            reservation = await self._runtime().site_client(site_id).get_reservation(
                capacity_reservation_id
            )
        except RefusalError as exc:
            if exc.unverified is not None or exc.status != 404:
                raise
            reservation = None
        deal_ref = (reservation or {}).get("deal_ref") or {}
        listing_id = deal_ref.get("listing_id")
        if isinstance(listing_id, str) and listing_id.strip():
            binding = await capacity_binding_for_listing(self._db, listing_id)
            if binding.site_id != site_id:
                raise CapacityBindingError(
                    "reservation authority disagrees with the durable listing binding"
                )
            return binding
        # A reservation with no listing exists only because the site admitted
        # it, so its binding takes the backing an admitted reservation implies.
        source_id = str((reservation or {}).get("settlement_resource_id") or capacity_reservation_id)
        return PublicationBinding(site_id, "vm", source_id, admitted_backing())

    async def _apply_fulfillment_event(
        self,
        *,
        capacity_reservation_id: str,
        site_id: str,
        provider_resource_id: str | None = None,
    ) -> FulfillmentEventResponse:
        """Apply a capacity release: release the reservation against its exact
        site and reservation identity, then reopen the listings its release
        made available."""
        result: dict[str, Any] = {"resource_id": provider_resource_id}
        try:
            binding = await self._reservation_binding(
                site_id=site_id,
                capacity_reservation_id=capacity_reservation_id,
            )
            released = await self._runtime().release(
                binding, capacity_reservation_id=capacity_reservation_id
            )
            if released is not None:
                result = {
                    **released,
                    "resource_id": released.get("settlement_resource_id"),
                    "gpu_count": released.get("allocated_gpu_count"),
                }
        except CapacityNotAdmittedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CapacityBindingError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Could not reach site {site_id!r} for reservation "
                f"{capacity_reservation_id!r}: {site_reason(exc)}",
            ) from exc
        reopened_listing_ids = await self._reopen_available_compute_listings(site_id)
        stage_event(
            "fulfillment",
            "capacity_released",
            capacity_reservation_id=capacity_reservation_id,
            resource_id=result.get("resource_id"),
            gpu_count=result.get("gpu_count"),
            closed_listing_ids=[],
            reopened_listing_ids=reopened_listing_ids,
        )
        return FulfillmentEventResponse(
            capacity_reservation_id=capacity_reservation_id,
            state="released",
            resource_id=result.get("resource_id"),
            gpu_count=result.get("gpu_count"),
            resource_state=result.get("state"),
            closed_listing_ids=[],
            reopened_listing_ids=reopened_listing_ids,
        )

    def _capacity(self) -> Any:
        return self._runtime().client()

    async def _member_availability(self) -> dict | None:
        """Aggregated site availability, or None when unobtainable.

        None makes the close path a no-op and the reopen path skip — a
        transient authority outage must not close (or worse, reopen)
        everything on ignorance.
        """
        try:
            return await self._runtime().availability()
        except Exception as exc:
            logger.warning(
                "[ADMIN] Could not snapshot site-authority capacity: %s",
                exc,
            )
            return None

    async def _close_oversized_compute_listings(self, changed_site: str) -> list[str]:
        """Close the listings availability bounds that ``changed_site``'s change made stale.

        The site's cached projection predates the change this operation just made,
        so it is refreshed first; reconciling against it unrefreshed would report
        nothing now and let a later operation report these closes as its own.
        """
        if not self._runtime().site_ids:
            return []
        availability = await self._member_availability()
        if availability is None:
            return []
        site_projections = self._projections()
        await site_projections.refresh_site(changed_site)
        projection = site_pool_projection(site_projections)
        closed_listing_ids = stale_open_listing_ids(
            self._db.db_path,
            configured_sites=self._runtime().site_ids,
            member_availability=availability,
            # The same source publication derives from, so reconciliation here
            # cannot close a listing publication would keep.
            site_pool_projection=projection,
            site_capacity_buckets=site_capacity_buckets(site_projections),
            scope=ReconciliationScope.AVAILABILITY,
            shape_feasible=vm_shape_feasibility(),
            admissibility_default=_container.resolved_admissibility_default,
        )
        for listing_id in closed_listing_ids:
            await self._db.update_listing(
                listing_id=listing_id,
                status="closed",
                closed_by="reconciliation",
            )
        return closed_listing_ids

    async def _reopen_available_compute_listings(self, changed_site: str) -> list[str]:
        """Reopen the listings availability bounds that ``changed_site``'s change
        made available again, after refreshing that site's cached projection."""
        if not self._runtime().site_ids:
            return []
        availability = await self._member_availability()
        if availability is None:
            return []
        site_projections = self._projections()
        await site_projections.refresh_site(changed_site)
        projection = site_pool_projection(site_projections)
        reopened_listing_ids = closed_available_listing_ids(
            self._db.db_path,
            member_availability=availability,
            site_pool_projection=projection,
            site_capacity_buckets=site_capacity_buckets(site_projections),
            shape_feasible=vm_shape_feasibility(),
            configured_sites=self._runtime().site_ids,
            admissibility_default=_container.resolved_admissibility_default,
        )
        for listing_id in reopened_listing_ids:
            await self._db.update_listing(
                listing_id=listing_id, status="open", reopened_by="reconciliation"
            )
        return reopened_listing_ids

    async def capacity_released(
        self,
        body: CapacityReleasedEventRequest,
        reporter: Identity,
    ) -> FulfillmentEventResponse:
        # Any configured site's peer is admitted; only the releasing site's
        # own peer may report its capacity returned.
        if reporter not in site_peer_principals((body.site_id,)):
            raise HTTPException(
                status_code=403, detail="caller is not the releasing site's service peer"
            )
        try:
            recorded = await CapacityAdminRouteService(
                reserve=None, released=self._record_capacity_released
            ).capacity_released(body.model_dump(mode="python"))
        except CapacityAdminRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return FulfillmentEventResponse(**recorded)

    async def _record_capacity_released(self, event) -> dict:
        """Apply a site's capacity-released callback to this storefront's state."""
        applied = await self._apply_fulfillment_event(
            capacity_reservation_id=event["capacity_reservation_id"],
            site_id=event["site_id"],
            provider_resource_id=event.get("resource_id"),
        )
        composition = _container.resolved_settlement_composition
        lifecycle = getattr(composition, "lifecycle", None)
        if lifecycle is not None:
            await asyncio.to_thread(lifecycle.capacity_released, event["capacity_reservation_id"], event["site_id"])
        return applied.model_dump(mode="python")

    async def _open_bound_vm_listing_ids(self) -> set[str]:
        """Snapshot open listings with canonical durable VM bindings."""
        listing_ids: set[str] = set()
        rows = await self._db.list_listings(status="open", limit=10_000)
        for row in rows:
            listing_id = str(row["listing_id"])
            binding = await self._db.load_listing_binding(listing_id=listing_id)
            if binding is not None and binding.binding.offering_mode == "vm":
                listing_ids.add(listing_id)
        return listing_ids

    async def _closed_since_snapshot(self, listing_ids: set[str]) -> set[str]:
        closed: set[str] = set()
        for listing_id in listing_ids:
            row = await self._db.load_listing(listing_id=listing_id)
            if row and row.get("status") == "closed":
                closed.add(listing_id)
        return closed

    async def reserve_capacity(
        self,
        body: ReserveCapacityRequest,
        *,
        placement_key: str,
    ) -> ReserveCapacityResponse:
        """Force-reserve compute capacity using the reservation model, under
        ``placement_key``.

        This is an operator/test hook for manual holds and recovery
        workflows. The hold lands in the site authority's ledger like
        every other reservation, so partial GPU capacity accounting and
        derived-listing reconciliation stay consistent across consumers.
        """
        from market_storefront.services.capacity_client import (
            capacity_binding_for_listing,
        )

        async def reserve(listing_id, claim, deal_ref, placement_key):
            open_listing_ids = await self._open_bound_vm_listing_ids()
            try:
                binding = await capacity_binding_for_listing(self._db, listing_id)
            except RuntimeError as exc:
                raise CapacityBindingError(str(exc)) from exc
            claim = {**claim, "offering_mode": binding.offering_mode}
            try:
                reserved = await self._runtime().reserve(
                    binding,
                    placement_key=placement_key,
                    claim=claim,
                    deal_ref=deal_ref,
                )
            except CapacityNotAdmittedError:
                raise
            except CapacityBindingError as exc:
                raise CapacityBindingError(
                    f"Listing {listing_id!r} is mapped to site "
                    f"{binding.site_id!r}, which is not currently configured"
                ) from exc
            except Exception as exc:
                raise ConnectionError(
                    f"site {binding.site_id!r}: {site_reason(exc)}"
                ) from exc
            if not reserved:
                return None
            closed_listing_ids = await self._close_oversized_compute_listings(
                binding.site_id
            )
            # The capacity-delta subscriber can race this inline
            # reconciliation. Include listings that were open when reservation
            # began but that the subscriber closed first, so the response
            # reports the full effect of this reservation rather than only the
            # inline worker's share.
            closed_listing_ids = sorted(
                set(closed_listing_ids)
                | await self._closed_since_snapshot(open_listing_ids)
            )
            stage_event(
                "portfolio",
                "capacity_reserved_by_admin",
                capacity_reservation_id=reserved.get("capacity_reservation_id"),
                pool_id=reserved.get("pool_id"),
                member_id=reserved.get("member_id"),
                gpu_count=reserved.get("allocated_gpu_count"),
                resource_state=reserved.get("state"),
                listing_id=listing_id,
                escrow_uid=deal_ref.get("escrow_uid"),
                closed_listing_ids=closed_listing_ids,
            )
            # Pools are the aggregator's concept, not the ledger's. The
            # reservation payload carries neither a `pool_id` nor pool-bearing
            # resource attributes -- the capacity boundary reports the hold and
            # withholds the topology the storefront published from -- so read
            # the membership from the durable listing binding, which is where
            # this storefront recorded it at publication time.
            durable = await self._db.load_listing_binding(listing_id=listing_id)
            pool_id = (
                reserved.get("pool_id")
                or (reserved.get("attributes") or {}).get("pool_id")
                or (durable.pool_id if durable is not None else None)
            )
            require_reservation_fields(reserved, site_id=binding.site_id)
            # A reservation of a shape stating no GPUs allocates none, so it
            # reports no GPU count rather than a count nothing reserved.
            allocated_gpu_count = reserved.get("allocated_gpu_count")
            return {
                "capacity_reservation_id": str(reserved["capacity_reservation_id"]),
                "pool_id": str(pool_id) if pool_id else None,
                "member_id": (
                    str(reserved["member_id"]) if reserved.get("member_id") else None
                ),
                "gpu_count": int(allocated_gpu_count) if allocated_gpu_count else None,
                "resource_state": reserved.get("state") or "available",
                "closed_listing_ids": closed_listing_ids,
            }

        try:
            result = await CapacityAdminRouteService(
                reserve=reserve, released=self._record_capacity_released
            ).reserve(body.model_dump(mode="python"), placement_key=placement_key)
        except CapacityAdminRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return ReserveCapacityResponse(**result)

    async def release_reservations(self) -> ReleaseReservationsResponse:
        """Release every held reservation at every configured site.

        Releases each ``reserved``, ``provisioning``, ``leased``, or
        ``releasing`` reservation in each site's ledger. Repeating the call
        releases nothing new.

        This is fleet-wide cleanup: end-to-end teardown between runs against
        one stack, or operator recovery when every workload behind a site's
        holds is known to be gone. A single reservation is released by the
        provisioning service's ``capacity_released`` event instead.
        """
        released = await self._release_site_ledger_holds()

        if released:
            logger.info(
                "[ADMIN] Released %d site reservation(s): %s",
                len(released),
                released,
            )
        return ReleaseReservationsResponse(
            released_count=len(released),
            resource_ids=released,
        )

    async def _release_site_ledger_holds(self) -> list[str]:

        released: list[str] = []
        try:
            sites = remote_site_clients(self._capacity())
            for site_name, client in sites.items():
                for state in ("reserved", "leased", "releasing"):
                    for reservation in await client.list_reservations(state=state):
                        done = await client.release(
                            capacity_reservation_id=reservation.get(
                                "capacity_reservation_id"
                            ),
                        )
                        if done:
                            released.append(
                                f"ledger:{site_name}:"
                                f"{reservation.get('capacity_reservation_id')}",
                            )
        except Exception as exc:
            logger.warning(
                "[ADMIN] Could not release site-ledger holds: %s",
                exc,
            )
        return released


def _changing_identity_authority() -> StorefrontIdentityAuthority:
    """The identity authority a rotation or retirement commits through.

    It is the service-peer trust's, so a change to a site's peer reaches the principals
    that site's responses and callbacks are verified against as soon as it commits.
    """
    trust = _container.resolved_service_peer_trust
    if trust is None:
        raise HTTPException(status_code=503, detail="service-peer trust is not composed")
    return trust.identity_authority()


async def rotate_identity(body: generated.RotationRequest, request: Request) -> IdentityStatusResponse:
    rotation = body_as(RotationRequest, body)
    try:
        return await asyncio.to_thread(
            identity_lifecycle.rotate_identity,
            _changing_identity_authority(),
            request=rotation,
            operator=admitted_request(request).request.principal,
            now=injected_time.now(),
        )
    except IdentityAuthorityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


async def retire_identity(body: generated.IdentityRetirement, request: Request) -> IdentityStatusResponse:
    retirement = body_as(IdentityRetirementRequest, body)
    try:
        return await asyncio.to_thread(
            identity_lifecycle.retire_rotated_identity,
            _changing_identity_authority(),
            request=retirement,
            operator=admitted_request(request).request.principal,
            now=injected_time.now(),
        )
    except IdentityAuthorityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


async def get_identity_status(
    authority: str = Query(min_length=1, max_length=256),
    subject: str = Query(min_length=1, max_length=256),
) -> IdentityStatusResponse:
    try:
        return await asyncio.to_thread(
            identity_lifecycle.inspect_identity,
            StorefrontIdentityAuthority(_container.resolved_sqlite_client.db_path),
            authority=authority,
            subject=subject,
            now=injected_time.now(),
        )
    except IdentityAuthorityError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


async def interrupt_deal(
    escrow_uid: str,
    body: generated.DealInterruption,
    request: Request,
    administration: AdminController = Depends(AdminController),  # noqa: B008
) -> InterruptDealResponse:
    return await administration.interrupt_deal(
        escrow_uid,
        body_as(InterruptDealRequest, body),
        actor=admitted_request(request).request.principal,
    )


async def refresh_site_projections() -> dict[str, Any]:
    """Run the projection poller's cycle now and report what each site holds.

    A caller that has just declared capacity at the site authority, or holds the lifecycle
    loops paused, cannot wait for the poller's timer, so its cycle runs through the loop
    controller, held or not: a timer cycle already polling finishes first and this one polls
    after it, and the answer reflects a change the caller made before asking. A site that
    cannot be reached keeps its last generation as ``stale``.

    A site reporting ``not_loaded``, ``unavailable`` or ``invalid`` has not confirmed its
    projection, which must not be read as an authoritative empty one.
    """
    try:
        cycle = await StorefrontLifecycleRouteService(_lifecycle.controller()).run_cycle("site-projections")
    except LifecycleRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    summary = cycle["sites"]
    logger.info(
        "[ADMIN] Site projections polled on demand: %s",
        {
            site: {family: view.get("state") for family, view in families.items()}
            for site, families in summary.items()
        },
    )
    return {"sites": summary}


async def report_capacity_released(
    body: generated.CapacityReleased,
    request: Request,
    administration: AdminController = Depends(AdminController),  # noqa: B008
) -> FulfillmentEventResponse:
    return await administration.capacity_released(
        body_as(CapacityReleasedEventRequest, body),
        reporter=admitted_request(request).request.principal,
    )


async def reserve_capacity(
    body: generated.CapacityHold,
    request: Request,
    administration: AdminController = Depends(AdminController),  # noqa: B008
) -> ReserveCapacityResponse:
    # The hold is this administrator request's own placement, so a repeat of the request is
    # answered with the hold it made.
    return await administration.reserve_capacity(
        body_as(ReserveCapacityRequest, body),
        placement_key=f"admin:{admitted_request(request).record.request_id}",
    )


async def release_reservations(
    administration: AdminController = Depends(AdminController),  # noqa: B008
) -> ReleaseReservationsResponse:
    return await administration.release_reservations()
