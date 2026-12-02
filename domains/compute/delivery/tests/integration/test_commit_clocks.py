"""The site's activation deadline against the deal's, under two clocks.

Library integration: the path over the real servicing journal, committing
through the production aggregate and site clients, over ``ASGITransport``, to
`kit/site`'s capacity router over a real ledger, mounted under
`kit/authenticated-requests`' admission core over the site's route contracts,
as a hosting service composes it. The storefront's journal reads the rig's
clock and the site reads the process time source, set apart by an offset, so
each side measures the deal's accepted deadline on a clock of its own; the
signed hop between them reads the process source at both ends, so the offset
never crosses it. Real time is the storefront's clock: an instant the site
records is moved back by the offset to compare it.

The site anchors its deadline at the later of its own commit and the lease
start. Where the start has passed, its commit follows the approval the delivery
record's deadline runs from, so the site's deadline falls after the deal's
whatever the offset. Where the start follows the commit, both run from one
agreed instant read on two clocks, and the site's falls before the deal's by
the offset its clock is ahead, which the storefront covers by delivering more
than the stated clock bound before its deadline. See
openspec/specs/compute-delivery/spec.md, "Delivery commits the Agreement
window".

Every signer here is a development fixture, never for use on a public network.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import injected_time
import pytest
from core_storefront.aggregation import AggregateCapacityClient
from fastapi import FastAPI
from httpx import ASGITransport
from injected_time import InjectedTime
from market_authenticated_requests import (
    SQLITE_REPLAY_TABLE_MIGRATION,
    AdmissionCore,
    Unauthenticated,
    install,
    sqlite_replay_store,
)
from market_capacity_publication import CapacityEffects
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_schema_migrations import Chain, Floor, SqliteMigrationConnection, migrate
from market_schema_migrations.sqlalchemy_adapter import SqlAlchemyMigrationConnection
from market_site import CapacityLedgerService
from market_site import migrations as site_migrations
from market_site.auth import CAPACITY_ROUTE_CONTRACTS, SiteRouteTable
from market_site.router import make_capacity_router
from market_site_client import SiteCapacityClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from compute_delivery import ComputeDeliveryPath, OutcomeKind, ReserveClaim

STOREFRONT_SIGNER = Ed25519Signer(b"\x61" * 32)
SITE_AUTHORITY_SIGNER = Ed25519Signer(b"\x62" * 32)
#: The rig's site and the pool its binding names.
SITE, POOL = "site-a", "pool-a"
#: The deal's accepted delivery deadline, below the pool's.
DEADLINE = 1800
#: Offsets of the site's clock from the storefront's, behind and ahead. Ahead,
#: they reach 300 seconds, the signed hop's default skew, which any bound on the
#: two clocks is no looser than; behind, they go past it, since a site behind
#: only lapses later. The hop itself never sees the offset: both its ends read
#: the process time source.
OFFSETS = (-3600, -300, 0, 60, 300)


@dataclass(frozen=True)
class _Pool:
    """One stored pool's facts, as the pool authority reports them."""

    exists: bool = True
    enabled: bool = True
    deliverable_modes: frozenset[str] | None = frozenset({"vm"})
    needs_host: bool = False
    delivery_deadline_seconds: int | None = 7200


class _PoolFacts:
    """The pool authority's reader: the one pool the site's resource is in."""

    def pool_facts(self, db: Session, pool_id: str) -> _Pool:
        if pool_id == POOL:
            return _Pool()
        return _Pool(exists=False, enabled=False, deliverable_modes=None, delivery_deadline_seconds=None)


def _replay_store(path: Path) -> Any:
    """The admission core's replay store over a database its chain built."""
    chain = Chain(
        service="the site's replay store",
        command="site-replay-migrate",
        baselines=(SQLITE_REPLAY_TABLE_MIGRATION,),
        floor=Floor("0.0.0"),
    )
    connection = sqlite3.connect(path)
    try:
        migrate(chain, SqliteMigrationConnection(connection))
    finally:
        connection.close()
    return sqlite_replay_store(lambda: sqlite3.connect(path))


