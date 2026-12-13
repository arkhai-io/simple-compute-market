"""Recurring purchases', rate servicing rows', the watchdog cases', the
rate-dispute rows' and the live verification modules' stage sets are declared,
ordered, and handed their inputs.

Read from source rather than collected, so a scenario module is checked without
its lane's settings or services. Each module is one entry of ``ORDERS``, with
the shared stages it declares in run order; a lane that runs another adds its
entry.

A recurring purchase, each rate servicing row, each watchdog module and each
rate-dispute row declares the shared stages it runs — the canonical deal's
readiness, delivery and teardown stages with the mock gates around them, the
purchase stages, the stages of ``recurring_purchase_stages.py`` and, for a rate
servicing row, those of ``rate_servicing_stages.py``, for a watchdog module those
of ``rate_watchdog_stages.py`` — once each, in one order, with an empty body, and
inserts only its listing stage, its stage closing the listing and, for a
rate-dispute row, the dispute stages of ``rate_dispute_stages.py`` between them,
which both compute lanes' rows share and no order names: a bare-metal
rate-dispute row declares its VM twin's stages, those among them, in the twin's
order but for its domain's listing stages. A live verification
module declares its lane twin's shared stages up to the ending's input or the
filing and none after, its own stages giving the live payments or dispute
authority that input and asserting on the output. A module setting
lane time past its part's first reservation, in a shared stage or its own,
declares the payments double's reservation before that stage, and one that sets
none declares no reservation.
A domain stage or a dispute stage defined outside a scenario module, which a
scenario subclasses, is read from its own module, so the handoff check sees
what it writes.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.unit.stage_sources import (
    base_names,
    class_named,
    classes,
    domain_stages,
    fields,
    is_stage,
    run_order,
    tree,
)

TESTS = Path(__file__).resolve().parents[1]
ROLES = TESTS / "e2e" / "roles"
HELPERS = ROLES / "helpers"
SCENARIOS = ROLES / "scenarios"
STATE = "deal_state"
COMPUTE_TREE = tree(HELPERS / "compute_deal_stages.py")
PURCHASE_TREE = tree(HELPERS / "buyer_purchase_stages.py")
RECURRING_TREE = tree(HELPERS / "recurring_purchase_stages.py")
RATE_TREE = tree(HELPERS / "rate_servicing_stages.py")
WATCHDOG_TREE = tree(HELPERS / "rate_watchdog_stages.py")
COMPUTE_STAGES = [node for node in classes(COMPUTE_TREE) if is_stage(node)]
PURCHASE_STAGES = [node for node in classes(PURCHASE_TREE) if is_stage(node)]
RECURRING_STAGES = [node for node in classes(RECURRING_TREE) if is_stage(node)]
RATE_STAGES = [node for node in classes(RATE_TREE) if is_stage(node)]
WATCHDOG_STAGES = [node for node in classes(WATCHDOG_TREE) if is_stage(node)]
SHARED = [*COMPUTE_STAGES, *PURCHASE_STAGES, *RECURRING_STAGES, *RATE_STAGES, *WATCHDOG_STAGES]
SHARED_NAMES = {node.name for node in SHARED}
#: Domain-own stages defined outside a scenario module, and the rate-dispute
#: stages both lanes share, which a scenario subclasses with an empty body; read
#: from their own source for the handoff, and in no order.
DOMAIN_STAGES = [
    node
    for path in (
        SCENARIOS / "bare_metal" / "publication_stages.py",
        SCENARIOS / "vms" / "rate_servicing" / "stages.py",
        SCENARIOS / "bare_metal" / "rate_servicing" / "stages.py",
        HELPERS / "rate_dispute_stages.py",
        HELPERS / "live_stages.py",
    )
    for node in classes(tree(path))
    if is_stage(node)
]
RATE_DISPUTE_TREE = tree(HELPERS / "rate_dispute_stages.py")
LIVE_TREE = tree(HELPERS / "live_stages.py")
#: The domain's identity and the other fields a scenario's state is built
#: with, which a stage may read without any stage writing them.
DOMAIN_DEAL_FIELDS = fields(class_named(tree(HELPERS / "domain_deal.py"), "DomainDealState"))
#: Every field a recurring purchase's, a row's or a watchdog module's state
#: declares, through its bases.
STATE_FIELDS = (
    DOMAIN_DEAL_FIELDS
    | fields(class_named(COMPUTE_TREE, "ComputeDealState"))
    | fields(class_named(PURCHASE_TREE, "PurchaseState"))
    | fields(class_named(RECURRING_TREE, "RecurringPurchaseState"))
    | fields(class_named(RATE_TREE, "RateServicingState"))
    | fields(class_named(WATCHDOG_TREE, "RateWatchdogState"))
    | fields(class_named(RATE_DISPUTE_TREE, "RateDisputeState"))
    | fields(class_named(LIVE_TREE, "LiveRateState"))
)

#: The canonical deal's readiness, a mock lane's mode check among them.
READINESS = [
    "Stage00_LifecycleHeld",
    "Stage00a_StorefrontHealth",
    "Stage00b_RegistryReachable",
    "Stage00c_ProvisioningHealth",
    "Stage00c2_ProvisioningContractPins",
    "Stage00e_ProvisioningMockMode",
    "Stage00f1_ExecutorHostRegistry",
    "Stage00h_ProvisioningStorefrontLink",
]
#: The purchase through its correlation, the create gate armed before the buy
#: and released after it, and the mandate.
PURCHASE = [
    "Purchase01_PayerBalanceBefore",
    "Purchase02_ListingDiscovered",
    "Stage07a_ArmCreateGate",
    "Purchase03_Bought",
    "Purchase04_PurchaseCorrelated",
    "Stage08b2_ReleaseCreateGateAndDrain",
    "Recurring04_MandateApproved",
]
#: Convergence, delivery recovery at the Agreement's start, delivery, the rate
#: start, the purchase command's end and its accepted money, then the teardown
#: gate armed before the ending.
DELIVERY = [
    "Stage09a_FulfillmentConvergesToActive",
    "Recurring05_DeliveryRecoveredAtTheStart",
    "Stage09b_SettlementReadyAndCredentials",
    "Stage09c_LeaseRecorded",
    "Recurring06_RateStartedAfterActivation",
    "Purchase09_PurchaseRunEnded",
    "Recurring07_AcceptedMoneyShown",
    "Stage09c2_ArmTeardownGate",
]
#: The teardown gate released, and the teardown completed.
TEARDOWN = ["Stage11a2_ReleaseTeardownGateAndDrain", "Stage11b_TeardownCompletion"]

#: A recurring purchase: the buyer's end inside the teardown gate, the
#: teardown, the payer's balance and the seller's list.
RECURRING_ORDER = [
    *READINESS, *PURCHASE, *DELIVERY, "Recurring08_BuyerEnds", *TEARDOWN,
    "Recurring09_PayerChargedOnePeriod", "Recurring10_SellerListsTheDealEnded",
]
#: The payments double's further reservation, which a row declares before the
#: stage setting lane time past the part's first reservation.
RESERVATION = "Reservation06_ThroughTheAgreementsEnd"
#: Funds running out: the second payer funded before the purchase, the part
#: reserved as far as the balance pays, the deal stopped at its funded
#: boundary, and the buyer told after the teardown.
FUNDS_EXHAUSTED_ORDER = [
    *READINESS, "Exhaustion00_PayerFundedOnePeriodBeyondTheFirstReservation", *PURCHASE,
    *DELIVERY, RESERVATION, "Exhaustion07_FundsRunOut", *TEARDOWN,
    "Exhaustion08_BuyerToldANewDealIsNeeded",
]
#: Funds running out with the payment authority out of reach, on a pool stating
#: a bound: the storefront's read of the funded instant, the authority put out
#: of reach, the deal ended at the instant plus the bound and torn down from
#: there, and the end resolved once the authority is read again. The second
#: payer funded the first reservation alone, so the part is reserved before the
#: read, which the further reservation leaves where it was, and the buyer is
#: told after the teardown.
UNCONFIRMED_EXHAUSTED_ORDER = [
    *READINESS, "Unconfirmed00_PayerFundedThroughTheFirstReservation", *PURCHASE, *DELIVERY,
    RESERVATION, "Unconfirmed06_StorefrontReadsTheFundedInstant",
    "Unconfirmed07_PaymentAuthorityOutOfReach", "Unconfirmed08_EndedAtTheBound",
    "Unconfirmed09_FundsHadRunOut", *TEARDOWN, "Exhaustion08_BuyerToldANewDealIsNeeded",
]
#: The same on a deal in fact reserved further: the reservation follows the
#: read, so the storefront does not see it before the outage.
UNCONFIRMED_FUNDED_ORDER = [
    *READINESS, *PURCHASE, *DELIVERY, "Unconfirmed06_StorefrontReadsTheFundedInstant",
    RESERVATION, "Unconfirmed07_PaymentAuthorityOutOfReach", "Unconfirmed08_EndedAtTheBound",
    "Unconfirmed09_SellerFailureFiled", *TEARDOWN,
]
#: A pool stating none: the same read, reservation and outage, the deal served
#: on past the funded instant and read again, then the maximum term's row.
UNCONFIRMED_NONE_ORDER = [
    *READINESS, *PURCHASE, *DELIVERY, "Unconfirmed06_StorefrontReadsTheFundedInstant",
    RESERVATION, "Unconfirmed07_PaymentAuthorityOutOfReach", "Unconfirmed08_NoneServesOn",
    "Unconfirmed09_ReadableAgain", "MaximumTerm07_TermEnds", *TEARDOWN,
    "MaximumTerm08_NotFundsRunningOut",
]
#: A spot seller's preemption: the notice held, the stop taking effect inside
#: the part's first reservation, and the payer's return after the teardown.
PREEMPTION_ORDER = [
    *READINESS, *PURCHASE, *DELIVERY, "Preemption07_SellerNoticeHeld",
    "Preemption08_StopTakesEffect", *TEARDOWN, "Preemption09_UnstartedPeriodReturned",
]
#: The maximum term: the part reserved through the Agreement's end, ending
#: there, and the buyer's read after the teardown.
MAXIMUM_TERM_ORDER = [
    *READINESS, *PURCHASE, *DELIVERY, RESERVATION, "MaximumTerm07_TermEnds", *TEARDOWN,
    "MaximumTerm08_NotFundsRunningOut",
]
#: The baseline's setup variant: the recurring purchase on the setup-priced
#: option, the setup charge kept after the payer's return.
SETUP_BASELINE_ORDER = [
    *READINESS, *PURCHASE, *DELIVERY, "Recurring08_BuyerEnds", *TEARDOWN,
    "Recurring09_PayerChargedOnePeriod", "SetupBaseline11_SetupChargeKept",
    "Recurring10_SellerListsTheDealEnded",
]
#: The buyer's stop during a spot notice: the notice held, the buyer's end
#: before it is due, the stop standing past the notice's instant, then the
#: recurring purchase's teardown, balance and list.
NOTICE_BUYER_STOP_ORDER = [
    *READINESS, *PURCHASE, *DELIVERY, "Preemption07_SellerNoticeHeld",
    "Recurring08_BuyerEnds", "NoticeBuyerStop09_PayerStopStands", *TEARDOWN,
    "Recurring09_PayerChargedOnePeriod", "Recurring10_SellerListsTheDealEnded",
]
#: The on-demand notice refused, then the recurring purchase's buyer end.
NOTICE_REFUSED_ORDER = [
    *READINESS, *PURCHASE, *DELIVERY, "NoticeRefused07_OnDemandNoticeRefused",
    "Recurring08_BuyerEnds", *TEARDOWN,
    "Recurring09_PayerChargedOnePeriod", "Recurring10_SellerListsTheDealEnded",
]
#: The maximum term after a late start: lane time past the Agreement's start
#: before convergence activates the deal, then the maximum term's row with the
#: end checked to fall inside a period.
LATE_START_ORDER = [
    *READINESS, *PURCHASE, "LateStart08_ActivationAfterTheStart", *DELIVERY, RESERVATION,
    "MaximumTerm07_TermEnds", "LateStart09_TermEndedInsideAPeriod", *TEARDOWN,
    "MaximumTerm08_NotFundsRunningOut",
]
#: An undelivered deal on the setup-priced option: the create gate held past
#: the deadline, so no convergence or delivery stage runs before it; the lease,
#: never activated, recorded at the start and the teardown gate armed. Past the
#: deadline the storefront files for non-delivery, the ruling is applied and
#: recorded, the create released finishes and is torn down, and the payer's
#: balance and the seller's list are read.
UNDELIVERED_ORDER = [
    *READINESS, "Purchase01_PayerBalanceBefore", "Purchase02_ListingDiscovered",
    "Stage07a_ArmCreateGate", "Purchase03_Bought", "Purchase04_PurchaseCorrelated",
    "Recurring04_MandateApproved", "Undelivered05_NothingDeliveredAtTheStart",
    "Stage09c2_ArmTeardownGate", "NonDelivery07_RulingInstalled",
    "NonDelivery08_DeadlinePasses", "NonDelivery09_RulingApplied",
    "NonDelivery10_StorefrontRecordsTheRuling", "Stage08b2_ReleaseCreateGateAndDrain",
    "Undelivered11_TeardownDispatched", *TEARDOWN, "NonDelivery12_PayerReturnedEverything",
    "NonDelivery13_DealEnded",
]
#: Each non-delivery row's ruling resumed, recorded and torn down, then the
#: payer's balance and the seller's list.
NON_DELIVERY_RULED = [
    "NonDelivery09_RulingApplied", "NonDelivery10_StorefrontRecordsTheRuling",
    "NonDelivery11_TeardownDispatched", *TEARDOWN, "NonDelivery12_PayerReturnedEverything",
    "NonDelivery13_DealEnded",
]
#: Activated with no billing start: after the mandate a payments double rule
#: leaves the billing start's authorization read unanswered, the delivery
#: re-drive at the start activates the deal, and the teardown gate is armed;
#: past the deadline the storefront files for non-delivery, its ruling held
#: while the re-drive is stepped once more. No instant passes the part's first
#: reservation.
UNSTARTED_ORDER = [
    *READINESS, *PURCHASE, "Unstarted05_DeliveryHeldBeforeBillingStarts",
    "Stage09a_FulfillmentConvergesToActive", "Recurring05_DeliveryRecoveredAtTheStart",
    "Unstarted06_ActivatedWithNoBillingStart", "Stage09c2_ArmTeardownGate",
    "NonDelivery07_RulingInstalled", "NonDelivery08_DeadlinePasses",
    "Unstarted09_NoBillingStartPastTheDeadline", *NON_DELIVERY_RULED,
]
#: Activated and billed, never available: the same, the rule losing the billing
#: start's answer after the double takes it.
UNAVAILABLE_ORDER = [
    *READINESS, *PURCHASE, "Unavailable05_BillingStartAnswerLost",
    "Stage09a_FulfillmentConvergesToActive", "Recurring05_DeliveryRecoveredAtTheStart",
    "Unavailable06_BillingStartedAndNotAvailable", "Stage09c2_ArmTeardownGate",
    "NonDelivery07_RulingInstalled", "NonDelivery08_DeadlinePasses",
    "Unavailable09_StillNotAvailablePastTheDeadline", *NON_DELIVERY_RULED,
]
#: The watchdog's cases on one deal, delivered while the in-process ``buy``
#: waits at the harness's gate: monitored from available and into the first
#: period, killed and stale, resumed, then, inside the teardown gate, the access
#: lost, and the teardown. No instant passes the part's first reservation, and
#: the purchase command ends only at the watchdog's stop, so the module declares
#: neither the reservation nor the purchase command's end and accepted money.
WATCHDOG_ORDER = [
    *READINESS, *PURCHASE,
    "Stage09a_FulfillmentConvergesToActive",
    "Recurring05_DeliveryRecoveredAtTheStart",
    "Stage09b_SettlementReadyAndCredentials",
    "Stage09c_LeaseRecorded",
    "Recurring06_RateStartedAfterActivation",
    "Watchdog01_MonitoredFromAvailable",
    "Watchdog02_IntoTheFirstPeriod",
    "Watchdog03_KilledCommandGoesStale",
    "Watchdog04_ResumedRunMonitored",
    "Stage09c2_ArmTeardownGate",
    "Watchdog05_AccessLostStopsOnce",
    *TEARDOWN,
]
#: A rate-dispute row: the deal delivered, the teardown gate armed, its domain's
#: dispute stages, then the teardown. The seller's filing, the spot seller's,
#: the penalty above every holding, the held ruling's resend and the earlier
#: evidence after a filed end reserve the part before their rulings fall past
#: the first reservation; the buyer's contested case, the lost filing answer,
#: the buyer's end with payments unreachable, the setup charge alone held and
#: the site's end before the buyer's case are ruled inside it.
SELLER_FILING_ORDER = [*READINESS, *PURCHASE, *DELIVERY, RESERVATION, *TEARDOWN]
CONTESTED_CASE_ORDER = [*READINESS, *PURCHASE, *DELIVERY, *TEARDOWN]
#: The case over a paid-out part: the recurring purchase's buyer's end, the
#: teardown and the payer's balance, then its domain's stages, which set lane
#: time past the stopped part's release and file. A stopped part is reserved
#: no further, so it declares no reservation.
PAID_OUT_ORDER = [
    *READINESS, *PURCHASE, *DELIVERY, "Recurring08_BuyerEnds", *TEARDOWN,
    "Recurring09_PayerChargedOnePeriod",
]
#: A seller that never files: the deal delivered and the teardown gate armed,
#: then its domain's stages, the storefront stepped only once the remedy is
#: shown, then the teardown. Ruled inside the first reservation, it declares
#: none.
NEVER_FILES_ORDER = [*READINESS, *PURCHASE, *DELIVERY, *TEARDOWN]
#: A contested case carrying the buyer's watchdog's observation: delivered while
#: the in-process ``buy`` waits at the harness's gate, monitored from available
#: and into the first period, the teardown gate armed, then its domain's stages
#: — the access lost, the case filed, contested and ruled — and the teardown.
#: The purchase command ends only at the watchdog's stop, so the module
#: declares neither the purchase command's end nor its accepted money.
CONTESTED_EVIDENCE_ORDER = [
    *READINESS, *PURCHASE,
    "Stage09a_FulfillmentConvergesToActive",
    "Recurring05_DeliveryRecoveredAtTheStart",
    "Stage09b_SettlementReadyAndCredentials",
    "Stage09c_LeaseRecorded",
    "Recurring06_RateStartedAfterActivation",
    "Watchdog01_MonitoredFromAvailable",
    "Watchdog02_IntoTheFirstPeriod",
    "Stage09c2_ArmTeardownGate",
    *TEARDOWN,
]
#: A live verification module: its lane twin's shared stages up to the
#: ending's input or the filing, which its own stages give the live payments or
#: dispute authority and whose output they assert on; no shared stage after it,
#: and no reservation, since the authority's own scheduler reserves.
LIVE_ORDER = [*READINESS, *PURCHASE, *DELIVERY]
#: The live undelivered deal: the purchase through its mandate, the create job
#: never released, so no delivery stage, and the teardown gate armed before
#: its own stages file.
LIVE_UNDELIVERED_ORDER = [
    *(name for name in [*READINESS, *PURCHASE] if name != "Stage08b2_ReleaseCreateGateAndDrain"),
    "Stage09c2_ArmTeardownGate",
]
#: The live contested case carrying the buyer's watchdog's observation:
#: delivered while the in-process ``buy`` waits at the harness's gate, so with
#: neither the purchase command's end nor its accepted money, and the teardown
#: gate armed after its own watchdog stages and before the rest of them.
LIVE_CONTESTED_EVIDENCE_ORDER = [
    *READINESS, *PURCHASE,
    *(name for name in DELIVERY
      if name not in ("Purchase09_PurchaseRunEnded", "Recurring07_AcceptedMoneyShown")),
]
#: Each stage, shared or a domain's own, that sets lane time past the part's
#: first reservation, which the reservation must precede in its module.
SETS_PAST_THE_FIRST_RESERVATION = (
    "Exhaustion07_FundsRunOut", "MaximumTerm07_TermEnds", "Unconfirmed08_EndedAtTheBound",
    "Unconfirmed08_NoneServesOn", "SellerFiling10_RulingApplied",
    "HeldRuling10_StopAnswerLost", "Revision08_SellerFailsLater",
    "Revision10_EarlierRulingApplied",
)

ORDERS = {
    SCENARIOS / "vms" / "test_vm_recurring_purchase.py": RECURRING_ORDER,
    SCENARIOS / "bare_metal" / "test_bare_metal_recurring_purchase.py": RECURRING_ORDER,
    **{
        SCENARIOS / domain / "rate_servicing" / module: order
        for domain in ("vms", "bare_metal")
        for module, order in (
            ("test_funds_exhausted.py", FUNDS_EXHAUSTED_ORDER),
            ("test_preemption.py", PREEMPTION_ORDER),
            ("test_maximum_term.py", MAXIMUM_TERM_ORDER),
            ("test_notice_buyer_stop.py", NOTICE_BUYER_STOP_ORDER),
            ("test_notice_refused.py", NOTICE_REFUSED_ORDER),
            ("test_funding_unconfirmed_exhausted.py", UNCONFIRMED_EXHAUSTED_ORDER),
            ("test_funding_unconfirmed_funded.py", UNCONFIRMED_FUNDED_ORDER),
            ("test_funding_unconfirmed_none.py", UNCONFIRMED_NONE_ORDER),
        )
    },
    **{
        SCENARIOS / "vms" / "rate_servicing" / module: order
        for module, order in (
            ("test_setup_baseline.py", SETUP_BASELINE_ORDER),
            ("test_maximum_term_late_start.py", LATE_START_ORDER),
            ("test_undelivered.py", UNDELIVERED_ORDER),
            ("test_never_available_unstarted.py", UNSTARTED_ORDER),
            ("test_never_available_started.py", UNAVAILABLE_ORDER),
        )
    },
    **{
        SCENARIOS / domain / "rate_watchdog" / "test_rate_watchdog.py": WATCHDOG_ORDER
        for domain in ("vms", "bare_metal")
    },
    **{
        SCENARIOS / domain / "rate_dispute" / module: order
        for domain in ("vms", "bare_metal")
        for module, order in (
            ("test_seller_filing.py", SELLER_FILING_ORDER),
            ("test_buyer_contested_case.py", CONTESTED_CASE_ORDER),
            ("test_buyer_end_unreachable.py", CONTESTED_CASE_ORDER),
            ("test_seller_never_files.py", NEVER_FILES_ORDER),
            ("test_contested_evidence.py", CONTESTED_EVIDENCE_ORDER),
            ("test_site_end_unheard.py", CONTESTED_CASE_ORDER),
        )
    },
    SCENARIOS / "vms" / "rate_dispute" / "test_lost_filing_answer.py": CONTESTED_CASE_ORDER,
    SCENARIOS / "vms" / "rate_dispute" / "test_held_ruling_resend.py": SELLER_FILING_ORDER,
    SCENARIOS / "vms" / "rate_dispute" / "test_spot_seller_filing.py": SELLER_FILING_ORDER,
    SCENARIOS / "vms" / "rate_dispute" / "test_penalty_above_holdings.py": SELLER_FILING_ORDER,
    SCENARIOS / "vms" / "rate_dispute" / "test_setup_alone_held.py": CONTESTED_CASE_ORDER,
    SCENARIOS / "vms" / "rate_dispute" / "test_paid_out_case.py": PAID_OUT_ORDER,
    SCENARIOS / "vms" / "rate_dispute" / "test_earlier_evidence.py": SELLER_FILING_ORDER,
    **{
        SCENARIOS / "vms" / "live" / module: LIVE_ORDER
        for module in ("test_buyer_stop.py", "test_funds_exhausted.py", "test_preemption.py",
                       "test_term_end.py", "test_notice_buyer_stop.py",
                       "test_maximum_term_late_start.py", "test_seller_filing.py",
                       "test_buyer_contested_case.py", "test_earlier_evidence.py",
                       "test_setup_alone_held.py", "test_site_end_unheard.py",
                       "test_paid_out_case.py")
    },
    SCENARIOS / "vms" / "live" / "test_undelivered.py": LIVE_UNDELIVERED_ORDER,
    SCENARIOS / "vms" / "live" / "test_contested_evidence.py": LIVE_CONTESTED_EVIDENCE_ORDER,
    **{
        SCENARIOS / "bare_metal" / "live" / module: LIVE_ORDER
        for module in ("test_buyer_stop.py", "test_preemption.py")
    },
}


def _label(path: Path) -> str:
    nested = path.parent.name in ("rate_servicing", "rate_watchdog", "rate_dispute", "live")
    domain = path.parent.parent.name if nested else path.parent.name
    # A live module shares its name with its lane twin's row.
    live = "live/" if path.parent.name == "live" else ""
    return f"{domain}/{live}{path.stem}"


def order_faults(scenario: Path, expected: list[str]) -> list[str]:
    """What a module declares against the stage set's rules and its order."""
    faults = []
    declared = []
    for node in domain_stages(scenario):
        shared = [name for name in base_names(node) if name in SHARED_NAMES]
        if not shared:
            continue
        (base,) = shared
        if node.name != "Test" + base:
            faults.append(f"{base} is declared as {node.name}")
        if not (len(node.body) == 1 and isinstance(node.body[0], ast.Pass)):
            faults.append(f"{node.name} replaces the body of {base}")
        declared.append(base)
    if declared != expected:
        faults.append(f"declares the shared stages {declared}; expected {expected}")
    return faults


