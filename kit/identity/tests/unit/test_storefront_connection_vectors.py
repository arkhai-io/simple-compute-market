from __future__ import annotations

import copy
import json

import pytest

from market_identity import storefront_connection_consent as wire
from market_identity.fixtures.storefront_connection_consent import load_vectors

import connection_vector_replay as replay

VECTORS = load_vectors()


def test_every_key_is_the_development_value_it_is_derived_as() -> None:
    replay.check_keys(VECTORS)


def test_the_digests_and_fingerprints_are_reproduced() -> None:
    replay.check_digests(VECTORS)


@pytest.mark.parametrize("name", VECTORS["messages"])
def test_each_message_verifies(name: str) -> None:
    replay.check_message(VECTORS, VECTORS["messages"][name])


def test_every_operation_has_an_accepted_message() -> None:
    operations = {message["operation"] for message in VECTORS["messages"].values()}
    assert operations == set(replay.OPERATIONS)


@pytest.mark.parametrize("case", VECTORS["refused_messages"], ids=lambda case: case["name"])
def test_each_refused_message_is_refused_for_its_reason(case: dict) -> None:
    replay.check_refused_message(VECTORS, case)


@pytest.mark.parametrize("case", VECTORS["consent_records"], ids=lambda case: case["name"])
def test_each_consent_record_holds_or_is_refused_for_its_reason(case: dict) -> None:
    replay.check_consent_record(VECTORS, case)


# --- Sequences ------------------------------------------------------------------

SEQUENCES = {
    "pending_consent_repeated",
    "pending_consent_named_with_another_body",
    "approved_consent_repeated",
    "denied_consent_repeated",
    "expired_consent_repeated",
    "consent_request_past_its_commit_bound",
    "pending_consent_read_too_soon",
    "delivery_repeated_exactly",
    "delivery_resent_only_on_awaiting",
    "delivery_not_resent_once_sealed",
    "delivery_overtakes_the_mint_answer",
    "fence_wins_over_a_late_delivery",
    "fence_loses_to_a_sealed_delivery",
    "fence_of_another_binding_or_attempt",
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
    "confirmed_revocation_ends_the_reads_for_that_key_alone",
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
    "switched_off_refuses_a_consent_request",
    "switched_off_still_ends_what_it_holds",
    "no_report_ends_nothing",
    "seller_withdraws_while_switched_off",
}
#: Sequences that show a reading the wire's requirements do not state outright.
PROVISIONAL_SEQUENCES = {"pending_consent_read_too_soon"}
_BINDING = tuple(wire.AttemptBinding.model_fields)
#: Refusals that answer a message naming a binding other than the attempt's own.
_OTHER_BINDING = ("consent_mismatch", "delivery_mismatch", "attempt_not_found")


def test_every_sequence_is_named_and_states_what_follows_each_step() -> None:
    names = [sequence["name"] for sequence in VECTORS["sequences"]]
    assert len(names) == len(set(names))
    assert set(names) == SEQUENCES
    provisional = {s["name"] for s in VECTORS["sequences"] if "provisional" in s}
    assert provisional == PROVISIONAL_SEQUENCES
    for sequence in VECTORS["sequences"]:
        assert all(step.get("after") for step in sequence["steps"]), sequence["name"]


def bodies_named(message: dict):
    """The message's bodies that speak of the attempt under its own binding."""

    response = message["response"]
    if response is not None and json.loads(response["body"]).get("code") in _OTHER_BINDING:
        return
    bodies = [message["request"]["body"], response["body"] if response else ""]
    for body in bodies:
        if body:
            yield json.loads(body)


@pytest.mark.parametrize(
    "sequence",
    VECTORS["sequences"] + VECTORS["grant_sequences"],
    ids=lambda sequence: sequence["name"],
)
def test_each_sequence_parses_verifies_and_keeps_one_binding(sequence: dict) -> None:
    bindings: dict[str, dict] = {}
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
        for value in bodies_named(message):
            if "permissions_digest" in value:
                binding = {name: value[name] for name in _BINDING}
                assert bindings.setdefault(value["attempt"], binding) == binding
            if value.get("key_id") and value.get("attempt"):
                assert keys.setdefault(value["attempt"], value["key_id"]) == value["key_id"]


def test_an_exact_repeat_of_a_delivery_has_the_same_receipt() -> None:
    (sequence,) = [s for s in VECTORS["sequences"] if s["name"] == "delivery_repeated_exactly"]
    first, again = (step["message"] for step in sequence["steps"])
    assert first == again


# --- The order a first grant is judged in ---------------------------------------

