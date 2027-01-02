"""What follows from a vector's steps, derived by models written out here.

A vector states an after-state at every step. These models derive the same from the
prior state and the steps before it, and share nothing with the kit, which implements
no authority, or with the module that writes the vectors.
"""

from __future__ import annotations

import copy
import json

# --- The message sequences --------------------------------------------------------

_CUSTODY = (
    "storefront-connection.deliver",
    "storefront-connection.delivery-status",
    "storefront-connection.fence-delivery",
)


class Exchanged:
    """What a sequence's messages and events leave, as both services hold it."""

    def __init__(self, prior: dict) -> None:
        self.state = {
            "consent": "none", "attempt": "none", "send_mark": False, "key": None,
            "key_ids": [], "delivery_requests": [], "sends": 0, "recorded": None,
            "standing": None, "cause": None, "revoked": False, "account_held": False,
            "reads_owed": [], "closed_to_grants": False, "paid_calls": 0,
            "replaced": None, "replacement": None, "other_obligations": None,
            "verified_terminal": None,
            **copy.deepcopy(prior),
        }
        self.called = False
        if self.state["attempt"] in ("fenced", "acknowledged", "withdrawn"):
            self.state["verified_terminal"] = self.state["attempt"]

    def value(self, member: str):
        return len(self.state["key_ids"]) if member == "keys" else self.state[member]

    def apply(self, step: dict) -> None:
        if "event" in step:
            self.event(step["event"])
        else:
            self.message(step["message"])

    def event(self, name: str) -> None:
        state = self.state
        if name == "revocation_confirmed":
            state.update(key="revoked", revoked=True, account_held=False, reads_owed=[])
            if state["standing"] == "revoking":
                state["standing"] = "ended"
        elif name == "seller_withdraws":
            state.update(standing="revoking", cause="withdrawn")
        else:
            raise AssertionError(f"an event no model gives a meaning: {name}")

    def message(self, message: dict) -> None:
        state = self.state
        operation = message["operation"]
        request = message["request"]
        response = message["response"]
        asked = json.loads(request["body"]) if request["body"] else {}
        if operation == "storefront-connection.deliver":
            # Marked before its first send; a repeat of a request is no new send.
            request_id = request["headers"]["Market-Request-ID"]
            if request_id not in state["delivery_requests"]:
                state["delivery_requests"].append(request_id)
                state["sends"] += 1
            state["send_mark"] = True
        if (operation == "grant" and state["attempt"] == "none"
                and (response is None or response["status"] == 200)):
            # The connection service records its attempt before it asks.
            state["attempt"] = "awaiting"
            # The account is held from the attempt's recording until it settles.
            state["account_held"] = True
        if response is None:
            return
        answer = json.loads(response["body"])
        if response["status"] != 200:
            if answer["code"] == "grant_missing":
                state["closed_to_grants"] = True
            elif answer["code"] == "grant_refused":
                # The provider's refusal of the one call made for the key.
                self.call()
                state["key"] = "not_minted"
            elif answer["code"] == "delivery_fenced":
                state["attempt"] = "fenced"
            return
        for value in (asked, answer):
            if value.get("key_id") and value["key_id"] not in state["key_ids"]:
                state["key_ids"].append(value["key_id"])
        if operation in _CUSTODY:
            self.custody(answer["state"])
        elif operation == "consent_request":
            state["consent"] = (
                "pending" if "user_code" in answer else answer["approval"]["state"])
        elif operation == "consent_state":
            state["consent"] = answer["approval"]["state"]
            if answer["standing"]:
                self.standing(answer["standing"])
        elif operation == "grant":
            self.call()
            state["key"] = "minted"
        elif operation == "grant_state":
            state["key"] = answer["state"]
        elif operation == "acknowledge":
            state["recorded"] = answer["recorded"]
            if asked["connection"] != "sc_replacement":
                self.standing(answer["standing"])
                return
            state["replacement"] = answer["standing"]["state"]
            # Only an active replacement's verified report begins a retirement.
            if answer["recorded"] == "verified" and state["replacement"] == "active":
                state["replaced"] = "revoking"
        elif operation == "withdraw":
            self.standing(answer["standing"])
            if asked["connection"] == "sc_replacement":
                state["replacement"] = answer["standing"]["state"]
                return
            if state["key"] == "minted":
                state["key"] = "revoking"
            state["revoked"] = True
            if state["send_mark"] and state["attempt"] in ("awaiting", "sealed"):
                state["reads_owed"] = list(state["key_ids"])

    def call(self) -> None:
        """The one call for the paid key, counted once however often it is answered."""

        if not self.called:
            self.called = True
            self.state["paid_calls"] += 1

    def standing(self, record: dict) -> None:
        self.state.update(standing=record["state"], cause=record.get("cause"))

    def custody(self, reported: str) -> None:
        state = self.state
        dead = reported in ("fenced", "withdrawn")
        # A terminal status against another already verified, or against a recorded
        # acknowledgement, is evidence of nothing.
        if dead or reported == "acknowledged":
            if state["verified_terminal"] not in (None, reported):
                return
            if dead and state["recorded"] is not None:
                return
            state["verified_terminal"] = reported
        state["attempt"] = reported
        if reported == "acknowledged":
            state["account_held"] = False
        if dead:
            if state["standing"] in (None, "active"):
                state["standing"] = "revoking"
            state["cause"] = state["cause"] or "failed"
            if state["key"] != "revoked":
                state["key"] = "revoking"
            state["revoked"] = True


