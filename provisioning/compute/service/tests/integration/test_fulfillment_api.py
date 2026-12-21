"""Integration tests for the durable fulfillment-acceptance HTTP surface.

Exercises ``POST /api/v1/fulfillment/{validate,begin}`` end to end: a real
FastAPI app, a real SQLite-backed ``FulfillmentUnitOfWork``, VM's real
``JobFulfillmentProvider``, and a real ``AsyncJobQueue``-backed
job authority (only the Ansible runner itself is mocked, per this
suite's usual boundary). Unlike the unit suites (``kit/fulfillment``'s
orchestration tests, and ``JobFulfillmentProvider``'s unit
tests), nothing here is a fake or a mock of the persistence/dispatch path
itself: assertions read the actual persisted ``prepared_create_operation``
and ``provider_metadata`` columns back out of the database after a real
HTTP round trip.

Coverage:
  - ``begin`` persists a versioned, typed prepared-create envelope before
    dispatch, containing every VM create field and the pool's provider
    configuration snapshot.
  - The dispatched Ansible job is correlated by its capacity reservation and
    carries the deterministic ``{capacity_reservation_id}:create`` idempotency
    key.
  - ``begin`` is idempotent for an equivalent retry: no second job.
  - ``validate`` performs the identical preparation/validation path but
    persists nothing and dispatches nothing.
  - Teardown preparation produces the same shape of typed, versioned input,
    with exact teardown identity derived from the durable create metadata.

Teardown dispatch through the durable orchestrator has its own HTTP
endpoint, ``POST /fulfillment/{fulfillment_id}/begin-teardown``, covered by
``test_compute_contract_api.py``. The teardown test below instead drives
the ``JobFulfillmentProvider`` directly against this fixture's real
job engine and session, proving the provider-level contract the endpoint
calls into.
"""

from __future__ import annotations
from compute_provisioning_ansible import MockAnsibleRunner, ssh_connection
from compute_provisioning_ansible.runner import AnsibleResult

import uuid
from datetime import datetime
from typing import Any

import httpx
import pytest
from httpx import ASGITransport

from compute_provisioning.jobs.db import JobRecord
from compute_provisioning_service import container as _container_module
from compute_provisioning_client import (
    ComputeProvisioningClient,
    ComputeProvisioningError,
)
from compute_provisioning_contracts import (
    EndpointIdentity,
    FulfillmentRequestBody,
    FulfillmentScheduleRequest,
    FulfillmentScheduleResponse,
    FulfillmentStatusResponse,
    LeaseState,
    LeaseTermination,
)
from compute_provisioning_service.main import api, app
from . import bare_metal_deal, reservation_state
from .conftest import SERVICE_AUTHORITIES, STOREFRONT_SIGNER, fake_create_stdout
from market_fulfillment import (
    CREATE_COMPENSATION,
    FulfillmentOrchestrator,
    PhysicalSettlementRequest,
    ProviderRegistry,
    SettlementRecord,
    SettlementRecordState,
    SettlementRepository,
    SettlementResource,
    SettlementResult,
)
from market_fulfillment.fulfillment_persistence import (
    SqlAlchemyFulfillmentTransaction,
    SqlAlchemyFulfillmentUnitOfWork,
)
from market_core import VersionedEnvelope
from compute_provisioning.relays import (
    Relay,
    RelayPortAllocator,
    RelayPortLease,
    RelayService,
)
from vm_provisioning_adapter.guest_names import fulfillment_guest_name
from vm_provisioning_adapter.codec import VM_RESULT_FACTS
from vm_provisioning_adapter.services.mock_output import (
    mock_guest_host_key,
    shipped_output,
    vm_mock_output,
)
from market_resource_pools_contracts import PoolCreate, PoolUpdate
from compute_provisioning_contracts import HostCreate, RelayCreate

_PLAYBOOK_PATH = "playbooks/vm-operations.yaml"
_PROVIDER_CONFIG = {"playbook_path": _PLAYBOOK_PATH, "extra_vars": {"region": "eu"}}

class FulfillmentApi:
    """Call-shape adapter over the canonical `ComputeProvisioningClient`.

    Every request below goes through the client production code uses. That is
    the point: a helper that built its own request bodies would prove the
    server accepts *those* bodies, and could then drift from the shipped client
    indefinitely while staying green — the failure
    `docs/guidance/engineering/integration-tests.md`, "No raw calls: the typed
    client is the contract", names.

    What remains here is argument shape and unwrapping. A refused request
    raises ``ComputeProvisioningError`` carrying the HTTP status, so rejection
    cases assert through the client too.
    """

    def __init__(self, client: ComputeProvisioningClient) -> None:
        self._client = client

    @staticmethod
    def _body(capacity_reservation_id: str, market: str, fulfillment_request: dict):
        return FulfillmentRequestBody(
            capacity_reservation_id=capacity_reservation_id,
            market=market,
            fulfillment_request=fulfillment_request,
        )

    async def validate(
        self, capacity_reservation_id: str, market: str, fulfillment_request: dict
    ) -> dict:
        response = await self._client.validate_fulfillment(
            self._body(capacity_reservation_id, market, fulfillment_request)
        )
        return response.model_dump(mode="json")

    async def begin(
        self, capacity_reservation_id: str, market: str, fulfillment_request: dict
    ) -> dict:
        response = await self._client.begin_fulfillment(
            self._body(capacity_reservation_id, market, fulfillment_request)
        )
        return response.model_dump(mode="json")

    @staticmethod
    def dispatched_job(job_id: str) -> dict:
        """The correlation identity of a job the provider dispatched.

        The identity (reservation, ``idempotency_key``, ``action_kind``) is the
        job authority's own state, which no route serves; it is read from the
        database the app composed, so it is the state the app wrote.
        """
        with _container_module.resolved_session_factory() as db:
            job = db.get(JobRecord, job_id)
            assert job is not None, f"no job {job_id!r}"
            return {
                "capacity_reservation_id": job.capacity_reservation_id,
                "offering_mode": job.offering_mode,
                "action_kind": job.action_kind,
                "idempotency_key": job.idempotency_key,
            }

    async def status(self, fulfillment_id: str) -> FulfillmentStatusResponse:
        return await self._client.get_fulfillment_status(fulfillment_id)

    async def result(self, fulfillment_id: str) -> VersionedEnvelope[dict[str, Any]]:
        return await self._client.get_fulfillment_result(fulfillment_id)

    async def endpoint_identity(self, fulfillment_id: str) -> VersionedEnvelope[EndpointIdentity]:
        return await self._client.get_fulfillment_endpoint_identity(fulfillment_id)

    async def schedule(
        self, capacity_reservation_id: str, market: str
    ) -> FulfillmentScheduleResponse:
        return await self._client.schedule_resource(
            FulfillmentScheduleRequest(
                capacity_reservation_id=capacity_reservation_id, market=market
            )
        )


@pytest.fixture
async def fulfillment(client_and_queue) -> FulfillmentApi:
    async with ComputeProvisioningClient(
        "http://test",
        signer=STOREFRONT_SIGNER,
        caller_role="seller",
        expected_authorities=SERVICE_AUTHORITIES,
        transport=ASGITransport(app=app),
    ) as client:
        yield FulfillmentApi(client)


