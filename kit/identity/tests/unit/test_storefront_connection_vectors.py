"""The storefront-connection wire's vectors, replayed against the kit's forms.

Each signed message is verified as its receiver and the reader of its answer verify it,
on its operation's path, and every consent record an answer carries is verified for its
connection. Each sequence and grant case is run through the models beside this module,
which derive what follows each step. The names of every vector are pinned here, so a
dropped one fails, and altered copies show that the checks see what they claim to.
"""

from __future__ import annotations

import copy
import json

import pytest

from market_identity import storefront_connection_consent as wire
from market_identity.fixtures.storefront_connection_consent import load_vectors

import connection_vector_models as models
import connection_vector_replay as replay

VECTORS = load_vectors()
OPERATIONS = replay.OPERATIONS

MESSAGES = {
    "consent_request",
    "consent_request_introductions",
    "consent_request_replacement",
    "consent_state",
    "grant",
    "grant_state",
    "acknowledge",
    "withdraw",
    "payout_readiness",
    "delivery",
    "delivery_status",
    "fence",
    "delivery_status_acknowledged",
}
REFUSED_MESSAGES = {
    "unsorted_registries",
    "repeated_registry",
    "undefined_detail_member",
    "fingerprint_for_principal",
    "empty_permissions",
    "permission_delivered_and_retained",
    "undefined_state_member",
    "missing_details_digest",
    "grant_names_a_key",
    "identifier_outside_its_alphabet",
    "identifier_too_long",
    "missing_attempt",
    "unknown_kind",
    "sellers_cause",
    "replacement_cause",
    "undefined_readiness_member",
    "delivery_without_secret",
    "fence_without_key",
    "withdrawn_status_without_a_key",
    "approved_past_its_end",
    "expired_before_its_end",
}
#: And, for every operation, a message refused for its signer, role and audience and
#: an answer refused for its signer.
REFUSED_MESSAGES |= {
    f"{operation}_{reason}"
    for operation in OPERATIONS
    for reason in ("wrong_signer", "wrong_role", "wrong_audience", "answer_wrong_signer")
}
CONSENT_RECORDS = {
    "accepted",
    "signed_by_login_issuer",
    "signed_by_transfer_signer",
    "another_type",
    "another_audience",
    "wider_details",
    "another_retained_permission",
    "longer_approval",
    "accepted_introductions",
    "accepted_replacement",
}
SEQUENCES = {
    "pending_consent_repeated",
    "pending_consent_named_with_another_body",
    "approved_consent_repeated",
    "denied_consent_repeated",
    "expired_consent_repeated",
    "consent_request_past_its_commit_bound",
    "pending_consent_read_too_soon",
    "paid_connections_not_offered_at_a_consent_request",
    "paid_dependency_failing_at_a_consent_request",
    "given_approval_read_after_its_end",
    "delivery_repeated_exactly",
    "delivery_resent_only_on_awaiting",
    "delivery_not_resent_once_sealed",
    "delivery_overtakes_the_mint_answer",
    "fence_wins_over_a_late_delivery",
    "fence_loses_to_a_sealed_delivery",
    "fence_of_another_binding_or_attempt",
    "status_of_an_unknown_attempt",
    "delivery_naming_another_connection",
    "delivery_naming_another_approval",
    "delivery_naming_another_key_id",
    "delivery_naming_another_payee",
    "delivery_naming_another_permissions_digest",
    "delivery_naming_another_storefront_principal",
    "delivery_naming_another_client_key_digest",
    "delivery_naming_another_window",
    "delivery_of_an_unknown_attempt",
    "delivery_of_a_concluded_attempt",
    "fence_overtakes_the_mint_answer",
    "fence_of_an_acknowledged_attempt",
    "consent_requests_at_their_cap",
    "pending_code_that_cannot_be_opened",
    "revocation_on_a_withdrawn_status",
    "silence_revokes_and_clears_nothing",
    "lost_receipt_reconciled_by_a_status_read",
    "sealed_status_read_on_to_acknowledged",
    "sealed_status_read_on_to_withdrawn",
    "confirmed_revocation_ends_the_reads_for_that_key_alone",
    "end_by_fenced_status_before_the_withdrawal",
    "end_by_fenced_status_after_the_withdrawal",
    "end_by_fenced_status_with_the_withdrawal_repeated",
    "end_by_withdrawn_status_before_the_withdrawal",
    "end_by_withdrawn_status_after_the_withdrawal",
    "end_by_withdrawn_status_with_the_withdrawal_repeated",
    "status_contradicting_a_recorded_acknowledgement",
    "status_contradicting_a_verified_status",
    "report_for_a_connection_issued_no_key",
    "report_while_the_mint_outcome_is_unknown",
    "report_after_an_end_with_delivery_unproven",
    "reports_record_forward_only",
    "report_repeated_after_an_end",
    "verified_report_retires_the_replaced_connection",
    "withdrawal_before_the_verified_report",
    "withdrawal_disconnected",
    "withdrawal_lapsed",
    "withdrawal_failed",
    "seller_withdrawal_is_read",
    "readiness_relayed_verbatim",
    "readiness_without_a_payments_answer",
    "provider_refuses_the_paid_key",
    "key_state_of_an_unrecorded_attempt",
    "grant_for_an_unknown_connection",
    "report_and_withdrawal_of_an_unknown_connection",
    "report_and_withdrawal_naming_other_details",
    "switched_off_refuses_a_consent_request",
    "switched_off_still_ends_what_it_holds",
    "no_report_ends_nothing",
    "seller_withdraws_while_switched_off",
}
GRANT_CASES = {
    "eligible_lapse_with_the_retained_key_still_to_revoke",
    "consent_not_approved_gate_shut",
    "grant_before_the_approval_instant",
    "explicit_end_before_any_lapse",
    "approval_and_window_ended_account_held",
    "window_ended_connection_closed",
    "connection_closed_account_held_gate_shut",
    "another_attempt_outstanding",
    "another_attempt_unknown",
    "another_attempt_issued",
    "held_through_another_connection_gate_shut",
    "held_then_cleared_then_minted",
    "held_then_read_closes_the_attempt",
    "gate_shut_then_opened",
    "switched_off_then_on",
    "switched_off_between_recording_and_the_paid_call",
    "eligible_lapse_recorded_window_ended_account_held",
    "explicit_lapsed_end_before_the_approval_ends",
    "explicit_end_after_the_approval_before_the_lapse_is_recorded",
    "explicit_end_after_the_lapse_is_recorded",
    "approval_not_eligible_then_explicitly_ended",
    "repeat_and_read_while_the_prerequisite_is_in_flight",
    "repeat_and_read_while_the_paid_call_is_in_flight",
    "gate_shut_after_the_prerequisite_is_held",
    "standing_ending_after_the_prerequisite_is_held",
    "prerequisite_fails",
    "prerequisite_unknown",
    "prerequisite_settled_found_issued",
    "prerequisite_settled_found_not_issued",
    "unknown_prerequisite_holds_another_connection",
    "withdrawn_while_the_prerequisite_is_unknown",
    "withdrawn_prerequisite_found_issued",
    "prerequisite_secret_not_held",
    "unknown_prerequisite_found_with_no_secret",
    "recorded_attempt_under_another_binding",
    "mint_repeated",
    "key_state_of_an_unrecorded_attempt",
    "paid_call_of_unknown_outcome",
    "paid_call_refused_by_the_provider",
    "unknown_paid_call_proven_to_have_issued_nothing",
    "unknown_paid_call_key_found_and_revoked",
    "another_connection_held_until_the_key_is_acknowledged",
    "another_connection_held_until_the_key_is_confirmed_revoked",
    "minted_key_never_sent_and_closed_to_sending",
    "ordinary_end_with_a_retained_key_still_to_revoke",
    "outage_then_the_dependency_returns",
    "outage_with_the_account_held",
    "outage_with_the_gate_shut",
    "outage_then_a_read_closes_the_attempt",
    "outage_after_recording_then_the_dependency_returns",
    "outage_after_recording_then_closed_at_the_bound",
    "recovery_of_an_unmarked_attempt_after_a_bound",
    "recovery_of_an_unmarked_attempt_with_its_prerequisite_unknown",
    "recovery_of_a_marked_attempt",
    "closure_wins_the_race_with_the_mark",
    "mark_wins_the_race_with_a_closure",
}


