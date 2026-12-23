"""The maintenance read's verdicts against the running service.

The read a host's or relay's preparation makes runs through the canonical typed
client, signed as the administrator, and the host's and relay's states are set
through the same client. Relay port leases are written through the service's
allocator over its database, since a lease recording no host, which the read must
refuse on, is one no route creates. Addresses are documentation placeholders.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from compute_provisioning.relays import RelayPortAllocator
from compute_provisioning_ansible import ssh_connection
from compute_provisioning_client import ComputeProvisioningError
from compute_provisioning_client.maintenance_read import host_verdict, relay_verdict
from compute_provisioning_contracts import HostCreate, RelayCreate
from compute_provisioning_service import container as _container_module

RELAY = "maintenance-relay"
ADDR = "relay.example.com"
PORT = 7000
HOST = "maintenance-host"


async def _register(clients):
    await clients.family.create_relay(RelayCreate(
        id=RELAY, relay_addr=ADDR, relay_port=PORT,
        vm_port_range_start=6100, vm_port_range_count=10,
        token="fixture-admission-token",
    ))
    await clients.family.register_host(HostCreate(
        host_id=HOST,
        connection=ssh_connection(ssh_host="192.0.2.40", key_path="/keys/id"),
    ))


def _allocator() -> RelayPortAllocator:
    return RelayPortAllocator(_container_module.resolved_session_factory)


def _lease(owner: str, host_id: str | None, relay_id: str = RELAY):
    return _allocator().allocate(
        relay_id=relay_id, owner_kind="reservation", owner_id=owner,
        lease_ends_at=datetime.now(timezone.utc) + timedelta(hours=1),
        host_id=host_id,
    )


async def _host_read(clients):
    return await host_verdict(
        clients.family, host_id=HOST, run_relay_id=RELAY,
        installed_relay_addr=ADDR, installed_relay_port=PORT,
    )


async def test_a_disabled_host_whose_lease_was_released_is_in_a_window(client_and_queue):
    clients, _ = client_and_queue
    await _register(clients)
    _lease("released", HOST)
    await clients.family.disable_host(HOST)
    assert (await _host_read(clients))["window"] is False

    _allocator().release(owner_kind="reservation", owner_id="released")
    verdict = await _host_read(clients)

    assert (verdict["window"], verdict["reasons"]) == (True, [])
    assert (verdict["installed_relay_id"], verdict["host_enabled"]) == (RELAY, False)


async def test_an_enabled_host_is_not_in_a_window(client_and_queue):
    clients, _ = client_and_queue
    await _register(clients)

    verdict = await _host_read(clients)

    assert verdict["reasons"] == ["the host is enabled"]


async def test_an_unattributed_lease_refuses_until_the_relay_is_drained(client_and_queue):
    clients, _ = client_and_queue
    await _register(clients)
    _lease("unattributed", None)
    await clients.family.disable_host(HOST)

    verdict = await _host_read(clients)

    assert verdict["window"] is False
    assert verdict["relays"] == [{
        "relay_id": RELAY, "active_lease_count": 1, "drained": False,
        "leases_naming_host": 0, "unattributed_leases": 1,
    }]

    await clients.family.set_relay_enabled(RELAY, False)
    _allocator().release(owner_kind="reservation", owner_id="unattributed")
    assert (await _host_read(clients))["window"] is True


async def test_a_drained_relay_is_a_relay_window(client_and_queue):
    clients, _ = client_and_queue
    await _register(clients)
    _lease("held", HOST)
    await clients.family.set_relay_enabled(RELAY, False)

    holding = await relay_verdict(clients.family, relay_id=RELAY)
    _allocator().release(owner_kind="reservation", owner_id="held")
    drained = await relay_verdict(clients.family, relay_id=RELAY)

    assert holding["window"] is False and holding["active_lease_count"] == 1
    assert (drained["window"], drained["drained"], drained["relay_port"]) == (True, True, PORT)


async def test_the_service_records_one_relay_per_endpoint(client_and_queue):
    """So a relay read finds no record sharing the endpoint, and the address an
    installed client dials names one relay however it is spelled."""
    clients, _ = client_and_queue
    await _register(clients)
    with pytest.raises(ComputeProvisioningError, match="already records rendezvous"):
        await clients.family.create_relay(RelayCreate(
            id="maintenance-relay-twin", relay_addr=ADDR.upper(), relay_port=PORT,
            vm_port_range_start=6200, vm_port_range_count=10,
            token="fixture-admission-token",
        ))
    await clients.family.set_relay_enabled(RELAY, False)
    await clients.family.disable_host(HOST)

    relay = await relay_verdict(clients.family, relay_id=RELAY)
    host = await host_verdict(
        clients.family, host_id=HOST, run_relay_id=RELAY,
        installed_relay_addr=ADDR.upper(), installed_relay_port=PORT,
    )

    assert (relay["window"], relay["shared_relays"]) == (True, [])
    assert host["reasons"] == []
    assert (host["window"], host["installed_relay_id"]) == (True, RELAY)
