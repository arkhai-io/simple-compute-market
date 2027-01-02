"""Drive VM failure correction and delayed lawful report correlation.

All identities are public deterministic development fixtures, never suitable for
a public network. Each encounter owns temporary SQLite and in-process HTTP.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from compute_provisioning_contracts import LeaseEndedEvent, sign_lease_end
from core_storefront.service_peers import ServicePeerTrust
from market_arkhai_payments.fixtures import FakePaymentsClient
from market_deal_servicing import EndSession
from market_deal_servicing.evidence import transaction
from market_deal_servicing.journal import Classification, FinalRequest, stable_ref
from market_identity import Ed25519Signer, TrustedIdentitySet, canonical_json

from market_storefront import container
from market_storefront.delivery_lifecycle import VmPhysicalEnd
from market_storefront.end_classification import (
    classification_for,
    resolve_site_corrections,
)
from market_storefront.failure_actions import (
    FulfillmentFailureContext,
    apply_fulfillment_failure_policy,
)
from tests.admission import run_cycle
from tests._settings_overrides import settings_overrides
from tests.integration.test_payment_settlement import LISTING, NEGOTIATION, SELLER
from tests.integration.test_payment_settlement import make as make
from tests.integration.test_rate_delivery import settled_undelivered_deal
from tests.publication_app import SERVICE_SIGNER
from tests.publication_app import SITE as WORLD_SITE
from tests.recurring_world import PAYMENTS_SERVICE, recurring_world, settlement

SITE = Ed25519Signer(b"\x51" * 32)
SITE_ID = "site-test"
RESERVATION = "fixture-vm-reservation"


@pytest.mark.asyncio
@pytest.mark.parametrize("failure,site_first", [(False, True), (True, True), (True, False)])
async def test_site_failure_and_delayed_lawful_evidence_drive_one_physical_end(make, failure, site_first):
    # The end service's physical end, over a site holding the deal's leased
    # reservation; delivered capacity is never released before its callback.
    site = SimpleNamespace(list_reservations=AsyncMock(return_value=[{
        "capacity_reservation_id": RESERVATION,
        "deal_ref": {"negotiation_id": NEGOTIATION}, "state": "leased",
    }]))
    capacity = SimpleNamespace(
        client=lambda: SimpleNamespace(_sites={SITE_ID: site}),
        release=AsyncMock(side_effect=AssertionError("delivered capacity must await its callback")),
    )
    fulfillment = SimpleNamespace(terminate_lease=AsyncMock())
    h = await make(physical=lambda db, _: VmPhysicalEnd(db, capacity=capacity, fulfillment=fulfillment))
    try:
        await h.db.update_listing(listing_id=LISTING, listing_resource={
            "gpu_model": "H200", "gpu_count": 1, "offering_mode": "vm",
            "pool_id": "pool-test", "resource_id": "resource-test",
            "sla": 99.0, "region": "development",
        })
        h.serve()
        await h.settle()
        await h.delivered()
        # The controlled hook stands in for delivery, so the availability the
        # delivery path records for a delivered VM is recorded here.
        with transaction(h.db.db_path) as conn:
            end = EndSession(conn)
            delivered_at = h.lifecycle.clock()
            end.available(
                NEGOTIATION, at=delivered_at, expected_revision=end.read(NEGOTIATION).revision,
                now=delivered_at,
            )
        await h.db.save_capacity_hold(
            negotiation_id=NEGOTIATION, listing_id=LISTING, capacity_reservation_id=RESERVATION,
        )
        await h.db.update_vm_delivery(negotiation_id=NEGOTIATION, capacity_reservation_id=RESERVATION)
        trust = ServicePeerTrust(h.db.db_path, {
            "fixture-site": ("service", SITE_ID, TrustedIdentitySet(identities=(SITE.identity,))),
        })
        trust.seed()
        container.resolved_service_peer_trust = trust
        now = h.lifecycle.clock()
        ref = "site-event:fixture-end"
        event = LeaseEndedEvent(
            event_id="fixture-end", capacity_reservation_id=RESERVATION, site_id=SITE_ID,
            effective_at=now, cause="force_release" if failure else "release",
            source_state="leased", caller=SITE.identity if failure else SELLER.identity,
            reason="development failure" if failure else stable_ref(NEGOTIATION, "terminate", "terminate"),
        )
        body = canonical_json(sign_lease_end(event, SITE))
        if site_first:
            h.lifecycle.ingress.site_report(NEGOTIATION, body=body, headers={})
        with transaction(h.db.db_path) as conn:
            end = EndSession(conn)
            classification = classification_for(end, NEGOTIATION, ref)
            if failure and site_first:
                assert classification.kind == "unentitled_withdrawal"
                assert len([intent for intent in end.intents(NEGOTIATION) if intent.kind == "filing"]) == 1
            elif not failure:
                assert classification is None
                request = FinalRequest(
                    negotiation_id=NEGOTIATION, source_ref="fixture-surrender", ended_at=now,
                    observed_at=now, actor=SELLER.identity, cause="buyer_surrender",
                    source="end_delivery", evidence_refs=["fixture-receipt"],
                )
                end.record_end(request, now=now, classification=Classification(
                    kind="buyer_surrender", evidence_refs=request.evidence_refs,
                ))
                resolve_site_corrections(end, NEGOTIATION, now=now)
                assert classification_for(end, NEGOTIATION, ref).kind == "buyer_surrender"
                assert not [intent for intent in end.intents(NEGOTIATION) if intent.kind == "filing"]
        # Recovery of the original report must not rewrite its initially absent
        # controlling-source field after later evidence resolves classification.
        if site_first:
            h.lifecycle.ingress.site_report(NEGOTIATION, body=body, headers={})
        await h.lifecycle.end.drive_physical(NEGOTIATION)
        with settings_overrides(**{"fulfillment.failure_policy.actions": ["release_capacity"]}):
            result = await apply_fulfillment_failure_policy(h.db, FulfillmentFailureContext(
                negotiation_id=NEGOTIATION, listing_id=LISTING,
                capacity_reservation_id=RESERVATION, reason="provisioning_failed",
                source="settlement_provisioning",
            ))
            assert result.state == "tearing_down"
        capacity.release.assert_not_awaited()
        assert fulfillment.terminate_lease.await_args.kwargs["reason"] == stable_ref(
            NEGOTIATION, "terminate", "terminate",
        )
        with transaction(h.db.db_path) as conn:
            end = EndSession(conn)
            assert len([intent for intent in end.intents(NEGOTIATION) if intent.kind == "terminate"]) == 1
            assert end.view(NEGOTIATION).progress == "tearing_down"
            correction = classification_for(end, NEGOTIATION, "fulfillment-failure:" + RESERVATION)
            assert correction.kind == ("provisioning_failure" if failure else "buyer_surrender")
            if not site_first:
                assert len([intent for intent in end.intents(NEGOTIATION) if intent.kind == "filing"]) == 1
                assert end.view(NEGOTIATION).recorded_end.source == "fulfillment_failure"
        h.lifecycle.capacity_released(RESERVATION, SITE_ID)
        with transaction(h.db.db_path) as conn:
            assert EndSession(conn).view(NEGOTIATION).progress == "released"

    finally:
        container.resolved_service_peer_trust = None


@pytest.mark.asyncio
async def test_the_release_policy_adopts_the_failure_the_delivery_path_recorded(make):
    """The delivery path records the failure it observed with its own
    classification and filing; the configured release then drives that end and
    records no second one."""
    h = await make()
    h.serve()
    await h.settle()
    await h.delivered()
    now = h.lifecycle.clock()
    source = "delivery:fulfillment-failed:fixture-fulfillment"
    with transaction(h.db.db_path) as conn:
        end = EndSession(conn)
        request = FinalRequest(
            negotiation_id=NEGOTIATION, source_ref=source, ended_at=now, observed_at=now,
            actor=SELLER.identity, cause="provisioning_failed", source="delivery", evidence_refs=[source],
        )
        end.record_end(
            request, now=now,
            classification=Classification(kind="provisioning_failure", evidence_refs=[source]),
            filing_intent=end.failure_filing(request, now=now, delivered=False),
        )

    with settings_overrides(**{"fulfillment.failure_policy.actions": ["release_capacity"]}):
        await apply_fulfillment_failure_policy(h.db, FulfillmentFailureContext(
            negotiation_id=NEGOTIATION, listing_id=LISTING, reason="provisioning_failed",
            source="compute_delivery",
        ))

    with transaction(h.db.db_path) as conn:
        end = EndSession(conn)
        assert [request.source_ref for request in end.requests(NEGOTIATION)] == [source]
        assert len([intent for intent in end.intents(NEGOTIATION) if intent.kind == "filing"]) == 1


@pytest.mark.asyncio
async def test_a_lapse_at_the_deals_own_deadline_is_its_one_end_and_is_filed_once(make):
    """A lapse the site reports at the deal's own delivery deadline ends the deal.

    The site's activation deadline and the storefront's run from one agreed
    instant, so a lapse can fall exactly at the deal's own deadline, before end
    service counts that deadline missed: it is classified on receipt as the
    seller's activation lapse, with its filing, and admission past the deadline
    records no second end and files nothing more.
    """
    h = await make(delivery_deadline_seconds=300)
    try:
        h.serve()
        await h.settle()
        await h.delivered()
        await h.db.save_capacity_hold(
            negotiation_id=NEGOTIATION, listing_id=LISTING, capacity_reservation_id=RESERVATION,
        )
        await h.db.update_vm_delivery(negotiation_id=NEGOTIATION, capacity_reservation_id=RESERVATION)
        trust = ServicePeerTrust(h.db.db_path, {
            "fixture-site": ("service", SITE_ID, TrustedIdentitySet(identities=(SITE.identity,))),
        })
        trust.seed()
        container.resolved_service_peer_trust = trust
        with transaction(h.db.db_path) as conn:
            record = EndSession(conn).read(NEGOTIATION)
        # Nothing was made available, and the report arrives before the deadline passes.
        assert record.available_at is None and record.deadline is not None
        assert h.lifecycle.clock() <= record.deadline
        event = LeaseEndedEvent(
            event_id="fixture-lapse", capacity_reservation_id=RESERVATION, site_id=SITE_ID,
            effective_at=record.deadline, cause="activation_lapsed", source_state="leased",
            claimed_deadline=record.deadline, deadline_phase="activation",
        )
        h.lifecycle.ingress.site_report(
            NEGOTIATION, body=canonical_json(sign_lease_end(event, SITE)), headers={},
        )
        ref = "site-event:fixture-lapse"

        def filings(end):
            return [intent for intent in end.intents(NEGOTIATION) if intent.kind == "filing"]

        with transaction(h.db.db_path) as conn:
            end = EndSession(conn)
            assert classification_for(end, NEGOTIATION, ref).kind == "activation_lapse"
            assert end.view(NEGOTIATION).recorded_end.source == "lease_ended"
            assert len(filings(end)) == 1
            admission = end.admit(
                NEGOTIATION, record.phase, end.read(NEGOTIATION).revision, now=record.deadline + 1,
            )
            assert admission.status == "ended" and admission.ended_at == record.deadline
            assert [request.source_ref for request in end.requests(NEGOTIATION)] == [ref]
            assert len(filings(end)) == 1
    finally:
        container.resolved_service_peer_trust = None


def _filings(end, negotiation_id):
    return [intent for intent in end.intents(negotiation_id) if intent.kind == "filing"]


@pytest.mark.asyncio
async def test_a_direct_release_failure_and_its_lapse_are_one_end_filed_once(make):
    """One site transaction that lapses a lease and then fails to release it
    reports both, at one instant: the lapse is the deal's one end, the release
    failure is kept as that end's evidence, and the failure is filed once."""
    h = await make(delivery_deadline_seconds=300)
    try:
        h.serve()
        await h.settle()
        await h.delivered()
        await h.db.save_capacity_hold(
            negotiation_id=NEGOTIATION, listing_id=LISTING, capacity_reservation_id=RESERVATION,
        )
        await h.db.update_vm_delivery(negotiation_id=NEGOTIATION, capacity_reservation_id=RESERVATION)
        trust = ServicePeerTrust(h.db.db_path, {
            "fixture-site": ("service", SITE_ID, TrustedIdentitySet(identities=(SITE.identity,))),
        })
        trust.seed()
        container.resolved_service_peer_trust = trust
        with transaction(h.db.db_path) as conn:
            record = EndSession(conn).read(NEGOTIATION)
        assert record.available_at is None and record.deadline is not None
        lapsed_at = record.deadline

        def report(event_id, cause):
            return canonical_json(sign_lease_end(LeaseEndedEvent(
                event_id=event_id, capacity_reservation_id=RESERVATION, site_id=SITE_ID,
                effective_at=lapsed_at, cause=cause, source_state="leased",
                claimed_deadline=lapsed_at, deadline_phase="activation",
            ), SITE))

        h.lifecycle.ingress.site_report(NEGOTIATION, body=report("fixture-lapse", "activation_lapsed"), headers={})
        h.lifecycle.ingress.site_report(
            NEGOTIATION, body=report("fixture-release-failure", "release_failed"), headers={},
        )
        lapse, failure = "site-event:fixture-lapse", "site-event:fixture-release-failure"

        with transaction(h.db.db_path) as conn:
            end = EndSession(conn)
            requests = {request.source_ref: request for request in end.requests(NEGOTIATION)}
            view = end.view(NEGOTIATION)
            assert set(requests) == {lapse, failure}
            assert end.selected_end(NEGOTIATION).source_ref == lapse
            assert (view.recorded_end.cause, view.recorded_end.ended_at) == ("activation_lapsed", lapsed_at)
            assert classification_for(end, NEGOTIATION, lapse).kind == "activation_lapse"
            assert classification_for(end, NEGOTIATION, failure).kind == "activation_lapse"
            assert requests[failure].controlling_source_ref == lapse
            assert len(view.site_reports) == 2
            assert len(_filings(end, NEGOTIATION)) == 1
    finally:
        container.resolved_service_peer_trust = None


