"""The storefront-connection consent and paid-grant wire: every body, answer, record
and digest an account service and a connection service exchange.

An account service holds a seller's consent to what a storefront connection receives,
mints the paid key that consent names, and delivers it to the connection service. This
module is the one definition of those messages' forms, so that the two services cannot
disagree about a member or a spelling. Every form is exact: an undefined or missing
member is refused, which an authority answers as ``malformed_request``.

The forms state what an account service owes. They implement no authority: nothing here
records a consent or an attempt or decides a request, a signature is made only with the
signer the caller gives, and no function reads a clock, so the caller passes its own
process's instant.

No message carries a secret but the delivery, which is a request, and no message
carries a fingerprint: every binding is a complete principal and a full digest.
"""

from __future__ import annotations

import base64
import binascii
import datetime
import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Annotated, Any, ClassVar, Literal

from joserfc import jwk, jws
from joserfc.errors import JoseError
from pydantic import (
    AfterValidator,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationError,
    model_serializer,
    model_validator,
)

from market_identity.canonical import canonical_json, frame_fields
from market_identity.exact_retry import ExactRetry
from market_identity.models import ContractModel, Identity, IdentityScheme
from market_identity.records import principal_identity, principal_text
from market_identity.registry import Signer

CONSENT_DETAIL_TYPE = "arkhai.storefront-connection.v1"
CONSENT_RECORD_FORMAT = "arkhai.storefront-connection-consent.v1"
CONSENT_RECORD_TYPE = "arkhai-storefront-consent+jws"
DELIVERY_STATUS_FORMAT = "arkhai.storefront-connection-delivery-status.v1"

#: The role of the connection service's requests to the account service.
ROLE_CONNECTION_SERVICE = "connection-service"
#: The role of the account service's requests to the connection service.
ROLE_CONNECTION_DELIVERY = "connection-delivery"

#: The permissions of a paid key, in their one order.
PAID_PERMISSIONS: tuple[str, ...] = (
    "transactions:read",
    "transactions:attach",
    "events:start",
    "events:stop",
    "events:reverse",
    "balances:read",
    "cases:read",
    "cases:file",
    "cases:append",
)

#: How long an approval holds from the approval instant, exclusive.
APPROVAL_SECONDS = 600
#: How long an attempt's window holds from its start, exclusive.
WINDOW_SECONDS = 600
#: How long after its request's origin a consent may still be committed, inclusive.
CONSENT_COMMIT_SECONDS = 600
#: The most registries one connection names.
MAX_REGISTRIES = 8

_INSTANT_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_FINGERPRINT_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_DIGEST_BYTES = 32


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    """Decode canonical unpadded base64url, refusing any other spelling."""

    try:
        raw = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("value must be unpadded base64url") from exc
    if _b64(raw) != value:
        raise ValueError("value must be canonical unpadded base64url")
    return raw


def parse_instant(value: str) -> int:
    """The Unix second of a wire instant, a whole UTC second written one way."""

    parsed = datetime.datetime.strptime(value, _INSTANT_FORMAT)
    if parsed.strftime(_INSTANT_FORMAT) != value:
        raise ValueError("an instant is written YYYY-MM-DDTHH:MM:SSZ")
    return int(parsed.replace(tzinfo=datetime.timezone.utc).timestamp())


def _check_instant(value: str) -> str:
    parse_instant(value)
    return value


def _check_digest(value: str) -> str:
    if len(_unb64(value)) != _DIGEST_BYTES:
        raise ValueError("a digest is 32 bytes in unpadded base64url")
    return value


def _check_principal(value: str) -> str:
    if principal_text(principal_identity(value)) != value:
        raise ValueError("a principal is written in its canonical spelling")
    return value


def _check_base64url(value: str) -> str:
    _unb64(value)
    return value


Instant = Annotated[str, AfterValidator(_check_instant)]
Digest = Annotated[str, AfterValidator(_check_digest)]
PrincipalText = Annotated[str, AfterValidator(_check_principal)]
#: An identifier of the wire: a connection, an attempt, an approval or a standing
#: record, the first two of which travel as a signed request's resource and in its path.
Token = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$", max_length=128)]
Text = Annotated[str, Field(min_length=1)]


def _array(value: object) -> object:
    """A JSON array already decoded into a list, as the tuple it spells. A list only: a
    set would choose the order of a form that has one spelling."""

    return tuple(value) if isinstance(value, list) else value