def handoff_faults(scenario: Path) -> list[str]:
    """Each field a stage requires or reads that no earlier stage of the module
    writes, and each field a stage writes or requires that the state does not
    declare: ``require_state`` reads through ``getattr``, so an undeclared
    field skips its dependents forever."""
    faults = []
    written: set[str] = set()
    for name, use in run_order(scenario, [*SHARED, *DOMAIN_STAGES], state=STATE):
        undeclared = (use.written | use.required) - STATE_FIELDS
        if undeclared:
            faults.append(f"{name} uses undeclared fields {sorted(undeclared)}")
        # A stage may read back what it wrote itself, as a correlation does.
        missing = (use.required - written) | (use.read - written - use.written - DOMAIN_DEAL_FIELDS)
        if missing:
            faults.append(f"{name} reads {sorted(missing)} before any stage writes them")
        written |= use.written
    return faults


def test_the_recurring_rate_and_watchdog_stages_are_not_collected_where_they_are_defined():
    assert RECURRING_STAGES and RATE_STAGES and WATCHDOG_STAGES
    collected = [node.name
                 for node in classes(RECURRING_TREE) + classes(RATE_TREE) + classes(WATCHDOG_TREE)
                 if node.name.startswith("Test")]
    assert collected == [], collected


def test_the_recurring_state_extends_the_purchase_state():
    assert "PurchaseState" in base_names(class_named(RECURRING_TREE, "RecurringPurchaseState"))
    assert "RecurringPurchaseState" in base_names(class_named(RATE_TREE, "RateServicingState"))
    assert "RecurringPurchaseState" in base_names(class_named(WATCHDOG_TREE, "RateWatchdogState"))


