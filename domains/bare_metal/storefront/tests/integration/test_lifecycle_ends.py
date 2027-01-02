"""Signed site reports and surrender through the composed bare-metal app."""

import asyncio
import hashlib
import json
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest
from compute_provisioning_contracts.lease_ends import LeaseEndedEvent, sign_lease_end
from market_arkhai_payments import PaymentSettlementData
from market_arkhai_payments.fixtures import FakePaymentsClient
from market_deal_lifecycle_contracts.models import LifecycleDeliveryRead
from market_deal_servicing import EndSession
from market_deal_servicing.evidence import transaction
from market_deal_servicing.journal import stable_ref
from market_identity import Ed25519Signer, TrustedIdentitySet, canonical_json
from settlement_compositions import ChainClient, EscrowOnChain
from site_trust import seeded_sites

from integration.test_payment_settlement_client import BUYER, SELLER, harness, enabled, _runtime
from integration.test_rate_delivery import PAYER as RATE_PAYER
from integration.test_rate_delivery import accepted_recurring_deal, approve
from recurring_world import MECHANISM, PAYMENTS_SERVICE, recurring_world
from test_alkahest_lifecycle import _record, _settled, _Site
from test_http_system import SELLER_SIGNER
from bare_metal_storefront_client import RefusalError, signed_client
from served_storefront import buyer_read, open_negotiation, run_cycle, served

# Public deterministic development identity; never use on a public network.
SITE = Ed25519Signer(bytes.fromhex("44" * 32))


@pytest.mark.asyncio
async def test_surrender_before_dispatch_correlates_direct_release_push_and_pull(harness, tmp_path):
    h = harness
    loop_thread = threading.get_ident()
    verifier = h.runtime.lifecycle.ingress.verify_site
    verification_threads = []

    def verify(*args):
        verification_threads.append(threading.get_ident())
        return verifier(*args)

    h.runtime.lifecycle.ingress.verify_site = verify
    h.serve()
    started, release = asyncio.Event(), asyncio.Event()
    schedule = h.provisioning.schedule_resource
    releases = []

    async def paused(request):
        started.set()
        await release.wait()
        return await schedule(request)

    async def released(**request):
        releases.append(request)
        return {"capacity_reservation_id": request["capacity_reservation_id"], "site": request["site_id"]}

    h.provisioning.schedule_resource = paused
    h.runtime.capacity_client.release = released
    trust = TrustedIdentitySet(identities=(SELLER.identity,))
    transport = served(h.app, base_url="http://test")
    bindings, peers = seeded_sites(h.runtime.db.db_path, {"site-a": SITE.identity})
    object.__setattr__(h.runtime, "site_bindings", bindings)
    object.__setattr__(h.runtime, "service_peer_trust", peers)
    async with signed_client("http://test", signer=BUYER, role="buyer", trusted=trust, transport=transport) as buyer:
        pending = asyncio.create_task(buyer.lifecycle_commit(
            negotiation_id=h.negotiation_id, commitment_ref=h.data.transaction_id, operation_key="commit",
        ))
        try:
            await asyncio.wait_for(started.wait(), 5)
            ack = await buyer.lifecycle_end_delivery(h.negotiation_id, operation_key="end")
            assert ack.delivery.progress == "end_recorded"
        finally:
            release.set()
        assert (await pending).outcome.status == "rejected"
        assert h.provisioning.begin_calls == []
        command = stable_ref(h.negotiation_id, "terminate", "terminate")
        assert len(releases) == 1
        assert releases[0]["failure_reason"] == command
        restarted, provisioning = _runtime(tmp_path, h.payments)
        await restarted.settlement_service().reconcile_payments_once()
        assert provisioning.begin_calls == []
        await restarted.lifecycle.close()
        report = sign_lease_end(LeaseEndedEvent(
            event_id="direct-release", capacity_reservation_id="reservation-pay", site_id="site-a",
            effective_at=ack.receipt_at, cause="release", source_state="leased", reason=command,
        ), SITE)
        async with signed_client(
            "http://test", signer=SITE, role="service", trusted=trust, transport=transport
        ) as site:
            for _ in range(2):
                await site.report_lease_ended("reservation-pay", report.model_dump(mode="json"))
        async def lease(_):
            return SimpleNamespace(end_reports=[report], status="released")
        h.provisioning.get_lease = lease
        await h.runtime.lifecycle.recover_site(h.negotiation_id)
        assert verification_threads and all(value != loop_thread for value in verification_threads)
        read = await buyer_read(buyer, h.negotiation_id)
        assert read.delivery.progress == "released"
        assert len(read.delivery.site_reports) == 1
        assert json.loads(read.delivery.site_reports[0].body) == report.model_dump(mode="json")
        with transaction(h.runtime.db.db_path) as conn:
            end = EndSession(conn)
            source = "site-event:direct-release"
            assert h.runtime.lifecycle.classification_for(end, h.negotiation_id, source).kind == "buyer_surrender"
            assert next(request for request in end.requests(h.negotiation_id) if request.source_ref == source).controlling_source_ref == "buyer-surrender:end"
            assert not [intent for intent in end.intents(h.negotiation_id) if intent.kind == "filing"]


