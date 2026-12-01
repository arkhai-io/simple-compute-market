"""Negotiate controller — buyer ↔ seller negotiation protocol.

These buyer-facing protocol endpoints admit the buyer's signed request through
the storefront's admission core. A round moves the thread on, so each is
recorded: an exact retry is answered with the round's recorded outcome and
never dispatched again.
"""

from __future__ import annotations

import logging
from typing import Any

from core_storefront.models.negotiation_models import (
    NegotiateContinueRequest,
    NegotiateContinueResponse,
    NegotiateNewRequest,
    NegotiateNewResponse,
)
from fastapi import APIRouter, Depends, HTTPException
from fastapi_utils.cbv import cbv
from market_authenticated_requests import Admitted
from market_identity import ExactRetry, Identity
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
from market_storefront.admission import BUYER_ROLE, admission, body_resource, path_resource
from market_storefront.utils.config import BASE_URL_OVERRIDE

logger = logging.getLogger(__name__)


def _require_signing_buyer(admitted: Admitted, buyer_principal: Identity) -> None:
    """A round is the named buyer's alone: its signer must be that buyer."""
    if admitted.request.principal != buyer_principal:
        raise HTTPException(
            status_code=403,
            detail="Authenticated buyer principal does not match the request",
        )

router = APIRouter(prefix="/api/v1/negotiate", tags=["negotiate"])


@cbv(router)
class NegotiateController:
    def __init__(
        self,
        db=Depends(lambda: _container.resolved_sqlite_client),
        runtime: NegotiationRuntime = Depends(
            lambda: _container.resolved_negotiation_runtime
        ),
    ) -> None:
        self._db = db
        self._composed_runtime = runtime

    @property
    def _runtime(self) -> NegotiationRuntime:
        # Read by a handler, after its request was admitted, so a caller the
        # storefront refuses learns that before it learns negotiation is down.
        if self._composed_runtime is None:
            raise HTTPException(status_code=503, detail="storefront negotiation is unavailable")
        return self._composed_runtime

    @router.post(
        "/new",
        response_model=NegotiateNewResponse,
        summary="Start a new negotiation",
        description=(
            "Buyer-facing protocol endpoint. Requires the buyer's signed "
            "marketplace request."
        ),
    )
    async def negotiate_new(
        self,
        body: NegotiateNewRequest,
        admitted: Admitted = admission(
            "negotiate_new",
            roles=(BUYER_ROLE,),
            exact_retry=ExactRetry.RECORDED,
            resource=body_resource("listing_id"),
        ),
    ) -> NegotiateNewResponse:
        _require_signing_buyer(admitted, body.buyer_principal)

        base_url = BASE_URL_OVERRIDE or ""
        signer = _container.resolved_marketplace_signer
        if signer is None:
            raise HTTPException(
                status_code=503, detail="storefront identity unavailable"
            )
        try:
            result = await self._runtime.start(
                repository=self._db,
                listing_id=body.listing_id,
                buyer_principal=body.buyer_principal,
                seller_principal=signer.identity,
                actor_principal=admitted.request.principal,
                terms=body.provision_terms,
                proposal=opening_proposal(
                    body.proposal,
                    body.settlement_selection,
                ),
                seller_agent_url=base_url,
                buyer_agent_url=body.buyer_agent_url,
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

    @router.post(
        "/{neg_id}",
        response_model=NegotiateContinueResponse,
        summary="Advance an existing negotiation",
        description=(
            "Buyer-facing protocol endpoint. Requires the buyer's signed "
            "marketplace request."
        ),
    )
    async def negotiate_continue(
        self,
        neg_id: str,
        body: NegotiateContinueRequest,
        admitted: Admitted = admission(
            "negotiate_continue",
            roles=(BUYER_ROLE,),
            exact_retry=ExactRetry.RECORDED,
            resource=path_resource("neg_id"),
        ),
    ) -> NegotiateContinueResponse:
        _require_signing_buyer(admitted, body.buyer_principal)

        if (
            body.action == "counter"
            and body.proposal is None
            and body.settlement_selection is None
        ):
            raise HTTPException(
                status_code=400,
                detail="'proposal' or 'settlement_selection' required for counter",
            )

        try:
            result = await self._runtime.continue_negotiation(
                repository=self._db,
                negotiation_id=neg_id,
                buyer_action=body.action,
                buyer_proposal=opening_proposal(
                    body.proposal,
                    body.settlement_selection,
                ),
                buyer_reason=body.reason,
                buyer_principal=body.buyer_principal,
                actor_principal=admitted.request.principal,
                actor_role="buyer",
            )
        except OfferUnfulfillableError as exc:
            # A buyer's accept on a listing its source no longer supports, or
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
