"""The family's mock-rule client signs from a mount and returns the family's models.

The doubled authority admits each request against a table assembled from the
mount's declarations, as the provisioning service does, so a request it admits
was signed over that route's operation, and its resource exactly where the route
has one. Every signer seed
here (a repeated byte) is a deterministic development key that must never be
used on a public network.
"""

from __future__ import annotations

import inspect

import pytest
from compute_provisioning_client import (
    ComputeProvisioningClient,
    MockRuleClient,
    SyncComputeProvisioningClient,
    SyncMockRuleClient,
)
from compute_provisioning_contracts import (
    MockJobEvaluation,
    MockRouteMount,
    MockRuleAdded,
    MockRuleCreate,
    MockRuleDeleted,
    MockRuleResumed,
    MockRuleView,
    assemble_provisioning_route_table,
)
from doubled_authority import DoubledAuthority
from market_identity import Ed25519Signer, TrustedIdentitySet

_CALLER = Ed25519Signer(b"\x41" * 32)
_AUTHORITY = Ed25519Signer(b"\x42" * 32)

_VM = MockRouteMount("/test", "provisioning_test")
_BARE_METAL = MockRouteMount("/test/bare-metal", "provisioning_test_bare_metal")

_VIEW = {
    "rule_id": "gate",
    "match": {"action": "grant"},
    "pause_before_result": True,
    "fail_with": None,
    "result_stdout": False,
    "paused": True,
    "waiting": 0,
}

# What the service answers, by the action each route performs.
_ANSWERS = {
    "rule_add": {"rule_id": "gate", "status": "added"},
    "rules_list": [_VIEW],
    "rule_delete": {"rule_id": "gate", "deleted": True},
    "rule_resume": {"rule_id": "gate", "resumed": True},
    "job_evaluate": {
        "params_valid": True,
        "host_exists": True,
        "rule_matched": "gate",
        "would_pause": True,
        "errors": [],
    },
}


def _authority(mount: MockRouteMount) -> DoubledAuthority:
    """A provisioning service serving only ``mount``'s routes."""

    actions = {mount.operation(action): action for action in _ANSWERS}
    return DoubledAuthority(
        _AUTHORITY,
        _CALLER,
        table=assemble_provisioning_route_table(mount.route_declarations()),
        answer=lambda admission: _ANSWERS[actions[admission.verified.operation]],
    )


def _seen(service: DoubledAuthority) -> list[tuple[str, str, str, str | None, bool]]:
    """Each admitted request's method, path, operation and resource, and whether
    it carried ``Market-Resource``."""

    return [
        (
            admission.request.method,
            admission.request.url.path,
            admission.verified.operation,
            admission.verified.resource,
            "Market-Resource" in admission.request.headers,
        )
        for admission in service.admitted
    ]


def _expected(mount: MockRouteMount) -> list[tuple[str, str, str, str | None, bool]]:
    return [
        ("POST", mount.rules_path(), mount.operation("rule_add"), None, False),
        ("GET", mount.rules_path(), mount.operation("rules_list"), None, False),
        ("DELETE", mount.rule_path("gate"), mount.operation("rule_delete"), "gate", True),
        ("POST", mount.rule_resume_path("gate"), mount.operation("rule_resume"), "gate", True),
        ("POST", mount.evaluate_path(), mount.operation("job_evaluate"), None, False),
    ]


def _assert_answers(added, listed, deleted, resumed, evaluated) -> None:
    assert added == MockRuleAdded(rule_id="gate", status="added")
    assert listed == [MockRuleView.model_validate(_VIEW)]
    assert deleted == MockRuleDeleted(rule_id="gate", deleted=True)
    assert resumed == MockRuleResumed(rule_id="gate", resumed=True)
    assert evaluated == MockJobEvaluation.model_validate(_ANSWERS["job_evaluate"])


@pytest.mark.parametrize("mount", (_VM, _BARE_METAL), ids=("vm", "bare-metal"))
@pytest.mark.asyncio
async def test_the_async_client_signs_each_route_of_its_mount(mount) -> None:
    service = _authority(mount)
    async with ComputeProvisioningClient(
        "http://provisioner",
        signer=_CALLER,
        caller_role="admin",
        expected_authorities=TrustedIdentitySet(identities=(_AUTHORITY.identity,)),
        transport=service.transport,
    ) as transport:
        rules = MockRuleClient(transport, mount)
        answers = (
            await rules.add_rule(MockRuleCreate(rule_id="gate", pause_before_result=True)),
            await rules.list_rules(),
            await rules.delete_rule("gate"),
            await rules.resume_rule("gate"),
            await rules.evaluate_job({"host": "h1", "action": "grant"}),
        )

    assert _seen(service) == _expected(mount)
    _assert_answers(*answers)


@pytest.mark.parametrize("mount", (_VM, _BARE_METAL), ids=("vm", "bare-metal"))
def test_the_sync_client_signs_each_route_of_its_mount(mount) -> None:
    service = _authority(mount)
    transport = SyncComputeProvisioningClient(
        "http://provisioner",
        signer=_CALLER,
        caller_role="admin",
        expected_authorities=TrustedIdentitySet(identities=(_AUTHORITY.identity,)),
        transport=service.transport,
    )
    try:
        rules = SyncMockRuleClient(transport, mount)
        answers = (
            rules.add_rule(MockRuleCreate(rule_id="gate", pause_before_result=True)),
            rules.list_rules(),
            rules.delete_rule("gate"),
            rules.resume_rule("gate"),
            rules.evaluate_job({"host": "h1", "action": "grant"}),
        )
    finally:
        transport.close()

    assert _seen(service) == _expected(mount)
    _assert_answers(*answers)


def _public_methods(cls: type) -> dict[str, inspect.Signature]:
    return {
        name: inspect.signature(value)
        for name, value in vars(cls).items()
        if not name.startswith("_") and callable(value)
    }


def test_the_async_and_sync_clients_have_the_same_operations() -> None:
    assert _public_methods(MockRuleClient) == _public_methods(SyncMockRuleClient)
