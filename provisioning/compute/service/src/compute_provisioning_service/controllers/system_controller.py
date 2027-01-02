"""The handlers of the service's health, status, version and time, and of its workers'
controls."""

from __future__ import annotations

from typing import Any

import injected_time
from compute_provisioning.route_errors import ProvisioningRouteError, require_composed
from compute_provisioning_contracts import (
    ConvergenceCycleResponse,
    EventDeliveryCycleResponse,
    LeaseCheckResponse,
    VersionResponse,
    WorkerPauseResponse,
)
from fastapi import Request
from fastapi.responses import JSONResponse
from injected_time import TimeRouteError, TimeRouteService

from compute_provisioning_service import container as _container_module
from compute_provisioning_service.services.system_status import SystemStatusService


def _status() -> SystemStatusService:
    return require_composed(lambda: _container_module.resolved_system_status_service, "system status")


def _lease_lifecycle() -> Any:
    return require_composed(
        lambda: _container_module.resolved_lease_lifecycle_service, "the lease lifecycle"
    )


def _convergence() -> Any:
    return require_composed(
        lambda: _container_module.resolved_fulfillment_convergence_watchdog, "fulfillment convergence"
    )


def _event_delivery() -> Any:
    return require_composed(lambda: _container_module.resolved_event_delivery_worker, "event delivery")


def _capacity_reservation_watchdog() -> Any:
    return require_composed(
        lambda: _container_module.resolved_capacity_reservation_watchdog,
        "the capacity-reservation watchdog",
    )


def _reported(body: Any) -> JSONResponse:
    """A health or status report, answered as unavailable while it is degraded."""
    return JSONResponse(
        body.model_dump(mode="json"), status_code=200 if body.status == "ok" else 503
    )


async def get_health() -> JSONResponse:
    return _reported(_status().health())


async def get_system_health() -> JSONResponse:
    return _reported(_status().health())


async def get_system_status() -> JSONResponse:
    return _reported(await _status().status())


def get_version() -> VersionResponse:
    return _status().version()


async def set_time(request: Request) -> JSONResponse:
    """Set the installed source to the instant the body carries. The time component's
    route service judges the body itself, so every service refuses one in the same
    words."""
    try:
        return JSONResponse(TimeRouteService(injected_time.installed()).set_time(await request.body()))
    except TimeRouteError as error:
        return JSONResponse({"code": error.code, "detail": error.detail}, status_code=error.status_code)


async def check_leases() -> LeaseCheckResponse:
    return LeaseCheckResponse.model_validate(await _lease_lifecycle().force_check_leases())


async def run_fulfillment_convergence_cycle() -> ConvergenceCycleResponse:
    return ConvergenceCycleResponse.model_validate(await _convergence().run_cycle())


async def advance_fulfillment_convergence_cycle() -> ConvergenceCycleResponse:
    """One cycle that reaches this worker's own claimed rows.

    A pending provider poll keeps its row claimed so the claim lease spaces the next
    poll, which a plain cycle cannot reach until the lease lapses. This releases the
    worker's own claims first, so one call is one observable advance. Releasing them
    while timer cycles run could act twice on one in-flight operation, so the timer must
    be paused first.
    """
    watchdog = _convergence()
    if not watchdog.is_paused:
        raise ProvisioningRouteError(409, "pause fulfillment convergence before advancing it")
    return ConvergenceCycleResponse.model_validate(await watchdog.advance_cycle())


async def run_event_delivery_cycle() -> EventDeliveryCycleResponse:
    return EventDeliveryCycleResponse.model_validate(await _event_delivery().run_cycle())


# The pause and resume handlers are async so they run on the event loop's
# thread: a worker's resume event is an ``asyncio.Event``, which is not
# thread-safe, and its gate count is read here while the loop updates it.
def _pause_state(worker: Any) -> WorkerPauseResponse:
    return WorkerPauseResponse(paused=worker.is_paused, at_gate=worker.is_at_gate)


def _paused(worker: Any) -> WorkerPauseResponse:
    worker.pause()
    return _pause_state(worker)


def _resumed(worker: Any) -> WorkerPauseResponse:
    worker.resume()
    return _pause_state(worker)


async def pause_fulfillment_convergence() -> WorkerPauseResponse:
    return _paused(_convergence())


async def resume_fulfillment_convergence() -> WorkerPauseResponse:
    return _resumed(_convergence())


async def pause_lease_watchdog() -> WorkerPauseResponse:
    return _paused(_lease_lifecycle())


async def resume_lease_watchdog() -> WorkerPauseResponse:
    return _resumed(_lease_lifecycle())


async def pause_event_delivery() -> WorkerPauseResponse:
    return _paused(_event_delivery())


async def resume_event_delivery() -> WorkerPauseResponse:
    return _resumed(_event_delivery())


async def run_capacity_reservation_watchdog_cycle() -> WorkerPauseResponse:
    watchdog = _capacity_reservation_watchdog()
    await watchdog.run_cycle()
    return _pause_state(watchdog)


async def pause_capacity_reservation_watchdog() -> WorkerPauseResponse:
    return _paused(_capacity_reservation_watchdog())


async def resume_capacity_reservation_watchdog() -> WorkerPauseResponse:
    return _resumed(_capacity_reservation_watchdog())
