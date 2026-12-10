"""The address an issuance result carries, by the result versions its caller accepts.

Library integration: the key service and the route registry over a migrated
file-backed database and the real site ledger; no application.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import injected_time
import pytest
from arkhai_api.issuance import fulfillment_id
from arkhai_api_contracts.refusals import (
    RESULT_VERSION_UNSUPPORTED,
    ROUTE_NOT_REGISTERED,
    ROUTE_SERVICE_MISMATCH,
    ROUTE_UNAVAILABLE,
)

from arkhai_api_authority import IssuanceError
from arkhai_api_authority.keys_service import QUOTA_EXHAUSTED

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
    first = issue(authority, result_versions=None)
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


def plain(authority: Authority, resource_id: str = "plain-quota") -> None:
    authority.ledger.register_resource(
        resource_id=resource_id, pool_id="default", total_units=100, resource_type=PROFILE.offering_mode,
    )


def refused(call) -> str:
    with pytest.raises(IssuanceError) as refusal:
        call()
    return refusal.value.reason


def test_a_declared_resource_awaiting_its_route_is_refused_keeping_its_hold_and_granted_once_registered(
    tmp_path: Path,
):
    authority = compose(tmp_path)
    plain(authority, "weather")
    held = authority.hold("neg-1", resource_id="weather")
    before = authority.path.read_bytes()

    assert refused(lambda: issue(authority)) == ROUTE_NOT_REGISTERED
    assert authority.path.read_bytes() == before
    assert authority.ledger.get_reservation(held["capacity_reservation_id"])["state"] == "reserved"

    authority.routes.register(route(base_url=FIRST))
    issued = issue(authority)

    assert (issued["schema"], issued["base_url"], issued["already_issued"]) == (V2, FIRST, False)
    assert issued["capacity_reservation_id"] == held["capacity_reservation_id"]


def test_a_resource_with_no_declaration_is_refused_as_unavailable_and_nothing_is_granted(authority: Authority):
    before = authority.path.read_bytes()

    reason = refused(lambda: authority.issue("neg-1", service="weather", resource_id="nowhere", result_versions=BOTH))

    assert reason == ROUTE_UNAVAILABLE
    assert authority.path.read_bytes() == before


def test_a_withdrawn_route_with_no_hold_is_refused_as_unavailable(authority: Authority):
    authority.routes.register(route(base_url=FIRST, enabled=False))
    before = authority.path.read_bytes()

    assert refused(lambda: issue(authority)) == ROUTE_UNAVAILABLE
    assert authority.path.read_bytes() == before


def test_a_hold_placed_while_the_route_was_enabled_commits_after_it_is_withdrawn(authority: Authority):
    held = authority.hold("neg-1", resource_id="weather")
    authority.routes.register(route(base_url=FIRST, enabled=False))

    issued = issue(authority)

    assert (issued["schema"], issued["base_url"], issued["balance"]) == (V2, FIRST, 5)
    assert issued["capacity_reservation_id"] == held["capacity_reservation_id"]
    assert authority.ledger.get_reservation(held["capacity_reservation_id"])["state"] == "leased"


def test_a_request_naming_another_service_than_the_routes_is_refused_and_no_key_is_changed(authority: Authority):
    before = authority.path.read_bytes()

    reason = refused(
        lambda: authority.issue("neg-1", service="forecast", resource_id="weather", result_versions=BOTH)
    )

    assert reason == ROUTE_SERVICE_MISMATCH
    assert authority.path.read_bytes() == before


def test_a_top_up_naming_another_service_is_refused_as_a_service_mismatch_not_out_of_scope(authority: Authority):
    issued = issue(authority)
    before = authority.path.read_bytes()

    reason = refused(lambda: authority.issue(
        "neg-2", service="forecast", resource_id="weather", key_id=issued["key_id"], result_versions=BOTH,
    ))

    assert reason == ROUTE_SERVICE_MISMATCH
    assert authority.path.read_bytes() == before


@pytest.mark.parametrize("result_versions", [None, [1]])
@pytest.mark.parametrize("state", ["awaiting", "withdrawn", "another service"])
def test_a_caller_naming_no_second_version_meets_none_of_the_route_refusals(
    tmp_path: Path, result_versions, state
):
    authority = compose(tmp_path)
    if state == "awaiting":
        plain(authority, "weather")
    else:
        authority.routes.register(route(base_url=FIRST, enabled=state != "withdrawn"))
    service = "forecast" if state == "another service" else "weather"

    def purchase() -> dict:
        return authority.issue("neg-1", service=service, resource_id="weather", result_versions=result_versions)

    if state == "withdrawn":
        # Such a caller is not judged as a route, and a declaration not
        # enabled offers no quota.
        assert refused(purchase) == QUOTA_EXHAUSTED
        return
    issued = purchase()
    assert issued["schema"] == V1 and "base_url" not in issued
    assert authority.rows("SELECT COUNT(*) FROM grant_addresses") == [(0,)]


def test_a_repeat_of_a_grant_with_no_recorded_address_before_its_route_is_registered_changes_nothing(
    tmp_path: Path,
):
    authority = compose(tmp_path)
    plain(authority, "weather")
    first = issue(authority, result_versions=None)
    before = authority.path.read_bytes()

    assert refused(lambda: issue(authority)) == ROUTE_NOT_REGISTERED
    assert authority.path.read_bytes() == before

    authority.routes.register(route(base_url=FIRST))
    repeated = issue(authority)
    assert (repeated["schema"], repeated["base_url"], repeated["key_id"]) == (V2, FIRST, first["key_id"])


def test_a_repeat_of_a_grant_with_no_recorded_address_after_its_route_was_withdrawn_is_answered_its_address(
    authority: Authority,
):
    first = issue(authority, result_versions=None)
    authority.routes.register(route(base_url=MOVED, enabled=False))

    repeated = issue(authority)

    assert (repeated["already_issued"], repeated["base_url"], repeated["key_id"]) == (True, MOVED, first["key_id"])
    assert authority.rows("SELECT base_url FROM grant_addresses") == [(MOVED,)]


@pytest.mark.parametrize("named", [[3], [0, 7]])
def test_a_request_and_a_read_naming_no_supported_version_are_refused_with_nothing_written(
    authority: Authority, named
):
    before = authority.path.read_bytes()

    with pytest.raises(IssuanceError) as refused:
        issue(authority, result_versions=named)
    assert refused.value.reason == RESULT_VERSION_UNSUPPORTED and "1, 2" in refused.value.message
    if named == [3]:
        assert "upgrade the issuing service" in refused.value.message
    else:
        assert "upgrade" not in refused.value.message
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


def test_a_withdrawn_route_whose_purchase_holds_quota_on_another_resource_is_unavailable(authority: Authority):
    plain(authority, "other")
    authority.hold("neg-1", resource_id="other")
    authority.routes.register(route(base_url=FIRST, enabled=False))

    assert refused(lambda: issue(authority)) == ROUTE_UNAVAILABLE


def test_a_route_whose_stored_block_its_domain_cannot_read_serves_no_service(authority: Authority):
    authority.set_attributes("weather", {"api_resource": {"kind": "example.v1"}})
    before = authority.path.read_bytes()

    assert refused(lambda: issue(authority)) == ROUTE_SERVICE_MISMATCH
    assert authority.path.read_bytes() == before


@pytest.fixture
def clock():
    before = injected_time.installed()
    yield injected_time.install(injected_time.InjectedTime(start=1_800_000_000))
    injected_time.install(before)


def _at(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat()


def test_the_last_issuance_answered_with_no_address_is_read_from_the_grants(authority: Authority, clock):
    assert authority.keys.last_unaddressed_issuance_at() is None

    issue(authority, "neg-v2")
    assert authority.keys.last_unaddressed_issuance_at() is None

    issue(authority, "neg-v1", result_versions=None)
    clock.set(1_800_000_600)
    issue(authority, "neg-later-v2")
    assert authority.keys.last_unaddressed_issuance_at() == _at(1_800_000_000)

    issue(authority, "neg-v1-later", result_versions=[1])
    assert authority.keys.last_unaddressed_issuance_at() == _at(1_800_000_600)


def test_a_repeat_that_records_an_address_leaves_no_issuance_answered_without_one(authority: Authority, clock):
    issue(authority, result_versions=None)
    assert authority.keys.last_unaddressed_issuance_at() == _at(1_800_000_000)

    issue(authority)

    assert authority.keys.last_unaddressed_issuance_at() is None


def test_an_adjustment_is_no_issuance(authority: Authority, clock):
    issued = issue(authority)

    authority.keys.adjust(key_id=issued["key_id"], delta=3, reason="goodwill")

    assert authority.keys.last_unaddressed_issuance_at() is None
