"""The administrator's handlers issuing and withdrawing a key by its issuance id.

They sit beside the manual minting of :mod:`core_registry.api.admin_routes`, which they
leave as it is. Neither answers 404 itself, so a 404 means only that the registry serves
no issuance, and a caller never mistakes an older registry for one that recognises its
repeat.

The issuance service, :mod:`core_registry.key_issuance`, judges the authority a request
names and the issuance's record. These controllers only translate.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import Depends, Header, Path
from fastapi.responses import JSONResponse
from market_core import format_utc_instant
from market_identity import principal_text
from sqlalchemy.orm import Session
from market_authenticated_requests import answer

from core_registry.api.admission import bound_signer
from core_registry.api.api_key_auth import require_admin_api_key
from core_registry.api.key_issuance_model import ApiKeyIssuanceRequest
from core_registry.db.database import get_issuance_db
from core_registry.generated.models import (
    ApiKeyIssuanceReceipt,
    ApiKeyIssuanceWithdrawal,
    IssuedApiKey,
    WithdrawnKey,
)
from core_registry.key_issuance import (
    IssuedKey,
    KeyIssuance,
    KeyIssuanceRefused,
    Minted,
)

AUTHORITY_HEADER = "Expected-Registry-Authority"

#: The caller's name for an issuance, compared exactly.
IssuanceId = Annotated[str, Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]
#: The authority principal, ``<scheme>:<identifier>``, of the registry a request is meant for.
ExpectedAuthority = Annotated[str, Header(alias=AUTHORITY_HEADER)]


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


def issue_api_key(
    issuance_id: IssuanceId,
    body: ApiKeyIssuanceRequest,
    expected_authority: ExpectedAuthority,
    _administrator: None = Depends(require_admin_api_key),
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
        return answer(IssuedApiKey(**fields, key=outcome.secret), status_code=201)
    return answer(ApiKeyIssuanceReceipt(**fields))


def withdraw_api_key_issuance(
    issuance_id: IssuanceId,
    expected_authority: ExpectedAuthority,
    _administrator: None = Depends(require_admin_api_key),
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
    return answer(
        ApiKeyIssuanceWithdrawal(
            registry_authority=withdrawal.registry_authority,
            issuance_id=withdrawal.issuance_id,
            withdrawn_at=_instant(withdrawal.withdrawn_at),
            key=None if withdrawal.key is None else WithdrawnKey(**_key_fields(withdrawal.key)),
        )
    )
