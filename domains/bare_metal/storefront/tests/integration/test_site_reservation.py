"""A bare-metal deal's capacity effects against a real site.

The site is `kit/site`'s capacity router over a real `CapacityLedgerService`,
mounted in a FastAPI app under `kit/authenticated-requests`' admission core over
the site's own route contracts, signing as the site authority, as a hosting
service composes it; and
the claim bare metal's delivery port builds reaches it through the guarded
capacity effects over the storefront's production capacity client: an
`AggregateCapacityClient` over `SiteCapacityClient`, over `ASGITransport`. The
ledger is configured as the compute provisioning service configures its own, so
admission, the reservation it records, and the commit are the site's, not a
matcher called beside the claim. The storefront's record of the accepted deal is
an in-memory stand-in: it holds what an accepted deal records and is not what
these tests prove.

Every signer here is a development fixture, never for use on a public network.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from arkhai_bare_metal import BareMetalListing
from core_storefront.aggregation import AggregateCapacityClient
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
from market_resource_pools import ResourcePool, ResourcePoolFacts
from market_resource_pools.db import Base as ResourcePoolBase
from market_schema_migrations import Chain, Floor, SqliteMigrationConnection, migrate
from market_site.auth import CAPACITY_ROUTE_CONTRACTS, SiteRouteTable
from market_site.db import Base
from market_site.ledger import CapacityLedgerService
from market_site.router import make_capacity_router
from market_site_client import SiteCapacityClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from market_capacity_publication import CapacityEffects, PublicationBinding
from market_resource_pools_contracts.backing import BACKED

from arkhai_bare_metal_storefront.delivery_ports import BareMetalDeliveryDomain

STOREFRONT_SIGNER = Ed25519Signer(b"\x51" * 32)
SITE_AUTHORITY_SIGNER = Ed25519Signer(b"\x52" * 32)
SITE, POOL, RESOURCE = "site-a", "pool-a", "resource-a"
HOST, PHYSICAL_HOST = "machine-a", "physical-host-a"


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


def _site_app(replay_database: Path) -> tuple[Any, CapacityLedgerService]:
    """The site's capacity router over a ledger holding one GPU-less machine,
    declared as a whole host in a pool that delivers bare metal, admitting the
    storefront as its seller."""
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
                id=POOL,
                label="Bare-metal pool",
                provider="bare_metal.ansible",
                enabled=True,
                policy_tags={"deliverable_modes": ["bare_metal"]},
            )
        )
    ledger = CapacityLedgerService(
        session_factory,
        pool_facts=ResourcePoolFacts(),
        unit_claim_keys=("units", "gpu_count"),
        mirror_dimension="gpu_count",
    )
    ledger.register_resource(
        resource_id=RESOURCE,
        pool_id=POOL,
        host_id=HOST,
        capacity={"units": 1, "vcpu_count": 64, "ram_gb": 512},
        attributes={
            "physical_host_id": PHYSICAL_HOST,
            "allocation_mode": "exclusive",
            "bare_metal_publication": {"enabled": True, "access_methods": ["ssh"]},
        },
    )

    app = FastAPI()
    app.include_router(make_capacity_router(lambda: ledger), prefix="/api/v1")

    core = AdmissionCore(
        signer=lambda: SITE_AUTHORITY_SIGNER,
        trust=lambda role: TrustedIdentitySet(identities=(STOREFRONT_SIGNER.identity,)),
        store=_replay_store(replay_database),
    )
    authenticated = install(
        app,
        core,
        routes=SiteRouteTable(CAPACITY_ROUTE_CONTRACTS),
        unauthenticated=Unauthenticated.of(),
    )
    return authenticated, ledger


class AcceptedDeal:
    """The storefront's record of one accepted deal for the machine, as the
    delivery port reads it."""

    def __init__(self, listing: BareMetalListing) -> None:
        self.lifecycle = {"negotiation_id": "neg-a", "settlement_ref": "escrow-a"}
        self.context = {
            "listing_id": "listing-a",
            "site_id": SITE,
            "pool_id": POOL,
            "physical_resource_id": RESOURCE,
            "host_id": HOST,
            "physical_host_id": PHYSICAL_HOST,
            "claimed_attributes": listing.claimed_attributes,
        }

    async def load_bare_metal_fulfillment_context(self, *, negotiation_id):
        return dict(self.context)

    async def load_bare_metal_fulfillment_lifecycle(self, *, negotiation_id):
        return dict(self.lifecycle)


@pytest.fixture
def site(tmp_path: Path) -> tuple[Any, CapacityLedgerService]:
    return _site_app(tmp_path / "replay.sqlite3")


async def test_a_machine_without_gpus_is_reserved_and_leased_at_the_site(site) -> None:
    """A listing whose shape states no attribute claims one unit of its
    Physical Resource with no attribute, which the site admits, holds against
    that machine, and leases at commit; a replay under the deal's placement key
    finds the same reservation."""
    app, ledger = site
    listing = BareMetalListing(
        capacity_backing="backed",
        region="us-west",
        vcpu_count=64,
        ram_gb=512,
        host_id=HOST,
        physical_host_id=PHYSICAL_HOST,
        access_methods=["ssh"],
    )
    deal = AcceptedDeal(listing)
    capacity = AggregateCapacityClient(
        {
            SITE: SiteCapacityClient(
                "http://site-a",
                signer=STOREFRONT_SIGNER,
                expected_authorities=TrustedIdentitySet(
                    identities=(SITE_AUTHORITY_SIGNER.identity,)
                ),
                transport=ASGITransport(app=app),
            )
        }
    )
    claim = await BareMetalDeliveryDomain(deal, lifecycle=None, fulfillment=None).reserve_claim("neg-a")
    binding = PublicationBinding(
        site_id=SITE, offering_mode="bare_metal", source_id=RESOURCE, backing=BACKED,
    )
    effects = CapacityEffects(capacity)
    start = datetime.now(timezone.utc).replace(microsecond=0)
    deal_ref = {**claim.deal_ref, "negotiation_id": "neg-a"}
    window = {"lease_start_utc": start.isoformat(), "lease_duration_seconds": 3600}

    reserved = await effects.reserve(
        binding, placement_key="neg-a:settlement", claim=claim.claim, deal_ref=deal_ref, **window
    )
    reservation_id = reserved["capacity_reservation_id"]
    await effects.commit(
        binding, resource_id=None, capacity_reservation_id=reservation_id,
        lease_start_utc=start.isoformat(),
        lease_end_utc=(start + timedelta(hours=1)).isoformat(),
        deal_ref=claim.deal_ref,
    )
    replayed = await effects.reserve(
        binding, placement_key="neg-a:settlement", claim=claim.claim, deal_ref=deal_ref, **window
    )

    assert listing.claimed_attributes == {}
    assert replayed["capacity_reservation_id"] == reservation_id
    reservation = ledger.get_reservation(reservation_id)
    assert reservation["state"] == "leased"
    assert ledger.get_reservation_backing_resource_id(reservation_id) == RESOURCE
    assert reservation["host_id"] == HOST
    assert reservation["dimensions"] == {"units": 1}
    assert reservation["claim_attributes"] == {"resource_id": RESOURCE}
    assert reservation["deal_ref"] == deal_ref
    (row,) = ledger.snapshot()
    assert row["available"]["units"] == 0
    # The scalar figure mirrors `gpu_count`, which this machine does not declare.
    assert row["available_units"] is None
