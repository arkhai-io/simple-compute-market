"""Trading pause: whether this storefront opens new negotiations.

Bound through the storefront kit's route service, so the paths, signed
operations, and responses are the canonical storefront client's, the same on
every storefront. Separate from the lifecycle pause, which holds the timer loops.
"""

from __future__ import annotations

from core_storefront.models.system_models import AdminPauseResponse
from fastapi import APIRouter
from market_authenticated_requests import Admitted
from market_storefront_kit import TradingPauseRouteService

import apicredits_storefront.container as _container
from apicredits_storefront.admission import admission

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.post("/pause", response_model=AdminPauseResponse)
async def pause(admitted: Admitted = admission("admin_pause")) -> AdminPauseResponse:
    """Refuse new negotiations until resumed or the process restarts."""
    return TradingPauseRouteService(_container.trading_pause).pause()


@router.post("/resume", response_model=AdminPauseResponse)
async def resume(admitted: Admitted = admission("admin_resume")) -> AdminPauseResponse:
    """Open new negotiations again."""
    return TradingPauseRouteService(_container.trading_pause).resume()
