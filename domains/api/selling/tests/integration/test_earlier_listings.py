"""A listing bound before routes closes for good, and its seller's state reaches the listing that succeeds it.

Library integration over the storefront's real persistence. Each earlier
listing is written directly under the source envelope that preceded routes, as
a release without routes bound it.
"""

from __future__ import annotations

import json

import pytest

from arkhai_api_selling.carryover import AUTHORITY_UNREAD
from arkhai_api_selling.derivation import NO_OFFER, NO_ROUTE, OTHER_SERVICE
from arkhai_api_selling.quota_listing import (
    BOUND_BEFORE_ROUTES,
    LISTING_SOURCE_SCHEMA_VERSION,
    build_listing_source_check,
)
from arkhai_api_selling.route_services import ListingRoutes, RouteRefusal
from tests.routed import ROUTED, SITE, Authority, Storefront

ALPHA = {"product": "alpha", "label": "Alpha"}


@pytest.fixture
def authority() -> Authority:
    authority = Authority()
    authority.route("route-a", "alpha")
    return authority


def _storefront(tmp_path, authority: Authority, *offers: dict) -> Storefront:
    return Storefront(tmp_path / "storefront.db", authority, offers=list(offers or (ALPHA,)))


async def _successor(store: Storefront) -> dict:
    return (await store.derived())["alpha"]


async def test_an_open_earlier_listing_closes_for_good_and_its_route_publishes_a_successor(
    tmp_path, authority
):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha")

    report = await store.cycle()
    await store.cycle()

    successor = await _successor(store)
    assert await store.statuses() == {
        "old": ("closed", "reconciliation"),
        successor["listing_id"]: ("open", None),
    }
    assert [
        (close["listing_id"], close["reason"])
        for close in report["actions"]
        if close["action"] == "close"
    ] == [("old", BOUND_BEFORE_ROUTES)]
    kept = await store.db.load_listing_binding(listing_id="old")
    assert json.loads(kept.source_envelope_json)["schema_version"] == LISTING_SOURCE_SCHEMA_VERSION
    assert json.loads((await store.db.load_listing(listing_id="old"))["listing_resource"])["url"]
    assert store.registry.sent.count(("publish", successor["listing_id"])) == 1
    assert ("publish", "old") not in store.registry.sent


