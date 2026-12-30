"""VM's handlers by operation, over collaborators the service has or has not composed.

Unit: the handlers are called directly, with no application.
"""

from __future__ import annotations

import inspect
from unittest.mock import AsyncMock, MagicMock

import pytest
from compute_provisioning.hosts.service import HostNotFoundError
from compute_provisioning.route_errors import ProvisioningRouteError
from compute_provisioning_ansible import MockAnsibleRunner
from compute_provisioning_contracts import JobSubmitResponse, MockRuleCreate
from starlette.requests import Request
from vm_provisioning_adapter.handlers import vm_handlers
from vm_provisioning_adapter.models.host_diagnostics_model import HostDiagnosticsRequest
from vm_provisioning_adapter.models.system_model import EvaluateJobRequest
from vm_provisioning_adapter.models.vm_request_model import CreateVmRequest, VmActionRequest
from vm_provisioning_adapter.services.host_operations_service import HostOperationsService
from vm_provisioning_adapter.services.mock_output import vm_mock_output
from vm_provisioning_adapter.services.vm_operations_service import VmOperationsService

#: What each handler takes beside the request, by its operation.
VM_ARGUMENTS = {
    "create_vm": {"body": CreateVmRequest.model_construct()},
    "list_vms": {"body": VmActionRequest()},
    **{
        operation: {"vm_name": "vm-1", "body": VmActionRequest()}
        for operation in (
            "monitor_vm",
            "start_vm",
            "shutdown_vm",
            "reboot_vm",
            "destroy_vm",
            "undefine_vm",
            "reset_password",
        )
    },
}
HOST_ARGUMENTS = {
    "check_capacity": {"body": VmActionRequest()},
    "diagnose_host": {"body": HostDiagnosticsRequest()},
}
MOCK_ARGUMENTS = {
    "add_vm_mock_rule": {"request": MockRuleCreate(rule_id="rule-1")},
    "list_vm_mock_rules": {},
    "delete_vm_mock_rule": {"rule_id": "rule-1"},
    "resume_vm_mock_rule": {"rule_id": "rule-1"},
    "evaluate_vm_job": {"body": EvaluateJobRequest(host="kvm1", vm_action="create")},
}


def _handlers(**composed):
    """VM's handlers, each collaborator not in ``composed`` not yet composed."""
    names = ("vm_operations", "host_operations", "vm_runner", "host_authority")
    return vm_handlers(**{name: lambda name=name: composed.get(name) for name in names})


def _request() -> Request:
    """A request the admission core did not admit, whose job has no operation ID."""
    return Request({"type": "http", "state": {}})


async def _answer(handler, **arguments):
    answer = handler(**arguments)
    return await answer if inspect.isawaitable(answer) else answer


def test_each_operation_has_a_handler():
    assert set(_handlers()) == {*VM_ARGUMENTS, *HOST_ARGUMENTS, *MOCK_ARGUMENTS}


@pytest.mark.parametrize("operation", [*VM_ARGUMENTS, *HOST_ARGUMENTS])
async def test_a_job_is_unavailable_until_its_service_is_composed(operation):
    arguments = (VM_ARGUMENTS | HOST_ARGUMENTS)[operation]

    with pytest.raises(ProvisioningRouteError) as refused:
        await _answer(_handlers()[operation], request=_request(), host="kvm1", **arguments)

    assert refused.value.status_code == 503


@pytest.mark.parametrize("operation", MOCK_ARGUMENTS)
async def test_the_mocks_controls_are_unavailable_when_vm_jobs_run_on_no_mock(operation):
    with pytest.raises(ProvisioningRouteError) as refused:
        await _answer(_handlers(vm_runner=object())[operation], **MOCK_ARGUMENTS[operation])

    assert refused.value.status_code == 503


async def test_a_dry_run_is_unavailable_until_the_host_registry_is_composed():
    handlers = _handlers(vm_runner=MockAnsibleRunner(default_output=vm_mock_output))

    with pytest.raises(ProvisioningRouteError) as refused:
        await _answer(handlers["evaluate_vm_job"], **MOCK_ARGUMENTS["evaluate_vm_job"])

    assert refused.value.status_code == 503


@pytest.mark.parametrize(
    ("operation", "action"),
    [
        ("monitor_vm", "monitor"),
        ("start_vm", "start"),
        ("shutdown_vm", "shutdown"),
        ("reboot_vm", "reboot"),
        ("destroy_vm", "destroy"),
        ("undefine_vm", "undefine"),
        ("reset_password", "reset_password"),
    ],
)
async def test_each_operation_on_a_vm_submits_its_own_action(operation, action):
    submitted = JobSubmitResponse.model_construct()
    service = MagicMock(spec=VmOperationsService)
    service.submit_action = AsyncMock(return_value=submitted)

    answer = await _answer(
        _handlers(vm_operations=service)[operation],
        request=_request(),
        host="kvm1",
        **VM_ARGUMENTS[operation],
    )

    assert answer is submitted
    service.submit_action.assert_awaited_once_with(
        action=action,
        host="kvm1",
        vm_name="vm-1",
        body=VM_ARGUMENTS[operation]["body"],
        operation_id=None,
    )


@pytest.mark.parametrize(
    ("operation", "collaborator", "service_class", "method"),
    [
        ("create_vm", "vm_operations", VmOperationsService, "create_vm"),
        ("list_vms", "vm_operations", VmOperationsService, "list_vms"),
        ("start_vm", "vm_operations", VmOperationsService, "submit_action"),
        ("check_capacity", "host_operations", HostOperationsService, "check_capacity"),
        ("diagnose_host", "host_operations", HostOperationsService, "diagnose"),
    ],
)
async def test_a_job_on_an_unregistered_host_is_not_found(
    operation, collaborator, service_class, method
):
    service = MagicMock(spec=service_class)
    setattr(service, method, AsyncMock(side_effect=HostNotFoundError("kvm1")))

    with pytest.raises(ProvisioningRouteError) as refused:
        await _answer(
            _handlers(**{collaborator: service})[operation],
            request=_request(),
            host="kvm1",
            **(VM_ARGUMENTS | HOST_ARGUMENTS)[operation],
        )

    assert refused.value.status_code == 404
