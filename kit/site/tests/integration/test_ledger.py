"""CapacityLedgerService: reserve/commit/release mechanics + event feed."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import pytest
from injected_time import InjectedTime
from sqlalchemy import Column, MetaData, String, Table, create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from market_site import CapacityDeclaration
from market_site.db import (
    HELD_RESERVATION_STATES,
    Base,
    CapacityBucket,
    CapacityReservation,
)
from market_site.ledger import (
    ALLOCATION_MODE_EXCLUSIVE,
    ALLOCATION_MODE_SHAREABLE,
    CapacityConflictError,
    CapacityLedgerService,
    UndeclaredOfferingModeError,
    UnknownPoolError,
)
from market_site.projections import SiteProjectionService
from pool_facts_double import PoolFactsDouble

DEFAULT_POOL_ID = "default"


def _make_ledger(**kwargs) -> CapacityLedgerService:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
    pools = PoolFactsDouble()
    pools.declare(DEFAULT_POOL_ID, ("bare_metal", "vm"))
    kwargs.setdefault("pool_facts", pools)
    # This suite exercises VM-flavored claim shapes ("gpu_count"-only
    # reservations, "compute-kvm1-001"-style resource ids), so it opts into
    # the "gpu_count" unit-claim alias explicitly the same way the VM
    # composition root does — the ledger's own default is domain-neutral
    # ("units",).
    kwargs.setdefault("unit_claim_keys", ("units", "gpu_count"))
    kwargs.setdefault("mirror_dimension", "gpu_count")
    return CapacityLedgerService(session_factory, **kwargs)

def _pools(ledger: CapacityLedgerService) -> PoolFactsDouble:
    """The pool facts the ledger was built with."""
    return ledger._pool_facts


def _declare_pool(
    ledger: CapacityLedgerService,
    pool_id: str,
    *modes: str,
) -> None:
    _pools(ledger).declare(pool_id, modes)


@pytest.fixture
def ledger() -> CapacityLedgerService:
    return _make_ledger()


@pytest.fixture
def seeded(ledger: CapacityLedgerService) -> CapacityLedgerService:
    ledger.register_resource(host_id="kvm1", 
        resource_id="compute-kvm1-001",
        total_units=8,
        resource_subtype="h200",
        attributes={"gpu_model": "H200", "region": "us-west"},
        pool_id="default",
    )
    return ledger


class _WritingRecorder:
    """Writes each lease end's identity beside it, as a record-time hook does,
    failing while ``fail`` is set."""

    def __init__(self, table: Table) -> None:
        self.table = table
        self.fail = True

    def record(self, session, draft):
        if draft.kind == "site.lease_ended":
            session.execute(self.table.insert().values(event_id=draft.details["event_id"]))
            if self.fail:
                raise RuntimeError("the event's write failed")


@pytest.mark.parametrize("transition", ["release", "begin_releasing", "release_failure", "force_release"])
def test_a_lease_end_and_what_its_event_writes_are_atomic_and_deduplicated(transition):
    written = Table("fixture_end_reports", MetaData(), Column("event_id", String, primary_key=True))
    recorder = _WritingRecorder(written)
    ledger = _make_ledger(site_id="fixture-site", event_recorder=recorder)
    with ledger._session_factory() as db, db.begin():
        written.create(db.connection())
        db.add(CapacityReservation(
            capacity_reservation_id="fixture-end", state="leased", offering_mode="vm",
        ))

    def end():
        if transition == "release":
            return ledger.release(capacity_reservation_id="fixture-end")
        if transition == "force_release":
            return ledger.release(capacity_reservation_id="fixture-end", forced=True)
        if transition == "release_failure":
            return ledger.record_release_failed("fixture-end", reason="fixture failure")
        return ledger.begin_releasing("fixture-end", release_job_id="fixture-release")

    with pytest.raises(RuntimeError, match="the event's write failed"):
        end()
    assert ledger.get_reservation("fixture-end")["state"] == "leased"
    assert ledger.lease_end_events("fixture-end") == []
    with ledger._session_factory() as db:
        assert db.execute(select(written)).all() == []
    recorder.fail = False
    assert end() is not None
    original = ledger.lease_end_events("fixture-end")
    assert len(original) == 1
    end()
    assert ledger.lease_end_events("fixture-end") == original
    with ledger._session_factory() as db:
        assert db.execute(select(written.c.event_id)).scalars().all() == [original[0]["event_id"]]


def test_snapshot_reports_availability(seeded: CapacityLedgerService):
    rows = seeded.snapshot()
    assert len(rows) == 1
    assert rows[0]["resource_id"] == "compute-kvm1-001"
    assert rows[0]["available_units"] == 8
    assert rows[0]["state"] == "available"


def test_probe_consumes_nothing(seeded: CapacityLedgerService):
    match = seeded.probe(claim={"offering_mode": "vm", **{"gpu_model": "H200", "gpu_count": 2}})
    assert match is not None
    assert match["host_id"] == "kvm1"
    assert match["allocated_gpu_count"] == 2
    assert seeded.snapshot()[0]["available_units"] == 8


def test_probe_mismatched_claim_returns_none(seeded: CapacityLedgerService):
    assert seeded.probe(claim={"offering_mode": "vm", **{"gpu_model": "A100"}}) is None
    assert seeded.probe(claim={"offering_mode": "vm", **{"gpu_count": 9}}) is None


def test_vm_claim_with_vm_host_does_not_match_hostless_resource(
    ledger: CapacityLedgerService,
):
    ledger.register_resource(
        resource_id="hostless", total_units=8, attributes={"gpu_model": "H200"},
        pool_id="default",
    )
    assert ledger.probe(claim={"offering_mode": "vm", **{"gpu_count": 1, "host_id": "kvm1"}}) is None
    assert ledger.probe(claim={"offering_mode": "vm", **{"gpu_count": 1}}) is not None


def _register_dual_mode_host(ledger: CapacityLedgerService) -> None:
    ledger.register_resource(host_id="kvm1", 
        resource_id="compute-host-1",
        total_units=8,
        resource_subtype="h200",
        attributes={
            "gpu_model": "H200",
            "physical_host_id": "physical-host-1",
            "allocation_mode": ALLOCATION_MODE_SHAREABLE,
        },
        pool_id="default",
    )
    ledger.register_resource(
        resource_id="bare-metal-host-1",
        total_units=1,
        resource_subtype="h200",
        host_id="node-1",
        attributes={
            "gpu_model": "H200",
            "physical_host_id": "physical-host-1",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
        },
        pool_id="default",
    )


def test_dual_mode_host_snapshot_exposes_vm_and_bare_metal_when_free(
    ledger: CapacityLedgerService,
):
    _register_dual_mode_host(ledger)

    by_id = {row["resource_id"]: row for row in ledger.snapshot()}

    assert by_id["compute-host-1"]["available_units"] == 8
    assert by_id["bare-metal-host-1"]["available_units"] == 1
    assert ledger.probe(claim={"offering_mode": "vm", **{"gpu_count": 2, "host_id": "kvm1"}})["resource_id"] == "compute-host-1"
    assert ledger.probe(claim={
        "offering_mode": "bare_metal",
        "physical_host_id": "physical-host-1",
        "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
    })["resource_id"] == "bare-metal-host-1"


def test_vm_slice_reservation_blocks_bare_metal_on_same_physical_host(
    ledger: CapacityLedgerService,
):
    _register_dual_mode_host(ledger)

    vm = ledger.reserve(placement_key="placement-1", claim={"offering_mode": "vm", **{"gpu_count": 2, "host_id": "kvm1"}}, deal_ref={"escrow_uid": "0xvm"},)

    assert vm is not None
    by_id = {row["resource_id"]: row for row in ledger.snapshot()}
    assert by_id["compute-host-1"]["available_units"] == 6
    assert by_id["bare-metal-host-1"]["available_units"] == 0
    assert by_id["bare-metal-host-1"]["state"] == "leased"
    assert ledger.probe(claim={
        "offering_mode": "bare_metal",
        "physical_host_id": "physical-host-1",
        "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
    }) is None

    second_vm = ledger.reserve(placement_key="placement-2", claim={"offering_mode": "vm", **{"gpu_count": 6, "host_id": "kvm1"}}, deal_ref={"escrow_uid": "0xvm2"},)
    assert second_vm is not None
    assert second_vm["resource_id"] == "compute-host-1"

def test_pool_mode_permission_does_not_replace_cross_mode_physical_conflict(
    ledger: CapacityLedgerService,
):
    _register_dual_mode_host(ledger)
    assert ledger.reserve(
        placement_key="placement-3",
        claim={"offering_mode": "vm", "gpu_count": 1, "host_id": "kvm1"},
        deal_ref={"escrow_uid": "0xvm-independent"},
    ) is not None
    bare_metal_claim = {
        "offering_mode": "bare_metal",
        "physical_host_id": "physical-host-1",
        "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
    }

    _pools(ledger).change(DEFAULT_POOL_ID, deliverable_modes=frozenset({"vm"}))
    with pytest.raises(UndeclaredOfferingModeError, match="'bare_metal'"):
        ledger.reserve(placement_key="placement-4", claim=bare_metal_claim, deal_ref={})

    _pools(ledger).change(
        DEFAULT_POOL_ID, deliverable_modes=frozenset({"bare_metal", "vm"})
    )
    assert ledger.reserve(placement_key="placement-5", claim=bare_metal_claim, deal_ref={}) is None


def test_bare_metal_reservation_blocks_vm_slices_on_same_physical_host(
    ledger: CapacityLedgerService,
):
    _register_dual_mode_host(ledger)

    bare_metal = ledger.reserve(
        placement_key="placement-6",
        claim={
            "offering_mode": "bare_metal",
            "physical_host_id": "physical-host-1",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
        },
        deal_ref={"escrow_uid": "0xbm"},
    )

    assert bare_metal is not None
    by_id = {row["resource_id"]: row for row in ledger.snapshot()}
    assert by_id["bare-metal-host-1"]["available_units"] == 0
    assert by_id["compute-host-1"]["available_units"] == 0
    assert by_id["compute-host-1"]["state"] == "leased"
    assert ledger.probe(claim={"offering_mode": "vm", **{"gpu_count": 1, "host_id": "kvm1"}}) is None


def test_releasing_cross_mode_reservation_keeps_sibling_capacity_blocked(
    ledger: CapacityLedgerService,
):
    _register_dual_mode_host(ledger)
    bare_metal = ledger.reserve(
        placement_key="placement-7",
        claim={
            "offering_mode": "bare_metal",
            "physical_host_id": "physical-host-1",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
        },
        deal_ref={"escrow_uid": "0xbm"},
    )

    assert ledger.begin_releasing(
        bare_metal["capacity_reservation_id"], release_job_id="teardown-1"
    )["state"] == "releasing"

    by_id = {row["resource_id"]: row for row in ledger.snapshot()}
    assert by_id["compute-host-1"]["available_units"] == 0
    assert ledger.probe(claim={"offering_mode": "vm", **{"gpu_count": 1, "host_id": "kvm1"}}) is None


def test_release_restores_cross_mode_sibling_capacity(
    ledger: CapacityLedgerService,
):
    _register_dual_mode_host(ledger)
    vm = ledger.reserve(placement_key="placement-8", claim={"offering_mode": "vm", **{"gpu_count": 2, "host_id": "kvm1"}}, deal_ref={"escrow_uid": "0xvm"},)

    ledger.release(capacity_reservation_id=vm["capacity_reservation_id"])

    by_id = {row["resource_id"]: row for row in ledger.snapshot()}
    assert by_id["compute-host-1"]["available_units"] == 8
    assert by_id["bare-metal-host-1"]["available_units"] == 1


def test_required_attributes_remains_available_as_local_guard():
    guarded = _make_ledger(required_attributes=("host_id",))
    guarded.register_resource(
        resource_id="hostless", total_units=8, attributes={"gpu_model": "H200"},
        pool_id="default",
    )
    assert guarded.probe(claim={"offering_mode": "vm", **{"gpu_count": 1}}) is None


def test_generic_ledger_has_no_attribute_requirement():
    # A host without an eligibility invariant (the tokens service)
    # matches attribute-less resources and speaks the generic unit key.
    generic = _make_ledger()
    generic.register_resource(
        resource_id="svc-quota", total_units=1000, resource_type="api_credits",
        pool_id="default",
    )
    match = generic.probe(claim={"offering_mode": "vm", **{"units": 250}})
    assert match is not None
    assert match["allocated_units"] == 250
    assert match["available_units"] == 1000  # probe consumes nothing

    reserved = generic.reserve(placement_key="placement-9", claim={"offering_mode": "vm", **{"units": 250}}, deal_ref={"escrow_uid": "0xq"},)
    assert reserved["allocated_units"] == 250
    assert reserved["available_units"] == 750
    assert generic.snapshot()[0]["available_units"] == 750

    # Open-ended commit: leased with no lease tail, never watchdog-due.
    committed = generic.commit(
        resource_id=reserved["resource_id"],
        capacity_reservation_id=reserved["capacity_reservation_id"],
    )
    assert committed["state"] == "leased"
    assert committed["lease_end_utc"] is None
    assert generic.list_lease_due(datetime.now(timezone.utc)) == []

    with pytest.raises(ValueError):
        generic.probe(claim={"offering_mode": "vm", **{"units": 0}})



def test_missing_offering_mode_is_never_inferred_from_vm_resource(
    seeded: CapacityLedgerService,
):
    with pytest.raises(ValueError, match="offering_mode"):
        seeded.reserve(placement_key="placement-10", claim={"gpu_count": 1}, deal_ref={})
    with pytest.raises(ValueError, match="offering_mode"):
        seeded.probe(claim={"gpu_count": 1})


def test_absent_or_mismatched_pool_declaration_delivers_nothing(
    seeded: CapacityLedgerService,
):
    _pools(seeded).change(DEFAULT_POOL_ID, deliverable_modes=frozenset())

    with pytest.raises(UndeclaredOfferingModeError, match="'vm'"):
        seeded.reserve(
            placement_key="placement-11",
            claim={"offering_mode": "vm", "gpu_count": 1},
            deal_ref={},
        )
    assert seeded.snapshot()[0]["available_units"] == 8

    _pools(seeded).change(DEFAULT_POOL_ID, deliverable_modes=frozenset({"bare_metal"}))

    with pytest.raises(UndeclaredOfferingModeError, match="'vm'"):
        seeded.reserve(
            placement_key="placement-12",
            claim={"offering_mode": "vm", "gpu_count": 1},
            deal_ref={},
        )
    assert seeded.snapshot()[0]["available_units"] == 8


def test_undeclared_mode_refusal_is_independent_of_live_availability(
    seeded: CapacityLedgerService,
):
    reserved = seeded.reserve(
        placement_key="placement-13",
        claim={"offering_mode": "vm", "gpu_count": 8},
        deal_ref={"escrow_uid": "0xfull"},
    )
    assert reserved is not None
    assert seeded.snapshot()[0]["available_units"] == 0

    _pools(seeded).change(DEFAULT_POOL_ID, deliverable_modes=frozenset({"bare_metal"}))

    with pytest.raises(UndeclaredOfferingModeError, match="'vm'"):
        seeded.reserve(
            placement_key="placement-14",
            claim={"offering_mode": "vm", "gpu_count": 1},
            deal_ref={"escrow_uid": "0xpolicy-before-availability"},
        )


def test_reserve_derives_executor_ref_but_records_the_requested_mode(
    seeded: CapacityLedgerService,
):
    """The matched resource supplies executor placement, never its mode.

    ``reserve()`` writes ``executor_ref`` from the resource's ``host_id``
    attribute while persisting the claim's explicit ``offering_mode``. Its
    immediate return is the opaque match view; the durable reservation view
    exposes the recorded executor identity.
    """
    reserved = seeded.reserve(placement_key="placement-15", claim={"offering_mode": "vm", **{"gpu_count": 1}}, deal_ref={"escrow_uid": "0xn"})
    assert reserved is not None
    assert reserved["host_id"] == "kvm1"  # _match_payload, from the resource's own attributes

    row = seeded.get_reservation(reserved["capacity_reservation_id"])
    assert row["executor_ref"] == {"host_id": "kvm1"}
    assert row["offering_mode"] == "vm"
    assert row["host_id"] == "kvm1"  # _reservation_payload, now sourced from executor_ref


def test_reserve_decrements_and_releases_restore(seeded: CapacityLedgerService):
    reserved = seeded.reserve(placement_key="neg-esc:settlement", claim={"offering_mode": "vm", **{"gpu_count": 3}}, deal_ref={"listing_id": "lst-1", "escrow_uid": "0xesc"},)
    assert reserved is not None
    assert reserved["allocated_gpu_count"] == 3
    assert reserved["available_gpu_count"] == 5
    assert seeded.snapshot()[0]["available_units"] == 5

    # Second reservation cannot exceed the remainder.
    assert seeded.reserve(placement_key="neg-big:settlement", claim={"offering_mode": "vm", **{"gpu_count": 6}}, deal_ref={}) is None

    released = seeded.release(capacity_reservation_id=reserved["capacity_reservation_id"])
    assert released is not None and released["state"] == "released"
    assert seeded.snapshot()[0]["available_units"] == 8

    # Idempotent: duplicate release returns the authoritative terminal row
    # without advancing the anonymous capacity event version.
    _, version_before = seeded.events_after(0)
    duplicate = seeded.release(capacity_reservation_id=reserved["capacity_reservation_id"])
    _, version_after = seeded.events_after(0)
    assert duplicate == released
    assert version_after == version_before


_SETTLEMENT_KEY = "neg-4c1e:settlement"
_HOLD_KEY = "neg-4c1e:hold"
_WINDOW = {
    "lease_start_utc": "2030-01-01T00:00:00Z",
    "lease_duration_seconds": 3600,
}


def _keyed_reserve(
    ledger: CapacityLedgerService,
    key: str,
    *,
    claim: dict | None = None,
    deal_ref: dict | None = None,
    **kwargs,
) -> dict | None:
    window = {**_WINDOW, **kwargs}
    return ledger.reserve(
        placement_key=key,
        claim=claim or {"offering_mode": "vm", "gpu_count": 2},
        deal_ref=deal_ref or {"listing_id": "lst-1"},
        **window,
    )


def _reservation_count(ledger: CapacityLedgerService) -> int:
    with ledger._session_factory() as db:
        return db.query(CapacityReservation).count()


def _expire_hold(ledger: CapacityLedgerService, capacity_reservation_id: str) -> None:
    with ledger._session_factory() as db:
        row = db.get(CapacityReservation, capacity_reservation_id)
        row.hold_expires_at = (
            datetime.now(timezone.utc) - timedelta(seconds=1)
        ).isoformat()
        db.commit()


def test_a_lost_reserve_acknowledgement_is_replayed_under_its_placement_key(
    seeded: CapacityLedgerService,
):
    """A storefront repeating a reserve whose answer it never received gets
    the reservation the first call created, and the site admits nothing."""
    first = _keyed_reserve(seeded, _SETTLEMENT_KEY)
    _, version = seeded.events_after(0)

    replay = _keyed_reserve(seeded, _SETTLEMENT_KEY)

    assert replay["capacity_reservation_id"] == first["capacity_reservation_id"]
    assert replay["state"] == "reserved"
    assert replay["resource_id"] == first["resource_id"]
    assert replay["host_id"] == first["host_id"] == "kvm1"
    assert _reservation_count(seeded) == 1
    assert seeded.events_after(0)[1] == version


def test_a_reserve_retried_while_its_hold_is_held_returns_the_hold(
    seeded: CapacityLedgerService,
):
    """A retry under the key before the first reservation's identity was
    recorded anywhere returns the hold, and consumes no further capacity."""
    first = _keyed_reserve(seeded, _HOLD_KEY, ttl_seconds=60)

    retried = _keyed_reserve(seeded, _HOLD_KEY, ttl_seconds=60)

    assert retried["capacity_reservation_id"] == first["capacity_reservation_id"]
    assert retried["state"] == "reserved"
    assert retried["hold_expires_at"] == first["hold_expires_at"]
    assert _reservation_count(seeded) == 1


def test_a_reserve_retried_after_its_hold_expired_returns_the_expired_hold(
    seeded: CapacityLedgerService,
):
    """The key answers with its lapsed hold and admits nothing; a new attempt
    names a new key and is admitted as if no prior attempt had occurred."""
    first = _keyed_reserve(seeded, _HOLD_KEY, ttl_seconds=60)
    _expire_hold(seeded, first["capacity_reservation_id"])

    retried = _keyed_reserve(seeded, _HOLD_KEY, ttl_seconds=60)
    assert retried["capacity_reservation_id"] == first["capacity_reservation_id"]
    assert retried["state"] == "released"
    assert _reservation_count(seeded) == 1

    attempt = _keyed_reserve(seeded, "neg-4c1e:hold-2", ttl_seconds=60)
    assert attempt["capacity_reservation_id"] != first["capacity_reservation_id"]
    assert seeded.get_reservation(attempt["capacity_reservation_id"])["state"] == "reserved"
    assert _reservation_count(seeded) == 2


def test_a_committed_reservation_answers_its_key(seeded: CapacityLedgerService):
    """A caller retrying after the first attempt already progressed to a
    committed lease finds the lease, and reserves nothing."""
    reserved = _keyed_reserve(seeded, _SETTLEMENT_KEY)
    seeded.commit(
        capacity_reservation_id=reserved["capacity_reservation_id"],
        lease_start_utc="2030-01-01T00:00:00+00:00",
        lease_end_utc="2030-01-01T01:00:00+00:00",
    )

    retried = _keyed_reserve(seeded, _SETTLEMENT_KEY)

    assert retried["capacity_reservation_id"] == reserved["capacity_reservation_id"]
    assert retried["state"] == "leased"
    assert _reservation_count(seeded) == 1


def test_reserves_under_distinct_keys_reserve_distinct_capacity(
    seeded: CapacityLedgerService,
):
    """The key alone recognises a reserve: the same claim and deal ref under
    two keys are two placements."""
    first = _keyed_reserve(seeded, "neg-a:settlement")
    second = _keyed_reserve(seeded, "neg-b:settlement")
    assert first["capacity_reservation_id"] != second["capacity_reservation_id"]
    assert _reservation_count(seeded) == 2


@pytest.mark.parametrize(
    "change",
    [
        {"lease_start_utc": "2030-01-01T00:30:00Z"},
        {"lease_duration_seconds": 7200},
        {"claim": {"offering_mode": "vm", "gpu_count": 3}},
        {"claim": {"offering_mode": "vm", "gpu_count": 2, "pool_id": "default"}},
        {"claim": {"offering_mode": "bare_metal", "gpu_count": 2}},
    ],
    ids=["start", "duration", "dimensions", "pool", "offering_mode"],
)
def test_a_replay_that_changes_the_request_is_refused_with_nothing_written(
    seeded: CapacityLedgerService, change: dict
):
    first = _keyed_reserve(seeded, _SETTLEMENT_KEY)
    _, version = seeded.events_after(0)
    available = seeded.snapshot()[0]["available"]

    with pytest.raises(CapacityConflictError):
        _keyed_reserve(seeded, _SETTLEMENT_KEY, **change)

    assert _reservation_count(seeded) == 1
    assert seeded.events_after(0)[1] == version
    assert seeded.snapshot()[0]["available"] == available
    recorded = seeded.get_reservation(first["capacity_reservation_id"])
    assert recorded["state"] == "reserved"
    assert recorded["lease_start_utc"] == "2030-01-01T00:00:00+00:00"


def test_a_lapsed_hold_is_replaced_by_another_placement_and_still_answers_its_key(
    seeded: CapacityLedgerService,
):
    """An expired ``:hold`` placement does not stand in for the deal's
    ``:settlement`` placement, which is admitted fresh; a replay under the
    hold's key still returns the expired hold rather than a new one."""
    hold = _keyed_reserve(seeded, _HOLD_KEY, ttl_seconds=60)
    _expire_hold(seeded, hold["capacity_reservation_id"])

    settlement = _keyed_reserve(seeded, _SETTLEMENT_KEY)
    hold_replay = _keyed_reserve(seeded, _HOLD_KEY, ttl_seconds=60)

    assert settlement["capacity_reservation_id"] != hold["capacity_reservation_id"]
    assert seeded.get_reservation(settlement["capacity_reservation_id"])["state"] == "reserved"
    assert hold_replay["capacity_reservation_id"] == hold["capacity_reservation_id"]
    assert hold_replay["state"] == "released"
    assert hold_replay["failure_reason"] == "hold_expired"
    assert _reservation_count(seeded) == 2


