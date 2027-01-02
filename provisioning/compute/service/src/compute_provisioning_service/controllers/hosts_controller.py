"""The handlers of the host registry's operations, over ``HostRouteService``.

Host import, which reads an Ansible inventory, is the Ansible implementation's; a domain's
own host operations, such as VM's capacity check, are its adapter's.
"""

from __future__ import annotations

from compute_provisioning.hosts.route_service import HostRouteService
from compute_provisioning.route_errors import require_composed
from compute_provisioning_contracts import (
    ConnectivityResult,
    HostCreate,
    HostDefinitionsImportRequest,
    HostDefinitionsImportResponse,
    HostKeyCaptureRequest,
    HostKeyCaptureResponse,
    HostListResponse,
    HostResponse,
    HostUpdate,
)
from fastapi import Response

from compute_provisioning_service import container as _container_module


def _service() -> HostRouteService:
    return HostRouteService(
        require_composed(lambda: _container_module.resolved_host_authority, "the host registry"),
        require_composed(
            lambda: _container_module.resolved_connectivity_probes, "the connectivity probes"
        ),
        require_composed(lambda: _container_module.resolved_host_key_probes, "the host key probes"),
    )


def list_hosts(search: str | None = None, include_disabled: bool = False) -> HostListResponse:
    return _service().list_hosts(search=search, include_disabled=include_disabled)


def register_host(body: HostCreate) -> HostResponse:
    return _service().register_host(body)


def export_hosts() -> Response:
    return Response(content=_service().export_definitions(), media_type="application/yaml")


def import_host_definitions(body: HostDefinitionsImportRequest) -> HostDefinitionsImportResponse:
    return _service().import_definitions(body)


def get_host(host: str) -> HostResponse:
    return _service().get_host(host)


def update_host(host: str, body: HostUpdate) -> HostResponse:
    return _service().update_host(host, body)


def enable_host(host: str) -> HostResponse:
    return _service().set_enabled(host, True)


def disable_host(host: str) -> HostResponse:
    return _service().set_enabled(host, False)


async def check_connectivity(host: str) -> ConnectivityResult:
    return await _service().check_connectivity(host)


async def capture_host_key(host: str, body: HostKeyCaptureRequest) -> HostKeyCaptureResponse:
    return await _service().capture_host_key(host, body)
