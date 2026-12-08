"""The resume route re-lists a listing as its seller may, against the storefront's real persistence and publication."""

from __future__ import annotations

import pytest

from arkhai_api_selling.route_services import ListingRoutes, RouteRefusal
from tests.routed import Authority, Storefront


async def _listed(tmp_path) -> tuple[Storefront, ListingRoutes, str]:
    authority = Authority()
    authority.route("route-a", "alpha")
    store = Storefront(tmp_path / "storefront.db", authority, offers=[{"product": "alpha"}])
    await store.cycle()
    listing_id = (await store.derived())["alpha"]["listing_id"]
    store.registry.sent.clear()
    routes = ListingRoutes(
        repository=lambda: store.db, listing_service=lambda: None, publication=store.publication
    )
    return store, routes, listing_id


async def test_a_seller_reopens_a_listing_they_closed_and_it_is_reconciled_like_any_other(tmp_path):
    store, routes, listing_id = await _listed(tmp_path)
    await store.publication.close(store.db, listing_id)
    store.registry.sent.clear()

    resumed = await routes.resume(listing_id)

    assert (resumed.paused, resumed.registry_status) == (False, "published")
    assert await store.statuses() == {listing_id: ("open", None)}
    assert store.registry.sent == [("publish", listing_id), ("open", listing_id)]

    store.authority.route("route-a", "alpha", enabled=False)
    await store.cycle()

    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}


async def test_a_listing_reconciliation_closed_is_not_the_sellers_to_resume(tmp_path):
    store, routes, listing_id = await _listed(tmp_path)
    store.authority.route("route-a", "alpha", enabled=False)
    await store.cycle()
    store.registry.sent.clear()

    with pytest.raises(RouteRefusal) as refused:
        await routes.resume(listing_id)

    assert refused.value.status_code == 409
    assert refused.value.detail["error"] == "listing_closed_by_reconciliation"
    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}
    assert store.registry.sent == []


async def test_an_open_paused_listing_is_resumed_and_republished(tmp_path):
    store, routes, listing_id = await _listed(tmp_path)
    await routes.pause(listing_id)

    resumed = await routes.resume(listing_id)

    assert (resumed.paused, resumed.registry_status) == (False, "published")
    assert (await store.db.load_listing(listing_id=listing_id))["paused"] is False
    assert store.registry.sent == [("publish", listing_id)]
