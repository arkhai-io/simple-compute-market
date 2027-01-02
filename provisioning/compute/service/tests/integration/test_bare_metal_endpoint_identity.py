"""A bare-metal grant's endpoint identity, read through the typed client.

The grant runs through the real Ansible executor and the bare-metal codec over a
runner the executor treats as real: before the run it checks the host against
its registered pin, and the codec copies the pin it checked. Two things stand
in: the SSH connection that check makes, answered by a host presenting
``_PRESENTED``, and the playbook, which starts no process and prints the grant
fact the access role prints, as the bare-metal mock renders it. The mock
executor reads no pin, which ``test_bare_metal_mock_profile`` shows.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from bare_metal_provisioning_adapter.services.mock_output import bare_metal_mock_output
from compute_provisioning_ansible import MockPlaybook, ssh_connection
from compute_provisioning_ansible.host_keys import HostKeyObservation
from compute_provisioning_ansible.runner import (
    AnsibleResult,
    AnsibleRun,
    AnsibleRunner,
    MaterializedInventory,
)
from compute_provisioning_client import RefusalError
from compute_provisioning_contracts import AccessDelivery, EndpointIdentity, HostUpdate
from market_core import VersionedEnvelope

from .bare_metal_deal import (
    HOST_ID,
    SSH_HOST,
    bare_metal_capacity,
    begin,
    committed_reservation,
    schedule,
)
from .conftest import stated
from .reservation_state import activate, create_job_id

#: Synthetic host keys, never used on a network: the pin at the grant, which the
#: host presents, and the one that replaces it.
_PIN = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgIC"
_REPLACED_PIN = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMD"
_PRESENTED = _PIN


async def _identity(clients, fulfillment_id: str) -> VersionedEnvelope[EndpointIdentity]:
    return await clients.storefront.get_fulfillment_endpoint_identity(fulfillment_id)


class _GrantFactRunner(AnsibleRunner):
    """An Ansible runner whose playbook starts no process and prints each run's
    grant fact as the bare-metal mock renders it for the run's parameters and
    inventory."""

    def __init__(self, directory: Path) -> None:
        super().__init__(SimpleNamespace(ssh_decryption_key=""))
        self._directory = directory
        self._inventories: dict[Path, dict] = {}

    def write_inventory(self, hosts: list, *, group: str) -> MaterializedInventory:
        path = self._directory / f"inventory-{len(self._inventories)}.ini"
        path.write_text(f"[{group}]\n")
        self._inventories[path] = {str(host.host_id): host for host in hosts}
        return MaterializedInventory(path=path)

    def start_playbook(self, playbook_path, inventory_path, extra_vars_path, limit,
                       extra_cli_vars=None, job_parameters=None) -> AnsibleRun:
        run = AnsibleRun(process=MagicMock(), process_id=99999, vars_path=Path(extra_vars_path))
        run.playbook = MockPlaybook(  # type: ignore[attr-defined]
            parameters=dict(job_parameters or {}), limit=limit,
            hosts=self._inventories[Path(inventory_path)],
        )
        return run

    async def wait_for_playbook(self, run, timeout_seconds, log_callback=None, redact=None):
        return AnsibleResult(
            stdout=bare_metal_mock_output(run.playbook), stderr="", process_id=run.process_id
        )


@pytest.fixture
def bare_metal_runner(tmp_path: Path, monkeypatch) -> AnsibleRunner:
    async def observe(target, *, pins, timeout_seconds):
        return HostKeyObservation(
            endpoint=f"[{target.ssh_host}]:{target.ssh_port}", presented=_PRESENTED,
            verified=pins is not None and _PRESENTED in pins, key=_PRESENTED,
        )

    monkeypatch.setattr("compute_provisioning_ansible.executor.observe_host_key", observe)
    return _GrantFactRunner(tmp_path)


async def _active_grant(test_client, clients, escrow_uid: str, host_keys=None) -> tuple[str, str]:
    """A grant of the host run to success and made active: its fulfillment's id
    and its reservation's."""
    await bare_metal_capacity(clients, host_keys=host_keys)
    capacity_reservation_id = committed_reservation(escrow_uid)
    await schedule(clients, capacity_reservation_id)
    fulfillment_id = await begin(clients, capacity_reservation_id, escrow_uid)
    finished = await test_client.wait_for_job(create_job_id(capacity_reservation_id), timeout=5.0)
    assert finished.status == "succeeded", finished
    activate(capacity_reservation_id, f"provisioned-{escrow_uid}")
    return fulfillment_id, capacity_reservation_id


async def test_a_pinned_hosts_grant_serves_its_pin_as_the_endpoint_identity(
    test_client, client_and_queue
) -> None:
    """The identity repeats the delivered endpoint exactly, bound to the host
    connection's pin."""
    clients, _ = client_and_queue
    fulfillment_id, capacity_reservation_id = await _active_grant(
        test_client, clients, "escrow-bm-identity", host_keys=[_PIN]
    )

    delivered = AccessDelivery.model_validate(
        (await clients.storefront.get_fulfillment_result(fulfillment_id)).payload["domain_result"]["payload"]
    )
    identity = await _identity(clients, fulfillment_id)

    assert identity.payload.capacity_reservation_id == capacity_reservation_id
    (endpoint,) = delivered.endpoints
    (identified,) = identity.payload.endpoints
    assert identified.model_dump(include={"protocol", "host", "port", "user"}) == endpoint.model_dump()
    assert (identified.host_keys, identified.source) == ((_PIN,), "host_connection_pin")


async def test_a_pin_replaced_after_the_grant_leaves_the_deals_identity_unchanged(
    test_client, client_and_queue
) -> None:
    clients, _ = client_and_queue
    fulfillment_id, _ = await _active_grant(
        test_client, clients, "escrow-bm-identity-rotated", host_keys=[_PIN]
    )

    await clients.operator.update_host(
        HOST_ID,
        stated(HostUpdate(connection=ssh_connection(
            ssh_host=SSH_HOST, ssh_user="root", ssh_port=2201,
            key_path="/fake/id_ed25519", host_keys=[_REPLACED_PIN],
        ))),
    )
    identity = await _identity(clients, fulfillment_id)

    assert (await clients.operator.get_host(HOST_ID)).connection.public["host_keys"] == [_REPLACED_PIN]
    (identified,) = identity.payload.endpoints
    assert identified.host_keys == (_PIN,)


async def test_an_unpinned_hosts_grant_runs_nothing_and_serves_no_identity(
    test_client, client_and_queue
) -> None:
    """The executor refuses an unpinned host before the run, so no grant
    succeeds and no identity is recorded."""
    clients, _ = client_and_queue
    await bare_metal_capacity(clients)
    capacity_reservation_id = committed_reservation("escrow-bm-unpinned")
    await schedule(clients, capacity_reservation_id)
    fulfillment_id = await begin(clients, capacity_reservation_id, "escrow-bm-unpinned")
    finished = await test_client.wait_for_job(create_job_id(capacity_reservation_id), timeout=5.0)
    assert finished.status == "failed", finished
    assert "pinned: none" in finished.error

    with pytest.raises(RefusalError) as refused:
        await clients.storefront.get_fulfillment_endpoint_identity(fulfillment_id)
    assert refused.value.status == 404
    assert "endpoint_identity_not_recorded" in str(refused.value.body)