def names_of(vectors: dict) -> dict[str, list[str]]:
    return {
        "messages": list(vectors["messages"]),
        "refused_messages": [case["name"] for case in vectors["refused_messages"]],
        "consent_records": [case["name"] for case in vectors["consent_records"]],
        "sequences": [case["name"] for case in vectors["sequences"]],
        "grant_sequences": [case["name"] for case in vectors["grant_sequences"]],
    }


PINNED = {
    "messages": MESSAGES,
    "refused_messages": REFUSED_MESSAGES,
    "consent_records": CONSENT_RECORDS,
    "sequences": SEQUENCES,
    "grant_sequences": GRANT_CASES,
}


def check_names(vectors: dict) -> None:
    for kind, names in names_of(vectors).items():
        assert len(names) == len(set(names)), kind
        assert set(names) == PINNED[kind], kind


def test_every_vector_is_named() -> None:
    check_names(VECTORS)


def test_every_key_is_the_development_value_it_is_derived_as() -> None:
    replay.check_keys(VECTORS)


def test_the_digests_and_fingerprints_are_reproduced() -> None:
    replay.check_digests(VECTORS)


@pytest.mark.parametrize("name", VECTORS["messages"])
def test_each_message_verifies(name: str) -> None:
    replay.check_message(VECTORS, VECTORS["messages"][name])


