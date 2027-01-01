"""The wire models of the lane doubles' controls.

A scenario programs a double through when→then rules and moves it through a few
direct controls: its injected time, funding, signer rotation and a rate part's
further reservation at payments, a decision or close outside any rule at mediation,
and at the account service the account that signs in, a device code's approval
and the end of an account's refresh tokens. The API-credits lane's sample app
serves the time control and the status alone. Every refusal a control gives has
one body, ``{"code", "message"}``, and is raised and carried as one error,
``ControlError``, on both sides of the wire.

A rule always states its ``match``: ``{}`` is a stated scope, every call of its
double, and an absent ``match`` is refused, so a rule never matches more than its
author wrote down. Rulings and effects validate against the vendored mediation
contract, so a rule cannot program a ruling the contract does not allow.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from jsonschema import ValidationError as SchemaValidationError
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from injected_time import check_instant
from market_arkhai_mediation import contract

Double = Literal["payments", "mediation", "account"]
#: Every party serving control routes: the three doubles, and the API-credits
#: lane's sample app, which serves only the time control and the status.
ControlParty = Literal["payments", "mediation", "account", "sample-app"]

#: The request properties each double's rules may match on. Payments matches its
#: API route (``transactions``, ``snapshot``, ``mandate``, ``attachments``,
#: ``events``, ``balances``), the authenticated account, an event's kind and the
#: transaction; mediation matches the operation, the filing party, the claim's
#: kind and cause, and the transaction; the account service matches its endpoint
#: (``metadata``, ``authorize``, ``device_authorization``, ``token``,
#: ``writeback``, ``revocation``).
MATCH_KEYS: dict[Double, frozenset[str]] = {
    "payments": frozenset({"route", "account", "event", "transaction"}),
    "mediation": frozenset({"operation", "filer", "kind", "cause", "transaction"}),
    "account": frozenset({"route"}),
}

#: The actions a rule of each double may take. Filing overrides and rulings are
#: mediation's decisions; refusals and transport faults apply to every double.
ACTIONS: dict[Double, frozenset[str]] = {
    "payments": frozenset({"refusal", "drop_response_after_commit", "unavailable"}),
    "mediation": frozenset({"refusal", "drop_response_after_commit", "unavailable",
                            "filing_answer", "ruling"}),
    "account": frozenset({"refusal", "drop_response_after_commit", "unavailable"}),
}

ControlCode = Literal[
    "invalid_request",
    "authentication_required",
    "rule_exists",
    "rule_not_found",
    "rule_not_waiting",
    "case_not_found",
    "case_closed",
    # Closing a mediation case whose ruling is not yet fully applied: the
    # contract's closed entry follows every effect's application.
    "case_applying",
    "account_not_found",
    # A control that must reach payments and could not, such as closing a
    # mediation case whose extensions payments did not lift.
    "payments_unavailable",
    # The time control's refusals, the time component's own: a body that is not
    # exactly {"now": <instant>}, and an instant earlier than the party's.
    "invalid_time",
    "time_moves_forward",
    # The payments double's reservation control's refusals: a transaction it
    # does not hold, and one with no started, unstopped rate part to reserve.
    "transaction_not_found",
    "no_running_rate_part",
    # The account double's device approval: a user code it never issued, or
    # one past its expiry or already approved.
    "device_code_not_found",
    "device_code_not_pending",
    # A device approval with no account programmed to sign in.
    "no_account_programmed",
]

# A rule id sits in a control route's path, so it is restricted to characters
# that need no escaping there.
RuleId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,128}$")]
MinorUnits = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]*$")]
#: An instant on the wire, Unix seconds: strict, so a string, a float or a boolean
#: is never taken for one, then held to the time component's range.
Instant = Annotated[int, Field(strict=True), AfterValidator(check_instant)]


class ControlError(Exception):
    """A control's refusal: the double raises it, and the client raises it again.

    ``status`` is the HTTP status, and ``code`` the stable reason a caller
    branches on; ``message`` says what was wrong in words.
    """

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message

    def body(self) -> dict[str, str]:
        return ControlErrorBody(code=self.code, message=self.message).model_dump()


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ControlErrorBody(_Model):
    code: str
    message: str


class Refusal(_Model):
    """Answer a matching call with this published status and error code."""

    status: Annotated[int, Field(ge=400, le=599)]
    code: Annotated[str, StringConstraints(min_length=1)]


class FilingAnswer(_Model):
    """Answer a matching filing as the contract's ``pending``, ``error`` or ``rejected``.

    ``error`` names one of the contract's mediation failure codes, and
    ``rejected`` one of its filing refusal reasons; ``pending`` names neither.
    """

    status: Literal["pending", "error", "rejected"]
    code: str | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def _matches_the_contract(self) -> FilingAnswer:
        if self.status == "pending":
            if self.code is not None or self.reason is not None:
                raise ValueError("a pending answer names no code or reason")
        elif self.status == "error":
            if self.code is None or self.reason is not None:
                raise ValueError("an error answer names a code and no reason")
            _contract("MediationFailure", {"status": "error", "code": self.code, "message": ""})
        else:
            if self.reason is None or self.code is not None:
                raise ValueError("a rejected answer names a reason and no code")
            _contract("FilingRefusalCode", self.reason)
        return self


class Ruling(_Model):
    """A ruling the mediation double records and applies.

    ``basis`` is the contract's ruling basis. ``adjudicator``, the contract's
    adjudicator identity of an id and a key, says whose ruling it is, and is
    stated with basis ``adjudicator`` and with no other: the contract's ruled
    entry carries it on that basis alone. ``delivery_end`` true records the
    contract's delivery-end effect, at ``delivery_end_at`` where the ruling
    states it, as a mechanical ruling states the end its claim names, and at
    the ruling's time where it does not; ``effects`` are the payment effects
    applied in order, each a contract ``Effect``, and may be empty: a ruling
    that moves no money. The delivery end is stated only by ``delivery_end``,
    never as an effect, so a ruling has one way to say it. ``close`` closes the
    case once its effects are applied.
    """

    basis: str
    delivery_end: bool
    effects: list[dict[str, Any]]
    close: bool
    delivery_end_at: Instant | None = None
    adjudicator: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _matches_the_contract(self) -> Ruling:
        _contract("RulingBasis", self.basis)
        if (self.basis == "adjudicator") != (self.adjudicator is not None):
            raise ValueError("a ruling states its adjudicator with basis adjudicator, "
                             "and with no other")
        if self.adjudicator is not None:
            _contract("AdjudicatorIdentity", self.adjudicator)
        if self.delivery_end_at is not None and not self.delivery_end:
            raise ValueError("a ruling states a delivery end's instant only with delivery_end")
        for effect in self.effects:
            _contract("Effect", effect)
            if effect["kind"] == "end_delivery":
                raise ValueError("a ruling states its delivery end with delivery_end, "
                                 "not as an effect")
        return self


class Rule(_Model):
    """A when→then rule installed on one double.

    A call matches when every ``match`` entry equals the call's property of that
    name; ``{}`` matches every call. Exactly one action is given. ``unavailable``
    covers every contract API route, so its ``match`` is ``{}``: a scoped outage
    would only drop some requests before they commit, which no caller needs.
    ``pause_before_effects`` holds a matching case's ruling before its effects
    until the rule is resumed.
    """

    rule_id: RuleId
    match: dict[str, str]
    refusal: Refusal | None = None
    drop_response_after_commit: Literal[True] | None = None
    unavailable: Literal[True] | None = None
    filing_answer: FilingAnswer | None = None
    ruling: Ruling | None = None
    pause_before_effects: bool = False

    @model_validator(mode="after")
    def _one_action(self) -> Rule:
        actions = self.actions()
        if len(actions) != 1:
            raise ValueError("a rule takes exactly one action: refusal, "
                             "drop_response_after_commit, unavailable, filing_answer or ruling")
        if self.unavailable and self.match:
            raise ValueError("an unavailable rule covers every API route; its match is {}")
        if self.pause_before_effects and self.ruling is None:
            raise ValueError("only a ruling can pause before its effects")
        return self

    def actions(self) -> list[str]:
        return [name for name in ("refusal", "drop_response_after_commit", "unavailable",
                                  "filing_answer", "ruling")
                if getattr(self, name) is not None]

    def check_supported(self, double: Double) -> None:
        """Refuse, as an invalid request, a rule ``double`` cannot evaluate."""

        unknown = sorted(set(self.match) - MATCH_KEYS[double])
        if unknown:
            raise ControlError(422, "invalid_request",
                               f"the {double} double cannot match on {', '.join(unknown)}")
        unsupported = sorted(set(self.actions()) - ACTIONS[double])
        if unsupported:
            raise ControlError(422, "invalid_request",
                               f"the {double} double cannot take {', '.join(unsupported)}")


class RuleView(_Model):
    """An installed rule, how many calls it has matched, and how many wait at its gate."""

    rule: Rule
    matched: Annotated[int, Field(ge=0)]
    waiting: Annotated[int, Field(ge=0)]


class RuleList(_Model):
    rules: list[RuleView]


class TimeView(_Model):
    """A party's time: ``{"source": "injected", "now": <instant>}``, or ``{"source": "wall"}``.

    The answer to a time setting, and the time section of a status, as the time
    component's route service shapes both. ``now`` is Unix seconds, stated for
    an injected source alone; a boolean is never an instant.
    """

    source: Literal["wall", "injected"]
    # Strict, so a string, a float or a boolean is never taken for an instant;
    # the component's one rule then refuses a value out of range.
    now: Annotated[int, Field(strict=True), AfterValidator(check_instant)] | None = None

    @model_validator(mode="after")
    def _now_with_injected_time(self) -> TimeView:
        if (self.source == "injected") != (self.now is not None):
            raise ValueError("an injected time states its now, and a wall time none")
        return self


class Funding(_Model):
    """Credit ``amount`` minor units of the double's asset to ``account``."""

    account: Annotated[str, StringConstraints(min_length=1)]
    amount: MinorUnits


