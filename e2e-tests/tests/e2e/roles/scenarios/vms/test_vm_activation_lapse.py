"""The site reclaims a lease its storefront never delivered, at the activation deadline.

A hosted VM deal in ``arkhai.payments.v1`` whose Agreement starts later is
approved and committed: the commit carries the deal's accepted delivery
deadline, and the site records the lease's activation deadline from it, the
Agreement's start plus that deadline, since the start follows the commit. The
storefront's loops are held, so its delivery re-drive never runs and nothing is
dispatched, as for a storefront that stopped before delivery. Lane time is then
set a second short of the activation deadline, where one lease-watchdog cycle
leaves the lease alone, and then to the deadline, where one cycle reclaims it:
nothing was dispatched, so the release is proven at once and the capacity
returned, and the site's signed lease-end report states the activation lapse,
its deadline and its phase. One event-delivery cycle of the provisioning
service then delivers the report and the capacity-released callback to the
storefront, which classifies the lapse as the seller's failure on receipt, the
report's instant being the deal's own deadline, which end service counts missed
only after it, journaling its filing. A deal-servicing step past the deadline then
sends that filing, the deal's one, and records no second end.

The storefront's loops, Alice's, fulfillment convergence, the lease watchdog,
event delivery, the capacity-reservation watchdog and Alice's provisioning
service are held for the module, so every effect asserted is one a stage asked
for: the watchdog cycle that reclaims the lease records its report, and the
event-delivery cycle stepped after it is what sends it. The
deal's resource, host and pool are its own (``host_registry.py``). The deal
settles against the lane's payments double and files at its mediation double,
whose missing targets are a blocked skip, as is a run whose lane time is not
injected. Mock delivery is never evidence of a real guest, and none is created
here.
"""

from __future__ import annotations

import base64
import dataclasses
import json
import logging
from datetime import datetime, timedelta, timezone

import injected_time
import pytest
from compute_provisioning_contracts.lease_ends import SignedLeaseEndedReport, verify_lease_end
from market_arkhai_payments import PaymentApproval, PaymentSettlementData
from market_deal_lifecycle_contracts.models import RecordedEnd

from tests.e2e.roles.helpers.compute_deal import (
    advance_storefront,
    assert_lease_watchdog_held,
    latest_stage_event_id,
    wait_for_stage_event,
)
from tests.e2e.roles.helpers.compute_deal_stages import (
    WINDOW_TOLERANCE,
    reach_agreement_instant,
    utc_instant,
)
from tests.e2e.roles.helpers.domain_deal import require_state
from tests.e2e.roles.helpers.mediation import configured_mediation
from tests.e2e.roles.helpers.payments import (
    buyer_payments_client,
    configured_payments,
    payment_setting,
)
from tests.e2e.roles.scenarios.vms.composed_listing import (
    delivery_deadline_seconds,
    payments_settlement,
)
from tests.e2e.roles.scenarios.vms.conftest import (
    _provisioning_authority_trust,
    capacity_site_id,
    capacity_source_for,
)
from tests.e2e.roles.scenarios.vms.host_registry import (
    E2E_ACTIVATION_LAPSE_HOST,
    E2E_ACTIVATION_LAPSE_POOL_ID,
)
from tests.e2e.roles.scenarios.vms.payment_deal import commit, lifecycle_read
from tests.e2e.roles.scenarios.vms.test_full_deal import OFFER_RESOURCE
from tests.helpers.provisioning import lease_view
from tests.helpers.storefront import open_negotiation

#: This scenario's own resource, the canonical deal's shape under another id. A
#: listing's binding to its resource outlives the listing, so whichever scenario
#: on a shared stack lists a resource second is refused.
LAPSE_RESOURCE_ID = "compute-e2e-activation-lapse-001"
#: How far ahead the deal's Agreement starts: room to negotiate, approve and
#: commit it while lane time stands, so the start is the later anchor of the
#: site's activation deadline.
START_LEAD = timedelta(seconds=60)

