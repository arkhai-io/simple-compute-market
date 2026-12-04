"""Bare-metal authority observation retains its actor in the durable end, and a
withdrawn treatment leaves running deals serviced."""

import json
import math
import sqlite3
import time
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from market_deal_lifecycle.adapters import DisputeAdapterTable, PaymentAdapterTable
from market_deal_lifecycle.terms import decode_terms
from market_deal_lifecycle_contracts.models import Accepted, AuthorityView, CaseRecord, DisputeEvent, PaymentEvent, Unknown
from market_deal_lifecycle_client import SellerLifecycleClient
from market_deal_servicing import (
    Classification,
    EndSession,
    FinalRequest,
    PoolBound,
    SellerSession,
    UnresolvedFundingBound,
    UntrustedListing,
)
from market_deal_servicing.evidence import EvidenceSession, transaction
from market_deal_servicing.watch import WatchSession, payment_record_ref
from market_identity import Identity

from market_arkhai_payments.fixtures import FakePaymentsClient

from integration.test_payment_settlement_client import BUYER, SELLER, harness, enabled
from integration.test_rate_delivery import PAYER as RATE_PAYER
from integration.test_rate_delivery import accepted_recurring_deal, approve
from integration.test_lifecycle_ends import filings, recorded_end
from recurring_world import PAYMENTS_SERVICE, POOL_ID, SITE, recurring_world

from arkhai_bare_metal_storefront.lifecycle_records import register_agreement


@pytest.mark.asyncio
async def test_a_running_rate_deal_is_still_serviced_after_its_treatment_is_withdrawn(tmp_path):
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path, payments=payments) as world:
        # The on-demand option names `returned` at its term end.
        negotiation_id, data = await accepted_recurring_deal(world)
        approve(payments, data)

        # `returned` leaves the declaration, as a storefront restarted without
        # it; `tests/test_http_publication_rates.py` shows no new option naming
        # it publishes.
        world.declare(frozenset({"charged"}))

        # The accepted deal is still delivered, and its buyer's stop serviced.
        await world.buyer.settle_agreement(negotiation_id)
        payments.observed_at = int(time.time())
        payments.engine.submit(data.transaction_id, {
            "account": RATE_PAYER, "requestId": "buyer-stop", "event": {"kind": "stop"},
        })
        await world.admin.admin_run_lifecycle_cycle("deal-servicing")
        with transaction(world.db.db_path) as conn:
            end = EndSession(conn)
            record = end.read(negotiation_id)
            stop = end.selected_end(negotiation_id)
            classification = end.classification(negotiation_id, stop.source_ref)

    assert record.available_at is not None
    assert (stop.cause, classification.kind) == ("payer", "entitled_stop")


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["payer", "payee", "terms", "authority", "ruling"])
async def test_recorded_end_retains_the_actual_actor(harness, source):
    h = harness
    h.serve()
    await h.settle()
    lifecycle = h.runtime.lifecycle
    negotiation_id = h.negotiation_id
    with transaction(lifecycle.path) as conn:
        deal = SellerSession(conn).read(negotiation_id)
    scheme, key = deal.dispute.record_key.split(":", 1)
    authority = Identity(scheme=scheme, identifier=key)
    actors = {
        "payer": (h.data.mandate.from_.root, BUYER.identity),
        "payee": (h.data.mandate.to.root, SELLER.identity),
        "terms": ("terms", SELLER.identity),
        "authority": (deal.dispute.account, authority),
        "ruling": (deal.dispute.account, authority),
    }
    account, expected = actors[source]
    now = lifecycle.clock()
    payment_view = AuthorityView(outcome=Accepted())
    dispute_view = AuthorityView(outcome=Accepted())
    if source == "ruling":
        dispute_view = AuthorityView(outcome=Accepted(), disputes=[DisputeEvent(
            negotiation_id=negotiation_id, commitment_ref=deal.commitment_ref,
            case_ref="case", kind="ruled", actor=account, at=now, sequence=1, record_ref="ruling",
            outcome=[{"effect_id": "end", "kind": "delivery_end", "at": now, "applied": True}],
        )])
    else:
        payment_view = AuthorityView(outcome=Accepted(), events=[PaymentEvent(
            negotiation_id=negotiation_id, commitment_ref=deal.commitment_ref, part="0",
            kind="stop", actor=account, at=now, cause=source, sequence=1, authority_record_ref="stop",
        )])
    payment = SimpleNamespace(data=h.data, read=AsyncMock(return_value=payment_view))
    dispute = SimpleNamespace(read=AsyncMock(return_value=dispute_view))
    await lifecycle.watch(deal, payment, dispute).poll()
    with transaction(lifecycle.path) as conn:
        recorded = EndSession(conn).view(negotiation_id).recorded_end
    assert recorded.actor == expected
    assert recorded.source == ("ruling" if source == "ruling" else "stop")
    assert recorded.cause == source


