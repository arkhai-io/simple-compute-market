"""The address an issuance result carries: the route's, recorded with the grant.

Library integration: the key service and the route registry over a migrated
file-backed database and the real site ledger; no application.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from arkhai_api.issuance import fulfillment_id

from tests.integration.profiles import LABEL, PROFILE
from tests.integration.route_authority import Authority, compose, route

FIRST = "https://api.provider.example"
MOVED = "https://moved.provider.example"


@pytest.fixture
def authority(tmp_path: Path) -> Authority:
    composed = compose(tmp_path)
    composed.routes.register(route(base_url=FIRST))
    return composed


def issue(authority: Authority, negotiation_id: str = "neg-1", **fields) -> dict:
    return authority.issue(negotiation_id, service="weather", resource_id="weather", **fields)


def test_a_grant_over_a_route_carries_the_routes_address_and_records_it(authority: Authority):
    issued = issue(authority)

    assert issued["base_url"] == FIRST
    assert authority.rows("SELECT base_url FROM grant_addresses") == [(FIRST,)]
    assert authority.keys.get_credit_issuance(fulfillment_id(LABEL, "neg-1"))["base_url"] == FIRST


def test_a_repeat_and_a_read_return_the_recorded_address_after_the_routes_changed(authority: Authority):
    issue(authority)
    authority.routes.register(route(base_url=MOVED))

    repeated = issue(authority)

    assert (repeated["already_issued"], repeated["base_url"]) == (True, FIRST)
    assert authority.keys.get_credit_issuance(fulfillment_id(LABEL, "neg-1"))["base_url"] == FIRST
    assert issue(authority, "neg-2")["base_url"] == MOVED


def test_a_repeat_after_the_route_was_withdrawn_returns_the_recorded_result(authority: Authority):
    issued = issue(authority)
    authority.routes.register(route(base_url=FIRST, enabled=False))

    repeated = issue(authority)

    assert repeated["already_issued"] is True
    for field in ("fulfillment_id", "key_id", "balance", "request_digest", "base_url"):
        assert repeated[field] == issued[field], field


def test_a_top_up_carries_the_address_the_route_has_when_it_is_granted(authority: Authority):
    issued = issue(authority)
    authority.routes.register(route(base_url=MOVED))

    topped_up = issue(authority, "neg-2", key_id=issued["key_id"])

    assert (topped_up["balance"], topped_up["base_url"]) == (10, MOVED)
    authority.routes.register(route(base_url=FIRST))
    repeated = issue(authority, "neg-2", key_id=issued["key_id"])
    assert (repeated["already_issued"], repeated["base_url"]) == (True, MOVED)
    assert issue(authority)["base_url"] == FIRST


def test_a_resource_with_no_endpoint_record_answers_with_no_address(authority: Authority):
    authority.ledger.register_resource(
        resource_id="plain-quota", pool_id="default", total_units=10, resource_type=PROFILE.offering_mode,
    )

    issued = authority.issue("neg-plain", service="weather-api", resource_id="plain-quota")

    assert "base_url" not in issued
    assert "base_url" not in authority.issue("neg-plain", service="weather-api", resource_id="plain-quota")
    assert "base_url" not in authority.keys.get_credit_issuance(fulfillment_id(LABEL, "neg-plain"))
    assert authority.rows("SELECT COUNT(*) FROM grant_addresses") == [(0,)]
