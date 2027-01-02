"""The buyer's handlers of a negotiation: its opening and each round after it."""

from __future__ import annotations

import logging

from core_storefront.models.negotiation_models import (
    NegotiateContinueRequest,
    NegotiateContinueResponse,
    NegotiateNewRequest,
    NegotiateNewResponse,
)
from fastapi import Depends, HTTPException, Request
from market_authenticated_requests import body_as
from market_identity import Identity
from market_storefront_kit import opening_proposal
from market_negotiation_runtime import (
    NegotiationUnavailableError,
    NegotiationRuntime,
    OfferUnfulfillableError,
    StorefrontPausedError,
)
from market_policy.scalar_policies import NegotiationAmountError
from pydantic import ValidationError

import market_storefront.container as _container
from market_storefront.admission import admitted_request
from market_storefront.generated.models import NegotiationOpening, NegotiationRound
from market_storefront.utils.config import BASE_URL_OVERRIDE
from market_storefront.utils.sqlite_client import SQLiteClient

logger = logging.getLogger(__name__)


def _runtime() -> NegotiationRuntime:
    """The runtime the lifespan composed, read once a request was admitted, so a caller the
    storefront refuses learns that before it learns negotiation is down."""

    runtime = _container.resolved_negotiation_runtime
    if runtime is None:
        raise HTTPException(status_code=503, detail="storefront negotiation is unavailable")
    return runtime


def _require_buyer(request: Request, buyer_principal: Identity) -> Identity:
    """A negotiation is the buyer's it names: another signer is refused."""

    signer = admitted_request(request).request.principal
    if signer != buyer_principal:
        raise HTTPException(
            status_code=403,
            detail="Authenticated buyer principal does not match the request",
        )
    return signer


async def negotiate_new(
    body: NegotiationOpening, request: Request, repository: SQLiteClient = Depends(_container.repository)
) -> NegotiateNewResponse:
    opening = body_as(NegotiateNewRequest, body)
    buyer = _require_buyer(request, opening.buyer_principal)
    base_url = BASE_URL_OVERRIDE or ""
    signer = _container.resolved_marketplace_signer
    if signer is None:
        raise HTTPException(
            status_code=503, detail="storefront identity unavailable"
        )
    runtime = _runtime()
    try:
        result = await runtime.start(
            repository=repository,
            listing_id=opening.listing_id,
            buyer_principal=opening.buyer_principal,
            seller_principal=signer.identity,
            actor_principal=buyer,
            terms=opening.provision_terms,
            proposal=opening_proposal(
                opening.proposal,
                opening.settlement_selection,
            ),
            seller_agent_url=base_url,
            buyer_agent_url=opening.buyer_agent_url,
        )
    except StorefrontPausedError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "paused",
                "reason": exc.reason,
                "hint": "Storefront or listing is paused; use admin API to advance or resume",
            },
        )
    except OfferUnfulfillableError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "offer_unfulfillable",
                "reason": exc.reason,
                "listing_id": exc.listing_id,
                "hint": (
                    "Seller refused: listing is not in a state that can accept "
                    "new negotiations, its source no longer declares what it "
                    "publishes, or no matching compute is currently "
                    "available. Try a different listing."
                ),
            },
        )
    except NegotiationUnavailableError as exc:
        # The listing's source could not be confirmed; nothing is known to be
        # wrong, so a retry may succeed.
        raise HTTPException(
            status_code=503,
            detail={
                "error": "listing_source_unavailable",
                "reason": exc.reason,
                "listing_id": exc.listing_id,
                "hint": "The seller could not confirm the listing; retry later.",
            },
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "incompatible_provision_terms",
                "reason": str(exc),
            },
        )
    except NegotiationAmountError as exc:
        # Before the generic ValueError below, which answers 404: a
        # malformed amount is the buyer's body disagreeing with the
        # uint256 contract, not a missing listing. Amounts travel as
        # non-negative decimal-digit strings; a float, a negative, or a
        # boolean is refused rather than rounded into a different deal.
        raise HTTPException(
            status_code=400,
            detail={
                "error": "invalid_proposal_amount",
                "reason": str(exc),
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        logger.error("[NEGOTIATE/new] %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))
    return NegotiateNewResponse(**result)


async def negotiate_continue(
    neg_id: str,
    body: NegotiationRound,
    request: Request,
    repository: SQLiteClient = Depends(_container.repository),
) -> NegotiateContinueResponse:
    turn = body_as(NegotiateContinueRequest, body)
    buyer = _require_buyer(request, turn.buyer_principal)

    if (
        turn.action == "counter"
        and turn.proposal is None
        and turn.settlement_selection is None
    ):
        raise HTTPException(
            status_code=400,
            detail="'proposal' or 'settlement_selection' required for counter",
        )

    runtime = _runtime()
    try:
        result = await runtime.continue_negotiation(
            repository=repository,
            negotiation_id=neg_id,
            buyer_action=turn.action,
            buyer_proposal=opening_proposal(
                turn.proposal,
                turn.settlement_selection,
            ),
            buyer_reason=turn.reason,
            buyer_principal=turn.buyer_principal,
            actor_principal=buyer,
            actor_role="buyer",
        )
    except OfferUnfulfillableError as exc:
        # A buyer's accept on a listing its source does not support now, or
        # whose capacity is taken.
        raise HTTPException(
            status_code=409,
            detail={
                "error": "offer_unfulfillable",
                "reason": exc.reason,
                "listing_id": exc.listing_id,
            },
        )
    except NegotiationUnavailableError as exc:
        # The listing's source could not be confirmed; nothing is known to be
        # wrong, so a retry may succeed.
        raise HTTPException(
            status_code=503,
            detail={
                "error": "listing_source_unavailable",
                "reason": exc.reason,
                "listing_id": exc.listing_id,
                "hint": "The seller could not confirm the listing; retry later.",
            },
        )
    except NegotiationAmountError as exc:
        # Before the generic ValueError below, which answers 404: a
        # malformed amount is the buyer's body disagreeing with the
        # uint256 contract, not a missing listing. Amounts travel as
        # non-negative decimal-digit strings; a float, a negative, or a
        # boolean is refused rather than rounded into a different deal.
        raise HTTPException(
            status_code=400,
            detail={
                "error": "invalid_proposal_amount",
                "reason": str(exc),
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        logger.error("[NEGOTIATE/%s] %s", neg_id, exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))
    return NegotiateContinueResponse(**result)
