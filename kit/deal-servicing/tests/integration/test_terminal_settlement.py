"""A settlement worker's terminal report reaches end service through one step.

Library integration: real SQLite under the storefront chain's tables, the end
journal over it, and the kit's terminal-settlement step composed with a test
classifier holding the compute family's rule and a recording physical end. The
rig's deal starts at 100 and its Agreement ends at 1000.
"""

import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from market_deal_servicing import (
    Classification, DeliveryRecord, EndSession, FinalRequest, TerminalSettlement,
)
from market_deal_servicing.evidence import transaction

TERM_END = 1000


def family_rule(outcome, *, at, term_end):
    """The compute family's rule: an uncollected outcome is classified as a
    payment ``terms`` stop is; anything else ends nothing."""
    if outcome not in {"expired", "reclaimed", "failed"}:
        return None
    return "terms" if at >= term_end else "exhaustion"


def obligation(ref="obl-1", agreement="deal", *, collection="pending", reclaim="pending"):
    """The fields of the worker's obligation record the step reads."""
    return SimpleNamespace(
        obligation_ref=ref, agreement_ref=agreement, collection_state=collection, reclaim_state=reclaim,
    )


@pytest.fixture
def step(rig):
    physical = AsyncMock()
    rig["drive_physical"] = physical
    return TerminalSettlement(
        rig["path"], classify=family_rule, drive_physical=physical, clock=lambda: rig["clock"][0],
    )


def journal(rig):
    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        requests = {request.source_ref: request for request in end.requests("deal")}
        return (
            requests, {ref: end.classification("deal", ref) for ref in requests}, end.selected_end("deal"),
            [intent for intent in end.intents("deal") if intent.kind == "filing"],
        )


async def test_an_escrow_failing_before_the_agreement_s_end_ends_delivery_as_exhaustion(rig, step):
    rig["clock"][0] = 400

    await step(obligation(), "failed", "no attestation for the escrow")

    requests, classifications, selected, filings = journal(rig)
    request = requests["settlement-terminal:obl-1"]
    assert (request.ended_at, request.observed_at) == (400, 400)
    assert (request.cause, request.source, request.evidence_refs) == ("settlement_failed", "settlement", ["obl-1"])
    assert classifications["settlement-terminal:obl-1"] == Classification(kind="exhaustion", evidence_refs=["obl-1"])
    assert selected == request
    assert filings == []
    rig["drive_physical"].assert_awaited_once_with("deal")


async def test_an_escrow_expiring_uncollected_is_the_term_end_and_the_term_end_still_governs(rig, step):
    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        end.record_end(FinalRequest(
            negotiation_id="deal", source_ref="term-end", ended_at=TERM_END, observed_at=TERM_END,
            actor=end.read("deal").seller, cause="terms", source="agreement", evidence_refs=["commitment"],
        ), now=TERM_END, classification=Classification(kind="terms", evidence_refs=["commitment"]))
    rig["clock"][0] = TERM_END + 50

    await step(obligation(), "expired", None)

    requests, classifications, selected, _ = journal(rig)
    assert classifications["settlement-terminal:obl-1"].kind == "terms"
    assert requests["settlement-terminal:obl-1"].ended_at == TERM_END + 50
    assert selected.source_ref == "term-end"


@pytest.mark.parametrize("outcome", ["manual_required", "collected"])
async def test_an_unreadable_escrow_or_a_paid_seller_ends_nothing(rig, step, caplog, outcome):
    rig["clock"][0] = 400
    with caplog.at_level(logging.WARNING):
        await step(obligation(), outcome, "revoked attestation")

    assert journal(rig)[0] == {}
    rig["drive_physical"].assert_not_awaited()
    assert caplog.text == ""


@pytest.mark.parametrize("outcome", ["terminal", "ready"])
async def test_a_collection_reported_as_a_generic_terminal_state_is_collected(rig, step, caplog, outcome):
    rig["clock"][0] = 400
    with caplog.at_level(logging.WARNING):
        await step(obligation(collection="succeeded"), outcome, None)

    assert journal(rig)[0] == {}
    rig["drive_physical"].assert_not_awaited()
    assert caplog.text == ""


