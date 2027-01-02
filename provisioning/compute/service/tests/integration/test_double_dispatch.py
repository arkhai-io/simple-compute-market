"""Every ``rerun`` mutation of the service changes nothing when retried late.

A route may resolve an exact retry by running again only where its domain
recognises the retry as applied. So each such operation that writes -- every
one that is not a GET, and the GETs that submit a job -- is proven by a
double-dispatch case: the request, a later write to the same
object, then the request's exact retry, which must leave the database (and the
process's time source) as the later write left it and answer what the route
answers now. Where the route answers a repeat with what it recorded first --
a job, an assignment -- its current answer is that record read back. The
principal rotation and the scheduling are also proven with their precondition
moved: the rotation's intent expired, the scheduling's pool disabled for
its offering mode.

A completeness test reads the ``rerun`` operations from the service's
specification and fails on any that writes and has no case. This suite's
application serves the mock profile's operations, so its dry runs are proven
here too.

Application integration: the composed service, its real database, every
request through a typed client. Identities are deterministic development
fixtures, never used on a public network; host addresses are documentation-
range placeholders nothing connects to.
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import injected_time
import pytest
import pytest_asyncio
from injected_time import InjectedTime
from market_authenticated_requests import REPLAY_TABLE
from market_fulfillment import SettlementRecordState
from market_identity import Ed25519Signer, ExactRetry, RotationIntent, Signer, sign_rotation
from market_resource_pools_contracts import PoolCreate, PoolUpdate
from request_replay.harness import (
    DoubleDispatchCase,
    assert_complete,
    run_double_dispatch,
    sqlite_snapshot,
)
from vm_provisioning_adapter.models.vm_request_model import CreateVmRequest

from arkhai_bare_metal import NODE_GRANT_ACCESS_ACTION
from bare_metal_provisioning_adapter.services.mock_output import bare_metal_mock_output
from compute_provisioning_ansible import MockAnsibleRunner, ssh_connection
from compute_provisioning_client import ComputeProvisioningClient, RefusalError, request_identity
from compute_provisioning_client.generated.models import JobAccepted
from compute_provisioning_contracts import (
    FulfillmentRequestBody,
    FulfillmentScheduleRequest,
    HostCreate,
    HostUpdate,
    LeaseForceRelease,
    LeaseReleaseOversight,
    LeaseTermination,
    RelayCreate,
    RelayGrantKeyActivate,
    RelayUpdate,
)
from compute_provisioning_service import container as _container_module
from compute_provisioning_service.routes import SPECIFICATION

from .conftest import ProvisioningClients, seller_client, served, stated, STOREFRONT_SIGNER
from .test_fulfillment_api import _fulfillment_request, _reserved_capacity
from .test_leases_api import _aggregate, _committed, _set_aggregate

pytestmark = pytest.mark.asyncio

#: The instant the injected source starts at.
START = 1_794_822_300
HOST = "kvm1"
VM_NAME = "agent-vm-01"
FIRST = "first-request"


@pytest.fixture
def bare_metal_runner():
    """Bare metal's mock executor, so its dry run answers as the mock profile's."""
    return MockAnsibleRunner(default_output=bare_metal_mock_output)


@dataclass
class World:
    """The service as the cases reach it."""

    clients: ProvisioningClients
    seller: ComputeProvisioningClient
    wait_until_idle: Callable[[], Awaitable[None]]
    source: InjectedTime

    @property
    def operator(self) -> ComputeProvisioningClient:
        return self.clients.operator


@pytest_asyncio.fixture
async def world(client_and_queue, test_client: ComputeProvisioningClient):
    before = injected_time.installed()
    source = InjectedTime(start=START)
    injected_time.install(source)
    clients, job_queue = client_and_queue
    transport = served()
    try:
        async with seller_client(transport) as seller:
            yield World(
                clients=clients,
                seller=seller,
                wait_until_idle=job_queue.wait_until_idle,
                source=source,
            )
    finally:
        injected_time.install(before)


def _snapshot() -> object:
    """Every table but the replay table's, and the process's time."""
    path = _container_module.resolved_session_factory.kw["bind"].url.database
    with sqlite3.connect(path) as connection:
        return sqlite_snapshot(connection, exclude={REPLAY_TABLE}), injected_time.now()


async def _answer(call: Awaitable[Any]) -> Any:
    """What an answer means: its body, or the refusal's status and detail."""
    try:
        return await call
    except RefusalError as refused:
        return ("refused", refused.status, refused.body)


