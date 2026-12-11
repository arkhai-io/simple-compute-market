"""The due read, and the claim every transition out of ``leased`` makes on it.

Library integration: the real ledger over a SQLite file its chain built from
the site's baseline and migrations, with the eventing component's schema and
recorder, and a release guard that records each call. The provisioning service
composes one ledger for its lease lifecycle and for the route a storefront
activates through, serialized by the ledger's own lock, so one ledger plays
both here. Each ordering is made explicit by completing one call before the
next begins, and one case holds a claim inside its transaction while an
activation asks for the ledger, each step signalled by an explicit event and
every wait bounded. Each refusal
asserts the lease's state, its lease-end records, the capacity events, the
site's events and the guard's calls it leaves.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import injected_time
import pytest
from eventing import SCHEMA_STEPS, Catalogue, EventReader, Recorder, Source
from injected_time import InjectedTime
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from market_site import CapacityLedgerService, LeaseObservation, LedgerSiteAuthority
from market_site import migrations as site_migrations
from market_site.events import SITE_KINDS
from market_site.ledger import CapacityConflictError
from pool_facts_double import PoolFactsDouble

POOL_ID = "default"
#: The accepted deadline every lease here commits with.
DEADLINE_SECONDS = 600
#: Bound on every wait, so a lock regression fails rather than hangs.
WAIT_SECONDS = 5


def _at(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, timezone.utc)


class _RecordingGuard:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(self, db, capacity_reservation_id: str) -> bool:
        self.calls.append(capacity_reservation_id)
        return True


class _PausingLedger(CapacityLedgerService):
    """Pauses one claim after it reads the lease and before it writes, inside
    its serialized transaction, until the test lets it proceed, and signals
    when another thread asks for the ledger's serialization meanwhile."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.pause_next_claim = False
        self.claim_paused = threading.Event()
        self.claim_may_proceed = threading.Event()
        self.another_caller_waits = threading.Event()
        self._claiming: threading.Thread | None = None

    @contextmanager
    def serialized(self) -> Iterator[None]:
        if self.claim_paused.is_set() and threading.current_thread() is not self._claiming:
            self.another_caller_waits.set()
        with super().serialized():
            yield

    def _observation_differs(self, reservation, observed):
        differs = super()._observation_differs(reservation, observed)
        if self.pause_next_claim and observed is not None:
            self.pause_next_claim = False
            self._claiming = threading.current_thread()
            self.claim_paused.set()
            assert self.claim_may_proceed.wait(WAIT_SECONDS)
        return differs


class _Site:
    def __init__(self, path) -> None:
        engine = create_engine(f"sqlite:///{path}", poolclass=NullPool)
        with engine.begin() as connection:
            for migration in (site_migrations.BASELINE, *site_migrations.MIGRATIONS):
                migration.apply(connection)
            for step in SCHEMA_STEPS:
                step.apply(connection)
        self.sessions = sessionmaker(bind=engine)
        pools = PoolFactsDouble()
        pools.declare(POOL_ID, ("vm",))
        self.guard = _RecordingGuard()
        self.ledger = _PausingLedger(
            self.sessions,
            pool_facts=pools,
            unit_claim_keys=("units", "gpu_count"),
            mirror_dimension="gpu_count",
            release_guard=self.guard,
            event_recorder=Recorder(
                Catalogue(SITE_KINDS),
                source=Source(service="fixture-site", instance="fixture"),
                clock=injected_time.now_datetime,
            ),
        )
        self.ledger.register_resource(
            host_id="kvm1", resource_id="compute-kvm1-001", total_units=1,
            attributes={"gpu_model": "H200"}, pool_id=POOL_ID,
        )

    def site_events(self) -> list:
        return EventReader(self.sessions).events(limit=500)


@pytest.fixture
def site(tmp_path, source: InjectedTime) -> _Site:
    return _Site(tmp_path / "site.db")


def _lease(
    ledger: CapacityLedgerService,
    source: InjectedTime,
    key: str = "lease",
    *,
    accepted: int | None = DEADLINE_SECONDS,
    end_after: int = 86400,
) -> str:
    reservation_id = ledger.reserve(
        placement_key=key, claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={}
    )["capacity_reservation_id"]
    ledger.commit(
        capacity_reservation_id=reservation_id,
        lease_start_utc=_at(source.now()).isoformat(),
        lease_end_utc=_at(source.now() + end_after).isoformat(),
        delivery_deadline_seconds=accepted,
    )
    return reservation_id


def _due_ids(ledger: CapacityLedgerService, source: InjectedTime) -> list[str]:
    return [
        row["capacity_reservation_id"]
        for row in ledger.list_lease_due(_at(source.now()))
    ]


