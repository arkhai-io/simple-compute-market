"""The authority's public description is read at its root and held to the published schema."""

import asyncio
from copy import deepcopy

import httpx
import pytest

from market_arkhai_mediation.client import MediationProtocolError
from market_arkhai_mediation.contract import vectors
from market_arkhai_mediation.rule_systems import rule_system_taken
from .test_adapter import Scenario


def _describe(body, requests=None):
    async def drive():
        def answer(request):
            if requests is not None:
                requests.append(request)
            return httpx.Response(200, json=body)

        s = Scenario(transport=httpx.MockTransport(answer))
        try:
            return await s.client.describe()
        finally:
            await s.client.close()
    return asyncio.run(drive())


def test_the_published_description_is_returned_as_served():
    requests = []
    description = deepcopy(vectors()["description"])
    assert _describe(description, requests) == description
    assert [(request.method, request.url.path) for request in requests] == [("GET", "/")]


def test_the_published_description_advertises_mechanical_revisions():
    description = _describe(deepcopy(vectors()["description"]))
    taken = rule_system_taken(description, None)
    assert taken.id == description["default_rule_system"] == "mechanical-only"
    assert taken.accepted_dispute_types == ("delivery_end", "effects")
    assert taken.mechanical_rules == {"delivery_end": {
        "endorsement": "payee",
        "first_claim": "mechanical",
        "revisions": {
            "cause": "payee",
            "ended_at": "no_later_than_latest_earlier_claim",
            "ruled_after": "earlier_cases_closed_or_applied",
        },
        "premature_stop_penalty": "once_per_agreement",
    }}
    assert description["case_concurrency"]["rulings"] == "net_prior_effects"


def test_an_authority_ruling_no_revisions_is_described_without_them():
    description = deepcopy(vectors()["description"])
    mechanical = rule_system_taken(description, "mechanical-only").mechanical_rules
    del mechanical["delivery_end"]["revisions"]
    rules = rule_system_taken(_describe(description), "mechanical-only").mechanical_rules
    assert "revisions" not in rules["delivery_end"]


def test_a_default_the_description_does_not_list_is_refused():
    description = deepcopy(vectors()["description"])
    description["default_rule_system"] = "arbiter-first"
    with pytest.raises(MediationProtocolError, match="default"):
        _describe(description)


def test_a_description_the_schema_refuses_is_refused():
    description = deepcopy(vectors()["description"])
    description.pop("contact")
    with pytest.raises(MediationProtocolError):
        _describe(description)


def test_a_description_naming_another_authority_is_refused():
    description = deepcopy(vectors()["description"])
    description["dispute"]["account"] = "44444444-4444-4444-8444-444444444444"
    with pytest.raises(MediationProtocolError):
        _describe(description)
