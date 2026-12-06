"""The resource-pool projection an authority serves: a route's served facts as its publication view.

Library integration: the inventory hook over a migrated database and the real
site ledger, read through the site kit's projection service as its router reads it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from market_site.projections import SiteProjectionService

from arkhai_api_authority import load_pool_directory, route_resource_inventory

from tests.integration.profiles import PROFILE
from tests.integration.route_authority import Authority, compose, route

ADDRESS = "https://api.provider.example"


@pytest.fixture
def authority(tmp_path: Path) -> Authority:
    return compose(tmp_path)


def projected(authority: Authority) -> dict[str, dict]:
    """The resource-pool projection's rows, by resource."""
    service = SiteProjectionService(
        authority.ledger,
        resource_inventory=lambda: route_resource_inventory(authority.session_factory, authority.ledger, PROFILE),
        pool_directory=lambda: load_pool_directory(authority.session_factory),
    )
    _, pools = service.resource_pools()
    assert ADDRESS not in json.dumps(pools)
    return {row["physical_resource_id"]: row for pool in pools for row in pool["resources"]}


def test_a_routes_row_carries_its_view_no_attribute_repeating_it_and_no_address(authority: Authority):
    authority.routes.register(route(base_url=ADDRESS))

    row = projected(authority)["weather"]

    assert row["publication_views"] == {"example.v1": {"kind": "example.v1", "service": "weather"}}
    assert row["attributes"] == {}
    assert (row["enabled"], row["capacity"], row["available"]) == (True, {"units": 100}, {"units": 100})
    assert "publication_view_problems" not in row


def test_a_withdrawn_route_keeps_its_view_and_projects_its_own_enabled(authority: Authority):
    authority.routes.register(route(enabled=False))

    row = projected(authority)["weather"]

    assert row["enabled"] is False
    assert row["publication_views"] == {"example.v1": {"kind": "example.v1", "service": "weather"}}


def test_a_declaration_no_route_registered_is_projected_as_the_site_projects_it(authority: Authority):
    authority.routes.register(route())
    attributes = {"service": "weather-api", "api_resource": {"kind": "example.v1", "service": "other"}}
    authority.ledger.register_resource(
        resource_id="declared-only", pool_id="default", total_units=10,
        resource_type=PROFILE.offering_mode, attributes=attributes,
    )
    authority.ledger.register_resource(
        resource_id="declared-off", pool_id="default", total_units=10,
        resource_type=PROFILE.offering_mode, enabled=False,
    )

    rows = projected(authority)

    assert rows["declared-only"]["attributes"] == attributes
    assert (rows["declared-only"]["enabled"], rows["declared-off"]["enabled"]) == (True, False)
    for resource_id in ("declared-only", "declared-off"):
        assert "publication_views" not in rows[resource_id]
        assert "publication_view_problems" not in rows[resource_id]


def test_a_route_whose_block_cannot_be_read_projects_the_views_problem(authority: Authority):
    authority.routes.register(route())
    # The site's capacity declaration replaces a route's declaration whole.
    authority.ledger.register_resource(
        resource_id="weather", pool_id="default", total_units=100, resource_type=PROFILE.offering_mode,
        attributes={"api_resource": {"kind": "example.v1"}, "region": "eu"},
    )

    row = projected(authority)["weather"]

    assert "publication_views" not in row
    assert list(row["publication_view_problems"]) == ["example.v1"]
    assert "service" in row["publication_view_problems"]["example.v1"][0]
    assert row["attributes"] == {"region": "eu"}


def test_a_route_whose_declaration_lost_its_block_projects_the_views_problem(authority: Authority):
    authority.routes.register(route())
    authority.ledger.register_resource(
        resource_id="weather", pool_id="default", total_units=100, resource_type=PROFILE.offering_mode,
    )

    row = projected(authority)["weather"]

    assert "publication_views" not in row
    assert row["publication_view_problems"]["example.v1"][0].startswith("api_resource: ")
