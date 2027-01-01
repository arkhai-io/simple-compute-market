"""System controller — health, liveness, and stage events."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi_utils.cbv import cbv
from market_authenticated_requests import Admitted
from market_storefront_kit import (
    DealControlRouteError,
    StageEventRouteService,
    StorefrontTimeRouteService,
)

import apicredits_storefront.container as _container
from apicredits_storefront.admission import admission
from core_storefront.models.system_models import (
    STAGE_EVENT_PAGE_CAP,
    STAGE_EVENT_WAIT_CAP_SECONDS,
    HealthResponse,
    LoopStatus,
    SystemStatusResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["system"])


def _lifecycle_status() -> dict[str, LoopStatus] | None:
    """Every lifecycle loop by name: its controller state and the outcome of
    its last cycle, whether its timer or an operator's step ran it."""
    loops = _container.resolved_loop_controller
    if loops is None:
        return None
    return {
        name: LoopStatus.model_validate(loop.to_dict())
        for name, loop in loops.snapshot().items()
    }


@cbv(router)
class SystemController:
    def __init__(
        self,
        db=Depends(lambda: _container.resolved_sqlite_client),
        system_svc=Depends(lambda: _container.resolved_system_service),
    ) -> None:
        self._db = db
        self._svc = system_svc

    @router.get("/health", response_model=HealthResponse, summary="Liveness probe")
    async def health_bare(self) -> HealthResponse:
        return HealthResponse(**(await self._svc.get_health()))

    @router.get(
        "/api/v1/system/health",
        response_model=HealthResponse,
        summary="Versioned health alias",
    )
    async def health_versioned(self) -> HealthResponse:
        return HealthResponse(**(await self._svc.get_health()))

    @router.get(
        "/api/v1/system/status",
        response_model=SystemStatusResponse,
        summary="Full diagnostic status",
    )
    async def system_status(
        self, admitted: Admitted = admission("admin_system_status")
    ) -> SystemStatusResponse:
        # The administrator's read, signed as the other storefronts' is, so the
        # canonical client reads it: it carries the storefront's principal and
        # every loop's state.
        body = await self._svc.get_health(include_registry=True)
        body["paused"] = _container.trading_pause.paused
        body["lifecycle"] = _lifecycle_status()
        body["time"] = StorefrontTimeRouteService().status()
        # Administrators here are configuration alone, admitted as configured,
        # and the storefront has no service peers: no configured principal can
        # be inactive, so the report it checked is always empty.
        body["identity"] = {"inactive_configured": []}
        return SystemStatusResponse(**body)

    @router.get(
        "/api/v1/system/events",
        summary="Stage event log",
    )
    async def read_events(
        self,
        admitted: Admitted = admission("admin_system_events"),
        since_id: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=STAGE_EVENT_PAGE_CAP)] = 100,
        stream: Annotated[str | None, Query()] = None,
        stage: Annotated[str | None, Query()] = None,
        listing_id: Annotated[str | None, Query()] = None,
        negotiation_id: Annotated[str | None, Query()] = None,
        wait_seconds: Annotated[float, Query(ge=0, le=STAGE_EVENT_WAIT_CAP_SECONDS)] = 0.0,
    ):
        # One page, chosen from the signed query alone; a stream request is
        # refused, since a signed answer is held whole before it is sent.
        try:
            StageEventRouteService.check_stream(stream)
        except DealControlRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return await StageEventRouteService(self._db).page(
            since_id=since_id,
            limit=limit,
            stage=stage,
            listing_id=listing_id,
            negotiation_id=negotiation_id,
            wait_seconds=wait_seconds,
        )
