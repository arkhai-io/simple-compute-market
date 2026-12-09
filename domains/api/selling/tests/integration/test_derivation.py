"""Listings are derived from the authority's routes and the storefront's offers.

Library integration: the derivation over the storefront's real persistence, the
publication kit's projection state, cycle driver and publication runtime, with
the authority and the registry doubled.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from core_storefront.publication_runner import NoSettlementOption, PublicationPayload

from arkhai_api_selling.derivation import (
    AVAILABILITY_UNKNOWN,
    LISTING_UNBUILDABLE,
    OFFER_WITHDRAWN,
    POOL_UNAVAILABLE,
    SITE_PROJECTION_UNKNOWN,
    UNAVAILABLE,
    VIEW_UNBUILDABLE,
)
from arkhai_api_selling.offers import OFFER_DUPLICATE, OFFER_STATES_SERVED_FACT
from arkhai_api_selling.quota_listing import (
    ROUTE_LISTING_SOURCE_SCHEMA_VERSION,
    ROUTE_WITHDRAWN,
    build_listing_source_check,
)
from tests.routed import ROUTED, SITE, Authority, Storefront, option

ALPHA = {"product": "alpha", "label": "Alpha"}
BETA = {"product": "beta", "label": "Beta"}


@pytest.fixture
def authority() -> Authority:
    authority = Authority()
    authority.route("route-a", "alpha")
    return authority


def _of(report: dict, action: str) -> list[dict]:
    return [item for item in report["actions"] if item["action"] == action]


async def _published(tmp_path, authority: Authority, *offers: dict) -> tuple[Storefront, str]:
    """A storefront whose first cycle published ``alpha``'s listing."""
    store = Storefront(tmp_path / "storefront.db", authority, offers=list(offers or (ALPHA,)))
    await store.cycle()
    listing_id = (await store.derived())["alpha"]["listing_id"]
    store.registry.sent.clear()
    return store, listing_id


# -- derivation ---------------------------------------------------------------


async def test_two_routes_and_two_offers_publish_two_listings_stating_no_address(tmp_path, authority):
    authority.route("route-b", "beta", weights="w-2")
    store = Storefront(tmp_path / "storefront.db", authority, offers=[ALPHA, BETA])

    await store.cycle()

    derived = await store.derived()
    assert {name: row["status"] for name, row in derived.items()} == {"alpha": "open", "beta": "open"}
    published = store.registry.published[derived["beta"]["listing_id"]]
    assert published["listing_resource"] == {
        "product": "beta",
        "weights": "w-2",
        "label": "Beta",
        "quota": "route-b",
        "url": None,
        "offering_mode": "example",
    }
    assert published["settlement_options"] == [option()]
    assert store.registry.published[derived["alpha"]["listing_id"]]["listing_resource"]["url"] is None
    binding = await store.db.load_listing_binding(listing_id=derived["beta"]["listing_id"])
    envelope = json.loads(binding.source_envelope_json)
    assert envelope["schema_version"] == ROUTE_LISTING_SOURCE_SCHEMA_VERSION
    assert envelope["payload"] == {
        "site_id": SITE,
        "pool_id": "default",
        "resource_id": "route-b",
        "service_identity": "beta",
    }


async def test_a_route_no_offer_names_publishes_nothing(tmp_path, authority):
    authority.route("route-b", "beta")
    store = Storefront(tmp_path / "storefront.db", authority, offers=[ALPHA])

    report = await store.cycle()

    assert list(await store.derived()) == ["alpha"]
    assert not _of(report, "refuse") and not _of(report, "hold")


async def test_an_offer_no_route_serves_publishes_nothing(tmp_path, authority):
    store = Storefront(tmp_path / "storefront.db", authority, offers=[ALPHA, BETA])

    await store.cycle()

    assert list(await store.derived()) == ["alpha"]


async def test_a_second_offer_for_one_identity_is_refused_naming_the_route(tmp_path, authority):
    store = Storefront(
        tmp_path / "storefront.db", authority, offers=[ALPHA, {"product": "alpha", "label": "Other"}]
    )

    report = await store.cycle()

    derived = await store.derived()
    assert json.loads(derived["alpha"]["listing_resource"])["label"] == "Alpha"
    assert len(await store.statuses()) == 1
    (refusal,) = _of(report, "refuse")
    assert (refusal["reason"], refusal["resource_id"]) == (OFFER_DUPLICATE, "route-a")


async def test_an_offer_stating_a_served_fact_derives_no_listing(tmp_path, authority):
    store = Storefront(
        tmp_path / "storefront.db", authority, offers=[{"product": "alpha", "weights": "w-9"}]
    )

    report = await store.cycle()

    assert await store.statuses() == {}
    assert [(item["reason"], item["resource_id"], item["error"]) for item in _of(report, "refuse")] == [
        (OFFER_STATES_SERVED_FACT, "route-a", "offers[0] states what its route serves: weights")
    ]


