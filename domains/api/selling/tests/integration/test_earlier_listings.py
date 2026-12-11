"""A listing bound before routes closes for good, and its seller's state reaches the listing that succeeds it.

Library integration over the storefront's real persistence. Each earlier
listing is written directly under the source envelope that preceded routes, as
a release without routes bound it.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from arkhai_api_selling.carryover import AUTHORITY_UNREAD
from arkhai_api_selling.derivation import (
    NO_OFFER,
    NO_ROUTE,
    OTHER_SERVICE,
    POOL_UNAVAILABLE,
    POOL_UNRESOLVABLE,
    SUCCESSOR_UNKNOWN,
)
from arkhai_api_selling.quota_listing import (
    BOUND_BEFORE_ROUTES,
    LISTING_SOURCE_SCHEMA_VERSION,
    ROUTE_UNREADABLE,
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


async def _capacity_event(store: Storefront) -> None:
    """The cycle a capacity event runs, on the availability it carries."""
    await store.derivation.reconciler(lambda: store.db)(
        SimpleNamespace(availability={(SITE, "route-a"): 5})
    )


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
    reopened = await store.derivation.reopen(store.db, {(SITE, "route-a"): 5})

    assert reopened == []
    assert (await store.statuses())["old"] == ("closed", "reconciliation")


async def test_the_reopen_entry_closes_no_open_earlier_listing_before_its_state_is_carried(
    tmp_path, authority
):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha", paused=True)
    await store.projections.poll_once()

    reopened = await store.derivation.reopen(store.db, {(SITE, "route-a"): 5})

    assert reopened == []
    assert await store.statuses() == {"old": ("open", None)}
    await store.cycle()
    assert (await _successor(store))["paused"]


async def test_earlier_listings_are_held_while_the_authority_cannot_be_reached(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha")
    authority.error = ConnectionError("authority down")

    await store.cycle()
    await _capacity_event(store)

    assert await store.statuses() == {"old": ("open", None)}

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

    await store.cycle()

    successor = await _successor(store)
    assert (successor["status"], successor["closed_by"]) == ("closed", "seller")
    assert store.derivation.carry_over_report()["successors"] == {
        "old-1": successor["listing_id"],
        "old-2": successor["listing_id"],
    }
    assert store.registry.sent == []


async def test_one_earlier_listing_left_open_publishes_the_successor(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing(
        "shut", route_id="route-a", product="alpha", status="closed", closed_by="seller"
    )
    await store.earlier_listing("left-open", route_id="route-a", product="alpha")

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

    await store.cycle()

    assert (await _successor(store))["status"] == "open"


@pytest.mark.parametrize(
    "earlier",
    [{"status": "open"}, {"status": "closed", "closed_by": "reconciliation"}],
)
async def test_a_paused_earlier_listing_its_seller_did_not_close_binds_the_successor_paused(
    tmp_path, authority, earlier
):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha", paused=True, **earlier)

    await store.cycle()

    successor = await _successor(store)
    assert (successor["status"], successor["paused"]) == ("open", True)
    assert successor["settlement_options"] == [{"option_id": "option-1", "price": 1}]
    assert ("publish", successor["listing_id"]) not in store.registry.sent
    assert (await store.statuses())["old"] == ("closed", "reconciliation")


async def test_a_paused_earlier_listing_its_seller_closed_carries_no_pause(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing(
        "shut", route_id="route-a", product="alpha", status="closed", closed_by="seller", paused=True
    )
    await store.earlier_listing("left-open", route_id="route-a", product="alpha")

    await store.cycle()

    assert (await _successor(store))["paused"] is False


async def test_state_is_carried_by_the_first_cycle_that_reads_the_authority(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha", paused=True)
    authority.error = ConnectionError("authority down")
    await store.cycle()
    assert await store.derived() == {}
    authority.error = None

    await store.cycle()

    successor = await _successor(store)
    assert (successor["status"], successor["paused"]) == ("open", True)
    assert ("publish", successor["listing_id"]) not in store.registry.sent


@pytest.mark.parametrize(
    ("route", "options", "offers", "reason"),
    [
        (("route-a", "beta"), {}, ({"product": "beta"},), OTHER_SERVICE),
        (("route-z", "alpha"), {}, (ALPHA,), NO_ROUTE),
        (("route-a", "alpha"), {"enabled": False}, (ALPHA,), NO_ROUTE),
        (("route-a", "alpha"), {}, ({"product": "beta"},), NO_OFFER),
    ],
)
async def test_an_earlier_listing_with_no_successor_carries_nothing_closes_and_is_reported(
    tmp_path, route, options, offers, reason
):
    authority = Authority()
    authority.route(*route, **options)
    store = _storefront(tmp_path, authority, *offers)
    await store.earlier_listing(
        "old", route_id="route-a", product="alpha", status="open", paused=True
    )

    await store.cycle()

    report = store.derivation.carry_over_report()
    assert (report["not_carried"], report["successors"]) == ({"old": reason}, {})
    assert (await store.statuses())["old"] == ("closed", "reconciliation")
    assert all(not row["paused"] for row in (await store.derived()).values())


@pytest.mark.parametrize("change", ["disabled", "unadvertised"])
async def test_an_earlier_listing_whose_pool_is_disabled_closes_with_nothing_carried(
    tmp_path, authority, change
):
    if change == "disabled":
        authority.pool_enabled = False
    else:
        authority.advertised = ("other",)
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha", paused=True)

    await store.cycle()

    assert store.derivation.carry_over_report()["not_carried"] == {"old": POOL_UNAVAILABLE}
    assert await store.statuses() == {"old": ("closed", "reconciliation")}


async def test_an_earlier_listing_whose_pool_cannot_be_resolved_is_held_until_it_resolves(tmp_path):
    authority = Authority(backing="no-such-backing")
    authority.route("route-a", "alpha")
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha", paused=True)

    await store.cycle()

    assert await store.statuses() == {"old": ("open", None)}
    assert store.derivation.carry_over_report()["held"] == {"old": POOL_UNRESOLVABLE}

    authority.backing = "backed"
    await store.cycle()

    successor = await _successor(store)
    assert (successor["status"], successor["paused"]) == ("open", True)
    assert (await store.statuses())["old"] == ("closed", "reconciliation")


async def test_an_earlier_listing_is_held_while_the_site_cannot_build_its_routes_view(
    tmp_path, authority
):
    authority.route("route-a", "alpha", problems=("product: Field required",))
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha", paused=True)

    await store.cycle()

    assert await store.statuses() == {"old": ("open", None)}
    assert store.derivation.carry_over_report()["held"] == {"old": ROUTE_UNREADABLE}

    authority.route("route-a", "alpha")
    await store.cycle()

    assert (await _successor(store))["paused"] is True


@pytest.mark.parametrize(
    "offers", [[{"product": "alpha", "weights": "w-9"}], [{"product": "alpha", "label": 7}]]
)
async def test_an_earlier_listing_is_held_while_its_successor_cannot_be_told(
    tmp_path, authority, offers
):
    store = Storefront(tmp_path / "storefront.db", authority, offers=offers)
    await store.earlier_listing("old", route_id="route-a", product="alpha", paused=True)

    await store.cycle()
    await _capacity_event(store)

    assert await store.statuses() == {"old": ("open", None)}
    assert list(store.derivation.carry_over_report()["held"]) == ["old"]


async def test_a_successor_its_seller_resumed_stays_open_across_a_restart(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing(
        "old", route_id="route-a", product="alpha", status="closed", closed_by="seller"
    )
    await store.cycle()
    successor_id = (await _successor(store))["listing_id"]
    routes = ListingRoutes(repository=lambda: store.db, publication=store.publication)
    await routes.resume(successor_id)

    restarted = Storefront(tmp_path / "storefront.db", authority, offers=[ALPHA])
    await restarted.cycle()

    assert restarted.derivation.carry_over_report()["successors"] == {"old": successor_id}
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


async def test_a_seller_cannot_resume_an_earlier_listing_they_closed(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing(
        "old", route_id="route-a", product="alpha", status="closed", closed_by="seller"
    )
    routes = ListingRoutes(repository=lambda: store.db, publication=store.publication)

    with pytest.raises(RouteRefusal) as refused:
        await routes.resume("old")

    assert (refused.value.status_code, refused.value.detail["error"]) == (
        409,
        "listing_bound_before_routes",
    )
    assert await store.statuses() == {"old": ("closed", "seller")}
    assert store.registry.sent == []


async def test_an_earlier_listing_at_a_site_never_read_is_reported_held(tmp_path, authority):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha")

    report = await store.derivation.run(store.db, availability={(SITE, "route-a"): 5})

    assert store.derivation.carry_over_report()["held"] == {"old": AUTHORITY_UNREAD}
    assert [
        (item["listing_id"], item["reason"], item["detail"])
        for item in report["actions"]
        if item["action"] == "report"
    ] == [("old", SUCCESSOR_UNKNOWN, AUTHORITY_UNREAD)]
    assert await store.statuses() == {"old": ("open", None)}


async def test_an_earlier_listing_with_no_successor_is_logged_by_the_first_cycle_alone(
    tmp_path, caplog
):
    authority = Authority()
    authority.route("route-z", "alpha")
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("old", route_id="route-a", product="alpha")

    with caplog.at_level("WARNING", logger="arkhai_api_selling.derivation"):
        await store.cycle()
        await store.cycle()

    assert [record.getMessage() for record in caplog.records if "no successor" in record.getMessage()] == [
        f"[CARRY-OVER] listing old bound before routes has no successor: {NO_ROUTE}"
    ]


async def test_an_open_unpaused_earlier_listing_decides_over_a_paused_one_reconciliation_closed(
    tmp_path, authority
):
    store = _storefront(tmp_path, authority)
    await store.earlier_listing("left-open", route_id="route-a", product="alpha")
    await store.earlier_listing(
        "exhausted",
        route_id="route-a",
        product="alpha",
        status="closed",
        closed_by="reconciliation",
        paused=True,
    )

    await store.cycle()

    successor = await _successor(store)
    assert (successor["status"], successor["paused"]) == ("open", False)
    assert ("publish", successor["listing_id"]) in store.registry.sent


async def test_reconciliation_closed_earlier_listings_alone_carry_a_pause_one_of_them_had(
    tmp_path, authority
):
    store = _storefront(tmp_path, authority)
    for listing_id, paused in (("exhausted-1", False), ("exhausted-2", True)):
        await store.earlier_listing(
            listing_id,
            route_id="route-a",
            product="alpha",
            status="closed",
            closed_by="reconciliation",
            paused=paused,
        )

    await store.cycle()

    successor = await _successor(store)
    assert (successor["status"], successor["paused"]) == ("open", True)
    assert ("publish", successor["listing_id"]) not in store.registry.sent
