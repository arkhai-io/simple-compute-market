"""The double's public description, as the mediation kit's client and access check read it.

The kit's client validates the description against the vendored contract and
refuses one naming another authority than it pins, so a returned description has
passed both. The access check is the one a storefront's readiness runs, over the
same app in process (``support``).
"""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import SecretStr

from market_arkhai_mediation.access_check import MediationAccessOutcome, check_mediation_access
from market_arkhai_mediation.rule_systems import rule_system_taken
from market_deal_lifecycle.configuration import DisputeCredential, DisputeEntry
from market_deal_lifecycle.terms import DisputeAuthority

from conftest import committed_authority
from support import ADJUDICATOR, ORIGIN, Lane, run

MECHANICAL_AND_CONTESTED = "mechanical-and-contested"


def _describe(lane: Lane) -> dict:
    async def describe() -> dict:
        async with lane.client("buyer") as client:
            return await client.describe()
    return run(describe())


def _check(lane: Lane, rule_system: str) -> MediationAccessOutcome:
    identity = lane.dispute.model_dump(mode="json")
    credential = DisputeCredential(
        **{key: identity[key] for key in ("interface", "origin", "account", "record_key")},
        api_key=SecretStr(lane.token("seller")))
    entry = DisputeEntry.model_validate({
        **identity, "rule_system": rule_system,
        "advertisement": committed_authority()["advertisement"]})

    async def offered(_: DisputeAuthority) -> DisputeEntry:
        return entry

    return check_mediation_access([credential], offered, ORIGIN,
                                  transport=httpx.ASGITransport(app=lane.app))


def test_the_kit_client_reads_the_fixtures_rule_systems_and_default() -> None:
    lane = Lane()

    description = _describe(lane)

    fixture = committed_authority()
    assert description["default_rule_system"] == fixture["default_rule_system"] == "default"
    assert description["rule_systems"] == fixture["rule_systems"]
    assert rule_system_taken(description, "default").chain == ()
    named = rule_system_taken(description, MECHANICAL_AND_CONTESTED)
    assert [link["id"] for link in named.chain] == ["mechanical", ADJUDICATOR["id"]]
    assert named.mechanical_rules is not None


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nobody"}],
                         ids=["no token", "an unknown token"])
def test_the_description_is_public(headers: dict[str, str]) -> None:
    lane = Lane()

    answer = lane.http.get("/", headers=headers)

    assert answer.status_code == 200
    assert answer.json() == _describe(lane)


def test_the_access_check_passes_for_the_rule_system_the_lanes_name() -> None:
    outcome = _check(Lane(), MECHANICAL_AND_CONTESTED)

    assert outcome.ok, outcome
    assert json.loads(outcome.json_line()) == {
        "check": "mediation", "outcome": "ok", "origin": ORIGIN,
        "rule_system": MECHANICAL_AND_CONTESTED, "mechanical_rules": True}


def test_the_access_check_fails_for_a_rule_system_the_double_does_not_hold() -> None:
    outcome = _check(Lane(), "mechanical-only")

    assert not outcome.ok
    assert outcome.step == "rule_system"
    assert "mechanical-only" in (outcome.detail or "")