def test_a_released_placement_replays_released_and_admits_nothing(
    seeded: CapacityLedgerService,
):
    """A placement key answers after release: the caller learns its placement
    ended, and is never handed a fresh hold."""
    first = _keyed_reserve(seeded, _SETTLEMENT_KEY)
    seeded.release(capacity_reservation_id=first["capacity_reservation_id"])
    _, version = seeded.events_after(0)

    replay = _keyed_reserve(seeded, _SETTLEMENT_KEY)

    assert replay["capacity_reservation_id"] == first["capacity_reservation_id"]
    assert replay["state"] == "released"
    assert _reservation_count(seeded) == 1
    assert seeded.events_after(0)[1] == version
    assert seeded.snapshot()[0]["available_units"] == 8


def test_a_replay_is_judged_against_the_request_not_the_lease_it_became(
    seeded: CapacityLedgerService,
):
    """Commit and truncation move the row's window after admission; the exact
    request replayed afterwards still finds the committed, truncated lease."""
    first = _keyed_reserve(seeded, _SETTLEMENT_KEY)
    seeded.commit(
        capacity_reservation_id=first["capacity_reservation_id"],
        lease_start_utc="2030-01-01T00:05:00+00:00",
        lease_end_utc="2030-01-01T01:00:00+00:00",
    )
    seeded.truncate_lease(
        capacity_reservation_id=first["capacity_reservation_id"],
        lease_end_utc="2030-01-01T00:20:00+00:00",
    )

    replay = _keyed_reserve(seeded, _SETTLEMENT_KEY)

    assert replay["capacity_reservation_id"] == first["capacity_reservation_id"]
    assert replay["state"] == "leased"
    assert replay["lease_start_utc"] == "2030-01-01T00:05:00+00:00"
    assert replay["lease_end_utc"] == "2030-01-01T00:20:00+00:00"


def test_a_reserve_never_answers_with_another_placement_s_reservation(
    seeded: CapacityLedgerService,
):
    """An escrow held under one placement key does not answer a reserve under
    another: the second is refused, and nothing is written."""
    _keyed_reserve(seeded, _HOLD_KEY, deal_ref={"escrow_uid": "0xheld"})
    _, version = seeded.events_after(0)

    with pytest.raises(CapacityConflictError):
        _keyed_reserve(seeded, _SETTLEMENT_KEY, deal_ref={"escrow_uid": "0xheld"})

    assert _reservation_count(seeded) == 1
    assert seeded.events_after(0)[1] == version


def test_an_escrow_whose_reservation_was_released_admits_another_placement(
    seeded: CapacityLedgerService,
):
    """Only a held reservation holds its escrow: once released, a new
    placement for the escrow is admitted, and the released one keeps its key."""
    first = _keyed_reserve(seeded, _HOLD_KEY, deal_ref={"escrow_uid": "0xfreed"})
    seeded.release(capacity_reservation_id=first["capacity_reservation_id"])

    second = _keyed_reserve(seeded, _SETTLEMENT_KEY, deal_ref={"escrow_uid": "0xfreed"})

    assert second["capacity_reservation_id"] != first["capacity_reservation_id"]
    assert seeded.get_reservation(second["capacity_reservation_id"])["state"] == "reserved"
    assert _keyed_reserve(
        seeded, _HOLD_KEY, deal_ref={"escrow_uid": "0xfreed"}
    )["capacity_reservation_id"] == first["capacity_reservation_id"]


def test_a_placement_key_inside_the_deal_ref_is_bookkeeping(
    seeded: CapacityLedgerService,
):
    """The site never interprets the deal ref: a key carried in it is
    recorded like any other entry and recognises nothing."""
    first = _keyed_reserve(
        seeded, "neg-a:settlement", deal_ref={"placement_key": _SETTLEMENT_KEY}
    )
    second = _keyed_reserve(
        seeded, "neg-b:settlement", deal_ref={"placement_key": _SETTLEMENT_KEY}
    )
    assert first["capacity_reservation_id"] != second["capacity_reservation_id"]
    recorded = seeded.get_reservation(second["capacity_reservation_id"])
    assert recorded["deal_ref"] == {"placement_key": _SETTLEMENT_KEY}


def test_a_keyed_request_whose_start_the_site_supplied_replays_equal(
    seeded: CapacityLedgerService,
):
    """The window is recorded as asked, so a duration with no start replays
    as the same request even though the site's clock has moved."""
    first = _keyed_reserve(seeded, _SETTLEMENT_KEY, lease_start_utc=None)

    replay = _keyed_reserve(seeded, _SETTLEMENT_KEY, lease_start_utc=None)

    assert replay["capacity_reservation_id"] == first["capacity_reservation_id"]
    assert _reservation_count(seeded) == 1


@pytest.mark.parametrize("key", ["", "   ", 7, None])
def test_a_placement_key_that_is_not_a_string_is_refused(
    seeded: CapacityLedgerService, key
):
    with pytest.raises(ValueError):
        seeded.reserve(
            placement_key=key,
            claim={"offering_mode": "vm", "gpu_count": 1},
            deal_ref={},
        )
    assert _reservation_count(seeded) == 0


def test_future_reservation_ignores_non_overlapping_current_lease(seeded: CapacityLedgerService):
    first = seeded.reserve(placement_key="placement-16", claim={"offering_mode": "vm", **{"gpu_count": 8}}, deal_ref={"escrow_uid": "0xnow"},
    lease_start_utc="2030-01-01T00:00:00Z",
    lease_duration_seconds=3600,)
    assert first is not None

    assert seeded.reserve(placement_key="placement-17", claim={"offering_mode": "vm", **{"gpu_count": 1}}, deal_ref={"escrow_uid": "0xoverlap"},
    lease_start_utc="2030-01-01T00:30:00Z",
    lease_duration_seconds=3600,) is None

    later = seeded.reserve(placement_key="placement-18", claim={"offering_mode": "vm", **{"gpu_count": 8}}, deal_ref={"escrow_uid": "0xlater"},
    lease_start_utc="2030-01-01T02:00:00Z",
    lease_duration_seconds=3600,)
    assert later is not None
    assert later["allocated_gpu_count"] == 8

    # Future bookings do not consume the current snapshot.
    assert seeded.snapshot()[0]["available_units"] == 8


