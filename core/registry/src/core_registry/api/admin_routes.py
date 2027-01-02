"""The administrator's handlers: API keys, the registry's status, its time, its lifecycle
loops, an operator's deletion of an introduction, and an RFQ's takedown and the
administrator's read of it.

Every handler here is gated by ``require_admin_api_key``: operators authenticate with the
single shared ``REGISTRY_ADMIN_API_KEY`` env var rather than a key from the ``api_keys``
table, so the first key can be minted without one.

A raw secret is answered exactly once, by the request that minted it. The database only
stores its sha256 hash, so a lost key is revoked and a fresh one minted.
"""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Annotated, Any, Optional

import injected_time
from fastapi import Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from injected_time import TimeRouteError, TimeRouteService
from pydantic import BaseModel
from sqlalchemy.orm import Session
from market_authenticated_requests import answer

from core_registry.api.api_key_auth import mint_api_key, require_admin_api_key
from core_registry.api.key_issuance_routes import AUTHORITY_HEADER, key_issuance, refusal
from core_registry.custody import LoopNotFound, RegistryCustody
from core_registry.db.database import get_db
from core_registry.db.models import ApiKey as StoredKey
from core_registry.generated.models import (
    AdminStatus,
    ApiKey,
    ApiKeyCreate,
    CreatedApiKey,
    IntroductionDeletion,
    LoopPause,
    LoopReport,
    Scope,
    TimeSetting,
)
from core_registry.generated.models import RfqAdministration as AdministeredRfq
from core_registry.key_issuance import KeyIssuance, KeyIssuanceRefused
from core_registry.rfq_administration import RfqAdministration


def create_api_key(
    body: ApiKeyCreate,
    _administrator: None = Depends(require_admin_api_key),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Mint a new key. The response includes the raw token; the
    operator must capture it now — the registry never returns it
    again."""
    raw, row = mint_api_key(db, name=body.name.strip(), scope=Scope(body.scope).value)
    created = CreatedApiKey(
        id=row.id, name=row.name, scope=row.scope, key=raw, created_at=row.created_at.isoformat()
    )
    return answer(created, status_code=201)


def list_api_keys(
    _administrator: None = Depends(require_admin_api_key), db: Session = Depends(get_db)
) -> JSONResponse:
    """List every key (including revoked) for audit. Raw values are
    not stored and therefore not returned."""
    # Whole-second times tie; the key id is insertion order.
    rows = db.query(StoredKey).order_by(StoredKey.created_at.desc(), StoredKey.id.desc()).all()
    return answer(
        [
            ApiKey(
                id=row.id,
                name=row.name,
                scope=row.scope,
                created_at=row.created_at.isoformat(),
                revoked_at=row.revoked_at.isoformat() if row.revoked_at else None,
            )
            for row in rows
        ]
    )


def revoke_api_key(
    key_id: int,
    _administrator: None = Depends(require_admin_api_key),
    expected_authority: Annotated[Optional[str], Header(alias=AUTHORITY_HEADER)] = None,
    issuance: KeyIssuance = Depends(key_issuance),
) -> Response:
    """Revoke exactly this key, keeping its first revocation time.

    The revocation commits alone, on the issuance engine's connections: on the
    application's shared SQLite connection a second revocation could read the
    first's uncommitted time, answer 204 having written nothing, and its
    session's close roll the first's write back, leaving the key usable."""
    try:
        exists = issuance.revoke(key_id, expected_authority=expected_authority)
    except KeyIssuanceRefused as refused:
        return refusal(refused)
    if not exists:
        raise HTTPException(status_code=404, detail=f"API key {key_id} not found")
    return Response(status_code=204)


def _custody(request: Request) -> RegistryCustody:
    custody: RegistryCustody = request.app.state.registry_custody
    return custody


async def get_admin_status(
    request: Request, _administrator: None = Depends(require_admin_api_key)
) -> JSONResponse:
    """The registry's time source, in either mode, and its loops' statuses.

    The status is also served by an application whose lifespan has not run --
    a suite serving the routes alone -- and then reports no loops."""
    custody: RegistryCustody | None = getattr(request.app.state, "registry_custody", None)
    return answer(
        AdminStatus(
            time=TimeRouteService(injected_time.installed()).status(),
            loops={} if custody is None else await custody.statuses(),
        )
    )


async def _control(control: Awaitable[dict[str, Any]], reported: type[BaseModel]) -> JSONResponse:
    """A lifecycle control's answer. Each control is the loop's own: a name the registry
    does not run -- ``introduction_rekey`` with RFQs off among them -- answers 404 naming
    the loops it does run."""
    try:
        return answer(reported.model_validate(await control))
    except LoopNotFound as missing:
        return JSONResponse(
            status_code=404,
            content={"code": "loop_not_found", "detail": str(missing), "loops": list(missing.running)},
        )


async def pause_loop(
    loop: str, request: Request, _administrator: None = Depends(require_admin_api_key)
) -> JSONResponse:
    return await _control(_custody(request).pause(loop), LoopPause)


async def resume_loop(
    loop: str, request: Request, _administrator: None = Depends(require_admin_api_key)
) -> JSONResponse:
    return await _control(_custody(request).resume(loop), LoopPause)


async def run_loop_cycle(
    loop: str, request: Request, _administrator: None = Depends(require_admin_api_key)
) -> JSONResponse:
    return await _control(_custody(request).run_cycle(loop), LoopReport)


async def preview_loop(
    loop: str, request: Request, _administrator: None = Depends(require_admin_api_key)
) -> JSONResponse:
    return await _control(_custody(request).preview(loop), LoopReport)


async def delete_introduction(
    introduction_id: str, request: Request, _administrator: None = Depends(require_admin_api_key)
) -> JSONResponse:
    """Delete one introduction's contacts through custody's one deletion
    operation, leaving its tombstone; a repeat converges."""
    deleted = await _custody(request).delete_introduction(introduction_id)
    return answer(IntroductionDeletion.model_validate(deleted))


# A takedown takes no body and is final: a repeat finds the RFQ taken down and
# answers the same read, changing nothing. An administrator route carries no
# signed request ID, so its retry is never answered from a record; it converges
# on the RFQ's state.
def take_down_rfq(
    rfq_id: str, _administrator: None = Depends(require_admin_api_key), db: Session = Depends(get_db)
) -> JSONResponse:
    """Take the RFQ down: close its pending responses, discarding their held
    contacts, leaving its introductions as they are; answer the
    administrator's read of it."""
    return answer(AdministeredRfq.model_validate(RfqAdministration(db).take_down(rfq_id)))


def get_admin_rfq(
    rfq_id: str, _administrator: None = Depends(require_admin_api_key), db: Session = Depends(get_db)
) -> JSONResponse:
    """The RFQ, its stored body, its create's request record, and each
    response's state and consent records; never a contact."""
    return answer(AdministeredRfq.model_validate(RfqAdministration(db).read(rfq_id)))


async def set_time(request: Request, _administrator: None = Depends(require_admin_api_key)) -> JSONResponse:
    """Set the injected source, served only while the process runs on one.

    Answered unsigned, as every administrator operation is: a bearer request carries no
    timestamp, so no freshness stands between a lane's advance and this one."""
    try:
        now = TimeRouteService(injected_time.installed()).set_time(await request.body())
    except TimeRouteError as error:
        return JSONResponse(
            status_code=error.status_code, content={"code": error.code, "detail": error.detail}
        )
    return answer(TimeSetting.model_validate(now))
