"""Fixtures for API-credit tests against a real SQLite database."""

from __future__ import annotations

import market_policy.negotiation_thread as thread_module
import pytest
from apicredits_storefront import container, server
from apicredits_storefront.container import storefront_sqlite_client
from arkhai_api_selling.migrations import migrate_storefront_database
from apicredits_storefront.migrate import CHAIN
from market_policy.identity import Identity
from market_policy.negotiation_thread import get_thread_store

from tests.credit_routes import CreditsAuthority
from tests.integration.credit_negotiation import SERVICE, FakeCapacity, anvil_chain, seed_listing


@pytest.fixture
def fake_capacity(monkeypatch):
    capacity = FakeCapacity()

    monkeypatch.setattr(container.QUOTA_CAPACITY, "client", lambda factory: capacity)
    return capacity


@pytest.fixture
def credits_authority(monkeypatch):
    """The credits service as the configured site ``quota-site``, registering
    the route ``svc-quota`` that serves ``SERVICE``; the storefront's capacity
    runtime is this double."""
    authority = CreditsAuthority("quota-site")
    authority.route("svc-quota", SERVICE)
    monkeypatch.setattr(container.QUOTA_CAPACITY, "runtime", authority.runtime)
    return authority


@pytest.fixture
def key_records(monkeypatch):
    records: dict[str, dict | None] = {}

    async def _lookup(key_id: str):
        return records.get(key_id)

    monkeypatch.setattr(server, "lookup_key_record", _lookup)
    return records


@pytest.fixture
async def db(tmp_path):
    migrate_storefront_database(CHAIN, str(tmp_path / "credits-storefront.db"))
    client = storefront_sqlite_client(db_path=str(tmp_path / "credits-storefront.db"))
    thread_module._thread_store = None
    get_thread_store(
        sqlite_client=client,
        identity=Identity(agent_url="http://test-seller:8002"),
    )
    await seed_listing(client)
    with anvil_chain():
        yield client
    thread_module._thread_store = None