_ARRAY = BeforeValidator(_array)


class WireModel(ContractModel):
    """A closed wire form.

    ``_absent_when_none`` names the members the form leaves out, and never writes as
    ``null``: the model refuses an explicit ``null`` for one and serializes none.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)
    _absent_when_none: ClassVar[tuple[str, ...]] = ()

    @model_validator(mode="before")
    @classmethod
    def refuse_null_for_an_absent_member(cls, data: object) -> object:
        if isinstance(data, dict):
            for name in cls._absent_when_none:
                if name in data and data[name] is None:
                    raise ValueError(f"{name} is omitted, never null")
        return data

    @model_serializer(mode="wrap")
    def leave_out_absent_members(self, handler: Any) -> dict[str, Any]:
        value = handler(self)
        for name in self._absent_when_none:
            if value.get(name) is None:
                value.pop(name, None)
        return value

    def wire(self) -> dict[str, Any]:
        """The form's JSON value."""

        return self.model_dump(mode="json")


# --- Digests and fingerprints -------------------------------------------------


class KeyKind(str, Enum):
    """What a displayed key identifies; the value is its digest's framing label."""

    STOREFRONT_PRINCIPAL = "arkhai.storefront-principal.v1"
    CLIENT_KEY = "arkhai.storefront-client-key.v1"


def key_digest(identity: Identity, kind: KeyKind) -> str:
    """The full digest of a storefront principal or a connection's client key."""

    framed = frame_fields((kind.value, identity.scheme.value, identity.identifier))
    return _b64(hashlib.sha256(framed).digest())


def client_key_digest(client_key: Identity) -> str:
    """The digest every binding names a connection's client key by."""

    return key_digest(client_key, KeyKind.CLIENT_KEY)


def key_fingerprint(identity: Identity, kind: KeyKind) -> str:
    """A key's display fingerprint: its digest's first 80 bits in Crockford base 32,
    as four groups of four.

    It is for a person to compare and authorizes nothing: no message carries one and
    no check of a message compares one, since a receiver that bound a key by it would
    rest authorization on 80 bits.
    """

    bits = int.from_bytes(_unb64(key_digest(identity, kind))[:10], "big")
    text = "".join(_FINGERPRINT_ALPHABET[(bits >> shift) & 31] for shift in range(75, -1, -5))
    return "-".join(text[start : start + 4] for start in range(0, 16, 4))


def permissions_digest(permissions: Sequence[str] = PAID_PERMISSIONS) -> str:
    """The digest a binding names the ordered permissions by."""

    return _b64(hashlib.sha256(canonical_json(list(permissions))).digest())


# --- The typed details --------------------------------------------------------


class Storefront(WireModel):
    """The storefront a consent binds, by its complete principal and the full digest
    of the connection's client key."""

    name: Text
    base_url: Text
    principal: PrincipalText
    client_key_digest: Digest


class RegistryWriteCredential(WireModel):
    credential: Literal["registry-write"]
    dedication: Literal["dedicated"]
    registry: Text


class PaymentsCredential(WireModel):
    credential: Literal["payments"]
    permissions: Annotated[tuple[str, ...], _ARRAY]

    @model_validator(mode="after")
    def permissions_are_the_paid_set(self) -> PaymentsCredential:
        # Never an empty list: the key provider grants everything to one.
        if self.permissions != PAID_PERMISSIONS:
            raise ValueError("permissions are the paid set, in its order")
        return self


Credential = Annotated[
    RegistryWriteCredential | PaymentsCredential, Field(discriminator="credential")
]


class ConsentDetails(WireModel):
    """The ``arkhai.storefront-connection.v1`` authorization detail: everything a
    seller is shown and consents to, in one spelling."""

    type: Literal["arkhai.storefront-connection.v1"]
    connection: Token
    storefront: Storefront
    case: Literal["paid", "introductions"]
    registries: Annotated[
        tuple[Text, ...], _ARRAY, Field(min_length=1, max_length=MAX_REGISTRIES)
    ]
    credentials: Annotated[tuple[Credential, ...], _ARRAY]
    #: What the account service holds for the connection and never delivers.
    retained: Annotated[tuple[Text, ...], _ARRAY]
    replaces: Token | None

    @model_validator(mode="after")
    def one_spelling(self) -> ConsentDetails:
        if list(self.registries) != sorted(set(self.registries)):
            raise ValueError("registries are in ascending order without duplicates")
        expected: list[tuple[str, str | None]] = [
            ("registry-write", name) for name in self.registries
        ]
        if self.case == "paid":
            expected.append(("payments", None))
        stated = [
            (item.credential, getattr(item, "registry", None)) for item in self.credentials
        ]
        if stated != expected:
            raise ValueError(
                "credentials are one registry-write per registry, then payments when paid"
            )
        if len(self.retained) != (1 if self.case == "paid" else 0):
            raise ValueError("a paid detail retains one permission and no other detail any")
        if set(self.retained) & set(PAID_PERMISSIONS):
            raise ValueError("a retained permission is never one that is delivered")
        return self