@pytest.mark.asyncio
async def test_ambiguous_release_waits_for_lawful_controlling_evidence(harness):
    h = harness
    h.serve()
    await h.settle()
    lifecycle = h.runtime.lifecycle
    bindings, peers = seeded_sites(h.runtime.db.db_path, {"site-a": SITE.identity})
    object.__setattr__(h.runtime, "site_bindings", bindings)
    object.__setattr__(h.runtime, "service_peer_trust", peers)
    now = lifecycle.clock()
    report = sign_lease_end(LeaseEndedEvent(
        event_id="early-report", capacity_reservation_id="reservation-pay", site_id="site-a",
        effective_at=now, cause="release", source_state="leased", caller=SELLER.identity,
        reason=stable_ref(h.negotiation_id, "terminate", "terminate"),
    ), SITE)
    body = canonical_json(report)
    lifecycle.ingress.site_report(h.negotiation_id, body=body, headers={})
    with transaction(lifecycle.path) as conn:
        end = EndSession(conn)
        assert lifecycle.classification_for(end, h.negotiation_id, "site-event:early-report") is None
        assert not [intent for intent in end.intents(h.negotiation_id) if intent.kind == "filing"]
    lifecycle.clock = lambda: now
    lifecycle.ingress.clock = lifecycle.clock
    async with signed_client(
        "http://test",
        signer=BUYER,
        role="buyer",
        trusted=TrustedIdentitySet(identities=(SELLER.identity,)),
        transport=served(h.app),
    ) as buyer:
        await buyer.lifecycle_end_delivery(h.negotiation_id, operation_key="later-end")
    with transaction(lifecycle.path) as conn:
        end = EndSession(conn)
        lifecycle.resolve_site_corrections(end, h.negotiation_id, now=now)
        assert lifecycle.classification_for(end, h.negotiation_id, "site-event:early-report").kind == "buyer_surrender"
        assert not [intent for intent in end.intents(h.negotiation_id) if intent.kind == "filing"]
    # Replay preserves the original immutable request even after its correction.
    lifecycle.ingress.site_report(h.negotiation_id, body=body, headers={})


def recorded_end(path, negotiation_id):
    """The deal's selected end and its classification, ``None`` while pending."""
    with transaction(path) as conn:
        end = EndSession(conn)
        selected = end.selected_end(negotiation_id)
        return selected, end.classification(negotiation_id, selected.source_ref)


def filings(path, negotiation_id):
    with transaction(path) as conn:
        return [intent for intent in EndSession(conn).intents(negotiation_id) if intent.kind == "filing"]


def reservation_of(world, negotiation_id):
    """The deal's reservation and the site holding it."""
    with sqlite3.connect(world.db.db_path) as conn:
        return conn.execute(
            "SELECT capacity_reservation_id, site_id FROM bare_metal_fulfillment_lifecycle WHERE negotiation_id=?",
            (negotiation_id,),
        ).fetchone()


async def push(world, report, *, site_id):
    """``SITE``, seeded as ``site_id``'s service peer, pushes its signed
    ``report`` to the app's lease-ended callback; returns the app's answer."""
    bindings, peers = seeded_sites(world.db.db_path, {site_id: SITE.identity})
    object.__setattr__(world.runtime, "site_bindings", bindings)
    object.__setattr__(world.runtime, "service_peer_trust", peers)
    event = LeaseEndedEvent.model_validate_json(report.payload)
    async with signed_client(
        "http://test",
        signer=SITE,
        role="service",
        trusted=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
        transport=served(world.app),
    ) as site:
        return await site.report_lease_ended(event.capacity_reservation_id, report.model_dump(mode="json"))


