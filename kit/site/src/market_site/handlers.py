"""The site authority's handlers, one for each capacity operation.

They mirror the ``core_storefront.capacity.SiteCapacityAuthority`` contract verb for
verb, with the resource registry, the site's projections, and the versioned event feed
(a pull model with snapshot resync). Each is named by the ``operationId`` a hosting
service's specification gives its operation, which says everything else about its route.

Authentication is the hosting service's concern: every request that reaches a handler was
admitted.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from fastapi import Depends, HTTPException, Query

from .http_models import (
    ReservationListResponse,
    ReservationResponse,
    CapacityEventsResponse,
    CommitRequest,
    MatchResponse,
    ProbeRequest,
    ReleaseRequest,
    ReserveRequest,
    ResourceListResponse,
    ResourceRegisterRequest,
    SnapshotResponse,
    TruncateLeaseRequest,
    ProjectionIdentityResponse,
    ResourcePoolProjectionResponse,
    CapacityBucketProjectionResponse,
)
from .ledger import (
    CapacityConflictError,
    CapacityLedgerService,
    UndeclaredOfferingModeError,
)
from .projections import SiteProjectionService

logger = logging.getLogger(__name__)


def capacity_handlers(
    get_ledger: Callable[[], CapacityLedgerService],
    *,
    get_resource_inventory: Callable[[], Iterable[Mapping[str, Any]]] | None = None,
    get_pool_directory: Callable[[], Mapping[str, Mapping[str, Any]]] | None = None,
) -> dict[str, Callable[..., Any]]:
    """The handler of each capacity operation, by its ``operationId``, over a ledger
    provider.

    ``get_ledger`` is called per request (FastAPI dependency), so the hosting service may
    resolve the ledger from its own container. ``get_pool_directory``, when supplied,
    returns allowlisted per-pool metadata (label, enabled, mechanism, policy_tags,
    pool_views) consumed by the resource-pool projection; without it the projection holds
    the inventory alone.
    """
    projection_services: dict[int, SiteProjectionService] = {}

    def projections(ledger: CapacityLedgerService) -> SiteProjectionService:
        return projection_services.setdefault(
            id(ledger),
            SiteProjectionService(
                ledger,
                resource_inventory=get_resource_inventory,
                pool_directory=get_pool_directory,
            ),
        )

    # ------------------------------------------------------------------
    # Resource registry
    # ------------------------------------------------------------------

    def register_resource(
        resource_id: str,
        body: ResourceRegisterRequest,
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> dict:
        """Declare, or replace the declaration of, one capacity resource.

        The operator administration surface for sellable capacity. A
        declaration is authoritative for the shape and quantity it names —
        every dimension in ``capacity``, including any GPU count — and for
        nothing it omits. Whether it may be admitted against is decided by its
        pool, not by the declaration.

        The request replaces the whole declaration, which is why ``pool_id``
        is required. Moving a resource to another pool is refused while it
        holds a live capacity obligation (409). A ``host_id`` another resource
        already names is refused (409); a pool the site does not have, or an
        inconsistent or empty declaration, is refused (422).
        """
        try:
            resource = ledger.register_resource(
                resource_id=resource_id, **dict(body)
            )
        except CapacityConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        logger.info(
            "[CAPACITY] Registered resource %s (capacity=%s enabled=%s)",
            resource_id, resource.get("capacity"), body.enabled,
        )
        return resource

    def list_resources(
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ResourceListResponse:
        resources = ledger.list_resources()
        return ResourceListResponse(resources=resources, total=len(resources))

    def resource_pool_projection_version(
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ProjectionIdentityResponse:
        identity, _ = projections(ledger).resource_pools()
        return ProjectionIdentityResponse(revision=identity.revision, digest=identity.digest)

    def resource_pool_projection(
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ResourcePoolProjectionResponse:
        identity, rows = projections(ledger).resource_pools()
        return ResourcePoolProjectionResponse(
            revision=identity.revision, digest=identity.digest, resource_pools=rows
        )

    def capacity_bucket_projection_version(
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ProjectionIdentityResponse:
        identity, _ = projections(ledger).capacity_buckets()
        return ProjectionIdentityResponse(revision=identity.revision, digest=identity.digest)

    def capacity_bucket_projection(
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> CapacityBucketProjectionResponse:
        identity, rows = projections(ledger).capacity_buckets()
        return CapacityBucketProjectionResponse(
            revision=identity.revision, digest=identity.digest, capacity_buckets=rows
        )

    # ------------------------------------------------------------------
    # SiteCapacityAuthority verbs
    # ------------------------------------------------------------------

    def snapshot(
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> SnapshotResponse:
        """Negotiation-time policy input; consumes nothing."""
        return SnapshotResponse(resources=ledger.snapshot())

    def probe(
        body: ProbeRequest,
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> MatchResponse:
        try:
            return MatchResponse(match=ledger.probe(
                claim=body.claim,
                lease_start_utc=body.lease_start_utc,
                lease_duration_seconds=body.lease_duration_seconds,
            ))
        except UndeclaredOfferingModeError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    def reserve(
        body: ReserveRequest,
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ReservationResponse:
        """Reserve capacity matching the claim.

        Returns ``reservation: null`` (not an error status) when nothing
        matches — "no capacity" is a routine answer the aggregator routes
        around, not an exceptional condition.
        """
        try:
            reservation = ledger.reserve(
                placement_key=body.placement_key,
                claim=body.claim,
                deal_ref=body.deal_ref,
                ttl_seconds=body.ttl_seconds,
                lease_start_utc=body.lease_start_utc,
                lease_duration_seconds=body.lease_duration_seconds,
            )
        except CapacityConflictError as exc:
            # An undeclared offering mode, a replay under a recorded
            # placement key that does not match what it reserved, or an
            # escrow another placement holds.
            raise HTTPException(status_code=409, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        if reservation is not None:
            reservation = {
                key: value for key, value in reservation.items()
                if key not in {"resource_id", "capacity_bucket_id", "backing_resource_id", "host_id"}
            }
        return ReservationResponse(reservation=reservation)

    def commit(
        capacity_reservation_id: str,
        body: CommitRequest,
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ReservationResponse:
        try:
            reservation = ledger.commit(
                resource_id=body.resource_id,
                capacity_reservation_id=capacity_reservation_id,
                lease_start_utc=body.lease_start_utc,
                lease_end_utc=body.lease_end_utc,
                idempotency_ref=body.idempotency_ref,
                deal_ref=body.deal_ref,
                delivery_deadline_seconds=body.delivery_deadline_seconds,
            )
        except CapacityConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        if reservation is None:
            raise HTTPException(
                status_code=404,
                detail=f"reservation {capacity_reservation_id!r} not found",
            )
        return ReservationResponse(reservation=reservation)

    def release(
        body: ReleaseRequest,
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ReservationResponse:
        """Release the reservation ``capacity_reservation_id`` names.

        Idempotent: releasing an already-released reservation answers it as
        released. An unknown reservation, one not held, and one the release
        guard refuses answer ``reservation: null``.
        """
        return ReservationResponse(reservation=ledger.release(
            capacity_reservation_id=body.capacity_reservation_id,
            failure_reason=body.failure_reason,
            failure_message=body.failure_message,
        ))

    def truncate_lease(
        capacity_reservation_id: str,
        body: TruncateLeaseRequest,
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ReservationResponse:
        """Shorten an active lease (settlement decided the deal is over).

        The injected compute lease watchdog observes the new expiry through the
        normal lease-end path. Returns ``reservation: null`` when the reservation
        is unknown or not held.
        """
        return ReservationResponse(reservation=ledger.truncate_lease(
            capacity_reservation_id=capacity_reservation_id,
            lease_end_utc=body.lease_end_utc,
        ))

    def activate_lease(
        capacity_reservation_id: str,
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ReservationResponse:
        """Record a lease's activation once, by reservation identity alone.

        Answers as commit does: the reservation as the site recorded it, 404
        for an unknown reservation, and 409 when it is refused, so a caller can
        tell a release that claimed the lease first from a reservation the site
        does not hold.
        """
        try:
            reservation = ledger.activate_lease(capacity_reservation_id)
        except CapacityConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        if reservation is None:
            raise HTTPException(
                status_code=404,
                detail=f"reservation {capacity_reservation_id!r} not found",
            )
        return ReservationResponse(reservation=reservation)

    # ------------------------------------------------------------------
    # Reservation reads (deal-side bookkeeping and operators)
    # ------------------------------------------------------------------

    def list_reservations(
        state: str | None = Query(default=None),
        escrow_uid: str | None = Query(default=None),
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ReservationListResponse:
        reservations = ledger.list_reservations(state=state)
        if escrow_uid is not None:
            reservations = [
                a for a in reservations if a.get("escrow_uid") == escrow_uid
            ]
        return ReservationListResponse(
            reservations=reservations, total=len(reservations),
        )

    def get_reservation(
        capacity_reservation_id: str,
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ReservationResponse:
        reservation = ledger.get_reservation(capacity_reservation_id)
        if reservation is None:
            raise HTTPException(
                status_code=404,
                detail=f"reservation {capacity_reservation_id!r} not found",
            )
        return ReservationResponse(reservation=reservation)

    # ------------------------------------------------------------------
    # Event feed
    # ------------------------------------------------------------------

    def events_after(
        after: int = Query(default=0, ge=0, description="Last applied version."),
        limit: int = Query(default=500, ge=1, le=5000),
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> CapacityEventsResponse:
        """Anonymous availability deltas newer than ``after``.

        Events carry *that* availability changed and where — never whose
        deal caused it.
        """
        events, latest = ledger.events_after(after, limit=limit)
        return CapacityEventsResponse(events=events, latest_version=latest)

    handlers = (
        register_resource,
        list_resources,
        resource_pool_projection_version,
        resource_pool_projection,
        capacity_bucket_projection_version,
        capacity_bucket_projection,
        snapshot,
        probe,
        reserve,
        commit,
        release,
        truncate_lease,
        activate_lease,
        list_reservations,
        get_reservation,
        events_after,
    )
    return {handler.__name__: handler for handler in handlers}
