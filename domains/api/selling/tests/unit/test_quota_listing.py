"""The quota listing's binding and reconciliation, under a neutral domain's bundle."""

from __future__ import annotations

import json

import pytest
from market_resource_pools_contracts import ResolvedPool
from market_resource_pools_contracts.backing import BACKED, UNBACKED

from arkhai_api_selling.issuance import MissingQuotaResource
from arkhai_api_selling.quota_listing import (
    BOUND_BEFORE_ROUTES,
    ROUTE_UNREADABLE,
    ROUTE_WITHDRAWN,
    BoundQuotaSource,
    QuotaListingSource,
    build_listing_source_check,
    QuotaPool,
    QuotaPoolUnavailable,
    prepare_listing_binding,
    prepare_route_listing_binding,
    projected_routes,
    quota_pool,
    registration,
    reopenable_listing_ids,
    route_derivation_key,
    route_source_verdict,
    stale_open_listing_ids,
)
from market_capacity_publication import publication_binding
from tests.bundles import DOMAIN, EXAMPLE
from tests.routed import ROUTED, ROUTED_DOMAIN, VIEW_KIND


POOL = QuotaPool("default", ResolvedPool(BACKED, frozenset({"example"}), True))


def _pools(*, advertised=("example",), pool_id="default"):
    return [
        {
            "pool_id": pool_id,
            "resources": [{"physical_resource_id": "quota-a"}],
            "pool_metadata": {
                "enabled": True,
                "policy_tags": {
                    "deliverable_modes": list(advertised),
                    "advertisable_modes": list(advertised),
                    "capacity_backing": "backed",
                },
            },
        }
    ]


def test_the_quota_pool_advertises_the_bundles_offering_mode():
    pool = quota_pool(EXAMPLE, _pools(), resource_id="quota-a")
    assert pool.pool_id == "default"
    assert pool.declaration.backing is BACKED
    with pytest.raises(QuotaPoolUnavailable, match="does not advertise 'example'"):
        quota_pool(EXAMPLE, _pools(advertised=("other",)), resource_id="quota-a")
    with pytest.raises(QuotaPoolUnavailable, match="no longer in its pool 'default'"):
        quota_pool(EXAMPLE, _pools(pool_id="other"), resource_id="quota-a", pool_id="default")


def test_the_registration_is_the_bundles_offering_mode_and_contribution():
    registered = registration(EXAMPLE, DOMAIN)
    assert registered.offering_mode == "example"
    assert registered.contribution_id == "example"


def test_a_binding_records_the_projected_quota_resource_under_the_bundles_source_kind():
    binding = prepare_listing_binding(
        EXAMPLE,
        listing_id="L-1",
        site_id="quota",
        listing_resource={"product": "alpha", "quota": "quota-a"},
        pool=POOL,
        domain=DOMAIN,
    )
    assert binding.physical_resource_id == "quota-a"
    assert binding.pool_id == "default"
    assert binding.binding.offering_mode == "example"
    assert json.loads(binding.source_envelope_json)["kind"] == "example.quota-listing.v1"
    assert binding.capacity_backing == BACKED.label


def test_a_listing_naming_no_quota_resource_is_refused_before_publication():
    with pytest.raises(MissingQuotaResource, match="listing 'L-2' names no quota resource"):
        prepare_listing_binding(
            EXAMPLE,
            listing_id="L-2",
            site_id="quota",
            listing_resource={"product": "alpha"},
            pool=POOL,
            domain=DOMAIN,
        )


# Reconciliation


def _source(listing_id, resource_id, status, closed_by=None):
    return QuotaListingSource(listing_id, status, closed_by, "quota", resource_id)


def _judge(backing):
    return lambda _source, available: backing.judge(lambda: None, available)