class Funded(_Model):
    account: str
    amount: str


class Reservation(_Model):
    """Reserve a transaction's running rate parts' further periods through ``through``.

    The payments service's scheduler decides when a started rate part is
    reserved further; at the double a scenario programs that decision.
    """

    through: Instant


class ReservedPart(_Model):
    """One running rate part a reservation reached: the instant it is then
    reserved through, as the signed snapshot reports it, and the periods added,
    which the part's end and the payer's balance may hold to zero."""

    part: Annotated[int, Field(strict=True, ge=0)]
    reserved_through: Instant
    periods_added: Annotated[int, Field(strict=True, ge=0)]


class Reserved(_Model):
    """A reservation's answer: every running rate part of ``transaction``.

    A transaction with no running rate part is refused, never answered with no
    parts, so a reservation that reached nothing cannot read as one that did.
    """

    transaction: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    parts: Annotated[list[ReservedPart], Field(min_length=1)]


class SignerIdentity(_Model):
    """The identity the payments double signs receipts and snapshots with."""

    scheme: str
    identifier: str


#: An account's subject: a UUID, in its lower-case canonical spelling.
Subject = Annotated[str, StringConstraints(
    pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")]
#: 32 bytes as unpadded base64url, the spelling of an Ed25519 key's ``x`` and ``d``:
#: 43 characters are exactly 32 bytes.
KeyBytes = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]


class AccountPublicKey(_Model):
    """An account's Ed25519 public key as a JWK (RFC 8037)."""

    kty: Literal["OKP"]
    crv: Literal["Ed25519"]
    x: KeyBytes


class AccountPrivateKey(AccountPublicKey):
    """An account's Ed25519 private key as a JWK (RFC 8037): the double checks
    that ``x`` is the public key of ``d``."""

    d: KeyBytes


class AccountProgram(_Model):
    """Program the account the account double signs in from now on.

    ``key`` is the account's one key; without it the double derives one from the
    subject, the same on every run. Programming a subject the double holds with
    another key replaces its key, which an account service never does: it is how
    a scenario has the account's key written back differ from the one written
    back before.
    """

    subject: Subject
    key: AccountPrivateKey | None = None


class AccountView(_Model):
    """A programmed account: its subject and its key's public half."""

    subject: Subject
    key: AccountPublicKey


class DeviceApproved(_Model):
    """A device code approved for the account then programmed to sign in."""

    user_code: str
    subject: Subject


class RefreshTokensEnded(_Model):
    """How many of an account's live refresh tokens a control expired or revoked."""

    subject: Subject
    ended: Annotated[int, Field(strict=True, ge=0)]


class CaseView(_Model):
    """One mediation case, as the double holds it."""

    case_ref: str
    transaction: str
    agreement: str
    state: Literal["open", "applying", "closed"]
    filer: str
    kind: str
    cause: str | None = None


class CaseList(_Model):
    cases: list[CaseView]


class Status(_Model):
    """A party's time and the contract resources it serves.

    ``contracts`` maps each installed contract resource to its SHA-256, read from
    the kit wheel the double runs, for a run's record; nothing compares them. The
    sample app serves no contract, so its mapping is empty.
    """

    time: TimeView
    contracts: dict[str, str]


def _contract(name: str, value: Any) -> None:
    try:
        contract.validate(name, value)
    except SchemaValidationError as error:
        raise ValueError(f"not a contract {name}: {error.message}") from None


__all__ = [
    "ACTIONS",
    "AccountPrivateKey",
    "AccountProgram",
    "AccountPublicKey",
    "AccountView",
    "CaseList",
    "CaseView",
    "ControlCode",
    "ControlError",
    "ControlErrorBody",
    "ControlParty",
    "DeviceApproved",
    "Double",
    "FilingAnswer",
    "Funded",
    "Funding",
    "MATCH_KEYS",
    "Refusal",
    "RefreshTokensEnded",
    "Reservation",
    "Reserved",
    "ReservedPart",
    "Rule",
    "RuleList",
    "RuleView",
    "Ruling",
    "SignerIdentity",
    "Status",
    "Subject",
    "TimeView",
]