async def withdraw(world, negotiation_id, *, at):
    """The world's site withdraws the deal's reservation at ``at``, pushing its
    signed report to the app's lease-ended callback; returns the report's source."""
    reservation, site_id = reservation_of(world, negotiation_id)
    report = sign_lease_end(LeaseEndedEvent(
        event_id="site-withdrawal", capacity_reservation_id=reservation, site_id=site_id,
        effective_at=at, cause="force_release", source_state="leased",
        reason="site withdrawal", caller=SITE.identity,
    ), SITE)
    await push(world, report, site_id=site_id)
    return "site-event:site-withdrawal"


async def accepted_once_deal(world):
    """Publish, then negotiate the once-only payments option to acceptance through the buyer's typed client."""
    report = await world.publish()
    (listing_id,) = [item["listing_id"] for item in report["actions"] if item["action"] == "publish"]
    options = (await world.admin.get_listing(listing_id)).settlement_options
    once = next(
        option for option in options
        if option["settlement"]["schema"] == MECHANISM and "period" not in option["settlement"]
    )
    reply = await open_negotiation(
        world.buyer,
        listing_id=listing_id,
        initial_amount=2_500_000,
        provision_terms={
            "kind": "bare_metal.v2",
            "version": 1,
            "payload": {
                "duration_seconds": 3600,
                "ssh_public_key": "ssh-ed25519 fixture",
                "access_method": "ssh",
            },
        },
        settlement_selection={
            "option_id": once["option_id"],
            "settlement": {"schema": MECHANISM, "payer_account": RATE_PAYER},
        },
    )
    assert reply["action"] == "accept"
    negotiation_id = reply["agreement"]["negotiation_id"]
    thread = await world.db.load_negotiation_thread_row(negotiation_id=negotiation_id)
    raw = thread["settlement_data"]
    return negotiation_id, PaymentSettlementData.parse(json.loads(raw) if isinstance(raw, str) else raw)


@pytest.mark.asyncio
async def test_a_delivered_rate_deal_buyer_stop_is_an_entitled_stop_that_discharges_a_later_withdrawal(tmp_path):
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path, payments=payments) as world:
        negotiation_id, data = await accepted_recurring_deal(world)
        approve(payments, data)
        await world.buyer.settle_agreement(negotiation_id)

        # The on-demand buyer stops at the payment authority; the servicing
        # cycle reads it there and records the stop.
        payments.observed_at = int(time.time())
        payments.engine.submit(data.transaction_id, {
            "account": RATE_PAYER, "requestId": "buyer-stop", "event": {"kind": "stop"},
        })
        await run_cycle(world.admin, "deal-servicing")
        stop, classification = recorded_end(world.db.db_path, negotiation_id)
        assert stop.cause == "payer"
        assert classification.kind == "entitled_stop"

        # The site then withdraws the reservation: the seller failure is
        # recorded after the buyer's classified end, which discharges its filing.
        source = await withdraw(world, negotiation_id, at=world.runtime.lifecycle.clock())
        with transaction(world.db.db_path) as conn:
            end = EndSession(conn)
            assert end.classification(negotiation_id, source).kind == "unentitled_withdrawal"
            assert end.selected_end(negotiation_id) == stop
        assert filings(world.db.db_path, negotiation_id) == []


