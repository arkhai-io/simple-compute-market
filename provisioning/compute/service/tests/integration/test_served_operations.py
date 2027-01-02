"""The service as its specification says it is served: which operations a configuration
serves, what a path or a body outside them is answered, what a member a caller leaves out
reads as, and what is answered before a collaborator is composed.

Application integration: the composed application over the suite's collaborators, called
through its typed clients with the answer check beneath. A request no typed client sends is
a rejection-path test, built by hand: it asserts the status, and the fields the
specification states of that refusal.
"""

from __future__ import annotations

from contextlib import nullcontext
from typing import Any

import httpx
import injected_time
import pytest
import yaml
from arkhai_bare_metal import NODE_GRANT_ACCESS_ACTION
from bare_metal_provisioning_adapter.services.mock_output import bare_metal_mock_output
from compute_provisioning_ansible import MockAnsibleRunner, ssh_connection
from compute_provisioning_client import RefusalError
from injected_time import InjectedTime, WallTime
from market_signed_http.fixtures.answer_check import rejection_test

from compute_provisioning_service import container as _container_module
from compute_provisioning_service.config import settings
from compute_provisioning_service.main import create_application

from .conftest import operator_client, served
from .test_leases_api import _committed
from .test_system_time import installed_source  # noqa: F401 - a fixture these tests take

pytestmark = pytest.mark.asyncio


# -- which operations a configuration serves -----------------------------------


@pytest.mark.parametrize("injected", (True, False), ids=("injected-time", "wall-time"))
@pytest.mark.parametrize("mocked", (True, False), ids=("mock-profile", "no-mock-profile"))
async def test_each_condition_serves_its_operations_only_where_it_holds(
    client_and_queue, test_client, installed_source, injected, mocked  # noqa: F811
):
    """The time setting refuses an instant before its own, 409, where it is served."""
    injected_time.install(InjectedTime() if injected else WallTime())
    transport = served(create_application({"injected-time": injected, "mock-profile": mocked}))
    async with operator_client(transport) as operator:
        with pytest.raises(RefusalError) as timed:
            await operator.set_time({"now": 1})
        with nullcontext() if mocked else pytest.raises(RefusalError) as rules:
            await operator.list_vm_mock_rules()

    assert timed.value.status == (409 if injected else 404)
    assert mocked or rules.value.status == 404


async def test_the_composition_is_refused_while_a_condition_is_unstated():
    with pytest.raises(ValueError, match="mock-profile"):
        create_application({"injected-time": False})


# -- a path or a body outside the specification ---------------------------------


