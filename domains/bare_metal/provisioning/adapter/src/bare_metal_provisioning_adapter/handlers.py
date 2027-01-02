"""Bare metal's operations of the compute provisioning service, as handlers by operation.

Its mock's controls are the whole of them: its leases are the family's, and access is
granted only through fulfillment. Rules added here match bare-metal access jobs only.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from arkhai_bare_metal import BARE_METAL_ACCESS_ACTIONS
from compute_provisioning.jobs.executor_mock import MockRuleRouteService, MockRuleSet
from compute_provisioning.route_errors import ProvisioningRouteError, require_composed
from compute_provisioning_contracts import MockJobEvaluation
from pydantic import BaseModel, ConfigDict, Field


class BareMetalEvaluateJobRequest(BaseModel):
    """A bare-metal job, as its stored parameters name it, to dry-run."""

    model_config = ConfigDict(strict=True)

    host: str = Field(min_length=1)
    action: str = Field(min_length=1)
    physical_host_id: str | None = None
    escrow_uid: str | None = None


def bare_metal_handlers(
    *,
    mock_executor: Callable[[], Any],
    host_authority: Callable[[], Any],
) -> dict[str, Callable[..., Any]]:
    """The handler of each operation bare metal contributes, by its ``operationId``.

    ``mock_executor`` resolves this adapter's mock runner, ``None`` outside the
    mock profile; ``host_authority`` resolves the host registry a dry run
    checks the host against. Both are read per request, since the service builds its
    routes before startup composes them.
    """

    def mock_rules() -> MockRuleSet | None:
        mock = mock_executor()
        return mock.rules if mock is not None else None

    rules = MockRuleRouteService(mock_rules)

    def evaluate_bare_metal_job(body: BareMetalEvaluateJobRequest) -> MockJobEvaluation:
        active = mock_rules()
        if active is None:
            raise ProvisioningRouteError(
                503, "the bare-metal mock executor is not active (ACTIVE_PROFILES != mock)"
            )
        hosts = require_composed(host_authority, "the host registry")
        # Shaped as a submitted job's stored parameters, which rules match.
        params = {
            "action": body.action,
            "host_id": body.host,
            "physical_host_id": body.physical_host_id,
            "escrow_uid": body.escrow_uid,
        }
        report = active.evaluate(params, host_id=body.host, host_lookup=hosts.get_host)
        if body.action not in BARE_METAL_ACCESS_ACTIONS:
            report["errors"].append(
                f"action must be one of {', '.join(BARE_METAL_ACCESS_ACTIONS)}"
            )
            report["params_valid"] = False
        return MockJobEvaluation(**report)

    return {
        "add_bare_metal_mock_rule": rules.add,
        "list_bare_metal_mock_rules": rules.list,
        "delete_bare_metal_mock_rule": rules.delete,
        "resume_bare_metal_mock_rule": rules.resume,
        "evaluate_bare_metal_job": evaluate_bare_metal_job,
    }
