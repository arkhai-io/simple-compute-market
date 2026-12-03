"""Buyer negotiation, admitted under the buyer's canonical marketplace principal."""

from __future__ import annotations

from core_storefront.models.negotiation_models import (
    NegotiateContinueRequest,
    NegotiateContinueResponse,
    NegotiateNewRequest,
    NegotiateNewResponse,
)
from fastapi import APIRouter
from fastapi_utils.cbv import cbv
from market_authenticated_requests import Admitted

import apicredits_storefront.container as _container
from apicredits_storefront.controllers.binding import serve

router = APIRouter(prefix="/api/v1/negotiate", tags=["negotiate"])
admission = _container.ADMISSION.admission


@cbv(router)
class NegotiateController:
    @router.post(
        "/new",
        response_model=NegotiateNewResponse,
        summary="Start a new negotiation",
        description="Requires the buyer's marketplace request signature, version 3.",
    )
    async def negotiate_new(
        self, body: NegotiateNewRequest, admitted: Admitted = admission("negotiate_new")
    ) -> NegotiateNewResponse:
        return await serve(_container.NEGOTIATE_ROUTES.new(body, admitted.request.principal))

    @router.post(
        "/{neg_id}",
        response_model=NegotiateContinueResponse,
        summary="Advance an existing negotiation",
        description="Requires the buyer's marketplace request signature, version 3.",
    )
    async def negotiate_continue(
        self,
        neg_id: str,
        body: NegotiateContinueRequest,
        admitted: Admitted = admission("negotiate_continue"),
    ) -> NegotiateContinueResponse:
        return await serve(
            _container.NEGOTIATE_ROUTES.continue_negotiation(
                neg_id, body, admitted.request.principal
            )
        )