def _due(ledger: CapacityLedgerService, source: InjectedTime, reservation_id: str) -> dict:
    (row,) = [
        row for row in ledger.list_lease_due(_at(source.now()))
        if row["capacity_reservation_id"] == reservation_id
    ]
    return row


# ----------------------------------------------------------------------
# The due read
# ----------------------------------------------------------------------


def test_an_unactivated_lease_is_due_at_its_deadline_instant(site, source):
    lifecycle = site.ledger
    reservation_id = _lease(lifecycle, source)

    source.set(source.now() + DEADLINE_SECONDS - 1)
    assert _due_ids(lifecycle, source) == []

    source.set(source.now() + 1)
    row = _due(lifecycle, source, reservation_id)
    assert row["activation_deadline_utc"] == _at(source.now()).isoformat()
    assert row["activated_at_utc"] is None
    assert row["lease_end_utc"] == _at(source.now() - DEADLINE_SECONDS + 86400).isoformat()


def test_a_storefront_that_stops_before_delivery_leaves_the_lease_due(site, source):
    lifecycle = site.ledger
    reservation_id = _lease(lifecycle, source)

    source.set(source.now() + DEADLINE_SECONDS + 3600)

    assert _due_ids(lifecycle, source) == [reservation_id]


def test_a_lease_activated_before_its_deadline_is_due_only_at_its_end(site, source):
    lifecycle = route = site.ledger
    reservation_id = _lease(lifecycle, source, end_after=7200)
    route.activate_lease(reservation_id)

    source.set(source.now() + DEADLINE_SECONDS + 60)
    assert _due_ids(lifecycle, source) == []

    source.set(source.now() + 7200)
    assert _due_ids(lifecycle, source) == [reservation_id]


def test_a_lease_with_no_deadline_never_activated_is_due_only_at_its_end(site, source):
    lifecycle = site.ledger
    reservation_id = _lease(lifecycle, source, accepted=None, end_after=7200)

    source.set(source.now() + 3600)
    assert _due_ids(lifecycle, source) == []

    source.set(source.now() + 3600)
    assert _due_ids(lifecycle, source) == [reservation_id]


def test_admission_still_accounts_a_lease_past_its_deadline(site, source):
    lifecycle = site.ledger
    reservation_id = _lease(lifecycle, source)
    source.set(source.now() + DEADLINE_SECONDS + 60)
    assert _due_ids(lifecycle, source) == [reservation_id]

    def overlapping(key: str):
        return lifecycle.reserve(
            placement_key=key,
            claim={"offering_mode": "vm", "gpu_count": 1},
            deal_ref={},
            lease_start_utc=_at(source.now()).isoformat(),
            lease_duration_seconds=3600,
        )

    assert overlapping("overlapping") is None
    assert lifecycle.get_reservation(reservation_id)["state"] == "leased"
    assert lifecycle.release(capacity_reservation_id=reservation_id) is not None
    assert overlapping("after-release") is not None


# ----------------------------------------------------------------------
# The claim: each transition out of ``leased``, in both orders against
# activation, against a truncation, and without observed values.
# ----------------------------------------------------------------------


def _release(authority: LedgerSiteAuthority, reservation_id: str, observed):
    return authority.record_release_success(
        reservation_id, observed=observed,
        end_context={"cause": "activation_lapsed", "deadline_phase": "activation"},
    )


def _fail(authority: LedgerSiteAuthority, reservation_id: str, observed):
    return authority.record_release_failure(
        reservation_id, reason="release_unproven", observed=observed,
        end_context={"cause": "activation_lapsed", "deadline_phase": "activation"},
    )


def _begin(authority: LedgerSiteAuthority, reservation_id: str, observed):
    return authority.begin_release(
        reservation_id, release_job_id="fulfillment-1", observed=observed,
        end_context={"cause": "activation_lapsed", "deadline_phase": "activation"},
    )


TRANSITIONS = [
    pytest.param(_release, "released", id="direct-release"),
    pytest.param(_fail, "release_failed", id="release-failure"),
    pytest.param(_begin, "releasing", id="begin-releasing"),
]


def _unchanged(site: _Site, reservation_id: str, version: int, events: int) -> None:
    assert site.ledger.get_reservation(reservation_id)["state"] == "leased"
    assert site.ledger.lease_end_events(reservation_id) == []
    assert site.ledger.events_after(version)[0] == []
    assert len(site.site_events()) == events
    assert site.guard.calls == []


def _lapse_reports(site: _Site, reservation_id: str) -> list[dict]:
    return [
        record for record in site.ledger.lease_end_events(reservation_id)
        if record["cause"] == "activation_lapsed"
    ]


