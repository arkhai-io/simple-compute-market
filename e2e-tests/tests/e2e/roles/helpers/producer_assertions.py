"""Assertions over an external producer's outputs, each stated once.

A lane row gives the payments double an input — a payer's stop, a balance that
runs out, a payee's notice, a part reaching its end — and reads what the double
emits: the transaction's signed snapshot, whose contract is the payments
service's own. The expectation over that output is one function here, which
every scenario giving the producer that input asserts through, so no two of
them hold the producer to different expectations.

Reading is the caller's, kept apart from the assertion: a lane row steps the
storefront and reads once, since lane time and the double's controls make the
output due. Each assertion takes the snapshot as JSON, as
``model_dump(mode="json", by_alias=True, exclude_none=True)`` gives it, and the
inputs the expectation is derived from: the row's price and period, its parties'
accounts, its notice, and the instants an earlier read recorded.

Each assertion names the fields it compares, in three kinds:

- **exact** — equal to a value the row's own terms fix, or to an input the
  scenario itself sent: a stop's cause and partial-period treatment, the account
  that stopped the part, an amount derived from the row's price and a number of
  periods, a filing's filer and the kind and delivery end its claim names;
- **by relation** — equal to a value derived from another field of the output or
  from an instant an earlier read recorded: an effective instant equal to the
  authority's receipt of the stop plus the notice, a ``terms`` stop at the funded
  boundary the snapshot reported, a term end at the Agreement's end, the settled
  amount the periods between the part's start and its stop, the refund the rest
  of what was paid;
- **ignored** — every other field: identifiers (the transaction, request ids,
  the ledger), signatures and the snapshot's signing identity, ``observedAt``,
  sequence numbers (a payment assertion reads an event's only to find the event
  that stopped the part), the fee and net amounts, which are the producer's fee policy, holds,
  release instants, extensions and attachments.

A difference fails the assertion, never skips it, naming every differing field
with its expected and actual values.

A dispute row's output is two producers': the dispute authority's signed record
of the case, its entries as JSON in sequence as the mediation kit's public
client reads them, and the payments snapshot its effects moved. Its assertions
compare, besides the payment fields above, the claim the filing carries against
the delivery end the scenario filed, the filing's per-part protection, the
ruled entry's basis, any adjudicator it names, delivery end and effects and
their applied state, the authority's stop, reversals and lifted extensions, and
the closed case. A payment event's sequence is read there to match an extension
to the filing that reports it, and an entry's to order the case's entries. They
ignore the record's signatures, record references, case references beyond
finding the case, the entries' own ``at`` (the relations read the effects'
instants), and the payload a payment event carries but for the effect id and
the case: a reversal is matched to the ruling's effect whose id its payload
names, since a stop whose time has passed brings the authority's own reversal
of what the part earned since, and, where a transaction holds more than one
case, an event to the case its payload names.

The evidence a party's entry carries is the party's own, which the authority
records as it was sent: each item's exact bytes, their hash, and the producer
and instant the sender claims. Its assertion opens each item — the bytes
checked against their hash, then read as the market's evidence item, whose body
it reads in turn — and compares the item's classification and kind, and what
its body states, with what the scenario's parties kept.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Mapping

from market_arkhai_mediation.evidence import MARKET_EVIDENCE
from market_identity import AccountCheck, AccountIssuer, Identity, verify_account_certificate
from market_identity.accounts import account_thumbprint


class _Absent:
    """A field the output does not carry."""

    def __repr__(self) -> str:
        return "<absent>"


ABSENT = _Absent()


@dataclass(frozen=True)
class Check:
    """One field of an output and the value expected of it.

    ``relation`` says what the expected value is derived from, for a field
    compared by relation; an exact field has none.
    """

    field: str
    actual: Any
    expected: Any
    relation: str | None = None

    def holds(self) -> bool:
        return self.actual == self.expected

    def describe(self) -> str:
        how = f" ({self.relation})" if self.relation else ""
        return f"{self.field}: expected {self.expected!r}{how}, got {self.actual!r}"


def require(output: str, checks: list[Check]) -> None:
    """Fail naming every check that does not hold, with both values."""
    differences = [check for check in checks if not check.holds()]
    if differences:
        raise AssertionError(
            f"{output} differs from the expectation:\n"
            + "\n".join(f"  {check.describe()}" for check in differences)
        )


def field(data: Any, path: str) -> Any:
    """The value at a dotted path, list indices written as numbers
    (``parts.0.stop.cause``), or ``ABSENT``."""
    value = data
    for key in path.split("."):
        if isinstance(value, Mapping) and key in value:
            value = value[key]
        elif isinstance(value, list) and key.isdigit() and int(key) < len(value):
            value = value[int(key)]
        else:
            return ABSENT
    return value


def _jwt_object(part: str, name: str) -> dict[str, Any]:
    try:
        value = json.loads(base64.b64decode(
            part + "=" * (-len(part) % 4), altchars=b"-_", validate=True,
        ))
    except (ValueError, binascii.Error):
        value = ABSENT
    if not isinstance(value, dict):
        raise AssertionError(f"account certificate {name}: expected an object, got {type(value).__name__}")
    return value


def assert_account_login(
    profile: Mapping[str, Any],
    certificate: str,
    *,
    principal: Identity,
    issuer: AccountIssuer,
    subject: str,
    now: int,
) -> int:
    """Compare the login's profile and issuer-signed account certificate.

    Exact: the profile's issuer, subject and current principal, and the
    certificate's type, algorithm, issuer, audience and subject. By relation:
    the thumbprint of the written-back key and a lifetime of 30 minutes from
    issue. The pinned key verifies the certificate at the harness's instant.
    The key id, token id and client id have no expected value. Return the
    signed issue instant once every assertion holds.
    """
    parts = certificate.split(".")
    require("account certificate", [Check("compact parts", len(parts), 3)])
    header, claims = _jwt_object(parts[0], "header"), _jwt_object(parts[1], "claims")
    issued_at, expires_at = field(claims, "iat"), field(claims, "exp")
    lifetime = expires_at - issued_at if type(issued_at) is int and type(expires_at) is int else ABSENT
    require("account login", [
        Check("profile.account.issuer", field(profile, "account.issuer"), issuer.issuer),
        Check("profile.account.subject", field(profile, "account.subject"), subject),
        Check("profile.primary_principal", field(profile, "primary_principal"),
              principal.model_dump(mode="json"), "the written-back key"),
        Check("certificate.typ", field(header, "typ"), "at+jwt"),
        Check("certificate.alg", field(header, "alg"), "EdDSA"),
        Check("certificate.iss", field(claims, "iss"), issuer.issuer),
        Check("certificate.aud", field(claims, "aud"), "urn:arkhai:market"),
        Check("certificate.sub", field(claims, "sub"), subject),
        Check("certificate.cnf.jkt", field(claims, "cnf.jkt"),
              account_thumbprint(principal), "the written-back key's thumbprint"),
        Check("certificate.exp - iat", lifetime, 1800, "seconds since issue"),
    ])
    verified = verify_account_certificate(certificate, principal=principal, issuers=(issuer,), now=now)
    verdict = verified.value if isinstance(verified, AccountCheck) else "valid"
    require("account login", [Check("certificate verification", verdict, "valid")])
    return int(issued_at)


def amount(value: Any) -> Any:
    """A minor-units amount as an integer; ``ABSENT`` stays absent."""
    return ABSENT if value is ABSENT else int(value)


def event(snapshot: Mapping[str, Any], sequence: Any) -> Mapping[str, Any]:
    """The transaction event with ``sequence``, or an empty mapping."""
    for entry in snapshot.get("events", []):
        if entry.get("sequence") == sequence:
            return entry
    return {}


def _plus(instant: Any, seconds: int) -> Any:
    return ABSENT if instant is ABSENT else int(instant) + seconds


def _periods(started: Any, until: Any, period_seconds: int, *, started_period: bool) -> Any:
    """The periods from ``started`` to ``until``: whole ones, and with
    ``started_period`` the one in progress too."""
    if started is ABSENT or until is ABSENT:
        return ABSENT
    elapsed = max(0, int(until) - int(started))
    return (math.ceil if started_period else math.floor)(elapsed / period_seconds)


def _times(periods: Any, price: int) -> Any:
    return ABSENT if periods is ABSENT else periods * price


def _stopped_part(snapshot: Mapping[str, Any], part: int) -> tuple[str, Mapping[str, Any]]:
    prefix = f"parts.{part}"
    found = field(snapshot, prefix)
    return prefix, found if isinstance(found, Mapping) else {}


def _settlement_checks(snapshot: Mapping[str, Any], prefix: str, *,
                       settled_expected: Any, settled_relation: str | None) -> list[Check]:
    """The money of a stopped part: its settled amount, nothing left reserved,
    what it kept equal to what it settled, and the rest of what was paid
    returned to the payer."""
    gross = amount(field(snapshot, f"{prefix}.gross"))
    settled = amount(field(snapshot, f"{prefix}.stop.settled.gross"))
    reversed_ = amount(field(snapshot, f"{prefix}.reversed"))
    held = amount(field(snapshot, f"{prefix}.held"))
    released = amount(field(snapshot, f"{prefix}.released"))
    kept = ABSENT if ABSENT in (held, released) else held + released
    remainder = ABSENT if ABSENT in (gross, settled, reversed_) else gross - settled - reversed_
    return [
        Check(f"{prefix}.stop.settled.gross", settled, settled_expected, settled_relation),
        Check(f"{prefix}.reserved", amount(field(snapshot, f"{prefix}.reserved")), 0),
        Check(f"{prefix}.held + {prefix}.released", kept, settled,
              f"{prefix}.stop.settled.gross"),
        Check(f"{prefix}.refunded", amount(field(snapshot, f"{prefix}.refunded")), remainder,
              f"{prefix}.gross less the settled and reversed amounts"),
    ]


def _stopper_check(snapshot: Mapping[str, Any], prefix: str, stop: str, *,
                   account: str | None) -> Check:
    """Who stopped the part: the account of the event that stopped it, or, for a
    stop the terms made, the ``terms`` issuer."""
    stopping = event(snapshot, field(snapshot, f"{prefix}.{stop}.sequence"))
    if account is None:
        return Check(f"the issuer of the event stopping {prefix}",
                     stopping.get("issuer", ABSENT), "terms")
    return Check(f"the account of the event stopping {prefix}",
                 stopping.get("account", ABSENT), account)


def _received_at(snapshot: Mapping[str, Any], prefix: str, stop: str) -> Any:
    return event(snapshot, field(snapshot, f"{prefix}.{stop}.sequence")).get("receivedAt", ABSENT)


def assert_payer_stop(snapshot: Mapping[str, Any], *, payer: str, period_price: int,
                      period_seconds: int, payer_notice_seconds: int = 0,
                      part: int = 0) -> None:
    """The buyer's stop: the part stopped by its payer, the started period charged.

    Exact: the stop's cause ``payer`` and treatment ``charged``, the stopping
    event's account the payer, nothing left reserved. By relation: the stop
    effective at the payments authority's receipt of the event plus the payer's
    notice, and later than the part's start, so a period has started for it to
    charge — a stop in the second the part started settles nothing, and would
    otherwise pass on zero periods; settled the periods from the part's start
    through the one the stop falls in, at ``period_price``; what the part kept
    equal to what it settled; the rest of what was paid refunded. Everything
    else is ignored (module docstring).
    """
    prefix, _ = _stopped_part(snapshot, part)
    effective = field(snapshot, f"{prefix}.stop.effectiveAt")
    started = field(snapshot, f"{prefix}.started")
    periods = _periods(started, effective, period_seconds, started_period=True)
    start_at, stop_at = (ABSENT if value is ABSENT else int(value)
                         for value in (started, effective))
    after_start = ABSENT if ABSENT in (start_at, stop_at) else stop_at > start_at
    require(f"the payer's stop of part {part}", [
        Check(f"{prefix}.stop.effectiveAt later than {prefix}.started", after_start, True,
              f"a started period for the stop to charge: started {start_at!r}, "
              f"stop effective {stop_at!r}"),
        Check(f"{prefix}.stop.cause", field(snapshot, f"{prefix}.stop.cause"), "payer"),
        Check(f"{prefix}.stop.partialPeriod", field(snapshot, f"{prefix}.stop.partialPeriod"),
              "charged"),
        _stopper_check(snapshot, prefix, "stop", account=payer),
        Check(f"{prefix}.stop.effectiveAt", effective,
              _plus(_received_at(snapshot, prefix, "stop"), payer_notice_seconds),
              f"the stop's receivedAt plus the payer's notice of {payer_notice_seconds}s"),
        *_settlement_checks(
            snapshot, prefix, settled_expected=_times(periods, period_price),
            settled_relation=f"{periods!r} started periods of {period_seconds}s at {period_price}",
        ),
    ])


def assert_funds_exhausted(snapshot: Mapping[str, Any], *, funded_boundary: int,
                           funded_periods: int, period_price: int, part: int = 0) -> None:
    """Funds running out: the part stopped by its terms at the funded boundary.

    Exact: the stop's cause ``terms``, the stopping event the terms' own,
    ``funded_periods`` periods at ``period_price`` settled, nothing left
    reserved. By relation: the stop effective at ``funded_boundary``, the funded
    boundary a read of the snapshot reported before the stop; what the part kept
    equal to what it settled; the rest of what was paid refunded. The treatment
    is ignored: a stop at a funded boundary falls between periods, so no period
    is in progress for it to treat. Everything else is ignored (module
    docstring).
    """
    prefix, _ = _stopped_part(snapshot, part)
    require(f"the funding stop of part {part}", [
        Check(f"{prefix}.stop.cause", field(snapshot, f"{prefix}.stop.cause"), "terms"),
        _stopper_check(snapshot, prefix, "stop", account=None),
        Check(f"{prefix}.stop.effectiveAt", field(snapshot, f"{prefix}.stop.effectiveAt"),
              funded_boundary, "the funded boundary the snapshot reported before the stop"),
        *_settlement_checks(snapshot, prefix, settled_expected=funded_periods * period_price,
                            settled_relation=None),
    ])


def assert_payee_stop_pending(snapshot: Mapping[str, Any], *, payee: str,
                              payee_notice_seconds: int, part: int = 0) -> None:
    """A spot seller's notice, held as a pending stop.

    Exact: the pending stop's cause ``payee`` and treatment ``returned``, the
    notice's account the payee, no stop yet. By relation: the pending stop due
    at the payments authority's receipt of the notice plus the seller's notice.
    Everything else is ignored (module docstring).
    """
    prefix, _ = _stopped_part(snapshot, part)
    require(f"the seller's pending stop of part {part}", [
        Check(f"{prefix}.pendingStop.cause", field(snapshot, f"{prefix}.pendingStop.cause"),
              "payee"),
        Check(f"{prefix}.pendingStop.partialPeriod",
              field(snapshot, f"{prefix}.pendingStop.partialPeriod"), "returned"),
        _stopper_check(snapshot, prefix, "pendingStop", account=payee),
        Check(f"{prefix}.pendingStop.at", field(snapshot, f"{prefix}.pendingStop.at"),
              _plus(_received_at(snapshot, prefix, "pendingStop"), payee_notice_seconds),
              f"the notice's receivedAt plus the seller's notice of {payee_notice_seconds}s"),
        Check(f"{prefix}.stop", field(snapshot, f"{prefix}.stop"), ABSENT),
    ])


def assert_payee_stop(snapshot: Mapping[str, Any], *, payee: str, payee_notice_seconds: int,
                      period_price: int, period_seconds: int, part: int = 0) -> None:
    """A spot seller's preemption taking effect: the period it falls in returned.

    Exact: the stop's cause ``payee`` and treatment ``returned``, the stopping
    event's account the payee, nothing left reserved. By relation: the stop
    effective at the payments authority's receipt of the notice plus the
    seller's notice; settled only the whole periods from the part's start to the
    stop, at ``period_price``; what the part kept equal to what it settled; the
    rest of what was paid, the unstarted remainder, refunded. Everything else is
    ignored (module docstring).
    """
    prefix, _ = _stopped_part(snapshot, part)
    effective = field(snapshot, f"{prefix}.stop.effectiveAt")
    periods = _periods(field(snapshot, f"{prefix}.started"), effective, period_seconds,
                       started_period=False)
    require(f"the seller's stop of part {part}", [
        Check(f"{prefix}.stop.cause", field(snapshot, f"{prefix}.stop.cause"), "payee"),
        Check(f"{prefix}.stop.partialPeriod", field(snapshot, f"{prefix}.stop.partialPeriod"),
              "returned"),
        _stopper_check(snapshot, prefix, "stop", account=payee),
        Check(f"{prefix}.stop.effectiveAt", effective,
              _plus(_received_at(snapshot, prefix, "stop"), payee_notice_seconds),
              f"the notice's receivedAt plus the seller's notice of {payee_notice_seconds}s"),
        *_settlement_checks(
            snapshot, prefix, settled_expected=_times(periods, period_price),
            settled_relation=f"{periods!r} whole periods of {period_seconds}s at {period_price}",
        ),
    ])


def assert_term_end(snapshot: Mapping[str, Any], *, agreement_end: int, period_price: int,
                    period_seconds: int, part: int = 0) -> None:
    """The term end: the part ended by its terms at the Agreement's end, the
    final partial period returned.

    Exact: the stop's cause ``terms`` and treatment ``returned``, the stopping
    event the terms' own, nothing left reserved. By relation: the stop effective
    at ``agreement_end``, the whole second the Agreement ends at; settled the
    whole periods from the part's start to that end, at ``period_price``; what
    the part kept equal to what it settled; the rest of what was paid refunded.
    Everything else is ignored (module docstring).
    """
    prefix, _ = _stopped_part(snapshot, part)
    periods = _periods(field(snapshot, f"{prefix}.started"), agreement_end, period_seconds,
                       started_period=False)
    require(f"the term end of part {part}", [
        Check(f"{prefix}.stop.cause", field(snapshot, f"{prefix}.stop.cause"), "terms"),
        Check(f"{prefix}.stop.partialPeriod", field(snapshot, f"{prefix}.stop.partialPeriod"),
              "returned"),
        _stopper_check(snapshot, prefix, "stop", account=None),
        Check(f"{prefix}.stop.effectiveAt", field(snapshot, f"{prefix}.stop.effectiveAt"),
              agreement_end, "the Agreement's end"),
        *_settlement_checks(
            snapshot, prefix, settled_expected=_times(periods, period_price),
            settled_relation=f"{periods!r} whole periods of {period_seconds}s at {period_price}",
        ),
    ])


def assert_setup_charge_kept(snapshot: Mapping[str, Any], *, setup_amount: int,
                             part: int = 0) -> None:
    """A delivered deal's setup charge kept for the payee once its payer
    stopped the rate part: a payment stop alone never reverses the setup
    ``once`` part, owed from approval.

    Exact: the part's gross ``setup_amount``, nothing of it reversed or
    refunded. The payments schema does not require a part's ``refunded``, so
    an absent one is read as nothing refunded; an absent required field is
    reported absent. By relation: what the part holds and has released
    together equal to its gross, so all of it is kept. Everything else is
    ignored (module docstring), the part's status, hold and stop among it,
    and so is every other part: the caller reads the rate part's stop through
    its own assertion.
    """
    prefix = f"parts.{part}"
    gross = amount(field(snapshot, f"{prefix}.gross"))
    held = amount(field(snapshot, f"{prefix}.held"))
    released = amount(field(snapshot, f"{prefix}.released"))
    refunded = field(snapshot, f"{prefix}.refunded")
    require(f"the setup charge of part {part}", [
        Check(f"{prefix}.gross", gross, setup_amount),
        Check(f"{prefix}.held + {prefix}.released",
              ABSENT if ABSENT in (held, released) else held + released, gross,
              f"{prefix}.gross"),
        Check(f"{prefix}.reversed", amount(field(snapshot, f"{prefix}.reversed")), 0),
        Check(f"{prefix}.refunded", 0 if refunded is ABSENT else amount(refunded), 0),
    ])


# ===========================================================================
# A case ruled on a rate deal: the authority's record and the payments it moved
# ===========================================================================

def _case_entries(record: list[Mapping[str, Any]], case_ref: str,
                  kind: str) -> list[Mapping[str, Any]]:
    """The case's record entries of ``kind``, in sequence."""
    return sorted((entry for entry in record
                   if entry.get("case_ref") == case_ref and entry.get("kind") == kind),
                  key=lambda entry: entry.get("sequence", 0))


