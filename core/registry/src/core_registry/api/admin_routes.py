"""Admin endpoints: API keys, the registry's status, its time, its lifecycle
loops, an operator's deletion of an introduction, and an RFQ's takedown and the
administrator's read of it.

Every endpoint here is gated by ``require_admin_api_key`` — operators
authenticate with the single shared ``REGISTRY_ADMIN_API_KEY`` env
var rather than a key from the ``api_keys`` table. This keeps the
mint-flow bootstrappable: there is no chicken-and-egg with key #1.

Issuance returns the raw secret exactly once at creation time. The
DB only stores the sha256 hash; the registry cannot recover the raw
value if the operator loses it. Lost key → revoke + mint a fresh one.
"""
from __future__ import annotations

from typing import Annotated, Any, List, Literal, Optional

import injected_time
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from injected_time import TimeRouteError, TimeRouteService
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core_registry.api.api_key_auth import mint_api_key, require_admin_api_key
from core_registry.api.key_issuance_routes import (
    ADMIN_SECURITY,
    AUTHORITY_HEADER,
    UNAUTHORIZED,
    AuthorityMismatch,
    HttpRefusal,
    key_issuance,
    refusal,
)
from core_registry.custody import LoopNotFound, RegistryCustody
from core_registry.db.database import get_db
from core_registry.db.models import ApiKey
from core_registry.key_issuance import KeyIssuance, KeyIssuanceRefused
from core_registry.rfq_administration import RfqAdministration
from core_registry.rfqs import RfqRefused

router = APIRouter(
    prefix="/admin/api-keys",
    tags=["admin"],
    dependencies=[Depends(require_admin_api_key)],
)


class CreateApiKeyRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=128, description="Human-readable label")
    scope: Literal["read", "write"] = Field(
        "read",
        description="'read' (discovery/lookups) or 'write' (publish/update/delete + heartbeat). Write implies read. Defaults to read (least privilege).",
    )


class CreateApiKeyResponse(BaseModel):
    id: int
    name: str
    scope: str
    key: str = Field(..., description="Raw bearer token — store this now; the registry retains only its hash")
    created_at: str


class ApiKeyListItem(BaseModel):
    id: int
    name: str
    scope: str
    created_at: str
    revoked_at: Optional[str] = None


@router.post("", response_model=CreateApiKeyResponse, status_code=201)
def create_api_key(
    body: CreateApiKeyRequest, db: Session = Depends(get_db),
) -> CreateApiKeyResponse:
    """Mint a new key. The response includes the raw token; the
    operator must capture it now — the registry never returns it
    again."""
    raw, row = mint_api_key(db, name=body.name.strip(), scope=body.scope)
    return CreateApiKeyResponse(
        id=row.id, name=row.name, scope=row.scope, key=raw,
        created_at=row.created_at.isoformat(),
    )


@router.get("", response_model=List[ApiKeyListItem])
def list_api_keys(db: Session = Depends(get_db)) -> List[ApiKeyListItem]:
    """List every key (including revoked) for audit. Raw values are
    not stored and therefore not returned."""
    # Whole-second times tie; the key id is insertion order.
    rows = db.query(ApiKey).order_by(ApiKey.created_at.desc(), ApiKey.id.desc()).all()
    return [
        ApiKeyListItem(
            id=r.id, name=r.name, scope=r.scope,
            created_at=r.created_at.isoformat(),
            revoked_at=r.revoked_at.isoformat() if r.revoked_at else None,
        )
        for r in rows
    ]


class RevocationBusy(BaseModel):
    """``revocation_busy``: the revocation waited too long for another's lock or
    for a database connection and changed nothing, an uncertain outcome its
    caller resolves by repeating the same revocation."""

    code: Literal["revocation_busy"]
    detail: str
    key_id: int


@router.delete(
    "/{key_id}",
    status_code=204,
    response_model=None,
    description=(
        "Revoke exactly this key, keeping its first revocation time: 204 for a key that "
        "exists, revoked now or before; 404 for an unknown id."
    ),
    responses={
        401: UNAUTHORIZED,
        404: {"model": HttpRefusal, "description": "No key has this id"},
        412: {"model": AuthorityMismatch, "description": "Meant for another registry; nothing was revoked"},
        503: {
            "model": RevocationBusy,
            "description": "`revocation_busy`: an uncertain outcome, repeated as the same revocation",
            "headers": {"Retry-After": {"schema": {"type": "integer"}, "description": "Seconds to wait"}},
        },
    },
    openapi_extra=ADMIN_SECURITY,
)
def revoke(
    key_id: int,
    expected_authority: Annotated[
        Optional[str],
        Header(
            alias=AUTHORITY_HEADER,
            description=(
                "Optional: the authority principal, `<scheme>:<identifier>`, of the registry the "
                "revocation is meant for; another registry's is refused 412 before any effect."
            ),
        ),
    ] = None,
    issuance: KeyIssuance = Depends(key_issuance),
) -> Response:
    """Revoke exactly this key, keeping its first revocation time: 204 for a
    key that exists, revoked now or before; 404 for an unknown id.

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


class AdminStatusResponse(BaseModel):
    """``GET /admin/status``: the registry's time source, ``{"source": "wall"}``
    or ``{"source": "injected", "now": <Unix seconds>}``, and each lifecycle
    loop's status by its name, read when asked."""

    time: dict[str, object]
    loops: dict[str, dict[str, Any]] = Field(default_factory=dict)


