"""
Integration tests for POST /api/v1/hosts/{host}/vms (create VM).

Coverage (per Architecture.md — Integration Tests jurisdiction):
  - HTTP request accepted and job_id returned (202)
  - Background job loop picks up the job (no sleeps — asyncio.Event seam)
  - AnsibleService.start_playbook called with correct host and action
  - Job transitions to succeeded in the DB
  - a VM create round-trips correctly
  - Client method signatures match the API contract end-to-end

What is NOT covered here (unit test jurisdiction):
  - _build_vm_vars YAML serialisation
  - Pydantic field validation
  - Retry backoff arithmetic
"""

from __future__ import annotations
from compute_provisioning_ansible import ssh_connection

from .conftest import finished_job, served, stated
from compute_provisioning_client import RefusalError
import asyncio
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient
from compute_provisioning.relays import RelayPortLease

from vm_provisioning_adapter.models.vm_request_model import CreateVmRequest
from compute_provisioning_contracts import HostCreate
from compute_provisioning_service import container as _container_module
from compute_provisioning.jobs.db import JobRecord
from compute_provisioning.jobs.queue import AsyncJobQueue


HOST = "kvm1"
VM_NAME = "agent-vm-01"


def _relay_holding(port: int) -> None:
    """Relay ``site-a``, with a token and a grant key, its ``port`` held by a
    reservation other than any operator create's.

    The lease is seeded as service-internal state: fulfillment is the only
    route that takes one.
    """
    relays = _container_module.resolved_relay_service
    if not any(relay.id == "site-a" for relay in relays.list_relays()):
        relays.create_relay(
            relay_id="site-a",
            relay_addr="203.0.113.9",
            relay_port=7000,
            vm_port_range_start=6100,
            vm_port_range_count=100,
            token="admission-token",
        )
    with _container_module.resolved_session_factory() as db, db.begin():
        db.add(
            RelayPortLease(
                id=f"lease-{port}",
                relay_id="site-a",
                remote_port=port,
                host_id=HOST,
                owner_kind="fulfillment",
                owner_id=f"cr-{port}",
                grant_expires_at=datetime(2031, 1, 1),
            )
        )


def _make_event_seam(job_queue: AsyncJobQueue) -> asyncio.Event:
    """Inject an asyncio.Event that fires when the first job is dispatched."""
    dispatched = asyncio.Event()
    original_callback = job_queue._on_job_started

    def _on_started(job_id: str) -> None:
        dispatched.set()
        if original_callback is not None:
            original_callback(job_id)

    job_queue._on_job_started = _on_started
    return dispatched


class TestHttpValidation:
    """FastAPI-level validation tests — 422/404 responses that don't require client methods."""

    async def test_create_vm_missing_vm_target_returns_422(self, client_and_queue):
        async with AsyncClient(
            transport=served(), base_url="http://test"
        ) as http:
            resp = await http.post(
                f"/api/v1/hosts/{HOST}/vms",
                json={"vm_ram": 2048},
            )
        assert resp.status_code == 422

    async def test_create_vm_with_a_partial_relay_returns_422(self, client_and_queue):
        """A relay reference with no leased port selects no access path.

        Accepted, it would create a VM with no external route and report
        success — the failure the relay work exists to remove.
        """
        async with AsyncClient(
            transport=served(), base_url="http://test"
        ) as http:
            resp = await http.post(
                f"/api/v1/hosts/{HOST}/vms",
                json={"vm_target": VM_NAME, "relay_id": "site-a"},
            )
        assert resp.status_code == 422

    async def test_get_job_returns_404_for_unknown_id(self, client_and_queue):
        client, _ = client_and_queue
        with pytest.raises(RefusalError) as exc_info:
            await client.operator.get_job("nonexistent-job-id")
        assert exc_info.value.status == 404


