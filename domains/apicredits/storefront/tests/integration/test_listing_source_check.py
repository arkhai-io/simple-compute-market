"""An API-credit listing is rechecked against its own source.

External boundary: a real SQLite repository holding the listing and its
binding derived from the route ``svc-quota``; the credits site is a fake
answering its pool projection, which carries that route, and its quota
snapshot.
"""

from __future__ import annotations

import json

import pytest

from arkhai_api_selling.quota_listing import build_listing_source_check

from apicredits_storefront.container import SELLING_CONTRIBUTIONS
from tests.credit_routes import pool_projection, route_member
from tests.integration.credit_negotiation import SERVICE, FakeCapacity


class _Site(FakeCapacity):
    def __init__(
        self,
        *,
        available=100,
        backing="backed",
        advertised=("api_credits",),
        pool_id="default",
        route_enabled=True,
        service=SERVICE,
    ):
        super().__init__(available)
        self.backing = backing
        self.pool_id = pool_id
        self.advertised = tuple(advertised)
        self.route_enabled = route_enabled
        self.service = service
        self.reachable = True

    async def resource_pool_projection(self):
        if not self.reachable:
            raise ConnectionError("site unreachable")
        return pool_projection(
            [
                route_member(
                    "svc-quota",
                    self.service,
                    units=self.available,
                    enabled=self.route_enabled,
                )
            ],
            pool_id=self.pool_id,
            backing=self.backing,
            advertised=self.advertised,
        )


async def _check(db, site):
    return await build_listing_source_check(
        SELLING_CONTRIBUTIONS, lambda _repository: site
    )(db, "L-tok")


async def test_an_unchanged_source_matches(db):
    assert (await _check(db, _Site())).outcome == "matches"


async def test_a_pool_that_stops_advertising_api_credits_is_a_declared_mismatch(db):
    verdict = await _check(db, _Site(advertised=("vm",)))

    assert verdict.outcome == "declared_mismatch"


async def test_a_route_registered_as_not_enabled_is_a_declared_mismatch(db):
    """The route is withdrawn: its listing is refused whatever quota remains."""
    verdict = await _check(db, _Site(route_enabled=False))

    assert verdict.outcome == "declared_mismatch"
    assert "is not enabled" in verdict.reason


async def test_a_route_serving_another_service_is_a_declared_mismatch(db):
    verdict = await _check(db, _Site(service="Another Service"))

    assert verdict.outcome == "declared_mismatch"
    assert "serves another service" in verdict.reason


async def test_exhausted_quota_is_unavailable(db):
    verdict = await _check(db, _Site(available=0))

    assert verdict.outcome == "unavailable"


async def test_an_unreachable_site_is_unverifiable(db):
    site = _Site()
    site.reachable = False

    assert (await _check(db, site)).outcome == "unverifiable"


async def test_a_pool_declaring_the_opposite_backing_is_a_declared_mismatch(db):
    verdict = await _check(db, _Site(backing="unbacked"))

    assert verdict.outcome == "declared_mismatch"
    assert verdict.differing_fields == ("capacity_backing",)


async def test_a_resource_moved_to_another_pool_is_a_declared_mismatch(db):
    """The other pool declares the same backing and advertises API credits; the
    listing still no longer represents the source it was bound to."""
    verdict = await _check(db, _Site(pool_id="other"))

    assert verdict.outcome == "declared_mismatch"
    assert "no longer in its pool 'default'" in verdict.reason


@pytest.mark.parametrize("site_id", ["elsewhere"])
async def test_an_unconfigured_site_is_unverifiable(db, site_id):
    site = _Site()
    site.site_names = [site_id]

    assert (await _check(db, site)).outcome == "unverifiable"


async def test_a_listing_naming_another_quota_resource_than_its_binding_is_a_declared_mismatch(db):
    """Issuance reads the listing the Agreement names; one whose resource no
    longer matches the resource its binding pinned is refused before any
    seller decision or acceptance."""
    stored = (await db.load_listing(listing_id="L-tok"))["listing_resource"]
    resource = json.loads(stored) if isinstance(stored, str) else dict(stored)
    await db.update_listing(
        listing_id="L-tok",
        listing_resource={**resource, "resource_id": "other-quota"},
    )

    verdict = await _check(db, _Site())

    assert verdict.outcome == "declared_mismatch"
    assert "other than its binding" in verdict.reason
