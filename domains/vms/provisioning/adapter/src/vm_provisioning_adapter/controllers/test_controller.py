"""The handlers of the VM mock's controls, served only under the mock profile.

A rule matches a job whose parameters, ``VmJobParams``' fields, hold everything its
``match`` names; an empty ``match`` matches every job. The first matching rule in the
order they were added decides, and a job none matches succeeds as the mock succeeds by
default.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Any

from compute_provisioning.jobs.executor_mock import MockRuleRouteService, MockRuleSet
from compute_provisioning.route_errors import ProvisioningRouteError, require_composed
from compute_provisioning_ansible import MockAnsibleRunner
from compute_provisioning_contracts import MockJobEvaluation

from vm_provisioning_adapter.models.jobs_model import VmJobParams
from vm_provisioning_adapter.models.system_model import EvaluateJobRequest


def mock_handlers(
    *,
    vm_runner: Callable[[], Any],
    host_authority: Callable[[], Any],
) -> dict[str, Callable[..., Any]]:
    """The VM mock's controls by ``operationId``.

    ``vm_runner`` resolves the runner VM jobs run on, which has rules only under the mock
    profile; ``host_authority`` resolves the host registry a dry run checks the host
    against. Both are read per request.
    """

    def vm_mock_rules() -> MockRuleSet | None:
        """The VM mock's rules, or ``None`` when the mock profile is not active."""
        runner = vm_runner()
        return runner.rules if isinstance(runner, MockAnsibleRunner) else None

    rules = MockRuleRouteService(vm_mock_rules)

    def evaluate_vm_job(body: EvaluateJobRequest) -> MockJobEvaluation:
        """Which rule the job would meet, and whether its host is registered; no job is
        created."""
        mock_rules = vm_mock_rules()
        if mock_rules is None:
            raise ProvisioningRouteError(
                503, "evaluate-job is only available when ACTIVE_PROFILES=mock"
            )
        hosts = require_composed(host_authority, "the host registry")
        params = VmJobParams(
            host_id=body.host,
            vm_action=body.vm_action,
            offering_mode="vm",
            vm_target=body.vm_target,
            ssh_pubkey=body.ssh_pubkey,
        )
        report = mock_rules.evaluate(
            dataclasses.asdict(params),
            host_id=params.host_id,
            host_lookup=hosts.get_host,
            required=("vm_action",),
        )
        return MockJobEvaluation(**report)

    return {
        "add_vm_mock_rule": rules.add,
        "list_vm_mock_rules": rules.list,
        "delete_vm_mock_rule": rules.delete,
        "resume_vm_mock_rule": rules.resume,
        "evaluate_vm_job": evaluate_vm_job,
    }