@pytest.mark.parametrize(
    "unreadable",
    [[{"product": "alpha", "label": "Changed", "weights": "w-9"}], [{"label": "no identity"}], "offers"],
)
async def test_a_published_listing_whose_offer_cannot_be_read_is_neither_refreshed_nor_closed(
    tmp_path, authority, unreadable
):
    store, listing_id = await _published(tmp_path, authority)
    before = await store.db.load_listing(listing_id=listing_id)

    store.offers = unreadable
    await store.cycle()

    assert await store.db.load_listing(listing_id=listing_id) == before
    assert store.registry.sent == []


async def test_a_declaration_no_route_registered_derives_no_listing(tmp_path):
    authority = Authority()
    authority.route("quota-a", "alpha", view=False)
    store = Storefront(tmp_path / "storefront.db", authority, offers=[ALPHA])

    await store.cycle()

    assert await store.statuses() == {}


async def test_a_changed_offer_refreshes_its_listing_and_an_unchanged_one_publishes_nothing(
    tmp_path, authority
):
    store, listing_id = await _published(tmp_path, authority)

    await store.cycle()
    assert store.registry.sent == []

    store.offers = [{"product": "alpha", "label": "Alpha, renamed"}]
    store.terms = PublicationPayload(settlement_options=(option(2),))
    report = await store.cycle()

    assert store.registry.sent == [("publish", listing_id)]
    published = store.registry.published[listing_id]
    assert published["listing_resource"]["label"] == "Alpha, renamed"
    assert published["settlement_options"] == [option(2)]
    assert _of(report, "refresh")[0]["fields"] == ["listing_resource", "settlement_options"]


async def test_a_route_whose_served_facts_change_refreshes_its_listing(tmp_path, authority):
    store, listing_id = await _published(tmp_path, authority)

    authority.route("route-a", "alpha", weights="w-2")
    await store.cycle()

    assert store.registry.published[listing_id]["listing_resource"]["weights"] == "w-2"


async def test_an_offer_removed_closes_its_listing_and_returned_reopens_it(tmp_path, authority):
    store, listing_id = await _published(tmp_path, authority)

    store.offers = []
    report = await store.cycle()

    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}
    assert [(close["listing_id"], close["reason"]) for close in _of(report, "close")] == [
        (listing_id, OFFER_WITHDRAWN)
    ]

    store.offers = [ALPHA]
    await store.cycle()

    assert await store.statuses() == {listing_id: ("open", None)}


async def test_a_route_whose_view_the_site_could_not_build_holds_its_listing(tmp_path, authority):
    store, listing_id = await _published(tmp_path, authority)

    authority.route("route-a", "alpha", problems=("product: Field required",))
    report = await store.cycle()

    assert await store.statuses() == {listing_id: ("open", None)}
    assert store.registry.sent == []
    assert [(item["reason"], item["problems"]) for item in _of(report, "report")] == [
        (VIEW_UNBUILDABLE, ["product: Field required"])
    ]


async def test_an_unknown_settlement_mechanism_holds_a_listing_and_a_ruled_out_one_closes_it(
    tmp_path, authority
):
    store, listing_id = await _published(tmp_path, authority)

    store.terms = NoSettlementOption("unreached", mechanisms=("m",), unknown=("m",))
    await store.cycle()
    assert await store.statuses() == {listing_id: ("open", None)}

    store.terms = NoSettlementOption("ruled out", mechanisms=("m",))
    await store.cycle()
    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}

    store.terms = PublicationPayload(settlement_options=(option(),))
    await store.cycle()
    assert await store.statuses() == {listing_id: ("open", None)}


# -- source withdrawal --------------------------------------------------------


@pytest.mark.parametrize("backing", ["backed", "unbacked"])
async def test_a_withdrawn_route_closes_its_listing_backed_or_not_and_reopens_it_when_enabled_again(
    tmp_path, backing
):
    authority = Authority(backing=backing)
    authority.route("route-a", "alpha")
    store, listing_id = await _published(tmp_path, authority)

    authority.route("route-a", "alpha", enabled=False)
    report = await store.cycle()

    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}
    assert [(close["listing_id"], close["reason"]) for close in _of(report, "close")] == [
        (listing_id, ROUTE_WITHDRAWN)
    ]
    assert store.registry.sent == [("closed", listing_id)]

    authority.route("route-a", "alpha")
    await store.cycle()

    assert await store.statuses() == {listing_id: ("open", None)}
    assert store.registry.sent[1:] == [("publish", listing_id), ("open", listing_id)]


