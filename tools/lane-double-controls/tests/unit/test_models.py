"""The control models refuse what the control semantics refuse, before anything is installed."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from lane_double_controls.models import (
    AccountProgram,
    AccountView,
    ControlError,
    FilingAnswer,
    Funding,
    Reservation,
    Reserved,
    Rule,
    Ruling,
    TimeView,
)

_REVERSE = {"kind": "reverse", "part": 0, "amount": "500"}
# A public test key, never for a public network.
_ADJUDICATOR = {"id": "contested-payer-end", "key": "ed25519:" + "A" * 43}


def _rule(**fields: Any) -> Rule:
    return Rule.model_validate({"rule_id": "r1", **fields})


def test_a_rule_without_match_is_refused() -> None:
    with pytest.raises(ValidationError, match="match"):
        _rule(unavailable=True)


def test_an_empty_match_is_a_stated_scope() -> None:
    rule = _rule(match={}, refusal={"status": 409, "code": "insufficient_funds"})

    assert rule.match == {}


def test_an_unavailable_rule_with_a_non_empty_match_is_refused() -> None:
    with pytest.raises(ValidationError, match="match is {}"):
        _rule(match={"route": "events"}, unavailable=True)


def test_an_unavailable_rule_covering_every_route_is_accepted() -> None:
    assert _rule(match={}, unavailable=True).actions() == ["unavailable"]


@pytest.mark.parametrize("actions", [
    {},
    {"unavailable": True, "drop_response_after_commit": True},
    {"refusal": {"status": 409, "code": "x"}, "ruling": {
        "basis": "operator", "delivery_end": False, "effects": [], "close": True}},
])
def test_a_rule_takes_exactly_one_action(actions: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="exactly one action"):
        _rule(match={}, **actions)


def test_only_a_ruling_pauses_before_its_effects() -> None:
    with pytest.raises(ValidationError, match="pause"):
        _rule(match={}, drop_response_after_commit=True, pause_before_effects=True)


@pytest.mark.parametrize("rule_id", ["", "a/b", "x" * 129, "has space"])
def test_a_rule_id_fits_in_a_path_segment(rule_id: str) -> None:
    with pytest.raises(ValidationError):
        Rule.model_validate({"rule_id": rule_id, "match": {}, "unavailable": True})


def test_a_refusal_is_an_error_status() -> None:
    with pytest.raises(ValidationError):
        _rule(match={}, refusal={"status": 200, "code": "ok"})


def test_an_unknown_field_is_refused() -> None:
    with pytest.raises(ValidationError):
        _rule(match={}, unavailable=True, delay_seconds=3)


def test_an_empty_effect_list_is_a_ruling_that_moves_no_money() -> None:
    ruling = Ruling(basis="operator", delivery_end=True, effects=[], close=True)

    assert ruling.effects == []


def test_a_contract_effect_is_accepted() -> None:
    ruling = Ruling(basis="payee_filed", delivery_end=True, effects=[_REVERSE], close=True)

    assert ruling.effects == [_REVERSE]


@pytest.mark.parametrize("effect", [
    {"kind": "reverse", "part": 0},
    {"kind": "reverse", "part": 64, "amount": "1"},
    {"kind": "refund", "part": 0, "amount": "1"},
    {"kind": "reverse", "part": 0, "amount": "1", "extra": True},
])
def test_a_malformed_effect_is_refused(effect: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="not a contract Effect"):
        Ruling(basis="operator", delivery_end=False, effects=[effect], close=False)


def test_a_delivery_end_is_stated_only_by_the_flag() -> None:
    with pytest.raises(ValidationError, match="delivery_end"):
        Ruling(basis="operator", delivery_end=False,
               effects=[{"kind": "end_delivery", "at": 1_800_000_000}], close=True)


def test_a_ruling_may_state_its_delivery_ends_instant() -> None:
    ruling = Ruling(basis="payee_filed", delivery_end=True, effects=[], close=True,
                    delivery_end_at=1_800_000_010)

    assert ruling.delivery_end_at == 1_800_000_010


def test_a_delivery_ends_instant_without_a_delivery_end_is_refused() -> None:
    with pytest.raises(ValidationError, match="only with delivery_end"):
        Ruling(basis="operator", delivery_end=False, effects=[], close=True,
               delivery_end_at=1_800_000_010)


@pytest.mark.parametrize("instant", ["1800000010", 1_800_000_010.0, True])
def test_a_delivery_ends_instant_is_unix_seconds(instant: Any) -> None:
    with pytest.raises(ValidationError):
        Ruling(basis="payee_filed", delivery_end=True, effects=[], close=True,
               delivery_end_at=instant)


def test_a_basis_outside_the_contract_is_refused() -> None:
    with pytest.raises(ValidationError, match="not a contract RulingBasis"):
        Ruling.model_validate({"basis": "mechanical", "delivery_end": True, "effects": [],
                               "close": True})


def test_an_adjudicators_ruling_states_its_id_and_key() -> None:
    ruling = Ruling(basis="adjudicator", delivery_end=True, effects=[_REVERSE], close=True,
                    adjudicator=_ADJUDICATOR)

    assert ruling.adjudicator == _ADJUDICATOR


@pytest.mark.parametrize(("basis", "stated"), [
    ("adjudicator", {}),
    ("operator", {"adjudicator": _ADJUDICATOR}),
    ("payee_filed", {"adjudicator": _ADJUDICATOR}),
    ("payee_signed", {"adjudicator": _ADJUDICATOR}),
])
def test_a_ruling_whose_basis_and_adjudicator_disagree_is_refused(
    basis: str, stated: dict[str, Any],
) -> None:
    with pytest.raises(ValidationError, match="with basis adjudicator, and with no other"):
        Ruling.model_validate({"basis": basis, "delivery_end": True, "effects": [],
                               "close": True, **stated})


@pytest.mark.parametrize("adjudicator", [
    {"id": _ADJUDICATOR["id"]},
    {"key": _ADJUDICATOR["key"]},
    {"id": "Contested Payer End", "key": _ADJUDICATOR["key"]},
    {"id": _ADJUDICATOR["id"], "key": "contested-payer-end"},
    _ADJUDICATOR | {"name": "extra"},
], ids=["no key", "no id", "malformed id", "malformed key", "extra field"])
def test_an_adjudicator_outside_the_contract_is_refused(adjudicator: dict[str, str]) -> None:
    with pytest.raises(ValidationError, match="not a contract AdjudicatorIdentity"):
        Ruling(basis="adjudicator", delivery_end=True, effects=[], close=True,
               adjudicator=adjudicator)


@pytest.mark.parametrize("answer", [
    {"status": "pending"},
    {"status": "error", "code": "protection_incomplete"},
    {"status": "rejected", "reason": "filer_not_party"},
])
def test_a_filing_answer_the_contract_allows_is_accepted(answer: dict[str, str]) -> None:
    assert FilingAnswer.model_validate(answer).status == answer["status"]


@pytest.mark.parametrize("answer", [
    {"status": "pending", "code": "protection_incomplete"},
    {"status": "error"},
    {"status": "error", "code": "ledger_unavailable"},
    {"status": "rejected", "reason": "mapping_mismatch"},
    {"status": "rejected", "code": "invalid_request"},
    {"status": "accepted"},
])
def test_a_filing_answer_outside_the_contract_is_refused(answer: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        FilingAnswer.model_validate(answer)


def test_a_payments_rule_cannot_match_on_mediation_properties() -> None:
    rule = _rule(match={"filer": "payee"}, refusal={"status": 409, "code": "x"})

    with pytest.raises(ControlError) as refused:
        rule.check_supported("payments")
    assert (refused.value.status, refused.value.code) == (422, "invalid_request")
    rule.check_supported("mediation")


def test_a_payments_rule_cannot_rule() -> None:
    rule = _rule(match={}, ruling={"basis": "operator", "delivery_end": False,
                                   "effects": [], "close": True})

    with pytest.raises(ControlError) as refused:
        rule.check_supported("payments")
    assert refused.value.code == "invalid_request"


def test_an_account_rule_matches_only_its_route_and_refuses_or_faults() -> None:
    _rule(match={"route": "revocation"},
          refusal={"status": 503, "code": "temporarily_unavailable"}).check_supported("account")
    _rule(match={"route": "revocation"}, drop_response_after_commit=True).check_supported("account")
    _rule(match={}, unavailable=True).check_supported("account")
    for rule in (_rule(match={"account": "a"}, refusal={"status": 503, "code": "x"}),
                 _rule(match={}, filing_answer={"status": "pending"})):
        with pytest.raises(ControlError) as refused:
            rule.check_supported("account")
        assert refused.value.code == "invalid_request"


_SUBJECT = "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77"
_PRIVATE_KEY = {"kty": "OKP", "crv": "Ed25519", "x": "A" * 43, "d": "B" * 43}


def test_an_account_is_programmed_with_or_without_its_key() -> None:
    assert AccountProgram.model_validate({"subject": _SUBJECT}).key is None
    programmed = AccountProgram.model_validate({"subject": _SUBJECT, "key": _PRIVATE_KEY})
    assert programmed.key is not None and programmed.key.d == "B" * 43


@pytest.mark.parametrize("body", [
    {"subject": "7F3C2B9E-4D1A-4C8E-9A52-3E8B6D0F1A77"},
    {"subject": "account"},
    {"subject": _SUBJECT, "key": {**_PRIVATE_KEY, "crv": "X25519"}},
    {"subject": _SUBJECT, "key": {**_PRIVATE_KEY, "kty": "EC"}},
    {"subject": _SUBJECT, "key": {k: v for k, v in _PRIVATE_KEY.items() if k != "d"}},
    {"subject": _SUBJECT, "key": {**_PRIVATE_KEY, "kid": "k1"}},
    {"subject": _SUBJECT, "key": {**_PRIVATE_KEY, "x": "A" * 44}},
    {"subject": _SUBJECT, "key": {**_PRIVATE_KEY, "d": "B+" * 21 + "B"}},
    {"subject": _SUBJECT, "role": "buyer"},
], ids=["upper-case", "not-a-uuid", "x25519", "ec", "no-d", "extra-member", "long-x",
        "not-base64url", "extra"])
def test_a_malformed_account_program_is_refused(body: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        AccountProgram.model_validate(body)


def test_an_account_view_shows_no_private_key() -> None:
    with pytest.raises(ValidationError):
        AccountView.model_validate({"subject": _SUBJECT, "key": _PRIVATE_KEY})


@pytest.mark.parametrize("view", [
    {"source": "injected", "now": 1_794_821_400},
    {"source": "wall"},
])
def test_a_time_view_is_an_injected_instant_or_wall_time(view: dict[str, Any]) -> None:
    assert TimeView.model_validate(view).model_dump(exclude_none=True) == view


@pytest.mark.parametrize("view", [
    {"source": "injected"},
    {"source": "wall", "now": 1_794_821_400},
    {"source": "injected", "now": True},
    {"source": "injected", "now": "1794821400"},
    {"source": "injected", "now": -1},
    {"source": "injected", "now": 253_402_300_800},
    {"source": "frozen", "now": 1_794_821_400},
])
def test_a_time_view_states_its_now_exactly_when_injected(view: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        TimeView.model_validate(view)


@pytest.mark.parametrize("amount", ["0", "-5", "1.5", "", "01"])
def test_funding_is_a_positive_count_of_minor_units(amount: str) -> None:
    with pytest.raises(ValidationError):
        Funding(account="00000000-0000-4000-8000-0000000000b1", amount=amount)


def test_a_reservation_names_one_instant() -> None:
    assert Reservation.model_validate({"through": 1_800_007_200}).through == 1_800_007_200


@pytest.mark.parametrize("body", [
    {}, {"through": "1800007200"}, {"through": 1_800_007_200.5}, {"through": True},
    {"through": -1}, {"through": 1_800_007_200, "periods": 2},
], ids=["missing", "string", "float", "boolean", "negative", "extra"])
def test_a_malformed_reservation_is_refused(body: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Reservation.model_validate(body)


_PART = {"part": 0, "reserved_through": 1_800_000_360, "periods_added": 1}


def test_a_reservation_answer_lists_each_running_part() -> None:
    answer = Reserved.model_validate({"transaction": "9c" * 32, "parts": [_PART]})
    assert answer.parts[0].reserved_through == 1_800_000_360


@pytest.mark.parametrize("answer", [
    {"transaction": "9c" * 32, "parts": []},
    {"transaction": "not-a-transaction", "parts": [_PART]},
    {"transaction": "9c" * 32, "parts": [{**_PART, "periods_added": -1}]},
    {"transaction": "9c" * 32, "parts": [{**_PART, "part": "0"}]},
], ids=["no-parts", "transaction", "negative-periods", "string-part"])
def test_a_reservation_answer_reaching_nothing_or_malformed_is_refused(answer: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Reserved.model_validate(answer)


def test_a_control_error_carries_one_body() -> None:
    error = ControlError(404, "rule_not_found", "no rule r9 is installed")

    assert error.body() == {"code": "rule_not_found", "message": "no rule r9 is installed"}
