"""The handlers of the administrator's VM operations, each scoped to a KVM host.

``host`` is the host's Ansible inventory alias and ``vm_name`` the VM's libvirt domain
name. Each submits an Ansible job and answers with its ID.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from compute_provisioning.hosts.service import HostNotFoundError
from compute_provisioning.route_errors import ProvisioningRouteError, require_composed
from compute_provisioning_contracts import JobSubmitResponse
from fastapi import Depends, Request

from vm_provisioning_adapter.controllers.operation_ids import request_operation_id
from vm_provisioning_adapter.models.vm_request_model import CreateVmRequest, VmActionRequest
from vm_provisioning_adapter.services.vm_operations_service import VmOperationsService

#: The action each operation on one VM submits. It is part of the submitted job's
#: operation ID, so a repeat of a request finds the job the first submitted.
_ACTIONS = {
    "start_vm": "start",
    "shutdown_vm": "shutdown",
    "reboot_vm": "reboot",
    "destroy_vm": "destroy",
    "undefine_vm": "undefine",
    "reset_password": "reset_password",
}


async def _submitted(submission: Awaitable[JobSubmitResponse]) -> JobSubmitResponse:
    """A submitted job's response; an unregistered host is not found.

    Every job is refused at submission when its host is not registered, rather
    than accepted and failed when it runs.
    """
    try:
        return await submission
    except HostNotFoundError as exc:
        raise ProvisioningRouteError(404, str(exc)) from exc


def vm_operation_handlers(
    vm_operations: Callable[[], VmOperationsService | None],
) -> dict[str, Callable[..., Any]]:
    """VM operations by ``operationId``, over the service ``vm_operations`` resolves per
    request."""

    def operations() -> VmOperationsService:
        return require_composed(vm_operations, "VM operations")

    def act(request: Request, action: str, host: str, vm_name: str, body: VmActionRequest) -> Awaitable:
        return _submitted(
            operations().submit_action(
                action=action,
                host=host,
                vm_name=vm_name,
                body=body,
                operation_id=request_operation_id(request, action=action, host=host, vm_name=vm_name),
            )
        )

    async def create_vm(request: Request, host: str, body: CreateVmRequest) -> JobSubmitResponse:
        return await _submitted(
            operations().create_vm(
                host=host,
                body=body,
                operation_id=request_operation_id(request, action="create", host=host),
            )
        )

    async def list_vms(
        request: Request, host: str, body: Annotated[VmActionRequest, Depends()]
    ) -> JobSubmitResponse:
        return await _submitted(
            operations().list_vms(
                host=host,
                body=body,
                operation_id=request_operation_id(request, action="list", host=host),
            )
        )

    async def monitor_vm(
        request: Request, host: str, vm_name: str, body: Annotated[VmActionRequest, Depends()]
    ) -> JobSubmitResponse:
        return await act(request, "monitor", host, vm_name, body)

    def submitting(action: str) -> Callable[..., Awaitable[JobSubmitResponse]]:
        async def submit(
            request: Request, host: str, vm_name: str, body: VmActionRequest
        ) -> JobSubmitResponse:
            return await act(request, action, host, vm_name, body)

        return submit

    return {
        "create_vm": create_vm,
        "list_vms": list_vms,
        "monitor_vm": monitor_vm,
        **{operation: submitting(action) for operation, action in _ACTIONS.items()},
    }