def _case(
    operation: str,
    send: Callable[[dict[str, str]], Awaitable[Any]],
    later_write: Callable[[], Awaitable[object]],
    *,
    setup: Callable[[], Awaitable[object]] | None = None,
    current: Callable[[], Awaitable[Any]] | None = None,
) -> DoubleDispatchCase:
    """A case whose request is ``send`` under one identity, its exact retry
    ``send`` under the same request ID and origin, and its current answer
    ``send`` under a new identity unless ``current`` reads it otherwise."""

    first: dict[str, str] = {}

    async def request():
        if setup is not None:
            await setup()
        first.update(request_identity(request_id=FIRST, origin=injected_time.now()))
        return await _answer(send(first))

    async def exact_retry():
        return await _answer(send(first))

    async def current_answer():
        if current is not None:
            return await current()
        return await _answer(send(request_identity(request_id=uuid.uuid4().hex)))

    return DoubleDispatchCase(operation, request, later_write, exact_retry, current_answer)


async def _register_host(world: World, host_id: str = HOST) -> None:
    if _container_module.resolved_host_authority.get_host(host_id) is not None:
        return
    await world.operator.register_host(stated(HostCreate(
        host_id=host_id, connection=ssh_connection(ssh_host="192.0.2.40", key_path="/keys/id"),
    )))


async def _declared_unit(world: World) -> None:
    """One unit of capacity on ``HOST`` in the default pool."""
    await _register_host(world)
    await world.clients.operator.register_resource(
        "compute-kvm1-001", {"pool_id": "default", "total_units": 1, "host_id": HOST, "attributes": {}},
    )


_CLAIM = {"offering_mode": "vm", "gpu_count": 1, "host_id": HOST}


def _relay(**overrides) -> RelayCreate:
    fields = {
        "id": "site-a", "relay_addr": "203.0.113.9", "relay_port": 7000,
        "vm_port_range_start": 6100, "vm_port_range_count": 100,
    }
    fields.update(overrides)
    return RelayCreate(**fields)


# -- leases -------------------------------------------------------------------


def _terminate(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}

    async def setup():
        state["id"] = _committed("0xdd-terminate")
        _aggregate(state["id"], SettlementRecordState.active.value, "fulfillment-dd-terminate")

    async def later_write():
        _set_aggregate("fulfillment-dd-terminate", SettlementRecordState.torn_down.value)
        await world.operator.check_leases()

    return _case(
        "provisioning_lease_terminate",
        lambda identity: world.seller.terminate_lease(state["id"], stated(LeaseTermination()), _headers=identity),
        later_write,
        setup=setup,
    )


def _release_oversight(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}

    async def setup():
        state["id"] = _committed("0xdd-oversight")

    return _case(
        "provisioning_lease_release_oversight",
        lambda identity: world.operator.release_lease_oversight(
            state["id"], stated(LeaseReleaseOversight(reason="manual inspection")), _headers=identity
        ),
        lambda: world.operator.force_release_lease(state["id"], stated(LeaseForceRelease(reason="verified empty"))),
        setup=setup,
    )


def _force_release(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}

    async def setup():
        state["id"] = _committed("0xdd-force")
        _aggregate(state["id"], SettlementRecordState.active.value, "fulfillment-dd-force")
        await world.operator.release_lease_oversight(
            state["id"], stated(LeaseReleaseOversight(reason="manual inspection"))
        )

    return _case(
        "provisioning_lease_force_release",
        lambda identity: world.operator.force_release_lease(
            state["id"], stated(LeaseForceRelease(reason="verified empty")), _headers=identity
        ),
        world.operator.check_leases,
        setup=setup,
    )


# -- fulfillment --------------------------------------------------------------


def _scheduled(world: World, pool_id: str, state: dict[str, str]) -> Callable[[], Awaitable[None]]:
    async def setup():
        state["id"] = await _reserved_capacity(pool_id)

    return setup


def _schedule_request(state: dict[str, str]) -> FulfillmentScheduleRequest:
    return FulfillmentScheduleRequest(capacity_reservation_id=state["id"], market="vms")