def _authority_events(snapshot: Mapping[str, Any], kind: str, authority: str,
                      part: int) -> list[Mapping[str, Any]]:
    """The payment events of ``kind`` the authority's account sent on ``part``, in
    sequence."""
    return sorted((entry for entry in snapshot.get("events", [])
                   if entry.get("account") == authority
                   and field(entry, "event.kind") == kind
                   and field(entry, "event.part") == part),
                  key=lambda entry: entry.get("sequence", 0))


def _protection_checks(record: list[Mapping[str, Any]], snapshot: Mapping[str, Any], *,
                       case_ref: str, filer: str, claimed_end: int, authority: str,
                       part: int) -> list[Check]:
    """The filing and its protection of ``part``: filed once by ``filer``,
    claiming ``delivery_end`` at ``claimed_end``, the end the scenario sent, the
    part held by an extension the authority opened at payments, which it lifted
    once the case closed."""
    filed = _case_entries(record, case_ref, "filed")
    entry: Mapping[str, Any] = filed[0] if filed else {}
    case = f"case {case_ref}"
    return [
        Check(f"{case}: filed entries", len(filed), 1),
        Check(f"{case}: the filing's actor", entry.get("actor", ABSENT), filer),
        Check(f"{case}: the filed claim's kind", field(entry, "filing.request.kind"),
              "delivery_end"),
        Check(f"{case}: the filed claim's ended_at", field(entry, "filing.request.ended_at"),
              claimed_end),
        *_held_part_checks(entry, snapshot, case_ref=case_ref, authority=authority, part=part),
    ]


