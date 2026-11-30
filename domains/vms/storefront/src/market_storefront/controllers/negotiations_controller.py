"""Negotiations controller — admin introspection and control of negotiation threads."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi_utils.cbv import cbv
from market_authenticated_requests import Admitted
from market_storefront_kit import DealControlRouteError, NegotiationControlRouteService
from market_identity import ExactRetry, Identity

import market_storefront.container as _container
from market_storefront.admission import ADMIN_ROLE, admission, path_resource
from core_storefront.services.negotiation_service import NegotiationServiceError
from core_storefront.models.negotiation_models import (
    AdvanceRequest,
    AdvanceResponse,
    ForceAcceptRequest,
    ForceAcceptResponse,
    NegotiationDetailResponse,
    NegotiationListResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/listings", tags=["negotiations"])

def _negotiation_resource(path_params: dict[str, str], body: bytes) -> str:
    """One negotiation of one listing, as the negotiation read names it."""
    return f"{path_params['listing_id']}/negotiations/{path_params['neg_id']}"


def _round_resource(path_params: dict[str, str], body: bytes) -> str:
    """One negotiation of one listing, as the administrator's rounds name it."""
    return f"{path_params['listing_id']}/{path_params['neg_id']}"


@cbv(router)
class NegotiationsController:
    def __init__(
        self,
        neg_svc=Depends(lambda: _container.resolved_negotiation_service),
    ) -> None:
        self._svc = neg_svc

    @router.get(
        "/{listing_id}/negotiations",
        response_model=NegotiationListResponse,
        summary="List negotiations for a listing",
    )
    async def list_negotiations(
        self,
        listing_id: str,
        terminal_state: Annotated[str | None, Query()] = None,
        buyer_scheme: Annotated[str | None, Query()] = None,
        buyer_identifier: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
        _admitted: Admitted = admission(
            "admin_list_negotiations",
            roles=(ADMIN_ROLE,),
            exact_retry=ExactRetry.RERUN,
            resource=path_resource("listing_id"),
        ),
    ) -> NegotiationListResponse:
        if (buyer_scheme is None) != (buyer_identifier is None):
            raise HTTPException(
                status_code=422,
                detail="buyer_scheme and buyer_identifier must be supplied together",
            )
        try:
            buyer_principal = (
                Identity(scheme=buyer_scheme, identifier=buyer_identifier)
                if buyer_scheme is not None and buyer_identifier is not None
                else None
            )
            threads = await self._svc.list_for_order(
                listing_id=listing_id,
                terminal_state=terminal_state or None,
                buyer_principal=buyer_principal,
                limit=limit,
                offset=offset,
            )
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except NegotiationServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))
        return NegotiationListResponse(
            listing_id=listing_id,
            negotiations=threads,
            count=len(threads),
            limit=limit,
            offset=offset,
        )

    @router.get(
        "/{listing_id}/negotiations/{neg_id}",
        response_model=NegotiationDetailResponse,
        summary="Get negotiation detail",
    )
    async def get_negotiation(
        self,
        listing_id: str,
        neg_id: str,
        _admitted: Admitted = admission(
            "admin_get_negotiation",
            roles=(ADMIN_ROLE,),
            exact_retry=ExactRetry.RERUN,
            resource=_negotiation_resource,
        ),
    ) -> NegotiationDetailResponse:
        try:
            detail = await self._svc.get_detail(listing_id=listing_id, neg_id=neg_id)
        except NegotiationServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))
        return NegotiationDetailResponse(**detail)

    @router.post(
        "/{listing_id}/negotiations/{neg_id}/advance",
        response_model=AdvanceResponse,
        summary="Drive one negotiation round (admin)",
    )
    async def advance_negotiation(
        self,
        listing_id: str,
        neg_id: str,
        body: AdvanceRequest,
        admitted: Admitted = admission(
            "admin_advance_negotiation",
            roles=(ADMIN_ROLE,),
            exact_retry=ExactRetry.RECORDED,
            resource=_round_resource,
        ),
    ) -> AdvanceResponse:
        try:
            result = await self._svc.advance(
                listing_id=listing_id,
                neg_id=neg_id,
                action=body.action,
                proposal=body.proposal,
                reason=body.reason,
                actor_principal=admitted.request.principal,
            )
        except NegotiationServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))
        except Exception as exc:
            logger.error("[NEGOTIATIONS] advance: %s", exc, exc_info=True)
            raise HTTPException(status_code=500, detail=str(exc))
        return AdvanceResponse(**result)

    @router.post(
        "/{listing_id}/negotiations/{neg_id}/force-accept",
        response_model=ForceAcceptResponse,
        summary="Force-accept a negotiation (admin)",
    )
    async def force_accept_negotiation(
        self,
        listing_id: str,
        neg_id: str,
        body: ForceAcceptRequest,
        admitted: Admitted = admission(
            "admin_force_accept_negotiation",
            roles=(ADMIN_ROLE,),
            exact_retry=ExactRetry.RECORDED,
            resource=_round_resource,
        ),
    ) -> ForceAcceptResponse:
        runtime = _container.resolved_negotiation_runtime
        if runtime is None:
            raise HTTPException(
                status_code=503, detail="storefront negotiation is unavailable"
            )
        controls = NegotiationControlRouteService(
            runtime=runtime,
            repository=_container.resolved_sqlite_client,
            seller_principal=lambda: _container.resolved_marketplace_signer.identity,
        )
        try:
            return await controls.force_accept(
                listing_id, neg_id, body, actor_principal=admitted.request.principal
            )
        except DealControlRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
