"""The capacity-released callback, delivered by a consumer of
``site.capacity_released``, over the service's typed clients.

Deals are set up through scheduling and ``begin``, which dispatches through the
bare-metal mock; where a test does not step fulfillment convergence it sets the
state convergence would leave. The owning storefront is the double at its
client's transport. Identities are public deterministic development fixtures,
never for a public network.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

import injected_time
import pytest
import pytest_asyncio
from compute_provisioning_ansible import MockAnsibleRunner
from injected_time import InjectedTime
from market_fulfillment import SettlementRecord, SettlementRecordState

from bare_metal_provisioning_adapter.services.mock_output import bare_metal_mock_output
from compute_provisioning_contracts import LeaseForceRelease, LeaseState, LeaseTermination
from market_site import LedgerSiteAuthority

from compute_provisioning_service import container as _container_module
from compute_provisioning_service.services.deal_event_sink import (
    CAPACITY_RELEASED_CONSUMER,
    StorefrontPeer,
    capacity_release_request_id,
)
from compute_provisioning_service.services.operator_events import (
    EventsSettings,
    event_catalogue,
    event_pruner,
)

from .bare_metal_deal import begun_bare_metal_deal, create_job_id
from .conftest import SERVICE_SIGNER, stated
from .storefront_peer_double import CAPACITY_RELEASED, IN_PROGRESS, LEASE_ENDED, LOST
from .test_capacity_api import capacity  # noqa: F401  (a fixture)
from .test_lease_end_reports import IDENTITY, _Principals
from .test_leases_api import _committed


@pytest.fixture
def bare_metal_runner():
    return MockAnsibleRunner(default_output=bare_metal_mock_output)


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


def _status(deliveries):
    (status,) = [
        item for item in deliveries.destinations if item.consumer == CAPACITY_RELEASED_CONSUMER
    ]
    return status


async def test_a_release_delivers_its_callback_under_one_request_identity(
    clients, storefront_peer_double
):
    reservation = _committed("fixture-callback")

    released = await clients.operator.force_release_lease(
        reservation, stated(LeaseForceRelease(reason="fixture host inspected"))
    )
    await clients.operator.force_release_lease(reservation, stated(LeaseForceRelease(reason="retry")))

    (callback,) = storefront_peer_double.taken(CAPACITY_RELEASED)
    lease = await clients.operator.get_lease(reservation)
    recorded = _container_module.resolved_capacity_ledger_service.get_reservation(reservation)
    assert callback.body == {
        "capacity_reservation_id": reservation,
        "site_id": "default",
        "released_at": recorded["released_at"],
    }
    assert callback.request_id == capacity_release_request_id(
        reservation, callback.body["released_at"]
    )
    assert (callback.role, callback.signer) == ("service", SERVICE_SIGNER.identity.identifier)
    assert lease.status == LeaseState.FORCE_RELEASED == released.status
    status = _status(await clients.operator.get_event_deliveries())
    assert (status.destination, status.delivered, status.pending) == ("storefront", 1, 0)


async def test_a_callback_is_retried_with_backoff_until_acknowledged(
    clients, source, storefront_peer_double
):
    """The release stands whatever the storefront answers; the callback is
    retried, under the same request identity, body and signed origin -- the
    instant its event was recorded -- until acknowledged."""
    storefront_peer_double.answer(CAPACITY_RELEASED, 503, LOST)
    reservation = _committed("fixture-callback-retried")
    released = injected_time.now()

    await clients.operator.force_release_lease(
        reservation, stated(LeaseForceRelease(reason="fixture host inspected"))
    )
    assert (await clients.operator.get_lease(reservation)).status == LeaseState.FORCE_RELEASED
    status = _status(await clients.operator.get_event_deliveries())
    assert (status.pending, status.head.attempts) == (1, 1)

    await clients.operator.run_event_delivery_cycle()
    assert len(storefront_peer_double.taken(CAPACITY_RELEASED)) == 1

    source.set(injected_time.now() + 11)
    await clients.operator.run_event_delivery_cycle()
    source.set(injected_time.now() + 21)
    await clients.operator.run_event_delivery_cycle()

    attempts = storefront_peer_double.taken(CAPACITY_RELEASED)
    assert len(attempts) == 3
    assert len({(attempt.request_id, attempt.content) for attempt in attempts}) == 1
    assert {attempt.origin for attempt in attempts} == {released}
    assert _status(await clients.operator.get_event_deliveries()).delivered == 1


@pytest.mark.parametrize("refusal", [400, 404, 409])
async def test_a_refused_callback_is_abandoned_and_the_next_is_delivered(
    clients, storefront_peer_double, refusal, caplog
):
    """A storefront refusing one callback outright — a reservation it does not
    hold, say — costs that callback alone: it goes to the finally sink, and
    the callbacks behind it are delivered."""
    storefront_peer_double.answer(CAPACITY_RELEASED, refusal)
    refused, accepted = _committed("fixture-refused"), _committed("fixture-accepted")

    with caplog.at_level(logging.WARNING, logger="eventing.finally"):
        await clients.operator.force_release_lease(refused, stated(LeaseForceRelease(reason="fixture")))
        await clients.operator.force_release_lease(accepted, stated(LeaseForceRelease(reason="fixture")))

    assert [callback.resource for callback in storefront_peer_double.taken(CAPACITY_RELEASED)] == [
        refused, accepted,
    ]
    status = _status(await clients.operator.get_event_deliveries())
    assert (status.state, status.abandoned, status.delivered, status.pending) == (
        "active", 1, 1, 0,
    )
    assert any(
        "delivery abandoned" in record.getMessage() and refused in record.getMessage()
        for record in caplog.records
    )


async def test_a_callback_the_storefront_still_holds_in_progress_is_retried(
    clients, source, storefront_peer_double
):
    """A 409 whose code is ``request_in_progress`` -- the storefront's first
    attempt at the callback still holds its lease -- refuses nothing: the
    callback stays pending and is delivered on a later cycle."""
    storefront_peer_double.answer(CAPACITY_RELEASED, IN_PROGRESS)
    reservation = _committed("fixture-callback-in-progress")

    await clients.operator.force_release_lease(
        reservation, stated(LeaseForceRelease(reason="fixture host inspected"))
    )
    status = _status(await clients.operator.get_event_deliveries())
    assert (status.abandoned, status.pending) == (0, 1)

    source.set(injected_time.now() + 11)
    await clients.operator.run_event_delivery_cycle()

    assert len(storefront_peer_double.taken(CAPACITY_RELEASED)) == 2
    status = _status(await clients.operator.get_event_deliveries())
    assert (status.abandoned, status.delivered, status.pending) == (0, 1, 0)


async def test_a_release_through_the_site_s_own_route_draws_no_callback(
    clients, capacity, storefront_peer_double  # noqa: F811
):
    """Only the lease lifecycle's releases are called back; a release a caller
    of the site's release route asks for is recorded for operators and sent to
    no storefront."""
    reservation = _committed("fixture-site-route-release")

    assert await capacity.release(capacity_reservation_id=reservation) is not None
    await clients.operator.run_event_delivery_cycle()

    assert storefront_peer_double.taken(CAPACITY_RELEASED) == []
    (event,) = (await clients.operator.list_events(
        kind="site.capacity_released", reference=f"lease:{reservation}")).events
    assert event.to_dict()["attributes"]["lease_lifecycle"] is False
    assert _status(await clients.operator.get_event_deliveries()).pending == 0


def _worker_at(url: str, double):
    """The service's delivery worker as a restart configured with `url` composes it."""
    sessions = _container_module.resolved_session_factory
    return _container_module._make_event_delivery_worker(
        _container_module._make_storefront_consumers(
            sessions,
            tuple(StorefrontPeer(url, IDENTITY, _Principals(), transport=double.transport)
                  for _ in range(2)),
            IDENTITY,
        ),
        event_pruner(sessions, event_catalogue(SERVICE_SIGNER), EventsSettings()),
        EventsSettings(),
    )