@pytest.mark.parametrize(
    ("path", "listed"),
    [
        ("/api/v1/pools/", lambda clients: clients.operator.list_pools()),
        ("/api/v1/hosts/", lambda clients: clients.operator.list_hosts()),
        ("/api/v1/jobs/", lambda clients: clients.operator.list_jobs()),
        ("/api/v1/relays/", lambda clients: clients.operator.list_relays()),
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


async def test_a_rotation_of_a_role_nobody_rotates_is_refused_as_malformed(raw):
    # Rejection path: the client sends no rotation without its intent and proofs.
    refused = await raw.post(
        "/api/v1/identity/rotations/buyer", json={}, extensions=rejection_test(422)
    )

    assert refused.status_code == 422


async def test_a_caller_past_the_rate_limit_is_answered_429_with_when_to_return(
    client_and_queue, monkeypatch
):
    monkeypatch.setattr(settings, "enable_rate_limiting", True, raising=False)
    monkeypatch.setattr(settings, "rate_limit_requests_per_minute", 1, raising=False)
    application = create_application({"injected-time": False, "mock-profile": False})
    async with operator_client(served(application)) as client:
        await client.check_leases()
        # The client raises the refusal's status only once its signature verifies.
        with pytest.raises(RefusalError) as refused:
            await client.check_leases()
        # A read is not limited.
        await client.list_hosts()
    # Rejection path: no client reports a refusal's headers.
    async with httpx.AsyncClient(transport=served(application), base_url="http://test") as http:
        again = await http.post("/api/v1/system/check-leases", extensions=rejection_test(429))

    assert refused.value.status == 429
    assert (again.headers["Retry-After"], again.headers["X-RateLimit-Remaining"]) == ("60", "0")


# -- members a caller leaves out ------------------------------------------------
#
# The client writes a member's default into the body where the member is not given, and
# leaves the member out where it is given as ``None``.


def _connection() -> dict[str, Any]:
    return ssh_connection(
        ssh_host="192.0.2.1", ssh_user="ubuntu", key_path="/keys/id"
    ).model_dump(mode="json")


async def test_a_host_and_its_update_read_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue

    created = await clients.operator.register_host(
        {"host_id": "kvm1", "connection": _connection(), "enabled": None}
    )
    updated = await clients.operator.update_host("kvm1", {})

    assert (created.enabled, created.pool_id) == (True, None)
    assert updated == created


async def test_an_import_of_definitions_applies_unless_told_only_to_validate(client_and_queue):
    clients, _ = client_and_queue
    await clients.operator.register_host({"host_id": "kvm1", "connection": _connection()})
    document = yaml.safe_load(await clients.operator.export_hosts())
    document["hosts"][0]["enabled"] = False

    await clients.operator.import_host_definitions(
        {"yaml_text": yaml.safe_dump(document), "validate_only": None}
    )

    assert (await clients.operator.get_host("kvm1")).enabled is False


async def test_a_relay_reads_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue

    created = await clients.operator.create_relay({
            "id": "site-a",
            "relay_addr": "203.0.113.9",
            "relay_port": 7000,
            "vm_port_range_start": 6100,
            "vm_port_range_count": 100, "enabled": None,
        })
    updated = await clients.operator.update_relay("site-a", {})
    staged = await clients.operator.stage_relay_grant_key("site-a", {})

    assert (created.label, created.enabled) == (None, True)
    assert updated == created
    # The service generates the key a caller supplies none of.
    assert staged.public_key


async def test_a_pool_reads_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue
    stated = {
        "label": "Pool",
        "provider": "bare_metal.ansible",
        "policy_tags": {"advertisable_modes": [], "capacity_backing": "backed"},
    }

    created = await clients.operator.create_pool({"id": "pool-a", **stated, "enabled": None})
    replaced = await clients.operator.replace_pool("pool-a", {**stated, "enabled": True})
    patched = await clients.operator.patch_pool("pool-a", {})

    assert (created.enabled, created.provider_config) == (True, {})
    assert replaced.provider_config == {}
    assert patched == replaced


async def test_a_deal_s_capacity_reads_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue
    await clients.operator.register_host({"host_id": "kvm1", "connection": _connection(), "pool_id": "default"})
    claim = {"offering_mode": "vm", "gpu_count": 1}

    declared = await clients.operator.register_resource(
        "gpu-1",
        {"pool_id": "default", "total_units": 2, "host_id": "kvm1", "resource_type": None, "enabled": None},
    )
    with pytest.raises(RefusalError) as nothing_claimed:
        await clients.operator.probe({})
    probed = await clients.operator.probe({"claim": claim})
    reserved = await clients.operator.reserve({"placement_key": "placement-1", "claim": claim})
    reservation = reserved.reservation.capacity_reservation_id
    committed = await clients.operator.commit(reservation, {})
    released = await clients.operator.release({"capacity_reservation_id": reservation})

    assert declared.enabled is True
    assert nothing_claimed.value.status == 422
    assert probed.match.resource_id == "gpu-1"
    assert committed.reservation.state == "leased"
    assert released.reservation.state == "released"


async def test_a_schedule_reads_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue
    reservation = _committed("fixture-schedule")

    scheduled = await clients.operator.schedule_resource(
        {"capacity_reservation_id": reservation, "market": "vms", "contract_version": None}
    )

    # What the reservation's own terms say, where the caller names no resource or need.
    assert (scheduled.host_id, scheduled.pool_id) == ("kvm1", "default")


async def test_a_lease_s_end_reads_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue
    ending, forced = _committed("fixture-ending"), _committed("fixture-forced")

    terminated = await clients.operator.terminate_lease(ending, {"contract_version": None})
    released = await clients.operator.force_release_lease(
        forced, {"reason": "fixture", "contract_version": None}
    )
    with pytest.raises(RefusalError) as nothing_to_retry:
        await clients.operator.retry_lease_release(forced, {"contract_version": None})

    assert terminated.capacity_reservation_id == ending
    assert released.capacity_reservation_id == forced
    assert nothing_to_retry.value.status == 409


async def test_a_vm_job_reads_what_is_left_out(client_and_queue):
    clients, _ = client_and_queue
    await clients.operator.register_host({"host_id": "kvm1", "connection": _connection()})

    created = await clients.operator.create_vm("kvm1", {"vm_target": "vm-1", "image_setup_type": None})
    started = await clients.operator.start_vm("kvm1", "vm-1", {})

    assert (created.status, started.status) == ("queued", "queued")


async def test_an_event_destination_is_resumed_without_naming_its_consumer(client_and_queue):
    clients, _ = client_and_queue
    await clients.operator.run_event_delivery_cycle()
    destinations = (await clients.operator.get_event_deliveries()).destinations
    destination = destinations[0]

    resumed = await clients.operator.resume_event_destination(destination.destination, {})

    assert (resumed.consumer, resumed.state) == (destination.consumer, "active")


async def test_a_mock_rule_and_a_dry_run_read_what_is_left_out(
    client_and_queue, test_client, monkeypatch
):
    clients, _ = client_and_queue
    await clients.operator.register_host({"host_id": "kvm1", "connection": _connection()})

    added = await clients.operator.add_vm_mock_rule({"rule_id": None, "pause_before_result": None})
    evaluated = await clients.operator.evaluate_vm_job(
        {"host": "kvm1", "vm_target": None, "vm_action": None}
    )
    trial = {"host": "kvm1", "action": NODE_GRANT_ACCESS_ACTION}
    monkeypatch.setattr(
        _container_module,
        "resolved_bare_metal_mock_executor",
        MockAnsibleRunner(default_output=bare_metal_mock_output),
    )
    bare_metal = await clients.operator.evaluate_bare_metal_job(trial)

    assert evaluated.rule_matched == added.rule_id
    assert (bare_metal.params_valid, bare_metal.rule_matched) == (True, None)


# -- a collaborator not yet composed --------------------------------------------


@pytest.mark.parametrize(
    ("collaborator", "call"),
    [
        ("resolved_vm_operations_service", lambda c: c.operator.list_vms("kvm1")),
        ("resolved_host_operations_service", lambda c: c.operator.check_capacity("kvm1")),
        ("resolved_host_authority", lambda c: c.operator.import_hosts(("inventory.ini", b"[kvm_hosts]\n"))),
        ("resolved_capacity_ledger_service", lambda c: c.storefront.snapshot()),
        ("resolved_host_authority", lambda c: c.operator.list_hosts()),
        (
            "resolved_bare_metal_mock_executor",
            lambda c: c.operator.add_bare_metal_mock_rule({}),
        ),
    ],
    ids=["vm", "vm-host-jobs", "ansible", "site", "service", "bare-metal"],
)
async def test_each_contribution_answers_503_until_its_collaborator_is_composed(
    client_and_queue, test_client, monkeypatch, collaborator, call
):
    clients, _ = client_and_queue
    monkeypatch.setattr(_container_module, collaborator, None)

    with pytest.raises(RefusalError) as refused:
        await call(clients)

    assert refused.value.status == 503