async def test_a_reclaim_reported_as_a_generic_terminal_state_is_reclaimed(rig, step):
    rig["clock"][0] = TERM_END + 10

    await step(obligation(reclaim="succeeded"), "terminal", None)

    requests, classifications, _, _ = journal(rig)
    assert requests["settlement-terminal:obl-1"].cause == "settlement_reclaimed"
    assert classifications["settlement-terminal:obl-1"].kind == "terms"


@pytest.mark.parametrize(("record", "outcome"), [
    (obligation(), "terminal"),
    (obligation(), "worker error text"),
    (obligation(agreement=None), "failed"),
    (obligation(ref=None), "failed"),
    (obligation(agreement=None, collection="succeeded"), "terminal"),
    (obligation(ref=None, collection="succeeded"), "terminal"),
], ids=[
    "generic-terminal", "unnamed-outcome", "no-agreement", "no-obligation",
    "collected-no-agreement", "collected-no-obligation",
])
async def test_anything_else_ends_nothing_with_a_diagnosed_refusal(rig, step, caplog, record, outcome):
    rig["clock"][0] = 400
    with caplog.at_level(logging.WARNING):
        await step(record, outcome, None)

    assert journal(rig)[0] == {}
    rig["drive_physical"].assert_not_awaited()
    assert "terminal settlement ends nothing" in caplog.text
    assert repr(outcome) in caplog.text
    if record.obligation_ref:
        assert record.obligation_ref in caplog.text
    if record.collection_state == "succeeded":
        assert "not a named terminal outcome" not in caplog.text


async def test_an_agreement_with_no_delivery_record_ends_nothing_with_a_diagnosed_refusal(rig, step, caplog):
    rig["clock"][0] = 400
    with caplog.at_level(logging.WARNING):
        await step(obligation(agreement="unknown"), "failed", None)

    rig["drive_physical"].assert_not_awaited()
    assert "obligation obl-1, Agreement unknown has no delivery record" in caplog.text


async def test_a_pending_terminal_settlement_end_recorded_before_stays_as_recorded(rig, step):
    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        earlier = FinalRequest(
            negotiation_id="deal", source_ref="terminal:deal", ended_at=300, observed_at=300,
            actor=end.read("deal").seller, cause="escrow servicing failed", source="settlement",
            evidence_refs=["terminal:deal"],
        )
        end.record_end(earlier, now=300, pending_classification=True)
    rig["clock"][0] = 400

    await step(obligation(), "failed", None)

    requests, classifications, selected, _ = journal(rig)
    assert requests["terminal:deal"] == earlier
    assert classifications["terminal:deal"] is None
    assert selected == earlier


async def test_two_obligations_of_one_plan_each_keep_their_record_the_earliest_governing(rig, step):
    rig["clock"][0] = 400
    await step(obligation("obl-2"), "failed", None)
    rig["clock"][0] = 500
    await step(obligation("obl-1"), "failed", None)

    requests, _, selected, _ = journal(rig)
    assert {ref: request.ended_at for ref, request in requests.items()} == {
        "settlement-terminal:obl-2": 400, "settlement-terminal:obl-1": 500,
    }
    assert selected.source_ref == "settlement-terminal:obl-2"


async def test_a_repeated_report_records_one_request(rig, step):
    rig["clock"][0] = 400
    await step(obligation(), "failed", None)
    rig["clock"][0] = 450
    await step(obligation(), "failed", None)

    requests, _, _, _ = journal(rig)
    assert [(ref, request.ended_at) for ref, request in requests.items()] == [("settlement-terminal:obl-1", 400)]


async def test_a_domain_registering_delivery_lazily_prepares_it_in_the_recording_transaction(rig):
    def register(conn, negotiation_id):
        end = EndSession(conn)
        end.register(end.read("deal").model_copy(update={"negotiation_id": negotiation_id}))

    physical = AsyncMock()
    step = TerminalSettlement(
        rig["path"], classify=family_rule, drive_physical=physical, clock=lambda: 400, prepare=register,
    )

    await step(obligation(agreement="unregistered"), "failed", None)

    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        assert isinstance(end.read("unregistered"), DeliveryRecord)
        assert [request.source_ref for request in end.requests("unregistered")] == ["settlement-terminal:obl-1"]
    physical.assert_awaited_once_with("unregistered")