def _site(tmp_path: Path) -> tuple[Any, CapacityLedgerService]:
    """The site's capacity router over a ledger, on a file its migrations built,
    holding one VM host in a pool resolving a deadline above the deal's."""
    engine = create_engine(f"sqlite:///{tmp_path / 'site.sqlite'}", poolclass=NullPool)
    chain = Chain(
        service="the site ledger",
        command="site-migrate",
        baselines=(site_migrations.BASELINE,),
        migrations=site_migrations.MIGRATIONS,
        floor=Floor("0.0.0"),
    )
    with engine.connect() as connection:
        migrate(chain, SqlAlchemyMigrationConnection(connection))
    ledger = CapacityLedgerService(
        sessionmaker(bind=engine),
        pool_facts=_PoolFacts(),
        unit_claim_keys=("units", "gpu_count"),
        mirror_dimension="gpu_count",
        site_id=SITE,
    )
    ledger.register_resource(
        resource_id="compute-kvm1-001", pool_id=POOL, host_id="kvm1", total_units=8,
    )
    app = FastAPI()
    app.include_router(make_capacity_router(lambda: ledger), prefix="/api/v1")
    core = AdmissionCore(
        signer=lambda: SITE_AUTHORITY_SIGNER,
        trust=lambda role: TrustedIdentitySet(identities=(STOREFRONT_SIGNER.identity,)),
        store=_replay_store(tmp_path / "replay.sqlite"),
    )
    authenticated = install(
        app, core, routes=SiteRouteTable(CAPACITY_ROUTE_CONTRACTS), unauthenticated=Unauthenticated.of(),
    )
    return authenticated, ledger


@pytest.fixture
def site_clock() -> Iterator[None]:
    """Restores the process time source the site and the signed hop read,
    which each test installs at an instant of its own."""
    before = injected_time.installed()
    yield
    injected_time.install(before)


async def _commit_under_offset(rig, tmp_path, *, start, approved_at, commit_at, offset) -> tuple[int, int]:
    """Commit a deal accepting ``DEADLINE`` with the storefront's clock at
    ``commit_at`` and the site's ``offset`` seconds from it.

    Returns, in real time, the deadline the delivery record holds and the
    activation deadline the site recorded.
    """
    app, ledger = _site(tmp_path)
    injected_time.install(InjectedTime(start=commit_at + offset))
    rig.clock[0] = commit_at
    rig.another_deal("timed", start=start, committed_at=approved_at, delivery_deadline_seconds=DEADLINE)
    rig.domain.claim = ReserveClaim(claim={"offering_mode": "vm", "gpu_count": 1})
    # Dispatch waits, so the drive ends at the commit.
    rig.adapter.answers["dispatch"] = ["pending"]
    capacity = AggregateCapacityClient({
        SITE: SiteCapacityClient(
            f"http://{SITE}",
            signer=STOREFRONT_SIGNER,
            expected_authorities=TrustedIdentitySet(identities=(SITE_AUTHORITY_SIGNER.identity,)),
            transport=ASGITransport(app=app),
        ),
    })
    delivery = ComputeDeliveryPath(
        end=rig.end, progress=rig.progress, domain=rig.domain, capacity=CapacityEffects(capacity),
        fulfillment=rig.fulfillment,
    )
    outcome = await delivery.drive("timed")
    assert outcome.kind in (OutcomeKind.PENDING, OutcomeKind.WAITING), outcome
    assert rig.fulfillment.begins == []
    reservation = ledger.get_reservation(outcome.capacity_reservation_id)
    assert reservation["state"] == "leased"
    recorded = int(datetime.fromisoformat(reservation["activation_deadline_utc"]).timestamp())
    return rig.record().deadline, recorded - offset


@pytest.mark.parametrize("offset", OFFSETS)
async def test_the_sites_deadline_follows_the_deals_when_the_start_has_passed(rig, tmp_path, site_clock, offset):
    """Settled after its start, the deal is committed after its approval: the
    site's deadline falls after the deal's in real time, whatever the offset."""
    record_deadline, site_deadline = await _commit_under_offset(
        rig, tmp_path, start=rig.start, approved_at=rig.start + 600, commit_at=rig.start + 900, offset=offset,
    )
    assert record_deadline == rig.start + 600 + DEADLINE
    assert site_deadline > record_deadline


@pytest.mark.parametrize("offset", OFFSETS)
async def test_a_future_start_bounds_the_sites_deadline_by_the_clocks_offset(rig, tmp_path, site_clock, offset):
    """Committed before its start, the deal's deadline and the site's run from
    the one agreed start: the site's falls no more than the offset its clock is
    ahead before the deal's, and after it when its clock is behind."""
    record_deadline, site_deadline = await _commit_under_offset(
        rig, tmp_path, start=rig.start, approved_at=rig.start - 3900, commit_at=rig.start - 3600, offset=offset,
    )
    assert record_deadline == rig.start + DEADLINE
    assert record_deadline - site_deadline == offset
