"""The buyer's handlers of a negotiation: its opening and each round after it."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from core_storefront.models.negotiation_models import NegotiateContinueResponse, NegotiateNewResponse
from fastapi import Depends, HTTPException, Request
from market_identity import Identity
from market_negotiation_runtime import (
    NegotiationRuntime,
    NegotiationUnavailableError,
    OfferUnfulfillableError,
    StorefrontPausedError,
)
from market_storefront_kit import opening_proposal
from pydantic import ValidationError

import apicredits_storefront.container as _container
from apicredits_storefront.controllers.bodies import market_selection, market_terms, stated
from apicredits_storefront.generated.models import NegotiationOpening, NegotiationRound, RoundProposal
from apicredits_storefront.utils.config import BASE_URL_OVERRIDE

logger = logging.getLogger(__name__)


def _runtime() -> NegotiationRuntime:
    """The runtime the lifespan composed, read per request."""

    runtime = _container.resolved_negotiation_runtime
    if runtime is None:
        raise RuntimeError("the negotiation runtime is not resolved")
    return runtime


def _seller_principal() -> Identity:
    signer = _container.resolved_marketplace_signer
    if signer is None:
        raise HTTPException(status_code=503, detail="storefront is not initialized")
    return signer.identity


def _require_buyer(request: Request, buyer_principal: Identity) -> Identity:
    """A negotiation is the buyer's it names: another signer is refused."""

    signer: Identity = request.state.authenticated_request.request.principal
    if signer != buyer_principal:
        raise HTTPException(status_code=403, detail="Request principal is not the negotiation's buyer")
    return signer


def round_proposal(proposal: RoundProposal | None) -> dict[str, Any] | None:
    """A round's proposal as the runtime reads it: the members it states, and the market's terms."""

    if proposal is None:
        return None
    fields = proposal.model_dump(mode="json", exclude_unset=True)
    if stated(proposal.provision_terms) is not None:
        fields["provision_terms"] = market_terms(proposal.provision_terms)
    return fields


def _source_unavailable(exc: NegotiationUnavailableError) -> HTTPException:
    """The listing's source could not be confirmed; nothing is known to be wrong, so a
    retry may succeed."""

    return HTTPException(
        status_code=503,
        detail={
            "error": "listing_source_unavailable",
            "reason": exc.reason,
            "listing_id": exc.listing_id,
            "hint": "The seller could not confirm the listing; retry later.",
        },
    )


async def negotiate_new(
    body: NegotiationOpening, request: Request, runtime: NegotiationRuntime = Depends(_runtime)
) -> NegotiateNewResponse:
    buyer = _require_buyer(request, body.buyer_principal)
    seller_principal = _seller_principal()
    try:
        result = await runtime.start(
            repository=_container.resolved_sqlite_client,
            listing_id=body.listing_id,
            buyer_principal=body.buyer_principal,
            seller_principal=seller_principal,
            actor_principal=buyer,
            terms=market_terms(body.provision_terms),
            proposal=opening_proposal(stated(body.proposal), market_selection(stated(body.settlement_selection))),
            seller_agent_url=BASE_URL_OVERRIDE or "",
            buyer_agent_url=body.buyer_agent_url,
        )
    except StorefrontPausedError as exc:
        raise HTTPException(
            status_code=503,
            detail={"error": "paused", "reason": exc.reason, "hint": "Storefront or listing is paused."},
        ) from exc
    except OfferUnfulfillableError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "offer_unfulfillable",
                "reason": exc.reason,
                "listing_id": exc.listing_id,
                "hint": (
                    "Seller refused: listing is closed, the quota cannot cover the requested "
                    "quantity, or the key claim was rejected. See `reason`."
                ),
            },
        ) from exc
    except NegotiationUnavailableError as exc:
        raise _source_unavailable(exc) from exc
    except ValidationError as exc:
        raise HTTPException(
            status_code=400, detail={"error": "incompatible_provision_terms", "reason": str(exc)}
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("[NEGOTIATE/new] %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    # Building the answer has its own handler. Escaping every `except`, a
    # `ValidationError` here would be answered 500 through `uvicorn.error`, a logger the
    # storefront does not route to stdout, and leave no traceback in the container's logs.
    # The handler above maps one to a 400 about the buyer's terms, which would blame the
    # caller for a defect on this side.
    try:
        return NegotiateNewResponse(**result)
    except Exception as exc:
        logger.error("[NEGOTIATE/new] response does not satisfy NegotiateNewResponse: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


async def _require_pinned_selection(neg_id: str, selection: Any) -> None:
    """An acceptance may repeat the settlement the opening selected, and select no other."""

    thread = await _container.resolved_sqlite_client.load_negotiation_thread_row(negotiation_id=neg_id)
    opening = thread.get("buyer_escrow_proposal") if isinstance(thread, Mapping) else None
    pinned = opening.get("settlement_selection") if isinstance(opening, Mapping) else None
    if not isinstance(selection, Mapping) or not isinstance(pinned, Mapping) or dict(selection) != dict(pinned):
        raise HTTPException(
            status_code=409, detail="opening settlement selection cannot change during negotiation"
        )


async def negotiate_continue(
    neg_id: str, body: NegotiationRound, request: Request, runtime: NegotiationRuntime = Depends(_runtime)
) -> NegotiateContinueResponse:
    buyer = _require_buyer(request, body.buyer_principal)
    seller_principal = _seller_principal()
    action = body.action.value
    proposal = opening_proposal(
        round_proposal(stated(body.proposal)), market_selection(stated(body.settlement_selection))
    )
    if action == "counter" and proposal is None:
        raise HTTPException(status_code=400, detail="'proposal' required for counter")
    selection = proposal.get("settlement_selection") if proposal is not None else None
    if action == "accept" and selection is not None:
        await _require_pinned_selection(neg_id, selection)

    try:
        result = await runtime.continue_negotiation(
            repository=_container.resolved_sqlite_client,
            negotiation_id=neg_id,
            buyer_action=action,
            buyer_proposal=proposal,
            buyer_reason=stated(body.reason),
            buyer_principal=body.buyer_principal,
            actor_principal=buyer,
            actor_role="buyer",
            seller_principal=seller_principal,
        )
    except OfferUnfulfillableError as exc:
        # A buyer's accept on a listing its source does not support, or whose capacity
        # is taken.
        raise HTTPException(
            status_code=409,
            detail={"error": "offer_unfulfillable", "reason": exc.reason, "listing_id": exc.listing_id},
        ) from exc
    except NegotiationUnavailableError as exc:
        raise _source_unavailable(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("[NEGOTIATE/%s] %s", neg_id, exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return NegotiateContinueResponse(**result)
