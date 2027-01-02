"""Bare metal's handlers by operation, over collaborators the service has or has not
composed.

Unit: the handlers are called directly, with no application.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from arkhai_bare_metal import BARE_METAL_ACCESS_ACTIONS
from bare_metal_provisioning_adapter.handlers import (
    BareMetalEvaluateJobRequest,
    bare_metal_handlers,
)
from compute_provisioning.jobs.executor_mock import MockRuleSet
from compute_provisioning.route_errors import ProvisioningRouteError
from compute_provisioning_contracts import MockRuleCreate

_JOB = BareMetalEvaluateJobRequest(host="metal-1", action=BARE_METAL_ACCESS_ACTIONS[0])

#: What each handler takes, by its operation.
ARGUMENTS = {
    "add_bare_metal_mock_rule": {"request": MockRuleCreate(rule_id="rule-1")},
    "list_bare_metal_mock_rules": {},
    "delete_bare_metal_mock_rule": {"rule_id": "rule-1"},
    "resume_bare_metal_mock_rule": {"rule_id": "rule-1"},
    "evaluate_bare_metal_job": {"body": _JOB},
}


class _Hosts:
    def get_host(self, host_id):
        return SimpleNamespace(host_id=host_id)


def _handlers(*, mock=None, hosts=None):
    return bare_metal_handlers(mock_executor=lambda: mock, host_authority=lambda: hosts)


def _mock():
    return SimpleNamespace(rules=MockRuleSet())


def test_each_operation_has_a_handler():
    assert set(_handlers()) == set(ARGUMENTS)


@pytest.mark.parametrize("operation", ARGUMENTS)
def test_the_mocks_controls_are_unavailable_without_a_mock(operation):
    with pytest.raises(ProvisioningRouteError) as refused:
        _handlers(hosts=_Hosts())[operation](**ARGUMENTS[operation])

    assert refused.value.status_code == 503


def test_a_dry_run_is_unavailable_until_the_host_registry_is_composed():
    with pytest.raises(ProvisioningRouteError) as refused:
        _handlers(mock=_mock())["evaluate_bare_metal_job"](body=_JOB)

    assert refused.value.status_code == 503


def test_a_dry_run_names_the_rule_a_job_would_meet():
    handlers = _handlers(mock=_mock(), hosts=_Hosts())
    handlers["add_bare_metal_mock_rule"](
        request=MockRuleCreate(rule_id="rule-1", match={"host_id": "metal-1"})
    )

    evaluation = handlers["evaluate_bare_metal_job"](body=_JOB)

    assert evaluation.params_valid
    assert evaluation.rule_matched == "rule-1"


def test_a_dry_run_of_an_action_bare_metal_does_not_have_is_invalid():
    body = BareMetalEvaluateJobRequest(host="metal-1", action="reboot")

    evaluation = _handlers(mock=_mock(), hosts=_Hosts())["evaluate_bare_metal_job"](body=body)

    assert not evaluation.params_valid
    assert evaluation.errors
