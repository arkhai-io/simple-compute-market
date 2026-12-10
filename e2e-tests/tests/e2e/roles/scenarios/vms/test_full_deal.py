"""Full buyer-seller deal lifecycle — sequential e2e test suite.

VM's run of the compute family's canonical deal, through the provisioning mock
profile. The stages VM shares with bare metal, and the mock-lane stages that hold
and release its jobs at the mock rules' gates, are defined once in
``helpers/compute_deal_stages.py`` and declared here, in order, by subclassing;
VM's own stages (02b, 03a, 03b, 09a2, 09bb, and the later deals' 12a–12c and
13a–13d) are inserted in place, and
``VmComputeDealDriver`` supplies VM's part of them.

Stage map
---------
Phase 0 — E2E readiness (all services healthy, no state changes)
  00a  Storefront reachable:    GET /health → status=ok, database=ok
  00b  Registry reachable:      GET /api/v1/system/status → checks.registry=ok
  00c  Provisioning ready:      GET provisioning /api/v1/system/status →
                                checks.execution=ok, every component ready
  00c2 Contract pins agree:     storefront and provisioning report one major
  00d  Negotiation strategy viable: checks.negotiation_strategy not exit-on-probe
  00e  Provisioning mock mode:  GET /api/v1/system/status → execution.mocked
  00g  Alkahest configured:     GET /api/v1/system/status → checks.alkahest=ok
                                gates Phase 7b (on-chain escrow verification)
  00h  Provisioning→storefront: GET provisioning /api/v1/system/status →
                                checks.storefront=ok, checks.storefront_auth=ok

Phase 2 — Listing creation (paused)
  02b  Create listing paused + confirm:
         POST /listings/create paused=True → listing_id
         GET /api/v1/listings/{id} → status=open, paused=True
         GET registry/listings → listing absent (publish suppressed)

Phase 3 — Registry publication
  03a  Validate listing publishable: POST registry /api/v1/listings/validate-publish → valid=True
  03b  Resume + registry confirm:
         POST /api/v1/listings/{id}/resume → registry_status=published
         (the publisher is created lazily on this first signed publish)
         GET registry/listings → listing present

Phase 4 — Registry publication
  04a  Primary registry: listing visible in the registry used by this topology

Phase 5 — Negotiation lifecycle
  05a  Evaluate-negotiate dry-run:
         POST /api/v1/admin/listings/{id}/evaluate-negotiate → would_negotiate=True
  05b  Negotiation starts + visible + round confirmed:
         POST /api/v1/negotiate/new → negotiation_id
         GET /api/v1/listings/{id}/negotiations → thread visible
         stage_events: round_decided with decision != exit

Phase 6 — Negotiation settlement
  06b  Force-accept + terminal state:
         Guard: no exit events before force-accept
         POST .../force-accept → action=accept
         GET .../negotiations/{neg_id} → terminal_state=success;
                                          escrows=[] (none until phase 7)

Phase 7 — On-chain escrow + provisioning gate setup
  07   Create real escrow_uid
  07a  Add provisioning mock rule (pause_before_result=True)
  07b  Verify escrow via storefront dry-run

Phase 8 — Settlement pipeline
  08a  Evaluate settle dry-run → would_submit=True, host chosen
  08c  Evaluate provisioning job dry-run → the create rule would match and pause
  08b  Settlement submitted + fulfillment dispatched:
         wait until the Agreement start is a few seconds behind (late settlement)
         POST /api/v1/settle/{uid} → status=provisioning
         wait_for_stage_event(provision, job_submitted)
         GET /settle/{uid}/status → fulfillment_id present, state=dispatching
         (resource identity is confirmed later, via admin introspection, at 09c)

Phase 9 — Provisioning completion
  08b2 Release the create gate and drain the job
  09a  Advance convergence → fulfillment active
  09b  Settlement ready + credentials + listing closed:
         wait_for_settlement (server-side long-poll) → ready=True, status=ready
         GET /settle/{uid}/status → status=ready, tenant_credentials present
         GET /api/v1/listings/{id} → status=closed
         GET .../negotiations/{neg_id} → primary escrow status=ready,
                                          fulfillment_uid populated
  09c  Lease recorded:
         GET provisioning /api/v1/leases/by-escrow/{uid} -> active/pending lease,
         its window the Agreement's although settlement came later, and its
         activation recorded after settlement

Phase 10 — Lease expiry and durable teardown
  09c2 Arm the provider teardown gate.
  10a  Assert the module's lease-watchdog hold and back-date the lease end so
       the watchdog reads it as expired. Expiry is what ends a lease in
       production; admin interruption is an escape hatch for a deal sold as
       interruptible and is covered elsewhere.
  10b  Run one lease cycle → reservation releasing, fulfillment id recorded,
       fulfillment teardown_dispatch_pending, capacity still held.

Phase 11 — Fulfillment convergence and resource release
  11a  Run one fulfillment cycle → tearing_down while capacity remains held.
  11a2 Release the teardown gate and drain provider teardown.
  11b  Converge to torn_down, run one lease cycle → released; observe
       storefront release, capacity reuse, and cleanup.

Phase 12 — Buyer surrender on a second deal
  12a  Republish the freed capacity and deliver another deal.
  12b  Surrender twice through the canonical lifecycle client; verify one
       signed site report while provider teardown remains gated.
  12c  Complete provider teardown, then observe the capacity-return callback;
       the original end and report remain unchanged and capacity releases once.

Phase 13 — Delivery timing on the freed capacity (delivery_timing_deal.py)
  13a  A deal whose Agreement starts later: committed at settlement under its
       window, nothing dispatched, nor after a resume-pass step before the start.
  13b  Once the start is reached, a resume-pass step dispatches it; after
       convergence another activates the lease, and the deal is ready.
  13c  The buyer ends it; teardown completes and the capacity returns.
  13d  A deal whose acceptance hold is released and whose resource is taken:
       settlement finds no capacity, the seller's failure is recorded, nothing
       is dispatched and no reservation is placed.
"""