def test_every_recurring_rate_and_watchdog_stage_is_in_an_order():
    """A stage no order names is one no module runs."""
    ordered = {name for order in ORDERS.values() for name in order}
    assert {node.name for node in RECURRING_STAGES + RATE_STAGES + WATCHDOG_STAGES} <= ordered


@pytest.mark.parametrize("scenario", ORDERS, ids=_label)
def test_a_module_declares_the_shared_stages_once_in_order(scenario: Path):
    assert order_faults(scenario, ORDERS[scenario]) == []


@pytest.mark.parametrize("scenario", ORDERS, ids=_label)
def test_each_stage_is_handed_what_it_reads_by_an_earlier_stage(scenario: Path):
    assert handoff_faults(scenario) == []


def run_names(scenario: Path) -> list[str]:
    """Every stage the module declares, in run order, each by the stage whose
    body it runs: a shared or domain stage it subclasses, else its own."""
    names = []
    for node in domain_stages(scenario):
        bases = base_names(node)
        names.append(bases[0] if bases else node.name)
    return names


#: Each domain's own listing stages: what a bare-metal rate-dispute row declares
#: in place of its VM twin's.
BARE_METAL_LISTING_STAGES = {
    "VmRateListingCreated": "BareMetalRateListingPublished",
    "VmRateCapacityEventCycle": "BareMetalPublicationClosesListing",
}
#: The bare-metal lane's rate-dispute rows, each the twin of the VM row of its
#: name.
BARE_METAL_DISPUTE_ROWS = sorted((SCENARIOS / "bare_metal" / "rate_dispute").glob("test_*.py"))


