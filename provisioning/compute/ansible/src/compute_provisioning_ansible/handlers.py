"""Host import from an Ansible inventory, as the handler of its operation."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from compute_provisioning.hosts.service import HostAuthority
from compute_provisioning.route_errors import require_composed
from compute_provisioning_contracts import HostListResponse
from fastapi import Form, UploadFile

from .host_import import AnsibleHostImportRouteService


def host_import_handlers(
    host_authority: Callable[[], HostAuthority | None],
) -> dict[str, Callable[..., Any]]:
    """The import's handler by its ``operationId``, over the host registry
    ``host_authority`` resolves per request."""

    async def import_hosts(
        file: UploadFile, ssh_key_type: Annotated[str, Form()] = "path"
    ) -> HostListResponse:
        service = AnsibleHostImportRouteService(require_composed(host_authority, "the host registry"))
        return service.import_hosts(await file.read(), ssh_key_type)

    return {"import_hosts": import_hosts}
