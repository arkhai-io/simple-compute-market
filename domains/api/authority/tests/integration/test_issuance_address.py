"""The address an issuance result carries, by the result versions its caller accepts.

Library integration: the key service and the route registry over a migrated
file-backed database and the real site ledger; no application.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from arkhai_api.issuance import fulfillment_id
from arkhai_api_contracts.refusals import RESULT_VERSION_UNSUPPORTED

from arkhai_api_authority import IssuanceError

from tests.integration.profiles import LABEL, PROFILE
from tests.integration.route_authority import Authority, compose, route

FIRST = "https://api.provider.example"
MOVED = "https://moved.provider.example"
V1 = LABEL.issuance_result_schema
V2 = LABEL.addressed_issuance_result_schema
BOTH = [1, 2]


@pytest.fixture
def authority(tmp_path: Path) -> Authority:
    composed = compose(tmp_path)
    composed.routes.register(route(base_url=FIRST))
    return composed


def issue(authority: Authority, negotiation_id: str = "neg-1", *, result_versions=BOTH, **fields) -> dict:
    return authority.issue(
        negotiation_id, service="weather", resource_id="weather", result_versions=result_versions, **fields
    )


def read(authority: Authority, negotiation_id: str = "neg-1", result_versions=BOTH) -> dict:
    return authority.keys.get_credit_issuance(fulfillment_id(LABEL, negotiation_id), result_versions=result_versions)


def test_a_caller_accepting_the_second_version_is_answered_the_routes_address_recorded_with_the_grant(
    authority: Authority,
):
    issued = issue(authority)

    assert (issued["schema"], issued["base_url"]) == (V2, FIRST)
    assert authority.rows("SELECT base_url FROM grant_addresses") == [(FIRST,)]
    assert (read(authority)["schema"], read(authority)["base_url"]) == (V2, FIRST)


@pytest.mark.parametrize("result_versions", [None, [1]])
def test_a_caller_naming_no_second_version_is_issued_and_answered_as_before_routes(
    authority: Authority, result_versions
):
    issued = issue(authority, result_versions=result_versions)
    repeated = issue(authority, result_versions=result_versions)

    for answer in (issued, repeated, read(authority, result_versions=None), read(authority, result_versions=[1])):
        assert answer["schema"] == V1 and "base_url" not in answer
    assert (issued["balance"], repeated["already_issued"]) == (5, True)
    assert authority.rows("SELECT COUNT(*) FROM grant_addresses") == [(0,)]


def test_a_recorded_address_is_withheld_from_a_caller_that_does_not_accept_it(authority: Authority):
    issue(authority)

    repeated = issue(authority, result_versions=None)

    assert repeated["schema"] == V1 and "base_url" not in repeated
    assert "base_url" not in read(authority, result_versions=None)


def test_a_repeat_and_a_read_return_the_recorded_address_after_the_routes_changed(authority: Authority):
    issue(authority)
    authority.routes.register(route(base_url=MOVED))

    repeated = issue(authority)

    assert (repeated["already_issued"], repeated["schema"], repeated["base_url"]) == (True, V2, FIRST)
    assert read(authority)["base_url"] == FIRST
    assert issue(authority, "neg-2")["base_url"] == MOVED


def test_a_repeat_after_the_route_was_withdrawn_returns_the_recorded_result(authority: Authority):
    issued = issue(authority)
    authority.routes.register(route(base_url=FIRST, enabled=False))

    repeated = issue(authority)

    assert repeated["already_issued"] is True
    for field in ("schema", "fulfillment_id", "key_id", "balance", "request_digest", "base_url"):
        assert repeated[field] == issued[field], field


def test_a_repeat_of_a_grant_with_no_recorded_address_records_and_returns_the_routes(authority: Authority):
    issued = issue(authority, result_versions=None)
    assert "base_url" not in read(authority)
    authority.routes.register(route(base_url=MOVED))

    repeated = issue(authority)

    assert (repeated["already_issued"], repeated["schema"], repeated["base_url"]) == (True, V2, MOVED)
    assert (repeated["key_id"], repeated["balance"]) == (issued["key_id"], 5)
    assert authority.rows("SELECT base_url FROM grant_addresses") == [(MOVED,)]
    authority.routes.register(route(base_url=FIRST))
    assert issue(authority)["base_url"] == MOVED


def test_a_grant_made_before_its_resource_was_a_route_is_repeated_with_the_routes_address(tmp_path: Path):
    authority = compose(tmp_path)
    authority.ledger.register_resource(
        resource_id="weather", pool_id="default", total_units=100, resource_type=PROFILE.offering_mode,
    )
    first = issue(authority)
    assert first["schema"] == V1 and "base_url" not in first

    authority.routes.register(route(base_url=FIRST))
    repeated = issue(authority)

    assert (repeated["schema"], repeated["base_url"], repeated["key_id"]) == (V2, FIRST, first["key_id"])


def test_a_top_up_carries_the_address_the_route_has_when_it_is_granted(authority: Authority):
    issued = issue(authority)
    authority.routes.register(route(base_url=MOVED))

    topped_up = issue(authority, "neg-2", key_id=issued["key_id"])

    assert (topped_up["balance"], topped_up["base_url"]) == (10, MOVED)
    authority.routes.register(route(base_url=FIRST))
    repeated = issue(authority, "neg-2", key_id=issued["key_id"])
    assert (repeated["already_issued"], repeated["base_url"]) == (True, MOVED)
    assert issue(authority)["base_url"] == FIRST


def test_a_resource_with_no_endpoint_record_is_answered_the_first_version(authority: Authority):
    authority.ledger.register_resource(
        resource_id="plain-quota", pool_id="default", total_units=10, resource_type=PROFILE.offering_mode,
    )

    def plain() -> dict:
        return authority.issue("neg-plain", service="weather-api", resource_id="plain-quota", result_versions=BOTH)

    for answer in (plain(), plain(), read(authority, "neg-plain")):
        assert answer["schema"] == V1 and "base_url" not in answer
    assert authority.rows("SELECT COUNT(*) FROM grant_addresses") == [(0,)]


@pytest.mark.parametrize("named", [[3], [0, 7]])
def test_a_request_and_a_read_naming_no_supported_version_are_refused_with_nothing_written(
    authority: Authority, named
):
    before = authority.path.read_bytes()

    with pytest.raises(IssuanceError) as refused:
        issue(authority, result_versions=named)
    assert refused.value.reason == RESULT_VERSION_UNSUPPORTED and "1, 2" in refused.value.message
    assert authority.path.read_bytes() == before

    issue(authority)
    granted = authority.path.read_bytes()
    with pytest.raises(IssuanceError) as refused:
        read(authority, result_versions=named)
    assert refused.value.reason == RESULT_VERSION_UNSUPPORTED
    with pytest.raises(IssuanceError):
        issue(authority, result_versions=named)
    assert authority.path.read_bytes() == granted


@pytest.mark.parametrize(("named", "schema"), [([2, 3], V2), ([1, 3], V1), ([1, 2], V2), ([2, 1], V2), ([2], V2)])
def test_the_highest_supported_version_named_is_answered_for_a_request_and_a_read(
    authority: Authority, named, schema
):
    issued = issue(authority, result_versions=named)

    assert issued["schema"] == read(authority, result_versions=named)["schema"] == schema
    assert ("base_url" in issued) == (schema == V2)


def test_a_caller_naming_both_versions_is_judged_as_one_naming_the_later_alone(authority: Authority):
    both, later = issue(authority, "neg-both", result_versions=[1, 2]), issue(authority, "neg-later", result_versions=[2])

    assert (both["schema"], both["base_url"]) == (later["schema"], later["base_url"]) == (V2, FIRST)
    assert authority.rows("SELECT COUNT(*) FROM grant_addresses") == [(2,)]
