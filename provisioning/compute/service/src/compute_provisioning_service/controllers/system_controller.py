"""The provisioning service's system routes.

``GET /health`` stays at the root, where Kubernetes probes expect it; every
other route is under ``/api/v1/system``:

- ``GET /health`` and ``GET /system/health``: local liveness.
- ``GET /system/status``: the operator's status, including execution and the
  readiness components.
- ``GET /system/version``: the service version and active profiles.
- ``POST /system/time``: set an injected service's time, mounted only under
  injected time (``make_time_router``).
- ``POST /system/check-leases``: one lease lifecycle cycle, run whether or not
  the watchdog's timer is paused, answering its counts.
- ``POST /system/fulfillment-convergence/{run-cycle,advance-cycle,pause,resume}``,
  ``POST /system/lease-watchdog/{pause,resume}``,
  ``POST /system/event-delivery/{run-cycle,pause,resume}`` and
  ``POST /system/capacity-reservation-watchdog/{run-cycle,pause,resume}``: the
  workers' controls. A convergence cycle answers the convergence diagnostics
  before and after it, and an event delivery cycle each consumer's report; a
  pause or resume, and a capacity-reservation watchdog cycle, answers the
  worker's pause state: whether its timer is held, and whether it is at its
  gate with no timer cycle running. Pausing event delivery holds the inline
  delivery a command or lease-watchdog cycle asks for too.

Health and status answer 503 with their body when degraded. A worker control
answers 503 while its worker is not composed, and 409 when the request
conflicts with the worker's state: an advance needs the convergence timer
paused. Each manual cycle runs the worker's own production cycle.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import injected_time
from compute_provisioning.route_errors import require_composed
from compute_provisioning_contracts import (
    ConvergenceCycleResponse,
    EventDeliveryCycleResponse,
    HealthResponse,
    LeaseCheckResponse,
    SystemStatusResponse,
    TimeSettingResponse,
    VersionResponse,
    WorkerPauseResponse,
)
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from injected_time import TimeRouteError, TimeRouteService

from compute_provisioning_service.controllers.route_errors import routed
from compute_provisioning_service.services.system_status import SystemStatusService


def make_system_routers(
    *,
    status_service: Callable[[], SystemStatusService | None],
    lease_lifecycle: Callable[[], Any],
    convergence_watchdog: Callable[[], Any],
    event_delivery: Callable[[], Any],
    capacity_reservation_watchdog: Callable[[], Any],
) -> tuple[APIRouter, APIRouter]:
    """The root health router and the ``/system`` router, over accessors.

    The service mounts both when it builds the app and composes their
    collaborators at startup, so each request resolves them through the
    accessors; one not yet composed answers 503.
    """
    health_router = APIRouter(tags=["system"])
    system_router = APIRouter(prefix="/system", tags=["system"])

    def require(accessor: Callable[[], Any], what: str) -> Any:
        return routed(lambda: require_composed(accessor, what))

    def health_response() -> JSONResponse:
        body = require(status_service, "system status").health()
        return JSONResponse(
            content=body.model_dump(mode="json"),
            status_code=200 if body.status == "ok" else 503,
        )

    @health_router.get(
        "/health",
        response_model=HealthResponse,
        summary="Service health check (liveness probe)",
        description=(
            "Database and job processor, with no outbound call. "
            "Used as the Kubernetes liveness and readiness probe."
        ),
    )
    async def health_bare() -> JSONResponse:
        return health_response()

    @system_router.get(
        "/health",
        response_model=HealthResponse,
        summary="Service health check (versioned alias)",
    )
    async def health_system() -> JSONResponse:
        return health_response()

    @system_router.get(
        "/status",
        response_model=SystemStatusResponse,
        summary="Operational status: storefront, watchdog, contract, and execution",
    )
    async def system_status() -> JSONResponse:
        """Heavier than ``/health``: it calls the storefront, runs ``ansible
        --version``, and hashes playbooks. Not a probe."""
        body = await require(status_service, "system status").status()
        return JSONResponse(
            content=body.model_dump(mode="json"),
            status_code=200 if body.status == "ok" else 503,
        )

    @system_router.get(
        "/version",
        response_model=VersionResponse,
        summary="Service version and active configuration profiles",
    )
    def service_version() -> VersionResponse:
        return require(status_service, "system status").version()

    @system_router.post(
        "/check-leases",
        response_model=LeaseCheckResponse,
        summary="Run one lease lifecycle cycle, paused or not (admin)",
    )
    async def check_leases() -> LeaseCheckResponse:
        """One cycle of the lease watchdog, run whether or not its timer is
        paused, so a test or an operator advances leases one step at a time."""
        return LeaseCheckResponse.model_validate(
            await require(lease_lifecycle, "the lease lifecycle").force_check_leases()
        )

    @system_router.post(
        "/fulfillment-convergence/run-cycle",
        response_model=ConvergenceCycleResponse,
        summary="Run one fulfillment convergence cycle (admin)",
    )
    async def run_fulfillment_convergence_cycle() -> ConvergenceCycleResponse:
        """The production cycle as it is. Its response holds bounded
        diagnostics, never prepared operations, provider payloads, or
        credentials."""
        watchdog = require(convergence_watchdog, "fulfillment convergence")
        return ConvergenceCycleResponse.model_validate(await watchdog.run_cycle())

    @system_router.post(
        "/fulfillment-convergence/advance-cycle",
        response_model=ConvergenceCycleResponse,
        summary="Advance fulfillment convergence by one cycle (admin)",
    )
    async def advance_fulfillment_convergence_cycle() -> ConvergenceCycleResponse:
        """One cycle that reaches this worker's own claimed rows.

        A pending provider poll keeps its row claimed so the claim lease
        spaces the next poll, which a plain cycle cannot reach until the lease
        lapses. This releases the worker's own claims first, so one call is one
        observable advance. Releasing them while timer cycles run could act
        twice on one in-flight operation, so the timer must be paused first:
        409 otherwise.
        """
        watchdog = require(convergence_watchdog, "fulfillment convergence")
        if not watchdog.is_paused:
            raise HTTPException(
                status_code=409,
                detail="pause fulfillment convergence before advancing it",
            )
        return ConvergenceCycleResponse.model_validate(await watchdog.advance_cycle())

    # The pause and resume routes are async so they run on the event loop's
    # thread: a worker's resume event is an ``asyncio.Event``, which is not
    # thread-safe, and its gate count is read here while the loop updates it.
    def pause_state(worker: Any) -> WorkerPauseResponse:
        return WorkerPauseResponse(paused=worker.is_paused, at_gate=worker.is_at_gate)

    @system_router.post(
        "/fulfillment-convergence/pause",
        response_model=WorkerPauseResponse,
        summary="Pause timer-driven fulfillment convergence cycles (admin)",
    )
    async def pause_fulfillment_convergence() -> WorkerPauseResponse:
        """Hold the timer; explicit cycles still run. ``at_gate`` is false while
        a timer cycle begun before the pause is still running; pausing again
        reads it afresh."""
        watchdog = require(convergence_watchdog, "fulfillment convergence")
        watchdog.pause()
        return pause_state(watchdog)

    @system_router.post(
        "/fulfillment-convergence/resume",
        response_model=WorkerPauseResponse,
        summary="Resume timer-driven fulfillment convergence cycles (admin)",
    )
    async def resume_fulfillment_convergence() -> WorkerPauseResponse:
        watchdog = require(convergence_watchdog, "fulfillment convergence")
        watchdog.resume()
        return pause_state(watchdog)

    @system_router.post(
        "/lease-watchdog/pause",
        response_model=WorkerPauseResponse,
        summary="Pause timer-driven lease watchdog cycles (admin)",
    )
    async def pause_lease_watchdog() -> WorkerPauseResponse:
        """Hold the timer at its gate; ``check-leases`` still runs a cycle.
        ``at_gate`` is false while a timer cycle begun before the pause is still
        running; pausing again reads it afresh."""
        lifecycle = require(lease_lifecycle, "the lease lifecycle")
        lifecycle.pause()
        return pause_state(lifecycle)

    @system_router.post(
        "/lease-watchdog/resume",
        response_model=WorkerPauseResponse,
        summary="Resume timer-driven lease watchdog cycles (admin)",
    )
    async def resume_lease_watchdog() -> WorkerPauseResponse:
        lifecycle = require(lease_lifecycle, "the lease lifecycle")
        lifecycle.resume()
        return pause_state(lifecycle)

    @system_router.post(
        "/event-delivery/run-cycle",
        response_model=EventDeliveryCycleResponse,
        summary="Run one event delivery and pruning cycle, paused or not (admin)",
    )
    async def run_event_delivery_cycle() -> EventDeliveryCycleResponse:
        """The worker's production cycle: each consumer delivers what is due,
        then the stores are pruned. A consumer another cycle holds reports
        ``held_elsewhere`` and does nothing."""
        worker = require(event_delivery, "event delivery")
        return EventDeliveryCycleResponse.model_validate(await worker.run_cycle())

    @system_router.post(
        "/event-delivery/pause",
        response_model=WorkerPauseResponse,
        summary="Pause timer-driven event delivery cycles (admin)",
    )
    async def pause_event_delivery() -> WorkerPauseResponse:
        """Hold the timer at its gate, and every inline delivery a command or
        lease-watchdog cycle asks for after this answers, so the service sends
        the storefront nothing until ``run-cycle`` runs a cycle. An inline
        delivery already under way completes."""
        worker = require(event_delivery, "event delivery")
        worker.pause()
        return pause_state(worker)

    @system_router.post(
        "/event-delivery/resume",
        response_model=WorkerPauseResponse,
        summary="Resume timer-driven event delivery cycles (admin)",
    )
    async def resume_event_delivery() -> WorkerPauseResponse:
        worker = require(event_delivery, "event delivery")
        worker.resume()
        return pause_state(worker)

    @system_router.post(
        "/capacity-reservation-watchdog/run-cycle",
        response_model=WorkerPauseResponse,
        summary="Run one capacity-reservation watchdog cycle, paused or not (admin)",
    )
    async def run_capacity_reservation_watchdog_cycle() -> WorkerPauseResponse:
        """The watchdog's production cycle: every hold past its expiry lapses,
        each recording its release event for delivery."""
        watchdog = require(capacity_reservation_watchdog, "the capacity-reservation watchdog")
        await watchdog.run_cycle()
        return pause_state(watchdog)

    @system_router.post(
        "/capacity-reservation-watchdog/pause",
        response_model=WorkerPauseResponse,
        summary="Pause timer-driven capacity-reservation watchdog cycles (admin)",
    )
    async def pause_capacity_reservation_watchdog() -> WorkerPauseResponse:
        """Hold the timer at its gate; ``run-cycle`` still runs a cycle."""
        watchdog = require(capacity_reservation_watchdog, "the capacity-reservation watchdog")
        watchdog.pause()
        return pause_state(watchdog)

    @system_router.post(
        "/capacity-reservation-watchdog/resume",
        response_model=WorkerPauseResponse,
        summary="Resume timer-driven capacity-reservation watchdog cycles (admin)",
    )
    async def resume_capacity_reservation_watchdog() -> WorkerPauseResponse:
        watchdog = require(capacity_reservation_watchdog, "the capacity-reservation watchdog")
        watchdog.resume()
        return pause_state(watchdog)

    return health_router, system_router


def make_time_router() -> APIRouter:
    """The ``/api/v1/system/time`` router, at its full path, which the service
    mounts only while its source is injected, so a wall-time service serves no
    such route.

    The route sets the installed source to the instant the body carries: a
    body other than ``{"now": <Unix seconds>}`` is 422 ``invalid_time``, an
    earlier instant 409 ``time_moves_forward``, and the answer is signed at the
    instant set. Should the router be mounted over a source that cannot be set,
    it answers 404 and changes nothing.
    """
    time_router = APIRouter(prefix="/api/v1/system", tags=["system"])

    @time_router.post(
        "/time",
        response_model=TimeSettingResponse,
        summary="Set an injected service's time (admin)",
    )
    async def set_time(request: Request) -> JSONResponse:
        routes = TimeRouteService(injected_time.installed())
        if not routes.settable:
            raise HTTPException(status_code=404, detail="Not Found")
        try:
            answer = routes.set_time(await request.body())
        except TimeRouteError as error:
            return JSONResponse(
                status_code=error.status_code,
                content={"code": error.code, "detail": error.detail},
            )
        return JSONResponse(content=answer)

    return time_router


__all__ = ["make_system_routers", "make_time_router"]
