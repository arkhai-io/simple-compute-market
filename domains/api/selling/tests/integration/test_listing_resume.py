"""A resume records the seller's intent, and the listing's source decides whether it is published.

Library integration: the resume route service over the storefront's real
persistence and publication runtime, with the authority and the registry
doubled, for a bundle deriving its listings from routes and for one publishing
from quota.
"""

from __future__ import annotations

import pytest

from arkhai_api_selling.publication import PublicationRefused
from arkhai_api_selling.route_services import ListingRoutes, RouteRefusal
from tests.routed import PUBLISHED_FROM_QUOTA, SITE, Authority, Storefront


def _routes(store: Storefront) -> ListingRoutes:
    return ListingRoutes(
        repository=lambda: store.db, listing_service=lambda: None, publication=store.publication
    )


async def _derived(tmp_path, *, backing: str = "backed") -> tuple[Storefront, ListingRoutes, str]:
    """A storefront deriving from routes, holding one published listing."""
    authority = Authority(backing=backing)
    authority.route("route-a", "alpha")
    store = Storefront(tmp_path / "storefront.db", authority, offers=[{"product": "alpha"}])
    await store.cycle()
    listing_id = (await store.derived())["alpha"]["listing_id"]
    store.registry.sent.clear()
    return store, _routes(store), listing_id


async def _from_quota(tmp_path, **listing) -> tuple[Storefront, ListingRoutes]:
    """A storefront publishing from quota, holding listing ``L-1`` over ``quota-a``."""
    authority = Authority()
    authority.route("quota-a", "alpha", view=False)
    store = Storefront(tmp_path / "storefront.db", authority, bundle=PUBLISHED_FROM_QUOTA)
    await store.earlier_listing("L-1", route_id="quota-a", product="alpha", **listing)
    return store, _routes(store)


async def _closed_by_seller(store: Storefront, listing_id: str) -> None:
    await store.publication.close(store.db, listing_id)
    store.registry.sent.clear()


# -- a listing derived from a route -------------------------------------------


async def test_a_seller_reopens_a_listing_they_closed_and_it_is_reconciled_like_any_other(tmp_path):
    store, routes, listing_id = await _derived(tmp_path)
    await _closed_by_seller(store, listing_id)

    resumed = await routes.resume(listing_id)

    assert (resumed.paused, resumed.registry_status) == (False, "published")
    assert await store.statuses() == {listing_id: ("open", None)}
    assert store.registry.sent == [("publish", listing_id), ("open", listing_id)]

    store.authority.route("route-a", "alpha", enabled=False)
    await store.cycle()

    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}


@pytest.mark.parametrize("backing", ["backed", "unbacked"])
async def test_a_resume_of_a_listing_whose_route_is_withdrawn_closes_it_by_reconciliation(
    tmp_path, backing
):
    store, routes, listing_id = await _derived(tmp_path, backing=backing)
    await _closed_by_seller(store, listing_id)
    store.authority.route("route-a", "alpha", enabled=False)

    resumed = await routes.resume(listing_id)

    assert resumed.registry_status == "closed"
    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}
    assert store.registry.sent == []

    store.authority.route("route-a", "alpha")
    await store.cycle()

    assert await store.statuses() == {listing_id: ("open", None)}
    assert ("publish", listing_id) in store.registry.sent


async def test_a_resume_of_a_listing_whose_backed_route_is_exhausted_closes_it_by_reconciliation(
    tmp_path,
):
    store, routes, listing_id = await _derived(tmp_path)
    await _closed_by_seller(store, listing_id)
    store.authority.route("route-a", "alpha", units=0)

    resumed = await routes.resume(listing_id)

    assert resumed.registry_status == "closed"
    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}
    assert store.registry.sent == []


async def test_a_resume_while_the_source_cannot_be_verified_publishes_nothing(tmp_path):
    store, routes, listing_id = await _derived(tmp_path)
    await _closed_by_seller(store, listing_id)
    store.authority.error = ConnectionError("authority down")

    resumed = await routes.resume(listing_id)

    assert resumed.registry_status == "held"
    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}
    assert store.registry.sent == []

    store.authority.error = None
    await store.cycle()

    assert await store.statuses() == {listing_id: ("open", None)}


