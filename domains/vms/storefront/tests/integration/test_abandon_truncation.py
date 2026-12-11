"""An uncollected terminal settlement ends the VM lease: the settlement
worker's terminal report reaches the kit's terminal-settlement step, composed
with the compute family's classifier and the VM physical end, which releases a
hold or terminates a delivered lease at the site.

The site is the fake site behind the real capacity runtime; persistence is
real SQLite. The worker's record is the shape its terminal callback passes.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from market_capacity_publication import PublicationBinding
from market_deal_servicing import EndSession
from market_deal_servicing.evidence import transaction
from market_deal_servicing.journal import stable_ref

from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)
from market_storefront.delivery_lifecycle import VmPhysicalEnd
from market_storefront.settlement_composition import vm_terminal_settlement
from market_storefront.utils.migrations import migrate_storefront_database
from market_storefront.utils.sqlite_client import SQLiteClient
from tests.fake_site import FakeSite, capacity_runtime_over
from tests.fulfillment_fixtures import make_vm_lifecycle_fixture


async def _persist_terminal_negotiation(
    db: SQLiteClient,
    *,
    agreement_ref: str,
    listing_id: str,
    pool_id: str,
) -> PublicationBinding:
    fixture = await make_vm_lifecycle_fixture(
        Path(db.db_path), escrow_uid="settlement:" + agreement_ref,
        negotiation_id=agreement_ref, listing_id=listing_id, pool_id=pool_id, site_id="default",
    )
    await db.update_negotiation_thread_terminal(negotiation_id=agreement_ref, terminal_state="abandoned")
    return fixture.capacity_binding


async def _persist_reservation_identity(
    db: SQLiteClient,
    *,
    agreement_ref: str,
    escrow_uid: str,
    capacity_reservation_id: str,
) -> None:
    await db.insert_escrow(
        escrow_uid=escrow_uid,
        negotiation_id=agreement_ref,
        chain_name=None,
        escrow_address=None,
    )
    await db.update_escrow(
        escrow_uid=escrow_uid,
        capacity_reservation_id=capacity_reservation_id,
    )


def _record(agreement_ref: str, *, collection_state: str = "pending") -> SimpleNamespace:
    """The worker's obligation record, as its terminal callback passes it."""
    return SimpleNamespace(
        obligation_ref=f"obligation:{agreement_ref}:0", agreement_ref=agreement_ref,
        collection_state=collection_state, reclaim_state="pending",
    )


def _ends(db: SQLiteClient, agreement_ref: str):
    with transaction(db.db_path) as conn:
        end = EndSession(conn)
        try:
            end.read(agreement_ref)
        except KeyError:
            return [], None
        requests = end.requests(agreement_ref)
        progress = end.read(agreement_ref).progress
        return [(request, end.classification(agreement_ref, request.source_ref)) for request in requests], progress


def _step(db: SQLiteClient, *, capacity, fulfillment=None):
    """The VM terminal-settlement step over the fake site's capacity runtime."""
    return vm_terminal_settlement(db, physical=VmPhysicalEnd(db, capacity=capacity, fulfillment=fulfillment))


@pytest.fixture
def db(tmp_path):
    migrate_storefront_database(tmp_path / "abandon-test.db")
    return SQLiteClient(db_path=str(tmp_path / "abandon-test.db"), registry=build_vm_storefront_registry(build_vm_storefront_domain()))


async def _terminal_reservation(db, fake, *, pool_id: str, commit: bool) -> str:
    """A terminal agreement with a bound reservation, committed or still a hold."""
    capacity = capacity_runtime_over(fake)
    agreement_ref = f"negotiation-{pool_id}"
    binding = await _persist_terminal_negotiation(
        db,
        agreement_ref=agreement_ref,
        listing_id=f"listing-{pool_id}",
        pool_id=pool_id,
    )
    reserved = await capacity.reserve(
        binding,
        placement_key=f"{agreement_ref}:settlement",
        claim={"offering_mode": "vm"},
        deal_ref={"listing_id": f"listing-{pool_id}", "negotiation_id": agreement_ref},
    )
    assert reserved is not None
    reservation_id = str(reserved["capacity_reservation_id"])
    if commit:
        await capacity.commit(
            binding,
            resource_id=None,
            capacity_reservation_id=reservation_id,
            lease_start_utc="2099-01-01T00:00:00Z",
            lease_end_utc="2099-01-01 01:00",
        )
    await _persist_reservation_identity(
        db,
        agreement_ref=agreement_ref,
        escrow_uid=f"0x{pool_id}",
        capacity_reservation_id=reservation_id,
    )
    return reservation_id


@pytest.mark.asyncio
async def test_an_uncommitted_hold_is_released_not_truncated(db):
    pool_id = "res-hold"
    fake = FakeSite(deliverable_modes={"vm"})
    fake.add_resource(pool_id, 2, attributes={"vm_host": "kvm1"})

    reservation_id = await _terminal_reservation(db, fake, pool_id=pool_id, commit=False)
    await _step(db, capacity=capacity_runtime_over(fake))(
        _record(f"negotiation-{pool_id}"), "failed", "expiration window passed",
    )

    [(request, classification)], progress = _ends(db, f"negotiation-{pool_id}")
    assert (request.source_ref, request.cause, request.source) == (
        f"settlement-terminal:obligation:negotiation-{pool_id}:0", "settlement_failed", "settlement",
    )
    assert classification.kind == "exhaustion"
    assert progress == "released"
    row = fake.reservations[reservation_id]
    assert (row["state"], row["failure_reason"]) == (
        "released", stable_ref(f"negotiation-{pool_id}", "terminate", "terminate"),
    )
    assert not any(path.endswith("/truncate-lease") for _, path in fake.requests)


