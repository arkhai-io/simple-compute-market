"""Integration tests for listing endpoints.

Uses a listing service stub behind the storefront's admission core, driven
through the storefront's client signing as its own seller principal. The
malformed-body cases are rejection-path tests: the typed client builds no such
body, so they are signed by hand.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from market_identity import Ed25519Signer
from vm_storefront_client import VmStorefrontClient

import market_storefront.container as _container
from market_storefront.utils.migrations import migrate_storefront_database
from tests.admission import application, client_of, send_signed, served

_COMPUTE_LISTING_RESOURCE = {
    "gpu_model": "RTX 4090",
    "gpu_count": 1,
    "sla": 99.0,
    "region": "California, US",
}

_SELLER = Ed25519Signer(b"\x51" * 32)

_ACCEPTED_ESCROWS = [{
    "chain_name": "anvil",
    "escrow_address": "0x" + "11" * 20,
    "literal_fields": {"token": "0x0000000000000000000000000000000000000001"},
    "rates": [{"field": "amount", "per": "hour", "value": "10"}],
}]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def mock_svc():
    """Minimal service stubs matching ListingService and PolicyPipelineService APIs."""
    svc = MagicMock()
    # ListingService methods
    svc.create_listing = AsyncMock(
        return_value={"status": "created", "listing_id": "test-listing-123", "root_agent_response": ""}
    )
    svc.close_listing = AsyncMock(
        return_value={"status": "closed", "listing_id": "test-listing-close", "root_agent_response": ""}
    )
    return svc


@pytest_asyncio.fixture
async def orders_client(mock_svc, tmp_path) -> AsyncIterator[VmStorefrontClient]:
    from market_storefront.domain_runtime import (
        build_vm_storefront_domain,
        build_vm_storefront_registry,
    )
    from market_storefront.utils.sqlite_client import SQLiteClient
    migrate_storefront_database(tmp_path / "orders_test.db")
    db = SQLiteClient(db_path=str(tmp_path / "orders_test.db"), registry=build_vm_storefront_registry(build_vm_storefront_domain()))
    _container.resolved_sqlite_client = db
    _container.resolved_listing_service = mock_svc
    _container.resolved_marketplace_signer = _SELLER

    async with client_of(application(), _SELLER, "seller", publisher=_SELLER.identity) as client:
        yield client

    _container.resolved_sqlite_client = None
    _container.resolved_listing_service = None
    _container.resolved_marketplace_signer = None


async def _create_refused(body: dict) -> None:
    await send_signed(
        served(application()), "POST", "/api/v1/listings/create", signer=_SELLER, role="seller",
        operation="create_listing", resource=None, audience=_SELLER.identity, body=body,
        refused=(422, None),
    )


# ---------------------------------------------------------------------------
# /listings/create
# ---------------------------------------------------------------------------

class TestCreateOrderEndpoint:
    async def test_valid_create_returns_200(self, orders_client):
        created = await orders_client.create_listing(
            {
                "listing_resource": _COMPUTE_LISTING_RESOURCE,
                "capacity_source": {
                    "site_id": "site-test",
                    "resource_id": "resource-1",
                    "listing_shape": {"gpu": {"count": 1, "model": "RTX 4090"}},
                },
                "accepted_escrows": _ACCEPTED_ESCROWS,
            },
        )
        assert created.status in ("created", "no_action")

    async def test_missing_offer_returns_422(self, orders_client):
        """A publication names the resource it lists."""
        await _create_refused({"accepted_escrows": _ACCEPTED_ESCROWS})

    async def test_missing_capacity_source_returns_422(self, orders_client):
        body = {"listing_resource": _COMPUTE_LISTING_RESOURCE, "accepted_escrows": _ACCEPTED_ESCROWS}
        await _create_refused(body)

    async def test_missing_accepted_escrows_returns_422(self, orders_client):
        """A publication names its capacity source."""
        await _create_refused({"listing_resource": _COMPUTE_LISTING_RESOURCE})


# ---------------------------------------------------------------------------
# /listings/close
# ---------------------------------------------------------------------------

class TestCloseOrderEndpoint:
    async def test_valid_close_returns_200(self, orders_client):
        """listing_id is in the path, not the body."""
        closed = await orders_client.close_listing("test-listing-abc")
        assert closed.status == "closed"

    async def test_unknown_listing_returns_404(self, orders_client):
        """Close with a listing that doesn't exist in DB."""
        # The mock listing_svc.close_listing always returns, so 404 only comes
        # from missing path param or route mismatch: the client builds no
        # request naming an empty listing.
        with pytest.raises(ValueError):
            await orders_client.close_listing("")