class TestCreateVmViaClient:
    """Round-trip tests using ProvisioningClients — verifies client ↔ API contract.

    All HTTP calls go through ProvisioningClients methods.  No route strings
    appear in test code.  The ``on_job_started`` seam synchronises tests
    against the background job loop without any sleeps.
    """

    @pytest.fixture(autouse=True)
    async def _registered_host(self, client_and_queue):
        # A job runs only against a registered host record, which is also
        # where the tenant-facing address in its result comes from.
        client, _ = client_and_queue
        await client.operator.register_host(stated(HostCreate(
            host_id=HOST,
            connection=ssh_connection(ssh_host="10.0.0.1", ssh_user="root", key_path="/tmp/test-key"),
        )))

    async def test_create_vm_returns_queued_job(self, client_and_queue):
        client, job_queue = client_and_queue
        dispatched = _make_event_seam(job_queue)

        submit = await client.operator.create_vm(HOST, stated(CreateVmRequest(vm_target=VM_NAME, vm_vcpus=2)))

        assert submit.status == "queued"
        assert len(submit.job_id) > 0

        await asyncio.wait_for(dispatched.wait(), timeout=5.0)

    async def test_create_vm_job_succeeds(self, client_and_queue):
        client, job_queue = client_and_queue
        dispatched = _make_event_seam(job_queue)

        submit = await client.operator.create_vm(HOST, stated(CreateVmRequest(vm_target=VM_NAME)))
        await asyncio.wait_for(dispatched.wait(), timeout=5.0)

        final = await finished_job(client.operator, submit.job_id, timeout=5.0)

        assert final.status == "succeeded"
        assert final.result is not None

    async def test_a_job_that_ran_is_read_with_its_start_and_its_finish(self, client_and_queue):
        """The job view carries the instants the job authority recorded: the
        start, committed before the playbook was spawned, and the finish."""
        client, job_queue = client_and_queue
        dispatched = _make_event_seam(job_queue)

        submit = await client.operator.create_vm(HOST, stated(CreateVmRequest(vm_target=VM_NAME)))
        await asyncio.wait_for(dispatched.wait(), timeout=5.0)
        await finished_job(client.operator, submit.job_id, timeout=5.0)

        job = await client.operator.get_job(submit.job_id)
        assert job.status == "succeeded"
        assert job.execution_started_at is not None
        assert job.finished_at is not None
        assert job.execution_started_at <= job.finished_at

    async def test_the_job_list_reads_in_either_creation_order(self, client_and_queue):
        """Each job is given a creation time of its own, since two submitted in quick
        succession may share one."""
        client, _ = client_and_queue
        older = await client.operator.create_vm(HOST, stated(CreateVmRequest(vm_target="vm-older")))
        newer = await client.operator.create_vm(HOST, stated(CreateVmRequest(vm_target="vm-newer")))
        with _container_module.resolved_session_factory() as db, db.begin():
            for job_id, minute in ((older.job_id, 1), (newer.job_id, 2)):
                db.get(JobRecord, job_id).created_at = datetime(2026, 1, 1, 0, minute, tzinfo=timezone.utc)

        ascending = await client.operator.list_jobs(sort="created_at_asc")
        descending = await client.operator.list_jobs(sort="created_at_desc")

        assert [job.job_id for job in ascending.jobs] == [older.job_id, newer.job_id]
        assert [job.job_id for job in descending.jobs] == [newer.job_id, older.job_id]

    async def test_create_vm_result_contains_ssh_info(self, client_and_queue):
        client, job_queue = client_and_queue
        dispatched = _make_event_seam(job_queue)

        submit = await client.operator.create_vm(HOST, stated(CreateVmRequest(vm_target=VM_NAME)))
        await asyncio.wait_for(dispatched.wait(), timeout=5.0)
        final = await finished_job(client.operator, submit.job_id, timeout=5.0)

        assert final.result.offering_mode == "vm"
        assert final.result.result_kind == "compute.create-result.v1"
        # An operator's create reports the same create result a fulfillment's
        # does: how a buyer would connect, and the VM's details for operators.
        created = final.result.value
        assert created["detail"]["vm_name"] == VM_NAME
        assert created["detail"]["host_ip"] == "10.0.0.1"
        (endpoint,) = created["evidence"]["endpoints"]
        assert (endpoint["host"], endpoint["port"], endpoint["user"]) == (
            "10.0.0.1", 54321, "agentvm01",
        )

    async def test_create_vm_ansible_called_with_correct_params(self, client_and_queue, fake_ansible):
        client, job_queue = client_and_queue
        dispatched = _make_event_seam(job_queue)

        submit = await client.operator.create_vm(
            HOST, stated(CreateVmRequest(vm_target=VM_NAME, vm_ram=4096, vm_vcpus=4))
        )
        await asyncio.wait_for(dispatched.wait(), timeout=5.0)
        # Wait on the job reaching a terminal state, not on the clock. The
        # dispatch seam fires when the job *starts*; a sleep here was racing
        # the playbook call it then asserts on, and
        # `docs/guidance/engineering/test-determinism.md` prohibits sleeps as
        # background synchronisation for exactly that reason.
        await finished_job(client.operator, submit.job_id, timeout=5.0)

        fake_ansible.start_playbook.assert_called_once()
        call_kwargs = fake_ansible.start_playbook.call_args
        assert call_kwargs.kwargs.get("limit") == HOST or HOST in str(call_kwargs)

    async def test_an_operators_relayed_create_gets_no_grant_for_another_lease(
        self, client_and_queue, fake_ansible
    ):
        """What the client emits is what the service receives, and a grant is
        signed only for the job's own reservation's lease.

        The canonical client serializes the relay fields, and the job refuses
        them by name: an operator's create carries no reservation, and the
        port it names is held by another, so no grant can be signed for its
        proxy, which a relay enforcing admission would refuse.
        """
        client, job_queue = client_and_queue
        _relay_holding(6142)
        dispatched = _make_event_seam(job_queue)

        submit = await client.operator.create_vm(
            HOST,
            stated(CreateVmRequest(
                vm_target=VM_NAME,
                relay_id="site-a",
                vm_remote_port=6142,
            )),
        )
        await asyncio.wait_for(dispatched.wait(), timeout=5.0)
        failed = await finished_job(client.operator, submit.job_id, timeout=5.0)

        assert failed.status == "failed"
        assert "relay 'site-a' holds no lease on port 6142" in failed.error
        holdings = await client.operator.list_relay_leases("site-a")
        (lease,) = [lease for lease in holdings.leases if lease.remote_port == 6142]
        assert lease.grant_key_id is None

    async def test_a_relay_bearing_job_does_not_publish_its_token(
        self, client_and_queue
    ):
        """The job endpoints never expose the token.

        Asserted over the whole serialized status, not one field: a credential
        can survive inside a parameters blob, which a field-by-field check
        would walk straight past.
        """
        client, job_queue = client_and_queue
        _relay_holding(6142)
        dispatched = _make_event_seam(job_queue)

        submit = await client.operator.create_vm(
            HOST,
            stated(CreateVmRequest(
                vm_target=VM_NAME,
                relay_id="site-a",
                vm_remote_port=6142,
            )),
        )
        await asyncio.wait_for(dispatched.wait(), timeout=5.0)
        failed = await finished_job(client.operator, submit.job_id, timeout=5.0)

        read = failed.to_json()
        read += (await client.operator.get_job_logs(submit.job_id)).to_json()
        assert "admission-token" not in read

    async def test_credentials_stored_and_returned_after_success(self, client_and_queue):
        """A successful create stores every role's credentials, retrievable by job_id.

        The storefront (sole caller) fetches all roles and decides what to
        surface — provisioning does not gate per-caller.
        """
        client, job_queue = client_and_queue
        dispatched = _make_event_seam(job_queue)

        submit = await client.operator.create_vm(HOST, stated(CreateVmRequest(vm_target=VM_NAME)))
        await asyncio.wait_for(dispatched.wait(), timeout=5.0)
        await finished_job(client.operator, submit.job_id, timeout=5.0)

        creds = await client.operator.get_job_credentials(submit.job_id)
        roles = {c.credential_kind for c in creds.credentials}
        assert roles == {"root", "tenant"}

    async def test_create_vm_full_request_body_accepted(self, client_and_queue):
        """Verify a fully-populated CreateVmRequest is accepted by the API."""
        client, job_queue = client_and_queue
        dispatched = _make_event_seam(job_queue)

        submit = await client.operator.create_vm(HOST, stated(CreateVmRequest(
            vm_target=VM_NAME,
            vm_ram=4096,
            vm_vcpus=4,
            vm_disk_size="20G",
            image_setup_type="scratch",
        )))

        assert submit.status == "queued"
        await asyncio.wait_for(dispatched.wait(), timeout=5.0)

    async def test_a_guest_name_the_playbooks_refuse_is_refused_before_any_job(
        self, client_and_queue, fake_ansible
    ):
        """On a registered host, where an accepted name would be recorded and run."""
        client, _ = client_and_queue

        # 'agent' and 28 more letters: a 33-character login, one over useradd's.
        with pytest.raises(RefusalError) as refused:
            await client.operator.create_vm(HOST, stated(CreateVmRequest(vm_target="agent-" + "b" * 28)))

        assert refused.value.status == 422
        assert "useradd" in str(refused.value.body)
        assert (await client.operator.list_jobs()).total == 0
        fake_ansible.start_playbook.assert_not_called()



