"""System: health, the administrator's status read, and the stage-event log."""

from __future__ import annotations

from typing import Annotated

from core_storefront.models.system_models import STAGE_EVENT_PAGE_CAP, HealthResponse
from fastapi import APIRouter, Query
from fastapi_utils.cbv import cbv
from market_authenticated_requests import Admitted

import apicredits_storefront.container as _container
from apicredits_storefront.controllers.binding import serve

router = APIRouter(tags=["system"])
admission = _container.ADMISSION.admission


@cbv(router)
class SystemController:
    @router.get("/health", response_model=HealthResponse, summary="Liveness probe")
    async def health_bare(self) -> HealthResponse:
        return await serve(_container.SYSTEM_ROUTES.health())

    @router.get("/api/v1/system/health", response_model=HealthResponse, summary="Versioned health alias")
    async def health_versioned(self) -> HealthResponse:
        return await serve(_container.SYSTEM_ROUTES.health())

    @router.get("/api/v1/system/status", response_model=HealthResponse, summary="Full diagnostic status")
    async def system_status(
        self, admitted: Admitted = admission("admin_system_status")
    ) -> HealthResponse:
        # The administrator's read, signed as the other storefronts' is, so the
        # canonical client reads it.
        return await serve(_container.SYSTEM_ROUTES.status())

    @router.get("/api/v1/system/events", summary="Stage event log")
    async def read_events(
        self,
        admitted: Admitted = admission("admin_system_events"),
        since_id: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=STAGE_EVENT_PAGE_CAP)] = 100,
        stream: Annotated[str | None, Query()] = None,
        stage: Annotated[str | None, Query()] = None,
        listing_id: Annotated[str | None, Query()] = None,
        negotiation_id: Annotated[str | None, Query()] = None,
    ):
        return await serve(
            _container.SYSTEM_ROUTES.events(
                since_id=since_id,
                limit=limit,
                stream=stream,
                stage=stage,
                listing_id=listing_id,
                negotiation_id=negotiation_id,
            )
        )