def _schedule_after_release(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}
    return _case(
        "provisioning_fulfillment_schedule",
        lambda identity: world.operator.schedule_resource(stated(_schedule_request(state)), _headers=identity),
        lambda: world.clients.storefront.release(capacity_reservation_id=state["id"]),
        setup=_scheduled(world, "pool-dd-schedule", state),
    )


def _schedule_after_the_pool_stopped_delivering(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}
    return _case(
        "provisioning_fulfillment_schedule",
        lambda identity: world.operator.schedule_resource(stated(_schedule_request(state)), _headers=identity),
        lambda: world.clients.operator.patch_pool(
            "pool-dd-schedule-moved",
            stated(PoolUpdate(policy_tags={
                "advertisable_modes": [], "deliverable_modes": [], "capacity_backing": "backed",
            })),
        ),
        setup=_scheduled(world, "pool-dd-schedule-moved", state),
    )


def _fulfillment_body(state: dict[str, str]) -> FulfillmentRequestBody:
    return FulfillmentRequestBody(
        capacity_reservation_id=state["id"], market="vms", fulfillment_request=_fulfillment_request()
    )


def _scheduled_for_fulfillment(world: World, pool_id: str, state: dict[str, str]):
    async def setup():
        state["id"] = await _reserved_capacity(pool_id)
        await world.operator.schedule_resource(stated(_schedule_request(state)))

    return setup


def _begin(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}

    async def later_write():
        # The create job runs, and convergence advances the fulfillment on it.
        await world.wait_until_idle()
        await world.operator.run_fulfillment_convergence_cycle()
        await world.wait_until_idle()

    async def send(identity: dict[str, str]):
        answer = await world.operator.begin_fulfillment(stated(_fulfillment_body(state)), _headers=identity)
        state.setdefault("fulfillment", answer.fulfillment_id)
        return answer

    return _case(
        "provisioning_fulfillment_begin",
        send,
        later_write,
        setup=_scheduled_for_fulfillment(world, "pool-dd-begin", state),
    )


def _teardown(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}

    async def setup():
        reservation_id = _committed("0xdd-teardown")
        _aggregate(reservation_id, SettlementRecordState.active.value, "fulfillment-dd-teardown")

    async def later_write():
        # Convergence dispatches the teardown, and its job runs.
        await world.operator.run_fulfillment_convergence_cycle()
        await world.wait_until_idle()

    return _case(
        "provisioning_fulfillment_teardown",
        lambda identity: world.operator.begin_fulfillment_teardown("fulfillment-dd-teardown", _headers=identity),
        later_write,
        setup=setup,
    )


def _validate(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}

    async def later_write():
        await world.operator.begin_fulfillment(stated(_fulfillment_body(state)))
        await world.wait_until_idle()

    return _case(
        "provisioning_fulfillment_validate",
        lambda identity: world.operator.validate_fulfillment(stated(_fulfillment_body(state)), _headers=identity),
        later_write,
        setup=_scheduled_for_fulfillment(world, "pool-dd-validate", state),
    )


# -- identity and time --------------------------------------------------------

_REPLACEMENT = Ed25519Signer(b"\x77" * 32)
_SUCCESSOR = Ed25519Signer(b"\x78" * 32)


def _rotation(current: Signer, replacement: Signer, nonce: str, expires_at: int):
    return sign_rotation(
        current_signer=current,
        replacement_signer=replacement,
        intent=RotationIntent(
            current=current.identity,
            replacement=replacement.identity,
            subject="provisioning:storefront",
            authority="provisioning",
            nonce=nonce,
            overlap_seconds=0,
            expires_at=expires_at,
        ),
    )


def _rotate_case(world: World, *, expire: bool) -> DoubleDispatchCase:
    expires_at = START + 300
    first = _rotation(STOREFRONT_SIGNER, _REPLACEMENT, "dd-rotation", expires_at)

    async def later_write():
        await world.operator.rotate_trusted_principal(
            "seller", stated(_rotation(_REPLACEMENT, _SUCCESSOR, "dd-later-rotation", expires_at))
        )
        if expire:
            world.source.set(expires_at + 1)

    return _case(
        "provisioning_identity_rotate",
        lambda identity: world.operator.rotate_trusted_principal("seller", stated(first), _headers=identity),
        later_write,
    )


def _set_time(world: World) -> DoubleDispatchCase:
    return _case(
        "provisioning_system_time",
        lambda identity: world.operator.set_time({"now": START + 100}, _headers=identity),
        lambda: world.operator.set_time({"now": START + 200}),
    )


