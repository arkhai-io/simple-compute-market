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
write keys and an authenticated account. The rule records its judgement of each
write on the request's state, which the registry's write attribution reads to log
the write once its route has answered (:mod:`core_registry.api.write_attribution`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

from fastapi import Request
from fastapi.responses import JSONResponse
from market_authenticated_requests import Admitted, AdmissionCore, AuthenticatedRequestsSettings
from market_identity import AccountIssuer, AccountView, Identity, Signer, principal_text
from request_replay import Entry, Outcome, ReplayStore, Row
from sqlalchemy.orm import Session

from core_registry.api.api_key_auth import find_api_key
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
    #: The write rule refused the presented key: it matches no stored key, or a
    #: revoked one, answered alike.
    KEY_REFUSED = "key_refused"
    #: The write rule refused the presented key for its scope: it grants reads only.
    KEY_NOT_WRITE_SCOPED = "key_not_write_scoped"
    #: The write-key check was sent no key to judge.
    KEY_REQUIRED = "key_required"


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


class KeyRefused(Exception):
    """The write rule's judgement against a presented key, or the write-key check's
    refusal of a request presenting none.

    Answered with its status, its code and its detail
    (:func:`key_refused_response`), so a caller tells a refusal of the key itself
    from the request admission's refusals, which answer the same statuses.
    """

    def __init__(self, status_code: int, code: RegistryRefusalCode, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail


def key_refused_response(request: Request, refusal: Exception) -> JSONResponse:
    """The registry's answer to :class:`KeyRefused`, which the admission core signs
    as it signs everything a route answers."""

    assert isinstance(refusal, KeyRefused)
    return JSONResponse(
        status_code=refusal.status_code,
        content={"code": refusal.code.value, "detail": refusal.detail},
    )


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
    raw = presented_key(request)
    if raw is not None:
        return judge_key(admitted, request, db, raw)
    if accounts and account is not None:
        return _admit(admitted, request, WriteAdmission(granted_by="account", account=account))
    _refuse(admitted, request, "no_grant", None)
    raise AdmissionRequired(("write_key", "account") if accounts else ("write_key",))


def presented_key(request: Request) -> str | None:
    """The key a request presents as ``Authorization: Bearer``, or ``None`` when it
    presents none: a header of another scheme sends no key, as the read gate reads
    it."""

    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("Bearer "):
        return None
    return authorization.removeprefix("Bearer ").strip()


_INVALID_KEY_DETAIL = "Invalid or revoked API key"


def judge_key(admitted: Admitted, request: Request, db: Session, raw: str) -> WriteAdmission:
    """Judge a presented key by the write rule, and record the judgement.

    A valid write-scoped key is granted, naming it; an unknown or revoked key is
    refused 401 ``key_refused`` and a read-scoped one 403
    ``key_not_write_scoped``. A revoked key and an unknown one are answered
    alike, after the same one query, so a caller cannot tell them apart; only
    the recorded judgement names the revoked key. The judgement names a key by
    its id and name, never its secret or hash.
    """

    row = find_api_key(db, raw) if raw else None
    if row is None:
        _refuse(admitted, request, "unknown_key", None)
        raise KeyRefused(401, RegistryRefusalCode.KEY_REFUSED, _INVALID_KEY_DETAIL)
    key = WriteKey(id=row.id, name=row.name)
    if row.revoked_at is not None:
        _refuse(admitted, request, "revoked_key", key)
        raise KeyRefused(401, RegistryRefusalCode.KEY_REFUSED, _INVALID_KEY_DETAIL)
    if row.scope != "write":
        _refuse(admitted, request, "read_scoped_key", key)
        raise KeyRefused(403, RegistryRefusalCode.KEY_NOT_WRITE_SCOPED, "Write access requires a write-scoped API key")
    return _admit(admitted, request, WriteAdmission(granted_by="write_key", account=admitted.account, key=key))


def refuse_missing_key(admitted: Admitted, request: Request) -> KeyRefused:
    """Record a request that needed a key and presented none, and give its 401
    ``key_required``.

    Recorded as ``no_grant``, the refusal of a request presenting no grant, so the
    registry's write attribution logs it as it logs any gated write without one.
    """

    _refuse(admitted, request, "no_grant", None)
    return KeyRefused(401, RegistryRefusalCode.KEY_REQUIRED, "A bearer key is required")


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