def check_sequence(sequence: dict) -> None:
    exchanged = Exchanged(sequence["prior"])
    for step in sequence["steps"]:
        exchanged.apply(step)
        assert step.get("after"), (sequence["name"], step["at"], "states nothing after")
        for member, stated in step["after"].items():
            assert exchanged.value(member) == stated, (sequence["name"], step["at"], member)


# --- The order a first grant is judged in, and the account's holds ------------------

#: The one proof each event states where it clears the hold of an attempt whose paid
#: call was marked, or of an issued key's attempt, besides the account service's own
#: closing of an attempt it never called for; then the proofs
#: each event may state where it clears a prerequisite's hold. A key whose secret is
#: not held, or one found for an ending connection, clears only on its revocation.
_ATTEMPT_PROOFS = {
    "acknowledged_status_verified": "verified_acknowledged",
    "exact_key_revocation_confirmed": "confirmed_revocation",
    "closed_to_sending": "no_send_mark",
    "paid_call_refused": "provider_refusal",
    "paid_call_reconciled": "found_not_issued",
}
_PREREQUISITE_PROOFS = {
    "prerequisite_held": {"issued_and_held"},
    "prerequisite_reconciled": {"found_issued", "found_not_issued"},
    "hold_cleared": {"confirmed_revocation"},
}
_AFTER = {"record", "key_state", "standing", "account_holds", "paid_calls"}


