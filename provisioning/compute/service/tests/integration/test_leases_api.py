"""The compute family's lease surface, over the real API and the canonical client.

One surface serves every offering mode's leases as the neutral ``LeaseView``:
get, list, terminate, release-oversight, retry-release, and force-release. A
lease is the tail of a capacity reservation and is addressed by its reservation
id. No route writes one: commit records its window and the deal's escrow,
provisioning records its target when the fulfillment becomes active, and the
site's capacity API records its activation. A
storefront reads and terminates its own leases as the seller; the list and the
release controls are the administrator's.

The ledger's write-once and truncation rules are proven in ``kit/site``; the
lifecycle's paths by aggregate state in the service's unit suite and in
``test_lease_release_api.py``. This covers the routes, their roles, their
refusals, and the wire shape.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport
from market_fulfillment import SettlementRecord, SettlementRecordState
from market_site.db import CapacityReservation

from compute_provisioning_client import (
    ComputeProvisioningAuthenticationError,
    ComputeProvisioningClient,
    ComputeProvisioningError,
)
from compute_provisioning_ansible import ssh_connection
from compute_provisioning_contracts import (
    HostCreate,
    LeaseForceRelease,
    LeaseReleaseOversight,
    LeaseRetryRelease,
    LeaseState,
    LeaseTermination,
)
from compute_provisioning_service import container as _container_module
from compute_provisioning_service.main import app, provisioning_route_table

from .conftest import SERVICE_AUTHORITIES, STOREFRONT_SIGNER

_END = datetime(2099, 1, 1, tzinfo=timezone.utc)
_START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _seeded():
    """The site ledger, with the KVM host the lease tests reserve on.

    The host is registered as well as declared: the ledger admits against a
    declaration only while the host it names is registered and enabled. Its
    address is a documentation-range placeholder nothing connects to.
    """
    ledger = _container_module.resolved_capacity_ledger_service
    hosts = _container_module.resolved_host_authority
    if hosts.get_host("kvm1") is None:
        hosts.register_host(HostCreate(
            host_id="kvm1",
            connection=ssh_connection(
                ssh_host="192.0.2.1", ssh_user="ubuntu", key_path="/keys/id"
            ),
        ))
    if "compute-kvm1-001" not in {r["resource_id"] for r in ledger.list_resources()}:
        ledger.register_resource(
            resource_id="compute-kvm1-001",
            total_units=8,
            host_id="kvm1",
            attributes={},
            pool_id="default",
        )
    return ledger


def _committed(escrow_uid: str, *, offering_mode: str = "vm", end: datetime = _END) -> str:
    """A storefront's committed reservation: commit begins its lease."""
    ledger = _seeded()
    reserved = ledger.reserve(
        placement_key=f"placement-{uuid.uuid4()}",
        claim={"offering_mode": offering_mode, "gpu_count": 1, "host_id": "kvm1"},
        deal_ref={"escrow_uid": escrow_uid},
    )
    assert reserved is not None
    ledger.commit(
        capacity_reservation_id=reserved["capacity_reservation_id"],
        lease_start_utc=_START.isoformat(),
        lease_end_utc=end.isoformat(),
    )
    return reserved["capacity_reservation_id"]


def _aggregate(
    capacity_reservation_id: str,
    state: str,
    fulfillment_id: str,
    *,
    metadata: dict | None = None,
) -> None:
    """A fulfillment aggregate as convergence would leave it."""
    with _container_module.resolved_session_factory() as db, db.begin():
        db.add(
            SettlementRecord(
                capacity_reservation_id=capacity_reservation_id,
                fulfillment_id=fulfillment_id,
                market="vms",
                scheduling_requirements={"resource_kind": "vm"},
                settlement_resource_id="kvm1",
                pool_id="default",
                provider="vm.ansible",
                resource_host_id="kvm1",
                resource_attributes={},
                prepared_teardown_operation={
                    "kind": "vm.ansible.teardown.v1",
                    "schema_version": 1,
                    "payload": {},
                },
                provider_metadata=metadata or {},
                state=state,
            )
        )


