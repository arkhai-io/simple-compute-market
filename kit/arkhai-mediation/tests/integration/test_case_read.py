"""Case GETs preserve protection outcomes at the HTTP contract boundary."""

import asyncio
from copy import deepcopy
import json

import httpx
import pytest

from market_arkhai_mediation.client import MediationProtocolError
from market_arkhai_mediation.contract import vectors, wire
from market_arkhai_mediation.models import ReadAfter
from .test_adapter import Scenario


def test_case_read_accepts_the_authority_outcome_envelope():
    async def drive():
        s = Scenario()
        case = deepcopy(s.peer.data["filing"]["answer"]["case"])
        expected = {"status": "accepted", "case": case}
        await s.client.close()
        s = Scenario(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=expected)))
        try:
            result = await s.client.case(case["case_ref"], agreement=case["agreement"], transaction=case["transaction"])
            assert wire(result) == expected
        finally:
            await s.client.close()
    asyncio.run(drive())


@pytest.mark.parametrize("status,mismatch", [
    ("accepted", None), ("accepted", "case_ref"),
    ("accepted", "agreement"), ("accepted", "transaction"),
    ("pending", None), ("pending", "case_ref"),
])
def test_case_read_preserves_pending_and_checks_bindings(status, mismatch):
    async def drive():
        seed = Scenario()
        case = deepcopy(seed.peer.data["filing"]["answer"]["case"])
        await seed.client.close()
        answer = {"status": status, "case": deepcopy(case)} if status == "accepted" else {
            "status": "pending", "case_ref": case["case_ref"],
        }
        if mismatch:
            target = answer["case"] if status == "accepted" else answer
            target[mismatch] = "different-case" if mismatch == "case_ref" else "f" * 64
        s = Scenario(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=answer)))
        try:
            if mismatch:
                with pytest.raises(MediationProtocolError, match="another"):
                    await s.client.case(case["case_ref"], agreement=case["agreement"], transaction=case["transaction"])
            else:
                result = await s.client.case(case["case_ref"], agreement=case["agreement"], transaction=case["transaction"])
                assert wire(result) == answer
        finally:
            await s.client.close()
    asyncio.run(drive())


@pytest.mark.parametrize("malformation", ["bare", "extra", "unknown_status"])
def test_case_read_rejects_malformed_outcomes(malformation):
    async def drive():
        seed = Scenario()
        case = deepcopy(seed.peer.data["filing"]["answer"]["case"])
        await seed.client.close()
        answer = {"status": "accepted", "case": case}
        if malformation == "bare":
            answer = case
        elif malformation == "extra":
            answer["unexpected"] = True
        else:
            answer["status"] = "ready"
        s = Scenario(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=answer)))
        try:
            with pytest.raises(MediationProtocolError, match="violates its contract"):
                await s.client.case(case["case_ref"], agreement=case["agreement"], transaction=case["transaction"])
        finally:
            await s.client.close()
    asyncio.run(drive())


def test_a_ruling_by_an_adjudicator_reads_with_its_id_and_key():
    """The record names who ruled, and the outcome projects as an operator's does."""
    adjudicator = {"id": "contested-payer-end", "key": vectors()["keys"]["record_key"]}
    outcome = [
        {"id": "end-fixture", "state": "applied", "effect": {"kind": "end_delivery", "at": 1800001800}},
        {"id": "effect-fixture", "state": "applied",
         "effect": {"kind": "reverse", "part": 0, "amount": "1"}},
    ]

    async def ruled_by(adjudicator):
        s = Scenario()
        try:
            filed = await s.file()
            s.peer.decide(filed.filing.case_ref, outcome, adjudicator=adjudicator)
            page = await s.client.read_record(ReadAfter.model_validate({
                "agreement": s.adapter.agreement_digest, "after": 0, "limit": 1000,
            }), transaction=s.binding.commitment_ref)
            return [wire(signed)["entry"] for signed in page.entries], await s.adapter.read()
        finally:
            await s.client.close()

    entries, view = asyncio.run(ruled_by(adjudicator))
    ruled, closed = entries[1:]
    assert (ruled["kind"], ruled["basis"], ruled["adjudicator"]) == ("ruled", "adjudicator", adjudicator)
    assert (closed["kind"], closed["basis"]) == ("closed", "adjudicator")
    assert view.outcome.status == "accepted"
    assert json.loads(view.disputes[1].items[0].body)["entry"] == ruled

    _, operators = asyncio.run(ruled_by(None))
    assert view.cases == operators.cases
    assert [event.outcome for event in view.disputes] == [event.outcome for event in operators.disputes]