async def test_the_source_check_answers_a_withdrawn_unbacked_route_as_a_declared_mismatch(tmp_path):
    authority = Authority(backing="unbacked")
    authority.route("route-a", "alpha")
    store, listing_id = await _published(tmp_path, authority)
    check = build_listing_source_check(ROUTED, lambda _repository: store.capacity)
    assert (await check(store.db, listing_id)).outcome == "matches"

    authority.route("route-a", "alpha", enabled=False)
    verdict = await check(store.db, listing_id)

    assert (verdict.outcome, verdict.reason) == ("declared_mismatch", "route 'route-a' is not enabled")


async def test_the_source_check_answers_a_view_the_site_could_not_build_as_a_declared_mismatch(
    tmp_path, authority
):
    store, listing_id = await _published(tmp_path, authority)
    check = build_listing_source_check(ROUTED, lambda _repository: store.capacity)

    authority.route("route-a", "alpha", problems=("product: Field required",))
    verdict = await check(store.db, listing_id)

    assert verdict.outcome == "declared_mismatch"
    assert "product: Field required" in verdict.reason


@pytest.mark.parametrize("left", ["member", "view"])
async def test_a_route_the_projection_no_longer_carries_with_its_view_closes_its_listing(
    tmp_path, authority, left
):
    store, listing_id = await _published(tmp_path, authority)

    if left == "member":
        del authority.members["route-a"]
    else:
        authority.route("route-a", "alpha", view=False)
    report = await store.cycle()

    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}
    assert _of(report, "close")[0]["reason"] == ROUTE_WITHDRAWN


async def test_a_listing_its_seller_closed_stays_closed_when_its_route_is_enabled_again(
    tmp_path, authority
):
    store, listing_id = await _published(tmp_path, authority)
    await store.publication.close(store.db, listing_id)
    authority.route("route-a", "alpha", enabled=False)
    await store.cycle()
    store.registry.sent.clear()

    authority.route("route-a", "alpha")
    report = await store.cycle()

    assert await store.statuses() == {listing_id: ("closed", "seller")}
    assert store.registry.sent == []
    assert [skip["reason"] for skip in _of(report, "skip")] == ["closed_by_seller"]


async def test_an_unreachable_authority_closes_and_reopens_nothing(tmp_path, authority):
    store, listing_id = await _published(tmp_path, authority)

    authority.route("route-a", "alpha", enabled=False)
    authority.error = ConnectionError("authority down")
    report = await store.cycle()

    assert await store.statuses() == {listing_id: ("open", None)}
    assert [hold["reason"] for hold in _of(report, "hold")] == [AVAILABILITY_UNKNOWN]

    authority.error = None
    await store.cycle()
    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}

    authority.route("route-a", "alpha")
    authority.error = ConnectionError("authority down")
    await store.cycle()
    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}
    assert store.registry.sent == [("closed", listing_id)]


async def test_a_site_whose_refresh_fails_keeps_deriving_from_its_last_complete_generation(
    tmp_path, authority
):
    store, listing_id = await _published(tmp_path, authority)
    authority.route("route-a", "alpha", enabled=False)
    authority.error = ConnectionError("projection unreadable")
    await store.projections.poll_once()

    store.offers = [{"product": "alpha", "label": "Alpha, renamed"}]
    report = await store.derivation.run(store.db, availability={(SITE, "route-a"): 5})

    assert not _of(report, "hold")
    assert await store.statuses() == {listing_id: ("open", None)}
    assert store.registry.published[listing_id]["listing_resource"]["label"] == "Alpha, renamed"


@pytest.mark.parametrize("change", ["disabled", "unadvertised"])
async def test_a_route_whose_pool_is_disabled_or_stops_advertising_the_mode_is_refused(
    tmp_path, authority, change
):
    if change == "disabled":
        authority.pool_enabled = False
    else:
        authority.advertised = ("other",)
    store = Storefront(tmp_path / "storefront.db", authority, offers=[ALPHA])

    report = await store.cycle()

    assert await store.statuses() == {}
    assert [(item["reason"], item["resource_id"]) for item in _of(report, "refuse")] == [
        (POOL_UNAVAILABLE, "route-a")
    ]


async def test_a_site_whose_projection_was_never_read_derives_nothing(tmp_path, authority):
    store = Storefront(tmp_path / "storefront.db", authority, offers=[ALPHA])

    report = await store.derivation.run(store.db)

    assert await store.statuses() == {}
    assert [(hold["site_id"], hold["reason"]) for hold in _of(report, "hold")] == [
        (SITE, SITE_PROJECTION_UNKNOWN)
    ]


async def test_exhaustion_closes_a_backed_listing_and_units_returned_reopen_it(tmp_path, authority):
    store, listing_id = await _published(tmp_path, authority)

    authority.route("route-a", "alpha", units=0)
    report = await store.cycle()

    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}
    assert _of(report, "close")[0]["reason"] == UNAVAILABLE

    authority.route("route-a", "alpha", units=3)
    await store.cycle()

    assert await store.statuses() == {listing_id: ("open", None)}


