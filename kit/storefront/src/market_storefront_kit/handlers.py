"""The handlers every storefront answers the same operations with.

Each is named by the ``operationId`` a storefront's specification gives its operation,
which says everything else about its route. Authentication is the storefront's admission
core's: every request that reaches a handler was admitted.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from core_storefront.models.system_models import (
    STAGE_EVENT_PAGE_CAP,
    STAGE_EVENT_WAIT_CAP_SECONDS,
    AdminPauseResponse,
    StageEventResponse,
)
from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse

from .deal_control_routes import DealControlRouteError, StageEventRouteService
from .lifecycle import StorefrontLoopController
from .lifecycle_routes import LifecycleRouteError, StorefrontLifecycleRouteService
from .time_controls import StorefrontTimeRouteService, TimeRouteError, time_refusal_body
from .trading_pause import TradingPause, TradingPauseRouteService


def storefront_handlers(
    *,
    get_trading_pause: Callable[[], TradingPause],
    get_loops: Callable[[], StorefrontLoopController | None],
    get_repository: Callable[[], Any],
) -> dict[str, Callable[..., Any]]:
    """The handler of each operation, by its ``operationId``: the trading pause, the
    lifecycle loops, the stage events and the time.

    Each argument is called per request, so a storefront may resolve what it gives from
    its own container. A request that finds no loops is answered 503.
    """

    def loops() -> StorefrontLifecycleRouteService:
        controller = get_loops()
        if controller is None:
            raise HTTPException(status_code=503, detail="storefront is not initialized")
        return StorefrontLifecycleRouteService(controller)

    async def admin_pause() -> AdminPauseResponse:
        """Refuse new negotiations until resumed or the process restarts."""
        return TradingPauseRouteService(get_trading_pause()).pause()

    async def admin_resume() -> AdminPauseResponse:
        """Open new negotiations again."""
        return TradingPauseRouteService(get_trading_pause()).resume()

    async def admin_pause_lifecycle_loops() -> dict[str, Any]:
        """Hold every timer loop at its next cycle boundary; trading is unaffected."""
        return await loops().pause()

    async def admin_resume_lifecycle_loops() -> dict[str, Any]:
        """Return every timer loop to work."""
        return await loops().resume()

    async def admin_run_lifecycle_cycle(loop: str) -> Mapping[str, Any]:
        """Run exactly the cycle the loop's timer runs, whether or not loops are held."""
        try:
            return await loops().run_cycle(loop)
        except LifecycleRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    async def admin_dry_run_lifecycle_cycle(loop: str) -> Mapping[str, Any]:
        """Report the loop's next cycle without applying it, where it offers a preview."""
        try:
            return await loops().dry_run(loop)
        except LifecycleRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    async def get_events(
        since_id: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=STAGE_EVENT_PAGE_CAP),
        stream: str | None = Query(default=None),
        stage: str | None = Query(default=None),
        listing_id: str | None = Query(default=None),
        negotiation_id: str | None = Query(default=None),
        wait_seconds: float = Query(default=0.0, ge=0, le=STAGE_EVENT_WAIT_CAP_SECONDS),
    ) -> StageEventResponse:
        """One page, chosen from the signed query alone and held for ``wait_seconds`` while
        it would be empty; a stream request is refused, since a signed answer is held whole
        before it is sent."""
        try:
            StageEventRouteService.check_stream(stream)
        except DealControlRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return await StageEventRouteService(get_repository()).page(
            since_id=since_id,
            limit=limit,
            stage=stage,
            listing_id=listing_id,
            negotiation_id=negotiation_id,
            wait_seconds=wait_seconds,
        )

    async def set_time(request: Request) -> JSONResponse:
        """Set the storefront's injected time to the instant the body carries. The time
        route judges the body itself, so that every service refuses one in the same words."""
        try:
            answer = StorefrontTimeRouteService().set_time(await request.body())
        except TimeRouteError as error:
            return JSONResponse(time_refusal_body(error), status_code=error.status_code)
        return JSONResponse(answer)

    return {
        handler.__name__: handler
        for handler in (
            admin_pause,
            admin_resume,
            admin_pause_lifecycle_loops,
            admin_resume_lifecycle_loops,
            admin_run_lifecycle_cycle,
            admin_dry_run_lifecycle_cycle,
            get_events,
            set_time,
        )
    }


__all__ = ["storefront_handlers"]