class TestDispatchRequiresARegisteredHost:
    async def test_a_job_for_an_unregistered_host_is_refused_before_it_is_recorded(
        self, client_and_queue, fake_ansible
    ):
        """Dispatch renders only from the host registry. A host definitions
        document naming the host that was refused changes nothing: a document
        only populates host records, and is never an execution source."""
        client, _ = client_and_queue
        with pytest.raises(RefusalError) as refused_document:
            await client.operator.import_host_definitions({"yaml_text": (
                "hosts:\n"
                "  - host_id: unregistered-kvm\n"
                "    pool_id: no-such-pool\n"
                "    connection:\n"
                "      kind: ssh\n"
                "      version: 3\n"
                "      public: {ssh_host: 198.51.100.7, ssh_user: root, key_path: /keys/id}\n"
            )})
        assert refused_document.value.status == 422
        problems = refused_document.value.body["detail"]["problems"]
        assert [problem["code"] for problem in problems] == ["unknown_pool"]

        # Refused at submission: every job needs a registered host, so none is
        # recorded or run for this one.
        with pytest.raises(RefusalError) as refused:
            await client.operator.create_vm("unregistered-kvm", stated(CreateVmRequest(vm_target=VM_NAME)))

        assert refused.value.status == 404
        assert "'unregistered-kvm' is not registered" in str(refused.value.body)
        assert (await client.operator.list_jobs()).total == 0
        fake_ansible.start_playbook.assert_not_called()
        fake_ansible.write_inventory.assert_not_called()

    async def test_a_registered_host_job_renders_its_inventory_from_the_record(
        self, client_and_queue, fake_ansible
    ):
        client, job_queue = client_and_queue
        await client.operator.register_host(stated(HostCreate(
            host_id="registered-kvm",
            connection=ssh_connection(ssh_host="192.0.2.10", ssh_user="root", key_path="/tmp/test-key"),
        )))
        dispatched = _make_event_seam(job_queue)

        submit = await client.operator.create_vm(
            "registered-kvm", stated(CreateVmRequest(vm_target=VM_NAME))
        )
        await asyncio.wait_for(dispatched.wait(), timeout=5.0)
        final = await finished_job(client.operator, submit.job_id, timeout=5.0)

        assert final.status == "succeeded"
        (rendered_hosts,), _ = fake_ansible.write_inventory.call_args
        assert [host.host_id for host in rendered_hosts] == ["registered-kvm"]
        start = fake_ansible.start_playbook.call_args.kwargs
        assert start["inventory_path"] == fake_ansible.write_inventory.return_value.path
        # No public address is configured, so tenants get the connection address.
        assert final.result.value["detail"]["host_ip"] == "192.0.2.10"
