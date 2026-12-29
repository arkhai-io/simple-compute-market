"""Host import's handler, over a host registry the service has or has not composed.

Unit: the handler is called directly, with no application.
"""

from __future__ import annotations

from io import BytesIO

import pytest
from compute_provisioning.route_errors import ProvisioningRouteError
from starlette.datastructures import UploadFile

from compute_provisioning_ansible.handlers import host_import_handlers

_INVENTORY = b"[kvm_hosts]\nkvm1  ansible_host=192.0.2.10  ansible_user=root  ansible_ssh_private_key_file=/keys/id\n"


async def test_an_import_is_unavailable_until_the_host_registry_is_composed():
    handler = host_import_handlers(lambda: None)["import_hosts"]

    with pytest.raises(ProvisioningRouteError) as refused:
        await handler(file=UploadFile(BytesIO(_INVENTORY)))

    assert refused.value.status_code == 503


async def test_an_import_reads_the_uploaded_file_into_the_registry_composed_by_then():
    class Hosts:
        def apply_inventory(self, entries):
            self.applied = list(entries)
            return []

    composed: list[Hosts] = []
    handler = host_import_handlers(lambda: composed[0] if composed else None)["import_hosts"]
    composed.append(Hosts())

    response = await handler(file=UploadFile(BytesIO(_INVENTORY)))

    assert [entry.host_id for entry in composed[0].applied] == ["kvm1"]
    assert response.total == 0