def _held_part_checks(entry: Mapping[str, Any], snapshot: Mapping[str, Any], *, case_ref: str,
                      authority: str, part: int) -> list[Check]:
    """The filed ``entry``'s protection of ``part``: held by an extension the
    authority opened at payments, which it lifted once the case closed."""
    protection = next((item for item in entry.get("parts", []) if item.get("part") == part), {})
    extension = protection.get("extension_ref", ABSENT)
    case = f"case {case_ref}"
    return [
        Check(f"{case}: the filing's protection of part {part}", protection.get("status", ABSENT),
              "held"),
        Check(f"the authority's extend events on part {part}",
              [item.get("sequence") for item in _authority_events(snapshot, "extend", authority, part)],
              [extension], f"the extension_ref {case}'s filing reports"),
        Check(f"the authority's lift events on part {part}",
              [field(item, "event.ref") for item in _authority_events(snapshot, "lift", authority, part)],
              [extension], f"the extension_ref {case}'s filing reports"),
        Check(f"parts.{part}.extensions", field(snapshot, f"parts.{part}.extensions"), []),
    ]


def _ruling_checks(record: list[Mapping[str, Any]], *, case_ref: str, basis: str,
                   kinds: list[str], adjudicator: str | None = None,
                   ) -> tuple[list[Check], dict[str, Mapping[str, Any]]]:
    """The ruling and the closed case: the ruled entry's basis and effects, the
    closed entry closing the case as ruled with those effects, each applied.
    The ruled entry names the adjudicator whose id is ``adjudicator``, and none
    where that is None, so a caller expecting an adjudicator's ruling says whose.
    Also the effects by kind, as the closed entry lists them."""
    ruled = _case_entries(record, case_ref, "ruled")
    closed = _case_entries(record, case_ref, "closed")
    ruling: Mapping[str, Any] = ruled[0] if ruled else {}
    closing: Mapping[str, Any] = closed[0] if closed else {}
    outcome = closing.get("outcome", [])
    case = f"case {case_ref}"
    effects = {item["effect"]["kind"]: item for item in outcome if "effect" in item}
    checks = [
        Check(f"{case}: the ruled entry's basis", ruling.get("basis", ABSENT), basis),
        Check(f"{case}: the ruled entry's adjudicator", field(ruling, "adjudicator.id"),
              ABSENT if adjudicator is None else adjudicator),
        Check(f"{case}: closed entries", len(closed), 1),
        Check(f"{case}: the closed entry's reason", closing.get("reason", ABSENT), "ruled"),
        Check(f"{case}: the closed entry's basis", closing.get("basis", ABSENT), basis),
        Check(f"{case}: the closed entry's effects, by kind",
              [field(item, "effect.kind") for item in outcome], kinds),
        Check(f"{case}: the ruled entry's effects",
              [(item.get("id"), item.get("effect")) for item in ruling.get("outcome", [])],
              [(item.get("id"), item.get("effect")) for item in outcome],
              "the closed entry's effects"),
        Check(f"{case}: the effects' states", [item.get("state") for item in outcome],
              ["applied"] * len(outcome)),
    ]
    return checks, effects


def _authority_stop_checks(snapshot: Mapping[str, Any], effects: Mapping[str, Mapping[str, Any]],
                           *, case_ref: str, authority: str, part: int) -> list[Check]:
    """The ruling's stop: stated at the delivery end, and taken by payments from
    the authority's account with the part's money accounted for. A stop time
    already passed when the authority sends it is a stop at its receipt, since
    payments never backdates one."""
    prefix = f"parts.{part}"
    stop = field(effects.get("stop", {}), "effect")
    stop_at = field(stop, "at")
    received = _received_at(snapshot, prefix, "stop")
    effective = (ABSENT if ABSENT in (stop_at, received) else max(int(stop_at), int(received)))
    gross = amount(field(snapshot, f"{prefix}.gross"))
    held = amount(field(snapshot, f"{prefix}.held"))
    released = amount(field(snapshot, f"{prefix}.released"))
    reversed_ = amount(field(snapshot, f"{prefix}.reversed"))
    remainder = (ABSENT if ABSENT in (gross, held, released, reversed_)
                 else gross - held - released - reversed_)
    case = f"case {case_ref}"
    return [
        Check(f"{case}: the stop effect's part", field(stop, "part"), part),
        Check(f"{case}: the stop effect's partialPeriod", field(stop, "partialPeriod"), "returned"),
        Check(f"{case}: the stop effect's at", stop_at,
              field(effects.get("end_delivery", {}), "effect.at"), "the ruling's delivery end"),
        Check(f"{prefix}.stop.cause", field(snapshot, f"{prefix}.stop.cause"), "authority"),
        Check(f"{prefix}.stop.partialPeriod", field(snapshot, f"{prefix}.stop.partialPeriod"),
              "returned"),
        _stopper_check(snapshot, prefix, "stop", account=authority),
        Check(f"{prefix}.stop.effectiveAt", field(snapshot, f"{prefix}.stop.effectiveAt"), effective,
              "the stop effect's at, or the authority's receipt of the stop once that passed"),
        Check(f"{prefix}.reserved", amount(field(snapshot, f"{prefix}.reserved")), 0),
        Check(f"{prefix}.refunded", amount(field(snapshot, f"{prefix}.refunded")), remainder,
              f"{prefix}.gross less the held, released and reversed amounts"),
    ]


def _ruled_end_check(effects: Mapping[str, Mapping[str, Any]], *, case_ref: str,
                     ruled_end: int) -> Check:
    """The ruling's delivery end, at ``ruled_end``."""
    return Check(f"case {case_ref}: the ruling's delivery end",
                 field(effects.get("end_delivery", {}), "effect.at"), ruled_end)


def _reversals_by_effect(snapshot: Mapping[str, Any], *, authority: str,
                         part: int) -> dict[Any, list[int]]:
    """The authority's reversals of ``part``, in sequence, by the effect id their
    payload names (``ABSENT`` where it names none)."""
    reversals: dict[Any, list[int]] = {}
    for item in _authority_events(snapshot, "reverse", authority, part):
        reversals.setdefault(field(item, "event.payload.effect_id"), []).append(
            int(field(item, "event.amount")))
    return reversals