@pytest.mark.parametrize(("transition", "_state"), TRANSITIONS)
def test_activation_wins_against_a_stale_due_read(site, source, transition, _state):
    lifecycle = route = site.ledger
    reservation_id = _lease(lifecycle, source)
    source.set(source.now() + DEADLINE_SECONDS)
    observed = LeaseObservation.of(_due(lifecycle, source, reservation_id))
    route.activate_lease(reservation_id)
    _, version = lifecycle.events_after(0)
    events = len(site.site_events())

    assert transition(LedgerSiteAuthority(lifecycle), reservation_id, observed) is None

    _unchanged(site, reservation_id, version, events)
    assert _due_ids(lifecycle, source) == []


@pytest.mark.parametrize(("transition", "state"), TRANSITIONS)
def test_expiry_wins_against_activation(site, source, transition, state):
    lifecycle = route = site.ledger
    reservation_id = _lease(lifecycle, source)
    source.set(source.now() + DEADLINE_SECONDS)
    observed = LeaseObservation.of(_due(lifecycle, source, reservation_id))

    claimed = transition(LedgerSiteAuthority(lifecycle), reservation_id, observed)
    with pytest.raises(CapacityConflictError):
        route.activate_lease(reservation_id)

    assert claimed["state"] == state
    row = lifecycle.get_reservation(reservation_id)
    assert (row["state"], row["activated_at_utc"]) == (state, None)
    assert len(_lapse_reports(site, reservation_id)) == 1


@pytest.mark.parametrize(("transition", "_state"), TRANSITIONS)
def test_a_truncation_between_the_due_read_and_the_claim_refuses_it(
    site, source, transition, _state
):
    lifecycle = route = site.ledger
    reservation_id = _lease(lifecycle, source)
    source.set(source.now() + DEADLINE_SECONDS)
    observed = LeaseObservation.of(_due(lifecycle, source, reservation_id))
    route.truncate_lease(
        capacity_reservation_id=reservation_id,
        lease_end_utc=(_at(source.now()) + timedelta(seconds=60)).isoformat(),
    )
    _, version = lifecycle.events_after(0)
    events = len(site.site_events())

    assert transition(LedgerSiteAuthority(lifecycle), reservation_id, observed) is None

    _unchanged(site, reservation_id, version, events)
    assert _due_ids(lifecycle, source) == [reservation_id]


@pytest.mark.parametrize(("transition", "state"), TRANSITIONS)
def test_a_transition_without_observed_values_is_conditioned_on_state_alone(
    site, source, transition, state
):
    lifecycle = route = site.ledger
    reservation_id = _lease(lifecycle, source)
    route.activate_lease(reservation_id)

    claimed = transition(LedgerSiteAuthority(lifecycle), reservation_id, None)

    assert claimed["state"] == state


@pytest.mark.parametrize(("transition", "state"), TRANSITIONS)
def test_an_activation_arriving_during_the_claim_waits_for_it_and_is_refused(
    site, source, transition, state
):
    lifecycle = site.ledger
    reservation_id = _lease(lifecycle, source)
    source.set(source.now() + DEADLINE_SECONDS)
    observed = LeaseObservation.of(_due(lifecycle, source, reservation_id))
    outcomes: dict[str, object] = {}

    def claim() -> None:
        outcomes["claim"] = transition(LedgerSiteAuthority(lifecycle), reservation_id, observed)

    def activate() -> None:
        try:
            outcomes["activation"] = lifecycle.activate_lease(reservation_id)
        except CapacityConflictError as refused:
            outcomes["activation"] = refused

    lifecycle.pause_next_claim = True
    claiming = threading.Thread(target=claim)
    activating = threading.Thread(target=activate)
    try:
        claiming.start()
        assert lifecycle.claim_paused.wait(WAIT_SECONDS)
        activating.start()
        assert lifecycle.another_caller_waits.wait(WAIT_SECONDS)
        assert "activation" not in outcomes
    finally:
        lifecycle.claim_may_proceed.set()
        claiming.join(WAIT_SECONDS)
        if activating.ident is not None:
            activating.join(WAIT_SECONDS)

    assert not claiming.is_alive() and not activating.is_alive()
    assert outcomes["claim"]["state"] == state
    assert isinstance(outcomes["activation"], CapacityConflictError)
    assert lifecycle.get_reservation(reservation_id)["activated_at_utc"] is None


def test_an_unchanged_lease_is_claimed_once_observed(site, source):
    lifecycle = site.ledger
    reservation_id = _lease(lifecycle, source)
    source.set(source.now() + DEADLINE_SECONDS)
    observed = LeaseObservation.of(_due(lifecycle, source, reservation_id))

    began = _begin(LedgerSiteAuthority(lifecycle), reservation_id, observed)

    assert began["state"] == "releasing"
    (record,) = lifecycle.lease_end_events(reservation_id)
    assert (record["cause"], record["deadline_phase"]) == ("activation_lapsed", "activation")