@pytest.mark.asyncio
async def test_a_recurring_deals_lapse_waits_for_a_payment_observation_then_is_the_sellers_lapse(tmp_path):
    """A recurring deal's buyer ends it at the payment authority, so a site's
    activation lapse is not classified while an observation of that authority
    made at or after the lapse is still awaited: it is recorded pending, and
    nothing is filed. The servicing cycle reads the authority, and its site-report
    correction then classifies the lapse as the seller's, filed once."""
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    negotiation_id, data, record = await settled_undelivered_deal(tmp_path, payments)
    assert record.deadline is not None
    lapsed_at = record.committed_at + 60
    now = record.committed_at + 120
    assert now < record.deadline
    ref = "site-event:fixture-recurring-lapse"
    async with recurring_world(tmp_path) as world, settlement(world, payments=payments, clock=lambda: now) as settled:
        path = world.app.db.db_path
        await world.app.db.save_capacity_hold(
            negotiation_id=negotiation_id, listing_id=None, capacity_reservation_id=RESERVATION,
        )
        # The world's provisioning peer is the site's trusted authority, so it
        # signs the report as the site.
        report = sign_lease_end(LeaseEndedEvent(
            event_id="fixture-recurring-lapse", capacity_reservation_id=RESERVATION, site_id=WORLD_SITE,
            effective_at=lapsed_at, cause="activation_lapsed", source_state="reserved",
            claimed_deadline=lapsed_at, deadline_phase="activation",
        ), SERVICE_SIGNER)
        settled.lifecycle.ingress.site_report(negotiation_id, body=canonical_json(report), headers={})

        with transaction(path) as conn:
            end = EndSession(conn)
            observed_at = end.payment_observed_at(negotiation_id, data.transaction_id)
            assert observed_at is None or observed_at < lapsed_at
            assert [request.source_ref for request in end.requests(negotiation_id)] == [ref]
            assert classification_for(end, negotiation_id, ref) is None
            assert _filings(end, negotiation_id) == []

        # The payment authority is next read at an instant after the lapse.
        payments.observed_at = now
        await run_cycle(world.app.client, "deal-servicing")

        with transaction(path) as conn:
            end = EndSession(conn)
            assert end.payment_observed_at(negotiation_id, data.transaction_id) >= lapsed_at
            assert [request.source_ref for request in end.requests(negotiation_id)] == [ref]
            assert classification_for(end, negotiation_id, ref).kind == "activation_lapse"
            assert end.selected_end(negotiation_id).source_ref == ref
            assert len(_filings(end, negotiation_id)) == 1