def details_digest(details: ConsentDetails) -> str:
    """The digest a grant, a report and a withdrawal name the consented details by."""

    return _b64(hashlib.sha256(canonical_json(details.wire())).digest())


# --- Requests -----------------------------------------------------------------


class Recipient(WireModel):
    """The original proven client a paid key is delivered for."""

    principal: PrincipalText
    client_key_digest: Digest


class Window(WireModel):
    """An attempt's window: its start and the exclusive end 600 seconds later."""

    starts_at: Instant
    ends_at: Instant

    @model_validator(mode="after")
    def lasts_the_window(self) -> Window:
        if parse_instant(self.ends_at) - parse_instant(self.starts_at) != WINDOW_SECONDS:
            raise ValueError("a window ends 600 seconds after it starts")
        return self


class AttemptBinding(WireModel):
    """The members every message about an attempt names, compared whole."""

    attempt: Token
    connection: Token
    approval: Token
    payee: Text
    permissions_digest: Digest
    recipient: Recipient
    window: Window


class KeyBinding(AttemptBinding):
    """An attempt's binding once a key exists."""

    key_id: Text


class ConnectionRequest(WireModel):
    """The body of a consent-state read and of a readiness request."""

    connection: Token


class GrantRequest(AttemptBinding):
    details_digest: Digest


class GrantStateRequest(WireModel):
    connection: Token
    attempt: Token


AcknowledgementKind = Literal["installed", "verified"]


class AcknowledgeRequest(WireModel):
    connection: Token
    standing_record: Token
    details_digest: Digest
    kind: AcknowledgementKind
    recorded_at: Instant


class WithdrawRequest(WireModel):
    """A withdrawal, stating a cause the connection service may give: ``withdrawn`` is
    the seller's and ``replaced`` follows from a recorded ``verified`` report."""

    connection: Token
    standing_record: Token
    details_digest: Digest
    cause: Literal["disconnected", "lapsed", "failed"]


class Delivery(KeyBinding):
    """The one message carrying the paid key, a request so that it is never recorded
    or answered again."""

    secret: Text = Field(repr=False)


class Fence(KeyBinding):
    """A request to move one exact attempt from ``awaiting`` to ``fenced``."""


# --- Answers ------------------------------------------------------------------


class ConsentAnswer(WireModel):
    """The answer to a consent request while it is pending. It holds no device code."""

    user_code: Text
    verification_uri: Text
    expires_at: Instant
    interval: Annotated[int, Field(gt=0)]


class Approval(WireModel):
    """The approval's state and bounds. ``valid_until`` is the approval's exclusive
    end, ``null`` while nothing was approved; ``expires_at`` is the pending code's."""

    state: Literal["pending", "approved", "denied", "expired"]
    expires_at: Instant
    valid_until: Instant | None


class Standing(WireModel):
    """The standing record. ``ended`` means every revocation owed is confirmed, so a
    record that has begun to end and still owes one reads ``revoking``."""

    _absent_when_none: ClassVar[tuple[str, ...]] = ("cause",)

    id: Token
    state: Literal["active", "revoking", "ended"]
    cause: Literal["withdrawn", "disconnected", "replaced", "lapsed", "failed"] | None = None

    @model_validator(mode="after")
    def cause_exactly_when_ending(self) -> Standing:
        if (self.cause is None) != (self.state == "active"):
            raise ValueError("a cause is stated exactly when the record is not active")
        return self


