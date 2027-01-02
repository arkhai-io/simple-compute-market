"""VM's operations of the compute provisioning service, as handlers by operation."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from vm_provisioning_adapter.controllers.hosts_controller import host_operation_handlers
from vm_provisioning_adapter.controllers.test_controller import mock_handlers
from vm_provisioning_adapter.controllers.vms_controller import vm_operation_handlers


def vm_handlers(
    *,
    vm_operations: Callable[[], Any],
    host_operations: Callable[[], Any],
    vm_runner: Callable[[], Any],
    host_authority: Callable[[], Any],
) -> dict[str, Callable[..., Any]]:
    """The handler of each operation VM contributes, by its ``operationId``: its VM
    operations, its host jobs and its mock's controls.

    Each argument resolves a collaborator per request, since the service builds its
    routes before startup composes them; a request that finds one not yet composed is
    refused as unavailable.
    """
    return {
        **vm_operation_handlers(vm_operations),
        **host_operation_handlers(host_operations),
        **mock_handlers(vm_runner=vm_runner, host_authority=host_authority),
    }
