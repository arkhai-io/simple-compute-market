"""The provisioning service's time: its setting, its time route, its status, and
the lease lifecycle following it.

The running service through its client, signed as the administrator, as every
system test is, and the storefront's view through the client signed as the seller.
The client and the service read this process's one time source, so a setting moves
both. The suite's application states the injected-time condition, whatever source a
test installs, and a test of a wall-time service builds one stating it does not
hold.

Identities and origins are deterministic development fixtures, never used on a
public network.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone

import injected_time
import pytest
from compute_provisioning_client import RefusalError
from compute_provisioning_contracts import LeaseTermination, SignedLeaseEndedReport, verify_lease_end
from injected_time import InjectedTime, WallTime
from market_signed_http.fixtures.answer_check import rejection_test

from compute_provisioning_service import container
from compute_provisioning_service.main import create_application

from .conftest import (
    provisioning_clients,
    SERVICE_AUTHORITIES,
    served,
    stated,
    STOREFRONT_SIGNER,
    system_status,
)
from .test_leases_api import _committed, seller  # noqa: F401 - a fixture these tests take

T = 1794822300


@pytest.fixture
def installed_source():
    """Restore the process source after a test installs its own."""
    before = injected_time.installed()
    yield
    injected_time.install(before)


@pytest.fixture
def injected_source(installed_source):
    """The process source, injected a minute before ``T``."""
    source = InjectedTime(start=T - 60)
    injected_time.install(source)
    return source


async def test_an_injected_service_is_set_through_its_route_and_reports_it(
    injected_source, client_and_queue, raw
):
    clients, _ = client_and_queue

    before = await system_status(clients.operator)
    answer = await clients.operator.set_time({"now": T})
    after = await system_status(clients.operator)
    with pytest.raises(RefusalError) as backward:
        await clients.operator.set_time({"now": T - 60})
    # Rejection path: the client's model holds whole seconds.
    invalid = await raw.post(
        "/api/v1/system/time", json={"now": True},
        extensions=rejection_test(422, "invalid_time"),
    )
    held = await system_status(clients.operator)

    assert before.time.to_dict() == {"source": "injected", "now": T - 60}
    assert (answer.source, answer.now) == ("injected", T)
    assert after.time.to_dict() == {"source": "injected", "now": T}
    assert backward.value.status == 409
    assert "only forward" in str(backward.value.body)
    assert invalid.status_code == 422
    assert held.time.to_dict() == {"source": "injected", "now": T}


async def test_a_wall_time_service_sets_no_time_and_reports_wall(
    installed_source, client_and_queue
):
    injected_time.install(WallTime())
    wall = create_application({"injected-time": False, "mock-profile": False})
    clients = provisioning_clients(served(wall))

    status = await system_status(clients.operator)
    with pytest.raises(RefusalError) as missing:
        await clients.operator.set_time({"now": T})
    await clients.operator.close()

    assert status.time.to_dict() == {"source": "wall"}
    assert missing.value.status == 404


async def test_a_truncated_lease_ends_by_expiry_at_the_instant_set(
    injected_source, client_and_queue, seller
):
    """`physical-provisioning`'s "A truncated lease ends at the set instant":
    a lease ending at T, the watchdog held, is left by a cycle a minute before T
    and ended by expiry, effective and claimed at T, by the cycle after the
    service is set to T."""
    clients, _ = client_and_queue
    ledger = container.resolved_capacity_ledger_service
    reservation = _committed("fixture-expiry")
    await clients.storefront.truncate_lease(
        capacity_reservation_id=reservation,
        lease_end_utc=datetime.fromtimestamp(T, timezone.utc).isoformat(),
    )
    await clients.operator.pause_lease_watchdog()

    early = await clients.operator.check_leases()
    await clients.operator.set_time({"now": T})
    due = await clients.operator.check_leases()

    assert early.released == 0
    assert due.released == 1
    (report,) = (await seller.get_lease(reservation)).end_reports
    event = verify_lease_end(
        SignedLeaseEndedReport.model_validate(report.to_dict()),
        capacity_reservation_id=reservation,
        site_id=ledger.lease_end_events(reservation)[0]["site_id"],
        expected_sites=SERVICE_AUTHORITIES,
    )
    assert (event.cause, event.effective_at, event.claimed_deadline) == ("expiry", T, T)


async def test_a_termination_states_the_injected_instant(
    injected_source, client_and_queue, seller
):
    """`physical-provisioning`'s "A termination is stamped in lane time"."""
    clients, _ = client_and_queue
    ledger = container.resolved_capacity_ledger_service
    reservation = _committed("fixture-termination")
    await clients.operator.set_time({"now": T})

    await seller.terminate_lease(reservation, stated(LeaseTermination(reason="fixture maintenance")))

    (report,) = (await seller.get_lease(reservation)).end_reports
    event = verify_lease_end(
        SignedLeaseEndedReport.model_validate(report.to_dict()),
        capacity_reservation_id=reservation,
        site_id=ledger.lease_end_events(reservation)[0]["site_id"],
        expected_sites=SERVICE_AUTHORITIES,
    )
    assert (event.cause, event.effective_at) == ("termination", T)
    assert event.caller == STOREFRONT_SIGNER.identity


@pytest.mark.parametrize(("source", "states_it"), (("injected", "True"), ("wall", "False")))
def test_the_composition_serves_the_time_setting_only_under_injected_time(source, states_it):
    """The composition root itself, started in a process of its own with
    ``time.source`` set: its app serves ``POST /api/v1/system/time`` only when
    injected."""
    started = subprocess.run(
        [
            sys.executable,
            "-c",
            "import compute_provisioning_service.main as m; "
            "print('/api/v1/system/time' in {getattr(route, 'path', None) for route in m.app.router.routes})",
        ],
        env={**os.environ, "PROVISIONING_TIME__SOURCE": source},
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert started.returncode == 0, started.stderr
    assert started.stdout.strip().splitlines()[-1] == states_it


def test_a_service_started_with_a_misspelled_source_refuses_naming_it():
    """The composition root itself, started in a process of its own with
    ``time.source`` set through the loader's override layer."""
    started = subprocess.run(
        [sys.executable, "-c", "import compute_provisioning_service.main"],
        env={**os.environ, "PROVISIONING_TIME__SOURCE": "injectd"},
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert started.returncode != 0
    assert "InvalidTimeSource: time.source is \"wall\" or \"injected\", not 'injectd'" in (
        started.stderr
    )