class StateRead(WireModel):
    """The one authoritative read of a consent for its whole life.

    ``approved`` is read only before the approval's end; from that instant on a
    given approval reads ``expired``, its records kept.
    """

    connection: Token
    approval: Approval
    standing: Standing | None
    record: Text | None
    read_at: Instant
    valid_until: Instant

    @model_validator(mode="after")
    def records_exist_together_once_approved(self) -> StateRead:
        approved = self.record is not None
        if (self.standing is not None) != approved or (
            self.approval.valid_until is not None
        ) != approved:
            raise ValueError("standing, record and the approval's end exist together")
        state = self.approval.state
        if (state == "approved" and not approved) or (
            state in ("pending", "denied") and approved
        ):
            raise ValueError("an approval state and its records disagree")
        end = self.approval.valid_until
        if end is not None and state in ("approved", "expired"):
            if (parse_instant(self.read_at) < parse_instant(end)) != (state == "approved"):
                raise ValueError("an approval reads approved exactly before its end")
        return self


class GrantAnswer(WireModel):
    attempt: Token
    state: Literal["minted"]
    key_id: Text


class KeyStateAnswer(WireModel):
    """An attempt's key state. ``not_minted`` is stated only for an attempt closed so
    that no later mint is possible."""

    attempt: Token
    state: Literal["minted", "revoking", "revoked", "not_minted"]
    key_id: Text | None

    @model_validator(mode="after")
    def key_id_exactly_when_minted(self) -> KeyStateAnswer:
        if (self.key_id is None) != (self.state == "not_minted"):
            raise ValueError("key_id is null exactly for not_minted")
        return self


class AcknowledgeAnswer(WireModel):
    """The furthest kind ever recorded and the standing record as it is. It confirms
    no revocation, closes no attempt and discharges no cleanup."""

    recorded: AcknowledgementKind | None
    standing: Standing


class WithdrawAnswer(WireModel):
    standing: Standing


class ReadinessAnswer(WireModel):
    """The relay's envelope: the payments service's signed answer as its exact bytes,
    which this wire neither parses nor verifies."""

    connection: Token
    readiness: Annotated[str, Field(min_length=1), AfterValidator(_check_base64url)]

    @classmethod
    def relay(cls, connection: str, answer: bytes) -> ReadinessAnswer:
        return cls(connection=connection, readiness=_b64(answer))

    def answer_bytes(self) -> bytes:
        return _unb64(self.readiness)


class FirstAcknowledgement(WireModel):
    kind: AcknowledgementKind
    at: Instant


class CustodyStatus(AttemptBinding):
    """The delivery's receipt, the status read's answer and the fence's answer.

    ``acknowledged``, ``fenced`` and ``withdrawn`` are terminal. ``awaiting`` and
    ``sealed`` decide nothing. ``key_id`` is ``null`` only in ``awaiting`` or
    ``fenced``, while the connection service has not learned it; the other states
    each had a key.
    """

    _absent_when_none: ClassVar[tuple[str, ...]] = ("first_acknowledgement",)

    format: Literal["arkhai.storefront-connection-delivery-status.v1"]
    key_id: Text | None
    state: Literal["awaiting", "sealed", "fenced", "acknowledged", "withdrawn"]
    first_acknowledgement: FirstAcknowledgement | None = None

    @model_validator(mode="after")
    def members_follow_the_state(self) -> CustodyStatus:
        if self.key_id is None and self.state not in ("awaiting", "fenced"):
            raise ValueError("a sealed, acknowledged or withdrawn attempt names its key")
        if (self.first_acknowledgement is not None) != (self.state == "acknowledged"):
            raise ValueError("first_acknowledgement is stated exactly when acknowledged")
        return self


class RefusalBody(WireModel):
    """A refusal's whole body: its code and no cause, detail or other member."""

    code: Text


def same_attempt_binding(first: AttemptBinding, second: AttemptBinding) -> bool:
    """Whether two messages about an attempt bind it alike.

    Every member of the binding is compared whole, and the key id where both state
    one: a grant request has none yet, and a status may not have learned it, which
    the forms admit only in ``awaiting`` and ``fenced``. An attempt has at most one
    key.
    """

    if any(
        getattr(first, name) != getattr(second, name) for name in AttemptBinding.model_fields
    ):
        return False
    keys = {getattr(first, "key_id", None), getattr(second, "key_id", None)} - {None}
    return len(keys) <= 1


# --- Operations and refusals --------------------------------------------------


