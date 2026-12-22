"""A deal's service end: the paid term's end where one is recorded, its term end otherwise.

Library integration over the real servicing journal on SQLite: the record's paid
term is written once with availability, and each reader of the term's end ends,
admits and classifies at the service end.
"""

import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from market_deal_lifecycle.delivery import DeliveryPhase
from market_deal_lifecycle_contracts.models import Accepted, AuthorityView, PaymentEvent, PaymentPartObservation
from market_identity import Ed25519Signer

from market_deal_servicing import (
    Classification, DeliveryRecord, EndSession, PaidTerm, PhysicalResult, SellerServicing, ServicingCycle, TerminalSettlement,
)
from market_deal_servicing.evidence import transaction
from market_deal_lifecycle.adapters import PaymentAdapterTable

# Public deterministic development seed; never use on a public network.
SELLER = Ed25519Signer(bytes([2]) * 32)
#: Paid for 500 seconds from availability, inside an envelope ending at 1000.
TERM = PaidTerm(mode="verified_delivery", readiness_seconds=300, duration_seconds=500)


def delivery(negotiation_id="paid", **changes) -> DeliveryRecord:
    values = dict(
        negotiation_id=negotiation_id, commitment_ref="commitment", seller=SELLER.identity,
        start_at=100, term_end=1000, committed_at=100, paid_term=TERM,
    )
    values.update(changes)
    return DeliveryRecord(**values)


def read(path, negotiation_id="paid") -> DeliveryRecord:
    with transaction(path) as conn:
        return EndSession(conn).read(negotiation_id)


def register(path, record) -> None:
    with transaction(path) as conn:
        EndSession(conn).register(record)


def make_available(path, at, negotiation_id="paid", *, now=None):
    with transaction(path) as conn:
        end = EndSession(conn)
        return end.available(negotiation_id, at=at, expected_revision=end.read(negotiation_id).revision,
                             now=at if now is None else now)


async def test_a_record_without_a_paid_term_reads_its_service_end_as_its_term_end(rig):
    record = read(rig["path"], "deal")

    assert record.paid_term is None and record.service_end == record.term_end == 1000


async def test_the_paid_terms_end_is_written_once_with_availability(rig):
    register(rig["path"], delivery())
    assert read(rig["path"]).paid_term == TERM and read(rig["path"]).service_end == 1000

    make_available(rig["path"], 220)

    record = read(rig["path"])
    assert record.available_at == 220 and record.paid_term.end == 720 == record.service_end
    assert record.term_end == 1000


async def test_availability_repeated_at_the_same_instant_leaves_the_end_and_another_instant_is_refused(rig):
    register(rig["path"], delivery())
    make_available(rig["path"], 220)
    revision = read(rig["path"]).revision

    make_available(rig["path"], 220)
    with pytest.raises(ValueError, match="durable availability cannot change"):
        make_available(rig["path"], 230)

    record = read(rig["path"])
    assert (record.paid_term.end, record.revision) == (720, revision)


async def test_a_signed_window_term_ends_where_its_window_does(rig):
    term = PaidTerm(mode="start_utc", duration_seconds=800)
    register(rig["path"], delivery(paid_term=term))

    make_available(rig["path"], 130)

    assert read(rig["path"]).paid_term.end == 900


async def test_a_registration_repeated_after_availability_changes_nothing_and_another_term_is_refused(rig):
    register(rig["path"], delivery())
    make_available(rig["path"], 220)
    before = read(rig["path"])

    register(rig["path"], delivery())
    with pytest.raises(ValueError, match="changes the paid term"):
        register(rig["path"], delivery(paid_term=TERM.model_copy(update={"duration_seconds": 400})))
    with pytest.raises(ValueError, match="changes the paid term"):
        register(rig["path"], delivery(paid_term=None))

    assert read(rig["path"]) == before


@pytest.mark.parametrize("end", [99, 1001])
async def test_a_paid_term_ending_outside_the_envelope_is_not_a_record(end):
    with pytest.raises(ValueError, match="outside the Agreement's envelope"):
        delivery(available_at=120, paid_term=TERM.model_copy(update={"end": end}))


async def test_a_paid_term_end_with_no_availability_is_not_a_record():
    with pytest.raises(ValueError, match="written with availability"):
        delivery(paid_term=TERM.model_copy(update={"end": 700}))


@pytest.mark.parametrize("term", [
    {"mode": "verified_delivery", "duration_seconds": 500},
    {"mode": "start_utc", "readiness_seconds": 300, "duration_seconds": 500},
])
async def test_a_readiness_allowance_belongs_to_a_verified_delivery_term_alone(term):
    with pytest.raises(ValueError, match="readiness allowance"):
        PaidTerm(**term)


async def test_a_record_written_before_paid_terms_existed_reads_with_none(rig):
    with transaction(rig["path"]) as conn:
        stored = json.loads(conn.execute(
            "SELECT record FROM servicing_delivery WHERE negotiation_id='deal'").fetchone()[0])
        del stored["paid_term"]
        conn.execute("UPDATE servicing_delivery SET record=? WHERE negotiation_id='deal'", (json.dumps(stored),))

    record = read(rig["path"], "deal")

    assert record.paid_term is None and record.service_end == record.term_end