class Account:
    """What a grant case's account service holds."""

    def __init__(self, prior: dict) -> None:
        self.state = copy.deepcopy(prior)
        self.holds = {hold["issuance"]: hold["of"] for hold in prior["account_holds"]}
        self.retained_key = prior["prerequisite"] == "held"
        self.paid_key_owed = False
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

    def approved(self, at: str) -> bool:
        return self.state["consent"] == "approved" and at >= self.state["approval_approved_at"]

    def standing(self, at: str) -> dict | None:
        if not self.approved(at):
            return None
        if self.lapsed(at):
            cause = "lapsed"
        elif self.explicitly_ended(at):
            cause = self.state["explicit_end"]["cause"]
        else:
            return {"state": "active"}
        owed = (
            self.retained_key or self.paid_key_owed
            or "this_connection" in self.holds.values()
        )
        return {"state": "revoking" if owed else "ended", "cause": cause}

    def refused_by_end_or_bound(self, at: str) -> str | None:
        """The ended standing record and the two bounds, judged at admission and
        again when the paid call is marked."""

        if self.explicitly_ended(at):
            return "connection_withdrawn"
        if at >= self.state["approval_valid_until"]:
            return "consent_lapsed"
        if at >= self.state["window_ends_at"]:
            return "grant_window_lapsed"
        return None

    def close(self, attempt: str, body: dict | None, code: str | None) -> str | None:
        recorded = self.attempts.get(attempt, {})
        if recorded.get("record") == "in_flight":
            del self.holds["this_attempt"]
        self.attempts[attempt] = {
            "record": "closed", "answer": code, "body": body,
            "marked": recorded.get("marked", False),
        }
        return code

    def record(self, attempt: str, body: dict) -> str:
        """An attempt recorded and not yet called for holds the account."""

        self.holds["this_attempt"] = "this_connection"
        self.attempts[attempt] = {
            "record": "in_flight", "answer": "attempt_pending", "body": body, "marked": False,
        }
        return "attempt_pending"

    def grant(self, at: str, body: dict) -> str:
        attempt, state = body["attempt"], self.state
        if body["connection"] != "sc_example":
            if self.holds:
                return "issuance_unresolved"
            self.paid_calls += 1
            self.holds["other_attempt"] = "another_connection"
            self.attempts[attempt] = {"record": "minted", "answer": "minted", "body": body}
            return "minted"
        recorded = self.attempts.get(attempt)
        if recorded:
            if recorded["body"] not in (None, body):
                return "consent_mismatch"
            return recorded["answer"]
        if state["switch"] == "off":
            return "storefront_connections_off"
        if not self.approved(at):
            return "consent_not_approved"
        if code := self.refused_by_end_or_bound(at):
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
        if state["dependency"] == "failing":
            return "paid_connections_unavailable"
        issuing = state["prerequisite_issuing"]
        if issuing == "fails":
            return self.close(attempt, body, "grant_refused")
        if issuing in ("unknown", "no_secret"):
            self.holds["prerequisite"] = "this_connection"
            return self.close(attempt, body, "issuance_unresolved")
        if issuing == "in_flight":
            self.holds["prerequisite"] = "this_connection"
            return self.record(attempt, body)
        self.retained_key = True
        self.record(attempt, body)
        if state["service_stops_before_the_mark"]:
            return "attempt_pending"
        self.mark_and_call(at, attempt)
        return self.attempts[attempt]["answer"]

    def unmarked(self) -> list[str]:
        return [
            attempt for attempt, recorded in self.attempts.items()
            if recorded["record"] == "in_flight" and not recorded["marked"]
        ]

    def mark_and_call(self, at: str, attempt: str) -> None:
        recorded = self.attempts[attempt]
        code = self.refused_by_end_or_bound(at)
        if code is None and self.state["paid_gate"] == "shut":
            code = "paid_connections_not_offered"
        if code:
            self.close(attempt, recorded["body"], code)
            return
        self.paid_calls += 1
        recorded["marked"] = True
        if self.state["paid_call"] == "minted":
            self.state["paid_key_minted_under_approval"] = True
            recorded.update(record="minted", answer="minted")

    def key_of(self, at: str, recorded: dict) -> str | None:
        """The key state of a recorded attempt, ``None`` while its call is in flight."""

        if recorded["record"] != "minted":
            return "not_minted" if recorded["record"] == "closed" else None
        if recorded.get("revoked"):
            return "revoked"
        if recorded.get("secret_lost"):
            return "revoking"
        # A withdrawal revokes every key held for the connection it ends.
        if recorded["body"]["connection"] == "sc_example" and self.explicitly_ended(at):
            return "revoking"
        return "minted"

    def key_state(self, at: str, attempt: str) -> str:
        recorded = self.attempts.get(attempt)
        if recorded is None:
            self.close(attempt, None, "grant_closed")
            return "not_minted"
        return self.key_of(at, recorded) or "attempt_pending"

    def own_key_attempts(self) -> list[dict]:
        return [
            recorded for recorded in self.attempts.values()
            if recorded["record"] == "minted" and recorded["body"]["connection"] == "sc_example"
        ]

    def held(self) -> set[str]:
        return set(self.holds)

    def marked_without_outcome(self) -> list[str]:
        return [
            attempt for attempt, recorded in self.attempts.items()
            if recorded["record"] == "in_flight" and recorded["marked"]
        ]

    def event(self, step: dict) -> None:
        at, name = step["at"], step["event"]
        self.state.update(step.get("set", {}))
        if name == "hold_cleared":
            del self.holds[step["issuance"]]
        elif name == "prerequisite_reconciled":
            # A key with no held secret, or one found for an ending connection, holds
            # the account until that exact key's revocation is confirmed.
            found = step["evidence"] == "found_issued"
            if step["evidence"] == "found_without_secret" or (
                found and self.explicitly_ended(at)
            ):
                return
            del self.holds[step["issuance"]]
            self.retained_key = found
        elif name in ("prerequisite_held", "dependency_returns"):
            if name == "prerequisite_held":
                del self.holds["prerequisite"]
                self.retained_key = True
            if self.state["dependency"] == "up" and "prerequisite" not in self.holds:
                for attempt in self.unmarked():
                    self.mark_and_call(at, attempt)
        elif name in (
            "bound_reached", "closure_committed", "closure_attempted", "standing_ending",
        ):
            for attempt in self.unmarked():
                code = self.refused_by_end_or_bound(at)
                assert code, "nothing closes an attempt inside its bounds here"
                self.close(attempt, self.attempts[attempt]["body"], code)
        elif name in ("mark_committed", "mark_attempted"):
            for attempt in self.unmarked():
                self.mark_and_call(at, attempt)
        elif name == "service_recovers":
            for attempt in self.unmarked():
                body = self.attempts[attempt]["body"]
                if code := self.refused_by_end_or_bound(at):
                    self.close(attempt, body, code)
                elif self.state["prerequisite_issuing"] == "unknown":
                    self.close(attempt, body, "issuance_unresolved")
                else:
                    self.mark_and_call(at, attempt)
        elif name == "paid_call_refused":
            (attempt,) = self.marked_without_outcome()
            self.close(attempt, self.attempts[attempt]["body"], "grant_refused")
        elif name == "paid_call_reconciled":
            (attempt,) = self.marked_without_outcome()
            if step["evidence"] == "found_issued":
                # The reply that carried the secret is lost: never sent, only revoked.
                self.state["paid_key_minted_under_approval"] = True
                self.attempts[attempt].update(
                    record="minted", answer="minted", secret_lost=True)
            else:
                assert step["evidence"] == "found_not_issued", "proves nothing"
                # No answer of a repeated grant is stated after this proof.
                self.close(attempt, self.attempts[attempt]["body"], None)
        elif name == "send_marked":
            for recorded in self.own_key_attempts():
                recorded["sent"] = True
        elif name in ("acknowledged_status_verified", "sealed_status_verified"):
            assert all(recorded.get("sent") for recorded in self.own_key_attempts())
            if name == "acknowledged_status_verified":
                del self.holds["this_attempt"]
        elif name == "exact_key_revocation_confirmed":
            # A key that may have been sent is revoked only for an ending connection;
            # one whose secret is lost is revoked regardless.
            own = self.own_key_attempts()
            lost = bool(own) and all(recorded.get("secret_lost") for recorded in own)
            assert self.explicitly_ended(at) or lost, "nothing has ended the connection"
            for recorded in self.own_key_attempts():
                recorded["revoked"] = True
            del self.holds["this_attempt"]
        elif name == "retained_key_revocation_confirmed":
            self.retained_key = False
        elif name == "closed_to_sending":
            assert not any(recorded.get("sent") for recorded in self.own_key_attempts())
            del self.holds["this_attempt"]
            self.paid_key_owed = True
        elif name not in (
            # A lapse recorded clears nothing; the others are what their ``set``
            # changes.
            "lapse_recorded",
            "explicit_end_accepted", "paid_gate_opened", "switched_off",
            "switched_on_and_consent_approved", "dependency_fails", "gate_shut",
        ):
            raise AssertionError(f"an event no model gives a meaning: {name}")

    def closed_attempts(self) -> set[str]:
        return {name for name, item in self.attempts.items() if item["record"] == "closed"}

    def proven_clear(self, step: dict, issuance: str, closed_now: set[str]) -> bool:
        evidence = step.get("evidence")
        if issuance == "this_attempt":
            stated = _ATTEMPT_PROOFS.get(step["event"])
            uncalled = any(not self.attempts[name]["marked"] for name in closed_now)
            return uncalled or (stated is not None and evidence == stated)
        if issuance == "prerequisite":
            return evidence in _PREREQUISITE_PROOFS.get(step["event"], ())
        return evidence == "confirmed_revocation"

    def after(self, at: str, attempt: str | None) -> dict:
        recorded = self.attempts.get(attempt)
        record = recorded["record"] if recorded else "not_recorded"
        return {
            "record": record,
            "key_state": self.key_of(at, recorded) if recorded else None,
            "standing": self.standing(at),
            "account_holds": sorted(self.holds),
            "paid_calls": self.paid_calls,
        }