pytestmark = [
    # The payments and mediation targets first, so a run without either is a
    # blocked skip before any hold or write. Then the holds, taken before, and
    # released after, every other fixture of the module; the lane's cleanup
    # follows them, so it runs while the holds stand.
    pytest.mark.usefixtures(
        "payments_config", "mediation_target", "storefront_loops_held", "alice_loops_held",
        "fulfillment_convergence_held", "lease_watchdog_held",
        "event_delivery_held", "capacity_reservation_watchdog_held", "alice_provisioning_held",
        "registry_loops_held",
        "ensure_storefront_resumed", "reap_buyer_settle_subprocess", "release_reserved_resources",
        "lane_doubles_evidence",
    ),
    pytest.mark.e2e_vm_activation_lapse,
]

log = logging.getLogger(__name__)


@pytest.fixture(scope="module")
def payments_config():
    config = configured_payments()
    assert payment_setting("SELLER_ACCOUNT"), "PAYMENTS.SELLER_ACCOUNT is required for the listing"
    return config


@pytest.fixture(scope="module")
def mediation_target():
    """The dispute authority the seller's failure is filed at: a blocked skip
    when none is configured, a failure when the lane's own is not ready."""
    return configured_mediation()


@pytest.fixture(scope="module")
def deal_driver(deal_driver):
    """The VM deal driver over this scenario's own executor, pool, and resource."""
    return dataclasses.replace(
        deal_driver, reserved_resource_id=LAPSE_RESOURCE_ID,
        host=E2E_ACTIVATION_LAPSE_HOST, pool_id=E2E_ACTIVATION_LAPSE_POOL_ID,
    )


@dataclasses.dataclass
class LapseState:
    """What each stage hands the next: the deal, its reservation and deadline."""

    negotiation_id: str | None = None
    reservation_id: str | None = None
    deadline: datetime | None = None
    events_since: int | None = None
    report: SignedLeaseEndedReport | None = None
    recorded_end: RecordedEnd | None = None
    filing_ref: str | None = None


@pytest.fixture(scope="module")
def lapse() -> LapseState:
    return LapseState()


def _instant(value: datetime) -> int:
    return int(value.astimezone(timezone.utc).timestamp())


def _dispatches(storefront_admin_client, negotiation_id: str, since_id: int) -> list:
    events = storefront_admin_client.get_events_sync(
        stage="provision", negotiation_id=negotiation_id, since_id=since_id, limit=500,
    )
    return [event for event in events.events if event.event == "job_submitted"]