def test_every_operation_has_an_accepted_message() -> None:
    operations = {message["operation"] for message in VECTORS["messages"].values()}
    assert operations == set(OPERATIONS)


def test_every_refusal_an_operation_declares_has_a_vector() -> None:
    declared = {(name, code) for name, op in OPERATIONS.items() for code in op.refusals}
    shown = set()
    for message in [*replay.sequence_messages(VECTORS), *VECTORS["refused_messages"]]:
        response = message["response"]
        # A case refused for its signer, role or audience shows no refusal of the
        # operation's own.
        if message.get("refused") not in (None, "form") or response is None:
            continue
        if response["status"] != 200 and not message.get("profile_refusal"):
            shown.add((message["operation"], json.loads(response["body"])["code"]))
    assert declared - shown == set()


@pytest.mark.parametrize("collection", ["messages", "consent_records"])
def test_both_cases_and_a_replacement_are_requested_and_recorded(collection: str) -> None:
    if collection == "messages":
        consented = [
            json.loads(message["request"]["body"])
            for message in VECTORS["messages"].values()
            if message["operation"] == "consent_request"
        ]
    else:
        consented = [
            case.get("details", VECTORS["details"])
            for case in VECTORS["consent_records"]
            if case["refused"] is None
        ]
    assert {value["case"] for value in consented} == {"paid", "introductions"}
    assert any(value["replaces"] is not None for value in consented)


@pytest.mark.parametrize("case", VECTORS["refused_messages"], ids=lambda case: case["name"])
def test_each_refused_message_is_refused_for_its_reason(case: dict) -> None:
    replay.check_refused_message(VECTORS, case)


@pytest.mark.parametrize("case", VECTORS["consent_records"], ids=lambda case: case["name"])
def test_each_consent_record_holds_or_is_refused_for_its_reason(case: dict) -> None:
    replay.check_consent_record(VECTORS, case)


# --- Sequences ------------------------------------------------------------------

_BINDING = tuple(wire.AttemptBinding.model_fields)
#: Refusals that answer a message naming a binding other than the attempt's own.
_OTHER_BINDING = ("consent_mismatch", "delivery_mismatch", "attempt_not_found")


def bindings_named(message: dict):
    """The attempt bindings a message's bodies state as the attempt's own."""

    response = message["response"]
    if response is not None and json.loads(response["body"]).get("code") in _OTHER_BINDING:
        return
    for body in (message["request"]["body"], response["body"] if response else ""):
        value = json.loads(body) if body else {}
        if "permissions_digest" not in value:
            continue
        stated = {name: value[name] for name in _BINDING}
        model = wire.AttemptBinding
        if value.get("key_id"):
            stated["key_id"], model = value["key_id"], wire.KeyBinding
        yield model.model_validate_json(json.dumps(stated))


@pytest.mark.parametrize(
    "sequence",
    VECTORS["sequences"] + VECTORS["grant_sequences"],
    ids=lambda sequence: sequence["name"],
)
def test_each_sequence_parses_verifies_and_keeps_one_binding(sequence: dict) -> None:
    bindings: dict[str, list] = {}
    keys: dict[str, str] = {}
    requests: dict[str, tuple] = {}
    instants = [step["at"] for step in sequence["steps"]]
    assert instants == sorted(instants)
    for step in sequence["steps"]:
        message = step.get("message")
        if message is None:
            continue
        replay.check_message(VECTORS, message)
        headers = message["request"]["headers"]
        asked = (message["request"]["body"], headers["Market-Request-Origin"])
        assert requests.setdefault(headers["Market-Request-ID"], asked) == asked
        for binding in bindings_named(message):
            seen = bindings.setdefault(binding.attempt, [])
            assert all(wire.same_attempt_binding(binding, other) for other in seen)
            seen.append(binding)
        # A mint answer and a key state name a key without a binding.
        response = message["response"]
        answer = json.loads(response["body"]) if response else {}
        if answer.get("key_id") and answer.get("attempt"):
            assert keys.setdefault(answer["attempt"], answer["key_id"]) == answer["key_id"]


def test_an_exact_repeat_of_a_delivery_has_the_same_receipt() -> None:
    (sequence,) = [s for s in VECTORS["sequences"] if s["name"] == "delivery_repeated_exactly"]
    first, again = (step["message"] for step in sequence["steps"])
    assert first == again


