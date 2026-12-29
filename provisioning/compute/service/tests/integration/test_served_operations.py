"""The service as its specification says it is served: which operations a configuration
serves, what a path or a body outside them is answered, what a member a caller leaves out
reads as, and what is answered before a collaborator is composed.

Application integration: the composed application over the suite's collaborators, called
through its typed clients with the answer check beneath. A request no typed client sends is
a rejection-path test, built by hand: it asserts the status, and the fields the
specification states of that refusal.
"""

from __future__ import annotations

import re
from contextlib import nullcontext
from typing import Any

import httpx
import pytest
import yaml
from arkhai_bare_metal import NODE_GRANT_ACCESS_ACTION
from bare_metal_provisioning_adapter.services.mock_output import bare_metal_mock_output
from compute_provisioning_ansible import MockAnsibleRunner, ssh_connection
from compute_provisioning_client import ComputeProvisioningError
from compute_provisioning_contracts import MockRuleCreate
from market_signed_http.fixtures.answer_check import rejection_test
from market_site_client import SiteCapacityClientError

from compute_provisioning_service import container as _container_module
from compute_provisioning_service.config import settings
from compute_provisioning_service.main import create_application
from compute_provisioning_service.routes import SPECIFICATION

from .conftest import (
    AsyncProvisioningTestClient,
    ProvisioningClients,
    provisioning_clients,
    served,
)
from .test_leases_api import _committed

pytestmark = pytest.mark.asyncio

_OPERATIONS = {operation.operation_id: operation for operation in SPECIFICATION.operations}


@pytest.fixture
async def raw(client_and_queue):
    async with httpx.AsyncClient(transport=served(), base_url="http://test") as http:
        yield http


# -- which operations a configuration serves -----------------------------------


@pytest.mark.parametrize("injected", (True, False), ids=("injected-time", "wall-time"))
@pytest.mark.parametrize("mocked", (True, False), ids=("mock-profile", "no-mock-profile"))
async def test_each_condition_serves_its_operations_only_where_it_holds(
    client_and_queue, test_client, injected, mocked
):
    """The time setting refuses a value it cannot take, 422, where it is served."""
    transport = served(create_application({"injected-time": injected, "mock-profile": mocked}))
    clients = provisioning_clients(transport)
    async with clients.family, AsyncProvisioningTestClient(transport) as mock:
        with pytest.raises(ComputeProvisioningError) as timed:
            await clients.family.set_time(True)  # type: ignore[arg-type]
        with nullcontext() if mocked else pytest.raises(ComputeProvisioningError) as rules:
            await mock.list_mock_rules()

    assert timed.value.status_code == (422 if injected else 404)
    assert mocked or rules.value.status_code == 404


async def test_the_composition_is_refused_while_a_condition_is_unstated():
    with pytest.raises(ValueError, match="mock-profile"):
        create_application({"injected-time": False})


# -- a path or a body outside the specification ---------------------------------


@pytest.mark.parametrize(
    ("path", "listed"),
    [
        ("/api/v1/pools/", lambda clients: clients.pools.list_pools()),
        ("/api/v1/hosts/", lambda clients: clients.family.list_hosts()),
        ("/api/v1/jobs/", lambda clients: clients.family.list_jobs()),
        ("/api/v1/relays/", lambda clients: clients.family.list_relays()),
    ],
    ids=["pools", "hosts", "jobs", "relays"],
)
async def test_a_collection_is_served_at_its_one_path(client_and_queue, raw, path, listed):
    clients, _ = client_and_queue
    await listed(clients)
    # Rejection path: the clients send no trailing slash.
    slashed = await raw.get(path, extensions=rejection_test(404))

    assert slashed.status_code == 404


async def test_a_member_of_another_json_type_is_refused_not_converted(raw):
    # Rejection path: the clients' models hold a boolean.
    response = await raw.post(
        "/api/v1/hosts",
        json={
            "host_id": "kvm1",
            "connection": ssh_connection(ssh_host="192.0.2.1", ssh_user="u", key_path="/k").model_dump(),
            "enabled": "yes",
        },
        extensions=rejection_test(422),
    )

    assert response.status_code == 422


async def test_a_rotation_of_a_role_nobody_rotates_is_refused_as_malformed(client_and_queue):
    clients, _ = client_and_queue

    # Rejection path: the client's rotation names the administrator or the seller.
    with pytest.raises(ComputeProvisioningError) as refused:
        await _send(clients, "rotate_trusted_principal", {}, role="buyer")

    assert refused.value.status_code == 422