@pytest.mark.asyncio
async def test_a_once_only_deal_payment_term_end_is_the_term_end_and_a_later_withdrawal_files_nothing(tmp_path):
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path, payments=payments) as world:
        negotiation_id, data = await accepted_once_deal(world)
        assert all(part.root.kind == "once" for part in data.mandate.parts)
        approve(payments, data)
        await world.buyer.settle_agreement(negotiation_id)
        with transaction(world.db.db_path) as conn:
            record = EndSession(conn).read(negotiation_id)
        delivery = LifecycleDeliveryRead.model_validate(
            (await world.buyer.lifecycle_buyer_delivery_read(negotiation_id)).to_dict()
        )
        with sqlite3.connect(world.db.db_path) as conn:
            (agreement_bytes,) = conn.execute(
                "SELECT agreement_bytes FROM negotiation_threads WHERE negotiation_id=?", (negotiation_id,),
            ).fetchone()
    assert record.available_at is not None
    assert delivery.agreement_digest == hashlib.sha256(canonical_json(json.loads(agreement_bytes))).hexdigest()
    assert (delivery.rule, delivery.availability.available_at) == ("existing", record.available_at)

    # Past the Agreement's end the payments service records the part's term
    # end; the app, restarted then, reads it in its servicing cycle.
    at = record.term_end + 60
    payments.observed_at = at
    async with recurring_world(tmp_path, payments=payments, clock=lambda: at) as world:
        await run_cycle(world.admin, "deal-servicing")
        with transaction(world.db.db_path) as conn:
            end = EndSession(conn)
            ends = {request.source_ref: (request, end.classification(negotiation_id, request.source_ref))
                    for request in end.requests(negotiation_id)}
        # The site withdraws after the term end: the seller failure follows a
        # classified end, so its filing is discharged.
        source = await withdraw(world, negotiation_id, at=record.term_end + 30)
        with transaction(world.db.db_path) as conn:
            withdrawal = EndSession(conn).classification(negotiation_id, source)
        withdrawn = filings(world.db.db_path, negotiation_id)
    [(stop, classification)] = [value for ref, value in ends.items() if ref.startswith("payment-stop:")]
    assert (stop.cause, classification.kind) == ("terms", "terms"), ends
    assert stop.ended_at >= record.term_end
    # The storefront records its own term end at the Agreement's end, as every
    # compute storefront's servicing cycle does.
    own, own_classification = ends["term-end"]
    assert (own.ended_at, own.cause, own.source, own_classification.kind) == (
        record.term_end, "terms", "agreement", "terms",
    )
    assert withdrawal.kind == "unentitled_withdrawal"
    assert withdrawn == []


@pytest.mark.asyncio
async def test_a_report_of_a_reservation_outside_every_deal_is_acknowledged_and_records_nothing(tmp_path):
    """A configured site's peer reports the end of a reservation no deal of
    this storefront holds, as capacity an administrator reserved is: the app
    acknowledges it as outside any deal, so the site does not take the
    storefront for one refusing reports, and no deal gains evidence or an end.
    A report naming a site whose peer the caller is not is refused."""
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path, payments=payments) as world:
        negotiation_id, data = await accepted_once_deal(world)
        approve(payments, data)
        await world.buyer.settle_agreement(negotiation_id)
        _, site_id = reservation_of(world, negotiation_id)
        report = sign_lease_end(LeaseEndedEvent(
            event_id="administrator-release", capacity_reservation_id="reservation-administrator",
            site_id=site_id, effective_at=world.runtime.lifecycle.clock(), cause="release",
            source_state="leased",
        ), SITE)

        answer = await push(world, report, site_id=site_id)
        # A report naming a site the caller is not the peer of is still refused.
        elsewhere = sign_lease_end(LeaseEndedEvent(
            event_id="elsewhere-release", capacity_reservation_id="reservation-elsewhere",
            site_id="site-elsewhere", effective_at=world.runtime.lifecycle.clock(), cause="release",
            source_state="leased",
        ), SITE)
        with pytest.raises(RefusalError) as refused:
            await push(world, elsewhere, site_id=site_id)

        read = await buyer_read(world.buyer, negotiation_id)
        with sqlite3.connect(world.db.db_path) as conn:
            ends = conn.execute("SELECT count(*) FROM servicing_final_requests").fetchone()[0]
            evidence = conn.execute(
                "SELECT count(*) FROM servicing_evidence_items WHERE evidence_id LIKE 'site-event:%'",
            ).fetchone()[0]
    assert answer.status == "no_deal"
    assert refused.value.status == 403, refused.value
    assert (ends, evidence) == (0, 0)
    assert read.delivery.recorded_end is None and read.delivery.site_reports == []