@dataclass(frozen=True)
class Refusal:
    """A refusal code of this wire.

    ``final`` is false where the authority asks to be asked again, having recorded
    nothing as the outcome. What a refusal shows depends on the operation it answers:
    see :meth:`Operation.proves_nothing`.
    """

    code: str
    status: int
    final: bool = True


def _refusals(*entries: Refusal) -> dict[str, Refusal]:
    return {entry.code: entry for entry in entries}


REFUSALS: dict[str, Refusal] = _refusals(
    Refusal("malformed_request", 422),
    Refusal("consent_mismatch", 409),
    Refusal("paid_connections_not_offered", 409),
    Refusal("storefront_connections_off", 503, final=False),
    Refusal("paid_connections_unavailable", 503, final=False),
    Refusal("consent_requests_limited", 429),
    Refusal("consent_code_unavailable", 503),
    Refusal("slow_down", 400),
    Refusal("grant_in_progress", 409),
    Refusal("issuance_unresolved", 503),
    Refusal("grant_exists", 409),
    Refusal("grant_refused", 502),
    Refusal("consent_lapsed", 410),
    Refusal("grant_window_lapsed", 410),
    Refusal("connection_withdrawn", 410),
    Refusal("grant_closed", 409),
    Refusal("consent_not_approved", 409),
    Refusal("consent_request_lapsed", 410),
    Refusal("connection_not_found", 404),
    Refusal("attempt_pending", 503, final=False),
    Refusal("delivery_unresolved", 503, final=False),
    Refusal("grant_missing", 409),
    Refusal("payout_readiness_unavailable", 503),
    Refusal("delivery_fenced", 409),
    Refusal("delivery_concluded", 409),
    Refusal("delivery_mismatch", 409),
    Refusal("attempt_not_found", 404),
)


@dataclass(frozen=True)
class Operation:
    """One operation of the wire. ``path`` names its resource in braces; the signed
    request's resource is the connection or the attempt, as ``resource`` says."""

    name: str
    method: str
    path: str
    resource: Literal["connection", "attempt"]
    exact_retry: ExactRetry
    role: str
    request: type[WireModel] | None
    answers: tuple[type[WireModel], ...]
    refusals: tuple[str, ...]
    #: The listed refusals that show nothing here.
    inconclusive: frozenset[str]

    def proves_nothing(self, code: str) -> bool:
        """Whether a caller refused ``code`` here may infer nothing about what was or
        was not recorded or issued. A refusal the operation does not list shows
        nothing."""

        return code not in self.refusals or code in self.inconclusive


def _account(
    name: str,
    path: str,
    request: type[WireModel],
    answers: tuple[type[WireModel], ...],
    refusals: tuple[str, ...],
    *,
    inconclusive: tuple[str, ...],
    resource: Literal["connection", "attempt"] = "connection",
    exact_retry: ExactRetry = ExactRetry.RERUN,
) -> Operation:
    return Operation(
        name, "POST", f"/connections/{path}", resource, exact_retry,
        ROLE_CONNECTION_SERVICE, request, answers, ("malformed_request", *refusals),
        frozenset(inconclusive),
    )


