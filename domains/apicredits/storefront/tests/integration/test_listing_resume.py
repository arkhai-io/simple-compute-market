"""A seller's resume through the composed storefront, over a listing published from quota.

Application integration: the storefront through its lifespan and its typed
clients, with the credits site and the registry doubled where the storefront
wraps them.
"""

from __future__ import annotations

import pytest
from storefront_client import StorefrontClientError

import apicredits_storefront.container as container
from apicredits_storefront.utils import config as storefront_config
from arkhai_api_selling.publication import RegistryPublication
from tests.integration.test_alkahest_release_conditions import (
    SELLER_SIGNER,
    _supplied_escrows,
    storefront,  # noqa: F401 - a fixture this module's tests take
)
from tests.integration.test_exact_retries import _composed, _listings

SITE = "tokens"
REGISTRY = "http://registry.test"


class _CreditsSite:
    """The credits site as the storefront's capacity runtime and its source check reach it."""

    def __init__(self, units: int) -> None:
        self.units = units
        #: Raised by every read of the site, once set.
        self.error: Exception | None = None

    def client(self) -> "_CreditsSite":
        return self

    def site(self, site_id: str) -> "_CreditsSite":
        if site_id != SITE:
            raise KeyError(site_id)
        return self

    def site_client(self, site_id: str) -> "_CreditsSite":
        return self.site(site_id)

    async def resource_pool_projection(self) -> dict:
        if self.error is not None:
            raise self.error
        return {
            "resource_pools": [
                {
                    "pool_id": "default",
                    "resources": [{"physical_resource_id": "svc-quota"}],
                    "pool_metadata": {
                        "enabled": True,
                        "policy_tags": {
                            "deliverable_modes": ["api_credits"],
                            "advertisable_modes": ["api_credits"],
                            "capacity_backing": "backed",
                        },
                    },
                }
            ]
        }

    async def snapshot(self) -> list[dict]:
        if self.error is not None:
            raise self.error
        return [{"resource_id": "svc-quota", "available_units": self.units}]

    async def availability(self) -> dict[tuple[str, str], int]:
        return {(SITE, "svc-quota"): self.units}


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


@pytest.fixture
def site(monkeypatch) -> _CreditsSite:
    site = _CreditsSite(42)
    monkeypatch.setattr(container.QUOTA_CAPACITY, "runtime", lambda factory: site)
    return site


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


async def test_a_listing_its_seller_closed_is_resumed_and_published_again(storefront, site, registry):
    async with _composed() as (seller, admin):
        created = await _listings(seller).publish_from_quota(_supplied_escrows())
        await seller.close_listing(created.listing_id)
        registry.sent.clear()

        resumed = await admin.resume_listing(created.listing_id)
        row = await _row(created.listing_id)

    assert (resumed.paused, resumed.registry_status) == (False, "published")
    assert (row["status"], row["closed_by"]) == ("open", None)
    assert registry.sent == [("publish", created.listing_id), ("open", created.listing_id)]


async def test_a_listing_reconciliation_closed_answers_a_conflict_and_stays_closed(
    storefront, site, registry
):
    async with _composed() as (seller, admin):
        created = await _listings(seller).publish_from_quota(_supplied_escrows())
        await container.QUOTA_PUBLICATION.close_after_capacity_change(
            container.resolved_sqlite_client, {(SITE, "svc-quota"): 0}
        )
        registry.sent.clear()

        with pytest.raises(StorefrontClientError) as refused:
            await admin.resume_listing(created.listing_id)
        row = await _row(created.listing_id)

    assert refused.value.status_code == 409
    assert "listing_closed_by_reconciliation" in str(refused.value)
    assert (row["status"], row["closed_by"]) == ("closed", "reconciliation")
    assert registry.sent == []


async def _refused(seller, admin, site, registry, change) -> tuple[StorefrontClientError, dict, dict]:
    """Publish and close a listing, apply ``change`` to its site, and resume it."""
    created = await _listings(seller).publish_from_quota(_supplied_escrows())
    await seller.close_listing(created.listing_id)
    before = await _row(created.listing_id)
    registry.sent.clear()
    change(site)
    with pytest.raises(StorefrontClientError) as refused:
        await admin.resume_listing(created.listing_id)
    assert registry.sent == []
    return refused.value, before, await _row(created.listing_id)


async def test_a_resume_of_an_exhausted_listing_answers_a_conflict_and_writes_nothing(
    storefront, site, registry
):
    async with _composed() as (seller, admin):
        refused, before, after = await _refused(
            seller, admin, site, registry, lambda site: setattr(site, "units", 0)
        )

    assert refused.status_code == 409
    assert "listing_source_unsupported" in str(refused)
    assert after == before and after["closed_by"] == "seller"


async def test_a_resume_while_the_site_cannot_be_read_answers_unavailable_and_writes_nothing(
    storefront, site, registry
):
    async with _composed() as (seller, admin):
        refused, before, after = await _refused(
            seller, admin, site, registry, lambda site: setattr(site, "error", ConnectionError("site down"))
        )

    assert refused.status_code == 503
    assert "listing_source_unavailable" in str(refused)
    assert after == before and after["closed_by"] == "seller"
