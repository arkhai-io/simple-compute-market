"""The mock mechanism's wire models."""

from __future__ import annotations

from compute_provisioning_contracts import MockJobEvaluation, MockRuleCreate, MockRuleView


def test_the_wire_models_read_what_the_rule_routes_answer() -> None:
    view = MockRuleView.model_validate(
        {
            "rule_id": "gate",
            "match": {"action": "grant"},
            "pause_before_result": True,
            "fail_with": None,
            "result_stdout": False,
            "paused": True,
            "waiting": 1,
        }
    )
    evaluation = MockJobEvaluation.model_validate(
        {"params_valid": True, "host_exists": True, "rule_matched": "gate", "would_pause": True}
    )

    assert (view.paused, view.waiting) == (True, 1)
    assert evaluation.errors == []
    assert MockRuleCreate().model_dump() == {
        "rule_id": "",
        "match": {},
        "pause_before_result": False,
        "result_stdout": None,
        "fail_with": None,
        "failure_record": None,
    }