@pytest.mark.asyncio
async def test_seller_retention_waits_for_complete_financial_case_and_recovery_observations(harness):
    h = harness
    h.serve()
    await h.settle()
    lifecycle = h.runtime.lifecycle
    negotiation_id = h.negotiation_id

    agreement = lifecycle.agreement(negotiation_id)[0].model_dump(mode="json")
    terms = decode_terms(agreement["settlement"]["lifecycle"])
    clock = [lifecycle.clock()]
    lifecycle.clock = lifecycle.seller.clock = lambda: clock[0]
    payment = SimpleNamespace(data=h.data, read=AsyncMock(return_value=AuthorityView(
        outcome=Accepted(), payouts={"0": None},
    )))
    dispute = SimpleNamespace(read=AsyncMock(return_value=AuthorityView(
        outcome=Accepted(), cases=[CaseRecord(case_ref="case", state="filed", record_ref="filed")],
    )))
    with transaction(lifecycle.path) as conn:
        deal = SellerSession(conn).read(negotiation_id)
        evidence = EvidenceSession(conn)
        evidence.capture(negotiation_id, evidence_id="opening", body=b"{}", headers={}, context={}, recorded_at=clock[0])
        end = EndSession(conn)
        end.record_end(FinalRequest(
            negotiation_id=negotiation_id, source_ref="surrender", ended_at=clock[0], observed_at=clock[0],
            actor=BUYER.identity, cause="buyer_surrender", source="end_delivery",
        ), now=clock[0], classification=Classification(kind="buyer_surrender", evidence_refs=["surrender"]))
    lifecycle.seller.payments = PaymentAdapterTable([(deal.payment, lambda _: payment)])
    lifecycle.seller.disputes = DisputeAdapterTable([(deal.dispute.interface, lambda _: dispute)])
    lifecycle.seller.credential_available = lambda _: True
    assert not await lifecycle.seller.prune(negotiation_id)
    payment.read.return_value = AuthorityView(outcome=Accepted(), payouts={"0": clock[0]})
    assert not await lifecycle.seller.prune(negotiation_id)
    dispute.read.return_value = AuthorityView(
        outcome=Accepted(), cases=[CaseRecord(case_ref="case", state="closed", record_ref="closed")],
        disputes=[DisputeEvent(negotiation_id=negotiation_id, commitment_ref=deal.commitment_ref,
                              case_ref="case", kind="closed", actor=deal.dispute.account,
                              at=clock[0], sequence=1, record_ref="closed")],
    )
    assert not await lifecycle.seller.prune(negotiation_id)
    with transaction(lifecycle.path) as conn:
        EndSession(conn).physical_progress(negotiation_id, "released")
    assert not await lifecycle.seller.prune(negotiation_id)
    clock[0] += terms.adjudication.dispute_window_seconds
    dispute.read.return_value = AuthorityView(outcome=Unknown(reason="authority unavailable"))
    assert not await lifecycle.seller.prune(negotiation_id)
    dispute.read.return_value = AuthorityView(
        outcome=Accepted(), cases=[CaseRecord(case_ref="case", state="closed", record_ref="closed")],
        disputes=[DisputeEvent(negotiation_id=negotiation_id, commitment_ref=deal.commitment_ref,
                              case_ref="case", kind="closed", actor=deal.dispute.account,
                              at=clock[0] - terms.adjudication.dispute_window_seconds,
                              sequence=1, record_ref="closed")],
    )
    lifecycle.seller.credential_available = lambda _: False
    assert not await lifecycle.seller.prune(negotiation_id)
    lifecycle.seller.credential_available = lambda _: True
    assert await lifecycle.seller.prune(negotiation_id)
    assert not (await lifecycle.evidence.read(negotiation_id)).items


#: The bound the world's pool states.
BOUND = 900
#: One period of the world's on-demand option, 2.5 an hour for fifteen minutes,
#: in its asset's base units.
PERIOD_AMOUNT = 625_000


async def _accepted_at_its_start(world, payments, clock):
    """Accept the world's on-demand deal and stand the lifecycle's clock, which
    the site's activation is stamped at, and the payments engine's at the
    Agreement's start, its acceptance instant rounded up to the second, until
    the test moves them: an activation before the start leaves billing
    unstarted."""
    negotiation_id, data = await accepted_recurring_deal(world)
    thread = await world.db.load_negotiation_thread_row(negotiation_id=negotiation_id)
    start = json.loads(thread["agreement_bytes"])["start_utc"]
    clock[0] = math.ceil(datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp())
    payments.observed_at = clock[0]
    return negotiation_id, data


