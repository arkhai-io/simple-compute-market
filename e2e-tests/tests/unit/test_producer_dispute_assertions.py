"""The rate-dispute rows' shared assertions hold on outputs shaped as the doubles emit them.

Each output is two producers'. The payments snapshot is the payments kit's
``PaymentsAuthority`` engine's (``payments_engine``), the engine the lanes'
payments double serves, driven through the payment events this test writes as
the mediation double sends them for the row's ruling, its payloads included —
its extend on filing, the stop, the reversal of earnings since a passed stop
time, an operator's reverse, a penalty's reversal of what the part still holds,
the lift. The dispute authority's record of the case is entries this test
writes in the shape the mediation double writes them, each validated by the
mediation kit's contract model; the doubles' own outputs are asserted by the
lane's rows. The seller's filing is ruled with a penalty above and below what
the part holds, applied a period after the end as the lane applies it and at
once as a hosted authority does; the buyer's contested case with an
adjudicator's stop and reverse; a spot seller's filing under no penalty, ruled
with no penalty effect; the seller's filing on the setup-priced option, its
penalty above every holding taking the setup charge and the rate part's
earnings, or, filed before any period is earned, the setup charge alone; the
buyer's surrender, its own stop landing a period later, ruled as the authority
rules a payee-signed claim; the storefront's filing for a deal never delivered,
with and without a setup charge and a started rate part, ruled as the authority
rules such a filing; the buyer's filing over a rate part already paid out,
dismissed with nothing held; the buyer's filing over its own stop, unanswered
or contested, ruled by a delivery end and reverse of an operator's or an
adjudicator's; and the seller's revision of an earlier case, after a payee's
ruling with and without a penalty and after a payee-signed ruling of the
buyer's surrender, netted against the earlier ruling as the authority's
revision traces net it. A contested case's evidence — the buyer's watchdog's
observation and its stop's signed snapshot, which its filing carries, and the
storefront's contest its answer appends — is held to each party's evidence
class. Each assertion passes on its row's output, fails naming the field and
both values when an exact or a related field is altered — the filed claim and
the ruled end included, even where the ruling's own times move together — and
ignores record references, payment payloads but for their effect ids, and the
case references of a revision's, signatures and ``observedAt``. Every account
and key is a development fixture, never used on any network.
"""

from __future__ import annotations

import base64
import copy
from typing import Any

import pytest
from market_arkhai_mediation.contract import vectors
from market_arkhai_mediation.models import RecordEntry
from market_arkhai_payments.models import SignedTransactionSnapshot
from market_deal_lifecycle_contracts.models import EvidenceItem
from market_identity import canonical_json

from tests.e2e.roles.helpers.mediation import (
    kept_evidence,
    signed_snapshot_json,
    snapshot_evidence,
)
from tests.e2e.roles.helpers.producer_assertions import (
    assert_contested_case_ruled,
    assert_contested_evidence,
    assert_non_delivery_ruled,
    assert_paid_out_case_dismissed,
    assert_payee_filing_ruled,
    assert_payee_revision_ruled,
    assert_payer_stopped_case_ruled,
    assert_payer_surrender_ruled,
    contest_count,
    contested_available_at,
)
from tests.unit.payments_engine import (
    AUTHORITY,
    PAYEE,
    PAYER,
    PERIOD_SECONDS,
    PRICE,
    SIGNER,
    T0,
    TERM_END,
    Engine,
)

