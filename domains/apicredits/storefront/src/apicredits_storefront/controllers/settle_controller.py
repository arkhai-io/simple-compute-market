"""Settlement: the buyer's settle and status, the administrator's wait, and the seller's refund."""

from __future__ import annotations

from typing import Any

from core_storefront.models.settle_models import (
    RefundSettlementResponse,
    SettleResponse,
    SettleStatusResponse,
    SettleWaitResponse,
)
from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from fastapi_utils.cbv import cbv
from market_authenticated_requests import Admitted
from storefront_client.settlement_routes import REFUND, SETTLE, SETTLE_STATUS

import apicredits_storefront.container as _container
from apicredits_storefront.controllers.binding import serve
from apicredits_storefront.settlement_models import ApiCreditsSettleRequest

router = APIRouter(prefix="/api/v1/settle", tags=["settle"])
settlements_router = APIRouter(prefix="/api/v1", tags=["settlements"])
admin_settle_router = APIRouter(prefix="/api/v1/admin/settle", tags=["admin-settle"])
admission = _container.ADMISSION.admission


@cbv(router)
class SettleController:
    @router.post(
        "/{escrow_uid}",
        response_model=SettleResponse,
        summary="Submit settlement / kick off credit issuance",
        description=(
            "Buyer-facing. Requires the buyer's marketplace request signature, "
            "version 3. Its answer carries the buyer's API key, so an exact retry "
            "re-runs and is answered from the settlement, never a recorded body."
        ),
    )
    async def settle_escrow(
        self,
        escrow_uid: str,
        body: ApiCreditsSettleRequest,
        admitted: Admitted = admission(SETTLE.operation),
    ) -> Any:
        outcome = await serve(
            _container.SETTLE_ROUTES.settle(escrow_uid, body, admitted.request.principal)
        )
        return JSONResponse(outcome.payload, status_code=outcome.status_code)

    @router.get(
        "/{escrow_uid}/status",
        response_model=SettleStatusResponse,
        summary="Poll settlement status",
        description="Buyer-facing. Requires the buyer's marketplace request signature, version 3.",
    )
    async def settle_status(
        self, escrow_uid: str, admitted: Admitted = admission(SETTLE_STATUS.operation)
    ) -> SettleStatusResponse:
        return await serve(
            _container.SETTLE_ROUTES.status(escrow_uid, admitted.request.principal)
        )


@cbv(admin_settle_router)
class AdminSettleController:
    @admin_settle_router.get(
        "/{escrow_uid}/wait",
        response_model=SettleWaitResponse,
        summary="Long-poll until settlement reaches a terminal state (admin)",
    )
    async def wait_for_settlement(
        self,
        escrow_uid: str,
        request: Request,
        admitted: Admitted = admission("admin_settle_wait"),
        timeout: float = Query(
            default=60.0,
            gt=0,
            le=120,
            description="Maximum seconds to wait (server-enforced, max 120)",
        ),
    ) -> SettleWaitResponse:
        return await serve(
            _container.SETTLE_ROUTES.wait(
                escrow_uid,
                timeout=timeout,
                stated_timeout=request.query_params.get("timeout"),
            )
        )


@settlements_router.post(
    "/settlements/{negotiation_id}/refund",
    response_model=RefundSettlementResponse,
    summary="Refund an accepted deal through its settlement mechanism",
    description=(
        "Seller-facing. Requires the storefront's own seller signature. A "
        "mechanism with seller refunds reverses the deal's still-held payment and "
        "records it refunded so issuance cannot start; credits already issued are "
        "left in place. Other mechanisms refund through their own path (409)."
    ),
)
async def refund_settlement(
    negotiation_id: str, admitted: Admitted = admission(REFUND.operation)
) -> Any:
    outcome = await serve(_container.SETTLE_ROUTES.refund(negotiation_id))
    return JSONResponse(content=outcome.payload, status_code=outcome.status_code)
