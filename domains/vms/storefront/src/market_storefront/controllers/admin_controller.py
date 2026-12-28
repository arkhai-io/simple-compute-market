"""Admin controller — global pause/resume, status, and resource maintenance.

Each route admits its request through the storefront's admission core under its
own declaration, taken as one of the route's parameters; the capacity-released
callback admits the site's service peer, every other route an administrator.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
from collections.abc import Mapping
from urllib.parse import parse_qsl
from datetime import datetime, timezone
from typing import Any

import injected_time
from arkhai_vms_listings.reconciler import (
    ReconciliationScope,
    closed_available_listing_ids,
    stale_open_listing_ids,
)
from core_storefront.admission import ADMIN_TIME_OPERATION
from core_storefront.identity_authority import (
    IdentityAuthorityError,
    StorefrontIdentityAuthority,
)
from core_storefront.identity_lifecycle import (
    identity_subject_resource,
    inspect_identity,
    retire_rotated_identity,
    rotate_identity,
)
from core_storefront.models.system_models import (
    AdminPauseResponse,
    IdentityRetirementRequest,
    IdentityStatusResponse,
)
from core_storefront.stage_log import stage_event
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi_utils.cbv import cbv
from market_authenticated_requests import (
    Admitted,
    BoundRequest,
    ResourceUnbound,
    RouteBinding,
)
from market_contact_exchange import DELETE_INTRODUCTION_PAYLOADS_OPERATION, ObligationRef
from market_contact_exchange_storefront import INTRODUCTION_ROUTES
from market_deal_lifecycle_contracts.models import EvidenceItem
from market_deal_servicing.evidence import EvidenceSession, in_transaction
from market_identity import ExactRetry, RotationRequest, canonical_json

import market_storefront.container as _container
from market_storefront.services.capacity_client import (
    site_capacity_buckets,
    site_pool_projection,
)
from market_storefront.services.publication_loop import (
    derive_publication_approvals,
    wake_publication_loop,
)
from market_storefront.services.publication_service import (
    listing_state,
    reopen_outside_cycle,
)
from market_storefront.services.shape_feasibility import vm_shape_feasibility
from market_storefront.utils.config import publication_approval_mode
from market_storefront.admission import (
    administrator_subject,
    ADMIN_ROLE,
    SERVICE_ROLE,
    admission,
    body_resource,
    contract_admission,
    path_resource,
    site_peer_principals,
)
from market_storefront.models.capacity_admin_models import (
    CapacityReleasedEventRequest,
    FulfillmentEventResponse,
    InterruptDealRequest,
    InterruptDealResponse,
    ReleaseReservationsResponse,
    ReserveCapacityRequest,
    ReserveCapacityResponse,
)
from market_storefront import lifecycle as _lifecycle
from market_storefront import lifecycle_steps as _lifecycle_steps  # noqa: F401 - registers the steps
from market_storefront_kit import (
    LifecycleRouteError,
    StorefrontLifecycleRouteService,
    StorefrontTimeRouteService,
    TimeRouteError,
    TradingPauseRouteService,
    time_refusal_body,
)
from market_pool_overrides import (
    POOL_OVERRIDES_PATH,
    PoolOverrideContractError,
    PoolOverrideDeleteResponse,
    PoolOverrideListResponse,
    PoolOverrideRecord,
    PoolOverrideResponse,
    PoolOverrideRouteError,
    PoolOverrideRouteService,
    PoolOverrideWriteResponse,
    pool_override_contract,
)
from market_capacity_publication import (
    CapacityAdminRouteError,
    CapacityAdminRouteService,
    CapacityBindingError,
    PublicationApprovalRouteError,
    PublicationApprovalRouteService,
    PublicationBinding,
    SiteProjectionState,
    SQLitePublicationApprovalStore,
    remote_site_clients,
)
from market_capacity_publication.approval_contract import (
    PUBLICATION_APPROVALS_PATH,
    ApprovalListResponse,
    ApproveRequest,
    ApproveResponse,
    PublicationApprovalContractError,
    publication_approval_contract,
)
from market_resource_pools_contracts.backing import (
    CapacityNotAdmittedError,
    admitted_backing,
)

logger = logging.getLogger(__name__)

# Site-ledger reservation states that still hold capacity.
_INTERRUPTIBLE_HELD_STATES = frozenset({"reserved", "leased", "releasing"})

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

# Unprefixed: its routes are declared at the pool-override kit's
# `POOL_OVERRIDES_PATH`, the path the kit's client signs and the storefront's
# `contract_admission` binds through `pool_override_contract`, so the three name
# one path by construction.
pool_overrides_router = APIRouter(tags=["admin"])

# Unprefixed for the same reason, at the capacity-publication kit's
# `PUBLICATION_APPROVALS_PATH`.
publication_approvals_router = APIRouter(tags=["admin"])

# The time-setting route, a router of its own because the application mounts it
# only while the process's source is injected; the admission core admits it as
# `admin_time` without its freshness bounds there.
time_router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


def _admin(operation: str, exact_retry: ExactRetry, resource=None):  # type: ignore[no-untyped-def]
    return admission(operation, roles=(ADMIN_ROLE,), exact_retry=exact_retry, resource=resource)


def _identity_subject(carrier: str | None):  # type: ignore[no-untyped-def]
    """The identity subject an identity change names in its body, ``intent`` or
    the body itself, as the resource of its operation."""

    def resource(path_params: dict[str, str], body: bytes) -> str:
        try:
            value = json.loads(body) if body else None
            if carrier is not None and isinstance(value, dict):
                value = value.get(carrier)
            if not isinstance(value, dict):
                raise ValueError("identity lifecycle subject is missing")
            return identity_subject_resource(value.get("authority"), value.get("subject"))
        except (TypeError, ValueError) as exc:
            raise ResourceUnbound(str(exc)) from exc

    return resource


def _pool_override_binding(request: BoundRequest) -> RouteBinding:
    """Bind an override request through the pool-override kit's contract, which
    the kit's client binds its requests with too."""
    try:
        body = json.loads(request.body) if request.body else None
        contract = pool_override_contract(
            request.method,
            parse_qsl(request.query.removeprefix("?"), keep_blank_values=True),
            body,
        )
    except (ValueError, PoolOverrideContractError) as exc:
        raise ResourceUnbound(str(exc)) from exc
    route = contract.route
    return RouteBinding(contract.operation, contract.resource, route.roles, route.exact_retry)


