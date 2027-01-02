"""No host write declares capacity, through its client.

A host describes how to reach a machine and sells nothing: neither an INI
import through ``POST /api/v1/hosts/import``, nor a host definitions document
applied at startup or through its import route, nor a create or update through
the individual host API
creates a capacity declaration, whatever pool the host is placed in. An
inventory line still
carrying ``gpus=`` and ``gpu_model=`` registers its host with those variables
ignored. The operator's client lists the declarations, and a storefront's reads the
resource-pool projection.
"""

from __future__ import annotations

from types import SimpleNamespace

from compute_provisioning_ansible import ssh_connection
from compute_provisioning_contracts import HostCreate, HostUpdate
from sqlalchemy import text

from compute_provisioning_service import app_runtime

from .test_capacity_api import CapacityApi, capacity  # noqa: F401
from .conftest import stated

_INI = (
    "[kvm_hosts]\n"
    "kvm1  ansible_host=10.0.0.1  ansible_user=ubuntu  "
    "ansible_ssh_private_key_file=/keys/id  pool_id=default\n"
    "kvm2  ansible_host=10.0.0.2  ansible_user=ubuntu  "
    "ansible_ssh_private_key_file=/keys/id\n"
)

_HOST_DOCUMENT = """
hosts:
  - host_id: kvm1
    pool_id: default
    connection:
      kind: ssh
      version: 3
      public: {ssh_host: 10.0.0.1, ssh_user: ubuntu, key_path: /keys/id}
  - host_id: kvm2
    connection:
      kind: ssh
      version: 3
      public: {ssh_host: 10.0.0.2, ssh_user: ubuntu, key_path: /keys/id}
"""


async def _declared(capacity: CapacityApi) -> list[dict]:
    return await capacity.resources()


async def _projected(capacity: CapacityApi) -> list[str]:
    projection = await capacity.site.resource_pool_projection()
    return [
        resource["physical_resource_id"]
        for pool in projection["resource_pools"]
        for resource in pool["resources"]
    ]


async def test_an_ini_import_declares_nothing(client_and_queue, capacity: CapacityApi):
    client, _ = client_and_queue

    imported = await client.operator.import_hosts(("inventory.ini", _INI.encode()), ssh_key_type="path")

    hosts = {host.host_id: host for host in imported.hosts}
    assert (hosts["kvm1"].pool_id, hosts["kvm2"].pool_id) == ("default", None)
    assert await _declared(capacity) == []
    assert await _projected(capacity) == []


async def test_an_inventory_line_carrying_gpu_variables_records_nothing_for_them(
    client_and_queue, capacity: CapacityApi, session_factory
):
    """``gpus=8 gpu_model=H200`` are ignored like any variable the parser does
    not read: the host is registered from its connection fields and its pool,
    and nothing is recorded or declared for them. The typed client parses every
    response through ``HostResponse``, so the stored row is what shows nothing
    was recorded."""
    client, _ = client_and_queue

    imported = await client.operator.import_hosts(
        ("inventory.ini", "[kvm_hosts]\n"
        "kvm1  ansible_host=10.0.0.1  ansible_user=ubuntu  "
        "ansible_ssh_private_key_file=/keys/id  gpus=8  gpu_model=H200  pool_id=default\n".encode()),
        ssh_key_type="path",
    )

    (host,) = imported.hosts
    assert (host.host_id, host.pool_id) == ("kvm1", "default")
    assert host.connection.public["ssh_host"] == "10.0.0.1"
    with session_factory() as db:
        stored = db.execute(
            text("SELECT * FROM hosts WHERE host_id = 'kvm1'")
        ).mappings().one()
    assert not {"gpu_count", "gpu_model"} & set(stored)
    assert await _declared(capacity) == []
    assert await _projected(capacity) == []


async def test_a_host_definitions_document_applied_at_startup_declares_nothing(
    client_and_queue, capacity: CapacityApi, monkeypatch, tmp_path
):
    """The host definitions step the service runs at startup, over the
    harness's host authority. The step reads the module's settings object, so
    the test gives it one naming the mounted document, as
    ``host_definitions_path`` does."""
    client, _ = client_and_queue
    document = tmp_path / "host-definitions.yaml"
    document.write_text(_HOST_DOCUMENT, encoding="utf-8")
    monkeypatch.setattr(
        app_runtime,
        "settings",
        SimpleNamespace(resolved_host_definitions_path=document),
    )

    app_runtime.import_host_definitions_if_configured()

    listed = await client.operator.list_hosts(include_disabled=True)
    assert {host.host_id: host.pool_id for host in listed.hosts} == {
        "kvm1": "default",
        "kvm2": None,
    }
    assert await _declared(capacity) == []
    assert await _projected(capacity) == []


async def test_a_host_definitions_document_imported_through_the_api_declares_nothing(
    client_and_queue, capacity: CapacityApi
):
    client, _ = client_and_queue

    imported = await client.operator.import_host_definitions({"yaml_text": _HOST_DOCUMENT})

    assert imported.applied is True
    assert sorted(imported.diff.created) == ["kvm1", "kvm2"]
    assert await _declared(capacity) == []
    assert await _projected(capacity) == []


async def test_creating_or_updating_a_host_through_the_api_declares_nothing(
    client_and_queue, capacity: CapacityApi
):
    client, _ = client_and_queue

    await client.operator.register_host(stated(HostCreate(
        host_id="kvm1",
        connection=ssh_connection(ssh_host="10.0.0.1", ssh_user="ubuntu", key_path="/keys/id"),
        pool_id="default",
    )))
    assert await _declared(capacity) == []

    await client.operator.update_host("kvm1", stated(HostUpdate(enabled=False)))

    assert await _declared(capacity) == []
    assert await _projected(capacity) == []


async def test_a_declared_host_keeps_its_declaration_whatever_its_inventory_says(
    client_and_queue, capacity: CapacityApi
):
    """The operator's declaration is the only statement of what sells: a
    re-import changing the host's entry leaves it unchanged."""
    client, _ = client_and_queue
    await client.operator.import_hosts(("inventory.ini", _INI.encode()), ssh_key_type="path")
    await capacity.register("kvm1-gpus", pool_id="default", total_units=2, host_id="kvm1")

    await client.operator.import_hosts(
        ("inventory.ini", _INI.replace("10.0.0.1", "10.0.0.99").encode()), ssh_key_type="path"
    )

    (declared,) = await _declared(capacity)
    assert (declared["resource_id"], declared["capacity"]) == ("kvm1-gpus", {"gpu_count": 2})
    kvm1 = await client.operator.get_host("kvm1")
    assert kvm1.connection.public["ssh_host"] == "10.0.0.99"