from __future__ import annotations

import logging

import pytest
from market_alkahest.alkahest import (
    get_alkahest_network,
    resolve_alkahest_address_config,
)
from market_alkahest.dev_chain import anvil_address_book_path
from registry_client import ValidatePublishRequest

from tests.e2e.roles.helpers.compute_deal import advance_storefront
from tests.e2e.roles.helpers.compute_deal_stages import (
    DEAL_TOKEN,
    DURATION_HOURS,
    LISTED_HOURLY_RATE,
    Stage00_LifecycleHeld,
    Stage00a_StorefrontHealth,
    Stage00b_RegistryReachable,
    Stage00c_ProvisioningHealth,
    Stage00c2_ProvisioningContractPins,
    Stage00d_NegotiationStrategy,
    Stage00e_ProvisioningMockMode,
    Stage00f1_ExecutorHostRegistry,
    Stage00g_AlkahestConfigured,
    Stage00h_ProvisioningStorefrontLink,
    Stage04a_PrimaryRegistryPublish,
    Stage05a_EvaluateNegotiate,
    Stage05b_NegotiationStartsAndVisible,
    Stage06b_ForceAcceptAndTerminal,
    Stage07_OnChainEscrow,
    Stage07a_ArmCreateGate,
    Stage07b_VerifyEscrow,
    Stage08a_EvaluateSettle,
    Stage08b2_ReleaseCreateGateAndDrain,
    Stage08b_SettlementSubmittedAndJobQueued,
    Stage08c_EvaluateProvisioningJob,
    Stage09a_FulfillmentConvergesToActive,
    Stage09b_SettlementReadyAndCredentials,
    Stage09c1_LateSettlementKeepsTheWindow,
    Stage09c2_ArmTeardownGate,
    Stage09c_LeaseRecorded,
    Stage10a_LeaseExpirySetup,
    Stage10b_LeaseCycleBeginsTeardown,
    Stage11a2_ReleaseTeardownGateAndDrain,
    Stage11a_TeardownDispatch,
    Stage11b_TeardownCompletion,
    Stage11c_LeaseEventsRecorded,
)
from tests.e2e.roles.scenarios.vms.compute_deal_driver import E2E_RESOURCE_ID
from tests.e2e.roles.helpers.domain_deal import require_state
from tests.e2e.roles.scenarios.vms.conftest import (
    DealState,
    capacity_source_for,
    step_listing_reconciliation,
)

