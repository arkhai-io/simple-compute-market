"""A seller's resume through the composed storefront, over a listing derived from a route.

Application integration: the storefront through its lifespan and its typed
clients, with the credits service and the registry doubled where the
storefront wraps them; each derivation pass is a step the administrator runs.
"""

from __future__ import annotations

import pytest
from storefront_client import StorefrontClientError

import apicredits_storefront.container as container
from apicredits_storefront.utils import config as storefront_config
from arkhai_api_selling.publication import RegistryPublication
from core_storefront.multi_registry_client import RegistryListings
from tests.integration.test_alkahest_release_conditions import (
    SELLER_SIGNER,
    derive,
    storefront,  # noqa: F401 - a fixture this module's tests take
)
from tests.integration.test_exact_retries import _composed, derived_listing_id

REGISTRY = "http://registry.test"


class _Registry:
    """One registry recording each publish and status update it is sent."""

    urls = (REGISTRY,)

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    async def __aenter__(self) -> "_Registry":
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    async def publish_listing_per_registry(self, *, payloads) -> list[dict]:
        self.sent.append(("publish", payloads[REGISTRY].listing_id))
        return [{"registry_url": REGISTRY, "success": True, "response": {"ok": True}}]

    async def update_listing_per_registry(self, *, listing_id, payloads) -> list[dict]:
        self.sent.append((str(payloads[REGISTRY].to_dict()["status"]), listing_id))
        return [{"registry_url": REGISTRY, "success": True, "response": {"ok": True}}]

    async def list_publisher_listings_per_registry(self, _principal) -> list[RegistryListings]:
        return [RegistryListings(REGISTRY, ())]


@pytest.fixture
def registry(monkeypatch):
    registry = _Registry()
    monkeypatch.setattr(
        container.QUOTA_PUBLICATION,
        "_registry",
        lambda: RegistryPublication(
            enabled=True,
            registry_urls=registry.urls,
            storefront_url=storefront_config.BASE_URL_OVERRIDE,
            client_factory=lambda: registry,
            publisher=lambda: SELLER_SIGNER.identity,
        ),
    )
    return registry


async def _row(listing_id: str) -> dict:
    return await container.resolved_sqlite_client.load_listing(listing_id=listing_id)


async def test_a_listing_its_seller_closed_is_resumed_and_published_again(
    storefront, credits_authority, registry
):
    async with _composed() as (seller, admin):
        listing_id = await derived_listing_id(seller, admin)
        await seller.close_listing(listing_id)
        registry.sent.clear()

        resumed = await admin.resume_listing(listing_id)
        row = await _row(listing_id)

    assert (resumed.paused, resumed.registry_status) == (False, "published")
    assert (row["status"], row["closed_by"]) == ("open", None)
    assert registry.sent == [("publish", listing_id), ("open", listing_id)]


async def test_a_listing_a_pass_closed_answers_a_conflict_and_stays_closed(
    storefront, credits_authority, registry
):
    """A pass closes the listing its exhausted route backs; the seller's resume
    cannot reopen what the derivation closed."""
    async with _composed() as (seller, admin):
        listing_id = await derived_listing_id(seller, admin)
        credits_authority.set_units("svc-quota", 0)
        await derive(admin)
        registry.sent.clear()

        with pytest.raises(StorefrontClientError) as refused:
            await admin.resume_listing(listing_id)
        row = await _row(listing_id)

    assert refused.value.status_code == 409
    assert "listing_closed_by_reconciliation" in str(refused.value)
    assert (row["status"], row["closed_by"]) == ("closed", "reconciliation")
    assert registry.sent == []


async def _refused(seller, admin, authority, registry, change) -> tuple[StorefrontClientError, dict, dict]:
    """Derive and close a listing, apply ``change`` to the credits service, and resume it."""
    listing_id = await derived_listing_id(seller, admin)
    await seller.close_listing(listing_id)
    before = await _row(listing_id)
    registry.sent.clear()
    change(authority)
    with pytest.raises(StorefrontClientError) as refused:
        await admin.resume_listing(listing_id)
    assert registry.sent == []
    return refused.value, before, await _row(listing_id)


async def test_a_resume_of_an_exhausted_listing_answers_a_conflict_and_writes_nothing(
    storefront, credits_authority, registry
):
    async with _composed() as (seller, admin):
        refused, before, after = await _refused(
            seller, admin, credits_authority, registry,
            lambda authority: authority.set_units("svc-quota", 0),
        )

    assert refused.status_code == 409
    assert "listing_source_unsupported" in str(refused)
    assert after == before and after["closed_by"] == "seller"


async def test_a_resume_while_the_site_cannot_be_read_answers_unavailable_and_writes_nothing(
    storefront, credits_authority, registry
):
    async with _composed() as (seller, admin):
        refused, before, after = await _refused(
            seller, admin, credits_authority, registry,
            lambda authority: setattr(authority, "error", ConnectionError("site down")),
        )

    assert refused.status_code == 503
    assert "listing_source_unavailable" in str(refused)
    assert after == before and after["closed_by"] == "seller"
