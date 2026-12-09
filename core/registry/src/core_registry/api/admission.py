"""The registry's admission core, through which every signed route admits its requests.

The registry authenticates inside its routes, in the core's dependency form: each
route takes a :class:`~market_authenticated_requests.RouteAdmission` naming its
operation, the roles it admits, how an exact retry is resolved, and, for an
operation acting on one object, how that object's identifier is derived. The
descriptor read is the one public operation.

The core is built as the routes are imported, but the registry opens its database
only once startup has found it compatible with the migrations, and loads its
signing credential only then. So the signer and the replay store are bound at
startup (:func:`bind`): the store over an engine of its own on the registry's
database, since the application's SQLite engine shares one connection between its
sessions, and a replay step's transaction must not interleave with a request's.
The account issuers are bound with them, from the settings the registry validated
as it loaded them.

Trust admits any principal whose signature verifies, under any role a route
admits: the registry is open to every publisher, and each write route checks that
the principal owns what it acts on. Who signed is authenticated by the core, the
account a certificate binds to the signer included; what a write may do is decided
in its route by :func:`admit_write`, one rule over the write gate, the operator's
write keys and an authenticated account.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from market_authenticated_requests import Admitted, AdmissionCore, AuthenticatedRequestsSettings
from market_identity import AccountIssuer, AccountView, Identity, Signer
from request_replay import Entry, Outcome, ReplayStore, Row
from sqlalchemy.orm import Session

from core_registry.api.api_key_auth import verify_api_key
from core_registry.config import settings

#: The roles a read admits; a write admits only a seller.
READ_ROLES = frozenset({"buyer", "seller", "service"})
WRITE_ROLES = frozenset({"seller"})


class AnyVerifiedPrincipal:
    """Trusts every principal whose signature verified."""

    def allows(self, identity: Identity) -> bool:
        return True


_TRUST = AnyVerifiedPrincipal()


@dataclass
class _Binding:
    signer: Signer | None = None
    store: ReplayStore | None = field(default=None, repr=False)
    account_issuers: tuple[AccountIssuer, ...] = ()


_bound = _Binding()


def bind(*, signer: Signer, store: ReplayStore, account_issuers: Sequence[AccountIssuer]) -> None:
    """Bind the registry's signing identity, its replay store and the account
    issuers it authenticates accounts from, at startup."""

    _bound.signer = signer
    _bound.store = store
    _bound.account_issuers = tuple(account_issuers)


def bound_account_issuers() -> tuple[AccountIssuer, ...]:
    """The account issuers startup bound, none until it has."""

    return _bound.account_issuers


def bound_signer() -> Signer:
    """The registry's signing identity, once startup has bound it."""

    if _bound.signer is None:
        raise RuntimeError("the registry's signing identity is not bound")
    return _bound.signer


class _BoundStore:
    """The replay store startup bound, step by step."""

    def _store(self) -> ReplayStore:
        if _bound.store is None:
            raise RuntimeError("the registry's replay store is not bound")
        return _bound.store

    def claim(self, entry: Entry, *, now: int, expires_at: int, lease_until: int, owner: str) -> Row | None:
        return self._store().claim(entry, now=now, expires_at=expires_at, lease_until=lease_until, owner=owner)

    def reclaim(self, entry: Entry, *, now: int, expires_at: int, lease_until: int, owner: str) -> bool:
        return self._store().reclaim(entry, now=now, expires_at=expires_at, lease_until=lease_until, owner=owner)

    def renew(self, principal: str, request_id: str, owner: str, *, now: int, lease_until: int) -> bool:
        return self._store().renew(principal, request_id, owner, now=now, lease_until=lease_until)

    def conclude(self, entry: Entry, *, now: int) -> Row | None:
        return self._store().conclude(entry, now=now)

    def record(self, principal: str, request_id: str, owner: str, outcome: Outcome) -> bool:
        return self._store().record(principal, request_id, owner, outcome)

    def release(self, principal: str, request_id: str, owner: str) -> bool:
        return self._store().release(principal, request_id, owner)

    def get(self, principal: str, request_id: str, *, now: int) -> Row | None:
        return self._store().get(principal, request_id, now=now)

    def sweep_batch(self, *, now: int, limit: int) -> int:
        return self._store().sweep_batch(now=now, limit=limit)