# -- jobs ---------------------------------------------------------------------


class _HeldQueue:
    """A job queue holding what it is given: the job stays queued."""

    async def enqueue(self, job_id: str) -> None:
        return None


def _cancel(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}

    async def setup():
        await _register_host(world)
        submitted = await _container_module.resolved_job_engine.submit(
            offering_mode="vm", action="create", host_id=HOST,
            params={"vm_target": "agent-vm-cancelled"}, job_queue=_HeldQueue(),
        )
        state["job"] = submitted.job_id

    async def later_write():
        # The worker dequeues the job after its cancellation.
        await _container_module.resolved_job_engine.process_job(state["job"])

    return _case(
        "provisioning_job_cancel_admin",
        lambda identity: world.operator.cancel_job(state["job"], _headers=identity),
        later_write,
        setup=setup,
    )


def _vm_job(
    world: World,
    operation: str,
    submit: Callable[[ComputeProvisioningClient, dict[str, str]], Awaitable[JobAccepted]],
) -> DoubleDispatchCase:
    """A VM job route: ``submit`` sends it through the client under a request's
    identity, and its repeat answers the job the first request submitted."""
    state: dict[str, str] = {}

    async def send(identity: dict[str, str]):
        answer = await submit(world.operator, identity)
        state.setdefault("job", answer.job_id)
        return answer.job_id

    async def later_write():
        # A later job on the same host and guest, and every job run.
        await world.wait_until_idle()
        await world.operator.shutdown_vm(HOST, VM_NAME, {})
        await world.wait_until_idle()

    async def current():
        return (await world.operator.get_job(state["job"])).job_id

    return _case(
        operation, send, later_write, setup=lambda: _register_host(world), current=current
    )


_VM_ACTIONS = {
    "start": ComputeProvisioningClient.start_vm,
    "shutdown": ComputeProvisioningClient.shutdown_vm,
    "reboot": ComputeProvisioningClient.reboot_vm,
    "destroy": ComputeProvisioningClient.destroy_vm,
    "undefine": ComputeProvisioningClient.undefine_vm,
    "reset-password": ComputeProvisioningClient.reset_password,
}


def _vm_action(world: World, action: str) -> DoubleDispatchCase:
    method = _VM_ACTIONS[action]
    return _vm_job(
        world,
        f"provisioning_vm_{action.replace('-', '_')}",
        lambda vm, identity: method(vm, HOST, VM_NAME, {}, _headers=identity),
    )


# -- hosts, pools and relays --------------------------------------------------


def _host_create(world: World) -> DoubleDispatchCase:
    body = HostCreate(host_id="kvm-dd", connection=ssh_connection(ssh_host="192.0.2.41", key_path="/keys/id"))
    return _case(
        "provisioning_host_create",
        lambda identity: world.operator.register_host(stated(body), _headers=identity),
        lambda: world.operator.update_host("kvm-dd", stated(HostUpdate(enabled=False))),
    )


def _pool(pool_id: str) -> PoolCreate:
    return PoolCreate(
        id=pool_id, label=pool_id, provider="vm.ansible",
        policy_tags={"advertisable_modes": [], "capacity_backing": "backed"},
        provider_config={"playbook_path": "playbooks/vm-operations.yaml"},
    )


def _pool_create(world: World) -> DoubleDispatchCase:
    return _case(
        "provisioning_pool_create",
        lambda identity: world.clients.operator.create_pool(stated(_pool("pool-dd")), _headers=identity),
        lambda: world.clients.operator.patch_pool("pool-dd", stated(PoolUpdate(label="Renamed"))),
    )


_POOLS_DOCUMENT = """
pools:
  - id: default
    label: Default Pool
    provider: vm.ansible
    policy_tags:
      deliverable_modes: [bare_metal, vm]
      advertisable_modes: [bare_metal, vm]
      capacity_backing: backed
  - id: pool-dd-validated
    label: Validated
    provider: vm.ansible
    policy_tags:
      advertisable_modes: []
      capacity_backing: backed
    provider_config:
      playbook_path: playbooks/vm-operations.yaml
"""