GRANT_CASES = {
    "consent_not_approved_gate_shut",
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
    "recorded_attempt_under_another_binding",
    "mint_repeated",
    "key_state_of_an_unrecorded_attempt",
    "paid_call_of_unknown_outcome",
    "minted_key_not_yet_marked_holds_the_account",
    "eligible_lapse_with_the_retained_key_still_to_revoke",
}
#: Cases that show a reading the wire's requirements do not state outright.
PROVISIONAL = {
    "held_then_cleared_then_minted",
    "switched_off_then_on",
    "recorded_attempt_under_another_binding",
    "mint_repeated",
    "minted_key_not_yet_marked_holds_the_account",
    "eligible_lapse_with_the_retained_key_still_to_revoke",
}
#: Cases that give no account hold while a retained key's revocation is unconfirmed,
#: which nothing states.
UNSTATED_HOLDS = {
    "standing_ending_after_the_prerequisite_is_held",
    "withdrawn_prerequisite_found_issued",
    "eligible_lapse_with_the_retained_key_still_to_revoke",
}
#: What clears a hold, by the event that clears it.
EVIDENCE = {
    "hold_cleared": {"confirmed_revocation"},
    "prerequisite_held": {"issued_and_held"},
    "prerequisite_reconciled": {"found_issued", "found_not_issued"},
}
AFTER = {"record", "key_state", "standing", "account_holds", "paid_calls"}


class Account:
    """What a grant case's account service holds, judged in the stated order."""

    def __init__(self, prior: dict) -> None:
        self.state = copy.deepcopy(prior)
        self.holds = {hold["issuance"]: hold["of"] for hold in prior["account_holds"]}
        self.retained_key = prior["prerequisite"] == "held"
        self.attempts: dict[str, dict] = {}
        self.paid_calls = 0

    def lapsed(self, at: str) -> bool:
        state = self.state
        end = state["explicit_end"]
        return (
            not state["paid_key_minted_under_approval"]
            and not state["issuance_outstanding_at_valid_until"]
            and at >= state["approval_valid_until"]
            and not (end and end["accepted_at"] < state["approval_valid_until"])
        )

    def explicitly_ended(self, at: str) -> bool:
        end = self.state["explicit_end"]
        return bool(end) and end["accepted_at"] <= at and not self.lapsed(at)

    def standing(self, at: str) -> dict | None:
        if self.state["consent"] != "approved":
            return None
        if self.lapsed(at):
            cause = "lapsed"
        elif self.explicitly_ended(at):
            cause = self.state["explicit_end"]["cause"]
        else:
            return {"state": "active"}
        owed = self.retained_key or "this_connection" in self.holds.values()
        return {"state": "revoking" if owed else "ended", "cause": cause}

    def refused_now(self, at: str) -> str | None:
        """Cases 2 to 4, which are judged again before the paid call, as 8 is."""

        if self.explicitly_ended(at):
            return "connection_withdrawn"
        if at >= self.state["approval_valid_until"]:
            return "consent_lapsed"
        if at >= self.state["window_ends_at"]:
            return "grant_window_lapsed"
        return None

    def close(self, attempt: str, body: dict | None, code: str) -> str:
        self.attempts[attempt] = {"record": "closed", "answer": code, "body": body}
        return code

    def grant(self, at: str, body: dict) -> str:
        attempt, state = body["attempt"], self.state
        if body["connection"] != "sc_example":
            assert self.holds, "another connection is shown only while the account is held"
            return "issuance_unresolved"
        recorded = self.attempts.get(attempt)
        if recorded:
            if recorded["body"] not in (None, body):
                return "consent_mismatch"
            return recorded["answer"]
        if state["switch"] == "off":
            return "storefront_connections_off"
        if state["consent"] != "approved":
            return "consent_not_approved"
        if code := self.refused_now(at):
            return self.close(attempt, body, code)
        if state["connection_closed_to_grants"]:
            return "grant_closed"
        if state["other_attempt"]:
            return {
                "outstanding": "grant_in_progress",
                "unknown": "issuance_unresolved",
                "issued": "grant_exists",
            }[state["other_attempt"]]
        if self.holds:
            return "issuance_unresolved"
        if state["paid_gate"] == "shut":
            return self.close(attempt, body, "paid_connections_not_offered")
        issuing = state["prerequisite_issuing"]
        if issuing == "fails":
            return self.close(attempt, body, "grant_refused")
        if issuing in ("unknown", "in_flight"):
            self.holds["prerequisite"] = "this_connection"
            if issuing == "unknown":
                return self.close(attempt, body, "issuance_unresolved")
            self.attempts[attempt] = {
                "record": "in_flight", "answer": "attempt_pending", "body": body,
            }
            return "attempt_pending"
        self.retained_key = True
        return self.paid_call(at, attempt, body)

    def paid_call(self, at: str, attempt: str, body: dict) -> str:
        code = self.refused_now(at)
        if code is None and self.state["paid_gate"] == "shut":
            code = "paid_connections_not_offered"
        if code:
            return self.close(attempt, body, code)
        self.paid_calls += 1
        self.holds["this_attempt"] = "this_connection"
        minted = self.state["paid_call"] == "minted"
        self.attempts[attempt] = {
            "record": "minted" if minted else "in_flight",
            "answer": "minted" if minted else "attempt_pending",
            "body": body,
        }
        return self.attempts[attempt]["answer"]

    def key_state(self, attempt: str) -> str:
        recorded = self.attempts.get(attempt)
        if recorded is None:
            self.close(attempt, None, "grant_closed")
            return "not_minted"
        return {"in_flight": "attempt_pending", "closed": "not_minted", "minted": "minted"}[
            recorded["record"]
        ]

    def event(self, step: dict) -> None:
        self.state.update(step.get("set", {}))
        name = step["event"]
        if name == "hold_cleared":
            if step["issuance"] == "retained_key":
                self.retained_key = False
            else:
                del self.holds[step["issuance"]]
        elif name == "prerequisite_reconciled":
            found = step["evidence"] == "found_issued"
            del self.holds[step["issuance"]]
            self.retained_key = found
        elif name == "another_issuance_unknown":
            for hold in step["set"]["account_holds"]:
                self.holds[hold["issuance"]] = hold["of"]
        elif name == "prerequisite_held":
            del self.holds["prerequisite"]
            self.retained_key = True
            for attempt, recorded in list(self.attempts.items()):
                if recorded["record"] == "in_flight":
                    self.paid_call(step["at"], attempt, recorded["body"])

    def after(self, at: str, attempt: str | None) -> dict:
        recorded = self.attempts.get(attempt)
        record = recorded["record"] if recorded else "not_recorded"
        return {
            "record": record,
            "key_state": {"closed": "not_minted", "minted": "minted"}.get(record),
            "standing": self.standing(at),
            "account_holds": sorted(self.holds),
            "paid_calls": self.paid_calls,
        }


