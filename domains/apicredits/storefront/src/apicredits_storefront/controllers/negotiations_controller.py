"""The administrator's handlers of negotiations: its reads, and the rounds it drives.

The administrator acts on a negotiation only as the administrator, so the round it drives
is recorded as its own.
"""

from __future__ import annotations

import logging

from core_storefront.models.negotiation_models import (
    AdvanceResponse,
    ForceAcceptRequest,
    ForceAcceptResponse,
    NegotiationDetailResponse,
    NegotiationListResponse,
)
from core_storefront.services.negotiation_service import NegotiationService, NegotiationServiceError
from fastapi import Depends, HTTPException, Query, Request
from market_identity import Identity
from market_storefront_kit import DealControlRouteError, NegotiationControlRouteService

import apicredits_storefront.container as _container
from apicredits_storefront.controllers.bodies import stated
from apicredits_storefront.controllers.negotiate_controller import round_proposal
from apicredits_storefront.generated.models import ForcedAcceptance, NegotiationAdvance

logger = logging.getLogger(__name__)


def _negotiations() -> NegotiationService:
    """The service the lifespan resolved, read per request."""

    service = _container.resolved_negotiation_service
    if service is None:
        raise RuntimeError("the negotiation service is not resolved")
    return service


async def list_negotiations(
    listing_id: str,
    terminal_state: str | None = Query(default=None),
    buyer_scheme: str | None = Query(default=None),
    buyer_identifier: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    service: NegotiationService = Depends(_negotiations),
) -> NegotiationListResponse:
    if (buyer_scheme is None) != (buyer_identifier is None):
        raise HTTPException(status_code=422, detail="buyer_scheme and buyer_identifier must be supplied together")
    try:
        buyer = None if buyer_scheme is None else Identity(scheme=buyer_scheme, identifier=buyer_identifier)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="invalid buyer principal") from exc
    try:
        threads = await service.list_for_order(
            listing_id=listing_id,
            terminal_state=terminal_state or None,
            buyer_principal=buyer,
            limit=limit,
            offset=offset,
        )
    except NegotiationServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return NegotiationListResponse(
        listing_id=listing_id, negotiations=threads, count=len(threads), limit=limit, offset=offset
    )


async def get_negotiation(
    listing_id: str, neg_id: str, service: NegotiationService = Depends(_negotiations)
) -> NegotiationDetailResponse:
    try:
        detail = await service.get_detail(listing_id=listing_id, neg_id=neg_id)
    except NegotiationServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return NegotiationDetailResponse(**detail)


async def advance_negotiation(
    listing_id: str,
    neg_id: str,
    body: NegotiationAdvance,
    request: Request,
    service: NegotiationService = Depends(_negotiations),
) -> AdvanceResponse:
    try:
        result = await service.advance(
            listing_id=listing_id,
            neg_id=neg_id,
            action=body.action.value,
            proposal=round_proposal(stated(body.proposal)),
            reason=stated(body.reason),
            actor_principal=request.state.authenticated_request.request.principal,
        )
    except NegotiationServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("[NEGOTIATIONS] advance: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return AdvanceResponse(**result)


async def force_accept_negotiation(
    listing_id: str, neg_id: str, body: ForcedAcceptance, request: Request
) -> ForceAcceptResponse:
    runtime = _container.resolved_negotiation_runtime
    if runtime is None:
        raise HTTPException(status_code=503, detail="storefront negotiation is unavailable")
    controls = NegotiationControlRouteService(
        runtime=runtime,
        repository=_container.resolved_sqlite_client,
        seller_principal=lambda: _container.resolved_marketplace_signer.identity,
    )
    try:
        return await controls.force_accept(
            listing_id,
            neg_id,
            ForceAcceptRequest(amount=body.amount),
            actor_principal=request.state.authenticated_request.request.principal,
        )
    except DealControlRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