def _reversal_checks(snapshot: Mapping[str, Any], effects: Mapping[str, Mapping[str, Any]],
                     reversals: Mapping[Any, list[int]], *, case_ref: str, part: int,
                     period_price: int, period_seconds: int,
                     own: dict[str, tuple[Any, str]]) -> list[Check]:
    """The authority's ``reversals`` of ``part``, by the ruling's effect their
    payload names, each effect's summed: the stop's, whose time may have passed when
    the authority sent it, the periods earned after the ruling's delivery end up to
    the stop, at ``period_price``; each effect's in ``own``, by kind, its expected
    sum; and none attributed to anything else."""
    prefix = f"parts.{part}"
    by_effect = dict(reversals)
    started = field(snapshot, f"{prefix}.started")
    end_at = field(effects.get("end_delivery", {}), "effect.at")
    effective = field(snapshot, f"{prefix}.stop.effectiveAt")
    after_end = (ABSENT if ABSENT in (started, end_at, effective) else
                 _periods(started, effective, period_seconds, started_period=False)
                 - _periods(started, end_at, period_seconds, started_period=False))
    since = _times(after_end, period_price)
    def taken(kind: str) -> int:
        effect_id = effects.get(kind, {}).get("id", ABSENT)
        return 0 if effect_id is ABSENT else sum(by_effect.pop(effect_id, []))

    checks = [Check(f"the authority's reversals of part {part} for case {case_ref}'s stop",
                    taken("stop"), since,
                    f"{after_end!r} periods earned after the delivery end, at {period_price}")]
    for kind, (expected, relation) in own.items():
        checks.append(Check(f"the authority's {kind} reversals of part {part}", taken(kind),
                            expected, relation))
    checks.append(Check(f"the authority's reversals of part {part} for no effect of case "
                        f"{case_ref}'s ruling", by_effect, {}))
    return checks


def assert_payee_filing_ruled(
    record: list[Mapping[str, Any]], snapshot: Mapping[str, Any], *, case_ref: str, payee: str,
    claimed_end: int, authority: str, penalty: int, period_price: int, period_seconds: int,
    part: int = 0, setup_part: int | None = None,
) -> None:
    """A seller's ``delivery_end`` filing on a rate deal, ruled as the dispute
    authority documents a mechanical ruling.

    Exact: the case filed once by the payee, claiming ``delivery_end`` at
    ``claimed_end``, the end the storefront filed, the rate ``part`` held, and
    ``setup_part``, the setup's once part where the option prices one; the
    ruling's basis ``payee_filed``, its delivery end the claimed one, as a
    mechanical ruling of the claim states it, its effects a delivery end, a
    ``stop`` returning its period and a ``penalty``, in that order, every one
    applied — no ``penalty`` where the Agreement's ``penalty`` is zero, as a
    spot option's is, and no reverse of the setup charge, which the producer's
    ruling of a delivered deal's filing keeps, as its
    ``payee-filed-delivered-keeps-setup`` trace rules both under a zero
    penalty; the case closed as
    ruled; the rate part stopped by the authority's account with ``returned``,
    nothing reserved; each held part's extension lifted. By relation: the
    extension the filing reports for each part is the one the authority opened
    and lifted at payments; the ruled entry's effects are the closed entry's;
    the stop stated at the delivery end and effective then, or at its receipt
    once that passed; the stop's reversals summing to the periods earned after
    the delivery end up to the stop at ``period_price``, none when there were
    none; the penalty's, over every held part, summing to the Agreement's
    ``penalty`` capped at what the parts held after the stop's reversal, a
    penalty above every holding taking all of them; no other reversal of
    either part; the refund the rest of what was paid. Each reversal is the
    effect's whose id its payload names, however many an effect has. The
    penalty effect's recorded amount is ignored, since a producer may record
    the term or its cap: what it moved is compared. Everything else is ignored
    (module docstring).
    """
    kinds = ["end_delivery", "stop", *(["penalty"] if penalty else [])]
    ruling, effects = _ruling_checks(record, case_ref=case_ref, basis="payee_filed", kinds=kinds)
    parts = [*([setup_part] if setup_part is not None else []), part]
    by_part = {index: _reversals_by_effect(snapshot, authority=authority, part=index)
               for index in parts}
    penalty_id = effects.get("penalty", {}).get("id", ABSENT)
    taken = (0 if penalty_id is ABSENT
             else sum(sum(reversals.pop(penalty_id, [])) for reversals in by_part.values()))
    held = [amount(field(snapshot, f"parts.{index}.held")) for index in parts]
    capped = ABSENT if ABSENT in held else min(penalty, taken + sum(held))
    case = f"case {case_ref}"
    filed = _case_entries(record, case_ref, "filed")
    checks = [
        *_protection_checks(record, snapshot, case_ref=case_ref, filer=payee,
                            claimed_end=claimed_end, authority=authority, part=part),
        *ruling,
        _ruled_end_check(effects, case_ref=case_ref, ruled_end=claimed_end),
        *_authority_stop_checks(snapshot, effects, case_ref=case_ref, authority=authority,
                                part=part),
        *_reversal_checks(snapshot, effects, by_part[part], case_ref=case_ref, part=part,
                          period_price=period_price, period_seconds=period_seconds, own={}),
        Check("the authority's penalty reversals over every held part", taken, capped,
              f"the Agreement's penalty of {penalty}, capped at what the parts held after the "
              f"stop's reversal"),
    ]
    if setup_part is not None:
        checks += [
            *_held_part_checks(filed[0] if filed else {}, snapshot, case_ref=case_ref,
                               authority=authority, part=setup_part),
            Check(f"the authority's reversals of the setup part {setup_part} for no effect "
                  f"but the penalty", by_part[setup_part], {}),
        ]
    require(f"the ruling of {case} on the payee's filing", checks)


def assert_contested_case_ruled(
    record: list[Mapping[str, Any]], snapshot: Mapping[str, Any], *, case_ref: str, payer: str,
    payee: str, claimed_end: int, authority: str, period_price: int, period_seconds: int,
    basis: str, adjudicator: str | None = None, ruled_end: int | None = None,
    reverse_amount: int | None = None, part: int = 0,
) -> None:
    """A buyer's ``delivery_end`` filing the storefront contested, ruled with a
    stop and a reverse on ``basis``, by the adjudicator whose id is
    ``adjudicator`` where that basis is an adjudicator's.

    Exact: the case filed once by the payer, claiming ``delivery_end`` at
    ``claimed_end``, the end the buyer filed, ``part`` held; one answer by the
    payee before the ruling, the contest; the ruling's basis and adjudicator
    those the caller expects, its effects a delivery end, a ``stop`` returning
    its period and a ``reverse``, in that order, every one applied; the case
    closed as ruled; the part stopped by the authority's account with
    ``returned``, nothing reserved; the case's extension lifted; the ruling's
    delivery end ``ruled_end`` and the reverse effect's amount
    ``reverse_amount`` where the caller's own ruling fixed them, and each
    ignored where an adjudicator chose it. By relation: the extension the
    filing reports is the one the authority opened and lifted at payments; the
    ruled entry's effects are the closed entry's; the stop stated at the
    delivery end and effective then, or at its receipt once that passed; the
    stop's reversals summing to the periods earned after the ruling's delivery
    end up to the stop at ``period_price``, none when there were none; the
    reverse effect's summing to exactly its amount; no other reversal; the
    refund the rest of what was paid. Each reversal is the effect's whose id
    its payload names, however many an effect has. Everything else is ignored
    (module docstring).
    """
    ruling, effects = _ruling_checks(record, case_ref=case_ref, basis=basis,
                                     adjudicator=adjudicator,
                                     kinds=["end_delivery", "stop", "reverse"])
    ruled = _case_entries(record, case_ref, "ruled")
    ruled_at = ruled[0].get("sequence", 0) if ruled else 0
    answers = [entry.get("actor") for entry in _case_entries(record, case_ref, "appended")
               if entry.get("sequence", 0) < ruled_at]
    effect_amount = amount(field(effects.get("reverse", {}), "effect.amount"))
    case = f"case {case_ref}"
    checks = [
        *_protection_checks(record, snapshot, case_ref=case_ref, filer=payer,
                            claimed_end=claimed_end, authority=authority, part=part),
        Check(f"{case}: the answers before the ruling", answers, [payee]),
        *ruling,
        *_authority_stop_checks(snapshot, effects, case_ref=case_ref, authority=authority,
                                part=part),
        *_reversal_checks(snapshot, effects,
                          _reversals_by_effect(snapshot, authority=authority, part=part),
                          case_ref=case_ref, part=part, period_price=period_price,
                          period_seconds=period_seconds,
                          own={"reverse": (0 if effect_amount is ABSENT else effect_amount,
                                           "the reverse effect's amount")}),
    ]
    if ruled_end is not None:
        checks.append(_ruled_end_check(effects, case_ref=case_ref, ruled_end=ruled_end))
    if reverse_amount is not None:
        checks.append(Check(f"{case}: the reverse effect's amount", effect_amount, reverse_amount))
    require(f"the ruling of {case} on the payer's contested filing", checks)