#: The operations the account service serves to the connection service.
ACCOUNT_OPERATIONS: dict[str, Operation] = {
    operation.name: operation
    for operation in (
        _account(
            "consent_request", "consents", ConsentDetails,
            # Once a consent is decided, a repeat answers its state and no code.
            (ConsentAnswer, StateRead),
            (
                "consent_mismatch", "paid_connections_not_offered",
                "storefront_connections_off", "paid_connections_unavailable",
                "consent_requests_limited", "consent_code_unavailable",
                "consent_request_lapsed",
            ),
            inconclusive=("storefront_connections_off", "paid_connections_unavailable"),
        ),
        _account(
            "consent_state", "{connection}/state", ConnectionRequest, (StateRead,),
            ("connection_not_found", "slow_down"),
            # ``connection_not_found`` shows that no standing record exists only on a
            # state read made after the consent request's commit bound passed, by a
            # caller that never held an answer showing the connection. The caller
            # judges that; the refusal alone shows nothing.
            inconclusive=("connection_not_found", "slow_down"),
        ),
        _account(
            "grant", "{connection}/grant", GrantRequest, (GrantAnswer,),
            (
                "connection_not_found", "consent_mismatch", "consent_not_approved",
                "storefront_connections_off", "paid_connections_unavailable",
                "paid_connections_not_offered", "grant_in_progress", "issuance_unresolved",
                "grant_exists", "grant_refused",
                "consent_lapsed", "grant_window_lapsed", "connection_withdrawn",
                "grant_closed", "attempt_pending",
            ),
            # None of these says what became of the attempt: only its key state does.
            inconclusive=(
                "connection_not_found", "consent_mismatch", "consent_not_approved",
                "storefront_connections_off",
                "paid_connections_unavailable", "grant_in_progress", "issuance_unresolved",
                "grant_exists", "grant_closed", "attempt_pending",
            ),
        ),
        _account(
            "grant_state", "{connection}/grant/{attempt}", GrantStateRequest, (KeyStateAnswer,),
            ("connection_not_found", "attempt_pending"), resource="attempt",
            inconclusive=("connection_not_found", "attempt_pending"),
        ),
        _account(
            "acknowledge", "{connection}/acknowledge", AcknowledgeRequest, (AcknowledgeAnswer,),
            ("connection_not_found", "consent_mismatch", "grant_missing", "delivery_unresolved"),
            inconclusive=("connection_not_found", "delivery_unresolved"),
        ),
        _account(
            "withdraw", "{connection}/withdraw", WithdrawRequest, (WithdrawAnswer,),
            ("connection_not_found", "consent_mismatch"),
            inconclusive=("connection_not_found",), exact_retry=ExactRetry.RECORDED,
        ),
        _account(
            "payout_readiness", "{connection}/payout-readiness", ConnectionRequest,
            (ReadinessAnswer,), ("connection_not_found", "payout_readiness_unavailable"),
            inconclusive=("connection_not_found",),
        ),
    )
}

_DELIVERIES = "/v1/storefront-connection-deliveries/{attempt}"


def _delivery(
    name: str,
    method: str,
    path: str,
    request: type[WireModel] | None,
    refusals: tuple[str, ...],
    *,
    exact_retry: ExactRetry = ExactRetry.RERUN,
) -> Operation:
    # No refusal of a delivery route, ``malformed_request`` included, is evidence of
    # an attempt's state: only a verified custody status is.
    return Operation(
        name, method, path, "attempt", exact_retry, ROLE_CONNECTION_DELIVERY,
        request, (CustodyStatus,), refusals, frozenset(refusals),
    )


#: The operations the connection service serves to the account service.
DELIVERY_OPERATIONS: dict[str, Operation] = {
    operation.name: operation
    for operation in (
        _delivery(
            "storefront-connection.deliver", "PUT", _DELIVERIES, Delivery,
            (
                "malformed_request", "delivery_mismatch", "delivery_fenced",
                "delivery_concluded", "attempt_not_found",
            ),
            exact_retry=ExactRetry.RECORDED,
        ),
        _delivery(
            "storefront-connection.delivery-status", "GET", _DELIVERIES, None,
            ("attempt_not_found",),
        ),
        _delivery(
            "storefront-connection.fence-delivery", "POST", f"{_DELIVERIES}/fence", Fence,
            ("malformed_request", "delivery_mismatch", "attempt_not_found"),
        ),
    )
}


# --- The consent record -------------------------------------------------------


class ConsentRecord(WireModel):
    """The claims of the consent record. The approval it names is the only authority to
    issue and is short-lived; the standing record it names authorizes nothing."""

    format: Literal["arkhai.storefront-connection-consent.v1"]
    audience: PrincipalText
    account: Text
    approval: Token
    standing_record: Token
    details: ConsentDetails
    approved_at: Instant
    valid_until: Instant

    @model_validator(mode="after")
    def approval_lasts_its_bound(self) -> ConsentRecord:
        if parse_instant(self.valid_until) - parse_instant(self.approved_at) != APPROVAL_SECONDS:
            raise ValueError("an approval ends 600 seconds after it is given")
        return self

    def holds_for_account_service(self, instant: int) -> bool:
        """The account service's judgement of the approval on its own clock: from
        the approval instant, inclusive, to the end, exclusive."""

        return parse_instant(self.approved_at) <= instant < parse_instant(self.valid_until)

    def holds_for_connection_service(self, instant: int, *, clock_tolerance: int) -> bool:
        """The connection service's judgement: the end alone, ``clock_tolerance``
        seconds early.

        The approval instant is not judged: a lower bound on a second clock would
        refuse a fresh approval for ordinary skew and protect nothing, since the
        account service judges every paid mint.
        """

        if clock_tolerance < 0:
            raise ValueError("a clock tolerance never moves the end later")
        return instant < parse_instant(self.valid_until) - clock_tolerance


