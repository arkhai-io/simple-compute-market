"""Capacity recovery after a failed fulfillment, over the storefront's database.

Integration: a migrated SQLite database holding the listing's durable binding.
The capacity runtime is replaced where the recovery handler builds it, the
module's own name, since the handler takes no runtime of its own.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from apicredits_storefront.services import fulfillment_service
from apicredits_storefront.utils.migrations import migrate_storefront_database
from apicredits_storefront.utils.sqlite_client import SQLiteClient
from market_identity import Ed25519Signer

from tests.listing_bindings import upsert_bound_listing

_SELLER_PRINCIPAL = Ed25519Signer(bytes.fromhex("22" * 32)).identity
_OFFER = {
    "kind": "api_credits.v1",
    "service_name": "Acme Inference",
    "base_url": "https://api.acme.example",
    "resource_id": "svc-quota",
    "capacity_site_id": "tokens",
    "offering_mode": "api_credits",
}
_AT = "2027-01-15T08:00:00"


async def test_a_failure_holding_no_reservation_asks_the_site_to_release_nothing(
    tmp_path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The site releases only a reservation it is named, so recovery for a
    deal that holds none sends no release and reopens nothing."""
    migrate_storefront_database(tmp_path / "failure.db")
    db = SQLiteClient(str(tmp_path / "failure.db"))
    await upsert_bound_listing(
        db,
        listing_id="L-tok", status="closed", closed_by="seller", created_at=_AT,
        updated_at=_AT, listing_resource=dict(_OFFER), fulfillment_resource=None, max_duration_seconds=None,
        storefront_url="http://seller:8002", seller_principal=_SELLER_PRINCIPAL,
    )
    capacity = SimpleNamespace(release=AsyncMock(), availability=AsyncMock())
    monkeypatch.setattr(fulfillment_service, "build_capacity_runtime", lambda _factory: capacity)

    outcome = await fulfillment_service._release_capacity_handler(
        db, {"listing_id": "L-tok", "negotiation_id": "neg-unheld", "state": None},
    )

    assert outcome == {
        "status": "succeeded", "state": None, "resource_id": None, "reopened_listing_ids": [],
    }
    capacity.release.assert_not_awaited()