def outcome(message: dict) -> str:
    body = json.loads(message["response"]["body"])
    return body.get("code") or body["state"]


def test_every_grant_case_is_named() -> None:
    names = [case["name"] for case in VECTORS["grant_sequences"]]
    assert len(names) == len(set(names))
    assert set(names) == GRANT_CASES
    assert {c["name"] for c in VECTORS["grant_sequences"] if "provisional" in c} == PROVISIONAL
    assert {c["name"] for c in VECTORS["grant_sequences"] if "unstated" in c} == UNSTATED_HOLDS


@pytest.mark.parametrize("case", VECTORS["grant_sequences"], ids=lambda case: case["name"])
def test_each_grant_case_follows_the_stated_order(case: dict) -> None:
    account = Account(case["prior"])
    assert case["prior"]["standing"] == account.standing(case["steps"][0]["at"])
    last_attempt = None
    for step in case["steps"]:
        held, calls = set(account.holds) | ({"retained_key"} if account.retained_key else set()), account.paid_calls
        if "event" in step:
            account.event(step)
            now_held = set(account.holds) | ({"retained_key"} if account.retained_key else set())
            if held - now_held:
                assert step["evidence"] in EVIDENCE[step["event"]], step["event"]
        else:
            message = step["message"]
            body = json.loads(message["request"]["body"])
            last_attempt = body["attempt"]
            if message["operation"] == "grant" and body["connection"] == "sc_example":
                # A grant states the window the account holds for its attempt.
                assert body["window"]["ends_at"] == case["prior"]["window_ends_at"]
            assert "after" in step, step["at"]
            if message["operation"] == "grant":
                answer = account.grant(step["at"], body)
            else:
                answer = account.key_state(body["attempt"])
            assert answer == outcome(message), step["at"]
            # No refusal has a paid call, nor does reading a key state.
            if message["response"]["status"] != 200 and answer != "attempt_pending":
                assert account.paid_calls == calls
            assert set(account.holds) >= held - {"retained_key"}, "a message clears no hold"
        if "after" in step:
            actual = account.after(step["at"], last_attempt)
            expected = step["after"]
            unstated = AFTER - set(expected)
            assert unstated <= ({"account_holds"} if "unstated" in case else set())
            if "account_holds" in expected:
                expected = {**expected, "account_holds": sorted(expected["account_holds"])}
            assert {name: actual[name] for name in expected} == expected, step["at"]