def test_exhaustion_closes_and_replenishment_reopens():
    sources = [
        _source("L-a", "quota-a", "open"),
        _source("L-b", "quota-b", "open"),
        _source("L-c", "quota-a", "closed", "reconciliation"),
    ]
    judge = _judge(BACKED)
    availability = {("quota", "quota-a"): 0, ("quota", "quota-b"): 12}
    assert stale_open_listing_ids(sources, availability=availability, judge=judge) == ["L-a"]
    assert reopenable_listing_ids(sources, availability=availability, judge=judge) == []

    availability = {("quota", "quota-a"): 3, ("quota", "quota-b"): 12}
    assert stale_open_listing_ids(sources, availability=availability, judge=judge) == []
    assert reopenable_listing_ids(sources, availability=availability, judge=judge) == ["L-c"]


def test_only_what_reconciliation_closed_reopens():
    sources = [
        _source("L-seller", "quota-a", "closed", "seller"),
        _source("L-quota", "quota-a", "closed", "reconciliation"),
    ]
    assert reopenable_listing_ids(
        sources, availability={("quota", "quota-a"): 5}, judge=_judge(BACKED)
    ) == ["L-quota"]


def test_unknown_availability_closes_and_reopens_nothing_and_a_missing_resource_closes():
    sources = [_source("L-a", "quota-a", "open")]
    judge = _judge(BACKED)
    assert stale_open_listing_ids(sources, availability=None, judge=judge) == []
    assert reopenable_listing_ids(sources, availability=None, judge=judge) == []
    assert stale_open_listing_ids(sources, availability={}, judge=judge) == ["L-a"]


def test_availability_closes_no_listing_its_backing_does_not_bound():
    sources = [_source("L-a", "quota-a", "open")]
    assert stale_open_listing_ids(sources, availability={}, judge=_judge(UNBACKED)) == []


# The source check


class _Repository:
    """A storefront's stored listing and its durable binding."""

    def __init__(self, listing_resource):
        self.listing_resource = listing_resource
        self.durable = prepare_listing_binding(
            EXAMPLE,
            listing_id="L-1",
            site_id="quota",
            listing_resource={"product": "alpha", "quota": "quota-a"},
            pool=POOL,
            domain=DOMAIN,
        )

    async def load_listing_binding(self, *, listing_id):
        return self.durable

    async def load_listing(self, *, listing_id):
        return {"listing_id": listing_id, "listing_resource": json.dumps(self.listing_resource)}


class _Site:
    def __init__(self, available=5):
        self.available = available

    async def resource_pool_projection(self):
        return {"resource_pools": _pools()}

    async def snapshot(self):
        return [{"resource_id": "quota-a", "available_units": self.available}]


class _Capacity:
    def __init__(self, site):
        self._site = site

    def site(self, site_id):
        if site_id != "quota":
            raise KeyError(site_id)
        return self._site


async def _check(listing_resource, site=None):
    check = build_listing_source_check(EXAMPLE, lambda _repository: _Capacity(site or _Site()))
    return await check(_Repository(listing_resource), "L-1")


async def test_a_listing_matching_its_binding_and_pool_matches():
    assert (await _check({"product": "alpha", "quota": "quota-a"})).outcome == "matches"


async def test_a_listing_naming_no_quota_resource_is_refused_before_acceptance():
    verdict = await _check({"product": "alpha"})
    assert verdict.outcome == "declared_mismatch"
    assert "names no quota resource" in verdict.reason


async def test_a_listing_naming_another_quota_resource_than_its_binding_is_refused():
    verdict = await _check({"product": "alpha", "quota": "quota-b"})
    assert verdict.outcome == "declared_mismatch"
    assert "other than its binding" in verdict.reason


async def test_exhausted_quota_is_unavailable():
    verdict = await _check({"product": "alpha", "quota": "quota-a"}, _Site(available=0))
    assert verdict.outcome == "unavailable"


# Routes


def _route_pools(member: dict, *, pool_id: str = "default") -> list[dict]:
    pools = _pools(pool_id=pool_id)
    pools[0]["resources"] = [{"physical_resource_id": "route-a", **member}]
    return pools


def _view(product: str = "alpha") -> dict:
    return {"publication_views": {VIEW_KIND: {"kind": VIEW_KIND, "product": product}}}