def twin_faults(scenario: Path, twin: Path) -> list[str]:
    """Where a bare-metal row's stages, in run order, differ from its VM twin's
    but for the domain's listing stages: the dispute stages, which no order
    names, are held to the twin's here."""
    expected = [BARE_METAL_LISTING_STAGES.get(name, name) for name in run_names(twin)]
    declared = run_names(scenario)
    return [] if declared == expected else [f"runs {declared}; its VM twin runs {expected}"]


def test_the_bare_metal_lane_runs_rate_dispute_twins():
    assert [path.name for path in BARE_METAL_DISPUTE_ROWS] == sorted(
        path.name for path in ORDERS if path.parent == SCENARIOS / "bare_metal" / "rate_dispute")
    assert BARE_METAL_DISPUTE_ROWS


@pytest.mark.parametrize("scenario", BARE_METAL_DISPUTE_ROWS, ids=_label)
def test_a_bare_metal_rate_dispute_row_runs_its_vm_twins_stages(scenario: Path):
    assert twin_faults(scenario, SCENARIOS / "vms" / "rate_dispute" / scenario.name) == []


#: The bare-metal live modules, each the VM live module of its name on the
#: same stages but for the domain's listing stages, and the shared live stages
#: each declares after them that its namesake does not: the buyer's stop, on a
#: setup-priced option where its VM namesake's is setup-free, also holds its
#: setup part.
BARE_METAL_LIVE_MODULES = sorted((SCENARIOS / "bare_metal" / "live").glob("test_*.py"))
BARE_METAL_LIVE_ADDED = {"test_buyer_stop.py": ["LiveSetupBaseline_SetupChargeKept"]}


