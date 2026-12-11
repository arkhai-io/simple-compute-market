"""The account double's rule book: what it installs, and which call meets which rule."""

from __future__ import annotations

from typing import Any

import pytest

from account_lane_double.rules import RuleBook
from lane_double_controls.middleware import Fault, FaultRequest
from lane_double_controls.models import ControlError, Rule


def _rule(rule_id: str = "r1", **fields: Any) -> Rule:
    return Rule.model_validate({"rule_id": rule_id, **fields})


def _request(path: str) -> FaultRequest:
    return FaultRequest(method="POST", path=path, headers={}, body=b"")


def test_a_refusal_meets_only_its_route_and_counts_the_match() -> None:
    rules = RuleBook()
    rules.install(_rule(match={"route": "revocation"},
                        refusal={"status": 503, "code": "temporarily_unavailable"}))

    assert rules.refusal_for("token") is None
    refusal = rules.refusal_for("revocation")
    assert refusal is not None and (refusal.status, refusal.code) == (503, "temporarily_unavailable")
    assert rules.fault_for(_request("/revoke")) is None
    assert [view.matched for view in rules.listing().rules] == [1]


def test_an_unavailable_rule_faults_every_endpoint_before_any_refusal() -> None:
    rules = RuleBook()
    rules.install(_rule("refuse", match={}, refusal={"status": 503, "code": "server_error"}))
    rules.install(_rule("down", match={}, unavailable=True))

    assert rules.fault_for(_request("/token")) is Fault.UNAVAILABLE
    assert rules.fault_for(_request("/.well-known/oauth-authorization-server")) is Fault.UNAVAILABLE
    assert [(view.rule.rule_id, view.matched) for view in rules.listing().rules] == [
        ("refuse", 0), ("down", 2)]


@pytest.mark.parametrize(("fields", "reason"), [
    ({"match": {"route": "userinfo"}, "refusal": {"status": 503, "code": "server_error"}},
     "no route userinfo"),
    ({"match": {}, "refusal": {"status": 409, "code": "insufficient_funds"}},
     "not an account service error code"),
    ({"match": {}, "filing_answer": {"status": "pending"}}, "cannot take filing_answer"),
    ({"match": {"transaction": "a" * 64}, "refusal": {"status": 503, "code": "server_error"}},
     "cannot match on transaction"),
], ids=["route", "code", "filing", "property"])
def test_a_rule_the_double_cannot_act_on_is_refused(fields: dict[str, Any], reason: str) -> None:
    with pytest.raises(ControlError, match=reason) as refused:
        RuleBook().install(_rule(**fields))
    assert refused.value.code == "invalid_request"


def test_a_drop_after_commit_rule_faults_only_its_route() -> None:
    rules = RuleBook()
    rules.install(_rule(match={"route": "revocation"}, drop_response_after_commit=True))

    assert rules.fault_for(_request("/token")) is None
    assert rules.fault_for(_request("/revoke")) is Fault.DROP_AFTER_COMMIT
    assert rules.refusal_for("revocation") is None


def test_a_rule_is_installed_once_and_deleted_once() -> None:
    rules = RuleBook()
    rules.install(_rule(match={}, unavailable=True))

    with pytest.raises(ControlError) as again:
        rules.install(_rule(match={}, unavailable=True))
    rules.delete("r1")
    with pytest.raises(ControlError) as missing:
        rules.delete("r1")
    assert (again.value.code, missing.value.code) == ("rule_exists", "rule_not_found")