from tests.e2e.roles.scenarios.vms.lifecycle_deal import (
    TypedLifecycleBuyer, Stage12a_SecondDealActive, Stage12b_BuyerSurrendersTwice,
    Stage12c_CapacityReleasedOnce,
)
from tests.e2e.roles.scenarios.vms.delivery_timing_deal import (
    Stage13a_ForwardDealCommittedAndWaiting,
    Stage13b_ForwardDealDeliveredAtItsStart,
    Stage13c_ForwardDealEndedAndReleased,
    Stage13d_SettlementFindsNoCapacity,
)


@pytest.fixture(scope="module")
def vm_lifecycle_buyer(storefront_client, storefront_admin_client, registry_client,
                       deal_driver, buyer_config, seller_wallet, site_capacity):
    return TypedLifecycleBuyer(storefront_client, storefront_admin_client, registry_client,
                               deal_driver, buyer_config, seller_wallet, site_capacity)


log = logging.getLogger(__name__)

pytestmark = [
    # Listed first, so the holds are taken before, and released after, every
    # other fixture of the module; the lane's cleanup follows them, so it runs
    # while the holds stand.
    # The module steps the storefront's loops, fulfillment convergence (a timer
    # cycle could claim a row mid-provider-call, and the module's own explicit
    # cycle would then reach nothing), and lease expiry itself. Alice's loops
    # are held as in every VM-lane module: her publication cycle writes to the
    # registries the lane's modules read.
    pytest.mark.usefixtures(
        "storefront_loops_held", "alice_loops_held",
        "fulfillment_convergence_held", "lease_watchdog_held",
        "event_delivery_held", "capacity_reservation_watchdog_held", "alice_provisioning_held",
        "registry_loops_held",
        "ensure_storefront_resumed", "reap_buyer_settle_subprocess", "release_reserved_resources",
    ),
    pytest.mark.e2e_deal,
]

# ---------------------------------------------------------------------------
# VM's listing: the offer and its escrow advertisement
# ---------------------------------------------------------------------------

OFFER_RESOURCE = {
    # The storefront refuses a listing whose resource does not declare the
    # offering mode its domain binding selected.
    "offering_mode": "vm",
    "interruptible": True,
    # The resource stage 00f1 declares at the site for this scenario.
    "resource_id": E2E_RESOURCE_ID,
    "gpu_model": "RTX 5080",
    "gpu_count": 1,
    "sla": 90.0,
    "region": "California, US",
}
# The canonical deal's token, at the asking rate every lane's listing advertises.
DEMAND_RESOURCE = {"token": DEAL_TOKEN, "amount": LISTED_HOURLY_RATE}
# Listing-side accepted_escrows. A fresh negotiation selects the listing's
# Alkahest option, and the seller materializes the accepted escrow plan from
# that option, so the advertised escrow_address is the one the deal settles
# against. It is resolved from the dev chain's address book, as a real seller's
# `market publish` resolves it.
_ALKAHEST_ADDRESSES_PATH = str(anvil_address_book_path())
_ALKAHEST_CFG = resolve_alkahest_address_config(
    get_alkahest_network("anvil"),
    config_path=_ALKAHEST_ADDRESSES_PATH,
)
ACCEPTED_ESCROWS = [{
    "chain_name": "anvil",
    "escrow_address": str(_ALKAHEST_CFG.erc20_addresses.escrow_obligation_default).lower(),
    "literal_fields": {"token": DEMAND_RESOURCE["token"]["contract_address"]},
    "rates": [{"field": "amount", "per": "hour", "value": str(DEMAND_RESOURCE["amount"])}],
}]


# ===========================================================================
# Phase 0 — E2E readiness
# ===========================================================================

class TestStage00_LifecycleHeld(Stage00_LifecycleHeld):
    pass


class TestStage00a_StorefrontHealth(Stage00a_StorefrontHealth):
    pass


class TestStage00b_RegistryReachable(Stage00b_RegistryReachable):
    pass


class TestStage00c_ProvisioningHealth(Stage00c_ProvisioningHealth):
    pass


class TestStage00c2_ProvisioningContractPins(Stage00c2_ProvisioningContractPins):
    pass


class TestStage00d_NegotiationStrategy(Stage00d_NegotiationStrategy):
    pass


class TestStage00e_ProvisioningMockMode(Stage00e_ProvisioningMockMode):
    pass


class TestStage00f1_ExecutorHostRegistry(Stage00f1_ExecutorHostRegistry):
    pass