registry_core = AdmissionCore(
    signer=bound_signer,
    trust=lambda role: _TRUST,
    store=_BoundStore(),
    settings=AuthenticatedRequestsSettings.model_validate(settings.authenticated_requests.model_dump()),
    account_issuers=bound_account_issuers,
)


class RegistryRefusalCode(str, Enum):
    """The body codes of the registry's own refusals, beside the identity kit's."""

    #: A gated write presented no grant its route accepts; ``accepts`` names them.
    ADMISSION_REQUIRED = "admission_required"


#: What granted a write: the open gate, an operator's write key, or an account.
GrantedBy = Literal["open", "write_key", "account"]
#: What a gated write route may grant on, as an ``admission_required`` refusal names it.
Grant = Literal["write_key", "account"]


@dataclass(frozen=True)
class WriteAdmission:
    """A write :func:`admit_write` admitted: what granted it, and the account the
    request's certificate authenticated, ``None`` when it carried none, whatever
    granted the write."""

    granted_by: GrantedBy
    account: AccountView | None


class AdmissionRequired(Exception):
    """A gated write presented no grant: no key, and no account its route grants to.

    Answered as a 403 whose body names what the route grants on
    (:func:`admission_required_response`), so a caller can name its remedy: an
    operator's write key, or signing in to an account.
    """

    def __init__(self, accepts: tuple[Grant, ...]) -> None:
        super().__init__("a gated write needs a grant its route accepts")
        self.accepts = accepts


def admission_required_response(request: Request, refusal: Exception) -> JSONResponse:
    """The registry's answer to :class:`AdmissionRequired`, which the admission
    core signs as it signs everything a route answers."""

    assert isinstance(refusal, AdmissionRequired)
    return JSONResponse(
        status_code=403,
        content={
            "code": RegistryRefusalCode.ADMISSION_REQUIRED.value,
            "accepts": list(refusal.accepts),
            "detail": "This write needs a grant the route accepts",
        },
    )


def admit_write(admitted: Admitted, request: Request, db: Session, *, accounts: bool) -> WriteAdmission:
    """Decide a signed write by the registry's one write rule.

    With ``REGISTRY_REQUIRE_WRITE_API_KEY`` off, every write is admitted as open,
    any key it sends ignored. With it on, a key sent in ``Authorization: Bearer`` is
    judged alone: a valid write-scoped key grants the write whatever account is
    present; an invalid or revoked key is refused 401, and a read-scoped one 403,
    never falling back to an account, so each request has one outcome and a revoked
    key is surfaced to its holder. An ``Authorization`` header of another scheme
    sends no key, as the read gate reads it. A write sending no key is granted to its
    authenticated account only where the route grants to accounts (``accounts``);
    any other is refused 403 ``admission_required``. The account is the one the
    admission core authenticated (``admitted.account``): the rule verifies no
    certificate itself, and stores nothing per account.
    """

    account = admitted.account
    if not settings.require_write_api_key:
        return WriteAdmission(granted_by="open", account=account)
    authorization = request.headers.get("Authorization", "")
    if authorization.startswith("Bearer "):
        raw = authorization.removeprefix("Bearer ").strip()
        key = verify_api_key(db, raw) if raw else None
        if key is None:
            raise HTTPException(status_code=401, detail="Invalid or revoked API key")
        if key.scope != "write":
            raise HTTPException(status_code=403, detail="Write access requires a write-scoped API key")
        return WriteAdmission(granted_by="write_key", account=account)
    if accounts and account is not None:
        return WriteAdmission(granted_by="account", account=account)
    raise AdmissionRequired(("write_key", "account") if accounts else ("write_key",))