def test_the_bare_metal_live_modules_are_in_the_orders():
    assert BARE_METAL_LIVE_MODULES
    assert set(BARE_METAL_LIVE_MODULES) == {
        path for path in ORDERS if path.parent == SCENARIOS / "bare_metal" / "live"}


@pytest.mark.parametrize("scenario", BARE_METAL_LIVE_MODULES, ids=_label)
def test_a_bare_metal_live_module_runs_its_vm_twins_shared_live_stages(scenario: Path):
    """A bare-metal live module declares its VM namesake's shared live
    stages, bare metal's listing stages in place of VM's, and after them the
    shared stages its own option adds: the buyer's stop's setup-priced
    option adds ``LiveSetupBaseline_SetupChargeKept``."""
    expected = [BARE_METAL_LISTING_STAGES.get(name, name)
                for name in run_names(SCENARIOS / "vms" / "live" / scenario.name)]
    expected += BARE_METAL_LIVE_ADDED.get(scenario.name, [])
    assert run_names(scenario) == expected


def test_a_bare_metal_row_whose_dispute_stages_differ_from_its_twins_is_refused(tmp_path):
    twin = tmp_path / "test_twin.py"
    twin.write_text("".join(f"class Test{name}({name}):\n    pass\n\n" for name in (
        "VmRateListingCreated", "ContestedCase08_BuyerFiles", "ContestedCase09_StorefrontContests")))
    scenario = tmp_path / "test_row.py"
    scenario.write_text("".join(f"class Test{name}({name}):\n    pass\n\n" for name in (
        "BareMetalRateListingPublished", "ContestedCase09_StorefrontContests",
        "ContestedCase08_BuyerFiles")))
    (fault,) = twin_faults(scenario, twin)
    assert fault.startswith("runs ['BareMetalRateListingPublished', 'ContestedCase09"), fault


