"""Provisioning client contract guardrails owned by the service test suite.

The compute provisioning client distribution is the family's authoritative
inter-service client, and VM and the Ansible implementation extend it over its
transport, as the family's mock-rule client does for each domain's mount. None
keeps contract-validation machinery of its own, so the service suite owns the
guardrail that each async and sync pair exposes the same public operations
with the same signatures. Behaviour through the real routes is the
integration suite's.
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
from compute_provisioning_ansible.host_import import (
    AnsibleHostImportClient,
    SyncAnsibleHostImportClient,
)
from vm_provisioning_operator import SyncVmOperatorClient, VmOperatorClient


def _public_methods(cls: type) -> dict[str, inspect.Signature]:
    return {
        name: inspect.signature(value)
        for name, value in vars(cls).items()
        if not name.startswith("_") and callable(value)
    }


@pytest.mark.parametrize(
    ("async_client", "sync_client"),
    [
        (ComputeProvisioningClient, SyncComputeProvisioningClient),
        (MockRuleClient, SyncMockRuleClient),
        (VmOperatorClient, SyncVmOperatorClient),
        (AnsibleHostImportClient, SyncAnsibleHostImportClient),
    ],
    ids=["family", "mock-rules", "vm", "ansible-host-import"],
)
def test_async_and_sync_clients_have_matching_public_operations_and_signatures(
    async_client, sync_client
) -> None:
    async_methods = _public_methods(async_client)
    sync_methods = _public_methods(sync_client)

    assert set(async_methods) == set(sync_methods)
    assert async_methods == sync_methods