def _fulfillment_request(**overrides: Any) -> dict:
    payload = {
        "vm_ram": 8192,
        "vm_vcpus": 4,
        "vm_disk_size": "80G",
        "vm_os_variant": "ubuntu22.04",
        "ssh_pubkey": "ssh-ed25519 AAAAtest",
    }
    payload.update(overrides)
    return {"kind": "vm.fulfillment.request", "schema_version": 1, "payload": payload}


async def _reserved_capacity(
    pool_id: str,
    *,
    claim: dict[str, Any] | None = None,
    provider_config: dict[str, Any] = _PROVIDER_CONFIG,
    lease_duration_seconds: int | None = None,
) -> str:
    """Register a pool + VM resource and reserve capacity against it.

    The reserve-only half of ``_scheduled_reservation`` below, factored out
    so ``TestScheduleEndpoint`` can drive scheduling itself through HTTP
    instead of the direct service call ``_scheduled_reservation`` uses.
    """
    resource_pool_service = _container_module.resolved_resource_pool_service
    capacity_ledger_service = _container_module.resolved_capacity_ledger_service

    resource_pool_service.create_pool(
        PoolCreate(
            id=pool_id,
            label=pool_id,
            provider="vm.ansible",
            policy_tags={"advertisable_modes": ["vm"], "capacity_backing": "backed", "deliverable_modes": ["vm"]},
            provider_config=provider_config,
        )
    )
    # The host the declaration is delivered through; every job is submitted
    # against a registered host.
    hosts = _container_module.resolved_host_authority
    if hosts.get_host("kvm-fulfillment-1") is None:
        hosts.register_host(HostCreate(
            host_id="kvm-fulfillment-1",
            connection=ssh_connection(ssh_host="192.0.2.30", key_path="/keys/id"),
            pool_id=pool_id,
        ))
    capacity_ledger_service.register_resource(
        resource_id=f"{pool_id}-r1",
        resource_type="compute.gpu",
        total_units=4,
        pool_id=pool_id,
        host_id="kvm-fulfillment-1", attributes={},
        capacity={"gpu_count": 4, "vcpu_count": 32, "ram_gb": 256, "disk_gb": 2000},
    )
    reservation_claim = {"offering_mode": "vm", **(claim or {"gpu_count": 1})}
    reserved = capacity_ledger_service.reserve(
        placement_key=f"placement-{uuid.uuid4()}",
        claim=reservation_claim,
        deal_ref={"agreement_id": f"agreement-{pool_id}", "market": "vms"},
        lease_duration_seconds=lease_duration_seconds,
    )
    assert reserved is not None
    return reserved["capacity_reservation_id"]


async def _scheduled_reservation(
    pool_id: str = "pool-fulfillment-a",
    *,
    claim: dict[str, Any] | None = None,
    provider_config: dict[str, Any] = _PROVIDER_CONFIG,
    lease_duration_seconds: int | None = None,
) -> str:
    """Register a pool + VM resource, reserve capacity, and schedule it.

    Direct service calls, not HTTP, for the reserve step (the storefront's
    capacity reservation has no HTTP surface in this service; it lives at
    the site authority). Scheduling itself now has an HTTP endpoint
    (``POST /fulfillment/schedule``, see ``TestScheduleEndpoint`` below) but
    this helper keeps calling the scheduler directly, matching
    kit/fulfillment's own scheduler tests, so the many existing fixtures
    built on top of it are unaffected by this section's addition.
    """
    physical_settlement_scheduler = (
        _container_module.resolved_physical_settlement_scheduler
    )
    capacity_reservation_id = await _reserved_capacity(
        pool_id,
        claim=claim,
        provider_config=provider_config,
        lease_duration_seconds=lease_duration_seconds,
    )

    physical_settlement_scheduler.schedule_resource(
        PhysicalSettlementRequest(
            capacity_reservation_id=capacity_reservation_id, market="vms"
        )
    )
    return capacity_reservation_id


class TestBeginPersistsPreparedCreateInput:
    async def test_persisted_prepared_operation_contains_every_create_field(
        self, fulfillment: FulfillmentApi
    ):
        # vm_ram/vm_vcpus/vm_disk_size below are asserted from the
        # *reservation's* committed dimensions now, not from
        # _fulfillment_request()'s payload (which still carries them, but
        # they are deliberately ignored: the provider derives shape from
        # the committed reservation, never from the caller-supplied
        # request).
        capacity_reservation_id = await _scheduled_reservation(
            claim={"dimensions": {
                "gpu_count": 1, "vcpu_count": 4, "ram_gb": 8, "disk_gb": 80,
            }},
        )

        result = await fulfillment.begin(
            capacity_reservation_id, "vms", _fulfillment_request()
        )
        assert result["state"] == "dispatching"

        session_factory = _container_module.resolved_session_factory
        with session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            assert record is not None
            prepared = record.prepared_create_operation
            assert prepared["kind"] == "compute.job-fulfillment.operation"
            assert prepared["schema_version"] == 1

            operation = prepared["payload"]
            assert operation["capacity_reservation_id"] == capacity_reservation_id
            assert operation["operation"] == "create"
            # Provisioning names the guest from the reservation.
            guest = fulfillment_guest_name(capacity_reservation_id)
            assert (operation["host_id"], operation["executor_target"]) == (
                "kvm-fulfillment-1", guest,
            )

            params = operation["parameters"]
            assert params["host_id"] == "kvm-fulfillment-1"
            assert params["vm_target"] == guest
            assert params["vm_ram"] == 8192
            assert params["vm_vcpus"] == 4
            assert params["vm_disk_size"] == "80G"
            assert params["vm_os_variant"] == "ubuntu22.04"
            assert params["ssh_pubkey"] == "ssh-ed25519 AAAAtest"
            assert params["escrow_uid"] == capacity_reservation_id
            assert params["playbook_path"] == _PLAYBOOK_PATH
            assert params["provider_extra_vars"] == {"region": "eu"}
            assert params["gpu_provisioned"] is True
            assert params["vm_gpu_count"] == 1

            metadata = record.provider_metadata
            assert metadata["host_id"] == "kvm-fulfillment-1"
            assert metadata["executor_target"] == guest
            assert metadata["operation"] == "create"
            assert metadata["create_job_id"]

    async def test_dispatched_job_is_correlated_by_its_reservation_and_a_deterministic_key(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _scheduled_reservation()

        result = await fulfillment.begin(
            capacity_reservation_id, "vms", _fulfillment_request()
        )

        session_factory = _container_module.resolved_session_factory
        with session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            job_id = record.provider_metadata["create_job_id"]

        job = fulfillment.dispatched_job(job_id)
        assert job["idempotency_key"] == f"{capacity_reservation_id}:create"
        assert job["capacity_reservation_id"] == capacity_reservation_id
        assert result["fulfillment_id"]

    async def test_equivalent_retry_does_not_dispatch_a_second_job(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _scheduled_reservation()
        request = _fulfillment_request()

        first = await fulfillment.begin(capacity_reservation_id, "vms", request)
        second = await fulfillment.begin(capacity_reservation_id, "vms", request)

        assert first["fulfillment_id"] == second["fulfillment_id"]

        session_factory = _container_module.resolved_session_factory
        with session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            first_job_id = record.provider_metadata["create_job_id"]

        # A conflicting retry (different requirements) is rejected rather
        # than silently redispatched or overwriting the accepted request.
        #
        # Named as the service's own rejection. This previously expected an
        # AssertionError — which came from the test helper's internal status
        # check, not from the service, and would equally have been raised by
        # any other non-200. Going through the canonical client means the
        # rejection itself is what is asserted.
        with pytest.raises(ComputeProvisioningError) as excinfo:
            await fulfillment.begin(
                capacity_reservation_id, "vms", _fulfillment_request(vm_ram=16384)
            )
        assert "fulfillment_conflict" in str(excinfo.value)

        with session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            assert record.provider_metadata["create_job_id"] == first_job_id


class TestARepeatedBeginAdoptsTheAcceptedFulfillment:
    async def test_beginning_again_with_the_same_request_returns_the_same_fulfillment(
        self, fulfillment: FulfillmentApi
    ):
        """A storefront that retries a deal from the start (a hosted VM deal
        deferred after provisioning, say) begins fulfillment again for the same
        reservation with the same request; it gets the fulfillment already
        accepted back, and nothing is dispatched a second time."""
        capacity_reservation_id = await _scheduled_reservation()

        first = await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())
        again = await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())

        assert again["fulfillment_id"] == first["fulfillment_id"]

        with _container_module.resolved_session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            assert record.fulfillment_id == first["fulfillment_id"]
            creates = (
                db.query(JobRecord)
                .filter(
                    JobRecord.capacity_reservation_id == capacity_reservation_id,
                    JobRecord.action_kind == "create",
                )
                .count()
            )
        assert creates == 1