def _route_source(*, schema_version: int = 2, service_identity: str | None = "alpha") -> BoundQuotaSource:
    return BoundQuotaSource(
        publication_binding(
            capacity_backing=BACKED.label, site_id="quota", offering_mode="example", source_id="route-a"
        ),
        "default",
        schema_version=schema_version,
        service_identity=service_identity,
    )


def test_a_route_binding_records_the_route_and_its_offers_identity_under_the_second_envelope_version():
    binding = prepare_route_listing_binding(
        ROUTED,
        listing_id="L-1",
        site_id="quota",
        pool=POOL,
        resource_id="route-a",
        service_identity="alpha",
        domain=ROUTED_DOMAIN,
    )

    envelope = json.loads(binding.source_envelope_json)
    assert (envelope["kind"], envelope["schema_version"]) == ("example.quota-listing.v1", 2)
    assert (binding.physical_resource_id, binding.pool_id) == ("route-a", "default")
    assert binding.derivation_key == route_derivation_key(
        ROUTED, ROUTED_DOMAIN, site_id="quota", pool_id="default", resource_id="route-a", service_identity="alpha"
    )


def test_a_routes_derivation_identity_is_its_site_pool_route_and_offer():
    def key(**changed) -> str:
        identity = {"site_id": "quota", "pool_id": "default", "resource_id": "route-a", "service_identity": "alpha"}
        return route_derivation_key(ROUTED, ROUTED_DOMAIN, **{**identity, **changed})

    assert len({key(), key(site_id="other"), key(pool_id="other"), key(resource_id="route-b"), key(service_identity="beta")}) == 5


def test_a_projected_member_is_read_with_its_own_enablement_and_its_domains_view():
    pools = [
        {
            "pool_id": "default",
            "resources": [
                {"physical_resource_id": "route-a", "enabled": True, **_view()},
                {"physical_resource_id": "route-off", "enabled": False, **_view("beta")},
                {"physical_resource_id": "plain", "enabled": True, "publication_views": {"other.v1": {"product": "x"}}},
                {"physical_resource_id": "broken", "enabled": True, "publication_view_problems": {VIEW_KIND: ["bad"]}},
                {"physical_resource_id": "unstated", **_view("gamma")},
            ],
        }
    ]

    routes = {route.resource_id: route for route in projected_routes(ROUTED.route_publication, pools)}

    assert {name: (route.publishable, route.service_identity) for name, route in routes.items()} == {
        "route-a": (True, "alpha"),
        "route-off": (False, "beta"),
        "plain": (False, None),
        "broken": (False, None),
        "unstated": (False, "gamma"),
    }
    assert routes["broken"].view_problems == ("bad",)


@pytest.mark.parametrize(
    ("member", "reason"),
    [
        ({"enabled": True, **_view()}, None),
        ({"enabled": False, **_view()}, ROUTE_WITHDRAWN),
        ({"enabled": True}, ROUTE_WITHDRAWN),
        ({"enabled": True, **_view("beta")}, ROUTE_WITHDRAWN),
        ({"enabled": True, "publication_view_problems": {VIEW_KIND: ["bad"]}}, ROUTE_UNREADABLE),
        ({"enabled": False, "publication_view_problems": {VIEW_KIND: ["bad"]}}, ROUTE_WITHDRAWN),
    ],
)
def test_a_derived_listing_is_judged_against_its_route_as_projected(member, reason):
    verdict = route_source_verdict(ROUTED, _route_pools(member), _route_source())

    assert (verdict.reason if verdict is not None else None) == reason


def test_a_route_absent_from_the_listings_pool_is_withdrawn():
    verdict = route_source_verdict(
        ROUTED, _route_pools({"enabled": True, **_view()}, pool_id="other"), _route_source()
    )

    assert verdict.reason == ROUTE_WITHDRAWN


def test_a_listing_bound_before_routes_is_never_supported_where_listings_derive_from_routes():
    pools = _route_pools({"enabled": True, **_view()})
    earlier = _route_source(schema_version=1, service_identity=None)

    assert route_source_verdict(ROUTED, pools, earlier).reason == BOUND_BEFORE_ROUTES
    assert route_source_verdict(EXAMPLE, pools, earlier) is None
