"""The handlers of a deal's settlement: the buyer's settle and its status, the seller's
refund, and the administrator's checks and wait."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable
from typing import Any

from compute_delivery import SITE_ERRORS, AccessRefused, site_reason
from market_core.schemas import settlement_option_schema
from core_storefront.models.settle_models import (
    EvaluateSettleRequest,
    EvaluateSettleResponse,
    RefundSettlementResponse,
    SettleResponse,
    SettleStatusResponse,
    SettleWaitResponse,
    VerifyEscrowRequest,
    VerifyEscrowResponse,
)
from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from market_authenticated_requests import body_as
from market_identity import Identity
from market_settlement_runtime import (
    SettlementAdminRouteError,
    SettlementAdminRouteService,
    SettlementLookup,
)
from market_storefront_kit import LifecycleRouteError, refuse_introduction_settle

import market_storefront.container as _container
from market_storefront import delivery_ports
from market_storefront.admission import admitted_request
from market_storefront.generated import models as generated
from market_storefront.models.settle_models import (
    VmPaymentsSettleRequest,
    VmSettleRequest,
)
from market_storefront.services.admin_settle_service import AdminSettleService
from market_storefront.settlement_composition import serialize_settlement_job
from market_storefront.utils.sqlite_client import SQLiteClient

logger = logging.getLogger(__name__)

#: Why a deal settled by introduction has nothing to settle; VM's one such
#: mechanism is contact exchange.
SETTLED_BY_INTRODUCTION = "a contact exchange completes by introduction, not settlement"


def _require_buyer(request: Request, buyer: Identity) -> None:
    """A settlement is its Agreement's buyer's alone."""
    if admitted_request(request).request.principal != buyer:
        raise HTTPException(
            status_code=403,
            detail="Authenticated buyer principal does not match the request",
        )


async def _with_credentials(
    payload: dict[str, Any], negotiation_id: str | None, *, refuse_after_end: bool = False,
) -> dict[str, Any]:
    """``payload`` with its access part read live: the deal's tenant credentials.

    The credentials are read through the delivery path's access check, never
    from storage, so they appear only while the deal is available and started
    and no end is admitted. With ``refuse_after_end`` — an exact retry of the
    status read, whose earlier answer an end has made ungivable — a refusal
    because delivery ended refuses the request; otherwise the answer goes out
    without credentials. A fulfillment result provisioning cannot serve now
    leaves the answer without credentials for the buyer's next read.
    """
    answer = {key: value for key, value in payload.items() if key != "tenant_credentials"}
    if not negotiation_id:
        return answer
    try:
        credentials = await delivery_ports.read_vm_credentials(
            _container.resolved_sqlite_client, negotiation_id,
        )
    except AccessRefused as exc:
        if refuse_after_end and exc.reason == "ended":
            raise HTTPException(
                status_code=410, detail="delivery has ended; no credential is disclosed",
            ) from exc
        return answer
    except SITE_ERRORS as exc:
        logger.warning("[SETTLE] credentials for %s are unavailable now: %s", negotiation_id, site_reason(exc))
        return answer
    if credentials:
        answer["tenant_credentials"] = credentials
    return answer


async def settle_escrow(
    escrow_uid: str,
    body: generated.SettleRequest,
    request: Request,
    repository: SQLiteClient = Depends(_container.repository),
) -> JSONResponse:
    # Which mechanism settles is read from what the request states: only an escrow's
    # settlement names the address that funded it.
    settle: VmSettleRequest | VmPaymentsSettleRequest = body_as(
        VmSettleRequest if "buyer_evm_address" in body.model_fields_set else VmPaymentsSettleRequest,
        body,
    )
    thread = await repository.load_negotiation_thread_row(
        negotiation_id=settle.negotiation_id
    )
    if not isinstance(thread, dict) or thread.get("terminal_state") != "success":
        raise HTTPException(
            status_code=404, detail="accepted negotiation not found"
        )
    persisted_negotiation_id = str(thread.get("negotiation_id") or "")
    if persisted_negotiation_id and persisted_negotiation_id != settle.negotiation_id:
        raise HTTPException(
            status_code=403,
            detail="settlement negotiation does not match persisted binding",
        )
    try:
        persisted_buyer = Identity.model_validate(thread.get("buyer_principal"))
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=409, detail="accepted negotiation has no valid buyer owner"
        ) from exc
    if settle.buyer_principal != persisted_buyer:
        raise HTTPException(
            status_code=403, detail="settlement buyer does not match persisted owner"
        )
    _require_buyer(request, persisted_buyer)
    agreement_raw = thread.get("agreement_bytes")
    agreement = json.loads(agreement_raw) if isinstance(agreement_raw, bytes) else {}
    selected = agreement.get("settlement") or {}
    composition = _container.resolved_settlement_composition
    if composition is None:
        raise HTTPException(status_code=503, detail="settlement runtime is unavailable")
    try:
        stage = composition.seller_stages[settlement_option_schema(selected)]
    except KeyError as exc:
        raise HTTPException(status_code=400, detail="accepted settlement mechanism is unsupported") from exc
    try:
        refuse_introduction_settle(
            completes_outside_settlement=stage.completes_outside_settlement,
            reason=SETTLED_BY_INTRODUCTION,
        )
    except LifecycleRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    started = await stage.start(
        reference=escrow_uid, body=settle, thread=thread,
        composition=composition, db=repository, configured_chains=_container,
    )
    if isinstance(started, JSONResponse):
        # The stage answered whole. Only an acknowledgement's access part is
        # read live; a refusal has none.
        if started.status_code >= 400:
            return started
        return JSONResponse(
            content=await _with_credentials(json.loads(started.body), settle.negotiation_id),
            status_code=started.status_code,
        )
    result, persisted_buyer = started
    serialized = (
        serialize_settlement_job(result)
        if "created_at" in result
        else {
            "escrow_uid": result.get("escrow_uid"),
            "negotiation_id": result.get("negotiation_id"),
            "status": result.get("status"),
        }
    )
    serialized["buyer_principal"] = persisted_buyer.model_dump(mode="json")
    serialized["seller_principal"] = composition.local_principal.model_dump(
        mode="json"
    )
    status_code = 200 if result.get("status") in ("ready", "failed") else 202
    return JSONResponse(
        content=await _with_credentials(serialized, settle.negotiation_id),
        status_code=status_code,
    )


async def get_settle_status(
    escrow_uid: str, request: Request, repository: SQLiteClient = Depends(_container.repository)
) -> SettleStatusResponse:
    job = await repository.load_vm_settlement_job(reference=escrow_uid)
    if not job:
        raise HTTPException(
            status_code=404, detail=f"No settlement job for escrow {escrow_uid}"
        )
    thread = await repository.load_negotiation_thread_row(
        negotiation_id=job.get("negotiation_id")
    )
    buyer_principal = Identity.model_validate((thread or {}).get("buyer_principal"))
    _require_buyer(request, buyer_principal)
    # A credential read: an exact retry reads again rather than replaying
    # the earlier answer, so after an end it is refused.
    serialized = serialize_settlement_job(job)
    serialized["buyer_principal"] = buyer_principal.model_dump(mode="json")
    serialized["seller_principal"] = (
        _container.resolved_marketplace_signer.identity.model_dump(mode="json")
    )
    return SettleStatusResponse(**await _with_credentials(
        serialized, job.get("negotiation_id"), refuse_after_end=admitted_request(request).exact_retry,
    ))


def _checks(db: SQLiteClient = Depends(_container.repository)) -> SettlementAdminRouteService:
    """The administrator's checks of a settlement, over what the lifespan resolved."""

    trials = AdminSettleService(
        sqlite_client=db,
        alkahest_clients=_container.resolved_alkahest_clients,
    )

    async def verify(escrow_uid: str, request):
        try:
            return await trials.verify_escrow_dry_run(
                escrow_uid=escrow_uid, **dict(request)
            )
        except ValueError as exc:
            raise LookupError(str(exc)) from exc

    async def preview(escrow_uid: str, request):
        try:
            return await trials.evaluate_settle_dry_run(
                escrow_uid=escrow_uid, **dict(request)
            )
        except ValueError as exc:
            raise LookupError(str(exc)) from exc

    async def by_reference(settlement_ref: str):
        return await db.load_vm_settlement_evidence_by_ref(
            settlement_ref=settlement_ref
        )

    async def by_negotiation(negotiation_id: str):
        return await db.load_vm_settlement_evidence(negotiation_id=negotiation_id)

    async def delivery_status(evidence):
        return await db.load_vm_delivery_status(evidence=evidence)

    return SettlementAdminRouteService(
        verify=verify,
        preview_fulfillment=preview,
        settlements=SettlementLookup(
            by_reference=by_reference, by_negotiation=by_negotiation
        ),
        delivery_status=delivery_status,
    )