class TimeSettingResponse(BaseModel):
    """``POST /admin/time``: the instant an injected registry is set to."""

    source: Literal["injected"]
    now: int


class IntroductionDeletionResponse(BaseModel):
    """``DELETE /admin/introductions/{introduction_id}``: whether this call
    deleted the introduction's contacts, and when they were deleted, by this
    call or an earlier one; ``null`` for an introduction never revealed."""

    introduction_id: str
    redacted: bool
    redacted_at: Optional[str] = None


status_router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin_api_key)],
)


def _custody(request: Request) -> RegistryCustody:
    custody: RegistryCustody = request.app.state.registry_custody
    return custody


@status_router.get("/status", response_model=AdminStatusResponse)
async def admin_status(request: Request) -> AdminStatusResponse:
    """The registry's time source, in either mode, and its loops' statuses.

    The status is also served by an application whose lifespan has not run --
    a suite serving the routes alone -- and then reports no loops."""
    custody: RegistryCustody | None = getattr(request.app.state, "registry_custody", None)
    return AdminStatusResponse(
        time=TimeRouteService(injected_time.installed()).status(),
        loops={} if custody is None else await custody.statuses(),
    )


# Each lifecycle control is the loop's own: a name the registry does not run --
# ``introduction_rekey`` with RFQs off among them -- answers 404 naming the loops
# it does run.
_LIFECYCLE_ACTIONS = {
    "pause": RegistryCustody.pause,
    "resume": RegistryCustody.resume,
    "run-cycle": RegistryCustody.run_cycle,
    "preview": RegistryCustody.preview,
}


def _lifecycle_route(action: str):
    control = _LIFECYCLE_ACTIONS[action]

    async def lifecycle(loop: str, request: Request) -> JSONResponse:
        try:
            answer = await control(_custody(request), loop)
        except LoopNotFound as missing:
            return JSONResponse(
                status_code=404,
                content={"code": "loop_not_found", "detail": str(missing), "loops": list(missing.running)},
            )
        return JSONResponse(content=answer)

    lifecycle.__name__ = f"lifecycle_{action.replace('-', '_')}"
    lifecycle.__doc__ = f"``{action}`` the named lifecycle loop."
    return lifecycle


for _action in _LIFECYCLE_ACTIONS:
    status_router.add_api_route(
        f"/lifecycle/{{loop}}/{_action}", _lifecycle_route(_action), methods=["POST"]
    )


@status_router.delete(
    "/introductions/{introduction_id}", response_model=IntroductionDeletionResponse
)
async def delete_introduction(introduction_id: str, request: Request) -> IntroductionDeletionResponse:
    """Delete one introduction's contacts through custody's one deletion
    operation, leaving its tombstone; a repeat converges."""
    answer = await _custody(request).delete_introduction(introduction_id)
    return IntroductionDeletionResponse(**answer)


rfq_router = APIRouter(
    prefix="/admin/rfqs",
    tags=["admin"],
    dependencies=[Depends(require_admin_api_key)],
)


def _rfq_answer(operation) -> JSONResponse:
    try:
        return JSONResponse(content=operation())
    except RfqRefused as refused:
        return JSONResponse(status_code=refused.status, content=refused.body())


# A takedown takes no body and is final: a repeat finds the RFQ taken down and
# answers the same read, changing nothing. An administrator route carries no
# signed request ID, so its retry is never answered from a record; it converges
# on the RFQ's state.
@rfq_router.post("/{rfq_id}/takedown")
def take_down_rfq(rfq_id: str, db: Session = Depends(get_db)) -> JSONResponse:
    """Take the RFQ down: close its pending responses, discarding their held
    contacts, leaving its introductions as they are; answer the
    administrator's read of it."""
    return _rfq_answer(lambda: RfqAdministration(db).take_down(rfq_id))


@rfq_router.get("/{rfq_id}")
def read_rfq(rfq_id: str, db: Session = Depends(get_db)) -> JSONResponse:
    """The RFQ, its stored body, its create's request record, and each
    response's state and consent records; never a contact."""
    return _rfq_answer(lambda: RfqAdministration(db).read(rfq_id))


def make_time_router() -> APIRouter:
    """The ``POST /admin/time`` router, which the registry mounts only while its
    source is injected, so a wall-time registry serves no such route.

    Behind the administrator bearer key, as every ``/admin`` route is, and
    answered unsigned as they are: a bearer request carries no timestamp, so no
    freshness stands between a lane's advance and this route. A body other than
    ``{"now": <Unix seconds>}`` is 422 ``invalid_time``, an earlier instant 409
    ``time_moves_forward``, and neither changes anything. Should the router be
    mounted over a source that cannot be set, it answers 404.
    """
    time_router = APIRouter(
        prefix="/admin",
        tags=["admin"],
        dependencies=[Depends(require_admin_api_key)],
    )

    @time_router.post("/time", response_model=TimeSettingResponse)
    async def set_time(request: Request) -> JSONResponse:
        routes = TimeRouteService(injected_time.installed())
        if not routes.settable:
            raise HTTPException(status_code=404, detail="Not Found")
        try:
            answer = routes.set_time(await request.body())
        except TimeRouteError as error:
            return JSONResponse(
                status_code=error.status_code,
                content={"code": error.code, "detail": error.detail},
            )
        return JSONResponse(content=answer)

    return time_router