def _bound(world, negotiation_id):
    with transaction(world.db.db_path) as conn:
        return EndSession(conn).read(negotiation_id).unconfirmed_funding_seconds


@pytest.mark.asyncio
@pytest.mark.parametrize(("stated", "recorded"), [(BOUND, BOUND), ("none", None), (None, None)])
async def test_a_deal_s_acceptance_records_its_pool_s_bound(tmp_path, stated, recorded):
    """The accepted deal's first registration reads its pool's bound from the
    site projection; a later registration, which a lifecycle route makes, neither
    reads it nor changes it."""
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path, payments=payments, unconfirmed_funding_seconds=stated) as world:
        negotiation_id, data = await accepted_recurring_deal(world)
        assert _bound(world, negotiation_id) == recorded

        reads = []
        world.db.pool_bound = lambda site_id, pool_id: reads.append((site_id, pool_id)) or 3600
        await world.buyer_lifecycle.read(negotiation_id)

        assert _bound(world, negotiation_id) == recorded
        assert reads == []


@pytest.mark.asyncio
async def test_a_pool_unreadable_at_acceptance_is_frozen_by_the_next_cycle(tmp_path):
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path, payments=payments, unconfirmed_funding_seconds=BOUND) as world:
        reader = world.db.pool_bound
        world.db.pool_bound = lambda site_id, pool_id: PoolBound.UNAVAILABLE
        negotiation_id, data = await accepted_recurring_deal(world)
        [unresolved] = [_bound(world, negotiation_id)]
        assert isinstance(unresolved, UnresolvedFundingBound)
        assert (unresolved.site_id, unresolved.pool_id) == (SITE, POOL_ID)

        world.db.pool_bound = reader
        approve(payments, data)
        await world.buyer.settle_agreement(negotiation_id)
        await world.admin.admin_run_lifecycle_cycle("deal-servicing")
        assert _bound(world, negotiation_id) == BOUND

        world.db.pool_bound = lambda site_id, pool_id: 3600
        await world.admin.admin_run_lifecycle_cycle("deal-servicing")
        assert _bound(world, negotiation_id) == BOUND


@pytest.mark.asyncio
@pytest.mark.parametrize("binding", ["no pool", "none"])
async def test_a_first_registration_reads_the_listing_s_trusted_binding(tmp_path, binding):
    """Library integration of the registration on the storefront's database: a
    binding naming no pool records none without a read, and a listing with no
    trusted binding refuses the registration with its diagnosis, recording
    nothing."""
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path, payments=payments, unconfirmed_funding_seconds=BOUND) as world:
        negotiation_id, data = await accepted_recurring_deal(world)
        thread = await world.db.load_negotiation_thread_row(negotiation_id=negotiation_id)
        listing_id = json.loads(thread["agreement_bytes"])["listing_id"]
        reads = []

        def reader(site_id, pool_id):
            reads.append((site_id, pool_id))
            return BOUND

        with sqlite3.connect(world.db.db_path) as conn:
            # This deal's registration has not yet run.
            conn.execute("DELETE FROM servicing_delivery WHERE negotiation_id=?", (negotiation_id,))
            conn.row_factory = sqlite3.Row
            row = dict(conn.execute(
                "SELECT * FROM storefront_listing_bindings WHERE listing_id=?", (listing_id,),
            ).fetchone())
            conn.execute("DELETE FROM storefront_listing_bindings WHERE listing_id=?", (listing_id,))
            if binding == "no pool":
                # A binding is immutable, so the listing is bound again, to its
                # machine and no pool.
                row.update(pool_id=None, physical_resource_id=row["physical_resource_id"] or "machine-r1")
                conn.execute(
                    f"INSERT INTO storefront_listing_bindings({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                    tuple(row.values()),
                )
        with transaction(world.db.db_path) as conn:
            if binding == "no pool":
                register_agreement(conn, thread["agreement_bytes"], data.to_wire(), pool_bound=reader)
            else:
                with pytest.raises(UntrustedListing, match=f"listing '{listing_id}' has no trusted binding"):
                    register_agreement(conn, thread["agreement_bytes"], data.to_wire(), pool_bound=reader)

        assert reads == []
        if binding == "no pool":
            assert _bound(world, negotiation_id) is None
        else:
            with transaction(world.db.db_path) as conn, pytest.raises(KeyError):
                EndSession(conn).read(negotiation_id)