async def _routed(call: Awaitable[dict[str, Any]]) -> dict[str, Any]:
    try:
        return await call
    except SettlementAdminRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def verify_escrow(
    escrow_uid: str,
    body: generated.EscrowVerification,
    checks: SettlementAdminRouteService = Depends(_checks),
) -> VerifyEscrowResponse:
    """Read the escrow from chain and confirm it funds the named deal's committed plan.

    No DB writes. Returns valid=True/False.
    """
    result = await _routed(
        checks.verify(escrow_uid, body_as(VerifyEscrowRequest, body).model_dump(mode="python"))
    )
    return VerifyEscrowResponse(**result)


async def evaluate_settlement(
    escrow_uid: str,
    body: generated.SettlementTrial,
    checks: SettlementAdminRouteService = Depends(_checks),
) -> EvaluateSettleResponse:
    """Resolve a host from inventory and build the provisioning job spec.

    No chain reads, no DB writes.
    """
    result = await _routed(
        checks.evaluate(escrow_uid, body_as(EvaluateSettleRequest, body).model_dump(mode="python"))
    )
    return EvaluateSettleResponse(**result)


async def wait_for_settlement(
    escrow_uid: str,
    timeout: float = Query(default=60.0, gt=0, le=120),
    checks: SettlementAdminRouteService = Depends(_checks),
) -> SettleWaitResponse:
    """Answer once the delivery ``escrow_uid`` names, by its settlement reference or else
    its negotiation, is terminal or ``timeout`` seconds have passed."""
    waited = await checks.wait(escrow_uid, timeout=timeout)
    return SettleWaitResponse(
        ready=waited["ready"],
        status=waited["status"],
        provisioning_job_id=waited.get("provisioning_job_id"),
        fulfillment_id=waited.get("fulfillment_id"),
        elapsed_ms=waited["elapsed_ms"],
        last_error=waited.get("last_error"),
    )


async def refund_settlement(
    negotiation_id: str, repository: SQLiteClient = Depends(_container.repository)
) -> JSONResponse:
    thread = await repository.load_negotiation_thread_row(negotiation_id=negotiation_id)
    if not isinstance(thread, dict) or thread.get("terminal_state") != "success":
        raise HTTPException(status_code=404, detail="accepted negotiation not found")
    agreement_raw = thread.get("agreement_bytes")
    agreement = json.loads(agreement_raw) if isinstance(agreement_raw, bytes) else {}
    composition = _container.resolved_settlement_composition
    if composition is None:
        raise HTTPException(status_code=503, detail="settlement runtime is unavailable")
    stage = composition.seller_stages.get(settlement_option_schema(agreement.get("settlement") or {}))
    refund = getattr(stage, "refund", None)
    if refund is None:
        # A mechanism whose seller entry has no refund operation refunds
        # through its own path (an Alkahest deal through its listing refund).
        raise HTTPException(
            status_code=409, detail="this settlement mechanism refunds through its own path"
        )
    status_code, payload = await refund(
        negotiation_id=negotiation_id, thread=thread, composition=composition
    )
    RefundSettlementResponse.model_validate(payload)
    return JSONResponse(content=payload, status_code=status_code)