async def test_a_callback_recorded_while_no_storefront_is_configured_waits_for_one(
    clients, storefront_peer_double, monkeypatch
):
    """With no storefront URL configured the callback stays pending, neither
    read past nor retired, and is delivered once a URL is configured."""
    monkeypatch.setattr(
        _container_module, "resolved_event_delivery_worker", _worker_at("", storefront_peer_double)
    )
    reservation = _committed("fixture-no-storefront")
    # Released through the site authority port, as the lifecycle releases,
    # without the lifecycle's own delivery request to the composed worker.
    authority = LedgerSiteAuthority(_container_module.resolved_capacity_ledger_service)
    assert authority.record_release_success(reservation, forced=True) is not None

    await clients.operator.run_event_delivery_cycle()
    status = _status(await clients.operator.get_event_deliveries())
    assert (status.state, status.pending) == ("active", 1)
    assert "no storefront is configured" in status.head.last_error
    assert storefront_peer_double.taken(CAPACITY_RELEASED) == []

    monkeypatch.setattr(
        _container_module, "resolved_event_delivery_worker",
        _worker_at("http://127.0.0.1:0", storefront_peer_double),
    )
    injected_time.installed().set(injected_time.now() + 11)
    await clients.operator.run_event_delivery_cycle()

    (callback,) = storefront_peer_double.taken(CAPACITY_RELEASED)
    assert callback.resource == reservation
    assert _status(await clients.operator.get_event_deliveries()).delivered == 1


def _converge(capacity_reservation_id: str, state: SettlementRecordState) -> None:
    """Leave the aggregate where fulfillment convergence would."""
    with _container_module.resolved_session_factory() as db, db.begin():
        db.get(SettlementRecord, capacity_reservation_id).state = state.value


async def test_teardown_completes_after_the_report(clients, storefront_peer_double):
    """The report states the intended end when the lease is terminated; the
    capacity-released callback, acknowledged on its own, follows only once
    teardown completes and the capacity returns."""
    reservation, fulfillment_id = await begun_bare_metal_deal(clients, "escrow-report-first")
    finished = await _container_module.resolved_job_engine.wait_for_terminal(
        create_job_id(reservation), timeout=5.0
    )
    assert finished.status == "succeeded", finished.error
    _converge(reservation, SettlementRecordState.active)

    lease = await clients.operator.terminate_lease(reservation, stated(LeaseTermination()))

    assert (lease.status, lease.release_job_id) == (LeaseState.RELEASING, fulfillment_id)
    assert [request.resource for request in storefront_peer_double.taken(LEASE_ENDED)] == [
        reservation
    ]
    assert storefront_peer_double.taken(CAPACITY_RELEASED) == []

    _converge(reservation, SettlementRecordState.torn_down)
    await clients.operator.check_leases()

    assert (await clients.operator.get_lease(reservation)).status == LeaseState.RELEASED
    (callback,) = storefront_peer_double.taken(CAPACITY_RELEASED)
    assert callback.resource == reservation
    assert len(storefront_peer_double.taken(LEASE_ENDED)) == 1
