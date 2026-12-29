"""The handlers of the keys: issuance, for the storefront; consume and verify, for the
gated service's middleware; and key administration, with the guards' key-to-owner lookup.
"""

from __future__ import annotations

import logging

from fastapi import Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import MISSING

import apicredits_service.container as _container_module
from apicredits_service.controllers.answers import answer
from apicredits_service.generated.models import (
    AdjustRequest,
    ConsumeBatchRequest,
    ConsumeBatchResponse,
    ConsumeOutcome,
    ConsumeRequest,
    Consumption,
    ConsumptionRefusal,
    Grant,
    GrantListResponse,
    IssuanceRefusal,
    IssuanceRequest,
    IssuanceResponse,
    Key,
    KeyListResponse,
    KeyVerification,
    Usage,
    UsageListResponse,
    VerifyRequest,
)
from apicredits_service.services.keys_service import (
    FULFILLMENT_CONFLICT,
    INSUFFICIENT_CREDITS,
    KEY_NOT_FOUND,
    KEY_NOT_OWNED,
    KEY_REVOKED,
    QUOTA_EXHAUSTED,
    IssuanceError,
    KeysService,
)

logger = logging.getLogger(__name__)

#: HTTP status per machine-readable refusal reason. The reason rides the
#: body either way — clients dispatch on it, not the status.
_ISSUANCE_STATUS = {
    KEY_NOT_FOUND: 404,
    KEY_NOT_OWNED: 403,
    KEY_REVOKED: 409,
    QUOTA_EXHAUSTED: 409,
    FULFILLMENT_CONFLICT: 409,
}
_CONSUMPTION_STATUS = {
    KEY_NOT_FOUND: 404,
    KEY_REVOKED: 403,
    INSUFFICIENT_CREDITS: 402,
}


def _keys_service() -> KeysService:
    """The service the lifespan resolved, read per request."""

    service = _container_module.resolved_keys_service
    if service is None:
        raise RuntimeError("the keys service is not resolved")
    return service


def _key_not_found(key_id: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"key {key_id!r} not found")


# ----------------------------------------------------------------------
# Market-facing: issuance
# ----------------------------------------------------------------------


def submit_credit_issuance(body: IssuanceRequest, service: KeysService = Depends(_keys_service)) -> JSONResponse:
    """Commit or replay one immutable fulfillment grant."""

    reservation = body.capacity_reservation_id
    try:
        result = service.issue(
            fulfillment_id=body.fulfillment_id,
            negotiation_id=body.negotiation_id,
            owner_scheme=body.owner.scheme.value,
            owner_id=body.owner.identifier,
            service=body.service,
            resource_id=body.resource_id,
            quantity=body.quantity,
            key_mode=body.key.mode,
            key_id=body.key.key_id,
            request_digest=body.request_digest,
            capacity_reservation_id=None if reservation is MISSING else reservation,
        )
    except IssuanceError as exc:
        logger.info("[ISSUANCE] refused fulfillment=%s: %s", body.fulfillment_id, exc.reason)
        return answer(
            IssuanceRefusal(error=exc.reason, detail=exc.message),
            status_code=_ISSUANCE_STATUS.get(exc.reason, 409),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    logger.info(
        "[ISSUANCE] fulfillment=%s key=%s quantity=%d replay=%s",
        body.fulfillment_id,
        result["key_id"],
        body.quantity,
        result["already_issued"],
    )
    return answer(IssuanceResponse(**result))


def get_credit_issuance(fulfillment_id: str, service: KeysService = Depends(_keys_service)) -> JSONResponse:
    """Resolve a committed grant without bearer material."""

    result = service.get_credit_issuance(fulfillment_id)
    if result is None:
        raise HTTPException(status_code=404, detail="issuance not found")
    return answer(IssuanceResponse(**result))


# ----------------------------------------------------------------------
# Middleware-facing: consume / verify
# ----------------------------------------------------------------------


def consume(key_id: str, body: ConsumeRequest, service: KeysService = Depends(_keys_service)) -> JSONResponse:
    outcome = service.consume(key_id=key_id, amount=body.amount, idempotency_key=body.idempotency_key)
    if outcome["ok"]:
        return answer(Consumption(**outcome))
    return answer(
        ConsumptionRefusal(error=outcome["reason"], balance=outcome["balance"]),
        status_code=_CONSUMPTION_STATUS[outcome["reason"]],
    )


def consume_batch(body: ConsumeBatchRequest, service: KeysService = Depends(_keys_service)) -> JSONResponse:
    """Items are independent; per-item outcomes return in order with a 200 overall (a
    failed item is not an HTTP failure)."""

    outcomes = service.consume_batch([item.model_dump() for item in body.items])
    return answer(ConsumeBatchResponse(results=[ConsumeOutcome(**outcome) for outcome in outcomes]))


def verify(key_id: str, body: VerifyRequest, service: KeysService = Depends(_keys_service)) -> JSONResponse:
    """POST (not GET) so the secret rides the body, never a URL."""

    return answer(KeyVerification(**service.verify(key_id=key_id, secret=body.secret)))


# ----------------------------------------------------------------------
# Admin + the seller guards' key→owner lookup
# ----------------------------------------------------------------------


def list_keys(
    status: str | None = Query(default=None),
    owner_id: str | None = Query(default=None),
    service: KeysService = Depends(_keys_service),
) -> JSONResponse:
    keys = service.list_keys(status=status, owner_id=owner_id)
    return answer(KeyListResponse(keys=[Key(**key) for key in keys], total=len(keys)))


def get_key(key_id: str, service: KeysService = Depends(_keys_service)) -> JSONResponse:
    """The negotiation guards' key→owner lookup rides this operation."""

    key = service.get_key(key_id)
    if key is None:
        raise _key_not_found(key_id)
    return answer(Key(**key))


def revoke_key(key_id: str, service: KeysService = Depends(_keys_service)) -> JSONResponse:
    key = service.revoke(key_id)
    if key is None:
        raise _key_not_found(key_id)
    return answer(Key(**key))


def adjust_key_balance(
    key_id: str, body: AdjustRequest, service: KeysService = Depends(_keys_service)
) -> JSONResponse:
    try:
        key = service.adjust(
            key_id=key_id, delta=body.delta, reason=None if body.reason is MISSING else body.reason
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if key is None:
        raise _key_not_found(key_id)
    return answer(Key(**key))


def list_key_grants(key_id: str, service: KeysService = Depends(_keys_service)) -> JSONResponse:
    grants = service.list_grants(key_id)
    return answer(GrantListResponse(grants=[Grant(**grant) for grant in grants], total=len(grants)))


def list_key_usage(
    key_id: str,
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=5000),
    service: KeysService = Depends(_keys_service),
) -> JSONResponse:
    events = service.list_usage(key_id, after_id=after_id, limit=limit)
    return answer(UsageListResponse(events=[Usage(**event) for event in events], total=len(events)))