async def test_a_caller_past_the_rate_limit_is_answered_429_with_when_to_return(
    client_and_queue, monkeypatch
):
    monkeypatch.setattr(settings, "enable_rate_limiting", True, raising=False)
    monkeypatch.setattr(settings, "rate_limit_requests_per_minute", 1, raising=False)
    application = create_application({"injected-time": False, "mock-profile": False})
    clients = provisioning_clients(served(application))
    async with clients.family as client:
        await client.check_leases()
        # The client raises the refusal's status only once its signature verifies.
        with pytest.raises(ComputeProvisioningError) as refused:
            await client.check_leases()
        # A read is not limited.
        await client.list_hosts()
    # Rejection path: no client reports a refusal's fields.
    async with httpx.AsyncClient(transport=served(application), base_url="http://test") as http:
        again = await http.post("/api/v1/system/check-leases", extensions=rejection_test(429))

    assert refused.value.status_code == 429
    assert (again.headers["Retry-After"], again.headers["X-RateLimit-Remaining"]) == ("60", "0")


# -- members a caller leaves out ------------------------------------------------


async def _send(clients: ProvisioningClients, operation_id: str, body: dict[str, Any], **path: str) -> Any:
    """Call an operation with exactly the members ``body`` holds, through the family
    client's signed transport: the typed methods write their models' defaults into a body,
    so a request that leaves one out is stated here."""
    operation = _OPERATIONS[operation_id]
    # What the request acts on, which it signs: its path's members, or one of its body.
    resource: dict[str, Any] = {"path_resource": tuple(path)} if path else {}
    if operation.resource is not None and not path:
        resource = {"body_resource": "capacity_reservation_id"}
    route = {
        "method": operation.method,
        "path": re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", operation.path),
        "operation": operation.signed_operation,
        "roles": ("admin",),
        "exact_retry": operation.exact_retry.value,
        **resource,
    }
    return await clients.family.authenticated_request(
        operation.method, operation.path.format(**path), body, route=route
    )


def _connection() -> dict[str, Any]:
    return ssh_connection(
        ssh_host="192.0.2.1", ssh_user="ubuntu", key_path="/keys/id"
    ).model_dump(mode="json")


async def test_a_host_and_its_update_read_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue

    created = await _send(
        clients, "register_host", {"host_id": "kvm1", "connection": _connection()}
    )
    updated = await _send(clients, "update_host", {}, host="kvm1")

    assert (created["enabled"], created["pool_id"]) == (True, None)
    assert updated == created


async def test_an_import_of_definitions_applies_unless_told_only_to_validate(client_and_queue):
    clients, _ = client_and_queue
    await _send(clients, "register_host", {"host_id": "kvm1", "connection": _connection()})
    document = yaml.safe_load(await clients.family.export_hosts())
    document["hosts"][0]["enabled"] = False

    await _send(clients, "import_host_definitions", {"yaml_text": yaml.safe_dump(document)})

    assert (await clients.family.get_host("kvm1")).enabled is False


async def test_a_relay_reads_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue

    created = await _send(
        clients,
        "create_relay",
        {
            "id": "site-a",
            "relay_addr": "203.0.113.9",
            "relay_port": 7000,
            "vm_port_range_start": 6100,
            "vm_port_range_count": 100,
        },
    )
    updated = await _send(clients, "update_relay", {}, relay_id="site-a")
    staged = await _send(clients, "stage_relay_grant_key", {}, relay_id="site-a")

    assert (created["label"], created["enabled"]) == (None, True)
    assert updated == created
    # The service generates the key a caller supplies none of.
    assert staged["public_key"]


async def test_a_pool_reads_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue
    stated = {
        "label": "Pool",
        "provider": "bare_metal.ansible",
        "policy_tags": {"advertisable_modes": [], "capacity_backing": "backed"},
    }

    created = await _send(clients, "create_pool", {"id": "pool-a", **stated})
    replaced = await _send(clients, "replace_pool", {**stated, "enabled": True}, pool_id="pool-a")
    patched = await _send(clients, "patch_pool", {}, pool_id="pool-a")

    assert (created["enabled"], created["provider_config"]) == (True, {})
    assert replaced["provider_config"] == {}
    assert patched == replaced


async def test_a_deal_s_capacity_reads_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue
    await _send(
        clients, "register_host", {"host_id": "kvm1", "connection": _connection(), "pool_id": "default"}
    )
    claim = {"offering_mode": "vm", "gpu_count": 1}

    declared = await _send(
        clients,
        "register_resource",
        {"pool_id": "default", "total_units": 2, "host_id": "kvm1"},
        resource_id="gpu-1",
    )
    with pytest.raises(ComputeProvisioningError) as nothing_claimed:
        await _send(clients, "probe", {})
    probed = await _send(clients, "probe", {"claim": claim})
    reserved = await _send(clients, "reserve", {"placement_key": "placement-1", "claim": claim})
    reservation = reserved["reservation"]["capacity_reservation_id"]
    committed = await _send(clients, "commit", {}, capacity_reservation_id=reservation)
    released = await _send(clients, "release", {"capacity_reservation_id": reservation})

    assert declared["enabled"] is True
    assert nothing_claimed.value.status_code == 422
    assert probed["match"]["resource_id"] == "gpu-1"
    assert committed["reservation"]["state"] == "leased"
    assert released["reservation"]["state"] == "released"