@pytest.mark.parametrize("scenario", ORDERS, ids=_label)
def test_a_row_reserves_before_it_sets_lane_time_past_the_first_reservation(scenario: Path):
    """A row's stage setting lane time past the part's first reservation, shared
    or its domain's own, comes after the double's reservation, so the part is
    still funded there; a module with no such stage declares no reservation."""
    order = run_names(scenario)
    setters = [order.index(name) for name in SETS_PAST_THE_FIRST_RESERVATION if name in order]
    if not setters:
        assert RESERVATION not in order
        return
    assert RESERVATION in order and order.index(RESERVATION) < min(setters), order


def test_a_recurring_stage_out_of_order_is_refused(tmp_path):
    names = list(RECURRING_ORDER)
    started = names.index("Recurring06_RateStartedAfterActivation")
    names[started], names[started + 1] = names[started + 1], names[started]
    scenario = tmp_path / "test_constructed_recurring_purchase.py"
    scenario.write_text("\n\n".join(f"class Test{name}({name}):\n    pass\n" for name in names))
    (fault,) = order_faults(scenario, RECURRING_ORDER)
    assert fault.startswith("declares the shared stages"), fault


def test_a_stage_reading_what_no_earlier_stage_wrote_is_refused(tmp_path):
    scenario = tmp_path / "test_constructed_recurring_purchase.py"
    scenario.write_text(
        "class TestRecurring06_RateStartedAfterActivation("
        "Recurring06_RateStartedAfterActivation):\n    pass\n"
    )
    (fault,) = handoff_faults(scenario)
    assert fault.startswith("TestRecurring06_RateStartedAfterActivation reads"), fault
