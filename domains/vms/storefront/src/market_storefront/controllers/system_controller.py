"""The handlers of the storefront's health and status."""

from __future__ import annotations

import injected_time
from fastapi import Depends
from fastapi.responses import JSONResponse
from market_authenticated_requests import answer
from market_storefront_kit import StorefrontTimeRouteService

import market_storefront.container as _container
from market_storefront.admission import inactive_configured_principals
from market_storefront.generated.models import Health, SystemStatus
from market_storefront.lifecycle import trading_pause
from market_storefront.services.system_service import SystemService


def _system_service() -> SystemService:
    """The service the lifespan resolved, read per request."""

    return _container.resolved_system_service


async def get_health(service: SystemService = Depends(_system_service)) -> JSONResponse:
    return answer(Health(**await service.get_health()))


async def get_system_health(service: SystemService = Depends(_system_service)) -> JSONResponse:
    return answer(Health(**await service.get_health()))


async def get_system_status(service: SystemService = Depends(_system_service)) -> JSONResponse:
    status = {
        **await service.get_health(include_registry=True),
        "paused": trading_pause().paused,
        "time": StorefrontTimeRouteService().status(),
        "identity": {
            "inactive_configured": [
                entry.as_status()
                for entry in inactive_configured_principals(now=injected_time.now())
            ]
        },
    }
    # The service reports more than the operation answers; only what the specification names
    # leaves the storefront.
    return answer(SystemStatus(**{name: status[name] for name in SystemStatus.model_fields if name in status}))