async def _delivered_rate_deal(world, payments, clock):
    """Deliver the world's on-demand deal, funded through two of its hour's four
    periods, and save its first verified view; the deal's record, and the funded
    instant that view reports."""
    negotiation_id, data = await _accepted_at_its_start(world, payments, clock)
    payments.engine.fund(RATE_PAYER, "USD/6", 2 * PERIOD_AMOUNT)
    payments.receipt = payments.engine.approve(data.mandate, account=RATE_PAYER)
    await world.buyer.settle_agreement(negotiation_id)
    await world.admin.admin_run_lifecycle_cycle("deal-servicing")
    with transaction(world.db.db_path) as conn:
        record = EndSession(conn).read(negotiation_id)
        view = WatchSession(conn).view(negotiation_id, payment_record_ref(record.commitment_ref))
    assert view is not None and view.deadline is not None
    return negotiation_id, record, view.deadline


def _unconfirmed(world, negotiation_id):
    with transaction(world.db.db_path) as conn:
        end = EndSession(conn)
        return [
            (request, end.classification(negotiation_id, request.source_ref))
            for request in end.requests(negotiation_id) if request.source == "pool"
        ]


async def _summary(world, negotiation_id):
    page = await SellerLifecycleClient(world.admin).list()
    return next(deal for deal in page.deals if deal.negotiation_id == negotiation_id)


@pytest.mark.asyncio
async def test_a_rate_deal_whose_funded_instant_no_read_confirms_ends_at_its_pool_s_bound(tmp_path):
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    clock = [0]
    async with recurring_world(
        tmp_path, payments=payments, clock=lambda: clock[0], unconfirmed_funding_seconds=BOUND,
    ) as world:
        negotiation_id, record, funded = await _delivered_rate_deal(world, payments, clock)
        assert record.unconfirmed_funding_seconds == BOUND
        assert funded + BOUND < record.term_end

        # The payment authority is out of reach past the funded instant: nothing
        # is recorded until the bound has passed.
        payments.unavailable = True
        clock[0] = funded + BOUND - 1
        await world.admin.admin_run_lifecycle_cycle("deal-servicing")
        assert _unconfirmed(world, negotiation_id) == []

        clock[0] = funded + BOUND + 1
        await world.admin.admin_run_lifecycle_cycle("deal-servicing")
        [(local, classification)] = _unconfirmed(world, negotiation_id)
        assert (local.source_ref, local.cause, local.ended_at) == (
            f"funding-unconfirmed:{funded}", "funding_unconfirmed", funded + BOUND,
        )
        assert classification is None
        with transaction(world.db.db_path) as conn:
            [termination] = [i for i in EndSession(conn).intents(negotiation_id) if i.kind == "terminate"]
        assert termination.payload["at"] == funded + BOUND
        assert [reason for _, reason in world.provisioning.terminations] == [termination.intent_ref]
        assert filings(world.db.db_path, negotiation_id) == []
        # The seller's list shows the deal's end as its deadline; its unanswered
        # reads show it for repair until the authority answers again.
        summary = await _summary(world, negotiation_id)
        assert (summary.state, summary.deadline) == ("repair_required", funded + BOUND)

        # Readable again, the authority shows its terms stop at the funded
        # instant: the stop governs, classified exhaustion, and the local end
        # resolves as its echo with nothing filed.
        payments.unavailable = False
        payments.observed_at = clock[0]
        await world.admin.admin_run_lifecycle_cycle("deal-servicing")
        stop, stop_classification = recorded_end(world.db.db_path, negotiation_id)
        [(local, classification)] = _unconfirmed(world, negotiation_id)

    assert (stop.source_ref.partition(":")[0], stop.cause, stop.ended_at) == ("payment-stop", "terms", funded)
    assert stop_classification.kind == "exhaustion"
    assert local.controlling_source_ref == stop.source_ref
    assert classification.kind == "exhaustion"
    assert filings(world.db.db_path, negotiation_id) == []


@pytest.mark.asyncio
async def test_a_rate_deal_from_a_pool_stating_none_serves_on_while_its_authority_is_out_of_reach(tmp_path):
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    clock = [0]
    async with recurring_world(
        tmp_path, payments=payments, clock=lambda: clock[0], unconfirmed_funding_seconds="none",
    ) as world:
        negotiation_id, record, funded = await _delivered_rate_deal(world, payments, clock)
        assert record.unconfirmed_funding_seconds is None

        payments.unavailable = True
        clock[0] = record.term_end - 1
        await world.admin.admin_run_lifecycle_cycle("deal-servicing")

        assert clock[0] > funded + BOUND
        assert _unconfirmed(world, negotiation_id) == []
        with transaction(world.db.db_path) as conn:
            assert EndSession(conn).selected_end(negotiation_id) is None
        assert world.provisioning.terminations == []
        # Its unanswered reads show the deal for repair; nothing ends it.
        summary = await _summary(world, negotiation_id)
        assert (summary.state, summary.ending) == ("repair_required", [])
