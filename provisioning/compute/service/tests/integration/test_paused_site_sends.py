"""What the site sends its storefront while a pause holds it, through the
service's typed clients.

With event delivery paused, a command or a stepped lease-watchdog cycle records
its lease end and capacity release and sends neither; one event-delivery cycle
delivers them as recorded. The capacity-reservation watchdog, paused, expires a
hold only when its one-cycle step is taken. The owning
storefront is the double at its client's transport. Identities are public
deterministic development fixtures, never for a public network.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta

import injected_time
import pytest
import pytest_asyncio
from injected_time import InjectedTime
from market_fulfillment import SettlementRecordState
from market_identity import canonical_json

from compute_provisioning_contracts import (
    LeaseForceRelease,
    LeaseRetryRelease,
    LeaseState,
    LeaseTermination,
    SignedLeaseEndedReport,
    WorkerPauseResponse,
    verify_lease_end,
)
from compute_provisioning_service import container as _container_module

from .conftest import SERVICE_AUTHORITIES
from .storefront_peer_double import CAPACITY_RELEASED, LEASE_ENDED
from .test_leases_api import _aggregate, _committed, _seeded, _set_aggregate

SITE = "default"
HELD = WorkerPauseResponse(paused=True, at_gate=True)


@pytest.fixture
def source() -> Iterator[InjectedTime]:
    """The process time source, held at the wall instant it is installed."""
    before = injected_time.installed()
    installed = InjectedTime()
    injected_time.install(installed)
    yield installed
    injected_time.install(before)


@pytest_asyncio.fixture
async def clients(source, client_and_queue):
    yield client_and_queue[0]


@pytest_asyncio.fixture
async def delivery_paused(clients):
    """Event delivery held for the test, resumed after it whatever its outcome."""
    assert await clients.family.pause_event_delivery() == HELD
    yield
    await clients.family.resume_event_delivery()


def _ended(sent, reservation: str):
    return verify_lease_end(
        SignedLeaseEndedReport.model_validate_json(sent.content),
        capacity_reservation_id=reservation, site_id=SITE, expected_sites=SERVICE_AUTHORITIES,
    )


async def test_a_terminate_while_event_delivery_is_paused(
    clients, source, storefront_peer_double, delivery_paused
):
    """The end is recorded and nothing is sent; one cycle sends the signed
    report as it was kept, with its original instant, and the callback."""
    reservation = _committed("fixture-paused-terminate")
    ended_at = injected_time.now()

    lease = await clients.family.terminate_lease(
        reservation, LeaseTermination(reason="fixture maintenance")
    )
    assert lease.status == LeaseState.RELEASED
    assert storefront_peer_double.requests == []
    (kept,) = lease.end_reports or (await clients.family.get_lease(reservation)).end_reports

    source.set(ended_at + 60)
    await clients.family.run_event_delivery_cycle()

    (sent,) = storefront_peer_double.taken(LEASE_ENDED)
    assert sent.content == canonical_json(kept)
    event = _ended(sent, reservation)
    assert (event.cause, event.effective_at) == ("termination", ended_at)
    (callback,) = storefront_peer_double.taken(CAPACITY_RELEASED)
    recorded = _container_module.resolved_capacity_ledger_service.get_reservation(reservation)
    assert callback.body["released_at"] == recorded["released_at"]


async def test_a_retry_release_while_event_delivery_is_paused(
    clients, storefront_peer_double
):
    """What the terminate and the failed release recorded went before the
    pause; the release a retry completes waits for the cycle."""
    reservation = _committed("fixture-paused-retry")
    _aggregate(reservation, SettlementRecordState.active.value, "fulfillment-paused-retry")
    await clients.family.terminate_lease(reservation, LeaseTermination())
    _set_aggregate("fulfillment-paused-retry", SettlementRecordState.teardown_failed.value)
    await clients.family.check_leases()
    assert (await clients.family.get_lease(reservation)).status == LeaseState.RELEASE_FAILED
    sent_before = len(storefront_peer_double.requests)

    assert await clients.family.pause_event_delivery() == HELD
    try:
        _set_aggregate("fulfillment-paused-retry", SettlementRecordState.torn_down.value)
        lease = await clients.family.retry_lease_release(reservation, LeaseRetryRelease())
        assert lease.status == LeaseState.RELEASED
        assert len(storefront_peer_double.requests) == sent_before

        await clients.family.run_event_delivery_cycle()
    finally:
        await clients.family.resume_event_delivery()

    (callback,) = storefront_peer_double.taken(CAPACITY_RELEASED)
    assert callback.resource == reservation
    assert callback in storefront_peer_double.requests[sent_before:]


async def test_a_force_release_while_event_delivery_is_paused(
    clients, storefront_peer_double, delivery_paused
):
    reservation = _committed("fixture-paused-force")

    released = await clients.family.force_release_lease(
        reservation, LeaseForceRelease(reason="fixture host inspected")
    )
    assert released.status == LeaseState.FORCE_RELEASED
    assert storefront_peer_double.requests == []

    await clients.family.run_event_delivery_cycle()

    (sent,) = storefront_peer_double.taken(LEASE_ENDED)
    assert _ended(sent, reservation).cause == "force_release"
    assert [callback.resource for callback in storefront_peer_double.taken(CAPACITY_RELEASED)] == [
        reservation
    ]


async def test_a_stepped_watchdog_cycle_while_event_delivery_is_paused(
    clients, source, storefront_peer_double, delivery_paused
):
    """Event delivery and the lease watchdog held, a lease past its end: the
    stepped cycle records its end and release, and neither reaches the
    storefront until event delivery is stepped."""
    assert await clients.family.pause_lease_watchdog() == HELD
    try:
        end = injected_time.now_datetime() + timedelta(seconds=60)
        reservation = _committed("fixture-paused-expiry", end=end)
        source.set(int(end.timestamp()) + 1)

        cycle = await clients.family.check_leases()
        assert cycle.released == 1
        assert (await clients.family.get_lease(reservation)).status == LeaseState.RELEASED
        assert storefront_peer_double.requests == []

        await clients.family.run_event_delivery_cycle()
    finally:
        await clients.family.resume_lease_watchdog()

    (sent,) = storefront_peer_double.taken(LEASE_ENDED)
    event = _ended(sent, reservation)
    assert (event.cause, event.effective_at) == ("expiry", int(end.timestamp()))
    assert [callback.resource for callback in storefront_peer_double.taken(CAPACITY_RELEASED)] == [
        reservation
    ]


async def test_unpaused_a_terminate_s_report_is_delivered_before_it_returns(
    clients, storefront_peer_double
):
    reservation = _committed("fixture-unpaused-terminate")

    await clients.family.terminate_lease(reservation, LeaseTermination())

    assert [sent.resource for sent in storefront_peer_double.taken(LEASE_ENDED)] == [reservation]
    assert [callback.resource for callback in storefront_peer_double.taken(CAPACITY_RELEASED)] == [
        reservation
    ]


async def test_the_capacity_reservation_watchdog_is_held(clients, source):
    """Paused and at its gate, with a hold past its expiry and no cycle
    stepped, nothing expires it; one stepped cycle expires the hold and
    records its lease end for delivery. The harness runs no timer task, so
    the gate's hold of a running timer is the watchdog's unit evidence."""
    ledger = _seeded()
    held = ledger.reserve(
        placement_key="placement-held-hold",
        claim={"offering_mode": "vm", "gpu_count": 1, "host_id": "kvm1"},
        deal_ref={"escrow_uid": "fixture-held-hold"},
        ttl_seconds=60,
    )
    reservation = held["capacity_reservation_id"]

    assert await clients.family.pause_capacity_reservation_watchdog() == HELD
    try:
        source.set(injected_time.now() + 120)
        assert ledger.get_reservation(reservation)["state"] == "reserved"
        assert (await clients.family.list_events(
            kind="site.lease_ended", reference=f"lease:{reservation}")).events == []

        assert await clients.family.run_capacity_reservation_watchdog_cycle() == HELD
        expired = ledger.get_reservation(reservation)
        assert (expired["state"], expired["failure_reason"]) == ("released", "hold_expired")
        (ended,) = (await clients.family.list_events(
            kind="site.lease_ended", reference=f"lease:{reservation}")).events
        assert ended.subject.id == reservation
    finally:
        resumed = await clients.family.resume_capacity_reservation_watchdog()

    assert resumed == WorkerPauseResponse(paused=False, at_gate=False)


async def test_status_reads_back_the_event_delivery_and_reservation_watchdog_holds(clients):
    """Each worker's hold, read through the service's status, as a lane stage
    reads the event-delivery hold instead of pausing."""
    running = (await clients.family.get_system_status()).checks
    await clients.family.pause_event_delivery()
    await clients.family.pause_capacity_reservation_watchdog()
    try:
        held = (await clients.family.get_system_status()).checks
    finally:
        await clients.family.resume_event_delivery()
        await clients.family.resume_capacity_reservation_watchdog()

    assert (running["event_delivery"], running["capacity_reservation_watchdog"]) == (
        "running", "running",
    )
    assert (held["event_delivery"], held["capacity_reservation_watchdog"]) == ("paused", "paused")