def test_01_a_deal_starting_later_is_committed_with_its_accepted_deadline(
    payments_config, lapse, deal_driver, storefront_seller_client, storefront_client,
    storefront_admin_client, registry_client, provisioning_client, site_capacity,
):
    """The commit carries the accepted deadline, and the site records it from the start.

    The listing publishes the clause's delivery deadline, below the pool's
    provider default. The deal is negotiated to start ``START_LEAD`` ahead,
    approved at the payments double and committed; the commit's delivery commits
    the Agreement's window and waits for its start. The lease is leased,
    unactivated, with nothing dispatched, and its activation deadline is the
    Agreement's start plus the accepted deadline.
    """
    accepted_deadline = delivery_deadline_seconds()
    resource = {**OFFER_RESOURCE, "resource_id": LAPSE_RESOURCE_ID}
    deal_driver.seed_supply()
    listing_id = storefront_seller_client.create_listing_sync({
        "listing_resource": resource, "capacity_source": capacity_source_for(resource),
        "max_duration_seconds": 3600,
        "settlements": [payments_settlement(
            seller_account=str(payment_setting("SELLER_ACCOUNT")),
            dispute_window=str(payment_setting("DISPUTE_WINDOW", "P7D")),
        )],
    }).listing_id
    listing = registry_client.get_listing_sync(listing_id).listing
    (option,) = listing.additional_properties["settlement_options"]
    assert option["settlement"]["schema"] == "arkhai.payments.v1", option
    assert option["lifecycle"]["delivery_deadline_seconds"] == accepted_deadline, option

    asked = injected_time.now_datetime() + START_LEAD
    terms = deal_driver.provision_terms()
    terms["payload"]["start_utc"] = asked.isoformat().replace("+00:00", "Z")
    opened = open_negotiation(
        storefront_client,
        listing_id=listing_id, initial_amount=1000000, provision_terms=terms,
        settlement_selection={
            "option_id": option["option_id"],
            "settlement": {"schema": "arkhai.payments.v1",
                           "payer_account": str(payment_setting("BUYER_ACCOUNT"))},
            "expiration_unix": injected_time.now() + 300,
        },
    )
    negotiation_id = opened["negotiation_id"]
    accepted = opened
    if opened["action"] == "counter":
        accepted = storefront_client.negotiate_continue_sync(negotiation_id, {
            "buyer_principal": storefront_client.principal.model_dump(mode="json"),
            "action": "accept",
        }).to_dict()
    assert accepted["action"] == "accept", accepted
    raw = base64.b64decode(accepted["agreement_bytes"], validate=True)
    agreement = json.loads(raw)
    start = utc_instant(agreement["start_utc"])
    assert abs(start - asked) < WINDOW_TOLERANCE, (agreement, asked)

    data = PaymentSettlementData.parse(accepted["settlement_data"])
    approval = PaymentApproval(
        payments_config, str(payment_setting("BUYER_ACCOUNT")),
        client_for_owner=lambda owner: buyer_payments_client(payments_config, owner),
    )
    assert storefront_client.settle_agreement_sync(negotiation_id).status == "pending"
    assert approval.approve(raw, data.to_wire()) == data.transaction_id
    mark = latest_stage_event_id(storefront_admin_client, negotiation_id=negotiation_id)
    committed = commit(negotiation_id, data.transaction_id)
    assert committed.outcome.status == "accepted", committed
    # The commit's delivery runs in the background; its ``reserved`` event
    # follows the site's commit.
    wait_for_stage_event(
        storefront_admin_client, "provision", "reserved",
        negotiation_id=negotiation_id, since_id=mark, timeout=30.0,
    )
    assert injected_time.now_datetime() < start, (
        f"the deal was committed after its Agreement start {start.isoformat()}; raise START_LEAD"
    )

    (reservation,) = site_capacity.reservations_for_negotiation(negotiation_id)
    assert reservation["state"] == "leased", reservation
    reservation_id = reservation["capacity_reservation_id"]
    lease = lease_view(provisioning_client, reservation_id)
    deadline = start + timedelta(seconds=accepted_deadline)
    assert lease.activation_deadline_utc == deadline, (lease, deadline)
    assert lease.activated_at_utc is None, lease
    assert lease.status.value == "active", lease
    assert storefront_client.get_settle_status_sync(negotiation_id).fulfillment_id is None
    assert _dispatches(storefront_admin_client, negotiation_id, mark) == []
    lapse.negotiation_id, lapse.reservation_id = negotiation_id, reservation_id
    lapse.deadline, lapse.events_since = deadline, mark
    log.info("[01] deal %s committed; its lease %s is due at %s",
             negotiation_id, reservation_id, deadline.isoformat())


def _blocked_on_wall_time(lane_time) -> None:
    """A blocked skip unless lane time is injected: the stages step the watchdog a
    second short of an instant and then at it, which only a set time reaches."""
    if lane_time is None:
        pytest.skip("blocked: the run has no lane time, and the lease's activation deadline "
                    "and the second before it are instants only injected lane time reaches")
    if not lane_time.injected:
        pytest.skip("blocked: a wall-time run, whose target sets no time, cannot step the "
                    "watchdog a second before the lease's activation deadline and then at it")


def _released_events(storefront_admin_client, reservation_id: str) -> list:
    """The storefront's ``capacity_released`` stage events for one reservation,
    read page by page from the first, since a page holds the oldest events after
    its cursor."""
    found, mark = [], 0
    while True:
        page = storefront_admin_client.get_events_sync(stage="fulfillment", since_id=mark, limit=500)
        found += [event for event in page.events if event.event == "capacity_released"
                  and event.data.get("capacity_reservation_id") == reservation_id]
        mark = max((event.id for event in page.events), default=mark)
        if not page.truncated or not page.events:
            return found


def test_02_the_watchdog_leaves_the_lease_short_of_its_deadline(
    lapse, provisioning_client, lane_time,
):
    """A second before the activation deadline, a watchdog cycle leaves the lease leased."""
    require_state(lapse, "reservation_id", "deadline")
    _blocked_on_wall_time(lane_time)
    assert_lease_watchdog_held(provisioning_client)
    reach_agreement_instant(lane_time, lapse.deadline - timedelta(seconds=1))
    provisioning_client.check_leases_sync()
    lease = lease_view(provisioning_client, lapse.reservation_id)
    assert lease.status.value == "active" and not lease.end_reports, lease