class TestStage00g_AlkahestConfigured(Stage00g_AlkahestConfigured):
    pass


class TestStage00h_ProvisioningStorefrontLink(Stage00h_ProvisioningStorefrontLink):
    pass



# ===========================================================================
# Phase 2 — Listing creation (paused)
# ===========================================================================

class TestStage02b_CreateListingPaused:
    def test_02b_create_listing_paused_local_only(
        self, storefront_admin_client,
        storefront_seller_client, registry_client, deal_state: DealState
    ):
        """Create listing with paused=True; confirm locally visible and registry absent.

        Three assertions in one advance step — all validate the single decision
        that paused=True suppresses registry publication:
          1. listing_id returned from create
          2. local GET shows status=open, paused=True
          3. registry GET does NOT contain the listing
        """
        require_state(
            deal_state, "_registry_reachable", "_supply_seeded",
        )

        resp = storefront_seller_client.create_listing(
            listing_resource=OFFER_RESOURCE,
            capacity_source=capacity_source_for(OFFER_RESOURCE),
            accepted_escrows=ACCEPTED_ESCROWS,
            max_duration_seconds=DURATION_HOURS * 3600,
            paused=True,
        )
        listing_id = resp.listing_id
        assert listing_id, (
            f"No listing_id in response — listing-create returned no id.\n"
            f"Response: {resp}\n"
            f"Check storefront logs for create_listing errors."
        )

        # Confirm locally visible with paused=True
        listing = storefront_admin_client.get_listing(listing_id)
        assert listing.status == "open", (
            f"Expected status=open, got {listing.status!r}"
        )
        assert listing.paused is True, (
            f"Expected paused=True after paused create, got paused={listing.paused}"
        )

        # Confirm registry does NOT yet contain the listing
        result = registry_client.list_listings(status="open", limit=200)
        ids = {o.id for o in result.listings}
        assert listing_id not in ids, (
            f"Listing {listing_id} found in registry before resume — "
            f"paused=True did not suppress the publish."
        )

        deal_state.seller_listing_id = listing_id
        log.info("[02b] Listing %s created (paused=True, absent from registry)", listing_id)


# ===========================================================================
# Phase 3 — Registry publication
# ===========================================================================

# ===========================================================================
# Phase 3a — Validate publish payload (registry dry-run)
# ===========================================================================

class TestStage03a_ValidatePublish:
    def test_03a_listing_payload_validates_against_registry(
        self, registry_client, registry_seller_client, deal_state: DealState
    ):
        """POST registry /api/v1/listings/validate-publish → valid=True (dry-run).

        Structural pre-flight: confirms the listing's listing_resource/escrows payload
        is recognisable to the registry before resume triggers the actual
        publish. Uses the same ``ACCEPTED_ESCROWS`` constant the create_listing
        call advertised so the dry-run matches the to-be-published shape.
        """
        require_state(deal_state, "seller_listing_id")
        req = ValidatePublishRequest(
            listing_id=deal_state.seller_listing_id,
            storefront_url="http://bob-storefront:8001/",
            listing_resource=OFFER_RESOURCE,
            accepted_escrows=ACCEPTED_ESCROWS,
            max_duration_seconds=DURATION_HOURS * 3600,
        )
        result = registry_seller_client.validate_publish_listing(req)
        assert result.valid, (
            f"Registry validate-publish returned valid=False for listing "
            f"{deal_state.seller_listing_id}.\n"
            f"Errors: {result.errors}\n"
            f"accepted_escrows_count={result.accepted_escrows_count}"
        )
        deal_state._registry_validate_passed = True
        log.info("[03a] Registry validate-publish: valid=%s escrows=%d",
                 result.valid, result.accepted_escrows_count)