def _set_aggregate(fulfillment_id: str, state: str) -> None:
    with _container_module.resolved_session_factory() as db, db.begin():
        record = (
            db.query(SettlementRecord)
            .filter(SettlementRecord.fulfillment_id == fulfillment_id)
            .one()
        )
        record.state = state


@pytest_asyncio.fixture
async def seller(client_and_queue):
    """The storefront's view: the family client signed as the seller."""
    async with ComputeProvisioningClient(
        "http://test",
        signer=STOREFRONT_SIGNER,
        caller_role="seller",
        expected_authorities=SERVICE_AUTHORITIES,
        transport=ASGITransport(app=app),
    ) as client:
        yield client


class TestWrites:
    def test_no_route_writes_a_lease(self):
        """A lease's window is its commit's, moved only by the site's
        truncation, and its target is recorded when its fulfillment becomes
        active."""
        for method in ("POST", "PATCH"):
            for path in ("/api/v1/contract/leases", "/api/v1/contract/leases/r-1"):
                with pytest.raises(ValueError):
                    provisioning_route_table.resolve(method, path, {})

    async def test_a_lease_reports_the_target_its_active_fulfillment_recorded(
        self, client_and_queue, seller
    ):
        reservation_id = _committed("0xtarget-recorded")
        ledger = _container_module.resolved_capacity_ledger_service
        with _container_module.resolved_session_factory() as db:
            ledger.record_executor_target_in_session(db, reservation_id, "tenant-guest-1")
            db.commit()

        lease = await seller.get_lease(reservation_id)

        assert (lease.offering_mode, lease.status, lease.executor_target) == (
            "vm",
            LeaseState.ACTIVE,
            "tenant-guest-1",
        )

    async def test_a_hold_placed_before_the_escrow_is_found_by_it_once_committed(
        self, client_and_queue
    ):
        """An acceptance hold is reserved before the deal has an escrow; the
        commit that makes it the deal's lease records the escrow, so the
        site's escrow filter finds it."""
        clients, _ = client_and_queue
        ledger = _seeded()
        hold = ledger.reserve(
            placement_key=f"placement-{uuid.uuid4()}",
            claim={"offering_mode": "vm", "gpu_count": 1, "host_id": "kvm1"},
            deal_ref={"listing_id": "listing-hold"},
        )
        reservation_id = hold["capacity_reservation_id"]

        ledger.commit(
            capacity_reservation_id=reservation_id,
            lease_end_utc=_END.isoformat(),
            deal_ref={"escrow_uid": "0xlate-escrow"},
        )

        found = await clients.site.list_reservations(escrow_uid="0xlate-escrow")
        assert [row["capacity_reservation_id"] for row in found] == [reservation_id]

    def test_there_is_no_lease_update_route(self):
        """A lease's end moves only through the site's truncation, and its
        executor identity and handles are fixed once recorded."""
        for path in ("/api/v1/contract/leases/r-1", "/api/v1/leases/r-1"):
            with pytest.raises(ValueError):
                provisioning_route_table.resolve("PATCH", path, {})