def cycle(rig):
    seller = SellerServicing(
        rig["path"],
        payments=PaymentAdapterTable([(rig["deal"].payment, lambda _: rig["payment"])]),
        disputes=rig["service"]().disputes,
        credential_available=lambda _: True, clock=lambda: rig["clock"][0],
        watch_factory=lambda deal, payment, dispute: rig["watch"](deal, payment, dispute),
    )
    respondents = MagicMock(credential_available=lambda _: False, dispute_adapter=lambda _: None)
    return ServicingCycle(
        rig["path"], domain="fixture", loop="deal-servicing", seller=seller, end=rig["end"],
        respondents=respondents, signer=rig["seller"], clock=lambda: rig["clock"][0],
        resolve_site_corrections=lambda *_: None,
    )


def journal(rig):
    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        requests = {request.source_ref: request for request in end.requests("deal")}
        return requests, {ref: end.classification("deal", ref) for ref in requests}, end.selected_end("deal")


def with_paid_term(rig, at=120):
    """The rig's deal made available at ``at`` under a 500-second paid term."""
    with transaction(rig["path"]) as conn:
        record = EndSession(conn).read("deal")
        stored = DeliveryRecord.model_validate({**record.model_dump(), "paid_term": TERM.model_dump()})
        conn.execute("UPDATE servicing_delivery SET record=? WHERE negotiation_id='deal'", (stored.model_dump_json(),))
    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        end.available("deal", at=at, expected_revision=end.read("deal").revision, now=at)
    rig["payment"].read.return_value = AuthorityView(outcome=Accepted(), state="running")
    rig["physical"].apply_end.return_value = PhysicalResult(progress="tearing_down", done=False)


async def test_a_paid_term_ending_before_the_term_end_is_recorded_as_the_end_classified_terms(rig):
    with_paid_term(rig)  # available at 120, so the service end is 620

    rig["clock"][0] = 619
    await cycle(rig).cycle()
    assert journal(rig)[0] == {}

    rig["clock"][0] = 620
    await cycle(rig).cycle()
    requests, classifications, selected = journal(rig)
    [request] = requests.values()
    assert (request.ended_at, request.cause, request.source) == (620, "terms", "agreement")
    assert classifications[request.source_ref] == Classification(kind="terms", evidence_refs=["commitment"])
    assert selected == request


async def test_admission_ends_at_the_service_end(rig):
    with_paid_term(rig)

    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        revision = end.read("deal").revision
        before = end.admit("deal", DeliveryPhase.DISCLOSE, revision, now=619)
        after = end.admit("deal", DeliveryPhase.DISCLOSE, revision, now=620)

    assert before.status == "admitted"
    assert (after.status, after.ended_at) == ("ended", 620)


async def test_an_existing_record_is_ended_and_classified_at_its_term_end_exactly_as_before(rig):
    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        end.available("deal", at=120, expected_revision=end.read("deal").revision, now=120)
    rig["payment"].read.return_value = AuthorityView(outcome=Accepted(), state="running")
    rig["physical"].apply_end.return_value = PhysicalResult(progress="tearing_down", done=False)

    rig["clock"][0] = 999
    await cycle(rig).cycle()
    assert journal(rig)[0] == {}
    rig["clock"][0] = 1000
    await cycle(rig).cycle()

    requests, classifications, _ = journal(rig)
    [request] = requests.values()
    assert request.ended_at == 1000
    assert classifications[request.source_ref].kind == "terms"


async def test_the_payment_classifier_is_given_the_service_end(rig):
    with_paid_term(rig)
    stop = PaymentEvent(
        negotiation_id="deal", commitment_ref="commitment", part="1", kind="stop", actor="terms",
        at=620, cause="terms", sequence=1, authority_record_ref="commitment:events:1:part:1",
    )
    rig["payment"].read.return_value = AuthorityView(outcome=Accepted(), state="ended", events=[stop], parts=[
        PaymentPartObservation(part="1", final_stop=stop, evidence_ref="snapshot"),
    ])
    classify = MagicMock(side_effect=lambda event, service_end: Classification(
        kind="terms" if event.at >= service_end else "exhaustion", evidence_refs=[event.authority_record_ref],
    ))

    await rig["watch"](classify_payment_end=classify).poll()

    assert classify.call_args.args[1] == 620
    assert journal(rig)[1]["payment-stop:commitment:events:1:part:1"].kind == "terms"


async def test_terminal_settlement_classifies_against_the_service_end(rig):
    with_paid_term(rig)
    seen = []

    def family_rule(outcome, *, at, term_end):
        seen.append(term_end)
        return "terms" if at >= term_end else "exhaustion"

    step = TerminalSettlement(
        rig["path"], classify=family_rule, drive_physical=AsyncMock(), clock=lambda: rig["clock"][0],
    )
    rig["clock"][0] = 620
    obligation = MagicMock(obligation_ref="obl-1", agreement_ref="deal", collection_state="pending",
                           reclaim_state="pending")

    await step(obligation, "expired", "the escrow lapsed")

    requests, classifications, _ = journal(rig)
    assert seen == [620]
    assert classifications["settlement-terminal:obl-1"].kind == "terms"