class TestStage03b_ResumePublishesToRegistry:
    def test_03b_resume_listing_publishes_and_registry_confirms(
        self, storefront_admin_client, registry_client, deal_state: DealState
    ):
        """Resume listing → registry_status=published; registry confirms immediately.

        Combined advance + confirm: resume_listing awaits publish_order_to_registry
        synchronously, so when registry_status=published is in the response the
        registry row already exists — no polling required.
        """
        require_state(deal_state, "seller_listing_id", "_registry_validate_passed")

        result = storefront_admin_client.resume_listing(deal_state.seller_listing_id)
        assert result.paused is False, (
            f"Expected paused=False after resume, got: {result}"
        )
        assert result.registry_status == "published", (
            f"Registry publish failed during resume. registry_status={result.registry_status!r}.\n"
            f"Check that registry.url in config.toml is reachable from the storefront container.\n"
            f"Run GET /api/v1/system/status and inspect checks.registry for diagnosis.\n"
            f"Current response: {result}"
        )

        # Confirm local paused flag cleared
        listing = storefront_admin_client.get_listing(deal_state.seller_listing_id)
        assert listing.paused is False, (
            f"Local listing still shows paused=True after resume: {listing}"
        )

        # Confirm registry now contains the listing (synchronous — publish already committed)
        reg_result = registry_client.list_listings(status="open", limit=200)
        ids = {o.id for o in reg_result.listings}
        assert deal_state.seller_listing_id in ids, (
            f"Listing {deal_state.seller_listing_id} absent from registry immediately after "
            f"resume.\nregistry_status was 'published' but listing not found — "
            f"possible registry indexing inconsistency.\n"
            f"Registry returned {len(ids)} open listings."
        )

        deal_state.listing_published = True
        log.info("[03b] Listing %s resumed; registry_status=%s, registry confirmed",
                 deal_state.seller_listing_id, result.registry_status)


# ===========================================================================
# Phases 4 to 9 — publication seen, negotiation, settlement, delivery
# ===========================================================================

class TestStage04a_PrimaryRegistryPublish(Stage04a_PrimaryRegistryPublish):
    pass


class TestStage05a_EvaluateNegotiate(Stage05a_EvaluateNegotiate):
    pass


class TestStage05b_NegotiationStartsAndVisible(Stage05b_NegotiationStartsAndVisible):
    pass


class TestStage06b_ForceAcceptAndTerminal(Stage06b_ForceAcceptAndTerminal):
    pass


class TestStage07_OnChainEscrow(Stage07_OnChainEscrow):
    pass


class TestStage07a_ArmCreateGate(Stage07a_ArmCreateGate):
    pass


class TestStage07b_VerifyEscrow(Stage07b_VerifyEscrow):
    pass


class TestStage08a_EvaluateSettle(Stage08a_EvaluateSettle):
    pass


class TestStage08c_EvaluateProvisioningJob(Stage08c_EvaluateProvisioningJob):
    pass


class TestStage08b_SettlementSubmittedAndJobQueued(Stage08b_SettlementSubmittedAndJobQueued):
    pass


class TestStage08b2_ReleaseCreateGateAndDrain(Stage08b2_ReleaseCreateGateAndDrain):
    pass


class TestStage09a_FulfillmentConvergesToActive(Stage09a_FulfillmentConvergesToActive):
    pass


class TestStage09a2_CapacityEventCycle:
    def test_09a2_capacity_events_dry_run_then_advance(
        self, storefront_admin_client, deal_state: DealState
    ):
        """Step the capacity-event loop before asserting its effect.

        VM's listing-reconciliation stage. The deal holds this scenario's
        sellable unit, so its listing is no longer satisfiable; the loop that
        closes it is held, so 09b's `status=closed` is only true once a cycle
        has run, and this stage is where it is asked for
        (`step_listing_reconciliation`).
        """
        require_state(deal_state, "seller_listing_id", "provisioning_result_injected")

        pending, applied = step_listing_reconciliation(storefront_admin_client)
        deal_state._listing_reconciled = True
        log.info("[09a2] Capacity events stepped: %s pending, %s applied", pending, applied)


class TestStage09b_SettlementReadyAndCredentials(Stage09b_SettlementReadyAndCredentials):
    pass