class ConsentRecordRefused(ValueError):
    """A consent record that does not hold."""


def sign_consent_record(signer: Signer, record: ConsentRecord) -> str:
    """The record as a compact JWS under the consent signer, whose principal is its
    ``kid``."""

    if signer.identity.scheme != IdentityScheme.ED25519:
        raise ValueError("a consent signer is an ed25519 principal")
    return _compact_jws(signer, _record_header(signer.identity), record.wire())


def _record_header(consent_signer: Identity) -> dict[str, str]:
    return {"alg": "EdDSA", "typ": CONSENT_RECORD_TYPE, "kid": principal_text(consent_signer)}


def _compact_jws(signer: Signer, header: dict[str, Any], claims: dict[str, Any]) -> str:
    """The one framing of a consent record, which the kit's fixtures share."""

    signing_input = f"{_b64(canonical_json(header))}.{_b64(canonical_json(claims))}"
    return f"{signing_input}.{_b64(signer.sign(signing_input.encode('ascii')))}"


def verify_consent_record(
    compact: str,
    *,
    consent_signer: Identity,
    audience: Identity,
    details: ConsentDetails,
) -> ConsentRecord:
    """The record ``compact`` holds, verified under the pinned consent signer,
    addressed to ``audience`` and naming exactly ``details``.

    A record stays evidence after its approval ends, so this reads no clock; a
    caller about to act on the approval asks the record for its own party's
    judgement.
    """

    if consent_signer.scheme != IdentityScheme.ED25519:
        raise ConsentRecordRefused("a consent signer is an ed25519 principal")
    key = jwk.OKPKey.import_key(
        {"kty": "OKP", "crv": "Ed25519", "x": consent_signer.identifier}
    )
    try:
        token = jws.deserialize_compact(compact, key, algorithms=["EdDSA"])
    except (JoseError, ValueError) as exc:
        raise ConsentRecordRefused("the record's signature does not verify") from exc
    if token.protected != _record_header(consent_signer):
        raise ConsentRecordRefused("the record's header is not a consent record's")
    try:
        record = ConsentRecord.model_validate_json(token.payload)
    except ValidationError as exc:
        raise ConsentRecordRefused("the record's claims are not a consent record's") from exc
    if record.audience != principal_text(audience):
        raise ConsentRecordRefused("the record is addressed to another service")
    if record.details != details:
        raise ConsentRecordRefused("the record's details differ from the request's")
    return record


__all__ = [
    "ACCOUNT_OPERATIONS",
    "APPROVAL_SECONDS",
    "AcknowledgeAnswer",
    "AcknowledgeRequest",
    "Approval",
    "AttemptBinding",
    "CONSENT_COMMIT_SECONDS",
    "CONSENT_DETAIL_TYPE",
    "CONSENT_RECORD_FORMAT",
    "CONSENT_RECORD_TYPE",
    "ConnectionRequest",
    "ConsentAnswer",
    "ConsentDetails",
    "ConsentRecord",
    "ConsentRecordRefused",
    "CustodyStatus",
    "DELIVERY_OPERATIONS",
    "DELIVERY_STATUS_FORMAT",
    "Delivery",
    "Fence",
    "FirstAcknowledgement",
    "GrantAnswer",
    "GrantRequest",
    "GrantStateRequest",
    "KeyBinding",
    "KeyKind",
    "KeyStateAnswer",
    "MAX_REGISTRIES",
    "Operation",
    "PAID_PERMISSIONS",
    "PaymentsCredential",
    "REFUSALS",
    "ROLE_CONNECTION_DELIVERY",
    "ROLE_CONNECTION_SERVICE",
    "ReadinessAnswer",
    "Recipient",
    "Refusal",
    "RefusalBody",
    "RegistryWriteCredential",
    "StateRead",
    "Standing",
    "Storefront",
    "WINDOW_SECONDS",
    "Window",
    "WireModel",
    "WithdrawAnswer",
    "WithdrawRequest",
    "client_key_digest",
    "details_digest",
    "key_digest",
    "key_fingerprint",
    "parse_instant",
    "permissions_digest",
    "same_attempt_binding",
    "sign_consent_record",
    "verify_consent_record",
]