def test_commit_marks_leased_and_sets_window(seeded: CapacityLedgerService):
    reserved = seeded.reserve(placement_key="placement-19", claim={"offering_mode": "vm", **{"gpu_count": 1}}, deal_ref={"escrow_uid": "0xa"})
    committed = seeded.commit(
        resource_id=reserved["resource_id"],
        capacity_reservation_id=reserved["capacity_reservation_id"],
        lease_start_utc="2099-01-01T00:00:00Z",
        lease_end_utc="2099-01-01T01:00:00Z",
        idempotency_ref="0xa",
    )
    assert committed["state"] == "leased"
    assert committed["lease_start_utc"] == "2099-01-01T00:00:00+00:00"
    assert committed["lease_end_utc"] == "2099-01-01T01:00:00Z"

    # Committing a released reservation conflicts.
    seeded.release(capacity_reservation_id=reserved["capacity_reservation_id"])
    with pytest.raises(CapacityConflictError):
        seeded.commit(
            resource_id=reserved["resource_id"],
            capacity_reservation_id=reserved["capacity_reservation_id"],
            lease_end_utc="2099-01-01 00:00",
        )


def test_commit_with_no_resource_id_behaves_identically_to_supplying_it(
    seeded: CapacityLedgerService,
):
    """commit() already ignores resource_id whenever capacity_reservation_id
    is supplied -- confirms that holds for every caller, not just callers
    that omit it explicitly, and stays true if it is ever omitted entirely
    rather than passed as None."""
    with_resource_id = seeded.reserve(placement_key="placement-20", claim={"offering_mode": "vm", **{"gpu_count": 1}}, deal_ref={"escrow_uid": "0xb1"})
    without_resource_id = seeded.reserve(placement_key="placement-21", claim={"offering_mode": "vm", **{"gpu_count": 1}}, deal_ref={"escrow_uid": "0xb2"})

    committed_with = seeded.commit(
        resource_id=with_resource_id["resource_id"],
        capacity_reservation_id=with_resource_id["capacity_reservation_id"],
        lease_start_utc="2099-01-01T00:00:00Z",
        lease_end_utc="2099-01-01T01:00:00Z",
        idempotency_ref="0xb1",
    )
    committed_without = seeded.commit(
        resource_id=None,
        capacity_reservation_id=without_resource_id["capacity_reservation_id"],
        lease_start_utc="2099-01-01T00:00:00Z",
        lease_end_utc="2099-01-01T01:00:00Z",
        idempotency_ref="0xb2",
    )

    assert committed_with["state"] == committed_without["state"] == "leased"
    assert (
        committed_with["lease_start_utc"]
        == committed_without["lease_start_utc"]
        == "2099-01-01T00:00:00+00:00"
    )
    assert (
        committed_with["lease_end_utc"]
        == committed_without["lease_end_utc"]
        == "2099-01-01T01:00:00Z"
    )

    # And omitting the keyword argument entirely (not even passing None)
    # is the same call, since resource_id already defaults to None.
    third = seeded.reserve(placement_key="placement-22", claim={"offering_mode": "vm", **{"gpu_count": 1}}, deal_ref={"escrow_uid": "0xb3"})
    committed_omitted = seeded.commit(
        capacity_reservation_id=third["capacity_reservation_id"],
        lease_start_utc="2099-01-01T00:00:00Z",
        lease_end_utc="2099-01-01T01:00:00Z",
        idempotency_ref="0xb3",
    )
    assert committed_omitted["state"] == "leased"


def test_ttl_hold_expires_without_commit(seeded: CapacityLedgerService):
    reserved = seeded.reserve(placement_key="placement-23", claim={"offering_mode": "vm", **{"gpu_count": 8}}, deal_ref={"escrow_uid": "0xttl"}, ttl_seconds=60,)
    assert reserved["hold_expires_at"] is not None
    assert seeded.reserve(placement_key="placement-24", claim={"offering_mode": "vm", **{"gpu_count": 1}}, deal_ref={}) is None

    # Backdate the hold past its TTL; the next read lapses it.
    with seeded._session_factory() as db:
        row = db.get(CapacityReservation, reserved["capacity_reservation_id"])
        row.hold_expires_at = (
            datetime.now(timezone.utc) - timedelta(seconds=1)
        ).isoformat()
        db.commit()

    assert seeded.snapshot()[0]["available_units"] == 8
    lapsed = seeded.get_reservation(reserved["capacity_reservation_id"])
    assert lapsed["state"] == "released"
    assert lapsed["failure_reason"] == "hold_expired"


def test_expire_due_holds_reclaims_without_another_ledger_call(
    seeded: CapacityLedgerService,
):
    """The watchdog's public entry point, exercised directly rather than
    via the lazy sweep every reserve/commit/release already runs."""
    reserved = seeded.reserve(placement_key="placement-25", claim={"offering_mode": "vm", **{"gpu_count": 8}}, deal_ref={"escrow_uid": "0xwatchdog"}, ttl_seconds=60,)
    assert reserved["hold_expires_at"] is not None

    with seeded._session_factory() as db:
        row = db.get(CapacityReservation, reserved["capacity_reservation_id"])
        row.hold_expires_at = (
            datetime.now(timezone.utc) - timedelta(seconds=1)
        ).isoformat()
        db.commit()

    # No reserve/commit/release/probe call in between — only the public
    # sweep entry point a periodic watchdog would call.
    seeded.expire_due_holds()

    lapsed = seeded.get_reservation(reserved["capacity_reservation_id"])
    assert lapsed["state"] == "released"
    assert lapsed["failure_reason"] == "hold_expired"


def test_committed_hold_survives_ttl(seeded: CapacityLedgerService):
    reserved = seeded.reserve(placement_key="placement-26", claim={"offering_mode": "vm", **{"gpu_count": 2}}, deal_ref={"escrow_uid": "0xkeep"}, ttl_seconds=60,)
    seeded.commit(
        resource_id=reserved["resource_id"],
        capacity_reservation_id=reserved["capacity_reservation_id"],
        lease_end_utc="2099-01-01 00:00",
    )
    committed = seeded.get_reservation(reserved["capacity_reservation_id"])
    assert committed["hold_expires_at"] is None
    assert seeded.snapshot()[0]["available_units"] == 6


def _committed(seeded: CapacityLedgerService, escrow: str, end: str = "2099-01-01 00:00") -> str:
    reserved = seeded.reserve(
        placement_key="placement-27",
        claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={"escrow_uid": escrow}
    )
    seeded.commit(
        capacity_reservation_id=reserved["capacity_reservation_id"],
        lease_start_utc="2026-01-01T00:00:00+00:00",
        lease_end_utc=end,
    )
    return reserved["capacity_reservation_id"]


def test_truncate_lease_moves_a_leased_end_earlier_and_only_earlier(
    seeded: CapacityLedgerService,
):
    reservation_id = _committed(seeded, "0xt")

    truncated = seeded.truncate_lease(
        capacity_reservation_id=reservation_id, lease_end_utc="2027-01-01 00:00"
    )
    assert (truncated["lease_end_utc"], truncated["state"]) == ("2027-01-01 00:00", "leased")
    assert seeded.truncate_lease(
        capacity_reservation_id=reservation_id, lease_end_utc="2028-01-01 00:00"
    ) is None
    assert seeded.get_reservation(reservation_id)["lease_end_utc"] == "2027-01-01 00:00"
    assert seeded.truncate_lease(
        capacity_reservation_id="missing", lease_end_utc="2026-01-01 00:00",
    ) is None


def test_truncate_lease_refuses_an_uncommitted_hold_and_the_lifecycle_states(
    seeded: CapacityLedgerService,
):
    """An uncommitted hold is released, not truncated, and a lease the lifecycle
    is releasing keeps the state and handle the lifecycle recorded."""
    reserved = seeded.reserve(
        placement_key="placement-28",
        claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={"escrow_uid": "0xhold"}
    )
    assert seeded.truncate_lease(
        capacity_reservation_id=reserved["capacity_reservation_id"],
        lease_end_utc="2026-01-01 00:00",
    ) is None
    assert seeded.get_reservation(reserved["capacity_reservation_id"])["state"] == "reserved"

    releasing = _committed(seeded, "0xreleasing")
    seeded.begin_releasing(releasing, release_job_id="fulfillment-1")
    assert seeded.truncate_lease(
        capacity_reservation_id=releasing, lease_end_utc="2026-01-01 00:00"
    ) is None
    row = seeded.get_reservation(releasing)
    assert (row["state"], row["release_job_id"]) == ("releasing", "fulfillment-1")


# ----------------------------------------------------------------------
# Lease activation: one instant, recorded once, on a lease with a lease end.
# ----------------------------------------------------------------------


def _file_ledger(path, pools: PoolFactsDouble) -> CapacityLedgerService:
    """A ledger over a database file, so a second instance reads what the first
    wrote, as a restarted site does."""
    engine = create_engine(f"sqlite:///{path}", poolclass=NullPool)
    Base.metadata.create_all(bind=engine)
    return CapacityLedgerService(
        sessionmaker(bind=engine),
        pool_facts=pools,
        unit_claim_keys=("units", "gpu_count"),
        mirror_dimension="gpu_count",
    )


def test_a_first_activation_records_the_site_s_instant_and_moves_nothing(
    seeded: CapacityLedgerService, source: InjectedTime,
):
    reservation_id = _committed(seeded, "0xactivate")
    before = seeded.get_reservation(reservation_id)
    events_before, _ = seeded.events_after(0)
    assert before["activated_at_utc"] is None

    source.set(source.now() + 60)
    activated = seeded.activate_lease(reservation_id)

    instant = datetime.fromisoformat(activated["activated_at_utc"])
    assert instant.utcoffset() == timedelta(0)
    assert instant == datetime.fromtimestamp(source.now(), timezone.utc)
    assert {key: value for key, value in activated.items() if key != "activated_at_utc"} == {
        key: value for key, value in before.items() if key != "activated_at_utc"
    }
    assert seeded.get_reservation(reservation_id) == activated
    assert seeded.events_after(0)[0] == events_before


def test_a_retried_activation_returns_the_first_instant_after_a_restart(tmp_path):
    path = tmp_path / "site.db"
    pools = PoolFactsDouble()
    pools.declare(DEFAULT_POOL_ID, ("vm",))
    first = _file_ledger(path, pools)
    first.register_resource(
        host_id="kvm1", resource_id="compute-kvm1-001", total_units=8,
        resource_subtype="h200", attributes={"gpu_model": "H200"}, pool_id="default",
    )
    reservation_id = _committed(first, "0xrestart")
    recorded = first.activate_lease(reservation_id)["activated_at_utc"]

    assert first.activate_lease(reservation_id)["activated_at_utc"] == recorded
    restarted = _file_ledger(path, pools)
    assert restarted.activate_lease(reservation_id)["activated_at_utc"] == recorded
    assert restarted.get_reservation(reservation_id)["activated_at_utc"] == recorded


def test_an_activation_after_a_truncation_carries_the_truncated_end(
    seeded: CapacityLedgerService,
):
    reservation_id = _committed(seeded, "0xtruncated-first")
    seeded.truncate_lease(
        capacity_reservation_id=reservation_id, lease_end_utc="2027-01-01 00:00"
    )

    activated = seeded.activate_lease(reservation_id)

    assert activated["lease_end_utc"] == "2027-01-01 00:00"
    assert activated["activated_at_utc"] is not None
    assert seeded.get_reservation(reservation_id)["lease_end_utc"] == "2027-01-01 00:00"


def test_a_truncation_between_a_lost_answer_and_its_retry_is_adopted(
    seeded: CapacityLedgerService,
):
    """An activation whose answer was lost, a truncation, then the retry: the
    retry answers the shorter end and the first instant, and neither call
    extends the lease."""
    reservation_id = _committed(seeded, "0xlost-answer")
    first = seeded.activate_lease(reservation_id)
    seeded.truncate_lease(
        capacity_reservation_id=reservation_id, lease_end_utc="2027-01-01 00:00"
    )

    retried = seeded.activate_lease(reservation_id)

    assert retried["activated_at_utc"] == first["activated_at_utc"]
    assert first["lease_end_utc"] == "2099-01-01 00:00"
    assert retried["lease_end_utc"] == "2027-01-01 00:00"
    assert seeded.get_reservation(reservation_id)["lease_end_utc"] == "2027-01-01 00:00"


def _released_by_the_lifecycle(seeded: CapacityLedgerService, state: str) -> str:
    """A committed lease taken to ``state`` through the ledger's own transitions."""
    reservation_id = _committed(seeded, f"0xactivate-{state}")
    if state == "releasing":
        seeded.begin_releasing(reservation_id, release_job_id="f-1")
    elif state == "release_failed":
        seeded.begin_releasing(reservation_id, release_job_id="f-1")
        seeded.record_release_failed(reservation_id, reason="teardown_failed", release_job_id="f-1")
    elif state == "unmanaged":
        seeded.record_unmanaged(reservation_id, reason="oversight_released")
    elif state == "released":
        seeded.release(capacity_reservation_id=reservation_id)
    elif state == "force_released":
        seeded.release(capacity_reservation_id=reservation_id, forced=True)
    assert seeded.get_reservation(reservation_id)["state"] == state
    return reservation_id


@pytest.mark.parametrize(
    "state", ["releasing", "release_failed", "unmanaged", "released", "force_released"]
)
def test_an_activation_after_the_lifecycle_claimed_the_lease_is_refused(
    seeded: CapacityLedgerService, state: str
):
    reservation_id = _released_by_the_lifecycle(seeded, state)
    before = seeded.get_reservation(reservation_id)
    capacity_before = seeded.snapshot()

    with pytest.raises(CapacityConflictError, match=f"is {state}; cannot activate"):
        seeded.activate_lease(reservation_id)

    assert seeded.get_reservation(reservation_id) == before
    assert before["activated_at_utc"] is None
    assert seeded.snapshot() == capacity_before


def test_an_uncommitted_hold_is_not_activated(seeded: CapacityLedgerService):
    held = seeded.reserve(
        placement_key="placement-29",
        claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={"escrow_uid": "0xheld"}
    )["capacity_reservation_id"]

    with pytest.raises(CapacityConflictError, match="is reserved; cannot activate"):
        seeded.activate_lease(held)

    row = seeded.get_reservation(held)
    assert (row["state"], row["activated_at_utc"]) == ("reserved", None)


def test_an_open_ended_hold_has_no_lease_tail_to_activate(seeded: CapacityLedgerService):
    held = seeded.reserve(
        placement_key="placement-30",
        claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={"escrow_uid": "0xopen"}
    )["capacity_reservation_id"]
    seeded.commit(capacity_reservation_id=held, lease_end_utc=None)

    with pytest.raises(CapacityConflictError, match="has no lease tail"):
        seeded.activate_lease(held)

    row = seeded.get_reservation(held)
    assert (row["state"], row["lease_end_utc"], row["activated_at_utc"]) == (
        "leased", None, None,
    )


def test_an_unknown_reservation_is_not_activated(seeded: CapacityLedgerService):
    assert seeded.activate_lease("missing") is None
    assert seeded.activate_lease("") is None