def assert_payer_surrender_ruled(
    record: list[Mapping[str, Any]], snapshot: Mapping[str, Any], *, case_ref: str, payer: str,
    seller: Mapping[str, Any], claimed_end: int, authority: str, period_price: int,
    period_seconds: int, payer_notice_seconds: int = 0, part: int = 0,
) -> None:
    """A buyer's surrender filing carrying the payee's concurrence, on a rate deal
    whose payer's own stop landed before, at or after the surrender, ruled with
    the effects the dispute authority documents for a payee-signed claim: a
    delivery end and a stop at the claimed end under the payer's own treatment. The reversal that
    follows that stop, where the payer's stop landed later, is the lane's
    mediation double's stop rule over the payments engine, which no producer
    trace covers: this assertion holds the lane to it, not the authority.

    Exact: the case filed once by the payer, claiming ``delivery_end`` at
    ``claimed_end``, the instant the storefront's signed receipt gave the
    surrender, with cause ``payer``, ``part`` held; the filing carrying a
    concurrence signed by ``seller``, the Agreement's seller, whose proof the
    marketplace verifies and this assertion does not; the ruling's basis
    ``payee_signed`` and its
    delivery end the claimed one; its effects a delivery end and a ``stop``
    under the payer's own ``charged`` treatment, in that order, every one
    applied; the case closed as ruled; the part stopped by the payer's stop,
    ``charged``, the stopping event's account the payer's, nothing reserved; no
    stop of the authority's own recorded at payments, since a part already
    stopped answers a later stop with the stop it holds; the case's extension
    lifted. By relation: the concurrence's claim the filed claim; the
    extension the filing reports is the one the authority opened and lifted at
    payments; the ruled entry's effects are the closed entry's; the stop
    effect stated at the delivery end plus the payer's
    notice; the payer's stop effective at its receipt plus that notice; settled
    the periods through the one the payer's stop fell in, at ``period_price``;
    the stop effect's reversals summing to the periods that stop charged beyond
    those a stop at the delivery end charges, at ``period_price``; no other
    reversal; the refund the rest of what was paid. Each reversal is the
    effect's whose id its payload names. Everything else is ignored (module
    docstring).
    """
    ruling, effects = _ruling_checks(record, case_ref=case_ref, basis="payee_signed",
                                     kinds=["end_delivery", "stop"])
    prefix = f"parts.{part}"
    stop = field(effects.get("stop", {}), "effect")
    end_at = field(effects.get("end_delivery", {}), "effect.at")
    started = field(snapshot, f"{prefix}.started")
    effective = field(snapshot, f"{prefix}.stop.effectiveAt")
    charged = _periods(started, effective, period_seconds, started_period=True)
    owed = _periods(started, end_at, period_seconds, started_period=True)
    beyond = ABSENT if ABSENT in (charged, owed) else charged - owed
    gross = amount(field(snapshot, f"{prefix}.gross"))
    held = amount(field(snapshot, f"{prefix}.held"))
    released = amount(field(snapshot, f"{prefix}.released"))
    reversed_ = amount(field(snapshot, f"{prefix}.reversed"))
    remainder = (ABSENT if ABSENT in (gross, held, released, reversed_)
                 else gross - held - released - reversed_)
    reversals = _reversals_by_effect(snapshot, authority=authority, part=part)
    stop_id = effects.get("stop", {}).get("id", ABSENT)
    taken = 0 if stop_id is ABSENT else sum(reversals.pop(stop_id, []))
    case = f"case {case_ref}"
    filed = _case_entries(record, case_ref, "filed")[:1]
    require(f"the ruling of {case} on the payer's surrender", [
        *_protection_checks(record, snapshot, case_ref=case_ref, filer=payer,
                            claimed_end=claimed_end, authority=authority, part=part),
        Check(f"{case}: the filed claim's cause", field(filed, "0.filing.request.cause"), "payer"),
        Check(f"{case}: the filed concurrence's signer",
              field(filed, "0.filing.concurrence.signer"), dict(seller)),
        Check(f"{case}: the filed concurrence's claim", field(filed, "0.filing.concurrence.claim"),
              field(filed, "0.filing.request"), "the filed claim"),
        *ruling,
        _ruled_end_check(effects, case_ref=case_ref, ruled_end=claimed_end),
        Check(f"{case}: the stop effect's part", field(stop, "part"), part),
        Check(f"{case}: the stop effect's partialPeriod", field(stop, "partialPeriod"), "charged"),
        Check(f"{case}: the stop effect's at", field(stop, "at"),
              _plus(end_at, payer_notice_seconds),
              f"the ruling's delivery end plus the payer's notice of {payer_notice_seconds}s"),
        Check(f"{prefix}.stop.cause", field(snapshot, f"{prefix}.stop.cause"), "payer"),
        Check(f"{prefix}.stop.partialPeriod", field(snapshot, f"{prefix}.stop.partialPeriod"),
              "charged"),
        _stopper_check(snapshot, prefix, "stop", account=payer),
        Check(f"{prefix}.stop.effectiveAt", effective,
              _plus(_received_at(snapshot, prefix, "stop"), payer_notice_seconds),
              f"the stop's receivedAt plus the payer's notice of {payer_notice_seconds}s"),
        Check(f"the authority's stop events on part {part}",
              _authority_events(snapshot, "stop", authority, part), []),
        Check(f"{prefix}.stop.settled.gross",
              amount(field(snapshot, f"{prefix}.stop.settled.gross")),
              _times(charged, period_price),
              f"{charged!r} started periods of {period_seconds}s at {period_price}"),
        Check(f"{prefix}.reserved", amount(field(snapshot, f"{prefix}.reserved")), 0),
        Check(f"{prefix}.refunded", amount(field(snapshot, f"{prefix}.refunded")), remainder,
              f"{prefix}.gross less the held, released and reversed amounts"),
        Check(f"the authority's reversals of part {part} for {case}'s stop", taken,
              _times(beyond, period_price),
              f"{beyond!r} periods the payer's stop charged beyond a stop at the delivery end, "
              f"at {period_price}"),
        Check(f"the authority's reversals of part {part} for no effect of {case}'s ruling",
              reversals, {}),
    ])


def assert_seller_failure_filed(record: list[Mapping[str, Any]], *, case_ref: str, payee: str,
                                ended_at: int) -> None:
    """A seller's ``delivery_end`` filing on its own failure to serve a
    delivered deal, as the dispute authority recorded it.

    Exact: the case filed once by the payee, its claim ``delivery_end`` with
    cause ``payee`` and ``delivered`` true. By relation: the claimed end the end
    the storefront recorded. Everything else is ignored (module docstring).
    """
    case = f"case {case_ref}"
    filed = _case_entries(record, case_ref, "filed")
    entry: Mapping[str, Any] = filed[0] if filed else {}
    require(f"the seller's failure filing of {case}", [
        Check(f"{case}: filed entries", len(filed), 1),
        Check(f"{case}: the filing's actor", entry.get("actor", ABSENT), payee),
        Check(f"{case}: the filed claim's kind", field(entry, "filing.request.kind"),
              "delivery_end"),
        Check(f"{case}: the filed claim's cause", field(entry, "filing.request.cause"), "payee"),
        Check(f"{case}: the filed claim's delivered", field(entry, "filing.request.delivered"),
              True),
        Check(f"{case}: the filed claim's ended_at", field(entry, "filing.request.ended_at"),
              ended_at, "the end the storefront recorded"),
    ])


