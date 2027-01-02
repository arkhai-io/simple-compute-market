"""Listings controller — full listing lifecycle.

All routes use the /api/v1/ prefix consistently with the rest of the API.
listing_id is always a path parameter (never in the request body).

Route groups
------------
Public read (no auth):
  GET  /api/v1/listings
  GET  /api/v1/listings/{listing_id}

Administrator pause/resume (administrator-signed):
  POST /api/v1/listings/{listing_id}/pause
  POST /api/v1/listings/{listing_id}/resume

Seller lifecycle (signed by the storefront's own seller principal):
  POST /api/v1/listings/create
  POST /api/v1/listings/{listing_id}/close
  POST /api/v1/listings/{listing_id}/refund
  POST /api/v1/listings/{listing_id}/claim
  POST /api/v1/listings/{listing_id}/arbitrate

Buyer reclaim (signed by the listing's durable buyer):
  POST /api/v1/listings/{listing_id}/reclaim

Administrator evaluation (administrator-signed, no side effects):
  POST /api/v1/admin/listings/{listing_id}/evaluate-negotiate

Every signed route admits through the storefront's admission core; each write
is recorded, so an exact retry is answered with its recorded outcome.
"""

from __future__ import annotations

import logging
import sqlite3

from market_storefront.services.listing_service import (
    ListingSourceAlreadyBound,
)
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi_utils.cbv import cbv
from market_authenticated_requests import Admitted
from market_capacity_publication import ResumeDue
from market_identity import ExactRetry, Identity
from market_storefront_kit import NegotiationControlRouteService
from pydantic import ValidationError

import market_storefront.container as _container
from market_storefront.admission import (
    ADMIN_ROLE,
    BUYER_ROLE,
    SELLER_ROLE,
    admission,
    path_resource,
)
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
from market_storefront.models.listing_models import VmCreateListingRequest
from market_storefront.services.publication_service import (
    reopen_order,
    resume_open_order,
)
from market_storefront.services.publication_permissions import (
    apply_due_before_resume,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["listings"])
admin_router = APIRouter(prefix="/api/v1/admin/listings", tags=["admin-listings"])

_LISTING = path_resource("listing_id")


def _closed_by_reconciliation(closed_by: str | None) -> HTTPException:
    """The conflict a resume of a listing reconciliation closed gives."""
    return HTTPException(
        status_code=409,
        detail={
            "error": "listing_closed_by_reconciliation",
            "closed_by": closed_by,
            "hint": (
                "Its source does not currently support this listing; it "
                "reopens when the source does."
            ),
        },
    )


def _seller_write(operation: str):  # type: ignore[no-untyped-def]
    return admission(operation, roles=(SELLER_ROLE,), exact_retry=ExactRetry.RECORDED, resource=_LISTING)


def _admin_write(operation: str):  # type: ignore[no-untyped-def]
    return admission(operation, roles=(ADMIN_ROLE,), exact_retry=ExactRetry.RECORDED, resource=_LISTING)


