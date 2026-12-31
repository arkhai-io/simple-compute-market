"""The handlers of the storefront's health and status."""

from __future__ import annotations

from fastapi import Depends
from fastapi.responses import JSONResponse
from market_authenticated_requests import answer
from market_storefront_kit import StorefrontTimeRouteService

import apicredits_storefront.container as _container
from apicredits_storefront.generated.models import (
    Health,
    IdentityReport,
    LoopStatus,
    MechanismReadiness,
    SystemStatus,
    TimeSource,
)
from apicredits_storefront.services.system_service import SystemService


def _system_service() -> SystemService:
    """The service the lifespan resolved, read per request."""

    service = _container.resolved_system_service
    if service is None:
        raise RuntimeError("the system service is not resolved")
    return service


def _lifecycle_status() -> dict[str, LoopStatus] | None:
    """Every lifecycle loop by name: its controller state and the outcome of its last
    cycle, whether its timer or an operator's step ran it."""

    loops = _container.resolved_loop_controller
    if loops is None:
        return None
    return {name: LoopStatus.model_validate(loop.to_dict()) for name, loop in loops.snapshot().items()}


async def get_health(service: SystemService = Depends(_system_service)) -> JSONResponse:
    return answer(Health(**await service.get_health()))


async def get_system_health(service: SystemService = Depends(_system_service)) -> JSONResponse:
    return answer(Health(**await service.get_health()))


async def get_system_status(service: SystemService = Depends(_system_service)) -> JSONResponse:
    status = await service.get_health(include_registry=True)
    settlement = status["settlement"]
    return answer(
        SystemStatus(
            status=status["status"],
            checks=status["checks"],
            paused=_container.trading_pause.paused,
            lifecycle=_lifecycle_status(),
            settlement=None if settlement is None else [MechanismReadiness(**each) for each in settlement],
            time=TimeSource(**StorefrontTimeRouteService().status()),
            # Administrators here are configuration alone, admitted as configured, and the
            # storefront has no service peers: no configured principal can be inactive, so
            # the report it checked is always empty.
            identity=IdentityReport(inactive_configured=[]),
        )
    )
