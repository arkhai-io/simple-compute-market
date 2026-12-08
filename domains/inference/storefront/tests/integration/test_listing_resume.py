"""A seller's resume through the composed storefront, over a listing published from quota.

Application integration: the storefront through its lifespan and its typed
clients, with the inference site and the registry doubled where the storefront
wraps them.
"""

from __future__ import annotations

import pytest
from storefront_client.client import StorefrontClientError

from inference_storefront import container
from tests.cards import model_card
from tests.integration.conftest import ESCROW, SITE, running

REQUEST = {
    "resource_id": "svc-quota",
    "accepted_escrows": [dict(ESCROW)],
    "model_card": model_card(),
}


async def _row(listing_id: str) -> dict:
    return await container.resolved_sqlite_client.load_listing(listing_id=listing_id)


async def test_a_listing_its_seller_closed_is_resumed_and_published_again(
    storefront, quota_site, registries, monkeypatch
):
    async with running(monkeypatch) as clients:
        created = await clients.seller.publish_from_quota(REQUEST)
        await clients.storefront.close_listing(created.listing_id)
        sent = len(registries.published)

        resumed = await clients.admin.resume_listing(created.listing_id)
        row = await _row(created.listing_id)

    assert (resumed.paused, resumed.registry_status) == (False, "published")
    assert (row["status"], row["closed_by"]) == ("open", None)
    assert registries.published[sent].listing_id == created.listing_id
    assert registries.published[-1].updates == {"status": "open"}


async def test_a_listing_reconciliation_closed_answers_a_conflict_and_stays_closed(
    storefront, quota_site, registries, monkeypatch
):
    async with running(monkeypatch) as clients:
        created = await clients.seller.publish_from_quota(REQUEST)
        await container.QUOTA_PUBLICATION.close_after_capacity_change(
            container.resolved_sqlite_client, {(SITE, "svc-quota"): 0}
        )
        sent = len(registries.published)

        with pytest.raises(StorefrontClientError) as refused:
            await clients.admin.resume_listing(created.listing_id)
        row = await _row(created.listing_id)

    assert refused.value.status_code == 409
    assert "listing_closed_by_reconciliation" in str(refused.value)
    assert (row["status"], row["closed_by"]) == ("closed", "reconciliation")
    assert len(registries.published) == sent


async def test_an_exhausted_listing_its_seller_closed_is_resumed_into_a_reconciliation_close(
    storefront, quota_site, registries, monkeypatch
):
    async with running(monkeypatch) as clients:
        created = await clients.seller.publish_from_quota(REQUEST)
        await clients.storefront.close_listing(created.listing_id)
        sent = len(registries.published)
        quota_site.units["svc-quota"] = 0

        resumed = await clients.admin.resume_listing(created.listing_id)
        row = await _row(created.listing_id)

    assert (resumed.paused, resumed.registry_status) == (False, "closed")
    assert (row["status"], row["closed_by"]) == ("closed", "reconciliation")
    assert len(registries.published) == sent