async def _durable_buyer(db, *, listing_id: str, escrow_uid: str | None = None) -> Identity:  # type: ignore[no-untyped-def]
    """The buyer that durably owns the listing's escrow, by its negotiation."""
    escrow = (
        await db.load_escrow(escrow_uid=escrow_uid)
        if escrow_uid
        else await db.load_primary_escrow_for_listing(listing_id=listing_id)
    )
    if not escrow:
        raise HTTPException(status_code=409, detail="Listing has no durable buyer ownership record")
    thread = await db.load_negotiation_thread_row(negotiation_id=str(escrow["negotiation_id"]))
    if not thread or str(thread.get("our_listing_id") or "") != listing_id:
        raise HTTPException(status_code=403, detail="Escrow does not belong to this listing")
    try:
        return Identity.model_validate(thread["buyer_principal"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail="Durable buyer principal is malformed") from exc


# ---------------------------------------------------------------------------
# Public read endpoints
# ---------------------------------------------------------------------------


@cbv(router)
class ListingsController:
    def __init__(
        self,
        db=Depends(lambda: _container.resolved_sqlite_client),
        listing_svc=Depends(lambda: _container.resolved_listing_service),
    ) -> None:
        self._db = db
        self._listing_svc = listing_svc

    @router.get(
        "/listings",
        response_model=ListingListResponse,
        summary="List local listings (resource enumeration, not discovery)",
        description=(
            "Enumerates the seller's own listing resources.  Discovery vocabulary "
            "(gpu_model, region, token, etc.) moved to registries with milestone "
            "(a1b) — query `/filter-spec` and `/listings` on a registry for that."
        ),
    )
    async def list_listings(
        self,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: str | None = Query(default=None),
        paused: bool | None = Query(default=None),
    ) -> ListingListResponse:
        listings = await self._db.list_listings(
            status=status,
            paused=paused,
            limit=limit,
            offset=offset,
        )
        return ListingListResponse(
            listings=listings,
            count=len(listings),
            limit=limit,
            offset=offset,
        )

    @router.get(
        "/listings/{listing_id}",
        response_model=ListingResponse,
        summary="Get a single listing",
    )
    async def get_listing(self, listing_id: str) -> ListingResponse:
        row = await self._db.load_listing(listing_id=listing_id)
        if not row:
            raise HTTPException(
                status_code=404, detail=f"Listing {listing_id} not found"
            )
        if "paused" not in row:
            row["paused"] = False
        return ListingResponse(**row)

    @router.post(
        "/listings/{listing_id}/pause",
        response_model=PauseListingResponse,
        summary="Pause a listing (admin)",
    )
    async def pause_listing(
        self, listing_id: str, _admitted: Admitted = _admin_write("admin_pause_listing")
    ) -> PauseListingResponse:
        row = await self._db.load_listing(listing_id=listing_id)
        if not row:
            raise HTTPException(
                status_code=404, detail=f"Listing {listing_id} not found"
            )
        await self._db.set_listing_paused(listing_id=listing_id, paused=True)
        return PauseListingResponse(
            listing_id=listing_id,
            paused=True,
            message="Listing paused. New negotiations will receive 503.",
        )

    @router.post(
        "/listings/{listing_id}/resume",
        response_model=PauseListingResponse,
        summary="Resume a listing and publish to registry (admin)",
    )
    async def resume_listing(
        self, listing_id: str, _admitted: Admitted = _admin_write("admin_resume_listing")
    ) -> PauseListingResponse:
        row = await self._db.load_listing(listing_id=listing_id)
        if not row:
            raise HTTPException(
                status_code=404, detail=f"Listing {listing_id} not found"
            )

        from arkhai_vms_listings.models import Listing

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
                raise _closed_by_reconciliation(closed_by)
        # What the storefront would withdraw is applied first, so that nothing
        # withdrawn is sent, and a listing it closes is refused unresumed.
        due = await apply_due_before_resume(listing_id, sqlite_client=self._db)
        if due is ResumeDue.CLOSED:
            raise _closed_by_reconciliation("reconciliation")
        if due is ResumeDue.NARROWED:
            row = await self._db.load_listing(listing_id=listing_id)
            listing = Listing.model_validate(row)

        if row.get("status") == "closed":
            publish_result = await reopen_order(listing, sqlite_client=self._db)
            if publish_result.get("status") == "withdrawn":
                # Withdrawn since it was judged: apply the close now due.
                await apply_due_before_resume(listing_id, sqlite_client=self._db)
                raise _closed_by_reconciliation("reconciliation")
        else:
            publish_result = await resume_open_order(
                listing, row, sqlite_client=self._db
            )
        registry_status = publish_result.get("status", "unknown")
        return PauseListingResponse(
            listing_id=listing_id,
            paused=False,
            registry_status=registry_status,
            message=f"Listing resumed and {registry_status} to registry.",
        )

    @router.post(
        "/listings/create",
        response_model=CreateListingResponse,
        summary="Create a new listing (seller auth)",
    )
    async def create_listing(
        self,
        body: VmCreateListingRequest,
        _admitted: Admitted = admission(
            "create_listing", roles=(SELLER_ROLE,), exact_retry=ExactRetry.RECORDED
        ),
    ) -> CreateListingResponse:
        try:
            result = await self._listing_svc.create_listing(body)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except ListingSourceAlreadyBound as exc:
            # A conflicting request, not a server fault: the caller asked to
            # publish a source another of its listings already holds. Reported
            # as such so the answer names what to change.
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception as exc:
            logger.error("[LISTINGS] create unexpected: %s", exc, exc_info=True)
            raise HTTPException(status_code=500, detail=str(exc))
        return result

    @router.post(
        "/listings/{listing_id}/close",
        response_model=CloseListingResponse,
        summary="Close a listing (seller auth)",
    )
    async def close_listing(
        self, listing_id: str, _admitted: Admitted = _seller_write("close_listing")
    ) -> CloseListingResponse:
        try:
            result = await self._listing_svc.close_listing(listing_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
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
            raise HTTPException(status_code=500, detail=str(exc))
        return result

    @router.post(
        "/listings/{listing_id}/refund",
        response_model=RefundResponse,
        summary="Direct token refund to buyer (seller auth)",
    )
    async def refund(
        self,
        listing_id: str,
        body: RefundRequest,
        _admitted: Admitted = _seller_write("refund_listing"),
    ) -> RefundResponse:
        if body.buyer_principal != await _durable_buyer(self._db, listing_id=listing_id):
            raise HTTPException(
                status_code=403, detail="Refund buyer principal does not match durable ownership"
            )
        status_code, result = await self._listing_svc.refund(
            listing_id=listing_id, payload=body
        )
        if status_code != 200:
            raise HTTPException(
                status_code=status_code, detail=result.get("error", "Refund failed")
            )
        return RefundResponse(**result)

    @router.post(
        "/listings/{listing_id}/claim",
        response_model=ClaimResponse,
        summary="Seller claims on-chain escrow (seller auth)",
    )
    async def claim(
        self,
        listing_id: str,
        body: ClaimRequest,
        _admitted: Admitted = _seller_write("claim_listing"),
    ) -> ClaimResponse:
        if body.claimant_principal != _container.resolved_marketplace_signer.identity:
            raise HTTPException(
                status_code=403, detail="Claimant principal is not the storefront principal"
            )
        status_code, result = await self._listing_svc.claim(
            listing_id=listing_id, payload=body
        )
        if status_code != 200:
            raise HTTPException(
                status_code=status_code, detail=result.get("error", "Claim failed")
            )
        return ClaimResponse(**result)

    @router.post(
        "/listings/{listing_id}/reclaim",
        response_model=ReclaimResponse,
        summary="Buyer reclaims expired escrow (buyer auth)",
    )
    async def reclaim(
        self,
        listing_id: str,
        body: ReclaimRequest,
        admitted: Admitted = admission(
            "reclaim_listing", roles=(BUYER_ROLE,), exact_retry=ExactRetry.RECORDED, resource=_LISTING
        ),
    ) -> ReclaimResponse:
        durable = await _durable_buyer(
            self._db, listing_id=listing_id, escrow_uid=body.escrow_uid or None
        )
        if body.payer_principal != durable or admitted.request.principal != durable:
            raise HTTPException(
                status_code=403, detail="Reclaim payer principal does not match durable ownership"
            )
        status_code, result = await self._listing_svc.reclaim(
            listing_id=listing_id, payload=body
        )
        if status_code != 200:
            raise HTTPException(
                status_code=status_code, detail=result.get("error", "Reclaim failed")
            )
        return ReclaimResponse(**result)

    @router.post(
        "/listings/{listing_id}/arbitrate",
        response_model=ArbitrateResponse,
        summary="Oracle arbitration (seller auth)",
    )
    async def arbitrate(
        self,
        listing_id: str,
        body: ArbitrateRequest,
        _admitted: Admitted = _seller_write("arbitrate_listing"),
    ) -> ArbitrateResponse:
        status_code, result = await self._listing_svc.arbitrate(
            listing_id=listing_id, payload=body
        )
        if status_code != 200:
            raise HTTPException(
                status_code=status_code, detail=result.get("error", "Arbitrate failed")
            )
        return ArbitrateResponse(**result)


# ---------------------------------------------------------------------------
# Admin evaluation endpoints (no side effects)
# ---------------------------------------------------------------------------


@cbv(admin_router)
class AdminListingsController:
    def __init__(
        self,
        listing_svc=Depends(lambda: _container.resolved_listing_service),
    ) -> None:
        self._listing_svc = listing_svc

    @admin_router.post(
        "/{listing_id}/evaluate-negotiate",
        response_model=EvaluateNegotiateResponse,
        summary="What would the negotiation strategy decide for this buyer listing_resource? (no side effects)",
    )
    async def evaluate_negotiate(
        self,
        listing_id: str,
        body: EvaluateNegotiateRequest,
        _admitted: Admitted = admission(
            "admin_evaluate_negotiation",
            roles=(ADMIN_ROLE,),
            exact_retry=ExactRetry.RERUN,
            resource=_LISTING,
        ),
    ) -> EvaluateNegotiateResponse:
        """Preview the opening ``negotiate/new`` would receive, writing nothing.

        Runs the negotiation runtime's opening pipeline — decode, opening
        validation, pause and liveness checks, and round-zero policy — and
        reports a refusal rather than raising it.
        """
        signer = _container.resolved_marketplace_signer
        runtime = _container.resolved_negotiation_runtime
        if signer is None or runtime is None:
            raise HTTPException(
                status_code=503, detail="storefront negotiation is unavailable"
            )
        controls = NegotiationControlRouteService(
            runtime=runtime,
            repository=_container.resolved_sqlite_client,
            seller_principal=lambda: signer.identity,
        )
        return await controls.evaluate_negotiate(listing_id, body)