def test_03_at_its_deadline_the_site_reclaims_the_undelivered_lease(
    lapse, provisioning_client, storefront_client, storefront_admin_client, site_capacity,
    lane_time,
):
    """At the activation deadline one watchdog cycle reclaims the lease.

    Nothing was dispatched, so the lease is released directly, its capacity
    returned at once, and the site's one signed report states the lapse: cause
    ``activation_lapsed``, the activation deadline as its claimed deadline, phase
    ``activation``, effective at that deadline.
    """
    require_state(lapse, "negotiation_id", "reservation_id", "deadline")
    _blocked_on_wall_time(lane_time)
    assert_lease_watchdog_held(provisioning_client)
    deadline = reach_agreement_instant(lane_time, lapse.deadline)
    provisioning_client.check_leases_sync()

    lease = lease_view(provisioning_client, lapse.reservation_id)
    assert lease.status.value == "released", lease
    (report,) = lease.end_reports
    event = verify_lease_end(
        report, capacity_reservation_id=lapse.reservation_id, site_id=capacity_site_id(),
        expected_sites=_provisioning_authority_trust(),
    )
    assert event.cause == "activation_lapsed", event
    assert event.deadline_phase == "activation", event
    assert event.claimed_deadline == _instant(deadline) == event.effective_at, event
    (reservation,) = site_capacity.reservations_for_negotiation(lapse.negotiation_id)
    assert reservation["state"] == "released", reservation
    assert storefront_client.get_settle_status_sync(lapse.negotiation_id).fulfillment_id is None
    assert _dispatches(storefront_admin_client, lapse.negotiation_id, lapse.events_since) == []
    lapse.report = report


def test_04_the_report_reaches_the_storefront_and_is_the_seller_s_failure(
    lapse, storefront_admin_client, provisioning_client,
):
    """The storefront holds the site's report as the deal's end, and its release.

    One event-delivery cycle of the provisioning service pushes the report and
    the capacity-released callback, whatever its timer has done. The storefront
    keeps the exact report and records it as the deal's end: the lapse, at the
    deal's own deadline, which end service counts missed only after it, with the
    seller's failure filing journaled and not yet sent. The capacity-released
    callback marks the deal released, once.
    """
    require_state(lapse, "negotiation_id", "reservation_id", "deadline", "report")
    provisioning_client.run_event_delivery_cycle_sync()
    assert len(_released_events(storefront_admin_client, lapse.reservation_id)) == 1
    view = lifecycle_read(lapse.negotiation_id)
    (kept,) = view.delivery.site_reports
    assert SignedLeaseEndedReport.model_validate_json(kept.body) == lapse.report
    end = view.delivery.recorded_end
    assert end is not None, view
    assert end.ended_at == _instant(lapse.deadline), end
    assert end.cause == "activation_lapsed" and end.source == "lease_ended", end
    assert view.delivery.progress == "released", view
    (filing,) = view.filings
    assert filing.outcome.status == "pending", filing
    lapse.recorded_end, lapse.filing_ref = end, filing.intent_ref


def test_05_servicing_past_the_deadline_files_the_failure_once(
    lapse, storefront_admin_client, lane_time,
):
    """Past the deal's own deadline, a deal-servicing step sends the filing once.

    End service now counts the deadline missed and records no second end: the
    lapse, at that deadline, is already the deal's end. The step sends the
    lapse's filing, which the mediation double accepts, and a second step sends
    nothing more.
    """
    require_state(lapse, "negotiation_id", "deadline", "recorded_end", "filing_ref")
    _blocked_on_wall_time(lane_time)
    reach_agreement_instant(lane_time, lapse.deadline + timedelta(seconds=1))
    advance_storefront(storefront_admin_client, "deal-servicing")
    view = lifecycle_read(lapse.negotiation_id)
    assert view.delivery.recorded_end == lapse.recorded_end, view
    (filing,) = view.filings
    assert filing.intent_ref == lapse.filing_ref and filing.outcome.status == "accepted", filing
    advance_storefront(storefront_admin_client, "deal-servicing")
    again = lifecycle_read(lapse.negotiation_id)
    assert again.delivery.recorded_end == lapse.recorded_end, again
    assert again.filings == view.filings, again