@pytest.mark.asyncio
async def test_truncates_the_ledger_lease_to_now(db):
    """A delivered lease is terminated immediately; truncation is not teardown."""
    pool_id = "res-trunc"
    listing_id = "listing-abandoned"
    fake = FakeSite(deliverable_modes={"vm"})
    fake.add_resource(pool_id, 2, attributes={"vm_host": "kvm1"})
    capacity = capacity_runtime_over(fake)
    remote = SimpleNamespace(terminate_lease=AsyncMock())
    agreement_ref = "negotiation-abandoned"
    escrow_uid = "0xabandoned"

    binding = await _persist_terminal_negotiation(
        db,
        agreement_ref=agreement_ref,
        listing_id=listing_id,
        pool_id=pool_id,
    )
    reserved = await capacity.reserve(
        binding,
        placement_key=f"{agreement_ref}:settlement",
        claim={"offering_mode": "vm"},
        deal_ref={
            "listing_id": listing_id,
            "negotiation_id": agreement_ref,
        },
    )
    assert reserved is not None
    reservation_id = str(reserved["capacity_reservation_id"])
    fake.delivered.add(reservation_id)
    await capacity.commit(
        binding,
        resource_id=None,
        capacity_reservation_id=reservation_id,
        lease_start_utc="2099-01-01T00:00:00Z",
        lease_end_utc="2099-01-01 01:00",
    )
    await _persist_reservation_identity(
        db,
        agreement_ref=agreement_ref,
        escrow_uid=escrow_uid,
        capacity_reservation_id=reservation_id,
    )
    await _step(db, capacity=capacity, fulfillment=remote)(
        _record(agreement_ref), "failed", "expiration window passed",
    )

    [(request, classification)], progress = _ends(db, agreement_ref)
    assert (request.cause, classification.kind) == ("settlement_failed", "exhaustion")
    row = fake.reservations[reservation_id]
    assert row["state"] == "leased"
    assert progress == "tearing_down"
    remote.terminate_lease.assert_awaited_once()
    assert not any(path.endswith("/truncate-lease") for _, path in fake.requests)


@pytest.mark.asyncio
async def test_no_live_reservation_is_a_quiet_noop(db):
    pool_id = "pool-missing"
    fake = FakeSite(deliverable_modes={"vm"})
    capacity = capacity_runtime_over(fake)
    agreement_ref = "negotiation-with-missing-reservation"

    await _persist_terminal_negotiation(
        db,
        agreement_ref=agreement_ref,
        listing_id="listing-with-missing-reservation",
        pool_id=pool_id,
    )
    await _persist_reservation_identity(
        db,
        agreement_ref=agreement_ref,
        escrow_uid="0xmissing",
        capacity_reservation_id="alloc-missing",
    )
    await _step(db, capacity=capacity)(_record(agreement_ref), "failed", None)

    [(request, _)], progress = _ends(db, agreement_ref)
    assert request.cause == "settlement_failed"
    assert progress == "released"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("outcome", "collection_state"),
    [
        ("manual_required", "pending"),
        ("collected", "succeeded"),
        # A succeeded collection reaches the callback as the runtime's generic
        # terminal state, or the record's mechanism status it was created with.
        ("terminal", "succeeded"),
        ("ready", "succeeded"),
    ],
)
async def test_an_outcome_that_says_nothing_of_an_uncollected_escrow_ends_nothing(
    db, outcome, collection_state,
):
    """No end is recorded, and the site is never asked to release or terminate
    its lease."""
    pool_id = "res-kept"
    fake = FakeSite(deliverable_modes={"vm"})
    fake.add_resource(pool_id, 2, attributes={"vm_host": "kvm1"})

    reservation_id = await _terminal_reservation(db, fake, pool_id=pool_id, commit=True)
    await _step(db, capacity=capacity_runtime_over(fake))(
        _record(f"negotiation-{pool_id}", collection_state=collection_state), outcome, None,
    )

    requests, _ = _ends(db, f"negotiation-{pool_id}")
    assert requests == []
    assert fake.reservations[reservation_id]["state"] == "leased"
    assert not any(path.endswith(("/release", "/terminate", "/truncate-lease")) for _, path in fake.requests)


@pytest.mark.asyncio
async def test_a_deal_whose_listing_has_no_trusted_binding_is_logged_never_raised(db, caplog):
    """A deal the worker settles before its delivery registered: the step
    registers nothing for it and logs the refusal, raising nothing for the
    worker to retry, and the site is never asked."""
    pool_id = "res-unbound"
    fake = FakeSite(deliverable_modes={"vm"})
    fake.add_resource(pool_id, 2, attributes={"vm_host": "kvm1"})
    reservation_id = await _terminal_reservation(db, fake, pool_id=pool_id, commit=True)
    # The fixture admits delivery, which registers the deal; this deal's
    # registration has not yet run, and its listing's binding is gone.
    with sqlite3.connect(db.db_path) as conn:
        conn.execute("DELETE FROM servicing_delivery WHERE negotiation_id=?", (f"negotiation-{pool_id}",))
        conn.execute("DELETE FROM storefront_listing_bindings WHERE listing_id=?", (f"listing-{pool_id}",))

    with caplog.at_level(logging.WARNING):
        await _step(db, capacity=capacity_runtime_over(fake))(
            _record(f"negotiation-{pool_id}"), "failed", None,
        )

    assert _ends(db, f"negotiation-{pool_id}") == ([], None)
    assert f"listing 'listing-{pool_id}' has no trusted binding" in caplog.text
    assert fake.reservations[reservation_id]["state"] == "leased"
    assert not any(path.endswith(("/release", "/terminate")) for _, path in fake.requests)
