"""The handler of a buyer's liveness heartbeat for an active deal.

A heartbeat's claimed send time is its request's signed origin, which an exact retry keeps
while each re-signing is fresh, so ``core_storefront.heartbeats`` answers a retry of an
accepted heartbeat as recorded and enforces per-deal monotonicity on every new one. The
payload's vocabulary is the VM domain's (``vms.heartbeat.v1``).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from arkhai_vms_settlement.heartbeats import VmHeartbeatError, validate_vm_heartbeat_payload
from core_storefront import heartbeats
from core_storefront.models.deal_models import DealHeartbeatRequest, DealHeartbeatResponse
from core_storefront.stage_log import stage_event
from fastapi import Depends, HTTPException, Request
from market_authenticated_requests import body_as

import market_storefront.container as _container
from market_storefront.admission import admitted_request
from market_storefront.generated.models import Heartbeat
from market_storefront.utils.sqlite_client import SQLiteClient

logger = logging.getLogger(__name__)


async def record_heartbeat(
    escrow_uid: str,
    body: Heartbeat,
    request: Request,
    repository: SQLiteClient = Depends(_container.repository),
) -> DealHeartbeatResponse:
    heartbeat = body_as(DealHeartbeatRequest, body)
    admitted = admitted_request(request)
    if admitted.request.principal != heartbeat.buyer_principal:
        raise HTTPException(
            status_code=403,
            detail="Authenticated buyer principal does not match the request",
        )
    escrow = await repository.load_escrow(escrow_uid=escrow_uid)
    negotiation_id = (escrow or {}).get("negotiation_id")
    if negotiation_id is None:
        composition = _container.resolved_settlement_composition
        record = (
            await composition.repository.load_settlement_obligation_by_mechanism_ref(
                escrow_uid
            )
            if composition is not None
            else None
        )
        negotiation_id = (record or {}).get("agreement_ref")
    if not negotiation_id:
        raise HTTPException(status_code=404, detail=f"Unknown deal {escrow_uid}")
    thread = await repository.load_negotiation_thread_row(
        negotiation_id=negotiation_id,
    )
    if (thread or {}).get("buyer_principal") != heartbeat.buyer_principal.model_dump(
        mode="json"
    ):
        raise HTTPException(status_code=403, detail="wrong deal buyer principal")
    if (thread or {}).get("seller_principal") != heartbeat.seller_principal.model_dump(
        mode="json"
    ):
        raise HTTPException(status_code=403, detail="wrong deal seller principal")

    try:
        payload = validate_vm_heartbeat_payload(heartbeat.payload)
    except VmHeartbeatError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    sent_at = float(admitted.request.origin)

    try:
        record = await heartbeats.record_heartbeat(
            repository,
            deal_ref=escrow_uid,
            buyer_principal=heartbeat.buyer_principal,
            seller_principal=heartbeat.seller_principal,
            sent_at_unix=sent_at,
            payload=payload,
        )
    except heartbeats.HeartbeatError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    count = await repository.count_heartbeats(escrow_uid)
    stage_event(
        "service",
        "heartbeat_recorded",
        deal_ref=escrow_uid,
        principal=heartbeat.buyer_principal.model_dump(mode="json"),
        count=count,
        status=payload.get("status"),
    )
    cadence = _committed_heartbeat_interval(thread)
    return DealHeartbeatResponse(
        deal_ref=escrow_uid,
        buyer_principal=heartbeat.buyer_principal,
        seller_principal=heartbeat.seller_principal,
        sent_at_unix=record["sent_at_unix"],
        heartbeat_count=count,
        next_expected_by_unix=(
            record["sent_at_unix"] + cadence if cadence is not None else None
        ),
    )


def _committed_heartbeat_interval(thread: Mapping[str, Any] | None) -> float | None:
    """The heartbeat cadence the deal's committed plan assumes, if it has one.

    The oracle's evidence window is fixed by the plan the deal was accepted
    under, so the current setting cannot move it; a plan with no heartbeat
    term, a deal that is not oracle-gated, expects no heartbeat.
    """
    plan = (thread or {}).get("settlement_plan")
    service_terms = plan.get("service_terms") if isinstance(plan, Mapping) else None
    heartbeat = (
        service_terms.get("heartbeat") if isinstance(service_terms, Mapping) else None
    )
    interval = heartbeat.get("interval_seconds") if isinstance(heartbeat, Mapping) else None
    if isinstance(interval, bool) or not isinstance(interval, (int, float)) or interval <= 0:
        return None
    return float(interval)
