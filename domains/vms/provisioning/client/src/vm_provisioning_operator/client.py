"""Typed VM methods over the compute provisioning client's transport.

The family client names no domain's routes. VM's operations and its host
capacity check and diagnostics are VM's, so these clients
wrap any transport offering ``authenticated_request`` -- the family's async or
sync client -- and name each route's declaration from ``routes``, the same
declarations the provisioning service assembles into the table its request
authentication reads. ``VmOperatorClient`` wraps an async transport and
``SyncVmOperatorClient`` a sync one, with identical method signatures.

Every route submits a job whose operation ID the service derives from the
request, so an exact retry passes the ``request_id`` of the request it repeats
and is answered with the job that request submitted.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Optional, Protocol

from compute_provisioning_contracts import JobSubmitResponse

from vm_provisioning_operator.models import CreateVmRequest, HostDiagnosticsRequest, VmActionRequest
from vm_provisioning_operator.routes import vm_route


class _Transport(Protocol):
    def authenticated_request(self, method: str, path: str, *args: Any, **kwargs: Any) -> Any: ...


_NO_BODY = object()


def _same(value: Any) -> Any:
    return value


@dataclass(frozen=True)
class _Call:
    operation: str
    method: str
    path: str
    body: Any = _NO_BODY
    query: Mapping[str, Any] | None = None
    parse: Callable[[Any], Any] = _same

    def arguments(self) -> tuple[tuple, dict[str, Any]]:
        args: tuple = (self.method, self.path)
        if self.body is not _NO_BODY:
            args += (self.body,)
        kwargs: dict[str, Any] = {"route": vm_route(self.operation)}
        if self.query:
            kwargs["query"] = self.query
        return args, kwargs


def _submitted(payload: Any) -> JobSubmitResponse:
    return JobSubmitResponse.model_validate(payload)


def _vm(operation: str, host: str, vm_name: str, body: Optional[VmActionRequest]) -> _Call:
    action = operation.removeprefix("provisioning_vm_").replace("_", "-")
    return _Call(
        operation,
        "POST",
        f"/api/v1/hosts/{host}/vms/{vm_name}/{action}",
        body or VmActionRequest(),
        parse=_submitted,
    )


def _create_vm(host: str, body: CreateVmRequest) -> _Call:
    return _Call("provisioning_vm_create", "POST", f"/api/v1/hosts/{host}/vms/", body, parse=_submitted)


def _list_vms(host: str, body: Optional[VmActionRequest]) -> _Call:
    query = (body or VmActionRequest()).model_dump(exclude_none=True)
    return _Call("provisioning_vm_list", "GET", f"/api/v1/hosts/{host}/vms/", query=query, parse=_submitted)


def _monitor_vm(host: str, vm_name: str) -> _Call:
    return _Call(
        "provisioning_vm_monitor", "GET", f"/api/v1/hosts/{host}/vms/{vm_name}/monitor", parse=_submitted
    )


def _check_capacity(host: str) -> _Call:
    return _Call("provisioning_host_capacity", "GET", f"/api/v1/hosts/{host}/capacity", parse=_submitted)


def _diagnose_host(host: str, management_unit: Optional[str]) -> _Call:
    # The request model refuses a unit that is not a systemd service unit name,
    # so an invalid one raises here and is never sent.
    query = HostDiagnosticsRequest(management_unit=management_unit).model_dump(exclude_none=True)
    return _Call(
        "provisioning_host_diagnostics",
        "GET",
        f"/api/v1/hosts/{host}/diagnostics",
        query=query,
        parse=_submitted,
    )


class VmOperatorClient:
    """VM's provisioning routes over an async signing transport."""

    def __init__(self, transport: _Transport) -> None:
        self._transport = transport

    async def _run(self, call: _Call, request_id: Optional[str]) -> Any:
        args, kwargs = call.arguments()
        return call.parse(
            await self._transport.authenticated_request(*args, request_id=request_id, **kwargs)
        )

    # VM operations.

    async def create_vm(
        self,
        host: str,
        body: CreateVmRequest,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return await self._run(_create_vm(host, body), request_id)

    async def list_vms(
        self,
        host: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return await self._run(_list_vms(host, body), request_id)

    async def start_vm(
        self,
        host: str,
        vm_name: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return await self._run(_vm("provisioning_vm_start", host, vm_name, body), request_id)

    async def shutdown_vm(
        self,
        host: str,
        vm_name: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return await self._run(_vm("provisioning_vm_shutdown", host, vm_name, body), request_id)

    async def reboot_vm(
        self,
        host: str,
        vm_name: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return await self._run(_vm("provisioning_vm_reboot", host, vm_name, body), request_id)

    async def destroy_vm(
        self,
        host: str,
        vm_name: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return await self._run(_vm("provisioning_vm_destroy", host, vm_name, body), request_id)

    async def undefine_vm(
        self,
        host: str,
        vm_name: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return await self._run(_vm("provisioning_vm_undefine", host, vm_name, body), request_id)

    async def monitor_vm(
        self,
        host: str,
        vm_name: str,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return await self._run(_monitor_vm(host, vm_name), request_id)

    async def reset_password(
        self,
        host: str,
        vm_name: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return await self._run(_vm("provisioning_vm_reset_password", host, vm_name, body), request_id)

    async def check_capacity(
        self,
        host: str,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return await self._run(_check_capacity(host), request_id)

    async def diagnose_host(
        self,
        host_id: str,
        management_unit: Optional[str] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        """Submit a host diagnostics job; ``HostDiagnostics.from_job_result``
        reads the succeeded job's result. The client does not wait on the job.

        Raises ``pydantic.ValidationError`` before sending for a
        ``management_unit`` that is not a systemd service unit name.
        """
        return await self._run(_diagnose_host(host_id, management_unit), request_id)


class SyncVmOperatorClient:
    """VM's provisioning routes over a sync signing transport."""

    def __init__(self, transport: _Transport) -> None:
        self._transport = transport

    def _run(self, call: _Call, request_id: Optional[str]) -> Any:
        args, kwargs = call.arguments()
        return call.parse(self._transport.authenticated_request(*args, request_id=request_id, **kwargs))

    # VM operations.

    def create_vm(
        self,
        host: str,
        body: CreateVmRequest,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return self._run(_create_vm(host, body), request_id)

    def list_vms(
        self,
        host: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return self._run(_list_vms(host, body), request_id)

    def start_vm(
        self,
        host: str,
        vm_name: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return self._run(_vm("provisioning_vm_start", host, vm_name, body), request_id)

    def shutdown_vm(
        self,
        host: str,
        vm_name: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return self._run(_vm("provisioning_vm_shutdown", host, vm_name, body), request_id)

    def reboot_vm(
        self,
        host: str,
        vm_name: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return self._run(_vm("provisioning_vm_reboot", host, vm_name, body), request_id)

    def destroy_vm(
        self,
        host: str,
        vm_name: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return self._run(_vm("provisioning_vm_destroy", host, vm_name, body), request_id)

    def undefine_vm(
        self,
        host: str,
        vm_name: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return self._run(_vm("provisioning_vm_undefine", host, vm_name, body), request_id)

    def monitor_vm(
        self,
        host: str,
        vm_name: str,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return self._run(_monitor_vm(host, vm_name), request_id)

    def reset_password(
        self,
        host: str,
        vm_name: str,
        body: Optional[VmActionRequest] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        return self._run(_vm("provisioning_vm_reset_password", host, vm_name, body), request_id)

    def check_capacity(self, host: str, *, request_id: Optional[str] = None) -> JobSubmitResponse:
        return self._run(_check_capacity(host), request_id)

    def diagnose_host(
        self,
        host_id: str,
        management_unit: Optional[str] = None,
        *,
        request_id: Optional[str] = None,
    ) -> JobSubmitResponse:
        """Submit a diagnostics job for the host and return the submitted job.

        The client does not wait on the job; ``HostDiagnostics.from_job_result``
        reads the succeeded job's result. ``management_unit`` names one more
        systemd service to report. Raises ``pydantic.ValidationError`` before
        sending for a ``management_unit`` that is not a systemd service unit name.

        See ``VmOperatorClient.diagnose_host``.
        """
        return self._run(_diagnose_host(host_id, management_unit), request_id)


__all__ = ["SyncVmOperatorClient", "VmOperatorClient"]