class TestReads:
    async def test_a_lease_is_read_by_its_reservation_and_a_hold_is_not_a_lease(
        self, client_and_queue, seller
    ):
        reservation_id = _committed("0xget")
        ledger = _container_module.resolved_capacity_ledger_service
        hold = ledger.reserve(
            placement_key=f"placement-{uuid.uuid4()}",
            claim={"offering_mode": "vm", "gpu_count": 1, "host_id": "kvm1"},
            deal_ref={"escrow_uid": "0xhold"},
        )

        assert (await seller.get_lease(reservation_id)).capacity_reservation_id == reservation_id
        with pytest.raises(ComputeProvisioningError) as refused:
            await seller.get_lease(hold["capacity_reservation_id"])
        assert refused.value.status_code == 404

    async def test_the_list_is_the_operator_s_and_filters_by_mode_and_status(
        self, client_and_queue, seller
    ):
        clients, _ = client_and_queue
        vm = _committed("0xlist-vm")
        bare_metal = _committed("0xlist-bm", offering_mode="bare_metal")

        everything = await clients.family.list_leases()
        bare_metal_only = await clients.family.list_leases(offering_mode="bare_metal")
        active = await clients.family.list_leases(status=LeaseState.ACTIVE)

        assert {vm, bare_metal} <= {lease.capacity_reservation_id for lease in everything.leases}
        assert [lease.capacity_reservation_id for lease in bare_metal_only.leases] == [bare_metal]
        assert all(lease.status == LeaseState.ACTIVE for lease in active.leases)
        with pytest.raises(ComputeProvisioningAuthenticationError):
            await seller.list_leases()

    @pytest.mark.parametrize("offering_mode", ["vm", "bare_metal"])
    async def test_a_lease_shows_the_instant_the_site_s_activation_recorded(
        self, client_and_queue, seller, offering_mode
    ):
        """Committed and activated through the site client, a lease reads with
        the site's instant through both the seller's get and the operator's
        list, whatever its mode; a lease not activated reads with none."""
        clients, _ = client_and_queue
        _seeded()

        async def committed(escrow_uid: str) -> str:
            reserved = await clients.site.reserve(
                placement_key=f"placement-{uuid.uuid4()}",
                claim={"offering_mode": offering_mode, "gpu_count": 1, "host_id": "kvm1"},
                deal_ref={"escrow_uid": escrow_uid},
            )
            await clients.site.commit(
                capacity_reservation_id=reserved["capacity_reservation_id"],
                lease_start_utc=_START.isoformat(),
                lease_end_utc=_END.isoformat(),
            )
            return reserved["capacity_reservation_id"]

        activated_lease = await committed(f"0xactivated-{offering_mode}")
        unactivated = await committed(f"0xunactivated-{offering_mode}")

        activated = await clients.site.activate_lease(
            capacity_reservation_id=activated_lease
        )
        recorded = datetime.fromisoformat(activated["activated_at_utc"])

        assert (await seller.get_lease(activated_lease)).activated_at_utc == recorded
        listed = {
            lease.capacity_reservation_id: lease
            for lease in (await clients.family.list_leases()).leases
        }
        assert listed[activated_lease].offering_mode == offering_mode
        assert listed[activated_lease].activated_at_utc == recorded
        assert (await seller.get_lease(unactivated)).activated_at_utc is None
        assert listed[unactivated].activated_at_utc is None

    async def test_a_lease_shows_the_activation_deadline_its_commit_recorded(
        self, client_and_queue, seller
    ):
        """A lease committed with an accepted deadline reads with the instant the
        site recorded, through the seller's get and the operator's list; a lease
        on which the site recorded none reads with none, never a default."""
        clients, _ = client_and_queue
        _seeded()
        reserved = await clients.site.reserve(
            placement_key=f"placement-{uuid.uuid4()}",
            claim={"offering_mode": "vm", "gpu_count": 1, "host_id": "kvm1"},
            deal_ref={"escrow_uid": "0xdeadline"},
        )
        committed = await clients.site.commit(
            capacity_reservation_id=reserved["capacity_reservation_id"],
            lease_start_utc=_START.isoformat(),
            lease_end_utc=_END.isoformat(),
            delivery_deadline_seconds=900,
        )
        with_deadline = reserved["capacity_reservation_id"]
        recorded = datetime.fromisoformat(committed["activation_deadline_utc"])
        without_deadline = _committed("0xno-deadline")
        # A lease committed before the site recorded deadlines carries none.
        with _container_module.resolved_session_factory() as db, db.begin():
            db.get(CapacityReservation, without_deadline).activation_deadline_utc = None

        assert (await seller.get_lease(with_deadline)).activation_deadline_utc == recorded
        listed = {
            lease.capacity_reservation_id: lease
            for lease in (await clients.family.list_leases()).leases
        }
        assert listed[with_deadline].activation_deadline_utc == recorded
        assert (await seller.get_lease(without_deadline)).activation_deadline_utc is None
        assert listed[without_deadline].activation_deadline_utc is None