def assert_non_delivery_ruled(
    record: list[Mapping[str, Any]], snapshot: Mapping[str, Any], *, case_ref: str, payee: str,
    agreement_start: int, authority: str, penalty: int, period_price: int, period_seconds: int,
    rate_part: int, setup_amount: int | None,
) -> None:
    """A seller's ``delivery_end`` filing for a rate deal never delivered, ruled
    as the dispute authority documents a mechanical ruling of a payee's filing
    with ``delivered: false``.

    Exact: the case filed once by the payee, claiming ``delivery_end`` at
    ``agreement_start``, the never-delivered basis, with ``delivered`` false;
    every part held by the filing, the setup part, where the option prices one,
    and the rate part, started or not, whose reservation holds; the ruling's
    basis ``payee_filed`` and its delivery end that start; its effects
    a delivery end, a ``reverse`` of the whole setup charge where there is one,
    a ``stop`` returning its period and a ``penalty``, in that order, every one
    applied; the case closed as ruled; the setup part's reversals, attributed
    to the reverse effect, summing to the setup charge; the rate part stopped
    by the authority's account with ``returned``, nothing reserved. By
    relation: each part's extension the one the authority opened and lifted at
    payments; the ruled
    entry's effects the closed entry's; the stop stated at the delivery end and
    effective at the authority's receipt once that passed; the stop's reversals
    summing to the periods the rate part earned after the delivery end up to
    the stop at ``period_price``, none for a part that never started; the
    penalty's reversals, over every part, summing to the Agreement's
    ``penalty`` capped at what the parts held before it; no other reversal;
    the rate part's refund the rest of what was paid. Everything else is
    ignored (module docstring).
    """
    kinds = ["end_delivery", *(["reverse"] if setup_amount is not None else []), "stop",
             "penalty"]
    ruling, effects = _ruling_checks(record, case_ref=case_ref, basis="payee_filed",
                                     kinds=kinds)
    case = f"case {case_ref}"
    filed = _case_entries(record, case_ref, "filed")
    entry: Mapping[str, Any] = filed[0] if filed else {}
    protections = {item.get("part"): item for item in entry.get("parts", [])}
    checks = [
        Check(f"{case}: filed entries", len(filed), 1),
        Check(f"{case}: the filing's actor", entry.get("actor", ABSENT), payee),
        Check(f"{case}: the filed claim's kind", field(entry, "filing.request.kind"),
              "delivery_end"),
        Check(f"{case}: the filed claim's ended_at", field(entry, "filing.request.ended_at"),
              agreement_start, "the Agreement's start"),
        Check(f"{case}: the filed claim's delivered", field(entry, "filing.request.delivered"),
              False),
        Check(f"{case}: the filed claim's cause", field(entry, "filing.request.cause"), "payee"),
        *ruling,
        _ruled_end_check(effects, case_ref=case_ref, ruled_end=agreement_start),
    ]
    parts = [0, rate_part] if setup_amount is not None else [rate_part]
    for part in parts:
        extension = protections.get(part, {}).get("extension_ref", ABSENT)
        checks += [
            Check(f"{case}: the filing's protection of part {part}",
                  protections.get(part, {}).get("status", ABSENT), "held"),
            Check(f"the authority's extend events on part {part}",
                  [item.get("sequence")
                   for item in _authority_events(snapshot, "extend", authority, part)],
                  [extension], f"the extension_ref {case}'s filing reports"),
            Check(f"the authority's lift events on part {part}",
                  [field(item, "event.ref")
                   for item in _authority_events(snapshot, "lift", authority, part)],
                  [extension], f"the extension_ref {case}'s filing reports"),
            Check(f"parts.{part}.extensions", field(snapshot, f"parts.{part}.extensions"), []),
        ]
    checks += _authority_stop_checks(snapshot, effects, case_ref=case_ref, authority=authority,
                                     part=rate_part)

    by_part = {part: _reversals_by_effect(snapshot, authority=authority, part=part)
               for part in parts}
    penalty_id = effects.get("penalty", {}).get("id", ABSENT)
    taken = sum(sum(reversals.pop(penalty_id, [])) for reversals in by_part.values())
    held_after = [amount(field(snapshot, f"parts.{part}.held")) for part in parts]
    capped = ABSENT if ABSENT in held_after else min(penalty, taken + sum(held_after))
    checks.append(Check("the authority's penalty reversals over every part", taken, capped,
                        f"the Agreement's penalty of {penalty}, capped at what the parts held "
                        "before it"))
    if setup_amount is not None:
        reverse_id = effects.get("reverse", {}).get("id", ABSENT)
        checks += [
            Check(f"{case}: the reverse effect", field(effects.get("reverse", {}), "effect"),
                  {"kind": "reverse", "part": 0, "amount": str(setup_amount)}),
            Check("the authority's reversals of the setup part for the reverse effect",
                  sum(by_part[0].pop(reverse_id, [])), setup_amount, "the setup charge"),
            Check("the authority's reversals of the setup part for no other effect",
                  by_part[0], {}),
        ]
    prefix = f"parts.{rate_part}"
    started = field(snapshot, f"{prefix}.started")
    effective = field(snapshot, f"{prefix}.stop.effectiveAt")
    end_at = field(effects.get("end_delivery", {}), "effect.at")
    if started is ABSENT:
        after_end: Any = 0
    elif ABSENT in (end_at, effective):
        after_end = ABSENT
    else:
        after_end = (_periods(started, effective, period_seconds, started_period=False)
                     - _periods(started, max(int(end_at), int(started)), period_seconds,
                                started_period=False))
    stop_id = effects.get("stop", {}).get("id", ABSENT)
    checks += [
        Check(f"the authority's reversals of part {rate_part} for {case}'s stop",
              sum(by_part[rate_part].pop(stop_id, [])), _times(after_end, period_price),
              f"{after_end!r} periods earned after the delivery end, at {period_price}"),
        Check(f"the authority's reversals of part {rate_part} for no effect of {case}'s ruling",
              by_part[rate_part], {}),
    ]
    require(f"the ruling of {case} on the payee's non-delivery filing", checks)


def assert_paid_out_case_dismissed(
    record: list[Mapping[str, Any]], before: Mapping[str, Any], snapshot: Mapping[str, Any], *,
    case_ref: str, payer: str, claimed_end: int, authority: str, part: int = 0,
) -> None:
    """A buyer's ``delivery_end`` filing on a rate deal whose part has already
    paid out, accepted and dismissed with nothing held, moving no money.

    ``before`` is the snapshot read before the filing; ``snapshot`` the one
    read after it.

    Exact: the case filed once by the payer, claiming ``delivery_end`` at
    ``claimed_end``, the end the buyer filed; the filing's protection of
    ``part`` ``not_held`` for the reason ``paid_out``; no ruled entry; the case
    closed once, ``dismissed`` because ``nothing_held``, with no effect; no
    payment event from the authority's account on the transaction — no
    extension, stop, reversal or lift; the part holding nothing. By relation:
    the part released what its stop settled; its held, released, reversed and
    refunded amounts, and its stop, as the snapshot before the filing read
    them. Everything else is ignored (module docstring).
    """
    filed = _case_entries(record, case_ref, "filed")
    closed = _case_entries(record, case_ref, "closed")
    entry: Mapping[str, Any] = filed[0] if filed else {}
    closing: Mapping[str, Any] = closed[0] if closed else {}
    protection = next((item for item in entry.get("parts", []) if item.get("part") == part), {})
    prefix = f"parts.{part}"
    case = f"case {case_ref}"
    require(f"the dismissal of {case} over a paid-out part", [
        Check(f"{case}: filed entries", len(filed), 1),
        Check(f"{case}: the filing's actor", entry.get("actor", ABSENT), payer),
        Check(f"{case}: the filed claim's kind", field(entry, "filing.request.kind"),
              "delivery_end"),
        Check(f"{case}: the filed claim's ended_at", field(entry, "filing.request.ended_at"),
              claimed_end),
        Check(f"{case}: the filing's protection of part {part}",
              (protection.get("status", ABSENT), protection.get("reason", ABSENT)),
              ("not_held", "paid_out")),
        Check(f"{case}: ruled entries", len(_case_entries(record, case_ref, "ruled")), 0),
        Check(f"{case}: closed entries", len(closed), 1),
        Check(f"{case}: the closed entry's reason",
              (closing.get("reason", ABSENT), closing.get("dismissal_reason", ABSENT)),
              ("dismissed", "nothing_held")),
        Check(f"{case}: the closed entry's effects", closing.get("outcome", ABSENT), []),
        Check("the authority's payment events on the transaction",
              [field(item, "event.kind") for item in snapshot.get("events", [])
               if item.get("account") == authority], []),
        Check(f"{prefix}.held", amount(field(snapshot, f"{prefix}.held")), 0),
        Check(f"{prefix}.released", amount(field(snapshot, f"{prefix}.released")),
              amount(field(snapshot, f"{prefix}.stop.settled.gross")),
              f"{prefix}.stop.settled.gross"),
        *[Check(f"{prefix}.{name}", field(snapshot, f"{prefix}.{name}"),
                field(before, f"{prefix}.{name}"), "the snapshot read before the filing")
          for name in ("held", "released", "reversed", "refunded", "stop")],
    ])


def assert_payer_stopped_case_ruled(
    record: list[Mapping[str, Any]], snapshot: Mapping[str, Any], *, case_ref: str, payer: str,
    claimed_end: int, authority: str, answers: list[str], basis: str,
    adjudicator: str | None = None, ruled_end: int | None = None,
    reverse_amount: int | None = None, part: int = 0,
) -> None:
    """A buyer's ``delivery_end`` filing on a rate deal whose payer had already
    stopped its part, ruled with a delivery end and a reverse on ``basis``, by
    the adjudicator whose id is ``adjudicator`` where that basis is an
    adjudicator's.

    Exact: the case filed once by the payer, claiming ``delivery_end`` at
    ``claimed_end``, the end the buyer filed, ``part`` held; the answers on the
    record before the ruling, by account, ``answers`` — none where the seller
    never answered, the payee's where it contested; the ruling's basis and
    adjudicator those the caller expects, its effects a delivery end and a
    ``reverse``, in that order, every one applied, the reverse effect ``{kind:
    reverse, part: part, amount: reverse_amount}`` and no other field; the case
    closed as ruled; the part stopped by the payer's own stop, ``charged``, the
    stopping event's account the payer's, nothing reserved; no stop of the
    authority's recorded at payments; the case's extension lifted; the ruling's
    delivery end ``ruled_end``. ``ruled_end`` and ``reverse_amount`` are
    compared where the caller's own ruling fixed them, and each ignored where
    an adjudicator chose it: the reverse effect is then exact on its other
    fields. By relation: the extension the filing reports is the one the
    authority opened and lifted at payments; the ruled entry's effects are the
    closed entry's; the authority's reversals attributed to the reverse effect
    summing to its amount; no other reversal; the refund the rest of what was
    paid. Each reversal is the effect's whose id its payload names. Everything
    else is ignored (module docstring).
    """
    ruling, effects = _ruling_checks(record, case_ref=case_ref, basis=basis,
                                     adjudicator=adjudicator,
                                     kinds=["end_delivery", "reverse"])
    ruled = _case_entries(record, case_ref, "ruled")
    ruled_at = ruled[0].get("sequence", 0) if ruled else 0
    answered = [entry.get("actor") for entry in _case_entries(record, case_ref, "appended")
                if entry.get("sequence", 0) < ruled_at]
    prefix = f"parts.{part}"
    gross = amount(field(snapshot, f"{prefix}.gross"))
    held = amount(field(snapshot, f"{prefix}.held"))
    released = amount(field(snapshot, f"{prefix}.released"))
    reversed_ = amount(field(snapshot, f"{prefix}.reversed"))
    remainder = (ABSENT if ABSENT in (gross, held, released, reversed_)
                 else gross - held - released - reversed_)
    reversals = _reversals_by_effect(snapshot, authority=authority, part=part)
    reverse_id = effects.get("reverse", {}).get("id", ABSENT)
    taken = 0 if reverse_id is ABSENT else sum(reversals.pop(reverse_id, []))
    reverse = field(effects.get("reverse", {}), "effect")
    effect_amount = amount(field(reverse, "amount"))
    case = f"case {case_ref}"
    if reverse_amount is None:
        reverse_check = Check(
            f"{case}: the reverse effect, its amount the adjudicator's",
            ({key: value for key, value in reverse.items() if key != "amount"}
             if isinstance(reverse, Mapping) else reverse),
            {"kind": "reverse", "part": part})
    else:
        reverse_check = Check(f"{case}: the reverse effect", reverse,
                              {"kind": "reverse", "part": part, "amount": str(reverse_amount)})
    checks = [
        *_protection_checks(record, snapshot, case_ref=case_ref, filer=payer,
                            claimed_end=claimed_end, authority=authority, part=part),
        Check(f"{case}: the answers before the ruling", answered, answers),
        *ruling,
        reverse_check,
        Check(f"{prefix}.stop.cause", field(snapshot, f"{prefix}.stop.cause"), "payer"),
        Check(f"{prefix}.stop.partialPeriod", field(snapshot, f"{prefix}.stop.partialPeriod"),
              "charged"),
        _stopper_check(snapshot, prefix, "stop", account=payer),
        Check(f"the authority's stop events on part {part}",
              _authority_events(snapshot, "stop", authority, part), []),
        Check(f"{prefix}.reserved", amount(field(snapshot, f"{prefix}.reserved")), 0),
        Check(f"{prefix}.refunded", amount(field(snapshot, f"{prefix}.refunded")), remainder,
              f"{prefix}.gross less the held, released and reversed amounts"),
        Check(f"the authority's reversals of part {part} for {case}'s reverse effect", taken,
              effect_amount, "the reverse effect's amount"),
        Check(f"the authority's reversals of part {part} for no effect of {case}'s ruling",
              reversals, {}),
    ]
    if ruled_end is not None:
        checks.append(_ruled_end_check(effects, case_ref=case_ref, ruled_end=ruled_end))
    require(f"the ruling of {case} on the payer's filing over its own stop", checks)


