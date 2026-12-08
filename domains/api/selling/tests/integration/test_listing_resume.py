"""A resume publishes a listing its source supports, and otherwise writes nothing.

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


async def _refused(store: Storefront, routes: ListingRoutes, listing_id: str) -> RouteRefusal:
    """The refusal of a resume that wrote nothing and told no registry."""
    before = await store.db.load_listing(listing_id=listing_id)
    store.registry.sent.clear()
    with pytest.raises(RouteRefusal) as refused:
        await routes.resume(listing_id)
    assert await store.db.load_listing(listing_id=listing_id) == before
    assert store.registry.sent == []
    return refused.value


async def _left_by_seller(store: Storefront, routes: ListingRoutes, listing_id: str, how: str) -> None:
    if how == "closed":
        await _closed_by_seller(store, listing_id)
    else:
        await routes.pause(listing_id)


# -- a listing derived from a route -------------------------------------------


def _withdrawn(authority: Authority) -> None:
    authority.route("route-a", "alpha", enabled=False)


def _exhausted(authority: Authority) -> None:
    authority.route("route-a", "alpha", units=0)


def _unbuildable_view(authority: Authority) -> None:
    authority.route("route-a", "alpha", problems=("product: Field required",))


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


@pytest.mark.parametrize("how", ["closed", "paused"])
@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_withdrawn, "route 'route-a' is not enabled"),
        (_exhausted, "the quota resource has no available unit"),
        (_unbuildable_view, "product: Field required"),
    ],
)
async def test_a_resume_its_source_does_not_support_is_refused_and_writes_nothing(
    tmp_path, how, change, reason
):
    store, routes, listing_id = await _derived(tmp_path)
    await _left_by_seller(store, routes, listing_id, how)
    change(store.authority)

    refused = await _refused(store, routes, listing_id)

    assert (refused.status_code, refused.detail["error"]) == (409, "listing_source_unsupported")
    assert reason in refused.detail["reason"]


async def test_a_resume_against_a_withdrawn_unbacked_route_is_refused(tmp_path):
    store, routes, listing_id = await _derived(tmp_path, backing="unbacked")
    await _closed_by_seller(store, listing_id)
    _withdrawn(store.authority)

    refused = await _refused(store, routes, listing_id)

    assert refused.detail["error"] == "listing_source_unsupported"


@pytest.mark.parametrize("how", ["closed", "paused"])
async def test_a_resume_whose_source_cannot_be_confirmed_is_refused_as_unavailable(tmp_path, how):
    store, routes, listing_id = await _derived(tmp_path)
    await _left_by_seller(store, routes, listing_id, how)
    store.authority.error = ConnectionError("authority down")

    refused = await _refused(store, routes, listing_id)

    assert (refused.status_code, refused.detail["error"]) == (503, "listing_source_unavailable")
    assert "new request" in refused.detail["hint"]


async def test_a_refused_resume_leaves_the_sellers_close_and_a_later_one_publishes(tmp_path):
    store, routes, listing_id = await _derived(tmp_path)
    await _closed_by_seller(store, listing_id)
    _withdrawn(store.authority)
    await _refused(store, routes, listing_id)

    await store.publication.close_on_source_mismatch(store.db)
    await store.publication.reopen_after_capacity_change(store.db, {(SITE, "route-a"): 5})
    await store.cycle()
    store.authority.route("route-a", "alpha")
    await store.cycle()

    assert await store.statuses() == {listing_id: ("closed", "seller")}
    assert store.registry.sent == []

    resumed = await routes.resume(listing_id)

    assert resumed.registry_status == "published"
    assert await store.statuses() == {listing_id: ("open", None)}


async def test_a_refused_resume_leaves_the_pause_through_the_passes_and_a_cycle(tmp_path):
    store, routes, listing_id = await _derived(tmp_path)
    await routes.pause(listing_id)
    store.authority.error = ConnectionError("authority down")
    await _refused(store, routes, listing_id)
    store.authority.error = None

    await store.publication.close_on_source_mismatch(store.db)
    await store.publication.reopen_after_capacity_change(store.db, {(SITE, "route-a"): 5})
    await store.cycle()

    row = await store.db.load_listing(listing_id=listing_id)
    assert (row["status"], row["paused"]) == ("open", True)

    resumed = await routes.resume(listing_id)

    assert (resumed.paused, resumed.registry_status) == (False, "published")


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

    refused = await _refused(store, routes, listing_id)

    assert (refused.status_code, refused.detail["error"]) == (409, "listing_closed_by_reconciliation")


async def test_an_open_paused_listing_is_resumed_and_republished(tmp_path):
    store, routes, listing_id = await _derived(tmp_path)
    await routes.pause(listing_id)

    resumed = await routes.resume(listing_id)

    assert (resumed.paused, resumed.registry_status) == (False, "published")
    assert (await store.db.load_listing(listing_id=listing_id))["paused"] is False
    assert store.registry.sent == [("publish", listing_id)]


@pytest.mark.parametrize("earlier", [{"paused": True}, {"status": "closed", "closed_by": "seller"}])
async def test_a_resume_of_a_listing_bound_before_routes_is_refused_whatever_its_status(
    tmp_path, earlier
):
    authority = Authority()
    authority.route("route-a", "alpha")
    store = Storefront(tmp_path / "storefront.db", authority, offers=[{"product": "alpha"}])
    await store.earlier_listing("old", route_id="route-a", product="alpha", **earlier)

    refused = await _refused(store, _routes(store), "old")

    assert refused.detail["error"] == "listing_bound_before_routes"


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


@pytest.mark.parametrize("listing", [{"status": "closed", "closed_by": "seller"}, {"paused": True}])
@pytest.mark.parametrize("change", ["exhausted", "pool disabled"])
async def test_a_listing_published_from_quota_its_source_does_not_support_is_refused(
    tmp_path, listing, change
):
    store, routes = await _from_quota(tmp_path, **listing)
    if change == "exhausted":
        store.authority.units["quota-a"] = 0
    else:
        store.authority.pool_enabled = False

    refused = await _refused(store, routes, "L-1")

    assert (refused.status_code, refused.detail["error"]) == (409, "listing_source_unsupported")


async def test_an_exhausted_listing_published_from_quota_is_resumed_once_its_units_return(tmp_path):
    store, routes = await _from_quota(tmp_path, status="closed", closed_by="seller")
    store.authority.units["quota-a"] = 0
    await _refused(store, routes, "L-1")

    reopened = await store.publication.reopen_after_capacity_change(store.db, {(SITE, "quota-a"): 4})
    assert reopened == [] and await store.statuses() == {"L-1": ("closed", "seller")}

    store.authority.units["quota-a"] = 4
    resumed = await routes.resume("L-1")

    assert resumed.registry_status == "published"
    assert await store.statuses() == {"L-1": ("open", None)}


@pytest.mark.parametrize("listing", [{"status": "closed", "closed_by": "seller"}, {"paused": True}])
async def test_a_listing_published_from_quota_whose_site_cannot_be_read_is_refused_as_unavailable(
    tmp_path, listing
):
    store, routes = await _from_quota(tmp_path, **listing)
    store.authority.error = ConnectionError("site down")

    refused = await _refused(store, routes, "L-1")

    assert (refused.status_code, refused.detail["error"]) == (503, "listing_source_unavailable")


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

    refused = await _refused(store, routes, "L-1")

    assert refused.detail["error"] == "listing_closed_by_reconciliation"


# -- the publish path ---------------------------------------------------------


@pytest.mark.parametrize("bundle_routes", [True, False])
async def test_no_listing_recording_neither_an_option_nor_an_escrow_is_published(
    tmp_path, bundle_routes
):
    if bundle_routes:
        store, _, listing_id = await _derived(tmp_path)
    else:
        store, _ = await _from_quota(tmp_path)
        listing_id = "L-1"
    await store.db.update_listing(listing_id=listing_id, settlement_options=[], accepted_escrows=[])
    store.registry.sent.clear()

    with pytest.raises(PublicationRefused, match="neither a settlement option nor an accepted escrow"):
        await store.publication.publish(store.db, await store.db.load_listing(listing_id=listing_id))

    assert store.registry.sent == []