class TestRelease:
    async def test_a_storefront_terminates_its_lease_into_teardown(
        self, client_and_queue, seller
    ):
        reservation_id = _committed("0xterm")
        _aggregate(reservation_id, SettlementRecordState.active.value, "fulfillment-term")

        lease = await seller.terminate_lease(reservation_id, LeaseTermination())

        assert (lease.status, lease.release_job_id) == (
            LeaseState.RELEASING,
            "fulfillment-term",
        )

    async def test_check_leases_releases_an_expired_lease_once_torn_down(
        self, client_and_queue
    ):
        clients, _ = client_and_queue
        reservation_id = _committed(
            "0xexpire", end=datetime.now(timezone.utc) - timedelta(seconds=5)
        )
        _aggregate(reservation_id, SettlementRecordState.active.value, "fulfillment-exp")

        await clients.family.check_leases()
        _set_aggregate("fulfillment-exp", SettlementRecordState.torn_down.value)
        await clients.family.check_leases()

        assert (await clients.family.get_lease(reservation_id)).status == LeaseState.RELEASED

    async def test_release_oversight_hands_a_lease_to_the_operator(self, client_and_queue):
        clients, _ = client_and_queue
        reservation_id = _committed("0xoversight")

        lease = await clients.family.release_lease_oversight(
            reservation_id, LeaseReleaseOversight(reason="manual inspection")
        )

        assert lease.status == LeaseState.UNMANAGED
        snapshot = _container_module.resolved_capacity_ledger_service.snapshot()
        assert snapshot[0]["available_units"] < snapshot[0]["value"]

    async def test_release_oversight_of_a_releasing_lease_is_a_conflict(
        self, client_and_queue
    ):
        clients, _ = client_and_queue
        reservation_id = _committed("0xoversight-releasing")
        _aggregate(reservation_id, SettlementRecordState.active.value, "fulfillment-ov")
        await clients.family.terminate_lease(reservation_id, LeaseTermination())

        with pytest.raises(ComputeProvisioningError) as refused:
            await clients.family.release_lease_oversight(
                reservation_id, LeaseReleaseOversight(reason="too late")
            )

        assert refused.value.status_code == 409

    async def test_retry_release_adopts_a_teardown_that_later_succeeded(
        self, client_and_queue
    ):
        clients, _ = client_and_queue
        reservation_id = _committed("0xretry")
        _aggregate(reservation_id, SettlementRecordState.active.value, "fulfillment-retry")
        await clients.family.terminate_lease(reservation_id, LeaseTermination())
        _set_aggregate("fulfillment-retry", SettlementRecordState.teardown_failed.value)
        await clients.family.check_leases()
        assert (await clients.family.get_lease(reservation_id)).status == (
            LeaseState.RELEASE_FAILED
        )

        _set_aggregate("fulfillment-retry", SettlementRecordState.torn_down.value)
        lease = await clients.family.retry_lease_release(reservation_id, LeaseRetryRelease())

        assert lease.status == LeaseState.RELEASED

    async def test_retry_release_of_a_lease_that_has_not_failed_is_a_conflict(
        self, client_and_queue
    ):
        clients, _ = client_and_queue
        reservation_id = _committed("0xretry-active")

        with pytest.raises(ComputeProvisioningError) as refused:
            await clients.family.retry_lease_release(reservation_id, LeaseRetryRelease())

        assert refused.value.status_code == 409

    async def test_the_release_controls_are_the_operator_s(self, client_and_queue, seller):
        reservation_id = _committed("0xcontrols")

        for call in (
            lambda: seller.retry_lease_release(reservation_id, LeaseRetryRelease()),
            lambda: seller.force_release_lease(
                reservation_id, LeaseForceRelease(reason="not mine")
            ),
            lambda: seller.release_lease_oversight(
                reservation_id, LeaseReleaseOversight(reason="not mine")
            ),
        ):
            with pytest.raises(ComputeProvisioningAuthenticationError):
                await call()

    async def test_force_release_frees_an_unmanaged_lease(self, client_and_queue):
        clients, _ = client_and_queue
        reservation_id = _committed("0xforce")
        _aggregate(reservation_id, SettlementRecordState.active.value, "fulfillment-force")
        await clients.family.release_lease_oversight(
            reservation_id, LeaseReleaseOversight(reason="manual inspection")
        )

        lease = await clients.family.force_release_lease(
            reservation_id, LeaseForceRelease(reason="host verified empty", evidence="console")
        )

        assert (lease.status, lease.failure_reason) == (
            LeaseState.FORCE_RELEASED,
            "admin_force_release",
        )
