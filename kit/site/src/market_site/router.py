"""Site-authority capacity API router.

All endpoints are under ``/capacity`` (mount with ``prefix="/api/v1"``)
and mirror the ``core_storefront.capacity.SiteCapacityAuthority`` contract verb
for verb, plus the resource registry and the versioned event feed (pull
model with snapshot resync).

Authentication is the mounting service's concern: it installs the admission
core over its application with a route table holding these routes' contracts
(``market_site.auth.CAPACITY_ROUTE_CONTRACTS`` through ``SiteRouteTable``), so
every request reaching this router was admitted and every answer is signed.

Router registration::

    app.include_router(
        make_capacity_router(lambda: resolved_ledger), prefix="/api/v1",
    )
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Iterable, Mapping

from fastapi import APIRouter, Depends, HTTPException, Query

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


def make_capacity_router(
    get_ledger: Callable[[], CapacityLedgerService],
    *,
    get_resource_inventory: Callable[[], Iterable[Mapping[str, Any]]] | None = None,
    get_pool_directory: Callable[[], Mapping[str, Mapping[str, Any]]] | None = None,
) -> APIRouter:
    """Build the ``/capacity`` router over a ledger provider.

    ``get_ledger`` is called per request (FastAPI dependency), so the
    mounting service may resolve the ledger from its own container.
    ``get_pool_directory``, when supplied, returns allowlisted per-pool
    metadata (label, enabled, mechanism, policy_tags, pool_views)
    consumed by the resource-pool projection; omitting it preserves the
    inventory-only projection shape exactly as before.
    """
    router = APIRouter(prefix="/capacity", tags=["capacity"])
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

    @router.put(
        "/resources/{resource_id}",
        summary="Declare or update a capacity resource",
    )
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

    @router.get(
        "/resources",
        response_model=ResourceListResponse,
        summary="List ledger resources with availability",
    )
    def list_resources(
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ResourceListResponse:
        resources = ledger.list_resources()
        return ResourceListResponse(resources=resources, total=len(resources))

    @router.get("/site-resource-pools/version", response_model=ProjectionIdentityResponse)
    def resource_pool_projection_version(
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ProjectionIdentityResponse:
        identity, _ = projections(ledger).resource_pools()
        return ProjectionIdentityResponse(revision=identity.revision, digest=identity.digest)

    @router.get("/site-resource-pools", response_model=ResourcePoolProjectionResponse)
    def resource_pool_projection(
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ResourcePoolProjectionResponse:
        identity, rows = projections(ledger).resource_pools()
        return ResourcePoolProjectionResponse(
            revision=identity.revision, digest=identity.digest, resource_pools=rows
        )

    @router.get("/site-capacity-buckets/version", response_model=ProjectionIdentityResponse)
    def capacity_bucket_projection_version(
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ProjectionIdentityResponse:
        identity, _ = projections(ledger).capacity_buckets()
        return ProjectionIdentityResponse(revision=identity.revision, digest=identity.digest)

    @router.get("/site-capacity-buckets", response_model=CapacityBucketProjectionResponse)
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

    @router.get(
        "/snapshot",
        response_model=SnapshotResponse,
        summary="Advisory availability snapshot",
    )
    def snapshot(
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> SnapshotResponse:
        """Negotiation-time policy input; consumes nothing."""
        return SnapshotResponse(resources=ledger.snapshot())

    @router.post(
        "/probe",
        response_model=MatchResponse,
        summary="Dry-run claim match",
    )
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

    @router.post(
        "/reservations",
        response_model=ReservationResponse,
        summary="Atomically check-and-reserve capacity",
    )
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

    @router.post(
        "/reservations/{capacity_reservation_id}/commit",
        response_model=ReservationResponse,
        summary="Confirm a reservation into an active lease",
    )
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

    @router.post(
        "/releases",
        response_model=ReservationResponse,
        summary="Return held capacity to the pool",
    )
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

    @router.post(
        "/reservations/{capacity_reservation_id}/truncate-lease",
        response_model=ReservationResponse,
        summary="End a lease early",
    )
    def truncate_lease(
        capacity_reservation_id: str,
        body: TruncateLeaseRequest,
        ledger: CapacityLedgerService = Depends(get_ledger),
    ) -> ReservationResponse:
        """Shorten an active lease (settlement decided the deal is over).

        The injected compute lease watchdog observes the new expiry through the
        normal lease-end path. Returns ``reservation: null`` when the reservation
        is unknown or no longer held.
        """
        return ReservationResponse(reservation=ledger.truncate_lease(
            capacity_reservation_id=capacity_reservation_id,
            lease_end_utc=body.lease_end_utc,
        ))

    @router.post(
        "/reservations/{capacity_reservation_id}/activate-lease",
        response_model=ReservationResponse,
        summary="Record that a lease began running",
    )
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

    @router.get(
        "/reservations",
        response_model=ReservationListResponse,
        summary="List ledger reservations",
    )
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

    @router.get(
        "/reservations/{capacity_reservation_id}",
        response_model=ReservationResponse,
        summary="Get a ledger reservation",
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

    @router.get(
        "/events",
        response_model=CapacityEventsResponse,
        summary="Versioned capacity-change feed",
    )
    def events(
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

    return router
