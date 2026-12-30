"""The handlers of the storefront's listings: the public reads, the administrator's pause,
resume and evaluation, the seller's publication, close, refund, claim and arbitration, and
the buyer's reclaim."""

from __future__ import annotations

import logging
import sqlite3
from typing import Any

from arkhai_vms_listings.models import Listing
from core_storefront.models.listing_models import (
    ArbitrateRequest,
    ArbitrateResponse,
    ClaimRequest,
    ClaimResponse,
    CloseListingResponse,
    CreateListingResponse,
    EvaluateNegotiateRequest,
    EvaluateNegotiateResponse,
    ListingListResponse,
    ListingResponse,
    PauseListingResponse,
    ReclaimRequest,
    ReclaimResponse,
    RefundRequest,
    RefundResponse,
)
from fastapi import Depends, HTTPException, Query, Request
from market_authenticated_requests import body_as
from market_identity import Identity
from market_storefront_kit import NegotiationControlRouteService
from pydantic import ValidationError

import market_storefront.container as _container
from market_storefront.admission import admitted_request
from market_storefront.generated import models as generated
from market_storefront.models.listing_models import VmCreateListingRequest
from market_storefront.services.listing_service import ListingService, ListingSourceAlreadyBound
from market_storefront.services.publication_service import publish_order_to_registry, reopen_order
from market_storefront.utils.sqlite_client import SQLiteClient

logger = logging.getLogger(__name__)


def _listing_service() -> ListingService:
    """The service the lifespan resolved, read per request."""

    return _container.resolved_listing_service


async def _load(repository: SQLiteClient, listing_id: str) -> dict[str, Any]:
    row = await repository.load_listing(listing_id=listing_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Listing {listing_id} not found")
    return row


async def _durable_buyer(repository: SQLiteClient, *, listing_id: str, escrow_uid: str | None = None) -> Identity:
    """The buyer that durably owns the listing's escrow, by its negotiation."""
    escrow = (
        await repository.load_escrow(escrow_uid=escrow_uid)
        if escrow_uid
        else await repository.load_primary_escrow_for_listing(listing_id=listing_id)
    )
    if not escrow:
        raise HTTPException(status_code=409, detail="Listing has no durable buyer ownership record")
    thread = await repository.load_negotiation_thread_row(negotiation_id=str(escrow["negotiation_id"]))
    if not thread or str(thread.get("our_listing_id") or "") != listing_id:
        raise HTTPException(status_code=403, detail="Escrow does not belong to this listing")
    try:
        return Identity.model_validate(thread["buyer_principal"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail="Durable buyer principal is malformed") from exc


async def list_listings(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    status: str | None = Query(default=None),
    paused: bool | None = Query(default=None),
    repository: SQLiteClient = Depends(_container.repository),
) -> ListingListResponse:
    listings = await repository.list_listings(status=status, paused=paused, limit=limit, offset=offset)
    return ListingListResponse(listings=listings, count=len(listings), limit=limit, offset=offset)


async def get_listing(
    listing_id: str, repository: SQLiteClient = Depends(_container.repository)
) -> ListingResponse:
    return ListingResponse(**{"paused": False, **await _load(repository, listing_id)})


async def pause_listing(
    listing_id: str, repository: SQLiteClient = Depends(_container.repository)
) -> PauseListingResponse:
    await _load(repository, listing_id)
    await repository.set_listing_paused(listing_id=listing_id, paused=True)
    return PauseListingResponse(
        listing_id=listing_id,
        paused=True,
        message="Listing paused. New negotiations will receive 503.",
    )


async def resume_listing(
    listing_id: str, repository: SQLiteClient = Depends(_container.repository)
) -> PauseListingResponse:
    row = await _load(repository, listing_id)
    try:
        listing = Listing.model_validate(row)
    except ValidationError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "invalid_listing_capacity_identity",
                "reason": str(exc),
                "hint": (
                    "This stored listing cannot be resumed or republished. "
                    "Explicitly close it with POST "
                    f"/api/v1/listings/{listing_id}/close to remove it from "
                    "active registry discovery."
                ),
            },
        ) from exc

    if row.get("status") == "closed":
        # Only a listing its seller withdrew is the seller's to re-list. One
        # reconciliation closed has no source supporting it right now, and
        # the publication loop reopens it when its source does.
        closed_by = row.get("closed_by")
        if closed_by != "seller":
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "listing_closed_by_reconciliation",
                    "closed_by": closed_by,
                    "hint": (
                        "Its source does not currently support this "
                        "listing; it reopens when the source does."
                    ),
                },
            )
        await repository.set_listing_paused(listing_id=listing_id, paused=False)
        published = await reopen_order(listing, sqlite_client=repository)
    else:
        await repository.set_listing_paused(listing_id=listing_id, paused=False)
        published = await publish_order_to_registry(listing, sqlite_client=repository)
    registry_status = published.get("status", "unknown")
    return PauseListingResponse(
        listing_id=listing_id,
        paused=False,
        registry_status=registry_status,
        message=f"Listing resumed and {registry_status} to registry.",
    )