def _case_events(snapshot: Mapping[str, Any], kind: str, authority: str, part: int,
                 case_ref: str) -> list[Mapping[str, Any]]:
    """The payment events of ``kind`` the authority's account sent on ``part``
    for ``case_ref``, as their payload names it, in sequence."""
    return [entry for entry in _authority_events(snapshot, kind, authority, part)
            if field(entry, "event.payload.case_ref") == case_ref]


def assert_payee_revision_ruled(
    record: list[Mapping[str, Any]], snapshot: Mapping[str, Any], *, case_ref: str,
    earlier_case_ref: str, payee: str, claimed_end: int, authority: str, penalty: int,
    period_price: int, period_seconds: int, part: int = 0,
) -> None:
    """A payee's ``delivery_end`` filed after one earlier ``delivery_end`` case
    on the Agreement, claiming an earlier end: a revision of that case, ruled
    mechanically and netted against the earlier ruling, as the dispute
    authority's published revision traces rule one on a deal whose only part is
    ``part``, a rate part — after a payee's ruling
    (``payee-revision-after-payee-ruling``) and after a payee-signed ruling of
    the payer's claim (``payee-revision-after-payee-signed-ruling``). Both
    traces also reverse once parts' unserved shares, which a deal with none
    does not carry, so a ``reverse`` effect fails this assertion.

    Exact: the revision filed once by the payee, its claim exactly the plain
    ``delivery_end`` of a delivered deal at ``claimed_end``, the earlier end the
    storefront filed, with cause ``payee`` and naming no earlier case; ``part``
    held by the revision's own extension, which it lifted; the earlier case
    ``earlier_case_ref`` closed before the revision was filed; the ruling's
    basis ``payee_filed``, its delivery end the claimed one, its effects a
    delivery end, a ``stop`` of ``part`` at that end returning its period and,
    only where the earlier case's ruling took none, a ``penalty``, in that
    order, every one applied; the case closed as ruled; no stop of the
    revision's own recorded at payments, the part keeping the stop it already
    held; nothing reserved. By relation: the claimed end no later than the
    earlier case's claim; the stop's reversals summing to what the part's stop
    settled, less the earlier case's reversals of the part but its penalty's,
    less what a stop at the claimed end returning its period keeps, as far as
    the part held it; the penalty's reversals summing to the Agreement's
    ``penalty`` capped at what the part held after the stop's reversal; no
    other reversal of the part for the revision; the refund the rest of what
    was paid. Each reversal is the case's whose payload names it, and the
    effect's whose id it names. Everything else is ignored (module docstring).
    """
    prefix = f"parts.{part}"
    case = f"case {case_ref}"
    earlier_filed = _case_entries(record, earlier_case_ref, "filed")[:1]
    earlier_closed = _case_entries(record, earlier_case_ref, "closed")[:1]
    earlier_outcome = field(earlier_closed, "0.outcome")
    earlier_effects = ({item["effect"]["kind"]: item
                        for item in earlier_outcome if "effect" in item}
                       if isinstance(earlier_outcome, list) else {})
    earlier_penalty = earlier_effects.get("penalty", {}).get("id", ABSENT)
    owed = 0 if earlier_penalty is not ABSENT else penalty
    kinds = ["end_delivery", "stop", *(["penalty"] if owed else [])]
    ruling, effects = _ruling_checks(record, case_ref=case_ref, basis="payee_filed", kinds=kinds)
    filed = _case_entries(record, case_ref, "filed")
    entry: Mapping[str, Any] = filed[0] if filed else {}
    protection = next((item for item in entry.get("parts", []) if item.get("part") == part), {})
    extension = protection.get("extension_ref", ABSENT)
    stop = field(effects.get("stop", {}), "effect")
    by_effect: dict[Any, list[int]] = {}
    for item in _case_events(snapshot, "reverse", authority, part, case_ref):
        by_effect.setdefault(field(item, "event.payload.effect_id"), []).append(
            int(field(item, "event.amount")))
    def taken(kind: str) -> int:
        effect_id = effects.get(kind, {}).get("id", ABSENT)
        return 0 if effect_id is ABSENT else sum(by_effect.pop(effect_id, []))
    stop_taken, penalty_taken = taken("stop"), taken("penalty")
    returned_before = sum(
        int(field(item, "event.amount"))
        for item in _case_events(snapshot, "reverse", authority, part, earlier_case_ref)
        if field(item, "event.payload.effect_id") != earlier_penalty)
    settled = amount(field(snapshot, f"{prefix}.stop.settled.gross"))
    kept = _times(_periods(field(snapshot, f"{prefix}.started"), claimed_end, period_seconds,
                           started_period=False), period_price)
    gross = amount(field(snapshot, f"{prefix}.gross"))
    held = amount(field(snapshot, f"{prefix}.held"))
    released = amount(field(snapshot, f"{prefix}.released"))
    reversed_ = amount(field(snapshot, f"{prefix}.reversed"))
    remainder = (ABSENT if ABSENT in (gross, held, released, reversed_)
                 else gross - held - released - reversed_)
    between = (ABSENT if ABSENT in (settled, kept, held)
               else min(max(0, settled - returned_before - kept),
                        held + stop_taken + penalty_taken))
    capped = ABSENT if held is ABSENT else min(owed, held + penalty_taken)
    earlier_end = field(earlier_filed, "0.filing.request.ended_at")
    revised_before = (ABSENT if earlier_end is ABSENT else claimed_end <= int(earlier_end))
    closed_first = (field(earlier_closed, "0.sequence") is not ABSENT and bool(filed)
                    and int(field(earlier_closed, "0.sequence")) < int(entry.get("sequence", 0)))
    require(f"the ruling of {case}, the payee's revision of case {earlier_case_ref}", [
        Check(f"{case}: filed entries", len(filed), 1),
        Check(f"{case}: the filing's actor", entry.get("actor", ABSENT), payee),
        Check(f"{case}: the filed claim", field(entry, "filing.request"),
              {"kind": "delivery_end", "ended_at": claimed_end, "delivered": True,
               "cause": "payee"}),
        Check(f"{case}: the filed claim's end no later than case {earlier_case_ref}'s",
              revised_before, True, f"case {earlier_case_ref}'s claimed end {earlier_end!r}"),
        Check(f"case {earlier_case_ref} closed before {case} was filed", closed_first, True),
        Check(f"{case}: the filing's protection of part {part}", protection.get("status", ABSENT),
              "held"),
        Check(f"the authority's extend events on part {part} for {case}",
              [item.get("sequence") for item in
               _case_events(snapshot, "extend", authority, part, case_ref)],
              [extension], f"the extension_ref {case}'s filing reports"),
        Check(f"the authority's lift events on part {part} for {case}",
              [field(item, "event.ref") for item in
               _case_events(snapshot, "lift", authority, part, case_ref)],
              [extension], f"the extension_ref {case}'s filing reports"),
        Check(f"{prefix}.extensions", field(snapshot, f"{prefix}.extensions"), []),
        *ruling,
        _ruled_end_check(effects, case_ref=case_ref, ruled_end=claimed_end),
        Check(f"{case}: the stop effect", stop,
              {"kind": "stop", "part": part, "at": claimed_end, "partialPeriod": "returned"}),
        Check(f"the authority's stop events on part {part} for {case}",
              _case_events(snapshot, "stop", authority, part, case_ref), []),
        Check(f"{prefix}.reserved", amount(field(snapshot, f"{prefix}.reserved")), 0),
        Check(f"{prefix}.refunded", amount(field(snapshot, f"{prefix}.refunded")), remainder,
              f"{prefix}.gross less the held, released and reversed amounts"),
        Check(f"the authority's reversals of part {part} for {case}'s stop", stop_taken, between,
              f"{prefix}.stop.settled.gross {settled!r}, less case {earlier_case_ref}'s "
              f"reversals but its penalty's, {returned_before!r}, less the {kept!r} a stop at "
              f"the claimed end keeps, as far as the part held it"),
        Check(f"the authority's penalty reversals of part {part} for {case}", penalty_taken,
              capped, f"the Agreement's penalty of {owed}, owed only where case "
              f"{earlier_case_ref}'s ruling took none, capped at what the part held after "
              f"the stop's reversal"),
        Check(f"the authority's reversals of part {part} for no effect of {case}'s ruling",
              by_effect, {}),
    ])


