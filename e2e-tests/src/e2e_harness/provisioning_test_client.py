"""The provisioning service's ``/test/*`` controls, as the scenarios step them.

Test infrastructure only: the service has these routes only while ``ACTIVE_PROFILES``
includes ``mock``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from compute_provisioning_client import ComputeProvisioningClient
from compute_provisioning_contracts import MockJobEvaluation, MockRuleCreate, MockRuleView

#: What a long poll's request is given beyond the wait it asks the service for, so the
#: service answers that its wait ran out before the request itself times out.
_LONG_POLL_ALLOWANCE_SECONDS = 5.0


class MockRules:
    """One domain's mock rules: its operations of the client, under one name in each domain."""

    def __init__(
        self,
        *,
        add: Callable[..., Any],
        list_all: Callable[..., Any],
        delete: Callable[..., Any],
        resume: Callable[..., Any],
        evaluate: Callable[..., Any],
    ) -> None:
        self._add = add
        self._list_all = list_all
        self._delete = delete
        self._resume = resume
        self._evaluate = evaluate

    def add_rule(self, rule: MockRuleCreate) -> None:
        self._add(rule.model_dump(mode="json", exclude_unset=True))

    def list_rules(self) -> list[MockRuleView]:
        return [MockRuleView.model_validate(rule.to_dict()) for rule in self._list_all()]

    def delete_rule(self, rule_id: str) -> None:
        self._delete(rule_id)

    def resume_rule(self, rule_id: str) -> None:
        self._resume(rule_id)

    def evaluate_job(self, job: Mapping[str, Any]) -> MockJobEvaluation:
        return MockJobEvaluation.model_validate(self._evaluate(dict(job)).to_dict())


class ProvisioningTestClient:
    """The mock rules of each domain, and the wait for every job to end, over ``client``,
    which signs as the service's administrator."""

    def __init__(self, client: ComputeProvisioningClient) -> None:
        self._client = client
        self.vm_rules = MockRules(
            add=client.add_vm_mock_rule_sync,
            list_all=client.list_vm_mock_rules_sync,
            delete=client.delete_vm_mock_rule_sync,
            resume=client.resume_vm_mock_rule_sync,
            evaluate=client.evaluate_vm_job_sync,
        )
        self.bare_metal_rules = MockRules(
            add=client.add_bare_metal_mock_rule_sync,
            list_all=client.list_bare_metal_mock_rules_sync,
            delete=client.delete_bare_metal_mock_rule_sync,
            resume=client.resume_bare_metal_mock_rule_sync,
            evaluate=client.evaluate_bare_metal_job_sync,
        )

    def drain(self, *, timeout: float = 60.0) -> None:
        """Wait, up to ``timeout`` seconds, until every job has ended."""

        self._client.drain_jobs_sync(
            timeout=timeout, _request_timeout=timeout + _LONG_POLL_ALLOWANCE_SECONDS
        )