def _publication_approval_binding(request: BoundRequest) -> RouteBinding:
    """Bind an approval request through the capacity-publication kit's
    contract, which the kit's client binds its requests with too."""
    try:
        body = json.loads(request.body) if request.body else None
        contract = publication_approval_contract(request.method, request.query, body)
    except (ValueError, PublicationApprovalContractError) as exc:
        raise ResourceUnbound(str(exc)) from exc
    route = contract.route
    return RouteBinding(contract.operation, contract.resource, route.roles, route.exact_retry)


_DELETE_PAYLOADS = INTRODUCTION_ROUTES[DELETE_INTRODUCTION_PAYLOADS_OPERATION]

#: The evidence ID prefix of a splitter interruption's record, its operation key
#: after it.
_SPLITTER_INTERRUPT = "splitter-interrupt:"


@time_router.post("/time")
async def set_time(
    request: Request,
    _admitted: Admitted = _admin(ADMIN_TIME_OPERATION, ExactRetry.RERUN),
) -> JSONResponse:
    """Set the storefront's injected time to the instant the body carries."""
    try:
        answer = StorefrontTimeRouteService().set_time(await request.body())
    except TimeRouteError as error:
        return JSONResponse(
            status_code=error.status_code, content=time_refusal_body(error)
        )
    return JSONResponse(content=answer)


#: Route alias -> the loop's registered name. Aliases are hyphenated where loop
#: names are underscored, and `site-projections` does not transform into
#: `site_projection_poller` by any rule -- so the mapping is declared rather
#: than inferred. Declaring it makes the route's spelling and the registry's
#: agree by construction, which is the drift that let `claims` outlive the
#: claims engine.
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

    These fields were subscripted directly, two lines after the sibling stage
    event read the same payload with `.get`. When one was absent the `KeyError`
    reached the caller as `500 Storefront administrator request failed`, naming
    neither the field nor the authority that returned it -- a message that cost
    several rounds to trace back to one subscript.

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


def _lifecycle_routes() -> StorefrontLifecycleRouteService:
    return StorefrontLifecycleRouteService(_lifecycle.controller())