def test_admission_around_an_activated_lease_is_unchanged(seeded: CapacityLedgerService):
    """Admission accounts a lease's full agreed window before and after its
    activation alike."""
    lease = seeded.reserve(
        placement_key="placement-31",
        claim={"offering_mode": "vm", "gpu_count": 6},
        deal_ref={"escrow_uid": "0xadmitted"},
        lease_start_utc="2030-01-01T00:00:00Z",
        lease_duration_seconds=7200,
    )["capacity_reservation_id"]
    seeded.commit(
        capacity_reservation_id=lease,
        lease_start_utc="2030-01-01T00:00:00Z",
        lease_end_utc="2030-01-01T02:00:00Z",
    )
    window = {"lease_start_utc": "2030-01-01T01:00:00Z", "lease_duration_seconds": 3600}

    def overlapping(units: int):
        return seeded.probe(claim={"offering_mode": "vm", "gpu_count": units}, **window)

    before = (overlapping(2), overlapping(3), seeded.snapshot())
    seeded.activate_lease(lease)
    after = (overlapping(2), overlapping(3), seeded.snapshot())

    assert after == before
    assert before[0] is not None and before[1] is None
    assert seeded.reserve(
        placement_key="placement-32",
        claim={"offering_mode": "vm", "gpu_count": 3}, deal_ref={}, **window
    ) is None
    assert seeded.reserve(
        placement_key="placement-33",
        claim={"offering_mode": "vm", "gpu_count": 2}, deal_ref={}, **window
    ) is not None


def _record_target(seeded: CapacityLedgerService, reservation_id: str, target: str):
    """The write a fulfillment's activation makes, in a transaction of its own."""
    with seeded._session_factory() as db:
        recorded = seeded.record_executor_target_in_session(db, reservation_id, target)
        db.commit()
    return recorded


def test_the_activation_records_the_target_once_and_moves_nothing(
    seeded: CapacityLedgerService,
):
    """The target is recorded on a committed lease without moving its state or
    window and without a capacity event; a recorded target is never replaced."""
    reservation_id = _committed(seeded, "0xl")
    before = seeded.get_reservation(reservation_id)
    events_before, _ = seeded.events_after(0)

    recorded = _record_target(seeded, reservation_id, "tenant-abcd")
    again = _record_target(seeded, reservation_id, "tenant-other")

    assert recorded["executor_target"] == again["executor_target"] == "tenant-abcd"
    after = seeded.get_reservation(reservation_id)
    assert (after["state"], after["lease_start_utc"], after["lease_end_utc"]) == (
        "leased",
        before["lease_start_utc"],
        before["lease_end_utc"],
    )
    assert after["create_job_id"] is None
    assert len(seeded.events_after(0)[0]) == len(events_before)
    assert _record_target(seeded, "missing", "tenant-abcd") is None


def test_the_activation_records_no_target_on_a_terminal_reservation(
    seeded: CapacityLedgerService,
):
    reservation_id = _committed(seeded, "0xterminal")
    seeded.release(capacity_reservation_id=reservation_id)

    assert _record_target(seeded, reservation_id, "tenant-late") is None
    assert seeded.get_reservation(reservation_id)["executor_target"] is None


def test_the_activation_write_leaves_the_commit_to_the_caller(
    seeded: CapacityLedgerService,
):
    reservation_id = _committed(seeded, "0xrollback")

    with seeded._session_factory() as db:
        seeded.record_executor_target_in_session(db, reservation_id, "tenant-x")
        db.rollback()

    assert seeded.get_reservation(reservation_id)["executor_target"] is None


def test_a_commit_records_the_deal_s_escrow_once(seeded: CapacityLedgerService):
    """A hold placed before the deal had an escrow is correlated with it at
    commit, as ``reserve`` would have; a repeat commit records it too, and a
    recorded escrow is never replaced."""
    held = seeded.reserve(
        placement_key="placement-34",
        claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={"listing_id": "l-hold"}
    )
    reservation_id = held["capacity_reservation_id"]
    late = seeded.reserve(
        placement_key="placement-35",
        claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={"listing_id": "l-late"}
    )["capacity_reservation_id"]
    seeded.commit(capacity_reservation_id=late, lease_end_utc="2099-01-01 00:00")

    seeded.commit(
        capacity_reservation_id=reservation_id,
        lease_end_utc="2099-01-01 00:00",
        deal_ref={"escrow_uid": "0xlate-escrow"},
    )
    seeded.commit(
        capacity_reservation_id=reservation_id,
        lease_end_utc="2099-01-01 00:00",
        deal_ref={"escrow_uid": "0xother"},
    )
    seeded.commit(capacity_reservation_id=late, deal_ref={"escrow_uid": "0xrepeat-escrow"})

    found = seeded.get_reservation_by_escrow("0xlate-escrow")
    assert found["capacity_reservation_id"] == reservation_id
    assert seeded.get_reservation(reservation_id)["escrow_uid"] == "0xlate-escrow"
    assert seeded.get_reservation_by_escrow("0xrepeat-escrow")["capacity_reservation_id"] == late


def test_entering_releasing_records_when_the_release_began(seeded: CapacityLedgerService):
    """Each release attempt is timed from its own start: recording the handle
    again keeps it, and a retry after ``release_failed`` begins a new one."""
    reservation_id = _committed(seeded, "0xbegan")

    first = seeded.begin_releasing(reservation_id, release_job_id="f-1")
    again = seeded.begin_releasing(reservation_id, release_job_id="f-1")
    assert seeded.record_release_failed(
        reservation_id, reason="teardown_failed", release_job_id="f-1"
    )["state"] == "release_failed"
    retried = seeded.begin_releasing(reservation_id, release_job_id="f-1")

    assert first["release_requested_at"] is not None
    assert again["release_requested_at"] == first["release_requested_at"]
    assert retried["release_requested_at"] >= first["release_requested_at"]
    assert retried["state"] == "releasing"


def test_a_repeat_commit_never_moves_the_window(seeded: CapacityLedgerService):
    """A lease begins at commit and its window is the first commit's: a retried
    or late commit naming another window, including one after a truncation,
    returns the lease unchanged. Only truncation moves it."""
    reservation_id = _committed(seeded, "0xwindow")

    kept = seeded.commit(
        capacity_reservation_id=reservation_id,
        lease_start_utc="2026-01-02T00:00:00+00:00",
        lease_end_utc="2099-01-02 00:00",
    )
    assert (kept["lease_start_utc"], kept["lease_end_utc"]) == (
        "2026-01-01T00:00:00+00:00",
        "2099-01-01 00:00",
    )

    seeded.truncate_lease(capacity_reservation_id=reservation_id, lease_end_utc="2027-01-01 00:00")
    again = seeded.commit(
        capacity_reservation_id=reservation_id,
        lease_start_utc="2026-01-01T00:00:00+00:00",
        lease_end_utc="2099-01-01 00:00",
    )
    assert again["lease_end_utc"] == "2027-01-01 00:00"


def test_a_commit_of_a_releasing_lease_is_refused_and_changes_nothing(
    seeded: CapacityLedgerService,
):
    reservation_id = _committed(seeded, "0xcommit-releasing")
    seeded.begin_releasing(reservation_id, release_job_id="fulfillment-1")

    with pytest.raises(CapacityConflictError):
        seeded.commit(capacity_reservation_id=reservation_id, lease_end_utc="2099-01-01 00:00")

    assert seeded.get_reservation(reservation_id)["state"] == "releasing"


def test_event_feed_is_versioned_and_anonymous(seeded: CapacityLedgerService):
    reserved = seeded.reserve(placement_key="placement-36", claim={"offering_mode": "vm", **{}}, deal_ref={"escrow_uid": "0xsecret"})
    seeded.commit(
        resource_id=reserved["resource_id"],
        capacity_reservation_id=reserved["capacity_reservation_id"],
        lease_end_utc="2099-01-01 00:00",
    )
    seeded.release(capacity_reservation_id=reserved["capacity_reservation_id"])

    events, latest = seeded.events_after(0)
    kinds = [e["kind"] for e in events]
    # register emits one delta, then reserve/commit/release.
    assert kinds == ["released", "reserved", "committed", "released"]
    versions = [e["version"] for e in events]
    assert versions == sorted(versions) and len(set(versions)) == len(versions)
    assert latest == versions[-1]
    # Anonymous: no deal context on the wire.
    assert all("escrow" not in str(e).lower() for e in events)

    # Paging: after the first two, only the rest come back.
    page, latest_again = seeded.events_after(versions[1])
    assert [e["version"] for e in page] == versions[2:]
    assert latest_again == latest


def test_a_vm_reservation_names_its_target_once(seeded: CapacityLedgerService):
    """A VM reservation's recorded target is ``executor_target``, with no
    VM-named copy on the payload."""
    reservation_id = _committed(seeded, "0xm")
    _record_target(seeded, reservation_id, "tenant-named-once")

    payload = seeded.get_reservation(reservation_id)

    assert payload["offering_mode"] == "vm"
    assert payload["executor_target"] == "tenant-named-once"
    assert "vm_target" not in payload


def test_a_vm_release_handle_has_one_name(seeded: CapacityLedgerService):
    """A VM reservation's release handle is ``release_job_id``, with no
    VM-named copy on the payload or on the stored row."""
    reserved = seeded.reserve(
        placement_key="placement-37",
        claim={"offering_mode": "vm"}, deal_ref={"escrow_uid": "0xhandle"},
    )
    seeded.commit(
        resource_id=reserved["resource_id"],
        capacity_reservation_id=reserved["capacity_reservation_id"],
        lease_start_utc="2020-01-01T00:00:00Z",
        lease_end_utc="2020-01-01 00:00",
    )

    releasing = seeded.begin_releasing(
        reserved["capacity_reservation_id"], release_job_id="fulfillment-1",
    )

    assert releasing["offering_mode"] == "vm"
    assert releasing["release_job_id"] == "fulfillment-1"
    assert "vm_remove_job_id" not in releasing
    assert "vm_remove_job_id" not in CapacityReservation.__table__.columns


def test_list_lease_due_and_begin_releasing(seeded: CapacityLedgerService):
    reserved = seeded.reserve(placement_key="placement-38", claim={"offering_mode": "vm", **{}}, deal_ref={"escrow_uid": "0xdue"})
    seeded.commit(
        resource_id=reserved["resource_id"],
        capacity_reservation_id=reserved["capacity_reservation_id"],
        lease_start_utc="2020-01-01T00:00:00Z",
        lease_end_utc="2020-01-01 00:00",
    )
    due = seeded.list_lease_due(datetime.now(timezone.utc))
    assert [a["capacity_reservation_id"] for a in due] == [reserved["capacity_reservation_id"]]

    releasing = seeded.begin_releasing(
        reserved["capacity_reservation_id"], release_job_id="check-1",
    )
    assert releasing["state"] == "releasing"
    assert releasing["release_job_id"] == "check-1"
    # releasing still holds the units and is no longer "due".
    assert seeded.snapshot()[0]["available_units"] == 7
    assert seeded.list_lease_due(datetime.now(timezone.utc)) == []

    # Future leases are not due.
    future = seeded.reserve(placement_key="placement-39", claim={"offering_mode": "vm", **{}}, deal_ref={})
    seeded.commit(
        resource_id=future["resource_id"],
        capacity_reservation_id=future["capacity_reservation_id"],
        lease_start_utc="2099-01-01T00:00:00Z",
        lease_end_utc="2099-01-01 00:00",
    )
    assert seeded.list_lease_due(datetime.now(timezone.utc)) == []


def test_release_failed_still_holds_capacity(seeded: CapacityLedgerService):
    reserved = seeded.reserve(placement_key="placement-40", claim={"offering_mode": "vm", **{"gpu_count": 2}}, deal_ref={})
    seeded.commit(
        resource_id=reserved["resource_id"],
        capacity_reservation_id=reserved["capacity_reservation_id"],
        lease_start_utc="2020-01-01T00:00:00Z",
        lease_end_utc="2020-01-01 00:00",
    )
    assert seeded.record_release_failed(
        reserved["capacity_reservation_id"], reason="vm_remove_failed"
    )["state"] == "release_failed"
    assert seeded.snapshot()[0]["available_units"] == 6


def _shared_host_ledger() -> CapacityLedgerService:
    ledger = _make_ledger()
    ledger.register_resource(host_id="kvm1", 
        resource_id="host-1-vm-gpus",
        total_units=8,
        attributes={
            "physical_host_id": "host-1",
            "allocation_mode": ALLOCATION_MODE_SHAREABLE,
            "gpu_model": "H200",
        },
        pool_id="default",
    )
    ledger.register_resource(
        resource_id="host-1-bare-metal",
        total_units=1,
        host_id="bm-node-1",
        attributes={
            "physical_host_id": "host-1",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
            "gpu_model": "H200",
        },
        pool_id="default",
    )
    return ledger


def test_exclusive_bare_metal_claim_fails_after_vm_slice_reservation():
    ledger = _shared_host_ledger()
    vm = ledger.reserve(placement_key="placement-41", claim={"offering_mode": "vm", **{"allocation_mode": ALLOCATION_MODE_SHAREABLE, "gpu_count": 2}}, deal_ref={"escrow_uid": "0xvm"},)
    assert vm is not None

    assert ledger.probe(
        claim={
            "offering_mode": "bare_metal",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
        }
    ) is None
    assert ledger.reserve(
        placement_key="placement-42",
        claim={
            "offering_mode": "bare_metal",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
        },
        deal_ref={"escrow_uid": "0xbm"},
    ) is None

    by_id = {row["resource_id"]: row for row in ledger.snapshot()}
    assert by_id["host-1-vm-gpus"]["available_units"] == 6
    assert by_id["host-1-bare-metal"]["available_units"] == 0
    assert by_id["host-1-bare-metal"]["state"] == "leased"


def test_vm_slice_claim_fails_after_exclusive_bare_metal_reservation():
    ledger = _shared_host_ledger()
    bare_metal = ledger.reserve(
        placement_key="placement-43",
        claim={
            "offering_mode": "bare_metal",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
        },
        deal_ref={"escrow_uid": "0xbm"},
    )
    assert bare_metal is not None

    assert ledger.probe(claim={"offering_mode": "vm", **{"allocation_mode": ALLOCATION_MODE_SHAREABLE, "gpu_count": 1}}) is None
    assert ledger.reserve(placement_key="placement-44", claim={"offering_mode": "vm", **{"allocation_mode": ALLOCATION_MODE_SHAREABLE, "gpu_count": 1}}, deal_ref={"escrow_uid": "0xvm"},) is None

    by_id = {row["resource_id"]: row for row in ledger.snapshot()}
    assert by_id["host-1-vm-gpus"]["available_units"] == 0
    assert by_id["host-1-vm-gpus"]["state"] == "leased"
    assert by_id["host-1-bare-metal"]["available_units"] == 0


def test_compatible_vm_slice_claims_still_share_units():
    ledger = _shared_host_ledger()
    first = ledger.reserve(placement_key="placement-45", claim={"offering_mode": "vm", **{"allocation_mode": ALLOCATION_MODE_SHAREABLE, "gpu_count": 2}}, deal_ref={"escrow_uid": "0xvm1"},)
    second = ledger.reserve(placement_key="placement-46", claim={"offering_mode": "vm", **{"allocation_mode": ALLOCATION_MODE_SHAREABLE, "gpu_count": 3}}, deal_ref={"escrow_uid": "0xvm2"},)

    assert first is not None
    assert second is not None
    by_id = {row["resource_id"]: row for row in ledger.snapshot()}
    assert by_id["host-1-vm-gpus"]["available_units"] == 3
    assert by_id["host-1-bare-metal"]["available_units"] == 0
    assert by_id["host-1-bare-metal"]["state"] == "leased"