def _pools_validate(world: World) -> DoubleDispatchCase:
    return _case(
        "provisioning_pools_validate",
        lambda identity: world.clients.operator.validate_pools({"yaml_text": _POOLS_DOCUMENT}, _headers=identity),
        lambda: world.clients.operator.create_pool(stated(_pool("pool-dd-validated"))),
    )


def _relay_create(world: World) -> DoubleDispatchCase:
    return _case(
        "provisioning_relay_create",
        lambda identity: world.operator.create_relay(stated(_relay()), _headers=identity),
        lambda: world.operator.update_relay("site-a", stated(RelayUpdate(relay_addr="203.0.113.10"))),
    )


def _relay_activate(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}

    async def setup():
        await world.operator.create_relay(stated(_relay()))
        state["kid"] = (await world.operator.stage_relay_grant_key("site-a")).kid

    return _case(
        "provisioning_relay_grant_key_activate",
        lambda identity: world.operator.activate_relay_grant_key(
            "site-a", stated(RelayGrantKeyActivate(kid=state["kid"])), _headers=identity
        ),
        lambda: world.operator.stage_relay_grant_key("site-a"),
        setup=setup,
    )


# -- the hosted site ----------------------------------------------------------


def _placement(key: str) -> dict[str, Any]:
    return {"placement_key": key, "claim": _CLAIM, "deal_ref": {}}


def _probe(world: World) -> DoubleDispatchCase:
    return _case(
        "capacity_probe",
        lambda identity: world.seller.probe({"claim": _CLAIM}, _headers=identity),
        lambda: world.seller.reserve(_placement("dd-other:hold")),
        setup=lambda: _declared_unit(world),
    )


def _reserve(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}

    async def send(identity: dict[str, str]):
        placed = await world.seller.reserve(
            _placement("dd-deal:hold"), _headers=identity
        )
        state.setdefault("id", placed.reservation.capacity_reservation_id)
        return placed

    return _case(
        "capacity_reserve",
        send,
        lambda: world.seller.release({"capacity_reservation_id": state["id"]}),
        setup=lambda: _declared_unit(world),
    )


_WINDOW = {
    "lease_start_utc": "2026-11-15T00:00:00+00:00",
    "lease_end_utc": "2099-01-01T00:00:00+00:00",
}


def _held(world: World, state: dict[str, str], *, committed: bool = False):
    async def setup():
        await _declared_unit(world)
        placed = await world.seller.reserve(_placement("dd-deal:hold"))
        state["id"] = placed.reservation.capacity_reservation_id
        if committed:
            await world.seller.commit(state["id"], _WINDOW)

    return setup


def _commit(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}
    return _case(
        "capacity_commit",
        lambda identity: world.seller.commit(state["id"], _WINDOW, _headers=identity),
        lambda: world.seller.truncate_lease(state["id"], {"lease_end_utc": "2098-01-01T00:00:00+00:00"}),
        setup=_held(world, state),
    )


def _release(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}
    return _case(
        "capacity_release",
        lambda identity: world.seller.release(
            {"capacity_reservation_id": state["id"]}, _headers=identity
        ),
        lambda: world.seller.reserve(_placement("dd-later:hold")),
        setup=_held(world, state),
    )


def _truncate(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}
    return _case(
        "capacity_truncate_lease",
        lambda identity: world.seller.truncate_lease(
            state["id"], {"lease_end_utc": "2098-01-01T00:00:00+00:00"}, _headers=identity
        ),
        lambda: world.seller.truncate_lease(state["id"], {"lease_end_utc": "2097-01-01T00:00:00+00:00"}),
        setup=_held(world, state, committed=True),
    )


def _activate(world: World) -> DoubleDispatchCase:
    state: dict[str, str] = {}
    return _case(
        "capacity_activate_lease",
        lambda identity: world.seller.activate_lease(state["id"], _headers=identity),
        lambda: world.seller.truncate_lease(state["id"], {"lease_end_utc": "2098-01-01T00:00:00+00:00"}),
        setup=_held(world, state, committed=True),
    )


# -- the mock profile's dry runs ----------------------------------------------


def _evaluate_vm(world: World) -> DoubleDispatchCase:
    job = {"host": HOST, "vm_target": "eval-target", "vm_action": "create"}
    rule = {"rule_id": "dd-vm", "match": {"vm_action": "create"}, "fail_with": "refused for the case"}
    return _case(
        "provisioning_test_job_evaluate",
        lambda identity: world.operator.evaluate_vm_job(job, _headers=identity),
        lambda: world.operator.add_vm_mock_rule(rule),
        setup=lambda: _register_host(world),
    )