#: The kind of an evidence envelope whose bytes are a payments service's signed
#: snapshot, as the dispute authority names it.
SIGNED_SNAPSHOT_EVIDENCE = "arkhai.payments.signed-snapshot.v1"
#: The kind of the envelope the dispute authority itself adds to every filing it
#: records: how it maps the filed Agreement's terms onto the payment's parts.
MAPPING_EVIDENCE = "arkhai.mediation.mapping.v1"
#: An envelope that holds no item to compare.
_UNOPENED: tuple[bool, Any, Any] = (False, ABSENT, ABSENT)


def _parsed(envelope: Mapping[str, Any]) -> tuple[bool, Any]:
    """Whether an evidence envelope's bytes hash to the digest it states, and
    the JSON they hold; ``ABSENT`` for what does not decode."""
    encoded = str(envelope.get("bytes", ""))
    try:
        raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    except (binascii.Error, ValueError):
        return False, ABSENT
    matches = hashlib.sha256(raw).hexdigest() == envelope.get("sha256")
    try:
        return matches, json.loads(raw)
    except ValueError:
        return matches, ABSENT


def _opened(envelope: Mapping[str, Any]) -> tuple[bool, Any, Any]:
    """An envelope of the market's evidence opened: whether its bytes hash to
    the digest it states, the item they hold, and that item's body read as
    JSON; ``ABSENT`` for what does not decode."""
    matches, item = _parsed(envelope)
    try:
        return matches, item, json.loads(base64.b64decode(item["body"]))
    except (ValueError, KeyError, TypeError, binascii.Error):
        return matches, ABSENT, ABSENT


def _producer(identity: Mapping[str, Any]) -> str:
    return f"{identity.get('scheme')}:{identity.get('identifier')}"


def _contests(record: list[Mapping[str, Any]], *, case_ref: str,
              payee: str) -> list[tuple[tuple[bool, Any, Any], Any, Any]]:
    """The storefront's contests of the case: each ``respondent_contest`` item
    the payee's answers before any ruling append, opened, with its envelope's
    producer and kind."""
    ruled = _case_entries(record, case_ref, "ruled")
    ruled_at = ruled[0].get("sequence", math.inf) if ruled else math.inf
    return [
        (_opened(envelope), envelope.get("producer", ABSENT), envelope.get("kind", ABSENT))
        for answer in _case_entries(record, case_ref, "appended")
        if answer.get("actor") == payee and answer.get("sequence", 0) < ruled_at
        for envelope in answer.get("items", [])
        if field(_opened(envelope)[1], "kind") == "respondent_contest"
    ]


def contest_count(record: list[Mapping[str, Any]], *, case_ref: str, payee: str) -> int:
    """How many contests of the case the payee's answers before any ruling
    carry, the storefront's ``respondent_contest`` items, whatever they
    state."""
    return len(_contests(record, case_ref=case_ref, payee=payee))


def contested_available_at(record: list[Mapping[str, Any]], *, case_ref: str,
                           payee: str) -> int | None:
    """The instant the storefront's one contest of the case states it recorded
    the deal available, or None where the record holds no single contest
    stating one. A run on wall time reads it here, since the storefront's clock
    stamped it and no other output states it; ``assert_contested_evidence``
    then holds the contest to it, beside the bounds the caller observed."""
    contests = _contests(record, case_ref=case_ref, payee=payee)
    if len(contests) != 1:
        return None
    available = field(contests[0][0][2], "available_at")
    return None if available is ABSENT or available is None else int(available)


def assert_contested_evidence(
    record: list[Mapping[str, Any]], *, case_ref: str, payee: str, buyer: Mapping[str, Any],
    seller: Mapping[str, Any], observation: Mapping[str, Any],
    stop_snapshot: Mapping[str, Any], delivered_at: int, authority: str,
) -> None:
    """A buyer's case carrying its watchdog's observation and the payments
    service's signed snapshot of its stop, contested by the storefront with its
    record of the deal's availability: each party's evidence class as the
    case's record holds it.

    ``observation`` is the evidence item the buyer's watchdog kept, as JSON;
    ``stop_snapshot`` the signed snapshot the buyer filed, as JSON, its proof
    included; ``buyer`` and ``seller`` the Agreement's parties;
    ``delivered_at`` the instant the deal became available as the caller
    supplies it, which a lane observes on its own lane time and a run on wall
    time reads from the contest itself (``contested_available_at``), so there
    the comparison holds by construction and the caller bounds the instant.

    Exact: the case's one filed entry carries the filer's two evidence items
    and one of ``authority``'s own, its mapping of the Agreement's terms,
    wherever it stands among them, each one's bytes hashing to the digest it
    states. The filer's are first the market's evidence envelope, produced by
    ``buyer``, its item of class ``buyer_observation`` and kind
    ``watchdog_probe_failures``; then the signed snapshot's, produced by the
    payments service that signed it, at the instant it states it was observed.
    That the snapshot was filed, as it was signed, is all this compares of it:
    whether the authority verified it, and what it made of it, no output here
    says. The payee's answers before any ruling carry, among the items they
    append, the storefront's contest, in the same envelope, its bytes hashing
    to their digest, produced by ``seller``, of class ``seller_assertion`` and
    kind ``respondent_contest``, its body naming the case. By relation: the
    filed item is ``observation``, the buyer's own, as JSON equal to the item
    it kept; the filed snapshot equal to ``stop_snapshot``; the contest's
    body's ``available_at``, the instant the storefront recorded the deal
    available, equal to ``delivered_at``. The storefront's other appended
    items, which it keeps of every exchange, what the authority's mapping
    states, and every other envelope's own instant are ignored (module
    docstring).
    """
    filed = _case_entries(record, case_ref, "filed")
    entry: Mapping[str, Any] = filed[0] if filed else {}
    envelopes = field(entry, "filing.items")
    envelopes = envelopes if isinstance(envelopes, list) else []
    mappings = [item for item in envelopes if item.get("kind") == MAPPING_EVIDENCE]
    envelopes = [item for item in envelopes if item.get("kind") != MAPPING_EVIDENCE]
    contests = _contests(record, case_ref=case_ref, payee=payee)
    kinds = [envelope.get("kind", ABSENT) for envelope in envelopes]
    observed, stopped = envelopes if len(envelopes) == 2 else ({}, {})
    matches, item, _ = _opened(observed)
    snapshot_matches, snapshot = _parsed(stopped)
    issuer = field(stop_snapshot, "snapshot.issuer")
    (contest_matches, contest, body), contest_producer, contest_kind = (
        contests[0] if len(contests) == 1 else (_UNOPENED, ABSENT, ABSENT))
    available = field(body, "available_at")
    case = f"case {case_ref}"
    require(f"the evidence of {case}", [
        Check(f"{case}: filed entries", len(filed), 1),
        Check(f"{case}: the producers of the authority's mapping of the filing",
              [mapping.get("producer", ABSENT) for mapping in mappings], [authority]),
        Check(f"{case}: the mapping's bytes hash to its sha256",
              all(_parsed(mapping)[0] for mapping in mappings), True),
        Check(f"{case}: the filing's evidence items", len(envelopes), 2),
        Check(f"{case}: the filed envelopes' kinds", kinds,
              [MARKET_EVIDENCE, SIGNED_SNAPSHOT_EVIDENCE]),
        Check(f"{case}: the filed item's bytes hash to its sha256", matches, True),
        Check(f"{case}: the filed item's producer", observed.get("producer", ABSENT),
              _producer(buyer)),
        Check(f"{case}: the filed item's classification", field(item, "classification"),
              "buyer_observation"),
        Check(f"{case}: the filed item's kind", field(item, "kind"), "watchdog_probe_failures"),
        Check(f"{case}: the filed item", item, dict(observation),
              "the observation the buyer's watchdog kept"),
        Check(f"{case}: the filed snapshot's bytes hash to its sha256", snapshot_matches, True),
        Check(f"{case}: the filed snapshot's producer", stopped.get("producer", ABSENT),
              _producer(issuer)),
        Check(f"{case}: the filed snapshot's instant", stopped.get("at", ABSENT),
              field(stop_snapshot, "snapshot.observedAt"), "the instant it states"),
        Check(f"{case}: the filed snapshot", snapshot, dict(stop_snapshot),
              "the signed snapshot of the buyer's stop"),
        Check(f"{case}: the payee's contests before any ruling", len(contests), 1),
        Check(f"{case}: the contest's envelope kind", contest_kind, MARKET_EVIDENCE),
        Check(f"{case}: the contest's bytes hash to its sha256", contest_matches, True),
        Check(f"{case}: the contest's producer", contest_producer, _producer(seller)),
        Check(f"{case}: the contest's classification", field(contest, "classification"),
              "seller_assertion"),
        Check(f"{case}: the case the contest's body names", field(body, "case.case_ref"),
              case_ref),
        Check(f"{case}: the contest's available_at", available, delivered_at,
              "the instant the deal became available"),
    ])