def _outcome(message: dict) -> str:
    body = json.loads(message["response"]["body"])
    return body.get("code") or body["state"]


def check_grant_case(case: dict) -> None:
    name = case["name"]
    account = Account(case["prior"])
    assert case["prior"]["standing"] == account.standing(case["steps"][0]["at"]), name
    last_attempt = None
    consents: dict[str, tuple] = {}
    for step in case["steps"]:
        at, held, calls = step["at"], account.held(), account.paid_calls
        if "event" in step:
            closed = account.closed_attempts()
            account.event(step)
            closed_now = account.closed_attempts() - closed
            for issuance in held - account.held():
                assert account.proven_clear(step, issuance, closed_now), (name, at, issuance)
        else:
            message = step["message"]
            body = json.loads(message["request"]["body"])
            last_attempt = body["attempt"]
            if message["operation"] == "grant":
                # Each connection is granted under its own consent.
                consent = (body["approval"], body["details_digest"])
                assert consents.setdefault(body["connection"], consent) == consent, (name, at)
                assert len(set(consents.values())) == len(consents), (name, at)
                if body["connection"] == "sc_example":
                    # A grant states the window the account holds for its attempt.
                    assert body["window"]["ends_at"] == case["prior"]["window_ends_at"], name
                answer = account.grant(at, body)
            else:
                answer = account.key_state(at, body["attempt"])
            assert answer == _outcome(message), (name, at)
            # No refusal has a paid call, nor does reading a key state.
            if message["response"]["status"] != 200 and answer != "attempt_pending":
                assert account.paid_calls == calls, (name, at)
            assert account.held() >= held, (name, at, "a message clears no hold")
        stated = step.get("after")
        assert stated and set(stated) == _AFTER, (name, at, "states every member after")
        expected = {**stated, "account_holds": sorted(stated["account_holds"])}
        assert account.after(at, last_attempt) == expected, (name, at)