def test_released_shared_host_reservation_restores_cross_mode_availability():
    ledger = _shared_host_ledger()
    vm = ledger.reserve(placement_key="placement-47", claim={"offering_mode": "vm", **{"allocation_mode": ALLOCATION_MODE_SHAREABLE, "gpu_count": 8}}, deal_ref={"escrow_uid": "0xvm"},)
    assert ledger.reserve(
        placement_key="placement-48",
        claim={
            "offering_mode": "bare_metal",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
        },
        deal_ref={"escrow_uid": "0xbm-blocked"},
    ) is None

    ledger.release(capacity_reservation_id=vm["capacity_reservation_id"])

    bare_metal = ledger.reserve(
        placement_key="placement-49",
        claim={
            "offering_mode": "bare_metal",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
        },
        deal_ref={"escrow_uid": "0xbm"},
    )
    assert bare_metal is not None


def test_release_failed_shared_host_reservation_blocks_cross_mode_claims():
    ledger = _shared_host_ledger()
    vm = ledger.reserve(placement_key="placement-50", claim={"offering_mode": "vm", **{"allocation_mode": ALLOCATION_MODE_SHAREABLE, "gpu_count": 2}}, deal_ref={"escrow_uid": "0xvm"},)
    assert ledger.record_release_failed(
        vm["capacity_reservation_id"], reason="release_submit_failed"
    )["state"] == "release_failed"

    assert ledger.reserve(
        placement_key="placement-51",
        claim={
            "offering_mode": "bare_metal",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
        },
        deal_ref={"escrow_uid": "0xbm"},
    ) is None
    by_id = {row["resource_id"]: row for row in ledger.snapshot()}
    assert by_id["host-1-bare-metal"]["available_units"] == 0
    assert by_id["host-1-bare-metal"]["state"] == "leased"


def test_release_can_mark_force_released(seeded: CapacityLedgerService):
    reserved = seeded.reserve(placement_key="placement-52", claim={"offering_mode": "vm", **{}}, deal_ref={})
    seeded.begin_releasing(reserved["capacity_reservation_id"])
    forced = seeded.release(capacity_reservation_id=reserved["capacity_reservation_id"], forced=True)
    assert forced["state"] == "force_released"
    assert seeded.snapshot()[0]["available_units"] == 8


def test_claim_matches_top_level_fields(seeded: CapacityLedgerService):
    assert seeded.probe(claim={"offering_mode": "vm", **{"resource_subtype": "h200"}}) is not None
    assert seeded.probe(claim={"offering_mode": "vm", **{"resource_id": "compute-kvm1-001"}}) is not None
    assert seeded.probe(claim={"offering_mode": "vm", **{"resource_id": "other"}}) is None
    assert seeded.probe(claim={"offering_mode": "vm", **{"pool_id": "default"}}) is not None
    assert seeded.probe(claim={"offering_mode": "vm", **{"pool_id": "other-pool"}}) is None


def test_gpu_count_validation(seeded: CapacityLedgerService):
    with pytest.raises(ValueError):
        seeded.probe(claim={"offering_mode": "vm", **{"gpu_count": "many"}})
    with pytest.raises(ValueError):
        seeded.reserve(placement_key="placement-53", claim={"offering_mode": "vm", **{"gpu_count": 0}}, deal_ref={})


# ----------------------------------------------------------------------
# multidimensional capacity
# ----------------------------------------------------------------------

@pytest.fixture
def multidim(ledger: CapacityLedgerService) -> CapacityLedgerService:
    ledger.register_resource(host_id="kvm2", 
        resource_id="compute-kvm2-001",
        total_units=8,
        resource_subtype="h200",
        attributes={"gpu_model": "H200", "region": "us-west"},
        capacity={"gpu_count": 8, "vcpu_count": 64, "ram_gb": 512, "disk_gb": 4000},
        pool_id="default",
    )
    return ledger


def test_register_resource_reports_multidimensional_capacity(
    multidim: CapacityLedgerService,
):
    row = multidim.snapshot()[0]
    assert row["capacity"] == {"gpu_count": 8, "vcpu_count": 64, "ram_gb": 512, "disk_gb": 4000}
    assert row["available"] == {"gpu_count": 8, "vcpu_count": 64, "ram_gb": 512, "disk_gb": 4000}
    # total_units mirrors capacity["gpu_count"] for payload compatibility.
    assert row["available_units"] == 8