@pytest.mark.parametrize("sequence", VECTORS["sequences"], ids=lambda case: case["name"])
def test_each_after_state_follows_from_the_steps_before_it(sequence: dict) -> None:
    models.check_sequence(sequence)


@pytest.mark.parametrize("case", VECTORS["grant_sequences"], ids=lambda case: case["name"])
def test_each_grant_case_follows_the_stated_order(case: dict) -> None:
    models.check_grant_case(case)


# --- The checks see an alteration -------------------------------------------------


def named(kind: str, name: str) -> dict:
    (found,) = [case for case in VECTORS[kind] if case["name"] == name]
    return copy.deepcopy(found)


@pytest.mark.parametrize(
    ("index", "member", "altered"),
    [(0, "attempt", "fenced"), (2, "standing", "active")],
    ids=["a_message_step", "an_event_step"],
)
def test_an_altered_after_member_of_a_sequence_is_seen(index, member, altered) -> None:
    sequence = named("sequences", "sealed_status_read_on_to_withdrawn")
    sequence["steps"][index]["after"][member] = altered
    with pytest.raises(AssertionError):
        models.check_sequence(sequence)


@pytest.mark.parametrize("index", [0, 2], ids=["a_message_step", "an_event_step"])
def test_an_altered_or_missing_after_state_of_a_grant_case_is_seen(index: int) -> None:
    case = named("grant_sequences", "another_connection_held_until_the_key_is_acknowledged")
    case["steps"][index]["after"]["paid_calls"] += 1
    with pytest.raises(AssertionError):
        models.check_grant_case(case)
    del case["steps"][index]["after"]
    with pytest.raises(AssertionError):
        models.check_grant_case(case)


def test_a_hold_cleared_without_its_own_proof_is_seen() -> None:
    case = named("grant_sequences", "held_then_cleared_then_minted")
    case["steps"][1]["evidence"] = "verified_acknowledged"
    with pytest.raises(AssertionError):
        models.check_grant_case(case)


def test_an_unsealed_prerequisite_cleared_by_anything_but_revocation_is_seen() -> None:
    case = named("grant_sequences", "prerequisite_secret_not_held")
    (cleared,) = [step for step in case["steps"] if step.get("event") == "hold_cleared"]
    cleared["evidence"] = "issued_and_held"
    with pytest.raises(AssertionError):
        models.check_grant_case(case)


def test_a_refused_paid_call_cleared_by_anything_but_the_refusal_is_seen() -> None:
    case = named("grant_sequences", "paid_call_refused_by_the_provider")
    (refused,) = [s for s in case["steps"] if s.get("event") == "paid_call_refused"]
    refused["evidence"] = "elapsed_time"
    with pytest.raises(AssertionError):
        models.check_grant_case(case)


def test_a_revocation_with_no_key_found_and_no_end_is_seen() -> None:
    case = named("grant_sequences", "paid_call_of_unknown_outcome")
    first = case["steps"][0]
    case["steps"].insert(1, {
        "at": first["at"], "event": "exact_key_revocation_confirmed",
        "evidence": "confirmed_revocation",
        "after": {**first["after"], "account_holds": []},
    })
    with pytest.raises(AssertionError):
        models.check_grant_case(case)


def test_an_altered_path_is_seen() -> None:
    message = copy.deepcopy(VECTORS["messages"]["grant"])
    message["request"]["path"] = "/connections/sc_other/grant"
    with pytest.raises(AssertionError):
        replay.check_message(VECTORS, message)


@pytest.mark.parametrize("record", ["signed_by_transfer_signer", "accepted_introductions"])
def test_an_altered_embedded_record_is_seen(record: str) -> None:
    message = copy.deepcopy(VECTORS["messages"]["consent_state"])
    body = json.loads(message["response"]["body"])
    body["record"] = named("consent_records", record)["compact"]
    message["response"]["body"] = json.dumps(body)
    with pytest.raises(wire.ConsentRecordRefused):
        replay.check_embedded_record(VECTORS, message)


def test_the_replay_judges_the_record_a_signed_answer_carries() -> None:
    vectors = copy.deepcopy(VECTORS)
    vectors["details"]["storefront"]["name"] = "Another rack"
    with pytest.raises(wire.ConsentRecordRefused):
        replay.check_message(vectors, vectors["messages"]["consent_state"])


@pytest.mark.parametrize("kind", list(PINNED))
def test_a_removed_vector_of_any_kind_is_seen(kind: str) -> None:
    vectors = copy.deepcopy(VECTORS)
    if kind == "messages":
        del vectors[kind]["grant"]
    else:
        del vectors[kind][0]
    with pytest.raises(AssertionError):
        check_names(vectors)
