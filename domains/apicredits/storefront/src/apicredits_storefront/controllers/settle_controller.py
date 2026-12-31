"""The handlers of a deal's settlement: the buyer's settle and its status, the seller's
refund, and the administrator's wait.

Each resolves the seller stage declared for the accepted Agreement's mechanism and answers
what that stage does; mechanism behavior lives in the stage entries.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse
from market_alkahest.escrow_verification import EscrowVerificationError
from market_authenticated_requests import answer
from market_identity import Identity
from market_settlement_runtime import SettlementAdminRouteService, SettlementLookup

import apicredits_storefront.container as container
from apicredits_storefront.generated.models import Settlement, SettlementRefunded, SettlementWait, SettleRequest
from apicredits_storefront.settlement_composition import SELLER_STAGES
from apicredits_storefront.settlement_models import ApiCreditsSettleRequest
from apicredits_storefront.settlement_stages import SettlementRefusal, SettleResult, accepted_agreement

logger = logging.getLogger(__name__)
_settlement_locks: dict[str, asyncio.Lock] = {}


def _accepted_stage(thread: Any) -> tuple[Any, Any]:
    try:
        agreement, _raw = accepted_agreement(thread or {})
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(409, "accepted Agreement is unavailable or invalid") from exc
    stage = SELLER_STAGES.get(agreement.settlement.settlement_schema)
    if stage is None:
        raise HTTPException(400, "unsupported accepted settlement mechanism")
    return agreement, stage


def _require_buyer(request: Request, buyer: Identity) -> None:
    """A settlement is its buyer's to settle and read: another signer is refused."""

    if request.state.authenticated_request.request.principal != buyer:
        raise HTTPException(403, "Request principal is not the settlement's buyer")


async def _context(reference: str, body: ApiCreditsSettleRequest) -> tuple[Any, dict[str, Any]]:
    """The stage of ``body``'s negotiation, and what its settle and status take."""

    composition = container.resolved_settlement_composition
    signer = container.resolved_marketplace_signer
    db = container.resolved_sqlite_client
    if composition is None or signer is None or db is None:
        raise HTTPException(503, "settlement composition is not initialized")
    thread = await db.load_negotiation_thread_row(negotiation_id=body.negotiation_id)
    agreement, stage = _accepted_stage(thread)
    if (
        Identity.model_validate(agreement.buyer) != body.buyer_principal
        or Identity.model_validate(agreement.seller) != signer.identity
    ):
        raise HTTPException(403, "settlement parties differ from accepted Agreement")
    if body.settlement_mechanism not in (None, agreement.settlement.settlement_schema):
        raise HTTPException(400, "settlement mechanism conflicts with accepted Agreement")
    return stage, {
        "db": db,
        "composition": composition,
        "coordinator": container.resolved_settlement_coordinator,
        "reference": reference,
        "body": body,
        "signer": signer,
        "thread": thread,
    }


def _settlement(result: SettleResult) -> JSONResponse:
    return answer(Settlement(**result.payload), status_code=result.status_code)


async def settle_escrow(escrow_uid: str, body: SettleRequest, request: Request) -> JSONResponse:
    _require_buyer(request, body.buyer_principal)
    settle = ApiCreditsSettleRequest.model_validate(body.model_dump(mode="json"))
    stage, context = await _context(escrow_uid, settle)
    lock = _settlement_locks.setdefault(settle.negotiation_id, asyncio.Lock())
    try:
        async with lock:
            result = await stage.settle(**context)
    except SettlementRefusal as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    except (ValueError, EscrowVerificationError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        logger.exception("Settlement is unavailable for %s", settle.negotiation_id)
        raise HTTPException(502, "settlement authority is unavailable") from exc
    return _settlement(result)


async def get_settle_status(escrow_uid: str, request: Request) -> JSONResponse:
    # Payment settlement is keyed by negotiation ID and may have no issuance progress yet;
    # other references resolve through their progress row.
    db = container.resolved_sqlite_client
    row = await db.load_issuance_progress(reference=escrow_uid)
    negotiation_id = str(row["negotiation_id"]) if row is not None else escrow_uid
    thread = await db.load_negotiation_thread_row(negotiation_id=negotiation_id)
    if thread is None:
        raise HTTPException(404, "settlement progress is unavailable")
    buyer = Identity.model_validate(thread["buyer_principal"])
    _require_buyer(request, buyer)
    stage, context = await _context(
        escrow_uid, ApiCreditsSettleRequest(negotiation_id=negotiation_id, buyer_principal=buyer)
    )
    lock = _settlement_locks.setdefault(negotiation_id, asyncio.Lock())
    try:
        async with lock:
            result = await stage.status(**context)
    except SettlementRefusal as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    if result is None:
        raise HTTPException(404, "settlement progress is unavailable")
    # A read answers what it read, whether or not the settlement has ended.
    return answer(Settlement(**result.payload))


async def refund_settlement(negotiation_id: str) -> JSONResponse:
    composition = container.resolved_settlement_composition
    db = container.resolved_sqlite_client
    if composition is None or db is None:
        raise HTTPException(503, "settlement composition is not initialized")
    thread = await db.load_negotiation_thread_row(negotiation_id=negotiation_id)
    if not thread or thread.get("terminal_state") != "success":
        raise HTTPException(404, "accepted negotiation not found")
    _agreement, stage = _accepted_stage(thread)
    # Deliberately not serialized behind an in-flight settle: refund intent and delivery
    # start are ordered by their durable transitions, and a refund must be able to land
    # while issuance is under way.
    try:
        result = await stage.refund(db=db, composition=composition, negotiation_id=negotiation_id)
    except SettlementRefusal as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    return answer(SettlementRefunded(**result.payload), status_code=result.status_code)


async def wait_for_settlement(
    escrow_uid: str, timeout: float | None = Query(default=None, gt=0, le=120)
) -> JSONResponse:
    # The timeout is stated, never defaulted, and the signature covers the query, so the
    # wait the administrator authorized cannot be lengthened.
    if timeout is None:
        raise HTTPException(status_code=400, detail="admin settlement wait requires explicit timeout")
    db = container.resolved_sqlite_client

    async def by_reference(settlement_ref: str) -> Any:
        return await db.load_settlement_evidence_by_ref(settlement_ref=settlement_ref)

    async def by_negotiation(negotiation_id: str) -> Any:
        return await db.load_settlement_evidence(negotiation_id=negotiation_id)

    async def delivery_status(evidence: Any) -> Any:
        # Delivery is credit issuance; a settlement whose issuance has not begun reports its
        # evidence's own status. Pending, verified and refund statuses keep the wait
        # polling; failed evidence ends it, since that settlement will never be delivered.
        progress = await db.load_issuance_progress(reference=evidence.negotiation_id)
        return progress if progress is not None else {"status": evidence.status}

    waited = await SettlementAdminRouteService(
        settlements=SettlementLookup(by_reference=by_reference, by_negotiation=by_negotiation),
        delivery_status=delivery_status,
    ).wait(escrow_uid, timeout=timeout)
    return answer(
        SettlementWait(
            ready=waited["ready"],
            status=waited["status"],
            elapsed_ms=waited["elapsed_ms"],
            last_error=waited.get("last_error"),
        )
    )
