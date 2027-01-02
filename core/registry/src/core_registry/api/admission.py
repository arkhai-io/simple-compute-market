"""The registry's admission core, and what a handler takes of the request it admitted.

The core admits each signed request by what the registry's specification declares of
its operation, before any handler runs. A handler takes the admitted request with
:func:`admitted_request`.

The core is built with the application, but the registry opens its database only once
startup has found it compatible with the migrations, and loads its signing credential
only then. So the signer and the replay store are bound at startup (:func:`bind`): the
store over an engine of its own on the registry's database, since the application's
SQLite engine shares one connection between its sessions, and a replay step's
transaction must not interleave with a request's. The account issuers are bound with
them, from the settings the registry validated as it loaded them.

Trust admits any principal whose signature verifies, under any role an operation
admits: the registry is open to every publisher, and each write's handler checks that
the principal owns what it acts on. Who signed is authenticated by the core, the
account a certificate binds to the signer included; what a write may do is decided by
:func:`admit_write`, one rule over the write gate, the operator's write keys and an
authenticated account. A handler takes it as a dependency,
:func:`require_write_access` or :func:`require_account_write_access`, which FastAPI
runs before it judges the operation's own inputs. The rule records its judgement of
each write on the request's state, which the registry's write attribution reads to log
the write once its handler has answered (:mod:`core_registry.api.write_attribution`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from market_authenticated_requests import Admitted, AdmissionCore, AuthenticatedRequestsSettings
from market_identity import AccountIssuer, AccountView, Identity, Signer, principal_text
from request_replay import Entry, Outcome, ReplayStore, Row
from sqlalchemy.orm import Session

from core_registry.api.api_key_auth import find_api_key
from core_registry.config import settings
from core_registry.db.database import get_db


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


def admitted_request(request: Request) -> Admitted:
    """The signed request the admission core admitted, as a handler's dependency."""

    admitted: Admitted = request.state.authenticated_request
    return admitted


class RegistryRefusalCode(str, Enum):
    """The body codes of the registry's own refusals, beside the identity kit's."""

    #: A gated write presented no grant its route accepts; ``accepts`` names them.
    ADMISSION_REQUIRED = "admission_required"


#: What granted a write: the open gate, an operator's write key, or an account.
GrantedBy = Literal["open", "write_key", "account"]
#: What a gated write route may grant on, as an ``admission_required`` refusal names it.
Grant = Literal["write_key", "account"]
#: Why the rule refused a write: a key matching no stored key, a revoked key, a key
#: without ``write`` scope, or no grant the route accepts.
RefusalReason = Literal["unknown_key", "revoked_key", "read_scoped_key", "no_grant"]


@dataclass(frozen=True)
class WriteKey:
    """An operator's key named by its id and name alone: never its row, its
    secret or its hash."""

    id: int
    name: str


@dataclass(frozen=True)
class WriteAdmission:
    """A write :func:`admit_write` admitted: what granted it, the account the
    request's certificate authenticated, ``None`` when it carried none, whatever
    granted the write, and the key that granted it, ``None`` unless a write key
    did."""

    granted_by: GrantedBy
    account: AccountView | None
    key: WriteKey | None = None


@dataclass(frozen=True)
class WriteJudgement:
    """What :func:`admit_write` decided of one signed write, and of which request.

    ``event`` is ``admitted``, with ``granted_by``, or ``refused``, with
    ``reason``. ``key`` names the key that granted the write, or the revoked or
    read-scoped key refused; ``account`` is the account the request authenticated,
    whatever the judgement. ``resource`` is what the route binds, ``None`` for an
    operation with no target; ``principal`` is the complete signing principal,
    ``<scheme>:<identifier>``, and ``exact_retry`` whether a re-run route serves an
    exact retry.
    """

    event: Literal["admitted", "refused"]
    operation: str
    resource: str | None
    principal: str
    request_id: str
    exact_retry: bool
    granted_by: GrantedBy | None = None
    reason: RefusalReason | None = None
    key: WriteKey | None = None
    account: AccountView | None = None


#: Where :func:`admit_write` leaves its judgement, in the request's state.
JUDGEMENT_KEY = "registry_write_judgement"


def recorded_judgement(state: Mapping[str, object]) -> WriteJudgement | None:
    """The judgement :func:`admit_write` recorded in a request's state, or
    ``None`` for a request it never judged."""

    judgement = state.get(JUDGEMENT_KEY)
    return judgement if isinstance(judgement, WriteJudgement) else None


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

    The rule records its judgement on the request's state before it returns or
    raises (:func:`recorded_judgement`). A revoked key and an unknown one are
    answered alike, after the same one query, so a caller cannot tell them apart;
    only the judgement names the revoked key.
    """

    account = admitted.account
    if not settings.require_write_api_key:
        return _admit(admitted, request, WriteAdmission(granted_by="open", account=account))
    authorization = request.headers.get("Authorization", "")
    if authorization.startswith("Bearer "):
        raw = authorization.removeprefix("Bearer ").strip()
        row = find_api_key(db, raw) if raw else None
        if row is None:
            _refuse(admitted, request, "unknown_key", None)
            raise HTTPException(status_code=401, detail="Invalid or revoked API key")
        key = WriteKey(id=row.id, name=row.name)
        if row.revoked_at is not None:
            _refuse(admitted, request, "revoked_key", key)
            raise HTTPException(status_code=401, detail="Invalid or revoked API key")
        if row.scope != "write":
            _refuse(admitted, request, "read_scoped_key", key)
            raise HTTPException(status_code=403, detail="Write access requires a write-scoped API key")
        return _admit(admitted, request, WriteAdmission(granted_by="write_key", account=account, key=key))
    if accounts and account is not None:
        return _admit(admitted, request, WriteAdmission(granted_by="account", account=account))
    _refuse(admitted, request, "no_grant", None)
    raise AdmissionRequired(("write_key", "account") if accounts else ("write_key",))


# The key gates run on the event loop, as the handlers they stand before do: in a thread
# pool their session's reads would interleave with another request's transaction on the
# connection the application's SQLite sessions share.


async def require_write_access(
    request: Request, admitted: Admitted = Depends(admitted_request), db: Session = Depends(get_db)
) -> None:
    """Dependency for a write a gated registry grants only to an operator's write key."""

    admit_write(admitted, request, db, accounts=False)


async def require_account_write_access(
    request: Request, admitted: Admitted = Depends(admitted_request), db: Session = Depends(get_db)
) -> None:
    """Dependency for a write a gated registry grants to an account too."""

    admit_write(admitted, request, db, accounts=True)


def _record(
    admitted: Admitted,
    request: Request,
    *,
    event: Literal["admitted", "refused"],
    granted_by: GrantedBy | None = None,
    reason: RefusalReason | None = None,
    key: WriteKey | None = None,
) -> None:
    request.scope.setdefault("state", {})[JUDGEMENT_KEY] = WriteJudgement(
        event=event,
        operation=admitted.binding.operation,
        resource=admitted.binding.resource,
        principal=principal_text(admitted.request.principal),
        request_id=admitted.request.request_id,
        exact_retry=admitted.exact_retry,
        granted_by=granted_by,
        reason=reason,
        key=key,
        account=admitted.account,
    )


def _admit(admitted: Admitted, request: Request, admission: WriteAdmission) -> WriteAdmission:
    _record(admitted, request, event="admitted", granted_by=admission.granted_by, key=admission.key)
    return admission


def _refuse(admitted: Admitted, request: Request, reason: RefusalReason, key: WriteKey | None) -> None:
    _record(admitted, request, event="refused", reason=reason, key=key)
