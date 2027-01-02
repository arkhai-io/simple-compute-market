"""The handlers of the lease operations, over ``LeaseRouteService``.

A lease is addressed by its capacity reservation ID. No operation writes a lease: commit
records its window, and provisioning its target when the fulfillment becomes active.
"""

from __future__ import annotations

from typing import Any

from compute_provisioning.leases import LeaseRouteService
from compute_provisioning.route_errors import require_composed
from compute_provisioning_contracts import (
    LeaseForceRelease,
    LeaseListResponse,
    LeaseReleaseOversight,
    LeaseRetryRelease,
    LeaseState,
    LeaseTermination,
    LeaseView,
)
from fastapi import Request

from compute_provisioning_service import container as _container_module
from compute_provisioning_service.admission import admitted_principal


def _service() -> LeaseRouteService:
    return require_composed(
        lambda: _container_module.resolved_lease_route_service, "the lease route service"
    )


def _caller(request: Request) -> dict[str, Any]:
    return admitted_principal(request).model_dump(mode="json")


def list_leases(status: LeaseState | None = None, offering_mode: str | None = None) -> LeaseListResponse:
    return _service().list(status=status, offering_mode=offering_mode)


def get_lease(capacity_reservation_id: str) -> LeaseView:
    return _service().get(capacity_reservation_id)


async def terminate_lease(
    capacity_reservation_id: str, request: Request, body: LeaseTermination
) -> LeaseView:
    return await _service().terminate(capacity_reservation_id, body, caller=_caller(request))


def release_lease_oversight(capacity_reservation_id: str, body: LeaseReleaseOversight) -> LeaseView:
    return _service().release_oversight(capacity_reservation_id, body)


async def retry_lease_release(capacity_reservation_id: str, body: LeaseRetryRelease) -> LeaseView:
    return await _service().retry_release(capacity_reservation_id, body)


async def force_release_lease(
    capacity_reservation_id: str, request: Request, body: LeaseForceRelease
) -> LeaseView:
    return await _service().force_release(capacity_reservation_id, body, caller=_caller(request))