async def test_a_resume_of_a_successor_with_no_terms_withholds_it_until_a_cycle_writes_them(
    tmp_path,
):
    authority = Authority()
    authority.route("route-a", "alpha", units=0)
    store = Storefront(tmp_path / "storefront.db", authority, offers=[{"product": "alpha"}])
    await store.earlier_listing(
        "old", route_id="route-a", product="alpha", status="closed", closed_by="seller"
    )
    await store.cycle()
    successor = (await store.derived())["alpha"]
    assert (successor["settlement_options"], successor["accepted_escrows"]) == ([], [])

    resumed = await _routes(store).resume(successor["listing_id"])

    assert resumed.registry_status == "withheld"
    assert (await store.statuses())[successor["listing_id"]] == ("open", None)
    assert store.registry.sent == []

    authority.route("route-a", "alpha", units=3)
    await store.cycle()

    assert ("publish", successor["listing_id"]) in store.registry.sent
    assert store.registry.published[successor["listing_id"]]["settlement_options"]


async def test_a_listing_reconciliation_closed_is_not_the_sellers_to_resume(tmp_path):
    store, routes, listing_id = await _derived(tmp_path)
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
    store, routes, listing_id = await _derived(tmp_path)
    await routes.pause(listing_id)

    resumed = await routes.resume(listing_id)

    assert (resumed.paused, resumed.registry_status) == (False, "published")
    assert (await store.db.load_listing(listing_id=listing_id))["paused"] is False
    assert store.registry.sent == [("publish", listing_id)]


async def test_an_open_paused_listing_whose_route_is_withdrawn_is_closed_at_its_registry(tmp_path):
    store, routes, listing_id = await _derived(tmp_path)
    await routes.pause(listing_id)
    store.authority.route("route-a", "alpha", enabled=False)

    resumed = await routes.resume(listing_id)

    assert resumed.registry_status == "closed"
    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}
    assert store.registry.sent == [("closed", listing_id)]


async def test_an_open_paused_listing_whose_source_cannot_be_verified_is_left_as_it_is(tmp_path):
    store, routes, listing_id = await _derived(tmp_path)
    await routes.pause(listing_id)
    store.authority.error = ConnectionError("authority down")

    resumed = await routes.resume(listing_id)

    assert (resumed.paused, resumed.registry_status) == (False, "held")
    assert await store.statuses() == {listing_id: ("open", None)}
    assert store.registry.sent == []


@pytest.mark.parametrize("closed", [True, False])
async def test_a_resume_holds_a_listing_whose_routes_view_the_site_could_not_build(tmp_path, closed):
    store, routes, listing_id = await _derived(tmp_path)
    if closed:
        await _closed_by_seller(store, listing_id)
    else:
        await routes.pause(listing_id)
    store.authority.route("route-a", "alpha", problems=("product: Field required",))

    resumed = await routes.resume(listing_id)

    assert resumed.registry_status == "held"
    assert await store.statuses() == {
        listing_id: ("closed", "reconciliation") if closed else ("open", None)
    }
    assert store.registry.sent == []


async def test_a_resume_whose_reconciliation_close_fails_leaves_the_sellers_close(tmp_path):
    store, routes, listing_id = await _derived(tmp_path)
    await _closed_by_seller(store, listing_id)
    store.authority.route("route-a", "alpha", enabled=False)
    update = store.db.update_listing

    async def failing_reconciliation_close(**fields):
        if fields.get("closed_by") == "reconciliation":
            raise OSError("database is locked")
        await update(**fields)

    store.db.update_listing = failing_reconciliation_close
    with pytest.raises(OSError):
        await routes.resume(listing_id)

    assert await store.statuses() == {listing_id: ("closed", "seller")}
    assert store.registry.sent == []


@pytest.mark.parametrize("earlier", [{"paused": True}, {"status": "closed", "closed_by": "seller"}])
async def test_a_resume_of_a_listing_bound_before_routes_is_refused_whatever_its_status(
    tmp_path, earlier
):
    authority = Authority()
    authority.route("route-a", "alpha")
    store = Storefront(tmp_path / "storefront.db", authority, offers=[{"product": "alpha"}])
    await store.earlier_listing("old", route_id="route-a", product="alpha", **earlier)
    before = await store.db.load_listing(listing_id="old")

    with pytest.raises(RouteRefusal) as refused:
        await _routes(store).resume("old")

    assert refused.value.detail["error"] == "listing_bound_before_routes"
    assert await store.db.load_listing(listing_id="old") == before
    assert store.registry.sent == []