class TestValidateIsSideEffectFree:
    async def test_validate_persists_and_dispatches_nothing(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _scheduled_reservation()

        result = await fulfillment.validate(
            capacity_reservation_id, "vms", _fulfillment_request()
        )
        assert result["valid"] is True

        session_factory = _container_module.resolved_session_factory
        with session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            assert record.prepared_create_operation is None
            assert record.fulfillment_id is None
            assert record.state == "assigned"

    async def test_validate_reports_invalid_requirements_without_raising(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _scheduled_reservation()

        result = await fulfillment.validate(
            capacity_reservation_id,
            "vms",
            _fulfillment_request(vm_ram=-1),
        )
        assert result["valid"] is False
        assert result["issues"]

    async def test_a_request_naming_the_guest_is_invalid(self, fulfillment: FulfillmentApi):
        """Provisioning names the guest; a storefront naming one is refused."""
        capacity_reservation_id = await _scheduled_reservation()

        result = await fulfillment.validate(
            capacity_reservation_id,
            "vms",
            _fulfillment_request(vm_target="tenant-chosen-by-storefront"),
        )
        assert result["valid"] is False
        assert "vm_target" in str(result["issues"])

    async def test_a_request_naming_a_relay_is_invalid(self, fulfillment: FulfillmentApi):
        """The relay a host dials is its pool's; a request cannot name one."""
        capacity_reservation_id = await _scheduled_reservation()

        # A documentation-range address, never a real relay.
        result = await fulfillment.validate(
            capacity_reservation_id,
            "vms",
            _fulfillment_request(connectivity={"relay_addr": "198.51.100.1"}),
        )
        assert result["valid"] is False
        assert "connectivity" in str(result["issues"])


class TestARequestNamingARelayIsRefused:
    async def test_begin_refuses_it_and_stores_nothing(self, fulfillment: FulfillmentApi):
        """Preparation refuses the request inside the acceptance transaction, so
        the caller's relay token never reaches the settlement record."""
        capacity_reservation_id = await _scheduled_reservation()

        # A documentation-range address and a placeholder token, never real.
        with pytest.raises(ComputeProvisioningError) as refused:
            await fulfillment.begin(
                capacity_reservation_id,
                "vms",
                _fulfillment_request(
                    connectivity={"relay_addr": "198.51.100.1", "relay_token": "caller-token"}
                ),
            )
        assert refused.value.status_code == 422

        with _container_module.resolved_session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            assert record.fulfillment_id is None
            assert record.fulfillment_request is None
            assert record.state == "assigned"
            assert db.query(JobRecord).filter(
                JobRecord.capacity_reservation_id == capacity_reservation_id
            ).count() == 0


class TestTeardownPreparation:
    """JobFulfillmentProvider.prepare_teardown/dispatch_teardown, driven
    directly against this fixture's real job engine and session -- the
    provider-level contract the teardown endpoint calls into (see the module
    docstring).
    """

    async def test_prepared_teardown_derives_exact_identity_from_create_metadata(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _scheduled_reservation("pool-fulfillment-b")
        begin_result = await fulfillment.begin(
            capacity_reservation_id, "vms", _fulfillment_request()
        )

        session_factory = _container_module.resolved_session_factory
        with session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            provider_metadata = dict(record.provider_metadata)
            pool_id = record.pool_id
            settlement_resource_id = record.settlement_resource_id

        resource_pool_service = _container_module.resolved_resource_pool_service
        with session_factory() as db:
            pool = resource_pool_service.get_pool_in_session(db, pool_id)
            pool_config = dict(pool.provider_config)

        provider = api.container.vm_runtime().fulfillment_provider()
        settlement_result = SettlementResult(
            capacity_reservation_id=capacity_reservation_id,
            fulfillment_id=begin_result["fulfillment_id"],
            resource=SettlementResource(
                settlement_resource_id=settlement_resource_id,
                offering_mode="vm",
                pool_id=pool_id,
                resource_kind="compute.gpu",
                provider="vm.ansible",
                host_id="kvm-fulfillment-1", attributes={},
            ),
            provisioned_resources=(),
            provider_metadata=provider_metadata,
        )

        prepared = provider.prepare_teardown(settlement_result, pool_config)
        assert prepared.kind == "compute.job-fulfillment.operation"
        assert prepared.schema_version == 1
        assert prepared.payload["capacity_reservation_id"] == capacity_reservation_id
        assert prepared.payload["operation"] == "teardown"
        assert prepared.payload["create_job_id"] == provider_metadata["create_job_id"]
        teardown_params = prepared.payload["parameters"]
        assert teardown_params["host_id"] == "kvm-fulfillment-1"
        assert teardown_params["vm_target"] == fulfillment_guest_name(capacity_reservation_id)
        assert teardown_params["vm_action"] == "vm_remove"
        assert teardown_params["escrow_uid"] == capacity_reservation_id
        assert teardown_params["playbook_path"] == _PLAYBOOK_PATH

        # The job runs as soon as it is enqueued, against this registered host.
        result = await provider.dispatch_teardown(
            VersionedEnvelope.model_validate(prepared.model_dump(mode="json"))
        )
        teardown_job_id = result.provider_metadata["teardown_job_id"]
        assert teardown_job_id
        assert teardown_job_id != provider_metadata["create_job_id"]

        job = fulfillment.dispatched_job(teardown_job_id)
        assert job["idempotency_key"] == f"{capacity_reservation_id}:teardown"
        assert job["action_kind"] == "teardown"

        # The contract action is "teardown"; the job runs the executor action
        # its parameters name, which has a registered executor.
        processed = await _container_module.resolved_job_engine.wait_for_terminal(
            teardown_job_id, timeout=5
        )
        assert processed.status == "succeeded", processed.error


class TestPoolConfigFrozenAtAcceptance:
    """Proves the guarantee `get_pool_in_session` exists to provide: pool
    configuration is frozen into the prepared envelope at acceptance time,
    not re-read live. Without this, a pool edit after acceptance could
    silently change what an already-accepted, already-dispatched fulfillment
    would redispatch with on crash recovery.
    """

    async def test_pool_config_mutation_after_acceptance_does_not_change_persisted_input(
        self, fulfillment: FulfillmentApi
    ):
        pool_id = "pool-fulfillment-mutation"
        capacity_reservation_id = await _scheduled_reservation(pool_id)

        await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())

        session_factory = _container_module.resolved_session_factory
        with session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            frozen_params = record.prepared_create_operation["payload"]["parameters"]
            assert frozen_params["playbook_path"] == _PLAYBOOK_PATH
            assert frozen_params["provider_extra_vars"] == {"region": "eu"}

        # Mutate the pool's live provider configuration after acceptance.
        resource_pool_service = _container_module.resolved_resource_pool_service
        resource_pool_service.update_pool(
            pool_id,
            PoolUpdate(
                provider_config={
                    "playbook_path": "playbooks/mutated-after-acceptance.yaml",
                    "extra_vars": {"region": "us"},
                }
            ),
        )

        # The live pool now shows the mutation...
        with session_factory() as db:
            pool = resource_pool_service.get_pool_in_session(db, pool_id)
            assert pool.provider_config["playbook_path"] == (
                "playbooks/mutated-after-acceptance.yaml"
            )

        # ...but the already-persisted prepared operation does not, because
        # it was frozen into the row at acceptance time rather than kept as
        # a live reference to the pool.
        with session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            unchanged_params = record.prepared_create_operation["payload"]["parameters"]
            assert unchanged_params["playbook_path"] == _PLAYBOOK_PATH
            assert unchanged_params["provider_extra_vars"] == {"region": "eu"}

    async def test_a_pool_stating_no_playbook_freezes_the_services_into_the_job(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _scheduled_reservation(
            "pool-fulfillment-service-playbook", provider_config={}
        )

        await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())

        # The harness configures the service's VM playbook as this path.
        service_playbook = "/fake/playbook.yml"
        session_factory = _container_module.resolved_session_factory
        with session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            frozen = record.prepared_create_operation["payload"]["parameters"]
            job_id = record.provider_metadata["create_job_id"]
        assert frozen["playbook_path"] == service_playbook
        job = _container_module.resolved_job_engine.get_job(job_id)
        assert job.params["playbook_path"] == service_playbook


class TestAcknowledgementFailureRecovery:
    """Proves that if the provider accepts a job but the acknowledgement
    transaction (transaction 2) fails before recording it, a subsequent
    retry rediscovers the same job through the deterministic idempotency
    key rather than dispatching a duplicate -- the crash window the
    two-transaction acceptance design deliberately accepts (see
    `openspec/specs/fulfillment/architecture.md#fulfillment-acceptance-and-dispatch-acknowledgement`,
    "the acknowledgement gap is intentional").
    """

    async def test_retry_after_failed_acknowledgement_reuses_the_same_job(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _scheduled_reservation(
            "pool-fulfillment-ack-failure"
        )

        attempts = {"count": 0}

        class FaultyOnceTransaction(SqlAlchemyFulfillmentTransaction):
            def acknowledge_create(self, *args, **kwargs):
                attempts["count"] += 1
                if attempts["count"] == 1:
                    raise RuntimeError("simulated acknowledgement failure")
                return super().acknowledge_create(*args, **kwargs)


        session_factory = _container_module.resolved_session_factory
        resource_pool_service = _container_module.resolved_resource_pool_service
        provider = api.container.vm_runtime().fulfillment_provider()
        faulty_orchestrator = FulfillmentOrchestrator(
            provider_registry=ProviderRegistry({"vm.ansible": provider}),
            unit_of_work=SqlAlchemyFulfillmentUnitOfWork(
                session_factory=session_factory,
                pool_service=resource_pool_service,
                transaction_type=FaultyOnceTransaction,
            ),
        )
        request = VersionedEnvelope.model_validate(_fulfillment_request())

        with pytest.raises(RuntimeError, match="simulated acknowledgement failure"):
            await faulty_orchestrator.begin_fulfillment(
                capacity_reservation_id, "vms", request
            )

        with session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            assert record.state == "dispatch_pending"
            assert dict(record.provider_metadata or {}) == {}
            assert record.prepared_create_operation is not None

        # Retry: acknowledgement now succeeds, and the provider redispatches
        # the persisted prepared operation with the same idempotency key.
        result = await faulty_orchestrator.begin_fulfillment(
            capacity_reservation_id, "vms", request
        )
        assert result.state == "dispatching"

        with session_factory() as db:
            record = SettlementRepository().get(db, capacity_reservation_id)
            job_id = record.provider_metadata["create_job_id"]

            jobs = (
                db.query(JobRecord)
                .filter(
                    JobRecord.capacity_reservation_id == capacity_reservation_id,
                    JobRecord.action_kind == "create",
                )
                .all()
            )
            assert len(jobs) == 1
            assert jobs[0].id == job_id


class TestStatusAndResultQueries:
    """Integration coverage for the pull-based `GET /fulfillment/{id}/status`
    and `GET /fulfillment/{id}/result` endpoints, against the real HTTP
    surface, a real SQLite-backed repository, and -- for the active-state
    case -- a real `JobFulfillmentProvider.fetch_credentials` read of a
    `Credential` row inserted the same way the job-completion path would
    have written one.
    """

    async def test_status_reflects_dispatching_state_after_begin(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _scheduled_reservation(
            pool_id="pool-fulfillment-status"
        )
        begun = await fulfillment.begin(
            capacity_reservation_id, "vms", _fulfillment_request()
        )

        status = await fulfillment.status(begun["fulfillment_id"])
        assert status.fulfillment_id == begun["fulfillment_id"]
        assert status.capacity_reservation_id == capacity_reservation_id
        assert status.state == "dispatching"
        assert status.failure_reason is None

    async def test_status_unknown_id_is_404(self, fulfillment: FulfillmentApi):
        with pytest.raises(ComputeProvisioningError) as refused:
            await fulfillment.status("no-such-fulfillment")
        assert refused.value.status_code == 404
        assert "fulfillment_not_found" in str(refused.value)

    async def test_result_on_a_non_active_fulfillment_has_no_outputs_or_credentials(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _scheduled_reservation(
            pool_id="pool-fulfillment-result-pending"
        )
        begun = await fulfillment.begin(
            capacity_reservation_id, "vms", _fulfillment_request()
        )
        assert begun["state"] == "dispatching"

        result = await fulfillment.result(begun["fulfillment_id"])
        assert result.kind == "fulfillment.result.v1"
        assert result.payload["state"] == "dispatching"
        assert result.payload["provisioned_resources"] == []
        assert result.payload["domain_result"] is None

    async def test_result_unknown_id_is_404(self, fulfillment: FulfillmentApi):
        with pytest.raises(ComputeProvisioningError) as refused:
            await fulfillment.result("no-such-fulfillment")
        assert refused.value.status_code == 404
        assert "fulfillment_not_found" in str(refused.value)

    async def test_result_on_an_active_fulfillment_includes_live_credentials(
        self, fulfillment: FulfillmentApi, client_and_queue, fake_ansible
    ):
        # The create job runs to completion here, and it runs only against a
        # registered host record.
        await client_and_queue[0].family.register_host(HostCreate(
            host_id="kvm-fulfillment-1",
            connection=ssh_connection(ssh_host="10.0.0.1", ssh_user="root", key_path="/tmp/test-key"),
        ))
        capacity_reservation_id = await _scheduled_reservation(
            pool_id="pool-fulfillment-result-active"
        )
        # The run reports the guest provisioning names for this reservation, as
        # the role does, so its result carries delivery evidence.
        fake_ansible.wait_for_playbook.return_value = AnsibleResult(
            stdout=fake_create_stdout(fulfillment_guest_name(capacity_reservation_id)),
            stderr="",
            process_id=99999,
        )
        begun = await fulfillment.begin(
            capacity_reservation_id, "vms", _fulfillment_request()
        )
        fulfillment_id = begun["fulfillment_id"]

        # The job pipeline (mocked Ansible, real job engine) already wrote
        # real root/tenant Credential rows for this job when it succeeded
        # during `begin`; this section is only responsible for exposing
        # them through the pull endpoint, not for generating them.
        session_factory = _container_module.resolved_session_factory
        with session_factory() as db:
            SettlementRepository().add_provisioned_resource(
                db,
                capacity_reservation_id=capacity_reservation_id,
                provisioned_resource_id="provisioned-vm-result-2",
            )
            SettlementRepository().transition(db, capacity_reservation_id, "active")
            db.commit()

        payload = (await fulfillment.result(fulfillment_id)).payload
        assert payload["state"] == "active"
        assert [r["provisioned_resource_id"] for r in payload["provisioned_resources"]] == [
            "provisioned-vm-result-2"
        ]
        domain_result = payload["domain_result"]
        # The version 1 delivery a deployed storefront reads: its endpoints carry
        # no host keys, which only the endpoint identity read serves.
        assert (domain_result["kind"], domain_result["schema_version"]) == (
            "compute.access-delivery", 1)
        delivery = domain_result["payload"]
        assert set(delivery) == {"endpoints", "credentials", "ready_at"}
        assert all(set(endpoint) == {"protocol", "host", "port", "user"}
                   for endpoint in delivery["endpoints"])
        roles = {c["role"] for c in delivery["credentials"]}
        assert roles == {"root", "tenant"}
        # Only the allowlisted credential fields cross: no key path on the
        # host, no commands, no resource list of their own.
        for credential in delivery["credentials"]:
            assert set(credential) == {"role", "password", "key_type"}
            assert credential["password"]
        assert any(c["key_type"] for c in delivery["credentials"])
        (endpoint,) = delivery["endpoints"]
        assert endpoint["protocol"] == "ssh"
        assert endpoint["host"] and endpoint["port"] and endpoint["user"]
        assert delivery["ready_at"]
        # The guest's name and internal address stay in the job's own result.
        assert "vm_ip_internal" not in str(delivery)
        assert "vm_name" not in str(delivery)


class TestEndpointIdentityQuery:
    """The read of an active fulfillment's endpoint identity, through the typed
    client: answered only from what its create recorded, and 404 otherwise."""

    async def test_an_unknown_fulfillment_is_404(self, fulfillment: FulfillmentApi):
        with pytest.raises(ComputeProvisioningError) as refused:
            await fulfillment.endpoint_identity("no-such-fulfillment")
        assert refused.value.status_code == 404
        assert "fulfillment_not_found" in str(refused.value)

    async def test_a_fulfillment_not_yet_active_has_none(self, fulfillment: FulfillmentApi):
        capacity_reservation_id = await _scheduled_reservation(
            pool_id="pool-endpoint-identity-pending"
        )
        begun = await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())

        with pytest.raises(ComputeProvisioningError) as refused:
            await fulfillment.endpoint_identity(begun["fulfillment_id"])
        assert refused.value.status_code == 404
        assert "endpoint_identity_not_recorded" in str(refused.value)

    async def test_an_active_fulfillment_whose_create_recorded_none_is_404(
        self, fulfillment: FulfillmentApi, client_and_queue, fake_ansible
    ):
        """A create whose run reported no identity: the access delivery is served,
        and the identity is not found, never answered empty."""
        fulfillment_id, _ = await _active_vm_fulfillment(
            fulfillment, client_and_queue, fake_ansible, "pool-endpoint-identity-none"
        )

        delivery = (await fulfillment.result(fulfillment_id)).payload["domain_result"]
        assert (delivery["kind"], delivery["schema_version"]) == ("compute.access-delivery", 1)
        with pytest.raises(ComputeProvisioningError) as refused:
            await fulfillment.endpoint_identity(fulfillment_id)
        assert refused.value.status_code == 404
        assert "endpoint_identity_not_recorded" in str(refused.value)


class TestEndpointIdentityFromTheVmMock:
    """A VM create run by the mock Ansible runner, whose default output is the
    VM adapter's: the create fact the role prints, guest host key included."""

    @pytest.fixture
    def fake_ansible(self):
        return MockAnsibleRunner(default_output=vm_mock_output)

    async def test_a_vm_create_serves_its_guests_identity_on_its_delivered_endpoint(
        self, fulfillment: FulfillmentApi, client_and_queue, test_client
    ):
        """The identity repeats the access delivery's endpoint exactly, bound to
        the guest's key, with the instant the create succeeded."""
        await client_and_queue[0].family.register_host(HostCreate(
            host_id="kvm-fulfillment-1",
            connection=ssh_connection(ssh_host="10.0.0.1", ssh_user="root", key_path="/tmp/test-key"),
        ))
        capacity_reservation_id = await _scheduled_reservation(
            pool_id="pool-endpoint-identity-mock"
        )
        begun = await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())
        fulfillment_id = begun["fulfillment_id"]
        finished = await test_client.wait_for_job(
            reservation_state.create_job_id(capacity_reservation_id), timeout=5.0
        )
        assert finished["status"] == "succeeded", finished
        reservation_state.activate(
            capacity_reservation_id, "provisioned-pool-endpoint-identity-mock"
        )

        delivery = (await fulfillment.result(fulfillment_id)).payload["domain_result"]
        (endpoint,) = delivery["payload"]["endpoints"]
        identity = await fulfillment.endpoint_identity(fulfillment_id)
        with _container_module.resolved_session_factory() as db:
            (create,) = (
                db.query(JobRecord)
                .filter_by(capacity_reservation_id=capacity_reservation_id, action_kind="create")
                .all()
            )
            finished_at = create.finished_at

        assert (identity.kind, identity.schema_version) == ("compute.endpoint-identity", 1)
        assert identity.payload.fulfillment_id == fulfillment_id
        assert identity.payload.capacity_reservation_id == capacity_reservation_id
        (identified,) = identity.payload.endpoints
        assert identified.model_dump(include={"protocol", "host", "port", "user"}) == endpoint
        guest = fulfillment_guest_name(capacity_reservation_id)
        assert identified.host_keys == (mock_guest_host_key(guest),)
        assert identified.source == "guest_generated_at_create"
        assert identity.payload.gate_public_key is None
        assert identity.payload.recorded_at.replace(tzinfo=None) == finished_at


async def _active_vm_fulfillment(
    fulfillment: FulfillmentApi, client_and_queue, fake_ansible, pool_id: str
) -> tuple[str, str]:
    """A VM fulfillment whose create succeeded, made active: its id and its
    reservation's."""
    await client_and_queue[0].family.register_host(HostCreate(
        host_id="kvm-fulfillment-1",
        connection=ssh_connection(ssh_host="10.0.0.1", ssh_user="root", key_path="/tmp/test-key"),
    ))
    capacity_reservation_id = await _scheduled_reservation(pool_id=pool_id)
    fake_ansible.wait_for_playbook.return_value = AnsibleResult(
        stdout=fake_create_stdout(fulfillment_guest_name(capacity_reservation_id)),
        stderr="",
        process_id=99999,
    )
    begun = await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())
    reservation_state.activate(capacity_reservation_id, f"provisioned-{pool_id}")
    return begun["fulfillment_id"], capacity_reservation_id


class TestScheduleEndpoint:
    """Integration coverage for `POST /fulfillment/schedule`,
    the storefront-facing HTTP surface over
    `PhysicalSettlementScheduler.schedule_resource`.
    """

    async def test_schedule_assigns_a_settlement_resource(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _reserved_capacity("pool-schedule-basic")

        scheduled = await fulfillment.schedule(capacity_reservation_id, "vms")
        assert scheduled.settlement_resource_id == "pool-schedule-basic-r1"
        assert scheduled.pool_id == "pool-schedule-basic"
        assert scheduled.provider == "vm.ansible"

    async def test_schedule_is_idempotent_for_an_equivalent_retry(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _reserved_capacity("pool-schedule-retry")

        first = await fulfillment.schedule(capacity_reservation_id, "vms")
        second = await fulfillment.schedule(capacity_reservation_id, "vms")
        assert first == second
        assert second.host_id == "kvm-fulfillment-1"

    async def test_a_whole_host_is_scheduled_with_its_host_and_machine(
        self, client_and_queue
    ):
        """The schedule response names the declaration's host, and the machine
        is the resource's top-level ``physical_host_id``."""
        clients, _ = client_and_queue
        await bare_metal_deal.bare_metal_capacity(clients)
        capacity_reservation_id = bare_metal_deal.committed_reservation("0xwhole-host")

        scheduled = await clients.family.schedule_resource(
            FulfillmentScheduleRequest(
                capacity_reservation_id=capacity_reservation_id,
                market="bare_metal",
                requirements={"resource_kind": "compute.bare-metal"},
            )
        )

        assert scheduled.host_id == bare_metal_deal.HOST_ID
        assert scheduled.attributes["physical_host_id"] == bare_metal_deal.PHYSICAL_HOST_ID

    async def test_a_request_of_another_contract_major_is_refused_and_nothing_scheduled(
        self, client_and_queue
    ):
        """Rejection path: the typed client sends only major 3, so a major-2
        request is built by hand and signed for its route. Status only."""
        capacity_reservation_id = await _reserved_capacity("pool-schedule-major-2")
        body = {
            "contract_version": "2.0",
            "capacity_reservation_id": capacity_reservation_id,
            "market": "vms",
        }
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as raw:
            refused = await raw.post("/api/v1/fulfillment/schedule", json=body)

        assert refused.status_code == 422
        with _container_module.resolved_session_factory() as db:
            assert db.get(SettlementRecord, capacity_reservation_id) is None

    async def test_schedule_unknown_reservation_is_404(
        self, fulfillment: FulfillmentApi
    ):
        with pytest.raises(ComputeProvisioningError) as refused:
            await fulfillment.schedule("no-such-reservation", "vms")
        assert refused.value.status_code == 404
        assert "fulfillment_not_found" in str(refused.value)

    async def test_schedule_then_begin_uses_the_scheduled_resource(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _reserved_capacity("pool-schedule-then-begin")

        await fulfillment.schedule(capacity_reservation_id, "vms")

        begun = await fulfillment.begin(
            capacity_reservation_id, "vms", _fulfillment_request()
        )
        assert begun["capacity_reservation_id"] == capacity_reservation_id
        assert begun["state"] == "dispatching"

    async def test_begin_without_scheduling_first_is_404(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await _reserved_capacity("pool-begin-unscheduled")

        with pytest.raises(ComputeProvisioningError) as refused:
            await fulfillment.begin(
                capacity_reservation_id, "vms", _fulfillment_request()
            )
        assert refused.value.status_code == 404
        assert "fulfillment_not_found" in str(refused.value)



#: How every grant begins: the base64url of its canonical header's first
#: bytes, ``{"alg":"EdDSA","kid":"``, up to the last character those bytes
#: alone decide.
_GRANT_PREFIX = "eyJhbGciOiJFZERTQSIsImtpZCI6I"


class TestRelayPortLifecycleOverTheApi:
    """Allocation and release across the real fulfillment API.

    The allocator's primitives and the convergence wiring are covered at the
    service level. What this adds is the whole path in one place: a relay
    registered through its controller, a pool pointing at it, a fulfillment
    accepted over HTTP, and a lease that exists afterwards and not before.

    A lease is a durable claim on a finite window, so the two properties worth
    driving end to end are that asking a question does not take one and that
    accepting twice does not take two.
    """

    async def _relay_backed_reservation(self, pool_id: str) -> str:
        """A registered relay, a pool pointing at it, and a scheduled
        reservation on that pool.

        The pool is created by `_scheduled_reservation`, so this points it at
        the relay afterwards rather than creating it first — two creations of
        one pool is a conflict, not a race.
        """
        relays: RelayService = _container_module.resolved_relay_service
        # The container outlives a single test in this module, and relays live
        # in a table the pool fixture does not reset.
        if not any(r.id == "site-a" for r in relays.list_relays()):
            relays.create_relay(
                relay_id="site-a",
                relay_addr="203.0.113.9",
                relay_port=7000,
                vm_port_range_start=6100,
                vm_port_range_count=100,
                token="admission-token",
            )

        # A lease end, from which the port's lease fixes its grants' expiry.
        capacity_reservation_id = await _scheduled_reservation(
            pool_id=pool_id, lease_duration_seconds=3600
        )

        pools = _container_module.resolved_resource_pool_service
        pools.update_pool(
            pool_id,
            PoolUpdate(
                provider_config={**_PROVIDER_CONFIG, "relay_id": "site-a"}
            ),
        )
        return capacity_reservation_id

    @staticmethod
    def _held_ports() -> list[int]:
        from compute_provisioning_service import container as _container_module

        # Port accounting is durable: any allocator over the service's database
        # reads what the fulfillment path leased.
        allocator = RelayPortAllocator(_container_module.resolved_session_factory)
        return allocator.held_ports("site-a")

    async def test_validation_takes_no_port(self, fulfillment: FulfillmentApi):
        """Repeated, because the failure mode is cumulative: a caller that only
        ever asks would otherwise drain a finite window without ever receiving
        a VM."""
        capacity_reservation_id = await self._relay_backed_reservation(
            f"relay-pool-{uuid.uuid4().hex[:8]}"
        )

        for _ in range(3):
            result = await fulfillment.validate(
                capacity_reservation_id, "vms", _fulfillment_request()
            )
            assert result["valid"] is True, result

        assert self._held_ports() == []

    async def test_a_relay_with_no_active_grant_key_is_refused_before_dispatch(
        self, fulfillment: FulfillmentApi
    ):
        """A proxy without a grant would be refused by a relay enforcing
        admission, so preparation refuses the relay, naming it and the key."""
        relays: RelayService = _container_module.resolved_relay_service
        if not any(r.id == "site-keyless" for r in relays.list_relays()):
            relays.create_relay(
                relay_id="site-keyless",
                relay_addr="203.0.113.77",
                relay_port=7000,
                vm_port_range_start=6300,
                vm_port_range_count=10,
                token="admission-token",
            )
        # Service-internal state setup: no route removes a relay's active key,
        # and a relay stored before relays held keys has none.
        with _container_module.resolved_session_factory() as db, db.begin():
            row = db.get(Relay, "site-keyless")
            row.grant_key_encrypted = row.grant_key_id = row.grant_key_public = None
        pool_id = f"relay-pool-{uuid.uuid4().hex[:8]}"
        capacity_reservation_id = await _scheduled_reservation(
            pool_id=pool_id, lease_duration_seconds=3600
        )
        _container_module.resolved_resource_pool_service.update_pool(
            pool_id,
            PoolUpdate(provider_config={**_PROVIDER_CONFIG, "relay_id": "site-keyless"}),
        )

        result = await fulfillment.validate(
            capacity_reservation_id, "vms", _fulfillment_request()
        )
        assert result["valid"] is False
        (issue,) = result["issues"]
        assert "'site-keyless'" in issue["message"]
        assert "no active grant key" in issue["message"]
        with pytest.raises(ComputeProvisioningError):
            await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())
        assert RelayPortAllocator(
            _container_module.resolved_session_factory
        ).held_ports("site-keyless") == []

    @pytest.mark.parametrize(
        "host_placed", [True, False], ids=["host-under-another-relay", "unplaced-host"]
    )
    async def test_a_create_is_leased_on_its_declarations_pools_relay(
        self, fulfillment: FulfillmentApi, client_and_queue, host_placed: bool
    ):
        """A relayed create's port is leased on the relay its declaration's
        pool references, whatever pool its host is placed in, and the job it
        dispatches carries that relay.

        Relays R1 and R2 and two pools, one on each; the host is placed in the
        pool on R2 or in none, and its declaration sits in the pool on R1.
        Everything is set up, accepted and read through the canonical clients.
        Addresses are documentation-range values, and the relay token and key
        path are fixtures; none is ever for a public network."""
        clients, _ = client_and_queue
        relay_ids = {relay.id for relay in (await clients.family.list_relays()).relays}
        for relay_id, address, start in (
            ("site-r1", "203.0.113.21", 6400), ("site-r2", "203.0.113.22", 6500),
        ):
            # This module's container outlives a test, and its relays with it.
            if relay_id not in relay_ids:
                await clients.family.create_relay(RelayCreate(
                    id=relay_id, relay_addr=address, relay_port=7000,
                    vm_port_range_start=start, vm_port_range_count=10,
                    token="admission-token",
                ))
        suffix = uuid.uuid4().hex[:8]
        declaration_pool, host_pool = f"pool-r1-{suffix}", f"pool-r2-{suffix}"
        for pool_id, relay_id in ((declaration_pool, "site-r1"), (host_pool, "site-r2")):
            await clients.pools.create_pool(PoolCreate(
                id=pool_id, label=pool_id, provider="vm.ansible",
                policy_tags={
                    "advertisable_modes": ["vm"], "capacity_backing": "backed",
                    "deliverable_modes": ["vm"],
                },
                provider_config={**_PROVIDER_CONFIG, "relay_id": relay_id},
            ))
        host_id = f"kvm-relayed-{suffix}"
        await clients.family.register_host(HostCreate(
            host_id=host_id,
            connection=ssh_connection(ssh_host="192.0.2.31", key_path="/keys/id"),
            pool_id=host_pool if host_placed else None,
        ))
        declaration = f"declaration-{suffix}"
        await clients.site_admin.register_resource(
            declaration, pool_id=declaration_pool, host_id=host_id, total_units=4,
        )
        reserved = await clients.site.reserve(
            placement_key=f"placement-{uuid.uuid4()}",
            claim={"offering_mode": "vm", "gpu_count": 1, "resource_id": declaration},
            deal_ref={"agreement_id": f"agreement-{suffix}", "market": "vms"},
        )
        assert reserved is not None
        capacity_reservation_id = reserved["capacity_reservation_id"]
        # A lease end, from which the port's lease fixes its grants' expiry.
        await clients.site.commit(
            capacity_reservation_id=capacity_reservation_id,
            resource_id=declaration,
            lease_end_utc="2031-06-01T12:00:00+00:00",
        )
        await fulfillment.schedule(capacity_reservation_id, "vms")

        await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())

        (lease,) = [
            lease for lease in (await clients.family.list_relay_leases("site-r1")).leases
            if lease.owner_id == capacity_reservation_id
        ]
        assert lease.released_at is None
        assert not [
            other for other in (await clients.family.list_relay_leases("site-r2")).leases
            if other.owner_id == capacity_reservation_id
        ]
        (job,) = (await clients.family.list_jobs(
            capacity_reservation_id=capacity_reservation_id
        )).jobs
        assert job.params["relay_id"] == "site-r1"
        assert job.params["vm_remote_port"] == lease.remote_port
        assert job.host_id == host_id

    async def test_acceptance_takes_exactly_one_port(
        self, fulfillment: FulfillmentApi
    ):
        capacity_reservation_id = await self._relay_backed_reservation(
            f"relay-pool-{uuid.uuid4().hex[:8]}"
        )

        await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())

        held = self._held_ports()
        assert len(held) == 1
        assert 6100 <= held[0] <= 6199

    async def test_an_equivalent_retry_takes_no_second_port(
        self, fulfillment: FulfillmentApi
    ):
        """An accepted fulfillment retried is the same fulfillment. Two ports
        for one VM would leave the first orphaned until reconciliation."""
        capacity_reservation_id = await self._relay_backed_reservation(
            f"relay-pool-{uuid.uuid4().hex[:8]}"
        )

        first = await fulfillment.begin(
            capacity_reservation_id, "vms", _fulfillment_request()
        )
        second = await fulfillment.begin(
            capacity_reservation_id, "vms", _fulfillment_request()
        )

        assert first["fulfillment_id"] == second["fulfillment_id"]
        assert len(self._held_ports()) == 1

    @pytest.mark.parametrize("key", ["vm_target", "relay_proxy_action", "relay_proxy_name", "relay_client_config", "relay_proxy_remote_port"])
    async def test_rejected_preparation_rolls_back_its_port_and_acceptance(
        self, fulfillment: FulfillmentApi, key
    ):
        pool_id = f"relay-pool-{uuid.uuid4().hex[:8]}"
        capacity_reservation_id = await self._relay_backed_reservation(pool_id)
        pools = _container_module.resolved_resource_pool_service
        pools.update_pool(
            pool_id,
            PoolUpdate(provider_config={
                **_PROVIDER_CONFIG,
                "relay_id": "site-a",
                "extra_vars": {key: "override"},
            }),
        )

        # Extra-variable collisions are checked after port acquisition, so this
        # rejection must roll back the lease along with durable acceptance.
        with pytest.raises(ComputeProvisioningError) as refused:
            await fulfillment.begin(
                capacity_reservation_id, "vms", _fulfillment_request()
            )
        assert refused.value.status_code == 422
        assert self._held_ports() == []
        with _container_module.resolved_session_factory() as db:
            record = db.get(SettlementRecord, capacity_reservation_id)
            assert record is not None
            assert record.state == SettlementRecordState.assigned.value
            assert record.fulfillment_id is None
            assert record.prepared_create_operation is None
            assert db.query(JobRecord).count() == 0

        pools.update_pool(
            pool_id,
            PoolUpdate(provider_config={**_PROVIDER_CONFIG, "relay_id": "site-a"}),
        )
        await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())
        assert len(self._held_ports()) == 1

    async def test_a_failed_create_is_compensated_and_its_port_returns_with_the_capacity(
        self, fulfillment: FulfillmentApi, client_and_queue, fake_ansible
    ):
        """A create on a relay-backed pool fails after dispatch: its run, stated
        here, prints a guest other than this reservation's, so it carries no
        delivery evidence. Terminating the lease begins the VM's removal as a
        compensating teardown; the relay port stays leased through it and
        returns with the capacity, once the aggregate is ``torn_down``."""
        clients, job_queue = client_and_queue
        capacity_reservation_id = await self._relay_backed_reservation(
            f"relay-pool-{uuid.uuid4().hex[:8]}"
        )
        guest = fulfillment_guest_name(capacity_reservation_id)
        removed_stdout = shipped_output(
            "kvm-fulfillment-1",
            VM_RESULT_FACTS["vm_remove"],
            {
                "action": "vm_remove",
                "vm_name": guest,
                "timestamp": "2030-01-01T00:00:00Z",
                "host": "kvm-fulfillment-1",
                "status": "success",
                "destroy_output": "",
                "cleanup_output": [],
                "error": "",
            },
        )
        fake_ansible.wait_for_playbook.side_effect = [
            AnsibleResult(stdout=fake_create_stdout("another-guest"), stderr="", process_id=1),
            AnsibleResult(stdout=removed_stdout, stderr="", process_id=2),
        ]
        ledger = _container_module.resolved_capacity_ledger_service
        ledger.commit(
            capacity_reservation_id=capacity_reservation_id,
            lease_end_utc="2099-01-01T00:00:00Z",
        )

        async def converge() -> None:
            await clients.family.pause_fulfillment_convergence()
            try:
                await clients.family.advance_fulfillment_convergence_cycle()
            finally:
                await clients.family.resume_fulfillment_convergence()

        def aggregate() -> SettlementRecord:
            with _container_module.resolved_session_factory() as db:
                record = db.get(SettlementRecord, capacity_reservation_id)
                db.expunge(record)
                return record

        await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())
        await job_queue.wait_until_idle()
        await converge()
        record = aggregate()
        assert (record.state, record.failure_reason) == (
            SettlementRecordState.failed.value,
            "provider_reported_failure",
        )
        assert len(self._held_ports()) == 1
        # The create ran past writing its variables, so its grant was signed:
        # the lease records the grant's expiry, fixed from the lease end when
        # the port was leased, and the key that signed it.
        relay = await clients.family.get_relay("site-a")
        (signed,) = [
            lease
            for lease in (await clients.family.list_relay_leases("site-a")).leases
            if lease.owner_id == capacity_reservation_id
        ]
        assert signed.grant_expires_at == datetime(2099, 1, 1, 1, 0)
        assert signed.grant_key_id == relay.grant_keys.active.kid
        # No read of the failed job carries the grant or the relay token.
        for job in (await clients.family.list_jobs()).jobs:
            read = (await clients.family.get_job(job.job_id)).model_dump_json()
            read += (await clients.family.get_job_logs(job.job_id)).model_dump_json()
            assert _GRANT_PREFIX not in read
            assert "admission-token" not in read

        lease = await clients.family.terminate_lease(capacity_reservation_id, LeaseTermination())
        assert lease.status == LeaseState.RELEASING
        assert aggregate().failure_reason == CREATE_COMPENSATION

        await converge()
        await job_queue.wait_until_idle()
        await converge()
        record = aggregate()
        assert (record.state, record.failure_reason) == (
            SettlementRecordState.torn_down.value,
            CREATE_COMPENSATION,
        )
        # Torn down, but the lease has not yet returned its capacity.
        assert len(self._held_ports()) == 1

        await clients.family.check_leases()

        assert (await clients.family.get_lease(capacity_reservation_id)).status == (
            LeaseState.RELEASED
        )
        assert self._held_ports() == []
        # The holdings read shows the torn-down delivery's lease released, and
        # no other lease on its port.
        holdings = (await clients.family.list_relay_leases("site-a")).leases
        (ours,) = [lease for lease in holdings if lease.owner_id == capacity_reservation_id]
        assert ours.released_at is not None
        assert [lease for lease in holdings if lease.remote_port == ours.remote_port] == [ours]

    async def test_a_relayed_create_signs_its_grant_and_no_read_carries_it(
        self, fulfillment: FulfillmentApi, client_and_queue, fake_ansible
    ):
        """A relayed create that succeeds had its grant signed, for its own
        reservation's lease, as it ran; its job read and logs carry neither
        the grant nor the relay token."""
        clients, job_queue = client_and_queue
        capacity_reservation_id = await self._relay_backed_reservation(
            f"relay-pool-{uuid.uuid4().hex[:8]}"
        )
        fake_ansible.wait_for_playbook.side_effect = [
            AnsibleResult(
                stdout=fake_create_stdout(fulfillment_guest_name(capacity_reservation_id)),
                stderr="",
                process_id=1,
            ),
        ]

        await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())
        await job_queue.wait_until_idle()

        relay = await clients.family.get_relay("site-a")
        (lease,) = [
            lease
            for lease in (await clients.family.list_relay_leases("site-a")).leases
            if lease.owner_id == capacity_reservation_id and lease.released_at is None
        ]
        assert lease.grant_key_id == relay.grant_keys.active.kid
        jobs = [
            job
            for job in (await clients.family.list_jobs()).jobs
            if capacity_reservation_id in job.model_dump_json()
        ]
        assert jobs and all(job.status == "succeeded" for job in jobs)
        for job in jobs:
            read = (await clients.family.get_job(job.job_id)).model_dump_json()
            read += (await clients.family.get_job_logs(job.job_id)).model_dump_json()
            assert _GRANT_PREFIX not in read
            assert "admission-token" not in read

    async def test_a_direct_nat_pool_takes_no_port(self, fulfillment: FulfillmentApi):
        """A deployment with no relay is a supported state, not a degraded one."""
        capacity_reservation_id = await _scheduled_reservation()

        await fulfillment.begin(capacity_reservation_id, "vms", _fulfillment_request())

        from compute_provisioning_service import container as _container_module

        session_factory = _container_module.resolved_session_factory
        with session_factory() as db:
            assert db.query(RelayPortLease).count() == 0