async def test_a_schedule_reads_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue
    reservation = _committed("fixture-schedule")

    scheduled = await _send(
        clients, "schedule_resource", {"capacity_reservation_id": reservation, "market": "vms"}
    )

    # What the reservation's own terms say, where the caller names no resource or need.
    assert (scheduled["host_id"], scheduled["pool_id"]) == ("kvm1", "default")


async def test_a_lease_s_end_reads_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue
    ending, forced = _committed("fixture-ending"), _committed("fixture-forced")

    terminated = await _send(clients, "terminate_lease", {}, capacity_reservation_id=ending)
    released = await _send(
        clients, "force_release_lease", {"reason": "fixture"}, capacity_reservation_id=forced
    )
    with pytest.raises(ComputeProvisioningError) as nothing_to_retry:
        await _send(clients, "retry_lease_release", {}, capacity_reservation_id=forced)

    assert terminated["capacity_reservation_id"] == ending
    assert released["capacity_reservation_id"] == forced
    assert nothing_to_retry.value.status_code == 409


async def test_a_vm_job_reads_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue
    await _send(clients, "register_host", {"host_id": "kvm1", "connection": _connection()})

    created = await _send(clients, "create_vm", {"vm_target": "vm-1"}, host="kvm1")
    started = await _send(clients, "start_vm", {}, host="kvm1", vm_name="vm-1")

    assert (created["status"], started["status"]) == ("queued", "queued")


async def test_an_event_destination_is_resumed_without_naming_its_consumer(client_and_queue):
    clients, _ = client_and_queue
    await clients.family.run_event_delivery_cycle()
    destinations = (await clients.family.get_event_deliveries()).destinations
    destination = destinations[0]

    resumed = await _send(
        clients, "resume_event_destination", {}, destination=destination.destination
    )

    assert (resumed["consumer"], resumed["state"]) == (destination.consumer, "active")


async def test_a_mock_rule_and_a_dry_run_read_what_is_left_out(
    client_and_queue, test_client, monkeypatch
):
    clients, _ = client_and_queue
    await _send(clients, "register_host", {"host_id": "kvm1", "connection": _connection()})

    added = await _send(clients, "add_vm_mock_rule", {})
    evaluated = await _send(clients, "evaluate_vm_job", {"host": "kvm1"})
    trial = {"host": "kvm1", "action": NODE_GRANT_ACCESS_ACTION}
    monkeypatch.setattr(
        _container_module,
        "resolved_bare_metal_mock_executor",
        MockAnsibleRunner(default_output=bare_metal_mock_output),
    )
    bare_metal = await _send(clients, "evaluate_bare_metal_job", trial)

    assert evaluated["rule_matched"] == added["rule_id"]
    assert (bare_metal["params_valid"], bare_metal["rule_matched"]) == (True, None)


# -- a collaborator not yet composed --------------------------------------------


@pytest.mark.parametrize(
    ("collaborator", "call"),
    [
        ("resolved_vm_operations_service", lambda c, _: c.vm.list_vms("kvm1")),
        ("resolved_host_operations_service", lambda c, _: c.vm.check_capacity("kvm1")),
        ("resolved_host_authority", lambda c, _: c.host_import.import_hosts_from_text("[kvm_hosts]\n")),
        ("resolved_capacity_ledger_service", lambda c, _: c.site.snapshot()),
        ("resolved_host_authority", lambda c, _: c.family.list_hosts()),
        (
            "resolved_bare_metal_mock_executor",
            lambda _, t: t.bare_metal_rules.add_rule(MockRuleCreate()),
        ),
    ],
    ids=["vm", "vm-host-jobs", "ansible", "site", "service", "bare-metal"],
)
async def test_each_contribution_answers_503_until_its_collaborator_is_composed(
    client_and_queue, test_client: AsyncProvisioningTestClient, monkeypatch, collaborator, call
):
    clients, _ = client_and_queue
    monkeypatch.setattr(_container_module, collaborator, None)

    with pytest.raises((ComputeProvisioningError, SiteCapacityClientError)) as refused:
        await call(clients, test_client)

    assert refused.value.status_code == 503