CASE = "case-unit-1"
#: The Agreement's digest the record names; a development fixture.
AGREEMENT = "cd" * 32
#: The mediation double's record-signing identity; a development fixture.
ISSUER = {"scheme": "ed25519", "identifier": "A" * 42 + "A"}
#: A minute into the second period: the case's delivery end.
DELIVERY_END = T0 + PERIOD_SECONDS + 60
#: The seller's ruling applies a period later, past the second period's end.
RULED_AT = DELIVERY_END + PERIOD_SECONDS
#: The adjudicator of the contested rulings; its key is a development fixture.
ADJUDICATOR = {"id": "contested-payer-end", "key": "ed25519:" + "A" * 43}
#: Who rules, as a ruled entry states it: that adjudicator, or a person.
ADJUDICATED: dict[str, Any] = {"basis": "adjudicator", "adjudicator": ADJUDICATOR}
OPERATED: dict[str, Any] = {"basis": "operator"}
#: The Agreement's premature-stop penalty: above what the part holds, then below.
PENALTIES = (24 * PRICE, PRICE // 2)

Output = tuple[list[dict[str, Any]], dict[str, Any]]


def _entry(transaction: str, kind: str, sequence: int, actor: str, at: int,
           extension: int, **fields: Any) -> dict[str, Any]:
    """One record entry as the mediation double writes it, held to the contract."""
    entry = {"agreement": AGREEMENT, "transaction": transaction, "case_ref": CASE,
             "sequence": sequence, "record_ref": f"record-{sequence}", "actor": actor, "at": at,
             "parts": [{"part": 0, "status": "held", "extension_ref": extension}],
             "issuer": ISSUER, "kind": kind, **fields}
    RecordEntry.model_validate(entry)
    return entry


def _filed(transaction: str, filer: str, cause: str, extension: int) -> dict[str, Any]:
    return _entry(transaction, "filed", 1, filer, DELIVERY_END, extension, filing={
        "transaction": transaction, "agreement": {"agreement": "fixture"},
        "request": {"kind": "delivery_end", "ended_at": DELIVERY_END, "delivered": True,
                    "cause": cause},
        "claim": "delivery ended", "items": [],
    })


def _effect_id(number: int | str) -> str:
    """An effect's id as the double numbers a case's first ruling's effects."""
    return f"{CASE}:1:{number}"


def _outcome(effects: list[dict[str, Any]], states: list[str]) -> list[dict[str, Any]]:
    """The ruling's outcome: its delivery end, then its payment effects numbered
    from one."""
    ids = [_effect_id("end"), *(_effect_id(number) for number in range(1, len(effects)))]
    return [{"id": effect_id, "effect": effect, "state": state}
            for effect_id, effect, state in zip(ids, effects, states)]


def _send(engine: Engine, transaction: str, key: int | str, event: dict[str, Any],
          effect: int | None = None) -> dict:
    """One payment event from the authority's account for an effect, keyed beneath
    it and carrying the payload the double sends: the id of ``effect``, by default
    the effect the key numbers."""
    number = key if effect is None else effect
    return engine.submit(transaction, AUTHORITY, f"mediation:{CASE}:1:effect:{key}",
                         {**event, "payload": {"case_ref": CASE, "effect_id": _effect_id(number)}})


def _extend(engine: Engine, transaction: str) -> int:
    stored = engine.submit(transaction, AUTHORITY, f"mediation:{CASE}:extend:0",
                           {"kind": "extend", "part": 0, "payload": {"case_ref": CASE}})
    return int(stored["sequence"])


def _lift(engine: Engine, transaction: str, extension: int) -> None:
    engine.submit(transaction, AUTHORITY, f"mediation:{CASE}:lift:0",
                  {"kind": "lift", "part": 0, "ref": extension, "payload": {"case_ref": CASE}})


def seller_filing_output(penalty: int, ruled_at: int = RULED_AT, *, split: bool = False
                         ) -> Output:
    """The seller's filing at the delivery end, its mechanical ruling applied at
    ``ruled_at``: the stop, whose time has passed, a stop now, then the reversal
    of any period earned since the end, attributed to the stop, in two reversals
    with ``split``; the penalty's reversal of what the part still holds; the
    lift. The lane's gated ruling applies a period later, after the part earned
    a period; a hosted authority rules at once, within the period the end fell
    in, and the stop then reverses nothing."""
    engine = Engine(funds=40 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=None)
    engine.authority.reserve(transaction, TERM_END)
    engine.now = DELIVERY_END
    extension = _extend(engine, transaction)
    engine.now = ruled_at
    _send(engine, transaction, 1, {"kind": "stop", "part": 0, "partialPeriod": "returned"})
    earned_since = int(engine.snapshot(transaction)["parts"][0]["rate"]["grossEarned"]) - PRICE
    if earned_since and split:
        for index, share in enumerate((earned_since // 2, earned_since - earned_since // 2)):
            _send(engine, transaction, f"1:reverse:{index}",
                  {"kind": "reverse", "part": 0, "amount": str(share)}, effect=1)
    elif earned_since:
        _send(engine, transaction, "1:reverse",
              {"kind": "reverse", "part": 0, "amount": str(earned_since)}, effect=1)
    held = int(engine.snapshot(transaction)["parts"][0]["held"])
    effects = [{"kind": "end_delivery", "at": DELIVERY_END},
               {"kind": "stop", "part": 0, "at": DELIVERY_END, "partialPeriod": "returned"}]
    if penalty:
        # A zero penalty, a spot option's, is no effect of the producer's ruling.
        _send(engine, transaction, "2:part:0",
              {"kind": "reverse", "part": 0, "amount": str(min(penalty, held))}, effect=2)
        effects.append({"kind": "penalty", "amount": str(penalty)})
    _lift(engine, transaction, extension)
    count = len(effects)
    record = [
        _filed(transaction, PAYEE, "payee", extension),
        _entry(transaction, "ruled", 2, AUTHORITY, DELIVERY_END, extension, basis="payee_filed",
               outcome=_outcome(effects, ["prepared"] * count)),
        _entry(transaction, "closed", 3, AUTHORITY, ruled_at, extension, reason="ruled",
               basis="payee_filed", outcome=_outcome(effects, ["applied"] * count)),
    ]
    return record, engine.snapshot(transaction)


def contested_case_output(ruler: dict[str, Any] = ADJUDICATED) -> Output:
    """The buyer's filing, the seller's contest, and ``ruler``'s stop at the
    claimed end and reverse of the held first period, applied at once."""
    engine = Engine(funds=10 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=None)
    engine.now = DELIVERY_END
    extension = _extend(engine, transaction)
    _send(engine, transaction, 1, {"kind": "stop", "part": 0, "at": DELIVERY_END,
                                   "partialPeriod": "returned"})
    _send(engine, transaction, 2, {"kind": "reverse", "part": 0, "amount": str(PRICE)})
    _lift(engine, transaction, extension)
    effects = [{"kind": "end_delivery", "at": DELIVERY_END},
               {"kind": "stop", "part": 0, "at": DELIVERY_END, "partialPeriod": "returned"},
               {"kind": "reverse", "part": 0, "amount": str(PRICE)}]
    record = [
        _filed(transaction, PAYER, "payer", extension),
        _entry(transaction, "appended", 2, PAYEE, DELIVERY_END, extension, items=[]),
        _entry(transaction, "ruled", 3, AUTHORITY, DELIVERY_END, extension, **ruler,
               outcome=_outcome(effects, ["applied", "prepared", "prepared"])),
        _entry(transaction, "closed", 4, AUTHORITY, DELIVERY_END, extension, reason="ruled",
               basis=ruler["basis"], outcome=_outcome(effects, ["applied"] * 3)),
    ]
    return record, engine.snapshot(transaction)


def _seller(output: Output, penalty: int = PENALTIES[0]) -> None:
    record, snapshot = output
    assert_payee_filing_ruled(record, snapshot, case_ref=CASE, payee=PAYEE,
                              claimed_end=DELIVERY_END, authority=AUTHORITY, penalty=penalty,
                              period_price=PRICE, period_seconds=PERIOD_SECONDS)


def _contested(output: Output, reverse_amount: int | None = PRICE,
               ruled_end: int | None = DELIVERY_END, *, basis: str = "adjudicator",
               adjudicator: str | None = ADJUDICATOR["id"]) -> None:
    record, snapshot = output
    assert_contested_case_ruled(record, snapshot, case_ref=CASE, payer=PAYER, payee=PAYEE,
                                claimed_end=DELIVERY_END, authority=AUTHORITY,
                                period_price=PRICE, period_seconds=PERIOD_SECONDS,
                                basis=basis, adjudicator=adjudicator,
                                ruled_end=ruled_end, reverse_amount=reverse_amount)


def _altered(data: Any, path: str, value: Any) -> Any:
    altered = copy.deepcopy(data)
    keys = path.split(".")
    target: Any = altered
    for key in keys[:-1]:
        target = target[int(key)] if key.isdigit() else target[key]
    target[keys[-1]] = value
    return altered


def _message(check, output) -> str:
    with pytest.raises(AssertionError) as failure:
        check(output)
    return str(failure.value)


@pytest.mark.parametrize("penalty", PENALTIES)
def test_the_seller_filing_assertion_holds_on_its_output(penalty):
    output = seller_filing_output(penalty)
    _seller(output, penalty)
    reversals = [int(item["event"]["amount"]) for item in output[1]["events"]
                 if item["event"]["kind"] == "reverse"]
    # The penalty above the holdings takes all the part held; the one below, itself.
    assert reversals == [PRICE, min(penalty, PRICE)], reversals


@pytest.mark.parametrize("penalty", PENALTIES)
def test_the_seller_filing_assertion_holds_on_a_ruling_applied_at_once(penalty):
    """Ruled seconds after the end, within its period, as a hosted authority
    rules: the stop reverses nothing, and the penalty takes what the part held."""
    output = seller_filing_output(penalty, ruled_at=DELIVERY_END + 2)
    _seller(output, penalty)
    reversals = [(item["event"]["payload"]["effect_id"], int(item["event"]["amount"]))
                 for item in output[1]["events"] if item["event"]["kind"] == "reverse"]
    assert reversals == [(_effect_id(2), min(penalty, PRICE))], reversals


def test_the_seller_filing_assertion_sums_an_effects_reversals():
    """The stop's reversal of the earnings since the end, made in two reversals
    under its id, holds as one."""
    output = seller_filing_output(PENALTIES[0], split=True)
    _seller(output)
    stop_reversals = [int(item["event"]["amount"]) for item in output[1]["events"]
                      if item["event"]["kind"] == "reverse"
                      and item["event"]["payload"]["effect_id"] == _effect_id(1)]
    assert stop_reversals == [PRICE // 2, PRICE - PRICE // 2], stop_reversals


def test_the_contested_case_assertion_holds_on_its_output():
    _contested(contested_case_output())


def test_a_reverse_amount_an_adjudicator_chose_is_not_compared():
    """Where the caller does not fix the reverse amount, any amount payments
    reversed exactly holds; where it does, another fails naming both."""
    output = contested_case_output()
    _contested(output, reverse_amount=None)
    message = _message(lambda value: _contested(value, reverse_amount=PRICE // 2), output)
    assert (f"case {CASE}: the reverse effect's amount: expected {PRICE // 2!r}, "
            f"got {PRICE!r}") in message, message


@pytest.mark.parametrize(("output", "check"), [
    (lambda: seller_filing_output(PENALTIES[0]), _seller),
    (contested_case_output, _contested),
], ids=["seller", "contested"])
def test_a_filed_claim_other_than_the_one_sent_fails_naming_it(output, check):
    """The filing's claim is the scenario's own input: another end, or another
    kind, differs from what was sent."""
    record, snapshot = output()
    message = _message(check, (_altered(record, "0.filing.request.ended_at", DELIVERY_END + 1),
                               snapshot))
    assert (f"case {CASE}: the filed claim's ended_at: expected {DELIVERY_END!r}, "
            f"got {DELIVERY_END + 1!r}") in message, message
    message = _message(check, (_altered(record, "0.filing.request.kind", "effects"), snapshot))
    assert (f"case {CASE}: the filed claim's kind: expected 'delivery_end', "
            f"got 'effects'") in message, message


def _ruled_times_moved(record: list[dict[str, Any]], seconds: int) -> list[dict[str, Any]]:
    """The record with the ruling's delivery end and stop time both moved by
    ``seconds``, in the ruled and the closed entry alike: a ruling consistent
    with itself, on an end other than the one claimed."""
    moved = copy.deepcopy(record)
    for entry in moved:
        for item in entry.get("outcome", []):
            effect = item["effect"]
            if effect["kind"] in ("end_delivery", "stop"):
                # A new mapping: the entries share their effects' mappings.
                item["effect"] = {**effect, "at": effect["at"] + seconds}
    return moved


@pytest.mark.parametrize(("output", "check"), [
    (lambda: seller_filing_output(PENALTIES[0]), _seller),
    (contested_case_output, _contested),
], ids=["seller", "contested"])
def test_a_ruling_moved_off_the_claimed_end_fails_naming_only_the_ruled_end(output, check):
    """Half a minute earlier, within the same period, every relation among the
    ruling's own times and the payments still holds; only the ruled end, held
    to the claimed one, differs."""
    record, snapshot = output()
    message = _message(check, (_ruled_times_moved(record, -30), snapshot))
    differences = [line for line in message.splitlines() if line.startswith("  ")]
    assert differences == [f"  case {CASE}: the ruling's delivery end: expected "
                           f"{DELIVERY_END!r}, got {DELIVERY_END - 30!r}"], message


def test_a_ruled_end_an_adjudicator_chose_is_not_compared():
    """Where the caller does not fix the contested case's ruled end, a ruling
    on another end holds, its stop still related to it."""
    record, snapshot = contested_case_output()
    _contested((_ruled_times_moved(record, -30), snapshot), ruled_end=None)


def test_a_ruling_on_another_basis_fails_naming_it_and_both_values():
    record, snapshot = seller_filing_output(PENALTIES[0])
    message = _message(_seller, (_altered(record, "2.basis", "operator"), snapshot))
    assert f"case {CASE}: the closed entry's basis: expected 'payee_filed', got 'operator'" in message


def test_a_stop_by_another_cause_fails_naming_it():
    record, snapshot = contested_case_output()
    message = _message(_contested, (record, _altered(snapshot, "parts.0.stop.cause", "payee")))
    assert "parts.0.stop.cause: expected 'authority', got 'payee'" in message, message


def test_an_effect_left_prepared_fails_naming_the_states():
    record, snapshot = contested_case_output()
    message = _message(_contested, (_altered(record, "3.outcome.2.state", "prepared"), snapshot))
    assert (f"case {CASE}: the effects' states: expected ['applied', 'applied', 'applied'], "
            f"got ['applied', 'applied', 'prepared']") in message, message


def _reversal_altered(snapshot: dict[str, Any], effect: str, **event: Any) -> dict[str, Any]:
    """The snapshot with the reversal attributed to ``effect`` altered: its amount, or
    the effect id its payload names."""
    altered = copy.deepcopy(snapshot)
    [reversal] = [item for item in altered["events"] if item["event"]["kind"] == "reverse"
                  and item["event"]["payload"]["effect_id"] == effect]
    if "amount" in event:
        reversal["event"]["amount"] = event["amount"]
    if "effect_id" in event:
        reversal["event"]["payload"] = {**reversal["event"]["payload"],
                                        "effect_id": event["effect_id"]}
    return altered


def test_a_stop_reversal_of_other_than_the_earnings_since_the_end_fails_naming_the_relation():
    record, snapshot = seller_filing_output(PENALTIES[0])
    message = _message(_seller, (record, _reversal_altered(snapshot, _effect_id(1),
                                                           amount=str(2 * PRICE))))
    assert (f"the authority's reversals of part 0 for case {CASE}'s stop: expected {PRICE!r} "
            f"(1 periods earned after the delivery end, at {PRICE}), got {2 * PRICE!r}"
            ) in message, message


def test_a_reversal_attributed_to_another_effect_fails_naming_the_effect_short_of_it():
    """The stop's reversal carried under the penalty's id: the stop has none. The
    penalty above the holdings takes whatever the part held, so its own sum is not
    what shows it."""
    record, snapshot = seller_filing_output(PENALTIES[0])
    message = _message(_seller, (record, _reversal_altered(snapshot, _effect_id(1),
                                                           effect_id=_effect_id(2))))
    assert (f"the authority's reversals of part 0 for case {CASE}'s stop: expected {PRICE!r} "
            f"(1 periods earned after the delivery end, at {PRICE}), got 0") in message, message


def test_a_reversal_naming_no_effect_is_not_taken_for_a_missing_stops():
    """A ruling with no stop effect: a reversal whose payload names no effect is
    not taken for the stop's, and is reported as attributed to nothing."""
    record, snapshot = copy.deepcopy(seller_filing_output(PENALTIES[0]))
    for entry in record:
        if "outcome" in entry:
            entry["outcome"] = [item for item in entry["outcome"]
                                if item["effect"]["kind"] != "stop"]
    for item in snapshot["events"]:
        if item["event"].get("payload", {}).get("effect_id") == _effect_id(1):
            item["event"]["payload"] = {"case_ref": CASE}
    message = _message(_seller, (record, snapshot))
    assert (f"the authority's reversals of part 0 for no effect of case {CASE}'s ruling: "
            f"expected {{}}, got {{<absent>: [{PRICE!r}]}}") in message, message


def test_a_reversal_attributed_to_no_effect_of_the_ruling_fails_naming_it():
    record, snapshot = contested_case_output()
    message = _message(_contested, (record, _reversal_altered(snapshot, _effect_id(2),
                                                              effect_id="elsewhere")))
    assert (f"the authority's reversals of part 0 for no effect of case {CASE}'s ruling: "
            f"expected {{}}, got {{'elsewhere': [{PRICE!r}]}}") in message, message


def test_a_penalty_beyond_its_cap_fails_naming_the_relation():
    """A penalty taking more than the Agreement's penalty differs from the cap."""
    penalty = PENALTIES[1]
    record, snapshot = seller_filing_output(penalty)
    message = _message(lambda output: _seller(output, penalty // 2), (record, snapshot))
    assert (f"the authority's penalty reversals over every held part: expected "
            f"{penalty // 2!r} (the Agreement's penalty of {penalty // 2}, capped at what the "
            f"parts held after the stop's reversal), got {penalty!r}") in message, message


def test_a_stop_taking_effect_before_its_receipt_fails_naming_the_relation():
    record, snapshot = seller_filing_output(PENALTIES[0])
    message = _message(_seller, (record, _altered(snapshot, "parts.0.stop.effectiveAt",
                                                  DELIVERY_END)))
    assert (f"parts.0.stop.effectiveAt: expected {RULED_AT!r} (the stop effect's at, or the "
            f"authority's receipt of the stop once that passed), got {DELIVERY_END!r}") in message


def test_an_extension_left_open_fails_naming_the_lift():
    record, snapshot = contested_case_output()
    extension = record[0]["parts"][0]["extension_ref"]
    events = [item for item in snapshot["events"] if item["event"]["kind"] != "lift"]
    message = _message(_contested, (record, {**snapshot, "events": events}))
    assert (f"the authority's lift events on part 0: expected [{extension!r}] (the extension_ref "
            f"case {CASE}'s filing reports), got []") in message, message


def test_a_case_with_no_contest_fails_naming_the_answers():
    record, snapshot = contested_case_output()
    message = _message(_contested, ([entry for entry in record if entry["kind"] != "appended"],
                                    snapshot))
    assert f"case {CASE}: the answers before the ruling: expected [{PAYEE!r}], got []" in message


def _renamed(output: Output, keep: tuple[str, ...] = ()) -> Output:
    """The output with its record references renamed, its payloads replaced but
    for their effect ids and, with ``keep``, the other fields named, a signature
    altered and its ``observedAt`` a day later."""
    record, snapshot = output
    record = [{**entry, "record_ref": f"renamed-{entry['record_ref']}"} for entry in record]
    snapshot = copy.deepcopy(snapshot)
    snapshot["observedAt"] = int(snapshot["observedAt"]) + 86_400
    snapshot["receipt"]["proof"]["value"] = "A" * 86
    for entry in snapshot["events"]:
        payload = entry["event"].get("payload", {})
        entry["event"]["payload"] = {"anything": "the authority's own", **{
            name: payload[name] for name in ("effect_id", *keep) if name in payload}}
    return record, snapshot


def test_record_references_payloads_signatures_and_observed_at_are_ignored():
    _seller(_renamed(seller_filing_output(PENALTIES[0])))
    _contested(_renamed(contested_case_output()))


# ===========================================================================
# The buyer's surrender while the payment authority is unreachable
# ===========================================================================

#: A minute into the first period: the instant the storefront's receipt gives
#: the surrender, which the buyer's filing claims.
SURRENDERED_AT = T0 + 60
#: A minute into the second period: where the payer's stop, retried once the
#: payment authority answers, lands.
STOP_LANDED_AT = T0 + PERIOD_SECONDS + 60
#: The Agreement's seller, whose concurrence the buyer's filing carries; a
#: development fixture.
SELLER = {"scheme": "ed25519", "identifier": "S" * 42 + "A"}


def payer_surrender_output(stop_landed_at: int = STOP_LANDED_AT) -> Output:
    """The buyer's filing at the surrender, the payer's own stop landing at
    ``stop_landed_at``, then the mechanical ruling of the payee-signed claim: its
    stop at the surrender, under the payer's ``charged`` treatment, answered with
    the payer's stop the part already holds, so payments records no stop of the
    authority's; the reversal of the periods the payer's stop charged beyond a
    stop at the surrender, attributed to the stop; the lift."""
    engine = Engine(funds=10 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=None)
    if stop_landed_at < SURRENDERED_AT:
        engine.now = stop_landed_at
        engine.stop(transaction, PAYER)
    engine.now = SURRENDERED_AT
    extension = _extend(engine, transaction)
    if stop_landed_at >= SURRENDERED_AT:
        engine.now = stop_landed_at
        engine.stop(transaction, PAYER)
    _send(engine, transaction, 1, {"kind": "stop", "part": 0, "partialPeriod": "charged"})
    earned = int(engine.snapshot(transaction)["parts"][0]["rate"]["grossEarned"])
    if earned > PRICE:
        _send(engine, transaction, "1:reverse",
              {"kind": "reverse", "part": 0, "amount": str(earned - PRICE)}, effect=1)
    _lift(engine, transaction, extension)
    effects = [{"kind": "end_delivery", "at": SURRENDERED_AT},
               {"kind": "stop", "part": 0, "at": SURRENDERED_AT, "partialPeriod": "charged"}]
    filed = _filed(transaction, PAYER, "payer", extension)
    filed["filing"]["request"]["ended_at"] = SURRENDERED_AT
    filed["filing"]["concurrence"] = {
        "agreement": AGREEMENT, "claim": copy.deepcopy(filed["filing"]["request"]),
        "signer": SELLER, "proof": {"scheme": "ed25519", "value": "P" * 85 + "A"},
    }
    RecordEntry.model_validate(filed)
    record = [
        filed,
        _entry(transaction, "ruled", 2, AUTHORITY, stop_landed_at, extension,
               basis="payee_signed", outcome=_outcome(effects, ["prepared"] * 2)),
        _entry(transaction, "closed", 3, AUTHORITY, stop_landed_at, extension, reason="ruled",
               basis="payee_signed", outcome=_outcome(effects, ["applied"] * 2)),
    ]
    return record, engine.snapshot(transaction)


def _surrender(output: Output) -> None:
    record, snapshot = output
    assert_payer_surrender_ruled(record, snapshot, case_ref=CASE, payer=PAYER, seller=SELLER,
                                 claimed_end=SURRENDERED_AT, authority=AUTHORITY,
                                 period_price=PRICE, period_seconds=PERIOD_SECONDS)


def test_the_surrender_assertion_holds_on_its_output():
    output = payer_surrender_output()
    _surrender(output)
    snapshot = output[1]
    stops = [item["account"] for item in snapshot["events"] if item["event"]["kind"] == "stop"]
    reversals = [int(item["event"]["amount"]) for item in snapshot["events"]
                 if item["event"]["kind"] == "reverse"]
    # One stop, the payer's; the second period it charged is reversed.
    assert (stops, reversals) == ([PAYER], [PRICE]), (stops, reversals)


def test_the_surrender_assertion_holds_on_a_stop_landing_in_the_surrenders_period():
    """The payer's stop landing within the period the surrender fell in charges
    nothing beyond it: the ruling's stop reverses nothing."""
    output = payer_surrender_output(stop_landed_at=SURRENDERED_AT + 60)
    _surrender(output)
    assert not [item for item in output[1]["events"] if item["event"]["kind"] == "reverse"]


@pytest.mark.parametrize("landed", [SURRENDERED_AT - 1, SURRENDERED_AT])
def test_the_surrender_assertion_holds_on_a_stop_landing_no_later_than_the_surrender(landed: int):
    output = payer_surrender_output(stop_landed_at=landed)
    _surrender(output)
    assert not [item for item in output[1]["events"] if item["event"]["kind"] == "reverse"]


def test_a_surrender_ruled_on_another_basis_fails_naming_it():
    record, snapshot = payer_surrender_output()
    message = _message(_surrender, (_altered(record, "2.basis", "payee_filed"), snapshot))
    assert (f"case {CASE}: the closed entry's basis: expected 'payee_signed', "
            f"got 'payee_filed'") in message, message


def test_a_surrender_claimed_by_the_payee_fails_naming_the_cause():
    record, snapshot = payer_surrender_output()
    message = _message(_surrender, (_altered(record, "0.filing.request.cause", "payee"),
                                    snapshot))
    assert f"case {CASE}: the filed claim's cause: expected 'payer', got 'payee'" in message


def test_a_surrender_filed_without_the_sellers_concurrence_fails_naming_it():
    record, snapshot = payer_surrender_output()
    record = copy.deepcopy(record)
    del record[0]["filing"]["concurrence"]
    message = _message(_surrender, (record, snapshot))
    assert (f"case {CASE}: the filed concurrence's signer: expected {SELLER!r}, got <absent>"
            ) in message, message


def test_a_concurrence_in_another_claim_fails_naming_the_relation():
    record, snapshot = payer_surrender_output()
    message = _message(_surrender, (_altered(record, "0.filing.concurrence.claim.ended_at",
                                             SURRENDERED_AT + 1), snapshot))
    assert f"case {CASE}: the filed concurrence's claim: expected" in message, message
    assert "(the filed claim)" in message, message


def test_a_surrender_stop_returning_its_period_fails_naming_the_treatment():
    record, snapshot = payer_surrender_output()
    record = _altered(record, "1.outcome.1.effect.partialPeriod", "returned")
    record = _altered(record, "2.outcome.1.effect.partialPeriod", "returned")
    message = _message(_surrender, (record, snapshot))
    assert (f"case {CASE}: the stop effect's partialPeriod: expected 'charged', "
            f"got 'returned'") in message, message


def test_a_surrender_part_stopped_by_the_authority_fails_naming_it():
    record, snapshot = payer_surrender_output()
    message = _message(_surrender, (record, _altered(snapshot, "parts.0.stop.cause",
                                                     "authority")))
    assert "parts.0.stop.cause: expected 'payer', got 'authority'" in message, message


def test_a_surrender_reversal_of_other_than_the_periods_beyond_fails_naming_the_relation():
    record, snapshot = payer_surrender_output()
    message = _message(_surrender, (record, _reversal_altered(snapshot, _effect_id(1),
                                                              amount=str(PRICE // 2))))
    assert (f"the authority's reversals of part 0 for case {CASE}'s stop: expected {PRICE!r} "
            f"(1 periods the payer's stop charged beyond a stop at the delivery end, at "
            f"{PRICE}), got {PRICE // 2!r}") in message, message


def test_the_surrender_assertion_ignores_references_payloads_signatures_and_observed_at():
    _surrender(_renamed(payer_surrender_output()))


# ===========================================================================
# A filing for a deal never delivered
# ===========================================================================

#: The Agreement's start: the never-delivered basis a non-delivery filing claims.
START = T0
#: Where the lane rules it: past the delivery deadline, a minute into the
#: second period, so a rate part started at the start has earned one period.
PAST_THE_DEADLINE = T0 + PERIOD_SECONDS + 60
#: The setup charge the setup-priced option prices.
SETUP = 100_000
#: The Agreement's premature-stop penalty, above anything a part still holds.
NON_DELIVERY_PENALTY = 24 * PRICE


def _protected_entry(transaction: str, kind: str, sequence: int, actor: str,
                     protections: list[dict[str, Any]], **fields: Any) -> dict[str, Any]:
    """One record entry as the mediation double writes it for a filing holding
    several parts, held to the contract."""
    entry = {"agreement": AGREEMENT, "transaction": transaction, "case_ref": CASE,
             "sequence": sequence, "record_ref": f"record-{sequence}", "actor": actor,
             "at": PAST_THE_DEADLINE, "parts": protections, "issuer": ISSUER, "kind": kind,
             **fields}
    RecordEntry.model_validate(entry)
    return entry


def non_delivery_output(*, setup: bool, started: bool) -> Output:
    """The storefront's ``delivery_end`` with ``delivered: false`` for the
    Agreement's start, filed past the deadline, every part held, and its ruling
    applied at once: the setup charge reversed whole, where the option prices
    one; the rate part stopped now, its time long passed, then the reversal of
    whatever it earned since the start, attributed to the stop; the penalty's
    reversal of what the parts still hold, which is nothing; the lifts."""
    engine = Engine(funds=10 * PRICE + SETUP)
    transaction = engine.approve_on_demand(setup_amount=SETUP if setup else None, start=started)
    rate = 1 if setup else 0
    parts = [0, 1] if setup else [0]
    engine.now = PAST_THE_DEADLINE
    extensions = {
        part: int(engine.submit(transaction, AUTHORITY, f"mediation:{CASE}:extend:{part}",
                                {"kind": "extend", "part": part,
                                 "payload": {"case_ref": CASE}})["sequence"])
        for part in parts
    }
    effects: list[dict[str, Any]] = [{"kind": "end_delivery", "at": START}]
    if setup:
        reverse = {"kind": "reverse", "part": 0, "amount": str(SETUP)}
        _send(engine, transaction, len(effects), reverse)
        effects.append(reverse)
    stop = len(effects)
    _send(engine, transaction, stop, {"kind": "stop", "part": rate, "partialPeriod": "returned"})
    effects.append({"kind": "stop", "part": rate, "at": START, "partialPeriod": "returned"})
    earned = int(engine.snapshot(transaction)["parts"][rate].get("rate", {})
                 .get("grossEarned", "0"))
    if earned:
        _send(engine, transaction, f"{stop}:reverse",
              {"kind": "reverse", "part": rate, "amount": str(earned)}, effect=stop)
    penalty = len(effects)
    left = NON_DELIVERY_PENALTY
    for part, held in enumerate(int(item["held"])
                                for item in engine.snapshot(transaction)["parts"]):
        if min(left, held):
            _send(engine, transaction, f"{penalty}:part:{part}",
                  {"kind": "reverse", "part": part, "amount": str(min(left, held))},
                  effect=penalty)
            left -= min(left, held)
    effects.append({"kind": "penalty", "amount": str(NON_DELIVERY_PENALTY)})
    for part in parts:
        engine.submit(transaction, AUTHORITY, f"mediation:{CASE}:lift:{part}",
                      {"kind": "lift", "part": part, "ref": extensions[part],
                       "payload": {"case_ref": CASE}})
    protections = [{"part": part, "status": "held", "extension_ref": extensions[part]}
                   for part in parts]
    count = len(effects)
    record = [
        _protected_entry(transaction, "filed", 1, PAYEE, protections, filing={
            "transaction": transaction, "agreement": {"agreement": "fixture"},
            "request": {"kind": "delivery_end", "ended_at": START, "delivered": False,
                        "cause": "payee"},
            "claim": "delivery ended", "items": [],
        }),
        _protected_entry(transaction, "ruled", 2, AUTHORITY, protections, basis="payee_filed",
                         outcome=_outcome(effects, ["prepared"] * count)),
        _protected_entry(transaction, "closed", 3, AUTHORITY, protections, reason="ruled",
                         basis="payee_filed", outcome=_outcome(effects, ["applied"] * count)),
    ]
    return record, engine.snapshot(transaction)


def _non_delivery(output: Output, *, setup: bool) -> None:
    record, snapshot = output
    assert_non_delivery_ruled(record, snapshot, case_ref=CASE, payee=PAYEE,
                              agreement_start=START, authority=AUTHORITY,
                              penalty=NON_DELIVERY_PENALTY, period_price=PRICE,
                              period_seconds=PERIOD_SECONDS, rate_part=1 if setup else 0,
                              setup_amount=SETUP if setup else None)


_NON_DELIVERIES = [(True, False), (False, True), (True, True), (False, False)]


@pytest.mark.parametrize(("setup", "started"), _NON_DELIVERIES,
                         ids=["undelivered-setup", "billed", "billed-setup", "unstarted"])
def test_the_non_delivery_assertion_holds_on_its_output(setup, started):
    output = non_delivery_output(setup=setup, started=started)
    _non_delivery(output, setup=setup)
    parts = output[1]["parts"]
    # The ruling returned everything: nothing is left held or released.
    assert [(int(part["held"]), int(part["released"])) for part in parts] == [(0, 0)] * len(parts)


def test_a_filing_that_claims_delivery_fails_naming_it():
    record, snapshot = non_delivery_output(setup=True, started=False)
    message = _message(lambda output: _non_delivery(output, setup=True),
                       (_altered(record, "0.filing.request.delivered", True), snapshot))
    assert f"case {CASE}: the filed claim's delivered: expected False, got True" in message


def test_a_filing_claiming_another_end_fails_naming_the_agreements_start():
    record, snapshot = non_delivery_output(setup=False, started=True)
    message = _message(lambda output: _non_delivery(output, setup=False),
                       (_altered(record, "0.filing.request.ended_at", START + 300), snapshot))
    assert (f"case {CASE}: the filed claim's ended_at: expected {START!r} (the Agreement's "
            f"start), got {START + 300!r}") in message, message


def test_a_setup_charge_not_returned_whole_fails_naming_it():
    record, snapshot = non_delivery_output(setup=True, started=True)
    message = _message(lambda output: _non_delivery(output, setup=True),
                       (record, _reversal_altered(snapshot, _effect_id(1),
                                                  amount=str(SETUP // 2))))
    assert ("the authority's reversals of the setup part for the reverse effect: expected "
            f"{SETUP!r} (the setup charge), got {SETUP // 2!r}") in message, message


def test_a_stop_reversal_of_other_than_what_the_part_earned_fails_naming_the_relation():
    record, snapshot = non_delivery_output(setup=True, started=True)
    message = _message(lambda output: _non_delivery(output, setup=True),
                       (record, _reversal_altered(snapshot, _effect_id(2),
                                                  amount=str(2 * PRICE))))
    assert (f"the authority's reversals of part 1 for case {CASE}'s stop: expected {PRICE!r} "
            f"(1 periods earned after the delivery end, at {PRICE}), got {2 * PRICE!r}"
            ) in message, message


def test_a_part_that_never_started_owes_no_stop_reversal():
    """A reversal attributed to the stop of a rate part with no start: the part
    earned nothing, so none is expected."""
    record, snapshot = non_delivery_output(setup=False, started=True)
    unstarted = copy.deepcopy(snapshot)
    del unstarted["parts"][0]["started"]
    message = _message(lambda output: _non_delivery(output, setup=False), (record, unstarted))
    assert (f"the authority's reversals of part 0 for case {CASE}'s stop: expected 0 "
            f"(0 periods earned after the delivery end, at {PRICE}), got {PRICE!r}"
            ) in message, message


def test_a_penalty_leaving_money_held_fails_naming_the_cap():
    """Money still held after the ruling is money the penalty, above every
    holding, should have taken."""
    record, snapshot = non_delivery_output(setup=True, started=False)
    message = _message(lambda output: _non_delivery(output, setup=True),
                       (record, _altered(snapshot, "parts.0.held", "1000")))
    assert ("the authority's penalty reversals over every part: expected 1000 (the "
            f"Agreement's penalty of {NON_DELIVERY_PENALTY}, capped at what the parts held "
            "before it), got 0") in message, message


def test_a_part_the_filing_did_not_hold_fails_naming_it():
    record, snapshot = non_delivery_output(setup=True, started=False)
    message = _message(lambda output: _non_delivery(output, setup=True),
                       (_altered(record, "0.parts.1.status", "not_held"), snapshot))
    assert f"case {CASE}: the filing's protection of part 1: expected 'held', got 'not_held'" in message


@pytest.mark.parametrize(("setup", "started"), _NON_DELIVERIES,
                         ids=["undelivered-setup", "billed", "billed-setup", "unstarted"])
def test_the_non_delivery_assertion_ignores_references_payloads_signatures_and_observed_at(
    setup, started,
):
    _non_delivery(_renamed(non_delivery_output(setup=setup, started=started)), setup=setup)


# ===========================================================================
# The seller's filing under no penalty, and on the setup-priced option
# ===========================================================================

def test_a_spot_sellers_filing_under_no_penalty_holds_with_no_penalty_effect():
    """A spot option states no penalty: the ruling's effects are the delivery
    end and the stop alone, and the first period stays held for the seller."""
    output = seller_filing_output(0)
    _seller(output, 0)
    part = output[1]["parts"][0]
    assert (int(part["held"]), int(part["reversed"])) == (PRICE, PRICE), part


def test_a_penalty_effect_under_no_penalty_fails_naming_the_effects():
    record, snapshot = seller_filing_output(PENALTIES[0])
    message = _message(lambda output: _seller(output, 0), (record, snapshot))
    assert (f"case {CASE}: the closed entry's effects, by kind: expected ['end_delivery', "
            "'stop'], got ['end_delivery', 'stop', 'penalty']") in message, message


def setup_filing_output(ruled_at: int, delivery_end: int = DELIVERY_END) -> Output:
    """The seller's filing at ``delivery_end`` on the setup-priced option, both
    parts held, its mechanical ruling applied at ``ruled_at``: the rate part's
    stop, a stop now once its time has passed, then the reversal of any period
    earned since the end; the penalty, above every holding, reversing what each
    part then holds in mandate order, the setup charge first; the lifts. A
    filing of a delivered deal reverses no setup charge of its own."""
    engine = Engine(funds=40 * PRICE + SETUP)
    transaction = engine.approve_on_demand(setup_amount=SETUP, start=True)
    engine.authority.reserve(transaction, TERM_END)
    engine.now = delivery_end
    extensions = {
        part: int(engine.submit(transaction, AUTHORITY, f"mediation:{CASE}:extend:{part}",
                                {"kind": "extend", "part": part,
                                 "payload": {"case_ref": CASE}})["sequence"])
        for part in (0, 1)
    }
    engine.now = ruled_at
    stop: dict[str, Any] = {"kind": "stop", "part": 1, "partialPeriod": "returned"}
    if delivery_end >= ruled_at:
        stop["at"] = delivery_end
    _send(engine, transaction, 1, stop)
    rate = engine.snapshot(transaction)["parts"][1]
    earned_since = int(rate["rate"]["grossEarned"]) - PRICE * (
        (delivery_end - int(rate["started"])) // PERIOD_SECONDS)
    if earned_since:
        _send(engine, transaction, "1:reverse",
              {"kind": "reverse", "part": 1, "amount": str(earned_since)}, effect=1)
    left = NON_DELIVERY_PENALTY
    for part, held in enumerate(int(item["held"])
                                for item in engine.snapshot(transaction)["parts"]):
        if min(left, held):
            _send(engine, transaction, f"2:part:{part}",
                  {"kind": "reverse", "part": part, "amount": str(min(left, held))}, effect=2)
            left -= min(left, held)
    for part in (0, 1):
        engine.submit(transaction, AUTHORITY, f"mediation:{CASE}:lift:{part}",
                      {"kind": "lift", "part": part, "ref": extensions[part],
                       "payload": {"case_ref": CASE}})
    protections = [{"part": part, "status": "held", "extension_ref": extensions[part]}
                   for part in (0, 1)]
    effects = [{"kind": "end_delivery", "at": delivery_end},
               {"kind": "stop", "part": 1, "at": delivery_end, "partialPeriod": "returned"},
               {"kind": "penalty", "amount": str(NON_DELIVERY_PENALTY)}]
    record = [
        _protected_entry(transaction, "filed", 1, PAYEE, protections, filing={
            "transaction": transaction, "agreement": {"agreement": "fixture"},
            "request": {"kind": "delivery_end", "ended_at": delivery_end, "delivered": True,
                        "cause": "payee"},
            "claim": "delivery ended", "items": [],
        }),
        _protected_entry(transaction, "ruled", 2, AUTHORITY, protections, basis="payee_filed",
                         outcome=_outcome(effects, ["prepared"] * 3)),
        _protected_entry(transaction, "closed", 3, AUTHORITY, protections, reason="ruled",
                         basis="payee_filed", outcome=_outcome(effects, ["applied"] * 3)),
    ]
    return record, engine.snapshot(transaction)


def _setup_seller(output: Output, delivery_end: int = DELIVERY_END) -> None:
    record, snapshot = output
    assert_payee_filing_ruled(record, snapshot, case_ref=CASE, payee=PAYEE,
                              claimed_end=delivery_end, authority=AUTHORITY,
                              penalty=NON_DELIVERY_PENALTY, period_price=PRICE,
                              period_seconds=PERIOD_SECONDS, part=1, setup_part=0)


#: A minute into the first period, before the rate part has earned a period.
FIRST_PERIOD_END = T0 + 60


def test_a_penalty_above_every_holding_takes_the_setup_charge_and_the_period_held():
    output = setup_filing_output(RULED_AT)
    _setup_seller(output)
    setup, rate = output[1]["parts"]
    assert (int(setup["held"]), int(setup["reversed"])) == (0, SETUP), setup
    assert (int(rate["held"]), int(rate["reversed"])) == (0, 2 * PRICE), rate


def test_the_setup_charge_alone_held_is_what_the_penalty_takes():
    """Filed and ruled at once a minute into the first period: the rate part
    earned nothing, so the penalty takes the setup charge alone."""
    output = setup_filing_output(FIRST_PERIOD_END, delivery_end=FIRST_PERIOD_END)
    _setup_seller(output, delivery_end=FIRST_PERIOD_END)
    setup, rate = output[1]["parts"]
    assert (int(setup["reversed"]), int(rate["reversed"]), int(rate["held"])) == (SETUP, 0, 0)


def test_a_setup_charge_left_held_fails_naming_the_cap():
    record, snapshot = setup_filing_output(RULED_AT)
    message = _message(_setup_seller, (record, _altered(snapshot, "parts.0.held", str(SETUP))))
    assert ("the authority's penalty reversals over every held part: expected "
            f"{2 * SETUP + PRICE!r} (the Agreement's penalty of {NON_DELIVERY_PENALTY}, capped "
            f"at what the parts held after the stop's reversal), got {SETUP + PRICE!r}"
            ) in message, message


def test_a_setup_reversal_for_another_effect_fails_naming_it():
    record, snapshot = setup_filing_output(RULED_AT)
    altered = copy.deepcopy(snapshot)
    [reversal] = [item for item in altered["events"] if item["event"]["kind"] == "reverse"
                  and item["event"]["part"] == 0]
    reversal["event"]["payload"] = {**reversal["event"]["payload"], "effect_id": "elsewhere"}
    message = _message(_setup_seller, (record, altered))
    assert ("the authority's reversals of the setup part 0 for no effect but the penalty: "
            f"expected {{}}, got {{'elsewhere': [{SETUP!r}]}}") in message, message


def test_a_setup_part_the_filing_did_not_hold_fails_naming_it():
    record, snapshot = setup_filing_output(RULED_AT)
    message = _message(_setup_seller, (_altered(record, "0.parts.0.status", "not_held"), snapshot))
    assert (f"case {CASE}: the filing's protection of part 0: expected 'held', "
            "got 'not_held'") in message, message


# ===========================================================================
# A case over a rate part already paid out
# ===========================================================================

#: The payer's stop, a minute into the first period, which the buyer's filing claims.
PAYER_STOPPED_AT = T0 + 60


def paid_out_output() -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """The buyer's stop, then its hold run out and the part paid out; the
    buyer's filing, which payments will not extend, dismissed with nothing
    held. The record, the snapshot before the filing, and the one after."""
    engine = Engine(funds=10 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=None)
    engine.now = PAYER_STOPPED_AT
    engine.stop(transaction, PAYER)
    engine.now = PAYER_STOPPED_AT + 8 * 86_400
    before = engine.snapshot(transaction)
    with pytest.raises(Exception, match="hold_not_extendable"):
        engine.submit(transaction, AUTHORITY, f"mediation:{CASE}:extend:0",
                      {"kind": "extend", "part": 0, "payload": {"case_ref": CASE}})
    protections = [{"part": 0, "status": "not_held", "reason": "paid_out"}]
    filed_at = engine.now
    record = [
        {**_protected_entry(transaction, "filed", 1, PAYER, protections, filing={
            "transaction": transaction, "agreement": {"agreement": "fixture"},
            "request": {"kind": "delivery_end", "ended_at": PAYER_STOPPED_AT, "delivered": True,
                        "cause": "payer"},
            "claim": "delivery ended", "items": [],
        }), "at": filed_at},
        {**_protected_entry(transaction, "closed", 2, AUTHORITY, protections, reason="dismissed",
                            dismissal_reason="nothing_held", outcome=[]), "at": filed_at},
    ]
    return record, before, engine.snapshot(transaction)


def _paid_out(record, before, snapshot) -> None:
    assert_paid_out_case_dismissed(record, before, snapshot, case_ref=CASE, payer=PAYER,
                                   claimed_end=PAYER_STOPPED_AT, authority=AUTHORITY)


def test_the_paid_out_assertion_holds_on_its_output():
    record, before, snapshot = paid_out_output()
    _paid_out(record, before, snapshot)
    assert (int(snapshot["parts"][0]["held"]), int(snapshot["parts"][0]["released"])) == (
        0, PRICE), snapshot["parts"][0]


def test_a_part_the_filing_held_fails_naming_its_protection():
    record, before, snapshot = paid_out_output()
    altered = _altered(record, "0.parts", [{"part": 0, "status": "held", "extension_ref": 3}])
    with pytest.raises(AssertionError) as failure:
        _paid_out(altered, before, snapshot)
    assert (f"case {CASE}: the filing's protection of part 0: expected ('not_held', 'paid_out'), "
            "got ('held', <absent>)") in str(failure.value)


def test_money_moved_by_the_filing_fails_naming_the_amounts():
    record, before, snapshot = paid_out_output()
    moved = _altered(_altered(snapshot, "parts.0.released", "0"), "parts.0.reversed", str(PRICE))
    with pytest.raises(AssertionError) as failure:
        _paid_out(record, before, moved)
    message = str(failure.value)
    assert (f"parts.0.reversed: expected '0' (the snapshot read before the filing), "
            f"got '{PRICE}'") in message, message


def test_a_ruling_of_the_dismissed_case_fails_naming_the_ruled_entries():
    record, before, snapshot = paid_out_output()
    ruled = {**record[1], "kind": "ruled", "sequence": 2, "basis": "operator"}
    with pytest.raises(AssertionError) as failure:
        _paid_out([record[0], ruled, {**record[1], "sequence": 3}], before, snapshot)
    assert f"case {CASE}: ruled entries: expected 0, got 1" in str(failure.value)


def test_the_paid_out_assertion_ignores_references_payloads_signatures_and_observed_at():
    record, before, snapshot = paid_out_output()
    renamed, after = _renamed((record, snapshot))
    _paid_out(renamed, before, after)


# ===========================================================================
# A buyer's case over its own stop, ruled by an operator or an adjudicator
# ===========================================================================

def payer_stopped_output(*, contested: bool, reverse_amount: int = PRICE,
                         ruled_end: int = DELIVERY_END,
                         ruler: dict[str, Any] = OPERATED) -> Output:
    """The payer's own stop at the delivery end, a minute into the second
    period, charging the period it falls in; the buyer's filing claiming that
    end; with ``contested``, the payee's answer; then ``ruler``'s delivery
    end at ``ruled_end`` and reverse of ``reverse_amount``, one period unless
    given, applied at once; the lift."""
    engine = Engine(funds=10 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=None)
    engine.now = DELIVERY_END
    engine.stop(transaction, PAYER)
    extension = _extend(engine, transaction)
    _send(engine, transaction, 1, {"kind": "reverse", "part": 0, "amount": str(reverse_amount)})
    _lift(engine, transaction, extension)
    effects = [{"kind": "end_delivery", "at": ruled_end},
               {"kind": "reverse", "part": 0, "amount": str(reverse_amount)}]
    answer = ([_entry(transaction, "appended", 2, PAYEE, DELIVERY_END, extension, items=[])]
              if contested else [])
    ruled = 2 + len(answer)
    record = [
        _filed(transaction, PAYER, "payer", extension), *answer,
        _entry(transaction, "ruled", ruled, AUTHORITY, DELIVERY_END, extension, **ruler,
               outcome=_outcome(effects, ["applied", "prepared"])),
        _entry(transaction, "closed", ruled + 1, AUTHORITY, DELIVERY_END, extension,
               reason="ruled", basis=ruler["basis"], outcome=_outcome(effects, ["applied"] * 2)),
    ]
    return record, engine.snapshot(transaction)


def _payer_stopped(output: Output, *, answers: list[str], reverse_amount: int | None = PRICE,
                   ruled_end: int | None = DELIVERY_END, basis: str = "operator",
                   adjudicator: str | None = None) -> None:
    record, snapshot = output
    assert_payer_stopped_case_ruled(record, snapshot, case_ref=CASE, payer=PAYER,
                                    claimed_end=DELIVERY_END, authority=AUTHORITY,
                                    answers=answers, basis=basis, adjudicator=adjudicator,
                                    ruled_end=ruled_end, reverse_amount=reverse_amount)


@pytest.mark.parametrize("contested", [False, True])
def test_the_payer_stopped_case_assertion_holds_on_its_output(contested):
    output = payer_stopped_output(contested=contested)
    _payer_stopped(output, answers=[PAYEE] if contested else [])
    part = output[1]["parts"][0]
    # The payer's stop charged two periods; the operator reversed one of them.
    assert (int(part["held"]), int(part["reversed"])) == (PRICE, PRICE), part


def test_the_payer_stopped_case_assertion_holds_on_an_adjudicators_ruling():
    _payer_stopped(payer_stopped_output(contested=True, ruler=ADJUDICATED), answers=[PAYEE],
                   basis="adjudicator", adjudicator=ADJUDICATOR["id"])


#: Each contested case's assertion with the output of a ruling by a given ruler.
_RULED_BY = {
    "contested": lambda ruler, **expected: _contested(contested_case_output(ruler), **expected),
    "payer-stopped": lambda ruler, **expected: _payer_stopped(
        payer_stopped_output(contested=True, ruler=ruler), answers=[PAYEE], **expected),
}
_ANOTHER = {"basis": "adjudicator", "adjudicator": {**ADJUDICATOR, "id": "another-adjudicator"}}


@pytest.mark.parametrize("ruled", _RULED_BY.values(), ids=_RULED_BY.keys())
@pytest.mark.parametrize(("ruler", "basis", "adjudicator", "difference"), [
    (OPERATED, "adjudicator", ADJUDICATOR["id"],
     "the ruled entry's basis: expected 'adjudicator', got 'operator'"),
    (ADJUDICATED, "operator", None,
     "the ruled entry's basis: expected 'operator', got 'adjudicator'"),
    (_ANOTHER, "adjudicator", ADJUDICATOR["id"],
     "the ruled entry's adjudicator: expected 'contested-payer-end', got 'another-adjudicator'"),
    (ADJUDICATED, "adjudicator", None,
     "the ruled entry's adjudicator: expected <absent>, got 'contested-payer-end'"),
], ids=["an operator's", "an adjudicator's", "another adjudicator's",
        "one the caller names none for"])
def test_a_ruling_by_another_than_the_caller_expects_fails_naming_both(
        ruled, ruler, basis, adjudicator, difference):
    with pytest.raises(AssertionError) as failure:
        ruled(ruler, basis=basis, adjudicator=adjudicator)
    assert f"case {CASE}: {difference}" in str(failure.value)


def test_a_ruled_end_and_reverse_amount_an_adjudicator_chose_are_not_compared():
    """An adjudicator's ruling of the payer-stopped part, its delivery end
    before the claimed one and its reverse of half a period, holds where the
    caller fixes neither; where it fixes them, each differing one fails naming
    both values."""
    output = payer_stopped_output(contested=True, reverse_amount=PRICE // 2,
                                  ruled_end=DELIVERY_END - 30)
    _payer_stopped(output, answers=[PAYEE], reverse_amount=None, ruled_end=None)
    message = _message(lambda value: _payer_stopped(value, answers=[PAYEE]), output)
    assert (f"case {CASE}: the reverse effect: expected "
            f"{ {'kind': 'reverse', 'part': 0, 'amount': str(PRICE)}!r}, got "
            f"{ {'kind': 'reverse', 'part': 0, 'amount': str(PRICE // 2)}!r}") in message, message
    assert f"expected {DELIVERY_END!r}, got {DELIVERY_END - 30!r}" in message, message


@pytest.mark.parametrize("reverse_amount", [PRICE, None])
def test_a_reverse_effect_with_another_field_fails_whether_or_not_its_amount_is_given(
        reverse_amount):
    """The reverse effect is exact: a field beyond its kind, part and amount
    fails, with the amount compared or the adjudicator's."""
    record, snapshot = payer_stopped_output(contested=False)
    for entry in record:
        for effect in entry.get("outcome") or []:
            if effect["effect"]["kind"] == "reverse":
                effect["effect"]["note"] = "extra"
    message = _message(lambda output: _payer_stopped(output, answers=[],
                                                     reverse_amount=reverse_amount),
                       (record, snapshot))
    label = ("the reverse effect" if reverse_amount is not None
             else "the reverse effect, its amount the adjudicator's")
    assert f"case {CASE}: {label}: expected " in message, message
    assert "'note': 'extra'" in message, message


def test_an_adjudicators_reverse_payments_did_not_take_whole_fails_naming_the_effects_amount():
    """With the amount the adjudicator's, the reversals are still held to the
    reverse effect's own amount."""
    record, snapshot = payer_stopped_output(contested=False)
    halved = _reversal_altered(snapshot, _effect_id(1), amount=str(PRICE // 2))
    message = _message(
        lambda output: _payer_stopped(output, answers=[], reverse_amount=None, ruled_end=None),
        (record, halved))
    assert (f"the authority's reversals of part 0 for case {CASE}'s reverse effect: expected "
            f"{PRICE} (the reverse effect's amount), got {PRICE // 2}") in message, message


def test_an_answer_from_a_seller_that_never_files_fails_naming_the_answers():
    message = _message(lambda output: _payer_stopped(output, answers=[]),
                       payer_stopped_output(contested=True))
    assert f"case {CASE}: the answers before the ruling: expected [], got [{PAYEE!r}]" in message


def test_a_part_stopped_by_the_authority_fails_naming_the_stop():
    record, snapshot = payer_stopped_output(contested=False)
    altered = _altered(snapshot, "parts.0.stop.cause", "authority")
    message = _message(lambda output: _payer_stopped(output, answers=[]), (record, altered))
    assert "parts.0.stop.cause: expected 'payer', got 'authority'" in message, message


def test_a_reverse_of_another_amount_fails_naming_the_effect_and_its_reversals():
    record, snapshot = payer_stopped_output(contested=False)
    halved = _reversal_altered(snapshot, _effect_id(1), amount=str(PRICE // 2))
    message = _message(lambda output: _payer_stopped(output, answers=[]), (record, halved))
    assert (f"the authority's reversals of part 0 for case {CASE}'s reverse effect: expected "
            f"{PRICE} (the reverse effect's amount), got {PRICE // 2}") in message, message


def test_a_stop_effect_in_the_ruling_fails_naming_the_effects():
    record, snapshot = payer_stopped_output(contested=False)
    stop = {"kind": "stop", "part": 0, "at": DELIVERY_END, "partialPeriod": "returned"}
    for entry in record[1:]:
        entry["outcome"].insert(1, {"id": _effect_id(9), "effect": stop, "state": "applied"})
    message = _message(lambda output: _payer_stopped(output, answers=[]), (record, snapshot))
    assert (f"case {CASE}: the closed entry's effects, by kind: expected ['end_delivery', "
            "'reverse'], got ['end_delivery', 'stop', 'reverse']") in message, message


def test_the_payer_stopped_case_assertion_ignores_references_payloads_signatures_and_observed_at():
    _payer_stopped(_renamed(payer_stopped_output(contested=True)), answers=[PAYEE])


# ===========================================================================
# A contested case's evidence classes
# ===========================================================================

#: The Agreement's buyer, whose watchdog kept the observation; a development fixture.
BUYER = {"scheme": "ed25519", "identifier": "U" * 42 + "A"}
#: The first failed probe, which the buyer's filing claims as the end.
FIRST_FAILED_PROBE = T0 + 60
#: The instant the storefront recorded the deal available.
AVAILABLE_AT = T0


def _kept(evidence_id: str, kind: str, classification: str, body: dict[str, Any]) -> EvidenceItem:
    return EvidenceItem(evidence_id=evidence_id, kind=kind, classification=classification,
                        recorded_at=FIRST_FAILED_PROBE,
                        body=base64.b64encode(canonical_json(body)))


#: The buyer's watchdog's observation, as it keeps it.
OBSERVATION = _kept("watchdog-stop:fixture", "watchdog_probe_failures", "buyer_observation", {
    "kind": "watchdog_stop", "decided_at": FIRST_FAILED_PROBE + 60,
    "probes": [{"at": FIRST_FAILED_PROBE, "detail": "access did not answer"},
               {"at": FIRST_FAILED_PROBE + 60, "detail": "access did not answer"}],
})


def _stop_snapshot() -> Any:
    """The payments engine's signed snapshot of the buyer's stop, a minute after
    its first failed probe."""
    engine = Engine(funds=10 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=None)
    engine.now = FIRST_FAILED_PROBE + 60
    engine.stop(transaction, PAYER)
    return engine.authority.snapshot(transaction)


#: The signed snapshot the buyer files beside its observation.
STOP_SNAPSHOT = _stop_snapshot()


def _contest(available_at: int | None = AVAILABLE_AT, *, case_ref: str = CASE,
             classification: str = "seller_assertion") -> EvidenceItem:
    return _kept(f"respondent-contest:{case_ref}", "respondent_contest", classification, {
        "case": {"case_ref": case_ref}, "available_at": available_at, "ends": [],
        "position": "The requested end facts do not match durable available/end records.",
    })


def _filed_items(observation: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """What the buyer files: ``observation``'s envelope, its watchdog's unless
    given, and its stop's signed snapshot's."""
    return [observation or kept_evidence(OBSERVATION, BUYER),
            snapshot_evidence(STOP_SNAPSHOT)]


def _mapping(producer: str = AUTHORITY) -> dict[str, Any]:
    """The envelope the authority adds to a filing, from its first published
    trace, as ``producer``'s."""
    entry = vectors()["ruling_traces"][0]["records"][0]["entry"]
    (envelope,) = entry["filing"]["items"]
    return {**envelope, "producer": producer}


def contested_evidence_record(*, contest: EvidenceItem | None = None,
                              filed_items: list[dict[str, Any]] | None = None,
                              mappings: list[dict[str, Any]] | None = None,
                              contest_producer: dict[str, str] = SELLER,
                              ) -> list[dict[str, Any]]:
    """The buyer's filing carrying its watchdog's observation and its stop's
    signed snapshot, or ``filed_items``, and the authority's mapping of it, or
    ``mappings``, then the storefront's answer appending
    its contest beside the response it kept of an earlier exchange, as the
    mediation double records them."""
    transaction = "ab" * 32
    filed = _filed(transaction, PAYER, "payer", 3)
    filed["filing"]["request"]["ended_at"] = FIRST_FAILED_PROBE
    filed["filing"]["items"] = [
        *(filed_items if filed_items is not None else _filed_items()),
        *(mappings if mappings is not None else [_mapping()])]
    kept = _kept("lifecycle-response:fixture", "lifecycle_response", "seller_assertion", {})
    answer = _entry(transaction, "appended", 2, PAYEE, FIRST_FAILED_PROBE, 3, items=[
        kept_evidence(kept, SELLER),
        kept_evidence(contest or _contest(), contest_producer),
    ])
    RecordEntry.model_validate(filed)
    return [filed, answer]


def _evidence(record: list[dict[str, Any]]) -> None:
    assert_contested_evidence(record, case_ref=CASE, payee=PAYEE, buyer=BUYER, seller=SELLER,
                              observation=OBSERVATION.model_dump(mode="json"),
                              stop_snapshot=signed_snapshot_json(STOP_SNAPSHOT),
                              delivered_at=AVAILABLE_AT, authority=AUTHORITY)


def test_the_evidence_assertion_holds_on_its_record():
    _evidence(contested_evidence_record())


def test_the_authoritys_mapping_is_told_from_the_filers_items_wherever_it_stands():
    _evidence(contested_evidence_record(filed_items=[_mapping(), *_filed_items()], mappings=[]))


@pytest.mark.parametrize(("mappings", "producers"), [
    ([], []), ([_mapping(), _mapping()], [AUTHORITY, AUTHORITY]), ([_mapping(PAYER)], [PAYER]),
], ids=["none", "two", "the filer's"])
def test_a_filing_without_the_authoritys_one_mapping_fails_naming_the_producers(
        mappings, producers):
    message = _message(_evidence, contested_evidence_record(mappings=mappings))
    assert (f"case {CASE}: the producers of the authority's mapping of the filing: expected "
            f"{[AUTHORITY]!r}, got {producers!r}") in message, message


def test_mapping_bytes_failing_their_hash_fail_naming_it():
    message = _message(_evidence, contested_evidence_record(
        mappings=[{**_mapping(), "sha256": "0" * 64}]))
    assert (f"case {CASE}: the mapping's bytes hash to its sha256: expected True, got False"
            in message), message


def test_a_filing_without_the_observation_fails_naming_its_items():
    message = _message(_evidence, contested_evidence_record(filed_items=[]))
    assert f"case {CASE}: the filing's evidence items: expected 2, got 0" in message, message


def test_another_item_filed_fails_naming_the_observation_it_differs_from():
    other = OBSERVATION.model_copy(update={"evidence_id": "watchdog-stop:another"})
    message = _message(_evidence, contested_evidence_record(
        filed_items=_filed_items(kept_evidence(other, BUYER))))
    assert f"case {CASE}: the filed item: expected" in message, message
    assert "(the observation the buyer's watchdog kept)" in message, message


def test_bytes_failing_their_hash_fail_naming_it():
    envelope = {**kept_evidence(OBSERVATION, BUYER), "sha256": "0" * 64}
    message = _message(_evidence, contested_evidence_record(filed_items=_filed_items(envelope)))
    assert (f"case {CASE}: the filed item's bytes hash to its sha256: expected True, got False"
            in message), message


def test_an_observation_the_seller_produced_fails_naming_the_producer():
    message = _message(_evidence, contested_evidence_record(
        filed_items=_filed_items(kept_evidence(OBSERVATION, SELLER))))
    assert (f"case {CASE}: the filed item's producer: expected 'ed25519:{BUYER['identifier']}'"
            in message), message


def test_a_filing_without_the_stops_snapshot_fails_naming_its_items():
    message = _message(_evidence, contested_evidence_record(filed_items=_filed_items()[:1]))
    assert f"case {CASE}: the filing's evidence items: expected 2, got 1" in message, message


def _altered_snapshot(field: str, value: Any) -> dict[str, Any]:
    """The filed snapshot's envelope over a signed object altered at ``field``,
    its bytes and their hash agreeing."""
    altered = SignedTransactionSnapshot.model_validate(
        _altered(signed_snapshot_json(STOP_SNAPSHOT), field, value))
    return snapshot_evidence(altered)


@pytest.mark.parametrize(("field", "value", "difference"), [
    ("snapshot.parts.0.held", "1", "the filed snapshot: expected"),
    ("snapshot.observedAt", T0,
     f"the filed snapshot's instant: expected {FIRST_FAILED_PROBE + 60}"),
    ("snapshot.issuer.identifier", SELLER["identifier"],
     f"the filed snapshot's producer: expected 'ed25519:{SIGNER.identity.identifier}'"),
])
def test_an_altered_snapshot_fails_naming_what_differs(field, value, difference):
    message = _message(_evidence, contested_evidence_record(
        filed_items=[_filed_items()[0], _altered_snapshot(field, value)]))
    assert f"case {CASE}: {difference}" in message, message


def test_snapshot_bytes_failing_their_hash_fail_naming_it():
    observation, snapshot = _filed_items()
    message = _message(_evidence, contested_evidence_record(
        filed_items=[observation, {**snapshot, "sha256": "0" * 64}]))
    assert (f"case {CASE}: the filed snapshot's bytes hash to its sha256: expected True, got "
            "False") in message, message


def test_a_contest_with_no_available_record_fails_naming_it():
    message = _message(_evidence, contested_evidence_record(contest=_contest(None)))
    assert (f"case {CASE}: the contest's available_at: expected {AVAILABLE_AT!r} (the instant "
            "the deal became available), got None") in message, message


def test_a_record_with_no_contest_fails_naming_the_payees_contests():
    record = contested_evidence_record()
    record[1]["items"] = record[1]["items"][:1]
    message = _message(_evidence, record)
    assert f"case {CASE}: the payee's contests before any ruling: expected 1, got 0" in message


@pytest.mark.parametrize(("field", "value"), [
    ("kind", "end_delivery_observation"), ("classification", "seller_assertion"),
])
def test_a_filed_item_of_another_kind_or_class_fails_naming_it(field, value):
    altered = OBSERVATION.model_copy(update={field: value})
    message = _message(_evidence, contested_evidence_record(
        filed_items=_filed_items(kept_evidence(altered, BUYER))))
    assert (f"case {CASE}: the filed item's {field}: expected "
            f"{getattr(OBSERVATION, field)!r}, got {value!r}") in message, message


def test_a_contest_the_buyer_produced_fails_naming_the_producer():
    message = _message(_evidence, contested_evidence_record(contest_producer=BUYER))
    assert (f"case {CASE}: the contest's producer: expected 'ed25519:{SELLER['identifier']}'"
            in message), message


def test_a_contest_of_another_class_fails_naming_it():
    message = _message(_evidence, contested_evidence_record(
        contest=_contest(classification="buyer_observation")))
    assert (f"case {CASE}: the contest's classification: expected 'seller_assertion', got "
            "'buyer_observation'") in message, message


def test_a_contest_naming_another_case_fails_naming_it():
    message = _message(_evidence, contested_evidence_record(contest=_contest(case_ref="other")))
    assert (f"case {CASE}: the case the contest's body names: expected {CASE!r}, got 'other'"
            in message), message


def test_a_contest_stating_another_availability_fails_naming_both_instants():
    later = AVAILABLE_AT + 1
    message = _message(_evidence, contested_evidence_record(contest=_contest(later)))
    assert (f"case {CASE}: the contest's available_at: expected {AVAILABLE_AT!r} (the instant "
            f"the deal became available), got {later!r}") in message, message


def test_an_envelope_of_another_kind_fails_naming_it():
    envelope = {**kept_evidence(OBSERVATION, BUYER), "kind": "another.evidence.v1"}
    message = _message(_evidence, contested_evidence_record(filed_items=_filed_items(envelope)))
    assert (f"case {CASE}: the filed envelopes' kinds: expected ['arkhai.market-evidence.v1', "
            "'arkhai.payments.signed-snapshot.v1'], got ['another.evidence.v1', "
            "'arkhai.payments.signed-snapshot.v1']") in message, message


def test_the_contests_available_instant_is_read_from_the_record():
    """A wall-time run reads the storefront's available instant from its one
    contest, as the assertion compares it."""
    later = AVAILABLE_AT + 7
    record = contested_evidence_record(contest=_contest(later))
    assert contested_available_at(record, case_ref=CASE, payee=PAYEE) == later


def test_no_available_instant_is_read_without_one_contest_stating_it():
    """No contest, a contest stating none, the answers of another account
    than the payee's, or a case the record holds no entry of gives none."""
    none_stated = contested_evidence_record(contest=_contest(None))
    uncontested = contested_evidence_record()
    uncontested[1]["items"] = uncontested[1]["items"][:1]
    other_case = contested_evidence_record(contest=_contest(case_ref="other"))
    for record in (none_stated, uncontested):
        assert contested_available_at(record, case_ref=CASE, payee=PAYEE) is None
    assert contested_available_at(contested_evidence_record(), case_ref=CASE,
                                  payee=PAYER) is None
    assert contested_available_at(other_case, case_ref="other", payee=PAYEE) is None


def test_a_contest_stating_no_available_instant_is_counted():
    """A wall-time run polls until the record holds the payee's contest,
    whatever it states, so a contest stating no available instant is counted
    and fails on the field rather than the poll's bound; no contest, or
    another account's answers, counts none."""
    uncontested = contested_evidence_record()
    uncontested[1]["items"] = uncontested[1]["items"][:1]
    assert contest_count(contested_evidence_record(contest=_contest(None)), case_ref=CASE,
                         payee=PAYEE) == 1
    assert contest_count(contested_evidence_record(), case_ref=CASE, payee=PAYEE) == 1
    assert contest_count(uncontested, case_ref=CASE, payee=PAYEE) == 0
    assert contest_count(contested_evidence_record(), case_ref=CASE, payee=PAYER) == 0


# ===========================================================================
# A payee's revision of an earlier delivery_end case
# ===========================================================================

#: The revision, filed after the earlier case closed.
REVISION = "case-unit-2"
#: The earlier case's claimed end: a minute into the third period.
EARLIER_END = T0 + 2 * PERIOD_SECONDS + 60
#: The earlier case's ruling, applied a period later, past the third period's end.
EARLIER_RULED_AT = EARLIER_END + PERIOD_SECONDS
#: The revision's claimed end: a minute into the second period.
REVISED_END = T0 + PERIOD_SECONDS + 60
#: The buyer's surrender, two minutes into the second period, after the revised end.
SURRENDER_END = T0 + PERIOD_SECONDS + 120


def _case_send(engine: Engine, transaction: str, case: str, key: int | str,
               event: dict[str, Any], effect: int) -> None:
    """One payment event from the authority's account for ``case``'s first
    ruling's ``effect``, keyed beneath it, carrying the payload the double sends."""
    engine.submit(transaction, AUTHORITY, f"mediation:{case}:1:effect:{key}",
                  {**event, "payload": {"case_ref": case, "effect_id": f"{case}:1:{effect}"}})


def _case_extend(engine: Engine, transaction: str, case: str) -> int:
    stored = engine.submit(transaction, AUTHORITY, f"{case}:0",
                           {"kind": "extend", "part": 0, "payload": {"case_ref": case}})
    return int(stored["sequence"])


def _case_lift(engine: Engine, transaction: str, case: str, extension: int) -> None:
    engine.submit(transaction, AUTHORITY, f"mediation:{case}:lift:0",
                  {"kind": "lift", "part": 0, "ref": extension, "payload": {"case_ref": case}})


def _case_entries_of(transaction: str, case: str, first: int, filer: str, filed_at: int,
                     ruled_at: int, extension: int, basis: str, claim: dict[str, Any],
                     effects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A case's filed, ruled and closed entries from sequence ``first``, its
    effects numbered as the double numbers a case's first ruling's."""
    ids = [f"{case}:1:end", *(f"{case}:1:{number}" for number in range(1, len(effects)))]
    def outcome(states: list[str]) -> list[dict[str, Any]]:
        return [{"id": effect_id, "effect": effect, "state": state}
                for effect_id, effect, state in zip(ids, effects, states)]
    filed = _filed(transaction, filer, claim["cause"], extension)
    filed["filing"]["request"] = dict(claim)
    entries = [
        {**filed, "sequence": first, "at": filed_at},
        _entry(transaction, "ruled", first + 1, AUTHORITY, ruled_at, extension, basis=basis,
               outcome=outcome(["prepared"] * len(effects))),
        _entry(transaction, "closed", first + 2, AUTHORITY, ruled_at, extension,
               reason="ruled", basis=basis, outcome=outcome(["applied"] * len(effects))),
    ]
    for entry in entries:
        entry["case_ref"] = case
        RecordEntry.model_validate(entry)
    return entries


def _revise(engine: Engine, transaction: str, *, owed_penalty: int, netted: bool = True,
            penalty_netted: bool = False) -> tuple[int, list[dict[str, Any]]]:
    """The payee's revision at the revised end, ruled at once: its stop, answered
    with the stop the part already holds, then the reversal of what that stop
    settled, less the earlier ruling's reversals but its penalty's, less what a
    stop at the revised end keeps, as far as the part holds it; ``owed_penalty``
    where no earlier ruling took one; the lift. Without ``netted`` the reversal
    counts the earlier stop's reversal again; with ``penalty_netted`` it counts
    the earlier penalty as a refund. The extension and the ruling's effects."""
    extension = _case_extend(engine, transaction, REVISION)
    _case_send(engine, transaction, REVISION, 1,
               {"kind": "stop", "part": 0, "partialPeriod": "returned"}, effect=1)
    part = engine.snapshot(transaction)["parts"][0]
    events = engine.snapshot(transaction)["events"]
    returned = sum(int(item["event"]["amount"]) for item in events
                   if item["event"]["kind"] == "reverse"
                   and (penalty_netted or ":part:" not in item["requestId"]))
    owed = int(part["stop"]["settled"]["gross"]) - (returned if netted else 0) - PRICE
    reversal = max(0, min(int(part["held"]), owed))
    if reversal:
        _case_send(engine, transaction, REVISION, "1:reverse",
                   {"kind": "reverse", "part": 0, "amount": str(reversal)}, effect=1)
    effects = [{"kind": "end_delivery", "at": REVISED_END},
               {"kind": "stop", "part": 0, "at": REVISED_END, "partialPeriod": "returned"}]
    if owed_penalty:
        held = int(engine.snapshot(transaction)["parts"][0]["held"])
        if held:
            _case_send(engine, transaction, REVISION, "2:part:0",
                       {"kind": "reverse", "part": 0, "amount": str(min(owed_penalty, held))},
                       effect=2)
        effects.append({"kind": "penalty", "amount": str(owed_penalty)})
    _case_lift(engine, transaction, REVISION, extension)
    return extension, effects


def revision_after_payee_ruling_output(penalty: int, *, second_penalty: bool = False,
                                       netted: bool = True, penalty_netted: bool = False,
                                       at_once: bool = False) -> Output:
    """The seller's filing at the earlier end, its mechanical ruling applied a
    period later — a stop now, the reversal of the period earned since the end,
    the penalty — or, with ``at_once``, at the end, as a hosted authority rules,
    its stop then reversing nothing; then the seller's revision at the revised
    end, a period earlier, ruled with no penalty, or with ``second_penalty`` a
    second one."""
    engine = Engine(funds=40 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=None)
    engine.authority.reserve(transaction, TERM_END)
    engine.now = EARLIER_END
    extension = _case_extend(engine, transaction, CASE)
    ruled_at = EARLIER_END if at_once else EARLIER_RULED_AT
    engine.now = ruled_at
    if at_once:
        _case_send(engine, transaction, CASE, 1, {"kind": "stop", "part": 0, "at": EARLIER_END,
                                                  "partialPeriod": "returned"}, effect=1)
    else:
        _case_send(engine, transaction, CASE, 1,
                   {"kind": "stop", "part": 0, "partialPeriod": "returned"}, effect=1)
        _case_send(engine, transaction, CASE, "1:reverse",
                   {"kind": "reverse", "part": 0, "amount": str(PRICE)}, effect=1)
    effects = [{"kind": "end_delivery", "at": EARLIER_END},
               {"kind": "stop", "part": 0, "at": EARLIER_END, "partialPeriod": "returned"}]
    if penalty:
        held = int(engine.snapshot(transaction)["parts"][0]["held"])
        _case_send(engine, transaction, CASE, "2:part:0",
                   {"kind": "reverse", "part": 0, "amount": str(min(penalty, held))}, effect=2)
        effects.append({"kind": "penalty", "amount": str(penalty)})
    _case_lift(engine, transaction, CASE, extension)
    claim = {"kind": "delivery_end", "ended_at": EARLIER_END, "delivered": True, "cause": "payee"}
    record = _case_entries_of(transaction, CASE, 1, PAYEE, EARLIER_END, ruled_at,
                              extension, "payee_filed", claim, effects)
    revision, revised = _revise(engine, transaction,
                                owed_penalty=penalty if second_penalty else 0,
                                netted=netted, penalty_netted=penalty_netted)
    record += _case_entries_of(transaction, REVISION, 4, PAYEE, ruled_at, ruled_at, revision,
                               "payee_filed", {**claim, "ended_at": REVISED_END}, revised)
    return record, engine.snapshot(transaction)


def revision_after_payee_signed_ruling_output(penalty: int, *, first_penalty: bool = True
                                              ) -> Output:
    """The buyer's surrender, its own stop landing at once, charging the second
    period, and its claim carrying the seller's concurrence ruled as the
    authority rules a payee-signed claim — a delivery end and a stop at the
    surrender under the payer's treatment, answered with the payer's stop, no
    reversal — then the seller's revision at the revised end, a minute earlier,
    ruled with the Agreement's penalty, the first on the Agreement."""
    engine = Engine(funds=10 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=None)
    engine.now = SURRENDER_END
    extension = _case_extend(engine, transaction, CASE)
    engine.stop(transaction, PAYER)
    _case_send(engine, transaction, CASE, 1, {"kind": "stop", "part": 0, "at": SURRENDER_END,
                                              "partialPeriod": "charged"}, effect=1)
    _case_lift(engine, transaction, CASE, extension)
    claim = {"kind": "delivery_end", "ended_at": SURRENDER_END, "delivered": True,
             "cause": "payer"}
    effects = [{"kind": "end_delivery", "at": SURRENDER_END},
               {"kind": "stop", "part": 0, "at": SURRENDER_END, "partialPeriod": "charged"}]
    record = _case_entries_of(transaction, CASE, 1, PAYER, SURRENDER_END, SURRENDER_END,
                              extension, "payee_signed", claim, effects)
    record[0]["filing"]["concurrence"] = {
        "agreement": AGREEMENT, "claim": dict(claim), "signer": SELLER,
        "proof": {"scheme": "ed25519", "value": "P" * 85 + "A"},
    }
    revision, revised = _revise(engine, transaction,
                                owed_penalty=penalty if first_penalty else 0)
    record += _case_entries_of(transaction, REVISION, 4, PAYEE, SURRENDER_END, SURRENDER_END,
                               revision, "payee_filed",
                               {**claim, "ended_at": REVISED_END, "cause": "payee"}, revised)
    return record, engine.snapshot(transaction)


def _revision(output: Output, penalty: int) -> None:
    record, snapshot = output
    assert_payee_revision_ruled(record, snapshot, case_ref=REVISION, earlier_case_ref=CASE,
                                payee=PAYEE, claimed_end=REVISED_END, authority=AUTHORITY,
                                penalty=penalty, period_price=PRICE,
                                period_seconds=PERIOD_SECONDS)


def _revision_reversals(snapshot: dict[str, Any]) -> list[int]:
    return [int(item["event"]["amount"]) for item in snapshot["events"]
            if item["event"]["kind"] == "reverse"
            and item["event"]["payload"]["case_ref"] == REVISION]


@pytest.mark.parametrize("penalty", [0, PRICE // 2], ids=["no penalty", "penalty below holdings"])
def test_the_revision_assertion_holds_after_a_payee_ruling(penalty):
    output = revision_after_payee_ruling_output(penalty)
    _revision(output, penalty)
    # Three periods settled, the third reversed by the earlier stop: the revision
    # returns the second, earned between the two ends, and keeps the first.
    assert _revision_reversals(output[1]) == [PRICE]


def test_the_revision_assertion_holds_after_a_payee_ruling_applied_at_once():
    output = revision_after_payee_ruling_output(PRICE // 2, at_once=True)
    _revision(output, PRICE // 2)
    # The earlier stop at its end settled two periods and reversed nothing: the
    # revision returns the second.
    assert _revision_reversals(output[1]) == [PRICE]


def test_the_revision_assertion_holds_after_a_payee_signed_ruling_taking_the_first_penalty():
    output = revision_after_payee_signed_ruling_output(PENALTIES[0])
    _revision(output, PENALTIES[0])
    # The payer's stop charged two periods: the revision returns the second and its
    # penalty, the first on the Agreement, takes the first.
    assert _revision_reversals(output[1]) == [PRICE, PRICE]


def test_a_revision_counting_the_earlier_stops_reversal_again_fails_naming_the_relation():
    message = _message(lambda output: _revision(output, 0),
                       revision_after_payee_ruling_output(0, netted=False))
    assert (f"the authority's reversals of part 0 for case {REVISION}'s stop: expected {PRICE}"
            in message and f"got {2 * PRICE}" in message), message


def test_a_revision_counting_the_earlier_penalty_as_a_refund_fails_naming_the_relation():
    penalty = PRICE // 2
    message = _message(lambda output: _revision(output, penalty),
                       revision_after_payee_ruling_output(penalty, penalty_netted=True))
    assert (f"the authority's reversals of part 0 for case {REVISION}'s stop: expected {PRICE}"
            in message and f"got {PRICE - penalty}" in message), message


def test_a_second_penalty_fails_naming_the_effects():
    penalty = PRICE // 2
    message = _message(lambda output: _revision(output, penalty),
                       revision_after_payee_ruling_output(penalty, second_penalty=True))
    assert (f"case {REVISION}: the closed entry's effects, by kind: expected ['end_delivery', "
            "'stop'], got ['end_delivery', 'stop', 'penalty']") in message, message


def test_a_revision_without_the_first_penalty_fails_naming_the_effects():
    message = _message(lambda output: _revision(output, PENALTIES[0]),
                       revision_after_payee_signed_ruling_output(PENALTIES[0],
                                                                 first_penalty=False))
    assert (f"case {REVISION}: the closed entry's effects, by kind: expected ['end_delivery', "
            "'stop', 'penalty'], got ['end_delivery', 'stop']") in message, message


def test_a_revision_ending_after_the_earlier_claim_fails_naming_it():
    record, snapshot = revision_after_payee_ruling_output(0)
    record = _altered(record, "0.filing.request.ended_at", REVISED_END - 1)
    message = _message(lambda output: _revision(output, 0), (record, snapshot))
    assert (f"case {REVISION}: the filed claim's end no later than case {CASE}'s: expected True "
            f"(case {CASE}'s claimed end {REVISED_END - 1}), got False") in message, message


def test_a_revision_filed_before_the_earlier_case_closed_fails_naming_it():
    record, snapshot = revision_after_payee_ruling_output(0)
    record = _altered(record, "3.sequence", 2)
    message = _message(lambda output: _revision(output, 0), (record, snapshot))
    assert (f"case {CASE} closed before case {REVISION} was filed: expected True, got False"
            in message), message


@pytest.mark.parametrize(("path", "value"), [
    ("3.filing.request.cause", "payer"), ("3.filing.request.revises", CASE),
], ids=["the payer's claim", "naming the earlier case"])
def test_a_revision_claim_other_than_the_payees_plain_claim_fails_naming_it(path, value):
    record, snapshot = revision_after_payee_ruling_output(0)
    message = _message(lambda output: _revision(output, 0),
                       (_altered(record, path, value), snapshot))
    assert f"case {REVISION}: the filed claim: expected" in message, message


def test_the_revision_assertion_ignores_references_payloads_signatures_and_observed_at():
    """A revision's events are told apart by the case their payload names, which
    the renaming keeps beside the effect ids."""
    keep = ("case_ref",)
    _revision(_renamed(revision_after_payee_ruling_output(PRICE // 2), keep), PRICE // 2)
    _revision(_renamed(revision_after_payee_signed_ruling_output(PENALTIES[0]), keep),
              PENALTIES[0])


def _revision_snapshot_altered(output: Output, change) -> Output:
    record, snapshot = output
    snapshot = copy.deepcopy(snapshot)
    change(snapshot)
    return record, snapshot


def _own_stop(snapshot: dict[str, Any]) -> None:
    """A stop event of the revision's own, as though payments took a second stop."""
    stop = next(item for item in snapshot["events"] if item["event"]["kind"] == "stop")
    snapshot["events"].append({**copy.deepcopy(stop), "sequence": 999, "event": {
        **stop["event"], "payload": {"case_ref": REVISION, "effect_id": f"{REVISION}:1:1"}}})


def _unlifted(snapshot: dict[str, Any]) -> None:
    snapshot["events"] = [item for item in snapshot["events"]
                          if not (item["event"]["kind"] == "lift"
                                  and item["event"]["payload"]["case_ref"] == REVISION)]


@pytest.mark.parametrize(("change", "expected"), [
    (_own_stop, f"the authority's stop events on part 0 for case {REVISION}: expected []"),
    (_unlifted, f"the authority's lift events on part 0 for case {REVISION}: expected ["),
], ids=["a stop of its own", "its extension left open"])
def test_a_revision_moving_payments_otherwise_fails_naming_it(change, expected):
    message = _message(lambda output: _revision(output, 0),
                       _revision_snapshot_altered(revision_after_payee_ruling_output(0), change))
    assert expected in message, message


def test_a_revision_ruled_on_another_basis_fails_naming_both_values():
    record, snapshot = revision_after_payee_ruling_output(0)
    record = _altered(record, "4.basis", "operator")
    message = _message(lambda output: _revision(output, 0), (record, snapshot))
    assert (f"case {REVISION}: the ruled entry's basis: expected 'payee_filed', got 'operator'"
            in message), message


def test_a_revision_ruled_off_its_claimed_end_fails_naming_the_ruled_end():
    record, snapshot = revision_after_payee_ruling_output(0)
    for index in (4, 5):
        record = _altered(record, f"{index}.outcome.0.effect.at", REVISED_END + 1)
    message = _message(lambda output: _revision(output, 0), (record, snapshot))
    assert (f"case {REVISION}: the ruling's delivery end: expected {REVISED_END}, got "
            f"{REVISED_END + 1}") in message, message