def test_dimension_claim_fits_and_holds_every_dimension(
    multidim: CapacityLedgerService,
):
    reserved = multidim.reserve(placement_key="placement-54", claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": 2, "vcpu_count": 8, "ram_gb": 64, "disk_gb": 500}}}, deal_ref={"escrow_uid": "0xdim"},)
    assert reserved is not None
    assert reserved["dimensions"] == {"gpu_count": 2, "vcpu_count": 8, "ram_gb": 64, "disk_gb": 500}
    assert reserved["available"] == {
        "gpu_count": 6, "vcpu_count": 56, "ram_gb": 448, "disk_gb": 3500,
    }
    row = multidim.snapshot()[0]
    assert row["available"] == {
        "gpu_count": 6, "vcpu_count": 56, "ram_gb": 448, "disk_gb": 3500,
    }
    # Legacy single-quantity fields still mirror the primary dimension.
    assert reserved["allocated_gpu_count"] == 2
    assert reserved["available_gpu_count"] == 6


def test_dimension_claim_rejected_when_secondary_dimension_does_not_fit(
    multidim: CapacityLedgerService,
):
    """GPU count alone would fit; RAM would not -- must still be rejected.
    """
    assert multidim.probe(claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": 1, "ram_gb": 9999}}}) is None
    assert multidim.reserve(placement_key="placement-55", claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": 1, "ram_gb": 9999}}}, deal_ref={"escrow_uid": "0xtoobig"},) is None
    # Capacity is untouched by the rejected attempt.
    assert multidim.snapshot()[0]["available"]["ram_gb"] == 512


def test_dimension_claim_rejected_for_dimension_resource_never_declares(
    multidim: CapacityLedgerService,
):
    """A dimension the candidate never mentions can't be assumed to have
    room -- distinct from "declared but full"."""
    assert multidim.probe(claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": 1, "network_bandwidth_gbps": 10}}}) is None


def test_concurrent_shareable_holds_accumulate_per_dimension(
    multidim: CapacityLedgerService,
):
    """Two separate holds on one shareable resource must both be counted
    against RAM, not just against GPU count -- the correctness gap a
    declared-capacity-only gate would have missed."""
    first = multidim.reserve(placement_key="placement-56", claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": 1, "ram_gb": 300}}}, deal_ref={"escrow_uid": "0xfirst"},)
    assert first is not None
    # A second hold that alone would fit RAM's remainder does fit...
    second = multidim.reserve(placement_key="placement-57", claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": 1, "ram_gb": 200}}}, deal_ref={"escrow_uid": "0xsecond"},)
    assert second is not None
    # ...but a third that would push combined RAM over capacity must not.
    assert multidim.reserve(placement_key="placement-58", claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": 1, "ram_gb": 50}}}, deal_ref={"escrow_uid": "0xthird"},) is None
    assert multidim.snapshot()[0]["available"]["ram_gb"] == 12


def test_legacy_claim_without_dimensions_still_works_on_multidim_resource(
    multidim: CapacityLedgerService,
):
    reserved = multidim.reserve(placement_key="placement-59", claim={"offering_mode": "vm", **{"gpu_count": 3}}, deal_ref={"escrow_uid": "0xlegacy"},)
    assert reserved is not None
    assert reserved["allocated_gpu_count"] == 3
    assert reserved["available_gpu_count"] == 5
    # Legacy claims never mention the secondary dimensions, so they are
    # not checked or held -- documented pass-1 scope, not a regression:
    # legacy claims behave exactly as they did before this change.
    assert multidim.snapshot()[0]["available"]["ram_gb"] == 512


def test_pre_migration_resource_falls_back_to_gpu_count_only_capacity(
    seeded: CapacityLedgerService,
):
    """A resource registered without ``capacity`` only ever declares
    gpu_count. Any other requested dimension correctly fails to fit
    rather than being silently ignored."""
    assert seeded.probe(claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": 1}}}) is not None
    assert seeded.probe(claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": 1, "ram_gb": 1}}}) is None


def test_release_restores_every_dimension(multidim: CapacityLedgerService):
    reserved = multidim.reserve(placement_key="placement-60", claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": 2, "vcpu_count": 8, "ram_gb": 64, "disk_gb": 500}}}, deal_ref={"escrow_uid": "0xrelease"},)
    multidim.release(capacity_reservation_id=reserved["capacity_reservation_id"])
    row = multidim.snapshot()[0]
    assert row["available"] == {"gpu_count": 8, "vcpu_count": 64, "ram_gb": 512, "disk_gb": 4000}


def test_capacity_events_carry_signed_per_dimension_deltas(
    multidim: CapacityLedgerService,
):
    reserved = multidim.reserve(placement_key="placement-61", claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": 2, "ram_gb": 64}}}, deal_ref={"escrow_uid": "0xevt"},)
    multidim.release(capacity_reservation_id=reserved["capacity_reservation_id"])
    events, _ = multidim.events_after(0)
    by_kind = {e["kind"]: e for e in events}
    assert by_kind["reserved"]["dimensions"] == {"gpu_count": -2, "ram_gb": -64}
    assert by_kind["released"]["dimensions"] == {"gpu_count": 2, "ram_gb": 64}


def test_registration_event_delta_is_capacity_minus_previous_capacity(
    ledger: CapacityLedgerService,
):
    ledger.register_resource(
        resource_id="growing", total_units=2, capacity={"gpu_count": 2, "ram_gb": 100},
        pool_id="default",
    )
    ledger.register_resource(
        resource_id="growing", total_units=4, capacity={"gpu_count": 4, "ram_gb": 100},
        pool_id="default",
    )
    events, _ = ledger.events_after(0)
    deltas = [e["dimensions"] for e in events if e["resource_id"] == "growing"]
    assert deltas[0] == {"gpu_count": 2, "ram_gb": 100}
    assert deltas[1] == {"gpu_count": 2, "ram_gb": 0}

def test_explicit_empty_dimensions_map_is_rejected(seeded: CapacityLedgerService):
    """{"dimensions": {}} declares nothing to request -- must fail loudly,
    not silently fall through to the legacy single-quantity default of 1.
    Presence, not truthiness, is what must be checked here."""
    with pytest.raises(ValueError):
        seeded.probe(claim={"offering_mode": "vm", **{"dimensions": {}}})
    with pytest.raises(ValueError):
        seeded.reserve(placement_key="placement-62", claim={"offering_mode": "vm", **{"dimensions": {}}}, deal_ref={})


@pytest.mark.parametrize("raw", [[], "not-a-mapping", None, 5])
def test_malformed_dimensions_types_are_rejected(seeded: CapacityLedgerService, raw):
    with pytest.raises(ValueError):
        seeded.probe(claim={"offering_mode": "vm", **{"dimensions": raw}})


@pytest.mark.parametrize("value", [0, -1, "not-a-number"])
def test_dimensions_values_must_be_positive_numbers(
    seeded: CapacityLedgerService, value,
):
    with pytest.raises(ValueError):
        seeded.probe(claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": value}}})


def test_dimensions_reject_nan_and_infinity(seeded: CapacityLedgerService):
    """NaN/Infinity parse cleanly into Decimal but raise InvalidOperation
    on comparison -- must surface as the same clean ValueError as any
    other malformed quantity, not an uncaught decimal.InvalidOperation
    """
    with pytest.raises(ValueError):
        seeded.probe(claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": float("nan")}}})
    with pytest.raises(ValueError):
        seeded.probe(claim={"offering_mode": "vm", **{"dimensions": {"gpu_count": float("inf")}}})


def test_register_resource_rejects_conflicting_total_units_and_capacity(
    ledger: CapacityLedgerService,
):
    """total_units is documented as a mirror of capacity['gpu_count']; two
    disagreeing values is a caller bug, not something to silently resolve
    in capacity's favor."""
    with pytest.raises(ValueError):
        ledger.register_resource(
            resource_id="conflicted", total_units=8, capacity={"gpu_count": 4},
            pool_id="default",
        )
    # Consistent values are fine.
    ledger.register_resource(
        resource_id="consistent", total_units=8, capacity={"gpu_count": 8, "ram_gb": 64},
        pool_id="default",
    )
    assert ledger.snapshot()[0]["capacity"]["gpu_count"] == 8


def test_mixed_direction_capacity_change_gets_neutral_event_kind(
    ledger: CapacityLedgerService,
):
    """GPU count growing while RAM shrinks has no single grew/shrank
    direction -- must not be mislabeled "released" (implying availability
    only increased) or "reserved"."""
    ledger.register_resource(
        resource_id="host-1", total_units=4, capacity={"gpu_count": 4, "ram_gb": 512},
        pool_id="default",
    )
    ledger.register_resource(
        resource_id="host-1", total_units=8, capacity={"gpu_count": 8, "ram_gb": 128},
        pool_id="default",
    )
    events, _ = ledger.events_after(0)
    kinds = [e["kind"] for e in events if e["resource_id"] == "host-1"]
    assert kinds == ["released", "capacity_changed"]


def test_pure_grow_and_pure_shrink_keep_their_kind(ledger: CapacityLedgerService):
    ledger.register_resource(
        resource_id="r", total_units=4, capacity={"gpu_count": 4, "ram_gb": 100},
        pool_id="default",
    )
    ledger.register_resource(
        resource_id="r", total_units=8, capacity={"gpu_count": 8, "ram_gb": 200},
        pool_id="default",
    )
    ledger.register_resource(
        resource_id="r", total_units=2, capacity={"gpu_count": 2, "ram_gb": 50},
        pool_id="default",
    )
    events, _ = ledger.events_after(0)
    kinds = [e["kind"] for e in events if e["resource_id"] == "r"]
    assert kinds == ["released", "released", "reserved"]


def test_disabling_alone_is_reserved_even_with_unchanged_capacity(
    ledger: CapacityLedgerService,
):
    ledger.register_resource(resource_id="r", total_units=4, enabled=True, pool_id="default")
    ledger.register_resource(resource_id="r", total_units=4, enabled=False, pool_id="default")
    events, _ = ledger.events_after(0)
    kinds = [e["kind"] for e in events if e["resource_id"] == "r"]
    assert kinds == ["released", "reserved"]


def test_scheduler_credit_back_covers_full_capacity_legacy_reservation():
    """Ledger-level regression test for the scheduler-level one in
    kit/fulfillment/tests/unit/test_scheduler.py: reserving *all* of a
    resource's capacity via a legacy gpu_count-only claim must still
    report a fully-populated dimensions map, since the scheduler's
    credit-back logic depends on it never being empty for a
    pre-migration-style reservation."""
    ledger = _make_ledger()
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    reserved = ledger.reserve(placement_key="placement-63", claim={"offering_mode": "vm", **{"gpu_count": 4}}, deal_ref={})
    reservation = ledger.get_reservation(reserved["capacity_reservation_id"])
    assert reservation["dimensions"] == {"gpu_count": 4}


# ---------------------------------------------------------------------------
# pool_id
# ---------------------------------------------------------------------------

def test_registered_resource_carries_the_real_pool_id():
    ledger = _make_ledger()
    _declare_pool(ledger, "pool-a", "vm")
    resource = ledger.register_resource(resource_id="r1", total_units=4, pool_id="pool-a")
    assert resource["pool_id"] == "pool-a"
    assert ledger.list_resources()[0]["pool_id"] == "pool-a"


def test_a_declaration_must_name_its_pool():
    """Registration replaces the whole declaration, so a pool left out would
    move the resource rather than leave it where it was."""
    ledger = _make_ledger()
    with pytest.raises(TypeError):
        ledger.register_resource(resource_id="r1", total_units=4)
    with pytest.raises(ValueError, match="pool_id"):
        ledger.register_resource(resource_id="r1", total_units=4, pool_id="")


def test_re_registering_updates_pool_id():
    ledger = _make_ledger()
    _declare_pool(ledger, "pool-a", "vm")
    _declare_pool(ledger, "pool-b", "vm")
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="pool-a")
    resource = ledger.register_resource(resource_id="r1", total_units=4, pool_id="pool-b")
    assert resource["pool_id"] == "pool-b"


def test_attribute_view_prefers_real_pool_id_over_attributes_json():
    """A row stored before registration refused declaration fields as
    attributes may carry both; the column must win. Registration can no
    longer write such a row, so the test stores it directly."""
    ledger = _make_ledger()
    _declare_pool(ledger, "pool-a", "vm")
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="pool-a")
    with ledger._session_factory() as db, db.begin():
        db.query(CapacityBucket).filter_by(backing_resource_id="r1").one().attributes = {
            "pool_id": "pool-stale-json-value"
        }
    match = ledger.probe(claim={"offering_mode": "vm", **{"pool_id": "pool-a", "gpu_count": 1}})
    assert match is not None
    assert ledger.probe(claim={"offering_mode": "vm", **{"pool_id": "pool-stale-json-value", "gpu_count": 1}}) is None


def _strip_stored_pool(ledger: CapacityLedgerService, resource_id: str) -> None:
    """Store a row with no pool, as no write can: every declaration names one."""
    with ledger._session_factory() as db:
        row = db.query(CapacityBucket).filter_by(backing_resource_id=resource_id).one()
        row.pool_id = None
        db.commit()


def test_a_row_with_no_stored_pool_is_not_admitted_against(caplog):
    """Neither as `default` nor as a pool named for the resource: a claim
    finds nothing, and the row is reported."""
    ledger = _make_ledger()
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    _strip_stored_pool(ledger, "r1")

    with caplog.at_level("WARNING", logger="market_site.ledger"):
        assert ledger.probe(claim={"offering_mode": "vm", "gpu_count": 1}) is None
        assert ledger.probe(
            claim={"offering_mode": "vm", "pool_id": "default", "gpu_count": 1}
        ) is None
        assert ledger.probe(
            claim={"offering_mode": "vm", "pool_id": "r1", "gpu_count": 1}
        ) is None
        assert ledger.reserve(
            placement_key="placement-64",
            claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={}
        ) is None
    # Every claim, pinned or not, is refused by the missing pool itself.
    assert caplog.text.count("'r1' records no pool and is not admitted against") == 4
    with ledger._session_factory() as db:
        assert db.query(CapacityReservation).count() == 0


def test_a_row_with_no_stored_pool_is_in_no_pool_for_reconciliation_and_reservations():
    """Re-declaring the row in `default` is a change, not a restatement, and a
    reservation backed by it resolves to no pool."""
    ledger = _make_ledger()
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    reserved = ledger.reserve(placement_key="placement-65", claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={})
    assert reserved is not None
    declaration = CapacityDeclaration(
        resource_id="r1",
        pool_id="default",
        resource_type="compute.gpu",
        capacity={"gpu_count": 4},
    )
    with ledger._session_factory() as db:
        assert ledger.declaration_change_in_session(db, declaration) == "unchanged"
    _strip_stored_pool(ledger, "r1")

    with ledger._session_factory() as db:
        assert ledger.declaration_change_in_session(db, declaration) == "updated"
        assert ledger.backing_pool_id_in_session(
            db, reserved["capacity_reservation_id"]
        ) is None


def test_a_row_with_no_stored_pool_is_in_neither_projection(caplog):
    ledger = _make_ledger()
    _declare_pool(ledger, "pool-a", "vm")
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    ledger.register_resource(resource_id="r2", total_units=4, pool_id="pool-a")
    _strip_stored_pool(ledger, "r1")
    projections = SiteProjectionService(ledger)

    with caplog.at_level("WARNING", logger="market_site.projections"):
        _, pools = projections.resource_pools()
        _, buckets = projections.capacity_buckets()

    assert [row["pool_id"] for row in pools] == ["pool-a"]
    assert [
        resource["physical_resource_id"] for resource in pools[0]["resources"]
    ] == ["r2"]
    assert [row["pool_id"] for row in buckets] == ["pool-a"]
    assert "'r1' records no pool and is not projected" in caplog.text
    # The administrative listing still shows the row, so it can be found and
    # declared again, and reports it in no pool.
    (stored,) = [row for row in ledger.list_resources() if row["resource_id"] == "r1"]
    assert stored["pool_id"] is None


def test_a_row_with_no_stored_pool_is_not_offered_and_no_pool_is_read_for_it(caplog):
    """The offered read, and the snapshot built from it, offer the row nowhere,
    as admission admits it nowhere, and ask the pool reader nothing for it."""
    ledger = _make_ledger()
    _declare_pool(ledger, "pool-a", "vm")
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    ledger.register_resource(resource_id="r2", total_units=4, pool_id="pool-a")
    _strip_stored_pool(ledger, "r1")
    _pools(ledger).reads.clear()

    with caplog.at_level("WARNING", logger="market_site.ledger"):
        offered = {row["resource_id"]: row for row in ledger.list_offered_resources()}

    assert offered["r1"]["enabled"] is False
    assert offered["r2"]["enabled"] is True
    assert [pool_id for _, pool_id in _pools(ledger).reads] == ["pool-a"]
    assert "'r1' records no pool and is not offered" in caplog.text
    assert [row["resource_id"] for row in ledger.snapshot()] == ["r2"]
    (stored,) = [row for row in ledger.list_resources() if row["resource_id"] == "r1"]
    assert stored["enabled"] is True


def test_a_row_with_no_stored_pool_is_neither_scheduled_nor_assigned(caplog):
    ledger = _make_ledger()
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    ledger.register_resource(resource_id="r2", total_units=4, pool_id="default")
    reserved = ledger.reserve(placement_key="placement-66", claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={})
    assert reserved is not None
    reservation_id = reserved["capacity_reservation_id"]
    held = ledger.get_reservation_backing_resource_id(reservation_id)
    other = "r2" if held == "r1" else "r1"
    _strip_stored_pool(ledger, other)

    with caplog.at_level("WARNING", logger="market_site.ledger"):
        with ledger._session_factory() as db:
            candidates = ledger.iter_scheduling_candidates_in_session(
                db,
                resource_kind="compute.gpu",
                exclude_reservation_id=reservation_id,
            )
        assert [view.resource_id for view in candidates] == [held]
        with pytest.raises(CapacityConflictError, match="records no pool"):
            ledger.assign_settlement_resource(
                capacity_reservation_id=reservation_id,
                settlement_resource_id=other,
            )
    assert f"{other!r} records no pool and is not a scheduling candidate" in caplog.text
    assert f"{other!r} records no pool and is not assigned for settlement" in caplog.text
    assert ledger.get_reservation_backing_resource_id(reservation_id) == held
    assert ledger.get_reservation(reservation_id)["settlement_resource_id"] is None


# ----------------------------------------------------------------------
# resize_reservation
# ----------------------------------------------------------------------

def test_resize_reservation_supersedes_with_a_new_id():
    ledger = _make_ledger()
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    old = ledger.reserve(placement_key="placement-67", claim={"offering_mode": "vm", **{"gpu_count": 2}}, deal_ref={"market": "vms"})
    assert old is not None
    old_id = old["capacity_reservation_id"]

    resized = ledger.resize_reservation(old_capacity_reservation_id=old_id, new_claim={"offering_mode": "vm", **{"gpu_count": 3}}, deal_ref={"market": "vms"},)
    assert resized is not None
    assert resized["capacity_reservation_id"] != old_id
    assert resized["superseded_capacity_reservation_id"] == old_id

    old_after = ledger.get_reservation(old_id)
    assert old_after["state"] == "released"
    assert old_after["failure_reason"] == "superseded"


def test_resize_reservation_sees_capacity_the_old_hold_was_consuming():
    """The new shape's availability is evaluated as if the old hold had
    already cleared: a single 4-unit resource can resize a 4-unit
    reservation up to a claim that still only needs 4 units total, even
    though the old hold is nominally still "using" all 4 until this call."""
    ledger = _make_ledger()
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    old = ledger.reserve(placement_key="placement-68", claim={"offering_mode": "vm", **{"gpu_count": 4}}, deal_ref={"market": "vms"})
    assert old is not None
    resized = ledger.resize_reservation(old_capacity_reservation_id=old["capacity_reservation_id"], new_claim={"offering_mode": "vm", **{"gpu_count": 4}}, deal_ref={"market": "vms"},)
    assert resized is not None
    assert resized["settlement_resource_id"] is None  # not yet scheduled
    assert ledger.get_reservation(resized["capacity_reservation_id"])["units"] == 4


def test_resize_reservation_rolls_back_fully_when_new_shape_is_unavailable():
    """If the new shape has no eligible candidate, the whole transaction
    rolls back: the old reservation is left exactly as it was, still held,
    never actually released -- not two independently-reversible steps."""
    ledger = _make_ledger()
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    old = ledger.reserve(placement_key="placement-69", claim={"offering_mode": "vm", **{"gpu_count": 4}}, deal_ref={"market": "vms"})
    assert old is not None
    old_id = old["capacity_reservation_id"]

    resized = ledger.resize_reservation(old_capacity_reservation_id=old_id, new_claim={"offering_mode": "vm", **{"gpu_count": 5}}, # exceeds the only resource's total capacity
    deal_ref={"market": "vms"},)
    assert resized is None

    old_after = ledger.get_reservation(old_id)
    assert old_after["state"] == "reserved"
    assert old_after["failure_reason"] is None


def test_resize_reservation_of_unknown_or_unheld_reservation_is_a_no_op():
    ledger = _make_ledger()
    assert ledger.resize_reservation(old_capacity_reservation_id="missing", new_claim={"offering_mode": "vm", **{"gpu_count": 1}}, ) is None


# ----------------------------------------------------------------------
# The release guard: every capacity reclaim asks the composition first
# ----------------------------------------------------------------------


class _Guard:
    """Permits or refuses, recording each reservation it is asked about."""

    def __init__(self, permit: bool = True) -> None:
        self.permit = permit
        self.asked: list[str] = []

    def __call__(self, db, capacity_reservation_id: str) -> bool:
        self.asked.append(capacity_reservation_id)
        return self.permit


def _guarded(permit: bool = True) -> tuple[CapacityLedgerService, _Guard]:
    guard = _Guard(permit)
    ledger = _make_ledger(release_guard=guard)
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    return ledger, guard


def test_a_release_the_guard_permits_frees_the_capacity_and_a_retry_still_asks():
    ledger, guard = _guarded()
    reservation_id = ledger.reserve(
        placement_key="placement-70",
        claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={"market": "vms"}
    )["capacity_reservation_id"]

    assert ledger.release(capacity_reservation_id=reservation_id)["state"] == "released"
    # An idempotent retry frees nothing more, but still offers the guard the
    # reservation so it can abandon an assignment an earlier release stranded.
    assert ledger.release(capacity_reservation_id=reservation_id)["state"] == "released"
    assert guard.asked == [reservation_id, reservation_id]


def test_a_release_the_guard_refuses_changes_nothing():
    ledger, guard = _guarded(permit=False)
    reservation_id = ledger.reserve(
        placement_key="placement-71",
        claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={"market": "vms"}
    )["capacity_reservation_id"]
    ledger.commit(capacity_reservation_id=reservation_id, lease_end_utc="2099-01-01 00:00")
    events_before, _ = ledger.events_after(0)

    assert ledger.release(capacity_reservation_id=reservation_id) is None

    assert ledger.get_reservation(reservation_id)["state"] == "leased"
    assert ledger.snapshot()[0]["available_units"] == 3
    assert ledger.events_after(0)[0] == events_before


def test_a_forced_release_is_the_operator_s_override_and_is_not_guarded():
    ledger, guard = _guarded(permit=False)
    reservation_id = ledger.reserve(
        placement_key="placement-72",
        claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={"market": "vms"}
    )["capacity_reservation_id"]

    forced = ledger.release(capacity_reservation_id=reservation_id, forced=True)

    assert forced["state"] == "force_released"
    assert guard.asked == []


def test_an_expired_hold_the_guard_refuses_waits_for_a_later_sweep():
    ledger, guard = _guarded(permit=False)
    reservation_id = ledger.reserve(
        placement_key="placement-73",
        claim={"offering_mode": "vm", "gpu_count": 1},
        deal_ref={"market": "vms"},
        ttl_seconds=-1,
    )["capacity_reservation_id"]

    ledger.expire_due_holds()
    assert ledger.get_reservation(reservation_id)["state"] == "reserved"

    guard.permit = True
    ledger.expire_due_holds()
    assert ledger.get_reservation(reservation_id)["state"] == "released"
    assert guard.asked == [reservation_id, reservation_id]


def test_a_resize_asks_the_guard_for_the_old_reservation_and_a_refusal_keeps_it():
    ledger, guard = _guarded()
    old_id = ledger.reserve(
        placement_key="placement-74",
        claim={"offering_mode": "vm", "gpu_count": 2}, deal_ref={"market": "vms"}
    )["capacity_reservation_id"]

    assert ledger.resize_reservation(
        old_capacity_reservation_id=old_id,
        new_claim={"offering_mode": "vm", "gpu_count": 3},
        deal_ref={"market": "vms"},
    ) is not None
    assert guard.asked == [old_id]

    refused_ledger, refusing = _guarded(permit=False)
    kept_id = refused_ledger.reserve(
        placement_key="placement-75",
        claim={"offering_mode": "vm", "gpu_count": 2}, deal_ref={"market": "vms"}
    )["capacity_reservation_id"]
    assert refused_ledger.resize_reservation(
        old_capacity_reservation_id=kept_id,
        new_claim={"offering_mode": "vm", "gpu_count": 3},
        deal_ref={"market": "vms"},
    ) is None
    assert refused_ledger.get_reservation(kept_id)["state"] == "reserved"


def test_a_resize_rolled_back_for_want_of_capacity_releases_nothing():
    """A guard that wrote while permitting has its write rolled back with the
    resize: the old reservation stays held."""
    ledger, guard = _guarded()
    old_id = ledger.reserve(
        placement_key="placement-76",
        claim={"offering_mode": "vm", "gpu_count": 4}, deal_ref={"market": "vms"}
    )["capacity_reservation_id"]

    assert ledger.resize_reservation(
        old_capacity_reservation_id=old_id,
        new_claim={"offering_mode": "vm", "gpu_count": 5},
        deal_ref={"market": "vms"},
    ) is None
    assert ledger.get_reservation(old_id)["state"] == "reserved"


def test_with_no_guard_every_reclaim_is_permitted():
    """A composition supplying no guard, as the API-credit service does, frees
    capacity as it always has."""
    ledger = _make_ledger()
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    reservation_id = ledger.reserve(
        placement_key="placement-77",
        claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={"market": "vms"}
    )["capacity_reservation_id"]
    ledger.commit(capacity_reservation_id=reservation_id, lease_end_utc="2099-01-01 00:00")

    assert ledger.release(capacity_reservation_id=reservation_id)["state"] == "released"


# ---------------------------------------------------------------------------
# The create handle: written once, inside the caller's transaction
#
# Fulfillment records it from inside a transaction that has already written,
# so on SQLite it holds the single writer slot; a ledger call opening its own
# session would wait out the busy timeout. The write takes the caller's session.
# ---------------------------------------------------------------------------


def _held(ledger: CapacityLedgerService) -> str:
    ledger.register_resource(resource_id="lease-r1", total_units=4, pool_id="default")
    reservation = ledger.reserve(
        placement_key="placement-78",
        claim={"offering_mode": "vm", "gpu_count": 1},
        deal_ref={"market": "vms"},
    )
    assert reservation is not None
    return reservation["capacity_reservation_id"]


def test_a_create_handle_is_recorded_once_and_never_replaced():
    ledger = _make_ledger()
    capacity_reservation_id = _held(ledger)

    with ledger._session_factory() as db:
        ledger.record_create_handle_in_session(db, capacity_reservation_id, "job-7")
        ledger.record_create_handle_in_session(db, capacity_reservation_id, "job-8")
        db.commit()

    assert ledger.get_reservation(capacity_reservation_id)["create_job_id"] == "job-7"


def test_the_create_handle_write_leaves_the_commit_to_the_caller():
    ledger = _make_ledger()
    capacity_reservation_id = _held(ledger)

    with ledger._session_factory() as db:
        ledger.record_create_handle_in_session(db, capacity_reservation_id, "job-7")
        db.rollback()

    assert ledger.get_reservation(capacity_reservation_id)["create_job_id"] is None


def test_no_create_handle_is_recorded_on_a_terminal_reservation():
    ledger = _make_ledger()
    capacity_reservation_id = _held(ledger)
    ledger.release(capacity_reservation_id=capacity_reservation_id)

    with ledger._session_factory() as db:
        assert ledger.record_create_handle_in_session(
            db, capacity_reservation_id, "job-7"
        ) is None


# ----------------------------------------------------------------------
# A capacity declaration names no mandatory dimension
# ----------------------------------------------------------------------

def _neutral_ledger() -> CapacityLedgerService:
    """A ledger composed with the kit's own defaults, as a non-VM domain is."""
    return _make_ledger(unit_claim_keys=("units",), mirror_dimension="units")


def test_a_declaration_naming_no_compute_dimension_is_stored_as_declared():
    ledger = _neutral_ledger()

    resource = ledger.register_resource(
        resource_id="quota", pool_id="default", capacity={"tokens": 1000},
    )

    assert resource["capacity"] == {"tokens": 1000}
    assert "gpu_count" not in resource["capacity"]
    # No mirror dimension named, so no scalar total: absent, not zero.
    assert resource["value"] is None
    assert resource["available_units"] is None


def test_the_legacy_scalar_maps_to_the_composition_mirror_dimension():
    neutral = _neutral_ledger()
    vm = _make_ledger()

    assert neutral.register_resource(
        resource_id="q", pool_id="default", total_units=5,
    )["capacity"] == {"units": 5}
    assert vm.register_resource(
        resource_id="h", pool_id="default", total_units=5,
    )["capacity"] == {"gpu_count": 5}


def test_a_legacy_claim_requests_the_composition_mirror_dimension():
    vm = _make_ledger()
    vm.register_resource(
        resource_id="h", pool_id="default", capacity={"gpu_count": 4, "ram_gb": 64},
    )

    reserved = vm.reserve(placement_key="placement-79", claim={"offering_mode": "vm", "gpu_count": 2}, deal_ref={})

    assert reserved["dimensions"] == {"gpu_count": 2}
    assert reserved["allocated_gpu_count"] == 2


def test_admission_matches_the_unit_total_only_under_the_composition_mirror():
    """A claim attribute naming another domain's dimension is a requirement no
    resource declares. Under the kit defaults ``gpu_count`` is such a name, so
    a claim requiring it must not match a resource merely because its unit
    total happens to be equal; the VM composition's scheduling view carries
    the total under ``gpu_count`` and the neutral one does not."""
    neutral = _neutral_ledger()
    neutral.register_resource(resource_id="q", pool_id="default", capacity={"units": 3})

    assert neutral.reserve(
        placement_key="placement-80",
        claim={"offering_mode": "vm", "units": 1, "gpu_count": 3}, deal_ref={}
    ) is None

    vm = _make_ledger()
    vm.register_resource(resource_id="h", pool_id="default", total_units=3)
    with neutral._session_factory() as db:
        (neutral_view,) = neutral.iter_scheduling_candidates_in_session(
            db, resource_kind="compute.gpu", exclude_reservation_id=""
        )
    with vm._session_factory() as db:
        (vm_view,) = vm.iter_scheduling_candidates_in_session(
            db, resource_kind="compute.gpu", exclude_reservation_id=""
        )
    assert "gpu_count" not in neutral_view.attributes
    assert neutral_view.attributes["units"] == 3
    assert vm_view.attributes["gpu_count"] == 3

def test_an_explicit_declaration_gets_no_mirror_dimension_added():
    vm = _make_ledger()

    resource = vm.register_resource(
        resource_id="h", pool_id="default", capacity={"ram_gb": 64},
    )

    assert resource["capacity"] == {"ram_gb": 64}


@pytest.mark.parametrize(
    "key", ["resource_id", "pool_id", "host_id", "resource_type", "resource_subtype"]
)
def test_an_attribute_naming_a_declaration_field_is_refused(key: str):
    ledger = _make_ledger()

    with pytest.raises(ValueError, match=key):
        ledger.register_resource(
            resource_id="r1", pool_id="default", total_units=1,
            attributes={key: "restated", "gpu_model": "H200"},
        )

    assert ledger.snapshot() == []

def test_a_declaration_naming_no_dimension_is_refused():
    with pytest.raises(ValueError, match="at least one dimension"):
        _neutral_ledger().register_resource(resource_id="empty", pool_id="default")


# ----------------------------------------------------------------------
# A capacity resource does not move pools under live obligations
# ----------------------------------------------------------------------

def test_a_held_resource_cannot_change_pool_until_it_is_drained():
    """One test covers both halves, so a refusal cannot be mistaken for a
    resource that could never move."""
    ledger = _make_ledger()
    _declare_pool(ledger, "pool-b", "vm")
    ledger.register_resource(resource_id="r1", pool_id="default", total_units=4)
    reserved = ledger.reserve(placement_key="placement-81", claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={})

    with pytest.raises(CapacityConflictError, match="cannot move"):
        ledger.register_resource(resource_id="r1", pool_id="pool-b", total_units=4)
    # Refused outright: nothing moved.
    assert ledger.snapshot()[0]["pool_id"] == "default"

    ledger.release(capacity_reservation_id=reserved["capacity_reservation_id"])
    moved = ledger.register_resource(resource_id="r1", pool_id="pool-b", total_units=4)
    assert moved["pool_id"] == "pool-b"


def test_restating_the_same_pool_is_not_a_move():
    ledger = _make_ledger()
    ledger.register_resource(resource_id="r1", pool_id="default", total_units=4)
    ledger.reserve(placement_key="placement-82", claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={})

    updated = ledger.register_resource(
        resource_id="r1", pool_id="default", total_units=6,
    )

    assert updated["capacity"] == {"gpu_count": 6}


def test_naming_any_pool_for_a_row_with_no_stored_pool_is_a_move():
    """A row recording no pool is in none, `default` included, so declaring it
    into `default` is a move, refused while a reservation holds it."""
    ledger = _make_ledger()
    ledger.register_resource(resource_id="r1", pool_id="default", total_units=4)
    reserved = ledger.reserve(placement_key="placement-83", claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={})
    assert reserved is not None
    _strip_stored_pool(ledger, "r1")

    with pytest.raises(CapacityConflictError, match="from no recorded pool to 'default'"):
        ledger.register_resource(resource_id="r1", pool_id="default", total_units=4)
    (stored,) = ledger.list_resources()
    assert stored["pool_id"] is None

    ledger.release(capacity_reservation_id=reserved["capacity_reservation_id"])
    declared = ledger.register_resource(resource_id="r1", pool_id="default", total_units=4)
    assert declared["pool_id"] == "default"


# ----------------------------------------------------------------------
# Administration is serialized through its caller's commit
# ----------------------------------------------------------------------

def test_an_in_session_mutator_outside_the_serialized_region_is_refused():
    """A caller writing into its own transaction must hold the ledger's lock
    around it; otherwise the mutator refuses before writing anything."""
    ledger = _make_ledger()

    with ledger._session_factory() as db:
        with pytest.raises(RuntimeError, match="serialized"):
            ledger.register_resource_in_session(
                db, resource_id="r1", pool_id="default", total_units=1
            )

    assert ledger.snapshot() == []


def _pause_after_the_obligation_check(ledger, monkeypatch):
    """Make a pool move stop just after it has checked live obligations,
    until released. Returns (checked, release) events."""
    checked, release = threading.Event(), threading.Event()
    refuse = ledger._refuse_reassignment_under_obligation

    def refuse_then_wait(db, bucket, new_pool_id):
        refuse(db, bucket, new_pool_id)
        checked.set()
        assert release.wait(timeout=10), "test never released the pool move"

    monkeypatch.setattr(ledger, "_refuse_reassignment_under_obligation", refuse_then_wait)
    return checked, release


class _ReportingLock:
    """The ledger's lock, reporting through ``reached`` when the thread named
    ``reporter`` tries to take it: the moment that thread is serialized, which
    a test can wait on instead of a duration."""

    def __init__(self, lock, reporter: str, reached: threading.Event) -> None:
        self._inner, self._reporter, self._reached = lock, reporter, reached

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        if threading.current_thread().name == self._reporter:
            self._reached.set()
        return self._inner.acquire(blocking, timeout)

    def release(self) -> None:
        self._inner.release()

    def __enter__(self) -> bool:
        return self.acquire()

    def __exit__(self, *_exc) -> None:
        self.release()


def _move_in_one_transaction(ledger, resource_id: str, pool_id: str) -> None:
    """A caller composing a pool move into its own transaction, as the
    document importer does: serialized through its commit."""
    with ledger.serialized(), ledger._session_factory() as db:
        ledger.register_resource_in_session(
            db, resource_id=resource_id, pool_id=pool_id, total_units=4
        )
        db.commit()


def test_the_lock_is_held_from_the_obligation_check_through_the_commit(monkeypatch):
    """Deterministic: while a pool move is paused between checking live
    obligations and committing, no other thread can take the ledger's lock,
    so no admission can run in that window."""
    ledger = _make_ledger()
    _declare_pool(ledger, "pool-b", "vm")
    ledger.register_resource(resource_id="r1", pool_id="default", total_units=4)
    checked, release = _pause_after_the_obligation_check(ledger, monkeypatch)
    mover = threading.Thread(target=_move_in_one_transaction, args=(ledger, "r1", "pool-b"))

    mover.start()
    assert checked.wait(timeout=10), "the pool move never reached its check"
    try:
        acquired = ledger._lock.acquire(blocking=False)
        if acquired:
            ledger._lock.release()
        assert not acquired, "another thread could enter the ledger mid-move"
    finally:
        release.set()
        mover.join(timeout=10)

    assert ledger.snapshot()[0]["pool_id"] == "pool-b"


def test_a_reservation_racing_a_pool_move_never_survives_against_the_moved_resource(
    tmp_path, monkeypatch
):
    """Independent sessions on a file-backed database. The move is paused
    after its obligation check while a reserve for the same resource starts.
    Whatever the order, no committed state has a live reservation on a
    resource that now sits in a pool unable to deliver it."""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'ledger.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
    pools = PoolFactsDouble()
    pools.declare(DEFAULT_POOL_ID, ("vm",))
    pools.declare("pool-b", ())
    ledger = CapacityLedgerService(
        session_factory, pool_facts=pools, unit_claim_keys=("units", "gpu_count"),
        mirror_dimension="gpu_count",
    )
    ledger.register_resource(resource_id="r1", pool_id="default", total_units=4)
    checked, release = _pause_after_the_obligation_check(ledger, monkeypatch)
    outcomes: dict[str, object] = {}
    # Set when the reserve reaches the ledger's lock or finishes, whichever
    # comes first.
    reached = threading.Event()
    monkeypatch.setattr(ledger, "_lock", _ReportingLock(ledger._lock, "reserver", reached))

    def reserve():
        try:
            outcomes["reserve"] = ledger.reserve(
                placement_key="placement-84",
                claim={"offering_mode": "vm", "gpu_count": 1, "resource_id": "r1"},
                deal_ref={},
            )
        except Exception as exc:  # the refusal is an acceptable outcome
            outcomes["reserve"] = exc
        finally:
            reached.set()

    mover = threading.Thread(target=_move_in_one_transaction, args=(ledger, "r1", "pool-b"))
    reserver = threading.Thread(target=reserve, name="reserver")
    mover.start()
    assert checked.wait(timeout=10)
    reserver.start()
    # Resume the move only once the reserve has run as far as it can inside
    # the pause. Serialized, it is blocked on the lock the move holds;
    # unserialized, it has finished and committed against the old pool before
    # the move writes, the counterfactual the assertion below would catch.
    assert reached.wait(timeout=10), "the reserve never ran"
    release.set()
    mover.join(timeout=10)
    reserver.join(timeout=10)

    (resource,) = ledger.snapshot()
    live = [
        row for row in ledger.list_reservations()
        if row["state"] in HELD_RESERVATION_STATES
    ]
    assert resource["pool_id"] == "pool-b"
    assert live == [], f"a reservation survived the move: {outcomes['reserve']!r}"



def test_a_declaration_naming_an_unknown_pool_is_refused():
    ledger = _make_ledger()

    with pytest.raises(UnknownPoolError, match="no-such-pool"):
        ledger.register_resource(resource_id="r1", pool_id="no-such-pool", total_units=1)

    assert ledger.snapshot() == []
    assert [pool_id for _, pool_id in _pools(ledger).reads] == ["no-such-pool"]


def test_moving_a_declaration_into_a_pool_the_reader_does_not_find_changes_nothing():
    ledger = _make_ledger()
    ledger.register_resource(resource_id="r1", pool_id="default", total_units=4)
    before = ledger.list_resources()
    version = ledger.events_after(0)[1]

    with pytest.raises(UnknownPoolError, match="no-such-pool"):
        ledger.register_resource(resource_id="r1", pool_id="no-such-pool", total_units=8)

    assert ledger.list_resources() == before
    assert ledger.events_after(0)[1] == version


def test_a_settlement_assignment_outside_the_serialized_region_is_refused():
    """Assignment creates the live obligation a pool move checks for, so it
    writes only under the lock that serializes it with that check."""
    ledger = _make_ledger()
    ledger.register_resource(resource_id="r1", pool_id="default", total_units=4)
    reserved = ledger.reserve(placement_key="placement-85", claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={})

    with ledger._session_factory() as db:
        with pytest.raises(RuntimeError, match="serialized"):
            ledger.assign_settlement_resource_in_session(
                db,
                capacity_reservation_id=reserved["capacity_reservation_id"],
                settlement_resource_id="r1",
            )

    assert ledger.get_reservation(reserved["capacity_reservation_id"])["settlement_resource_id"] is None


# ----------------------------------------------------------------------
# The lease lifecycle's writes are conditional transitions: a write resting on
# a stale read is refused once an operator or a completed release has acted.
# ----------------------------------------------------------------------


def test_a_stale_begin_cannot_take_back_a_lease_an_operator_took_over(
    seeded: CapacityLedgerService,
):
    reservation_id = _committed(seeded, "0xstale-begin")
    seeded.record_unmanaged(reservation_id, reason="oversight_released", message="manual")

    assert seeded.begin_releasing(reservation_id, release_job_id="f-1") is None
    assert seeded.get_reservation(reservation_id)["state"] == "unmanaged"


def test_a_stale_failure_cannot_undo_a_force_release(seeded: CapacityLedgerService):
    reservation_id = _committed(seeded, "0xstale-failure")
    seeded.begin_releasing(reservation_id, release_job_id="f-1")
    seeded.release(capacity_reservation_id=reservation_id, forced=True)
    capacity_after_force_release = seeded.snapshot()

    refused = seeded.record_release_failed(
        reservation_id, reason="teardown_failed", release_job_id="f-1"
    )

    assert refused is None
    assert seeded.get_reservation(reservation_id)["state"] == "force_released"
    assert seeded.snapshot() == capacity_after_force_release


def test_only_a_force_release_frees_a_lease_an_operator_took_over(
    seeded: CapacityLedgerService,
):
    reservation_id = _committed(seeded, "0xstale-release")
    seeded.record_unmanaged(reservation_id, reason="oversight_released")

    assert seeded.release(capacity_reservation_id=reservation_id) is None
    assert seeded.get_reservation(reservation_id)["state"] == "unmanaged"
    forced = seeded.release(capacity_reservation_id=reservation_id, forced=True)
    assert forced["state"] == "force_released"


def test_begin_releasing_is_idempotent_under_its_handle_and_refused_under_another(
    seeded: CapacityLedgerService,
):
    reservation_id = _committed(seeded, "0xhandle")
    first = seeded.begin_releasing(reservation_id, release_job_id="f-1")

    again = seeded.begin_releasing(reservation_id, release_job_id="f-1")
    other = seeded.begin_releasing(reservation_id, release_job_id="f-2")

    assert again["release_requested_at"] == first["release_requested_at"]
    assert other is None
    assert seeded.get_reservation(reservation_id)["release_job_id"] == "f-1"


def test_a_failure_lands_only_on_the_release_attempt_it_was_observed_for(
    seeded: CapacityLedgerService,
):
    reservation_id = _committed(seeded, "0xattempt")
    seeded.begin_releasing(reservation_id, release_job_id="f-1")

    assert (
        seeded.record_release_failed(reservation_id, reason="teardown_failed", release_job_id="f-2")
        is None
    )
    failed = seeded.record_release_failed(
        reservation_id, reason="teardown_failed", release_job_id="f-1"
    )
    assert failed["state"] == "release_failed"


@pytest.mark.parametrize("state", ["releasing", "released"])
def test_oversight_is_refused_once_the_lease_is_not_leased(
    seeded: CapacityLedgerService, state: str
):
    reservation_id = _committed(seeded, f"0xoversight-{state}")
    seeded.begin_releasing(reservation_id, release_job_id="f-1")
    if state == "released":
        seeded.release(capacity_reservation_id=reservation_id)

    assert seeded.record_unmanaged(reservation_id, reason="oversight_released") is None
    assert seeded.get_reservation(reservation_id)["state"] == state


# ----------------------------------------------------------------------
# Release effects: what a deployment returns exactly when capacity is
# ----------------------------------------------------------------------


class _Effect:
    def __init__(self, *, fails: bool = False) -> None:
        self.fails = fails
        self.ran: list[tuple[str, str]] = []

    def __call__(self, db, capacity_reservation_id: str, state: str) -> None:
        if self.fails:
            raise RuntimeError("release effect failed")
        self.ran.append((capacity_reservation_id, state))


def _with_effect(*, permit: bool = True, fails: bool = False):
    effect = _Effect(fails=fails)
    ledger = _make_ledger(release_guard=_Guard(permit), release_effect=effect)
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    reservation_id = ledger.reserve(
        placement_key="placement-86",
        claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={"market": "vms"}
    )["capacity_reservation_id"]
    return ledger, effect, reservation_id


def test_a_guarded_release_runs_the_effect_once_and_a_retry_does_not():
    ledger, effect, reservation_id = _with_effect()

    ledger.release(capacity_reservation_id=reservation_id)
    ledger.release(capacity_reservation_id=reservation_id)

    assert effect.ran == [(reservation_id, "released")]


def test_a_refused_release_runs_no_effect():
    ledger, effect, reservation_id = _with_effect(permit=False)

    assert ledger.release(capacity_reservation_id=reservation_id) is None
    assert effect.ran == []


def test_a_forced_release_runs_the_effect_though_the_guard_would_refuse():
    """The operator's override returns what the reservation held along with
    its capacity: the only way a refused reservation's effects ever run."""
    ledger, effect, reservation_id = _with_effect(permit=False)

    ledger.release(capacity_reservation_id=reservation_id, forced=True)

    assert effect.ran == [(reservation_id, "force_released")]


def test_a_failing_effect_aborts_the_release():
    ledger, effect, reservation_id = _with_effect(fails=True)

    with pytest.raises(RuntimeError, match="release effect failed"):
        ledger.release(capacity_reservation_id=reservation_id)

    assert ledger.get_reservation(reservation_id)["state"] == "reserved"
    assert ledger.snapshot()[0]["available_units"] == 3


def test_a_lapsed_hold_runs_the_effect():
    effect = _Effect()
    ledger = _make_ledger(release_effect=effect)
    ledger.register_resource(resource_id="r1", total_units=4, pool_id="default")
    reservation_id = ledger.reserve(
        placement_key="placement-87",
        claim={"offering_mode": "vm", "gpu_count": 1},
        deal_ref={"market": "vms"},
        ttl_seconds=60,
    )["capacity_reservation_id"]

    with ledger._session_factory() as db:
        row = db.get(CapacityReservation, reservation_id)
        row.hold_expires_at = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        db.commit()

    # The next admission sweeps lapsed holds before it reserves.
    ledger.reserve(placement_key="placement-88", claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={"market": "vms"})

    assert effect.ran == [(reservation_id, "released")]


def test_a_resize_runs_the_effect_for_the_superseded_reservation():
    ledger, effect, reservation_id = _with_effect()

    replacement = ledger.resize_reservation(
        old_capacity_reservation_id=reservation_id,
        new_claim={"offering_mode": "vm", "gpu_count": 2},
        deal_ref={"market": "vms"},
    )

    assert replacement is not None
    assert effect.ran == [(reservation_id, "released")]


# ----------------------------------------------------------------------
# The activation deadline a first commit records, on the site's own clock.
# ----------------------------------------------------------------------


def _at(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, timezone.utc)


def _deadline_pool(ledger: CapacityLedgerService, seconds: int | None) -> None:
    _pools(ledger).change(DEFAULT_POOL_ID, delivery_deadline_seconds=seconds)


def _hold(ledger: CapacityLedgerService, key: str) -> str:
    return ledger.reserve(
        placement_key=key, claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={}
    )["capacity_reservation_id"]


def _commit_lease(
    ledger: CapacityLedgerService,
    reservation_id: str,
    *,
    start: datetime | None,
    accepted: int | None,
    end: datetime | None = None,
    open_ended: bool = False,
) -> dict:
    return ledger.commit(
        capacity_reservation_id=reservation_id,
        lease_start_utc=start.isoformat() if start is not None else None,
        lease_end_utc=None if open_ended else (end or _at(INSTANT_END)).isoformat(),
        delivery_deadline_seconds=accepted,
    )


#: A lease end far past every deadline these tests record.
INSTANT_END = 1794821400 + 30 * 86400


def _recorded(committed: dict) -> datetime | None:
    value = committed["activation_deadline_utc"]
    return datetime.fromisoformat(value) if value is not None else None


def test_a_commit_carries_the_deals_accepted_deadline(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, 1800)
    reservation_id = _hold(seeded, "deadline-accepted")

    committed = _commit_lease(seeded, reservation_id, start=_at(source.now()), accepted=1800)

    assert _recorded(committed) == _at(source.now() + 1800)
    assert seeded.get_reservation(reservation_id)["activation_deadline_utc"] == (
        committed["activation_deadline_utc"]
    )


def test_a_lease_starting_after_the_commit_is_due_from_its_start(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, 1800)
    start = _at(source.now() + 7200)

    committed = _commit_lease(
        seeded, _hold(seeded, "deadline-future"), start=start, accepted=1800
    )

    assert _recorded(committed) == start + timedelta(seconds=1800)
    assert committed["lease_start_utc"] == start.isoformat()
    assert committed["lease_end_utc"] == _at(INSTANT_END).isoformat()


def test_a_late_settlement_runs_from_the_commit_not_the_passed_start(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, 1800)

    committed = _commit_lease(
        seeded, _hold(seeded, "deadline-late"), start=_at(source.now() - 3600), accepted=1800
    )

    assert _recorded(committed) == _at(source.now() + 1800)


def test_a_lease_with_no_negotiated_start_runs_from_the_commit(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, 1800)

    committed = _commit_lease(seeded, _hold(seeded, "deadline-now"), start=None, accepted=600)

    assert _recorded(committed) == _at(source.now() + 600)


def test_a_commit_carrying_no_deadline_takes_the_pools(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, 1800)

    committed = _commit_lease(
        seeded, _hold(seeded, "deadline-pool"), start=_at(source.now()), accepted=None
    )

    assert _recorded(committed) == _at(source.now() + 1800)


def test_a_commit_carrying_a_deadline_to_a_pool_resolving_none_records_it(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, None)

    committed = _commit_lease(
        seeded, _hold(seeded, "deadline-unbounded"), start=_at(source.now()), accepted=1200
    )

    assert _recorded(committed) == _at(source.now() + 1200)


def test_a_commit_carrying_no_deadline_to_a_pool_resolving_none_records_none(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, None)

    committed = _commit_lease(
        seeded, _hold(seeded, "deadline-none"), start=_at(source.now()), accepted=None
    )

    assert committed["state"] == "leased"
    assert committed["activation_deadline_utc"] is None


@pytest.mark.parametrize("accepted", [1800, None])
def test_a_quota_commit_naming_no_lease_end_records_no_deadline(
    seeded: CapacityLedgerService, source: InjectedTime, accepted: int | None
):
    _deadline_pool(seeded, 1800)

    committed = _commit_lease(
        seeded, _hold(seeded, "deadline-quota"), start=None, accepted=accepted, open_ended=True
    )

    assert (committed["state"], committed["lease_end_utc"]) == ("leased", None)
    assert committed["activation_deadline_utc"] is None


def test_a_pool_lengthened_after_acceptance_records_the_accepted_deadline(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, 3600)

    committed = _commit_lease(
        seeded, _hold(seeded, "deadline-lengthened"), start=_at(source.now()), accepted=1800
    )

    assert _recorded(committed) == _at(source.now() + 1800)


def test_a_pool_shortened_below_the_accepted_deadline_refuses_the_commit(
    seeded: CapacityLedgerService, source: InjectedTime
):
    reservation_id = _hold(seeded, "deadline-shortened")
    _deadline_pool(seeded, 900)
    _, version = seeded.events_after(0)

    with pytest.raises(CapacityConflictError, match="exceeds the 900s its pool resolves"):
        _commit_lease(seeded, reservation_id, start=_at(source.now()), accepted=1800)

    held = seeded.get_reservation(reservation_id)
    assert (held["state"], held["activation_deadline_utc"]) == ("reserved", None)
    assert held["lease_end_utc"] is None
    assert seeded.events_after(version)[0] == []


def test_a_repeated_commit_returns_the_recorded_deadline_judged_against_nothing(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, 1800)
    reservation_id = _hold(seeded, "deadline-repeat")
    first = _commit_lease(seeded, reservation_id, start=_at(source.now()), accepted=1800)
    _deadline_pool(seeded, 600)
    _pools(seeded).reads.clear()
    source.set(source.now() + 120)

    repeated = _commit_lease(seeded, reservation_id, start=_at(source.now()), accepted=1200)

    assert repeated == first
    assert _pools(seeded).reads == []


def test_activation_and_truncation_leave_the_recorded_deadline(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, 1800)
    reservation_id = _hold(seeded, "deadline-moves-not")
    recorded = _commit_lease(
        seeded, reservation_id, start=_at(source.now()), accepted=1800
    )["activation_deadline_utc"]

    seeded.truncate_lease(
        capacity_reservation_id=reservation_id,
        lease_end_utc=_at(source.now() + 86400).isoformat(),
    )
    source.set(source.now() + 60)
    activated = seeded.activate_lease(reservation_id)

    assert activated["activation_deadline_utc"] == recorded


def test_a_rebinding_to_a_bucket_in_another_pool_leaves_the_recorded_deadline(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, 1800)
    reservation_id = _hold(seeded, "deadline-rebound")
    recorded = _commit_lease(
        seeded, reservation_id, start=_at(source.now()), accepted=1800
    )["activation_deadline_utc"]
    _pools(seeded).declare("pool-b", ("vm",), delivery_deadline_seconds=300)
    seeded.register_resource(
        host_id="kvm2", resource_id="compute-kvm2-001", total_units=8,
        resource_subtype="h200", attributes={"gpu_model": "H200"}, pool_id="pool-b",
    )

    rebound = seeded.assign_settlement_resource(
        capacity_reservation_id=reservation_id, settlement_resource_id="compute-kvm2-001"
    )

    assert rebound["settlement_resource_id"] == "compute-kvm2-001"
    assert seeded.get_reservation(reservation_id)["activation_deadline_utc"] == recorded


class _WriterSlotRecordingPools(PoolFactsDouble):
    """Records, with each read, whether another writer could begin on the
    database file then: it cannot while the reading session holds SQLite's
    writer slot, which the decision transaction takes before its reads."""

    def __init__(self, path) -> None:
        super().__init__()
        self.path = path
        self.another_writer_could_begin: list[bool] = []

    def pool_facts(self, db, pool_id):
        other = sqlite3.connect(self.path, timeout=0)
        try:
            other.execute("BEGIN IMMEDIATE")
            other.rollback()
            self.another_writer_could_begin.append(True)
        except sqlite3.OperationalError:
            self.another_writer_could_begin.append(False)
        finally:
            other.close()
        return super().pool_facts(db, pool_id)


def test_a_first_commit_reads_its_pools_deadline_holding_the_writer_slot(
    tmp_path, source: InjectedTime
):
    path = tmp_path / "site.db"
    pools = _WriterSlotRecordingPools(path)
    pools.declare(DEFAULT_POOL_ID, ("vm",), delivery_deadline_seconds=1800)
    ledger = _file_ledger(path, pools)
    ledger.register_resource(
        host_id="kvm1", resource_id="compute-kvm1-001", total_units=8,
        resource_subtype="h200", attributes={"gpu_model": "H200"}, pool_id=DEFAULT_POOL_ID,
    )
    reservation_id = _hold(ledger, "deadline-transaction")
    pools.reads.clear()
    pools.another_writer_could_begin.clear()

    _commit_lease(ledger, reservation_id, start=_at(source.now()), accepted=1800)

    assert [pool_id for _, pool_id in pools.reads] == [DEFAULT_POOL_ID]
    assert pools.another_writer_could_begin == [False]


def test_a_deadline_past_any_recordable_instant_refuses_the_commit(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, None)
    reservation_id = _hold(seeded, "deadline-overflow")

    with pytest.raises(CapacityConflictError, match="past any instant"):
        _commit_lease(seeded, reservation_id, start=_at(source.now()), accepted=10**12)

    assert seeded.get_reservation(reservation_id)["state"] == "reserved"


def test_a_pools_deadline_past_any_recordable_instant_refuses_the_commit(
    seeded: CapacityLedgerService, source: InjectedTime
):
    _deadline_pool(seeded, 10**12)
    reservation_id = _hold(seeded, "deadline-pool-overflow")

    with pytest.raises(CapacityConflictError, match="past any instant"):
        _commit_lease(seeded, reservation_id, start=_at(source.now()), accepted=None)

    assert seeded.get_reservation(reservation_id)["state"] == "reserved"