async def test_an_earlier_listing_reconciliation_closed_is_never_reopened(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing(
        "old", route_id="route-a", product="alpha", status="closed", closed_by="reconciliation"
    )

    await store.cycle()
    reopened = await store.publication.reopen_after_capacity_change(store.db, {(SITE, "route-a"): 5})

    assert reopened == []
    assert (await store.statuses())["old"] == ("closed", "reconciliation")


async def test_earlier_listings_are_held_while_the_authority_cannot_be_reached(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha")
    authority.error = ConnectionError("authority down")

    startup = await store.derivation.carry_over(store.db)
    await store.cycle()
    closed = await store.publication.close_on_source_mismatch(store.db)

    assert await store.statuses() == {"old": ("open", None)}
    assert (startup.held, closed) == ({"old": AUTHORITY_UNREAD}, [])

    authority.error = None
    await store.cycle()

    assert (await store.statuses())["old"] == ("closed", "reconciliation")


async def test_the_source_check_answers_an_earlier_listing_as_a_declared_mismatch(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha")
    check = build_listing_source_check(ROUTED, lambda _repository: store.capacity)

    verdict = await check(store.db, "old")

    assert verdict.outcome == "declared_mismatch"
    assert verdict.reason == "the listing was bound before listings were derived from routes"


async def test_every_earlier_listing_closed_by_its_seller_binds_the_successor_seller_closed(
    tmp_path, authority
):
    store = _storefront(tmp_path, authority)
    for listing_id in ("old-1", "old-2"):
        await store.earlier_listing(
            listing_id, route_id="route-a", product="alpha", status="closed", closed_by="seller"
        )

    startup = await store.derivation.carry_over(store.db)

    successor = await _successor(store)
    assert (successor["status"], successor["closed_by"]) == ("closed", "seller")
    assert startup.successors == {
        "old-1": successor["listing_id"],
        "old-2": successor["listing_id"],
    }

    await store.cycle()

    after = await _successor(store)
    assert (after["status"], after["closed_by"]) == ("closed", "seller")
    assert store.registry.sent == []


async def test_one_earlier_listing_left_open_publishes_the_successor(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing(
        "shut", route_id="route-a", product="alpha", status="closed", closed_by="seller"
    )
    await store.earlier_listing("left-open", route_id="route-a", product="alpha")

    startup = await store.derivation.carry_over(store.db)
    assert (startup.successors, await store.derived()) == ({}, {})

    await store.cycle()

    successor = await _successor(store)
    assert (successor["status"], successor["paused"]) == ("open", False)
    assert ("publish", successor["listing_id"]) in store.registry.sent
    assert await store.statuses() == {
        "shut": ("closed", "seller"),
        "left-open": ("closed", "reconciliation"),
        successor["listing_id"]: ("open", None),
    }


async def test_a_reconciliation_closed_earlier_listing_shows_the_service_was_left_on_sale(
    tmp_path, authority
):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing(
        "shut", route_id="route-a", product="alpha", status="closed", closed_by="seller"
    )
    await store.earlier_listing(
        "exhausted", route_id="route-a", product="alpha", status="closed", closed_by="reconciliation"
    )

    await store.derivation.carry_over(store.db)
    await store.cycle()

    assert (await _successor(store))["status"] == "open"


async def test_an_open_paused_earlier_listing_binds_the_successor_paused(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha", paused=True)

    await store.derivation.carry_over(store.db)
    await store.cycle()

    successor = await _successor(store)
    assert (successor["status"], successor["paused"]) == ("open", True)
    assert successor["settlement_options"] == [{"option_id": "option-1", "price": 1}]
    assert store.registry.sent == [("closed", "old")]
    assert (await store.statuses())["old"] == ("closed", "reconciliation")


async def test_state_is_carried_by_the_first_cycle_where_startup_could_not_read_the_authority(
    tmp_path, authority
):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha", paused=True)
    authority.error = ConnectionError("authority down")
    await store.derivation.carry_over(store.db)
    authority.error = None

    await store.cycle()

    successor = await _successor(store)
    assert (successor["status"], successor["paused"]) == ("open", True)
    assert ("publish", successor["listing_id"]) not in store.registry.sent


@pytest.mark.parametrize(
    ("route", "offers", "reason"),
    [
        (("route-a", "beta"), ({"product": "beta"},), OTHER_SERVICE),
        (("route-z", "alpha"), (ALPHA,), NO_ROUTE),
        (("route-a", "alpha"), ({"product": "beta"},), NO_OFFER),
    ],
)
async def test_an_earlier_listing_with_no_successor_carries_nothing_closes_and_is_reported(
    tmp_path, route, offers, reason
):
    authority = Authority()
    authority.route(*route)
    store = _storefront(tmp_path, authority, *offers)
    await store.earlier_listing(
        "old", route_id="route-a", product="alpha", status="open", paused=True
    )

    startup = await store.derivation.carry_over(store.db)

    assert startup.not_carried == {"old": reason} and startup.successors == {}
    assert store.derivation.carry_over_report()["not_carried"] == {"old": reason}

    await store.cycle()

    assert (await store.statuses())["old"] == ("closed", "reconciliation")
    assert all(not row["paused"] for row in (await store.derived()).values())


async def test_a_successor_its_seller_resumed_stays_open_across_a_restart(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing(
        "old", route_id="route-a", product="alpha", status="closed", closed_by="seller"
    )
    await store.derivation.carry_over(store.db)
    await store.cycle()
    successor_id = (await _successor(store))["listing_id"]
    routes = ListingRoutes(
        repository=lambda: store.db, listing_service=lambda: None, publication=store.publication
    )
    await routes.resume(successor_id)

    restarted = Storefront(tmp_path / "storefront.db", authority, offers=[ALPHA])
    startup = await restarted.derivation.carry_over(restarted.db)
    await restarted.cycle()

    assert startup.successors == {"old": successor_id}
    assert await restarted.statuses() == {
        "old": ("closed", "seller"),
        successor_id: ("open", None),
    }
    assert restarted.registry.sent == []


async def test_a_paused_successor_never_published_reopens_unpublished_after_exhaustion(
    tmp_path, authority
):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha", paused=True)
    await store.cycle()
    successor_id = (await _successor(store))["listing_id"]
    authority.route("route-a", "alpha", units=0)
    await store.cycle()
    assert (await store.statuses())[successor_id] == ("closed", "reconciliation")

    authority.route("route-a", "alpha", units=4)
    await store.cycle()

    successor = await _successor(store)
    assert (successor["status"], successor["paused"]) == ("open", True)
    assert ("publish", successor_id) not in store.registry.sent
    assert ("open", successor_id) not in store.registry.sent


@pytest.mark.parametrize(
    "offers", [[{"product": "alpha", "weights": "w-9"}], [{"product": "alpha", "label": 7}]]
)
async def test_an_earlier_listing_is_held_while_its_successor_cannot_be_told(
    tmp_path, authority, offers
):
    store = Storefront(tmp_path / "storefront.db", authority, offers=offers)
    await store.earlier_listing("old", route_id="route-a", product="alpha", paused=True)

    await store.cycle()
    closed = await store.publication.close_on_source_mismatch(store.db)

    assert await store.statuses() == {"old": ("open", None)}
    assert closed == [] and list(store.derivation.carry_over_report()["held"]) == ["old"]


async def test_a_seller_cannot_resume_an_earlier_listing_they_closed(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing(
        "old", route_id="route-a", product="alpha", status="closed", closed_by="seller"
    )
    routes = ListingRoutes(
        repository=lambda: store.db, listing_service=lambda: None, publication=store.publication
    )

    with pytest.raises(RouteRefusal) as refused:
        await routes.resume("old")

    assert (refused.value.status_code, refused.value.detail["error"]) == (
        409,
        "listing_bound_before_routes",
    )
    assert await store.statuses() == {"old": ("closed", "seller")}
    assert store.registry.sent == []
