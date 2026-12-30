"""The handlers of VM's host jobs: the capacity check and host diagnostics.

The host registry's own operations are the compute family's, handled by the provisioning
service.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from compute_provisioning.hosts.service import HostNotFoundError
from compute_provisioning.route_errors import ProvisioningRouteError, require_composed
from compute_provisioning_contracts import JobSubmitResponse
from fastapi import Depends, Query, Request

from vm_provisioning_adapter.controllers.operation_ids import request_operation_id
from vm_provisioning_adapter.models.host_diagnostics_model import HostDiagnosticsRequest
from vm_provisioning_adapter.models.vm_request_model import VmActionRequest
from vm_provisioning_adapter.services.host_operations_service import HostOperationsService


def host_operation_handlers(
    host_operations: Callable[[], HostOperationsService | None],
) -> dict[str, Callable[..., Any]]:
    """VM's host jobs by ``operationId``, over the service ``host_operations`` resolves per
    request."""

    def operations() -> HostOperationsService:
        return require_composed(host_operations, "VM host operations")

    async def check_capacity(
        request: Request, host: str, body: Annotated[VmActionRequest, Depends()]
    ) -> JobSubmitResponse:
        try:
            return await operations().check_capacity(
                host=host,
                body=body,
                operation_id=request_operation_id(request, action="check", host=host),
            )
        except HostNotFoundError as exc:
            raise ProvisioningRouteError(404, f"Host '{host}' not found") from exc

    async def diagnose_host(
        request: Request,
        host: str,
        # A query model, so the request model's own refusal of a unit name is
        # answered as 422 like any malformed parameter.
        body: Annotated[HostDiagnosticsRequest, Query()],
    ) -> JobSubmitResponse:
        try:
            return await operations().diagnose(
                host=host,
                body=body,
                operation_id=request_operation_id(request, action="diagnose", host=host),
            )
        except HostNotFoundError as exc:
            raise ProvisioningRouteError(404, f"Host '{host}' not found") from exc

    return {handler.__name__: handler for handler in (check_capacity, diagnose_host)}