async def test_exhaustion_closes_no_listing_whose_backing_does_not_bound_availability(tmp_path):
    authority = Authority(backing="unbacked")
    authority.route("route-a", "alpha", units=0)
    store = Storefront(tmp_path / "storefront.db", authority, offers=[ALPHA])

    await store.cycle()
    await store.cycle()

    assert [status for status in (await store.statuses()).values()] == [("open", None)]


async def test_a_backed_route_with_no_unit_publishes_no_new_listing(tmp_path):
    authority = Authority()
    authority.route("route-a", "alpha", units=0)
    store = Storefront(tmp_path / "storefront.db", authority, offers=[ALPHA])

    await store.cycle()

    assert await store.statuses() == {}


async def test_a_capacity_event_reconciles_on_the_availability_it_carries(tmp_path, authority):
    store, listing_id = await _published(tmp_path, authority)
    reconcile = store.derivation.reconciler(lambda: store.db)

    await reconcile(SimpleNamespace(delta=None, availability={(SITE, "route-a"): 0}))

    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}


async def test_source_reconciliation_closes_a_withdrawn_route_and_reopens_none_while_it_is_withdrawn(
    tmp_path,
):
    """The reconciliation a capacity event runs reads the route's own ``enabled`` as the cycle does."""
    authority = Authority(backing="unbacked")
    authority.route("route-a", "alpha")
    store, listing_id = await _published(tmp_path, authority)

    authority.route("route-a", "alpha", enabled=False)
    closed = await store.publication.close_on_source_mismatch(store.db)
    reopened = await store.publication.reopen_after_capacity_change(store.db, {(SITE, "route-a"): 5})

    assert (closed, reopened) == ([listing_id], [])

    authority.route("route-a", "alpha")
    assert await store.publication.reopen_after_capacity_change(store.db, {}) == [listing_id]


# -- withheld listings --------------------------------------------------------


async def test_an_open_paused_listing_keeps_current_terms_and_is_not_republished(tmp_path, authority):
    store, listing_id = await _published(tmp_path, authority)
    await store.db.set_listing_paused(listing_id=listing_id, paused=True)

    store.terms = PublicationPayload(settlement_options=(option(2),))
    report = await store.cycle()

    assert (await store.db.load_listing(listing_id=listing_id))["settlement_options"] == [option(2)]
    assert store.registry.sent == []
    assert [skip["reason"] for skip in _of(report, "skip")] == ["paused"]


async def test_a_published_paused_listing_closed_for_its_route_reopens_published_and_paused(
    tmp_path, authority
):
    store, listing_id = await _published(tmp_path, authority)
    await store.db.set_listing_paused(listing_id=listing_id, paused=True)
    authority.route("route-a", "alpha", enabled=False)
    await store.cycle()

    authority.route("route-a", "alpha")
    await store.cycle()

    row = await store.db.load_listing(listing_id=listing_id)
    assert (row["status"], row["paused"]) == ("open", True)
    assert store.registry.sent == [("closed", listing_id), ("publish", listing_id), ("open", listing_id)]


async def test_a_listing_the_domain_refuses_to_build_holds_the_one_published(tmp_path, authority):
    store, listing_id = await _published(tmp_path, authority)
    before = await store.db.load_listing(listing_id=listing_id)

    store.offers = [{"product": "alpha", "label": 7}]
    report = await store.cycle()

    assert await store.db.load_listing(listing_id=listing_id) == before
    assert store.registry.sent == []
    assert [refusal["reason"] for refusal in _of(report, "refuse")] == [LISTING_UNBUILDABLE]


@pytest.mark.parametrize("units", [5, 0])
async def test_a_listing_whose_pool_cannot_be_resolved_is_held_exhausted_or_not(
    tmp_path, authority, units
):
    store, listing_id = await _published(tmp_path, authority)
    before = await store.db.load_listing(listing_id=listing_id)

    authority.backing = "no-such-backing"
    authority.route("route-a", "alpha", units=units)
    await store.cycle()

    assert await store.db.load_listing(listing_id=listing_id) == before
    assert store.registry.sent == []
    check = build_listing_source_check(ROUTED, lambda _repository: store.capacity)
    assert (await check(store.db, listing_id)).outcome == "declared_mismatch"


async def test_a_withdrawn_route_closes_its_listing_though_its_pool_cannot_be_resolved(
    tmp_path, authority
):
    store, listing_id = await _published(tmp_path, authority)

    authority.backing = "no-such-backing"
    authority.route("route-a", "alpha", enabled=False)
    report = await store.cycle()

    assert await store.statuses() == {listing_id: ("closed", "reconciliation")}
    assert [(close["listing_id"], close["reason"]) for close in _of(report, "close")] == [
        (listing_id, ROUTE_WITHDRAWN)
    ]
