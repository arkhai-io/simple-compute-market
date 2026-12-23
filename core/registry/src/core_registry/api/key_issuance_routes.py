"""Administrator routes issuing and withdrawing a key by its issuance id.

``PUT /admin/api-keys/issuances/{issuance_id}`` mints a key under an issuance id
the caller chose, or answers the key an earlier request under the id minted;
``DELETE`` on the same path withdraws the id without minting. They sit beside
the manual ``POST /admin/api-keys``, which they leave as it is: a registry
serving no issuance refuses this path before any handler runs, so a caller never
mistakes an older registry for one that recognises its repeat. Neither route
answers 404 itself, so a 404 means only that the registry serves no issuance.

Both are behind the administrator key, as every ``/admin`` route is, and
answered unsigned. A request states the registry authority it is meant for in
``Expected-Registry-Authority``, and the answers naming a key carry
``registry_authority``, the principal the registry's signed descriptor names, so
a caller confirms which registry answered before using what it returned.

A request is judged in this order: the administrator key (401), then its form
-- the issuance id, the body, the authority header -- (422), then by the
issuance service (:mod:`core_registry.key_issuance`), the authority (412) and
the issuance's record. These controllers only translate.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, Header, Path
from fastapi.responses import JSONResponse
from market_core import format_utc_instant
from market_identity import principal_text
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    WithJsonSchema,
)
from sqlalchemy.orm import Session

from core_registry.api.admission import bound_signer
from core_registry.api.api_key_auth import ADMIN_BEARER_SCHEME, require_admin_api_key
from core_registry.db.database import get_issuance_db
from core_registry.key_issuance import (
    IssuedKey,
    KeyIssuance,
    KeyIssuanceRefused,
    Minted,
)

ISSUANCE_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$"
AUTHORITY_HEADER = "Expected-Registry-Authority"

#: An instant in the marketplace's canonical text, as ``format_utc_instant``
#: writes it: ISO 8601 in UTC, suffixed ``Z``.
INSTANT_PATTERN = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{6})?Z$"
Instant = Annotated[str, StringConstraints(pattern=INSTANT_PATTERN)]

#: The whitespace a name is stripped of, Unicode's White_Space, as the members
#: of a regular expression's character class.
_WHITESPACE = (
    r"\u0009-\u000d\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"
)
#: A name of 1 to 128 code points once stripped, as the published schema states
#: it: the schema's length keywords would count the whitespace around the name.
NAME_PATTERN = (
    rf"^[{_WHITESPACE}]*[^{_WHITESPACE}]"
    rf"(?:[\s\S]{{0,126}}[^{_WHITESPACE}])?[{_WHITESPACE}]*$"
)

IssuanceId = Annotated[
    str,
    Path(
        pattern=ISSUANCE_ID_PATTERN,
        description=(
            "The caller's name for the issuance, compared exactly. Every holder of the "
            "administrator key shares one namespace of issuance ids, so a caller's ids "
            "are unguessable and its own."
        ),
    ),
]
ExpectedAuthority = Annotated[
    str,
    Header(
        alias=AUTHORITY_HEADER,
        description=(
            "The authority principal, `<scheme>:<identifier>`, of the registry the request "
            "is meant for, as its signed descriptor names it."
        ),
    ),
]


class ApiKeyIssuanceRequest(BaseModel):
    """An issuance's input: no field defaults, and none but these is admitted, so
    a repeat's input hides nothing the registry did not compare."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=128),
        WithJsonSchema({"type": "string", "pattern": NAME_PATTERN}),
    ] = Field(
        description="Surrounding whitespace is stripped before the length is judged"
    )
    scope: Literal["read", "write"]


class IssuedApiKey(BaseModel):
    """The answer to the request that minted the key, the only one carrying its
    secret, ``key``: the registry keeps only its hash."""

    registry_authority: str
    issuance_id: str
    id: int
    name: str
    scope: Literal["read", "write"]
    created_at: Instant
    revoked_at: Optional[Instant]
    key: str = Field(description="The key's secret, returned once: store it now")


class ApiKeyIssuanceReceipt(BaseModel):
    """The answer to a repeat of an issuance: the key it minted, by its exact
    id, with its current revocation time. It has no field for a secret."""

    registry_authority: str
    issuance_id: str
    id: int
    name: str
    scope: Literal["read", "write"]
    created_at: Instant
    revoked_at: Optional[Instant]


class WithdrawnKey(BaseModel):
    """The key a withdrawn issuance minted, as minted, with its current
    revocation time."""

    id: int
    name: str
    scope: Literal["read", "write"]
    created_at: Instant
    revoked_at: Optional[Instant]


class ApiKeyIssuanceWithdrawal(BaseModel):
    """A withdrawn issuance id: when it was first withdrawn, and the key it
    minted, or ``null`` when it minted none and never will."""

    registry_authority: str
    issuance_id: str
    withdrawn_at: Instant
    key: Optional[WithdrawnKey]


class IssuanceRefusal(BaseModel):
    """A final refusal naming the issuance id: the id minted a key with another
    name or scope, or was withdrawn with no key. Nothing was written."""

    code: Literal["issuance_conflict", "issuance_withdrawn"]
    detail: str
    issuance_id: str


class IssuanceBusy(BaseModel):
    """``issuance_busy``: the request waited too long for another's lock or for a
    database connection and wrote nothing, an uncertain outcome its caller
    resolves only by repeating the same request under the same issuance id."""

    code: Literal["issuance_busy"]
    detail: str
    issuance_id: str