async def create_listing(
    body: generated.ListingCreation, service: ListingService = Depends(_listing_service)
) -> CreateListingResponse:
    creation = body_as(VmCreateListingRequest, body)
    try:
        return await service.create_listing(creation)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ListingSourceAlreadyBound as exc:
        # A conflicting request, not a server fault: the caller asked to
        # publish a source another of its listings already holds. Reported
        # as such so the answer names what to change.
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("[LISTINGS] create unexpected: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


async def close_listing(
    listing_id: str, service: ListingService = Depends(_listing_service)
) -> CloseListingResponse:
    try:
        return await service.close_listing(listing_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except sqlite3.OperationalError as exc:
        # The close did not reach local state, so no registry was told
        # either; the seller can simply retry.
        logger.warning("[LISTINGS] close of %s did not complete: %s", listing_id, exc)
        raise HTTPException(
            status_code=503,
            detail={
                "error": "listing_close_incomplete",
                "hint": "The listing is unchanged; retry the close.",
            },
        ) from exc
    except Exception as exc:
        logger.error("[LISTINGS] close unexpected: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def _settled(outcome: tuple[int, dict[str, Any]], failure: str) -> dict[str, Any]:
    """What the listing service answered, its refusal raised as the status it names."""

    status_code, result = outcome
    if status_code != 200:
        raise HTTPException(status_code=status_code, detail=result.get("error", failure))
    return result


async def refund_listing(
    listing_id: str,
    body: generated.ListingRefund,
    repository: SQLiteClient = Depends(_container.repository),
    service: ListingService = Depends(_listing_service),
) -> RefundResponse:
    if body.buyer_principal != await _durable_buyer(repository, listing_id=listing_id):
        raise HTTPException(
            status_code=403, detail="Refund buyer principal does not match durable ownership"
        )
    return RefundResponse(
        **_settled(
            await service.refund(listing_id=listing_id, payload=body_as(RefundRequest, body)),
            "Refund failed",
        )
    )


async def claim_listing(
    listing_id: str, body: generated.EscrowClaim, service: ListingService = Depends(_listing_service)
) -> ClaimResponse:
    if body.claimant_principal != _container.resolved_marketplace_signer.identity:
        raise HTTPException(
            status_code=403, detail="Claimant principal is not the storefront principal"
        )
    return ClaimResponse(
        **_settled(
            await service.claim(listing_id=listing_id, payload=body_as(ClaimRequest, body)),
            "Claim failed",
        )
    )


async def reclaim_listing(
    listing_id: str,
    body: generated.EscrowReclaim,
    request: Request,
    repository: SQLiteClient = Depends(_container.repository),
    service: ListingService = Depends(_listing_service),
) -> ReclaimResponse:
    durable = await _durable_buyer(repository, listing_id=listing_id, escrow_uid=body.escrow_uid or None)
    if body.payer_principal != durable or admitted_request(request).request.principal != durable:
        raise HTTPException(
            status_code=403, detail="Reclaim payer principal does not match durable ownership"
        )
    return ReclaimResponse(
        **_settled(
            await service.reclaim(listing_id=listing_id, payload=body_as(ReclaimRequest, body)),
            "Reclaim failed",
        )
    )


async def arbitrate_listing(
    listing_id: str, body: generated.Arbitration, service: ListingService = Depends(_listing_service)
) -> ArbitrateResponse:
    return ArbitrateResponse(
        **_settled(
            await service.arbitrate(listing_id=listing_id, payload=body_as(ArbitrateRequest, body)),
            "Arbitrate failed",
        )
    )


async def evaluate_negotiation(
    listing_id: str, body: generated.NegotiationTrial
) -> EvaluateNegotiateResponse:
    """Preview the opening ``negotiate_new`` would receive, writing nothing.

    Runs the negotiation runtime's opening pipeline — decode, opening validation, pause and
    liveness checks, and round-zero policy — and reports a refusal rather than raising it.
    """
    signer = _container.resolved_marketplace_signer
    runtime = _container.resolved_negotiation_runtime
    if signer is None or runtime is None:
        raise HTTPException(status_code=503, detail="storefront negotiation is unavailable")
    controls = NegotiationControlRouteService(
        runtime=runtime,
        repository=_container.resolved_sqlite_client,
        seller_principal=lambda: signer.identity,
    )
    return await controls.evaluate_negotiate(listing_id, body_as(EvaluateNegotiateRequest, body))