# -- a listing published from quota -------------------------------------------


@pytest.mark.parametrize("escrows_only", [False, True])
async def test_a_listing_published_from_quota_is_resumed_and_published(tmp_path, escrows_only):
    store, routes = await _from_quota(
        tmp_path, status="closed", closed_by="seller", escrows_only=escrows_only
    )

    resumed = await routes.resume("L-1")

    assert resumed.registry_status == "published"
    assert await store.statuses() == {"L-1": ("open", None)}
    assert store.registry.sent == [("publish", "L-1"), ("open", "L-1")]
    published = store.registry.published["L-1"]
    assert bool(published["accepted_escrows"]) is escrows_only
    assert bool(published["settlement_options"]) is not escrows_only


async def test_an_exhausted_listing_published_from_quota_is_resumed_into_a_reconciliation_close(
    tmp_path,
):
    store, routes = await _from_quota(tmp_path, status="closed", closed_by="seller")
    store.authority.units["quota-a"] = 0

    resumed = await routes.resume("L-1")

    assert resumed.registry_status == "closed"
    assert await store.statuses() == {"L-1": ("closed", "reconciliation")}
    assert store.registry.sent == []

    reopened = await store.publication.reopen_after_capacity_change(store.db, {(SITE, "quota-a"): 4})

    assert reopened == ["L-1"]
    assert await store.statuses() == {"L-1": ("open", None)}


async def test_a_listing_published_from_quota_whose_pool_is_disabled_is_closed_by_reconciliation(
    tmp_path,
):
    store, routes = await _from_quota(tmp_path, status="closed", closed_by="seller")
    store.authority.pool_enabled = False

    resumed = await routes.resume("L-1")

    assert resumed.registry_status == "closed"
    assert await store.statuses() == {"L-1": ("closed", "reconciliation")}
    assert store.registry.sent == []


async def test_a_listing_published_from_quota_is_held_while_its_site_cannot_be_read(tmp_path):
    store, routes = await _from_quota(tmp_path, status="closed", closed_by="seller")
    store.authority.error = ConnectionError("site down")

    resumed = await routes.resume("L-1")

    assert resumed.registry_status == "held"
    assert await store.statuses() == {"L-1": ("closed", "reconciliation")}
    assert store.registry.sent == []


async def test_a_listing_published_from_quota_recording_no_term_is_withheld(tmp_path):
    store, routes = await _from_quota(tmp_path, status="closed", closed_by="seller")
    await store.db.update_listing(listing_id="L-1", settlement_options=[], accepted_escrows=[])

    resumed = await routes.resume("L-1")

    assert resumed.registry_status == "withheld"
    assert await store.statuses() == {"L-1": ("open", None)}
    assert store.registry.sent == []


async def test_a_paused_listing_published_from_quota_is_resumed_and_republished(tmp_path):
    store, routes = await _from_quota(tmp_path, paused=True)

    resumed = await routes.resume("L-1")

    assert resumed.registry_status == "published"
    assert store.registry.sent == [("publish", "L-1")]
    assert (await store.db.load_listing(listing_id="L-1"))["paused"] is False


async def test_a_listing_published_from_quota_and_reconciliation_closed_is_refused(tmp_path):
    store, routes = await _from_quota(tmp_path, status="closed", closed_by="reconciliation")

    with pytest.raises(RouteRefusal) as refused:
        await routes.resume("L-1")

    assert refused.value.detail["error"] == "listing_closed_by_reconciliation"
    assert await store.statuses() == {"L-1": ("closed", "reconciliation")}


# -- the publish path ---------------------------------------------------------


@pytest.mark.parametrize("bundle_routes", [True, False])
async def test_no_listing_recording_neither_an_option_nor_an_escrow_is_published(
    tmp_path, bundle_routes
):
    if bundle_routes:
        store, _routes_, listing_id = await _derived(tmp_path)
    else:
        store, _routes_ = await _from_quota(tmp_path)
        listing_id = "L-1"
    await store.db.update_listing(listing_id=listing_id, settlement_options=[], accepted_escrows=[])
    store.registry.sent.clear()

    with pytest.raises(PublicationRefused, match="neither a settlement option nor an accepted escrow"):
        await store.publication.publish(store.db, await store.db.load_listing(listing_id=listing_id))

    assert store.registry.sent == []