def _evaluate_bare_metal(world: World) -> DoubleDispatchCase:
    job = {"host": HOST, "action": NODE_GRANT_ACCESS_ACTION}
    rule = {"rule_id": "dd-bm", "match": {"action": NODE_GRANT_ACCESS_ACTION}, "fail_with": "refused for the case"}
    return _case(
        "provisioning_test_bare_metal_job_evaluate",
        lambda identity: world.operator.evaluate_bare_metal_job(job, _headers=identity),
        lambda: world.operator.add_bare_metal_mock_rule(rule),
        setup=lambda: _register_host(world),
    )


CASES: dict[str, Callable[[World], DoubleDispatchCase]] = {
    "lease-terminate": _terminate,
    "lease-release-oversight": _release_oversight,
    "lease-force-release": _force_release,
    "fulfillment-schedule": _schedule_after_release,
    "fulfillment-schedule-pool-stopped-delivering": _schedule_after_the_pool_stopped_delivering,
    "fulfillment-begin": _begin,
    "fulfillment-teardown": _teardown,
    "fulfillment-validate": _validate,
    "identity-rotate": lambda world: _rotate_case(world, expire=False),
    "identity-rotate-intent-expired": lambda world: _rotate_case(world, expire=True),
    "system-time": _set_time,
    "job-cancel": _cancel,
    "vm-create": lambda world: _vm_job(
        world,
        "provisioning_vm_create",
        lambda vm, identity: vm.create_vm(HOST, stated(CreateVmRequest(vm_target=VM_NAME)), _headers=identity),
    ),
    **{
        f"vm-{action}": (lambda action: lambda world: _vm_action(world, action))(action)
        for action in _VM_ACTIONS
    },
    "vm-list": lambda world: _vm_job(
        world, "provisioning_vm_list", lambda vm, identity: vm.list_vms(HOST, _headers=identity)
    ),
    "vm-monitor": lambda world: _vm_job(
        world, "provisioning_vm_monitor", lambda vm, identity: vm.monitor_vm(HOST, VM_NAME, _headers=identity)
    ),
    "host-capacity": lambda world: _vm_job(
        world, "provisioning_host_capacity", lambda vm, identity: vm.check_capacity(HOST, _headers=identity)
    ),
    "host-diagnostics": lambda world: _vm_job(
        world,
        "provisioning_host_diagnostics",
        lambda vm, identity: vm.diagnose_host(HOST, management_unit="operator-agent.service", _headers=identity),
    ),
    "host-create": _host_create,
    "pool-create": _pool_create,
    "pools-validate": _pools_validate,
    "relay-create": _relay_create,
    "relay-grant-key-activate": _relay_activate,
    "capacity-probe": _probe,
    "capacity-reserve": _reserve,
    "capacity-commit": _commit,
    "capacity-release": _release,
    "capacity-truncate-lease": _truncate,
    "capacity-activate-lease": _activate,
    "vm-evaluate-job": _evaluate_vm,
    "bare-metal-evaluate-job": _evaluate_bare_metal,
}


@pytest.mark.parametrize("name", sorted(CASES))
async def test_a_rerun_mutation_retried_after_a_later_write_changes_nothing(world, name):
    await run_double_dispatch(CASES[name](world), snapshot=_snapshot)


# The GET routes that write: each submits a job, keyed by the request's
# operation ID, so a re-run after a later job on the same host must submit none.
_JOB_SUBMITTING_READS = frozenset({
    "provisioning_host_capacity",
    "provisioning_host_diagnostics",
    "provisioning_vm_list",
    "provisioning_vm_monitor",
})


def _rerun_mutations() -> set[str]:
    """Every operation the service serves that re-runs an exact retry and writes:
    each that is not a GET, and each GET that submits a job."""
    return {
        operation.signed_operation
        for operation in SPECIFICATION.operations
        if operation.exact_retry is ExactRetry.RERUN
        and (operation.method != "GET" or operation.signed_operation in _JOB_SUBMITTING_READS)
    }


async def test_every_rerun_mutation_has_a_double_dispatch_case(world):
    assert_complete(_rerun_mutations(), [factory(world) for factory in CASES.values()])
