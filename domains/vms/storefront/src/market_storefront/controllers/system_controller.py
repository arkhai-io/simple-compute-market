"""System controller — health, liveness, and stage events."""

from __future__ import annotations

import logging
from typing import Annotated

import injected_time
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi_utils.cbv import cbv
from market_authenticated_requests import Admitted
from market_identity import ExactRetry
from market_storefront_kit import (
    DealControlRouteError,
    StageEventRouteService,
    StorefrontTimeRouteService,
)

import market_storefront.container as _container
from market_storefront.admission import (
    ADMIN_ROLE,
    SERVICE_ROLE,
    admission,
    inactive_configured_principals,
)
from core_storefront.models.system_models import (
    STAGE_EVENT_PAGE_CAP,
    STAGE_EVENT_WAIT_CAP_SECONDS,
    HealthResponse,
)
from market_storefront.models.system_status_models import VmSystemStatusResponse
from market_storefront.lifecycle import trading_pause

logger = logging.getLogger(__name__)

router = APIRouter(tags=["system"])


@cbv(router)
class SystemController:
    def __init__(
        self,
        db=Depends(lambda: _container.resolved_sqlite_client),
        system_svc=Depends(lambda: _container.resolved_system_service),
    ) -> None:
        self._db = db
        self._svc = system_svc

    @router.get(
        "/health", response_model=HealthResponse, summary="Kubernetes liveness probe"
    )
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
        response_model=VmSystemStatusResponse,
        summary="Full diagnostic status (includes registry + pause state)",
    )
    async def system_status(
        self,
        _admitted: Admitted = admission(
            "admin_system_status", roles=(ADMIN_ROLE, SERVICE_ROLE), exact_retry=ExactRetry.RERUN
        ),
    ) -> VmSystemStatusResponse:
        body = await self._svc.get_health(include_registry=True)
        body["paused"] = trading_pause().paused
        body["time"] = StorefrontTimeRouteService().status()
        body["identity"] = {
            "inactive_configured": [
                entry.as_status()
                for entry in inactive_configured_principals(now=injected_time.now())
            ]
        }
        return VmSystemStatusResponse(**body)

    @router.get("/api/v1/system/events", summary="Stage event log, one page")
    async def stage_events(
        self,
        since_id: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=STAGE_EVENT_PAGE_CAP)] = 100,
        stream: Annotated[str | None, Query()] = None,
        stage: Annotated[str | None, Query()] = None,
        listing_id: Annotated[str | None, Query()] = None,
        negotiation_id: Annotated[str | None, Query()] = None,
        wait_seconds: Annotated[float, Query(ge=0, le=STAGE_EVENT_WAIT_CAP_SECONDS)] = 0.0,
        _admitted: Admitted = admission(
            "admin_system_events", roles=(ADMIN_ROLE,), exact_retry=ExactRetry.RERUN
        ),
    ):
        """One page of the log after ``since_id``, chosen by the signed query alone."""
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