@cbv(router)
class AdminController:
    def __init__(
        self,
        db=Depends(lambda: _container.resolved_sqlite_client),  # noqa: B008
        capacity_runtime=Depends(  # noqa: B008
            lambda: _container.resolved_capacity_runtime
        ),
        site_projections=Depends(  # noqa: B008
            lambda: _container.resolved_site_projections
        ),
        service_peer_trust=Depends(  # noqa: B008
            lambda: _container.resolved_service_peer_trust
        ),
    ) -> None:
        self._db = db
        self._capacity_runtime = capacity_runtime
        self._site_projections = site_projections
        self._service_peer_trust = service_peer_trust

    def _changing_identity_authority(self) -> StorefrontIdentityAuthority:
        """The identity authority a rotation or retirement commits through.

        It is the service-peer trust's, so a change to a site's peer reaches
        the principals that site's responses and callbacks are verified
        against as soon as it commits.
        """
        if self._service_peer_trust is None:
            raise HTTPException(
                status_code=503, detail="service-peer trust is not composed"
            )
        return self._service_peer_trust.identity_authority()

    @router.post(
        "/identity/rotations",
        response_model=IdentityStatusResponse,
        summary="Apply a two-proof marketplace identity rotation",
    )
    async def rotate_marketplace_identity(
        self,
        body: RotationRequest,
        admitted: Admitted = _admin(
            "admin_rotate_identity", ExactRetry.RERUN, _identity_subject("intent")
        ),
    ) -> IdentityStatusResponse:
        try:
            return await asyncio.to_thread(
                rotate_identity,
                self._changing_identity_authority(),
                request=body,
                operator=admitted.request.principal,
                now=injected_time.now(),
            )
        except IdentityAuthorityError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.get(
        "/identity/status",
        response_model=IdentityStatusResponse,
        summary="Inspect one marketplace identity subject",
    )
    async def marketplace_identity_status(
        self,
        authority: str = Query(min_length=1, max_length=256),
        subject: str = Query(min_length=1, max_length=256),
        _admitted: Admitted = _admin("admin_identity_status", ExactRetry.RERUN),
    ) -> IdentityStatusResponse:
        try:
            return await asyncio.to_thread(
                inspect_identity,
                StorefrontIdentityAuthority(self._db.db_path),
                authority=authority,
                subject=subject,
                now=injected_time.now(),
            )
        except IdentityAuthorityError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post(
        "/identity/retirements",
        response_model=IdentityStatusResponse,
        summary="Retire the old principal from an applied rotation",
    )
    async def retire_marketplace_identity(
        self,
        body: IdentityRetirementRequest,
        admitted: Admitted = _admin(
            "admin_retire_identity", ExactRetry.RERUN, _identity_subject(None)
        ),
    ) -> IdentityStatusResponse:
        try:
            return await asyncio.to_thread(
                retire_rotated_identity,
                self._changing_identity_authority(),
                request=body,
                operator=admitted.request.principal,
                now=injected_time.now(),
            )
        except IdentityAuthorityError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post(
        "/pause",
        response_model=AdminPauseResponse,
        summary="Pause new negotiations globally (admin)",
    )
    async def pause(
        self, _admitted: Admitted = _admin("admin_pause", ExactRetry.RECORDED)
    ) -> AdminPauseResponse:
        return TradingPauseRouteService(_lifecycle.trading_pause()).pause()

    @router.post(
        "/resume",
        response_model=AdminPauseResponse,
        summary="Resume new negotiations globally (admin)",
    )
    async def resume(
        self, _admitted: Admitted = _admin("admin_resume", ExactRetry.RECORDED)
    ) -> AdminPauseResponse:
        return TradingPauseRouteService(_lifecycle.trading_pause()).resume()

    @router.post(
        "/deals/{escrow_uid}/interrupt",
        response_model=InterruptDealResponse,
        summary="Interrupt a hosted negotiation or splitter-backed escrow (admin)",
    )
    async def interrupt_deal(
        self,
        escrow_uid: str,
        body: InterruptDealRequest,
        admitted: Admitted = _admin(
            "admin_interrupt_deal", ExactRetry.RERUN, path_resource("escrow_uid")
        ),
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
                            escrow_uid, actor=admitted.request.principal, operation_key=body.operation_key,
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
            "administrator": admitted.request.principal.model_dump(mode="json"),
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

    # ------------------------------------------------------------------
    # Holding the timer loops, and one cycle of one loop while they are held.
    #
    # Each step is the operation the loop's timer invokes, registered with the
    # loop controller beside the loop (`market_storefront.lifecycle_steps`), and
    # returns what that operation returns. Running while held is the purpose.
    # ------------------------------------------------------------------

    @router.delete(
        "/introductions/{obligation_ref}/payloads",
        summary="Delete one introduction's contact payloads now (admin)",
    )
    async def delete_introduction_payloads(
        self,
        obligation_ref: ObligationRef,
        _admitted: Admitted = admission(
            _DELETE_PAYLOADS.operation,
            roles=_DELETE_PAYLOADS.roles,
            exact_retry=_DELETE_PAYLOADS.exact_retry,
            resource=path_resource(_DELETE_PAYLOADS.resource_field),
        ),
    ) -> dict:
        """Delete one introduction's contact payloads, whatever the window says.

        The same deletion the retention sweep runs. The deal and its obligation
        record remain; repeating the request converges.
        """
        composition = _container.resolved_contact_exchange
        deleted = (
            await composition.delete_introduction(obligation_ref)
            if composition is not None
            else None
        )
        if deleted is None:
            raise HTTPException(status_code=404, detail="contact exchange is disabled")
        return deleted

    @router.post(
        "/lifecycle/pause",
        summary="Hold every timer-driven loop idle (admin)",
    )
    async def pause_lifecycle_loops(
        self, _admitted: Admitted = _admin("admin_pause_lifecycle_loops", ExactRetry.RECORDED)
    ) -> dict:
        """Hold the timer loops idle. Trading is unaffected.

        Two controls, deliberately separate. `/admin/pause` stops the
        storefront accepting new negotiations; this stops the loops
        reconciling behind a caller's back. A scenario needs deterministic
        reconciliation *and* a deal to agree, so a control that did both would
        make the second impossible.

        Loops are held rather than stopped: nothing is torn down, no cycle is
        cut part-way, and a poller keeps its feed position. Each loop's work
        stays reachable through its own run-cycle route while held.
        """
        result = await _lifecycle_routes().pause()
        logger.info("[ADMIN] Timer loops paused: %s", result["loops"])
        return result

    @router.post(
        "/lifecycle/resume",
        summary="Return every timer-driven loop to work (admin)",
    )
    async def resume_lifecycle_loops(
        self, _admitted: Admitted = _admin("admin_resume_lifecycle_loops", ExactRetry.RECORDED)
    ) -> dict:
        """Return the loops to work; each performs its next cycle."""
        result = await _lifecycle_routes().resume()
        logger.info("[ADMIN] Timer loops resumed: %s", result["loops"])
        return result

    @router.post(
        "/lifecycle/{loop}/run-cycle",
        summary="Run one cycle of one lifecycle loop now (admin)",
    )
    async def run_lifecycle_cycle(
        self,
        loop: str,
        _admitted: Admitted = _admin(
            "admin_run_lifecycle_cycle", ExactRetry.RECORDED, path_resource("loop")
        ),
    ) -> dict:
        """Run exactly the cycle the loop's timer runs, whether or not loops are held."""
        try:
            return dict(await _lifecycle_routes().run_cycle(loop))
        except LifecycleRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    @router.post(
        "/lifecycle/{loop}/dry-run",
        summary="Report what one cycle of one lifecycle loop would do (admin)",
    )
    async def dry_run_lifecycle_cycle(
        self,
        loop: str,
        _admitted: Admitted = _admin(
            "admin_dry_run_lifecycle_cycle", ExactRetry.RERUN, path_resource("loop")
        ),
    ) -> dict:
        """Report the loop's next cycle without applying it, where it offers a preview."""
        try:
            return dict(await _lifecycle_routes().dry_run(loop))
        except LifecycleRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    @router.post(
        "/capacity/projections/refresh",
        summary="Pull site-authority projections now (admin)",
    )
    async def refresh_site_projections(
        self, _admitted: Admitted = _admin("admin_refresh_site_projections", ExactRetry.RECORDED)
    ) -> dict[str, Any]:
        """Run the projection poller's cycle now and report what each site holds.

        Projections are pull-synchronized on a poller interval. A caller that
        has just declared capacity at the site authority would otherwise wait
        that interval out, and a caller holding the lifecycle loops paused
        would wait forever: the poller that would pull it is one of the loops
        being held. Neither is a wait a test may take. So this runs the
        poller's cycle through the loop controller, held or not, as the
        `site-projections` step does: a timer cycle already polling finishes
        first and this one polls after it, so the answer reflects a change the
        caller made before asking. Every site's families are polled in place, a
        site that cannot be reached keeps its last generation as `stale`, and a
        resource-pool change wakes publication.

        Returns the per-site load state so a caller asserts the pull happened
        rather than assuming it. A site reporting `not_loaded`, `unavailable`,
        or `invalid` has not confirmed its projection and must not be read as
        an authoritative empty -- an unconfirmed projection and an empty one
        are indistinguishable downstream, which is how an inventory failure
        becomes a negotiation failure several stages away.
        """
        try:
            cycle = await _lifecycle_routes().run_cycle("site-projections")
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
        from market_site_client import SiteCapacityClientError
        from market_storefront.services.capacity_client import (
            capacity_binding_for_listing,
        )

        try:
            reservation = await self._runtime().site_client(site_id).get_reservation(
                capacity_reservation_id
            )
        except SiteCapacityClientError as exc:
            if exc.status_code != 404:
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
        source_id = str((reservation or {}).get("resource_id") or capacity_reservation_id)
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
                result = released
                result.setdefault("gpu_count", released.get("allocated_gpu_count"))
        except CapacityNotAdmittedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CapacityBindingError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Could not reach site {site_id!r} for reservation "
                f"{capacity_reservation_id!r}: {exc}",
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
            resource_state=result.get("resource_state"),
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
            async with listing_state(listing_id):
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
        return [
            listing_id
            for listing_id in reopened_listing_ids
            if await reopen_outside_cycle(self._db, listing_id)
        ]

    @router.post(
        "/fulfillment/events/capacity-released",
        response_model=FulfillmentEventResponse,
        summary="Record compute capacity release (admin)",
    )
    async def capacity_released(
        self,
        body: CapacityReleasedEventRequest,
        admitted: Admitted = admission(
            "fulfillment_capacity_released",
            roles=(SERVICE_ROLE,),
            exact_retry=ExactRetry.RERUN,
            resource=body_resource("capacity_reservation_id"),
        ),
    ) -> FulfillmentEventResponse:
        # Any configured site's peer is admitted; only the releasing site's
        # own peer may report its capacity returned.
        if admitted.request.principal not in site_peer_principals((body.site_id,)):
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

    @router.post(
        "/portfolio/reservations",
        response_model=ReserveCapacityResponse,
        summary="Reserve compute capacity without negotiation (admin)",
    )
    async def reserve_capacity(
        self,
        body: ReserveCapacityRequest,
        admitted: Admitted = _admin("admin_reserve_capacity", ExactRetry.RECORDED),
    ) -> ReserveCapacityResponse:
        """Force-reserve compute capacity using the reservation model.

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
                    f"site {binding.site_id!r}: {exc}"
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
                resource_id=reserved.get("resource_id"),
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

        # The hold is this administrator request's own placement, so a repeat
        # of the request is answered with the hold it made.
        placement_key = f"admin:{admitted.record.request_id}"
        try:
            result = await CapacityAdminRouteService(
                reserve=reserve, released=self._record_capacity_released
            ).reserve(body.model_dump(mode="python"), placement_key=placement_key)
        except CapacityAdminRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return ReserveCapacityResponse(**result)

    @router.post(
        "/portfolio/release-reservations",
        response_model=ReleaseReservationsResponse,
        summary="Release every held site reservation (admin)",
    )
    async def release_reservations(
        self, _admitted: Admitted = _admin("admin_release_reservations", ExactRetry.RECORDED)
    ) -> ReleaseReservationsResponse:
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


# -- storefront pool overrides ------------------------------------------------
# Site and pool IDs are operator-chosen strings with no character restriction,
# so they travel in the body or query, never the path.


@cbv(pool_overrides_router)
class PoolOverrideController:
    """The override routes, one path serving four operations told apart by
    method and query, each admitted under the kit contract's declaration."""

    @staticmethod
    def _pool_overrides() -> PoolOverrideRouteService:
        return PoolOverrideRouteService(_container.resolved_pool_override_service)

    @staticmethod
    def _http(exc: PoolOverrideRouteError) -> HTTPException:
        return HTTPException(status_code=exc.status_code, detail=exc.detail)

    @pool_overrides_router.put(
        POOL_OVERRIDES_PATH,
        response_model=PoolOverrideWriteResponse,
        summary="Replace one pool override, checked against the live site (admin)",
    )
    async def put_pool_override(
        self,
        record: PoolOverrideRecord,
        _admitted: Admitted = contract_admission("pool-override write", _pool_override_binding),
    ) -> PoolOverrideWriteResponse:
        """Replace the whole override at the record's site, pool, and offering mode.

        Refused with 422 for an unconfigured site, a mode no market serves, or
        vocabulary or clauses that do not validate; 503 (retryable) when the site
        cannot answer usably; and 404 when its live projection lacks the pool. A
        shape no member is feasible for is reported, not refused.
        """
        try:
            return await self._pool_overrides().replace(record)
        except PoolOverrideRouteError as exc:
            raise self._http(exc) from exc

    @pool_overrides_router.get(
        POOL_OVERRIDES_PATH,
        response_model=PoolOverrideResponse | PoolOverrideListResponse,
        summary="Read one pool override, or list them (admin)",
    )
    async def get_pool_overrides(
        self,
        site_id: str | None = Query(default=None),  # noqa: B008
        pool_id: str | None = Query(default=None),  # noqa: B008
        offering_mode: str | None = Query(default=None),  # noqa: B008
        _admitted: Admitted = contract_admission("pool-override read", _pool_override_binding),
    ) -> PoolOverrideResponse | PoolOverrideListResponse:
        """With a site, pool, and offering mode, one override; otherwise a list,
        optionally narrowed to a site or to one site's pool."""
        try:
            return await self._pool_overrides().read(
                site_id=site_id, pool_id=pool_id, offering_mode=offering_mode
            )
        except PoolOverrideRouteError as exc:
            raise self._http(exc) from exc

    @pool_overrides_router.delete(
        POOL_OVERRIDES_PATH,
        response_model=PoolOverrideDeleteResponse,
        summary="Delete one pool override; idempotent (admin)",
    )
    async def delete_pool_override(
        self,
        site_id: str = Query(),  # noqa: B008
        pool_id: str = Query(),  # noqa: B008
        offering_mode: str = Query(),  # noqa: B008
        _admitted: Admitted = contract_admission("pool-override delete", _pool_override_binding),
    ) -> PoolOverrideDeleteResponse:
        try:
            return await self._pool_overrides().delete(
                site_id=site_id, pool_id=pool_id, offering_mode=offering_mode
            )
        except PoolOverrideRouteError as exc:
            raise self._http(exc) from exc


# -- publication approvals -----------------------------------------------------


@cbv(publication_approvals_router)
class PublicationApprovalController:
    """The approval routes, one path told apart by method, each admitted under
    the kit contract's declaration."""

    @staticmethod
    def _approvals() -> PublicationApprovalRouteService:
        db = _container.resolved_sqlite_client
        return PublicationApprovalRouteService(
            SQLitePublicationApprovalStore(db.db_path) if db is not None else None,
            mode=publication_approval_mode(),
            derive=derive_publication_approvals,
            wake=wake_publication_loop,
        )

    @staticmethod
    def _http(exc: PublicationApprovalRouteError) -> HTTPException:
        return HTTPException(status_code=exc.status_code, detail=exc.detail)

    @publication_approvals_router.post(
        PUBLICATION_APPROVALS_PATH,
        response_model=ApproveResponse,
        summary="Approve a candidate's current terms for publication (admin)",
    )
    async def approve_publication(
        self,
        body: ApproveRequest,
        admitted: Admitted = contract_admission(
            "publication approval", _publication_approval_binding
        ),
    ) -> ApproveResponse:
        """Record an approval of one derivation key at its candidate's current
        terms digest, derived now, in the withdrawal epoch the request names,
        and wake the publication loop.

        Refused with 404 for a key nothing derives or holds; 503 (retryable)
        for a candidate held or underivable, a listing with no candidate, or an
        epoch that is not the key's current one; 422 for a malformed digest or a
        body naming no epoch; and 409 for a digest that is not current, naming
        the current digest.
        """
        try:
            return await self._approvals().approve(
                body,
                approved_by=administrator_subject(
                    _container.resolved_sqlite_client.db_path,
                    admitted.request.principal,
                    now=injected_time.now(),
                ),
            )
        except PublicationApprovalRouteError as exc:
            raise self._http(exc) from exc

    @publication_approvals_router.get(
        PUBLICATION_APPROVALS_PATH,
        response_model=ApprovalListResponse,
        summary="List publication approvals and the candidates awaiting one (admin)",
    )
    async def list_publication_approvals(
        self,
        _admitted: Admitted = contract_admission(
            "publication approval list", _publication_approval_binding
        ),
    ) -> ApprovalListResponse:
        try:
            return await self._approvals().list()
        except PublicationApprovalRouteError as exc:
            raise self._http(exc) from exc