class TestStage09bb_ClaimSubmittedForTheFulfilledEscrow:
    def test_09bb_claims_cycle_registers_the_seller_claim(
        self, storefront_admin_client, deal_state: DealState
    ):
        """Drive one claims sweep and assert the seller's claim exists.

        VM's own stage: VM records a seller claim as a stage event, where bare
        metal's servicing step publishes its evidence instead.

        This path used to be covered by accident: the claims engine's timer fired
        somewhere during the scenario and swept whatever was due, and no stage
        asserted on any of it. Holding the loops idle made that coverage
        conditional on when a scenario happened to resume, which is a worse
        position than either having the coverage or not — so the sweep is now
        requested and its effect asserted.

        Asserts submission, not collection. A claim becomes collectable when its
        on-chain obligation window opens, which this scenario does not control;
        asserting collection would put a chain condition behind a test assertion
        and reintroduce exactly the timing dependence the lifecycle controls
        removed. Submission is entirely the storefront's own act.
        """
        require_state(deal_state, "real_escrow_uid", "settlement_status")

        # The claims engine became settlement servicing when settlement
        # mechanisms were made neutral. Same periodic sweep, new name -- the
        # loop, its advance route, and this assertion all use it.
        result = advance_storefront(storefront_admin_client, "settlement-servicing")
        assert result.get("loop") == "settlement_servicing", result
        assert "processed" in result, (
            f"claims advance returned no sweep count: {result}"
        )

        # Read the whole claims log, not only what this sweep added. Submission is
        # the fulfillment path's act and may already have happened; the sweep
        # services what is due. The assertion that matters either way is that a
        # fulfilled escrow has a registered seller claim — an empty log here means
        # a settled deal nobody will ever get paid for.
        events = storefront_admin_client.get_events(
            since_id=0, limit=500, stage="claims",
        )
        # 500 is the server's page cap; asking for more is rejected outright.
        # Asserting the flag is what makes "the whole claims log" a checked claim
        # rather than an assumed one — the filter below proves nothing about a
        # log it only saw part of.
        assert not events.truncated, (
            f"the claims log did not fit in one page ({events.count} rows "
            "returned); this assertion reads the whole log and would otherwise "
            "be searching part of it"
        )
        # Matched on the indexed `escrow_uid` column rather than on the event
        # payload. The claims engine is mechanism-neutral and names the escrow
        # `claim_ref`; the storefront's own claims runtime translates that into
        # this domain's settlement identity as it records the event, which is
        # what populates the column. Reading the column here is what proves that
        # translation happened rather than assuming it.
        submitted = [
            e for e in events.events
            if e.event == "claim_submitted"
            and e.escrow_uid == deal_state.real_escrow_uid
        ]
        assert submitted, (
            "no claim_submitted event for this fulfilled escrow "
            f"({deal_state.real_escrow_uid}); claims seen: "
            f"{[(e.event, e.escrow_uid) for e in events.events]}"
        )


class TestStage09c_LeaseRecorded(Stage09c_LeaseRecorded):
    pass


class TestStage09c1_LateSettlementKeepsTheWindow(Stage09c1_LateSettlementKeepsTheWindow):
    pass


# ===========================================================================
# Phases 10 and 11 — lease expiry, teardown, and release
# ===========================================================================

class TestStage09c2_ArmTeardownGate(Stage09c2_ArmTeardownGate):
    pass


class TestStage10a_LeaseExpirySetup(Stage10a_LeaseExpirySetup):
    pass


class TestStage10b_LeaseCycleBeginsTeardown(Stage10b_LeaseCycleBeginsTeardown):
    pass


class TestStage11a_TeardownDispatch(Stage11a_TeardownDispatch):
    pass


class TestStage11a2_ReleaseTeardownGateAndDrain(Stage11a2_ReleaseTeardownGateAndDrain):
    pass


class TestStage11b_TeardownCompletion(Stage11b_TeardownCompletion):
    pass


class TestStage11c_LeaseEventsRecorded(Stage11c_LeaseEventsRecorded):
    pass


# A second deal keeps receipt-time buyer surrender separate from lease expiry.
class TestStage12a_SecondDealActive(Stage12a_SecondDealActive):
    pass


class TestStage12b_BuyerSurrendersTwice(Stage12b_BuyerSurrendersTwice):
    pass


class TestStage12c_CapacityReleasedOnce(Stage12c_CapacityReleasedOnce):
    pass


# Deals that exercise delivery's timing on the freed capacity.
class TestStage13a_ForwardDealCommittedAndWaiting(Stage13a_ForwardDealCommittedAndWaiting):
    pass


class TestStage13b_ForwardDealDeliveredAtItsStart(Stage13b_ForwardDealDeliveredAtItsStart):
    pass


class TestStage13c_ForwardDealEndedAndReleased(Stage13c_ForwardDealEndedAndReleased):
    pass


class TestStage13d_SettlementFindsNoCapacity(Stage13d_SettlementFindsNoCapacity):
    pass
