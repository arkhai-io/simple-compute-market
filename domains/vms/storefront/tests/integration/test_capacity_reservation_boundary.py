"""Real capacity-boundary integration coverage.

`domains/vms/storefront/tests/fake_site.py` is an in-process fake used by
almost every other storefront test -- and, by its own docstring, does not
claim to pin the real wire shapes. It does not strip `resource_id` from
reserve responses the way `kit/site`'s real router does, so a test built
only against that fake cannot catch a placement-field-required
regression on either side of the real wire boundary.

This file mounts the real `market_site.router` into a real FastAPI app,
authenticated by `kit/authenticated-requests`' admission core over the site's
own route contracts as a hosting service composes it, and drives it with the
real `market_site_client.SiteCapacityClient` over `ASGITransport` -- an actual
wire round-trip, not a hand-rolled double -- so a future regression in either
side of this boundary fails a test instead of shipping quietly again.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport
from market_authenticated_requests import (
    SQLITE_REPLAY_TABLE_MIGRATION,
    AdmissionCore,
    Unauthenticated,
    install,
    sqlite_replay_store,
)
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_schema_migrations import Chain, Floor, SqliteMigrationConnection, migrate
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from market_resource_pools import DEFAULT_POOL_ID, ResourcePool, ResourcePoolFacts
from market_resource_pools.db import Base as ResourcePoolBase
from market_site.auth import CAPACITY_ROUTE_CONTRACTS, SiteRouteTable
from market_site.db import Base
from market_site.ledger import CapacityLedgerService
from market_site.router import make_capacity_router
from market_site_client import SiteCapacityClient


# Deterministic development keys; never used on a public network.
MARKETPLACE_SIGNER = Ed25519Signer(b"\x41" * 32)
SITE_AUTHORITY_SIGNER = Ed25519Signer(b"\x42" * 32)
SITE_AUTHORITIES = TrustedIdentitySet(
    identities=(SITE_AUTHORITY_SIGNER.identity,)
)
_SELLERS = TrustedIdentitySet(identities=(MARKETPLACE_SIGNER.identity,))


def _replay_store(path: Path) -> Any:
    """The core's replay store over a database its chain built."""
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


@pytest.fixture
def site_app(tmp_path: Path) -> tuple[Any, CapacityLedgerService]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    ResourcePoolBase.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db, db.begin():
        db.add(
            ResourcePool(
                id=DEFAULT_POOL_ID,
                label="Default Pool",
                provider="ansible",
                enabled=True,
                policy_tags={"deliverable_modes": ["vm"]},
            )
        )
    ledger = CapacityLedgerService(
        session_factory,
        pool_facts=ResourcePoolFacts(),
        unit_claim_keys=("units", "gpu_count"),
        mirror_dimension="gpu_count",
    )
    ledger.register_resource(
        resource_id="kvm1",
        total_units=1,
        capacity={"gpu_count": 1},
        host_id="kvm1",
        pool_id="default",
    )

    app = FastAPI()
    app.include_router(make_capacity_router(lambda: ledger), prefix="/api/v1")
    core = AdmissionCore(
        signer=lambda: SITE_AUTHORITY_SIGNER,
        trust=lambda role: _SELLERS,
        store=_replay_store(tmp_path / "replay.sqlite3"),
    )
    authenticated = install(
        app,
        core,
        routes=SiteRouteTable(CAPACITY_ROUTE_CONTRACTS),
        unauthenticated=Unauthenticated.of(),
    )
    return authenticated, ledger


def _client(app: Any) -> SiteCapacityClient:
    return SiteCapacityClient(
        "http://test",
        signer=MARKETPLACE_SIGNER,
        expected_authorities=SITE_AUTHORITIES,
        transport=ASGITransport(app=app),
    )


class TestOpaqueReservationBoundary:
    """The real wire contract never carries placement fields across the
    reservation boundary."""

    async def test_reserve_response_never_carries_placement_fields(self, site_app):
        """Boundary-contract test: protects any future caller, not just the
        storefront's obligation-fulfillment path."""
        app, _ = site_app
        client = _client(app)

        reservation = await client.reserve(
            placement_key="neg-1:hold",
            claim={"offering_mode": "vm", "pool_id": "default", "gpu_count": 1},
            deal_ref={"escrow_uid": "escrow-1"},
        )

        assert reservation is not None
        for leaked_field in (
            "resource_id", "capacity_bucket_id", "backing_resource_id", "host_id",
        ):
            assert leaked_field not in reservation, (
                f"{leaked_field!r} must not appear in a reservation response "
                "-- it is the provisioning authority's private placement "
                "accounting, not durable storefront-facing reservation identity"
            )

    async def test_commit_accepts_the_opaque_reservation_response_without_placement_fields(
        self, site_app,
    ):
        """Commit accepts the opaque reservation response without placement fields."""
        app, ledger = site_app
        client = _client(app)

        reservation = await client.reserve(
            placement_key="neg-2:hold",
            claim={"offering_mode": "vm", "pool_id": "default", "gpu_count": 1},
            deal_ref={"escrow_uid": "escrow-1"},
        )
        assert reservation is not None
        capacity_reservation_id = reservation["capacity_reservation_id"]

        # The wire boundary strips every placement field, the host included
        # (see test_reserve_response_never_carries_placement_fields above),
        # so commit must work from the reservation identity alone.
        assert "resource_id" not in reservation

        await client.commit(
            resource_id=None,
            capacity_reservation_id=capacity_reservation_id,
            lease_start_utc=None,
            lease_end_utc=None,
            idempotency_ref="escrow-1",
        )

        committed = ledger.get_reservation(capacity_reservation_id)
        assert committed["state"] == "leased"

    async def test_commit_without_capacity_reservation_id_still_rejected(self, site_app):
        """capacity_reservation_id is required even though resource_id is
        optional."""
        app, _ = site_app
        client = _client(app)

        with pytest.raises(ValueError):
            await client.commit(resource_id=None, capacity_reservation_id=None)