@pytest.mark.asyncio
async def test_an_activation_lapse_and_its_release_failure_from_one_site_transaction_are_one_end(tmp_path):
    """A once-only deal whose site never made delivery available: the site's
    one transaction records the activation lapse, then the failure to release
    it at the same instant, and pushes both in that order. The lapse is the
    deal's one end, the seller's activation lapse, filed once; the failure is
    retained as that end's evidence and files nothing of its own."""
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path, payments=payments) as world:
        negotiation_id, data = await accepted_once_deal(world)
        approve(payments, data)
        # The site places and commits the reservation, but its fulfillment is
        # never reported active, so nothing is made available.
        world.provisioning.state = "dispatch_pending"
        await world.buyer.settle_agreement(negotiation_id)
        with transaction(world.db.db_path) as conn:
            record = EndSession(conn).read(negotiation_id)
        reservation, site_id = reservation_of(world, negotiation_id)
        at = world.runtime.lifecycle.clock()
        assert record.available_at is None and record.delivery_deadline_seconds is not None
        # The site lapses at or before the deal's own deadline, which end
        # service has not yet counted missed.
        assert at <= record.deadline
        deadline = dict(
            capacity_reservation_id=reservation, site_id=site_id, effective_at=at,
            source_state="leased", claimed_deadline=at, deadline_phase="activation",
        )
        # Event identities are the site's own; the failure's sorts before the
        # lapse's among requests at one instant, so the end is chosen by what
        # each report echoes, not by its order.
        lapse = sign_lease_end(LeaseEndedEvent(event_id="lapse", cause="activation_lapsed", **deadline), SITE)
        failure = sign_lease_end(LeaseEndedEvent(
            event_id="failure", cause="release_failed", reason="teardown failed", **deadline,
        ), SITE)

        answers = [await push(world, report, site_id=site_id) for report in (lapse, failure)]

        read = await buyer_read(world.buyer, negotiation_id)
        with transaction(world.db.db_path) as conn:
            end = EndSession(conn)
            selected = end.selected_end(negotiation_id)
            kinds = {ref: end.classification(negotiation_id, ref).kind
                     for ref in ("site-event:lapse", "site-event:failure")}
            echoed = next(request for request in end.requests(negotiation_id)
                          if request.source_ref == "site-event:failure").controlling_source_ref
        filed = filings(world.db.db_path, negotiation_id)
    assert [answer.status for answer in answers] == ["recorded"] * 2
    assert selected.source_ref == "site-event:lapse"
    assert read.delivery.recorded_end is not None
    assert (read.delivery.recorded_end.source, read.delivery.recorded_end.cause,
            read.delivery.recorded_end.ended_at) == ("lease_ended", "activation_lapsed", at)
    assert kinds == {"site-event:lapse": "activation_lapse", "site-event:failure": "activation_lapse"}
    assert echoed == "site-event:lapse"
    reported = [json.loads(item.body) for item in read.delivery.site_reports]
    assert len(reported) == 2
    assert all(report.model_dump(mode="json") in reported for report in (lapse, failure))
    [filing] = filed
    assert filing.operation_key == stable_ref(negotiation_id, "filing", "site-event:lapse")
    assert len(read.filings) == 1


@pytest.mark.asyncio
async def test_a_settlement_failed_before_the_agreement_s_end_ends_delivery_as_exhaustion(tmp_path):
    """The worker's terminal callback, called as the worker calls it, records the
    settlement's end through the kit's terminal-settlement step, classified
    exhaustion before the Agreement's end, and the lease is torn down once."""
    site = _Site("dispatching")
    runtime, _app_, obligation_ref = await _settled(
        tmp_path, site=site, chain=ChainClient(), escrow=EscrowOnChain(),
    )
    record = await _record(runtime, obligation_ref)

    await runtime.settlement_terminal(record, "failed", "expiration window passed")

    # The step's end is the outcome's one end: the entry's own servicing ends
    # nothing more.
    with transaction(runtime.db.db_path) as conn:
        end = EndSession(conn)
        [request] = end.requests(record.agreement_ref)
        classification = end.classification(record.agreement_ref, request.source_ref)
    assert (request.source_ref, request.cause, request.source) == (
        f"settlement-terminal:{obligation_ref}", "settlement_failed", "settlement",
    )
    assert classification.kind == "exhaustion"
    assert site.terminations == [
        ("reservation-a", stable_ref(record.agreement_ref, "terminate", "terminate")),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("outcome", "collection_state"),
    [
        ("manual_required", "pending"),
        ("collected", "succeeded"),
        # A succeeded collection reaches the callback as the runtime's generic
        # terminal state.
        ("terminal", "succeeded"),
    ],
)
async def test_a_settlement_outcome_saying_nothing_of_an_uncollected_escrow_ends_nothing(
    tmp_path, outcome, collection_state,
):
    site = _Site("dispatching")
    runtime, _app_, obligation_ref = await _settled(
        tmp_path, site=site, chain=ChainClient(), escrow=EscrowOnChain(),
    )
    record = (await _record(runtime, obligation_ref)).model_copy(
        update={"collection_state": collection_state},
    )

    await runtime.settlement_terminal(record, outcome, None)

    with transaction(runtime.db.db_path) as conn:
        end = EndSession(conn)
        assert end.requests(record.agreement_ref) == []
        assert end.selected_end(record.agreement_ref) is None
    assert site.terminations == []