class HttpRefusal(BaseModel):
    """A refusal saying only why, in ``detail``."""

    detail: str


class AuthorityMismatch(BaseModel):
    """A request meant for another registry, refused before any effect, naming
    the answering registry's own authority principal."""

    code: Literal["authority_mismatch"]
    detail: str
    registry_authority: str


def registry_authority() -> str:
    """The registry's own authority principal, ``<scheme>:<identifier>``: the
    identity of the signer startup bound, which its signed descriptor names."""

    return principal_text(bound_signer().identity)


def key_issuance(db: Session = Depends(get_issuance_db)) -> KeyIssuance:
    """The issuance service over a session of the issuance engine, for this
    registry's authority."""

    return KeyIssuance(db, registry_authority=registry_authority())


def refusal(refused: KeyIssuanceRefused) -> JSONResponse:
    """The answer to a refusal of the issuance service."""

    headers = (
        None
        if refused.retry_after is None
        else {"Retry-After": str(refused.retry_after)}
    )
    return JSONResponse(
        status_code=refused.status, content=refused.body(), headers=headers
    )


def _instant(instant: datetime | None) -> str | None:
    """``instant`` in the marketplace's canonical text, UTC suffixed ``Z``. The
    service hands the routes aware times; a naive one would be read as local."""

    return None if instant is None else format_utc_instant(instant)


def _key_fields(key: IssuedKey) -> dict:
    return {
        "id": key.id,
        "name": key.name,
        "scope": key.scope,
        "created_at": _instant(key.created_at),
        "revoked_at": _instant(key.revoked_at),
    }


#: What a route behind the administrator key declares of it: the dependency
#: reads the header itself, so the OpenAPI learns of neither from it.
ADMIN_SECURITY = {"security": [{ADMIN_BEARER_SCHEME: []}]}
UNAUTHORIZED = {
    "model": HttpRefusal,
    "description": "No administrator bearer key, or a wrong one",
}

REFUSALS = {
    401: UNAUTHORIZED,
    409: {
        "model": IssuanceRefusal,
        "description": "`issuance_conflict` or `issuance_withdrawn`; nothing was written",
    },
    412: {
        "model": AuthorityMismatch,
        "description": "Meant for another registry; nothing was read or written",
    },
    503: {
        "model": IssuanceBusy,
        "description": "`issuance_busy`: an uncertain outcome, repeated as the same request under the same id",
        "headers": {
            "Retry-After": {
                "schema": {"type": "integer"},
                "description": "Seconds to wait",
            }
        },
    },
}

router = APIRouter(
    prefix="/admin/api-keys/issuances",
    tags=["admin"],
    dependencies=[Depends(require_admin_api_key)],
)


@router.put(
    "/{issuance_id}",
    status_code=201,
    response_model=IssuedApiKey,
    responses={
        200: {
            "model": ApiKeyIssuanceReceipt,
            "description": "A repeat: the key the issuance id minted, with no secret",
        },
        **REFUSALS,
    },
    openapi_extra=ADMIN_SECURITY,
)
def issue_api_key(
    issuance_id: IssuanceId,
    body: ApiKeyIssuanceRequest,
    expected_authority: ExpectedAuthority,
    issuance: KeyIssuance = Depends(key_issuance),
) -> JSONResponse:
    """Mint a key under ``issuance_id`` (201, with its secret), or answer the key
    an earlier request under it minted with the same name and scope (200, its
    receipt, with no secret)."""

    try:
        outcome = issuance.issue(
            issuance_id,
            name=body.name,
            scope=body.scope,
            expected_authority=expected_authority,
        )
    except KeyIssuanceRefused as refused:
        return refusal(refused)
    fields = {
        "registry_authority": outcome.registry_authority,
        "issuance_id": outcome.issuance_id,
        **_key_fields(outcome.key),
    }
    if isinstance(outcome, Minted):
        return JSONResponse(
            status_code=201,
            content=IssuedApiKey(**fields, key=outcome.secret).model_dump(),
        )
    return JSONResponse(
        status_code=200, content=ApiKeyIssuanceReceipt(**fields).model_dump()
    )


@router.delete(
    "/{issuance_id}",
    response_model=ApiKeyIssuanceWithdrawal,
    responses={status: REFUSALS[status] for status in (401, 412, 503)},
    openapi_extra=ADMIN_SECURITY,
)
def withdraw_api_key_issuance(
    issuance_id: IssuanceId,
    expected_authority: ExpectedAuthority,
    issuance: KeyIssuance = Depends(key_issuance),
) -> JSONResponse:
    """Withdraw ``issuance_id`` without minting or revoking: report the key it
    minted, left as it is, or close the id so nothing mints under it."""

    try:
        withdrawal = issuance.withdraw(
            issuance_id, expected_authority=expected_authority
        )
    except KeyIssuanceRefused as refused:
        return refusal(refused)
    return JSONResponse(
        content=ApiKeyIssuanceWithdrawal(
            registry_authority=withdrawal.registry_authority,
            issuance_id=withdrawal.issuance_id,
            withdrawn_at=_instant(withdrawal.withdrawn_at),
            key=None
            if withdrawal.key is None
            else WithdrawnKey(**_key_fields(withdrawal.key)),
        ).model_dump()
    )
