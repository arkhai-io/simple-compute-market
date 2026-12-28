"""The buyer's end of a VM rate deal with the payment authority unreachable, mock VM lane.

The lane's buyer buys a recurring on-demand option through ``market buy``, and
the deal is delivered at the Agreement's start. A minute into the first period a
rule on the mediation double, held at its gate, waits for the buyer's filing and
rules it as the dispute authority documents a mechanical ruling of a payer's
claim the payee concurs in. With the payments double unavailable, the buyer's
``market end --end-now-regardless`` finds its stop unreachable, unknown,
keeps the storefront's signed receipt of the surrender with its concurrence, and
files ``delivery_end(cause=payer)`` from it, which waits while the mediation
double cannot protect the part. With payments back, the part goes on earning
into the second period. The same command, run again while payments drops its
answer to the stop, lands the stop, charging the second period, and files the
case once; run a third time, it holds the stop accepted, payments holding the
one stop. The ruling resumes,
its stop answered with the payer's and the second period reversed to the payer;
a servicing step keeps the surrender's end with no filing and carries it out, the
deal is torn down, the payer pays one period, and the seller's list shows the
deal ended. The stages
are the recurring purchase's through its accepted money, then
``rate_dispute_stages.py``'s. No published trace rules a stop on a part the
payer stopped first, so the stop's answer and its reversal are the mediation
double's execution over the payments engine, unqualified against the dispute
authority. Lane-double evidence; mock delivery is never evidence of a real
guest.
"""

from __future__ import annotations

import pytest

from tests.e2e.roles.helpers.buyer_purchase_stages import (
    Purchase01_PayerBalanceBefore,
    Purchase02_ListingDiscovered,
    Purchase03_Bought,
    Purchase04_PurchaseCorrelated,
    Purchase09_PurchaseRunEnded,
)
from tests.e2e.roles.helpers.compute_deal_stages import (
    Stage00_LifecycleHeld,
    Stage00a_StorefrontHealth,
    Stage00b_RegistryReachable,
    Stage00c2_ProvisioningContractPins,
    Stage00c_ProvisioningHealth,
    Stage00e_ProvisioningMockMode,
    Stage00f1_ExecutorHostRegistry,
    Stage00h_ProvisioningStorefrontLink,
    Stage07a_ArmCreateGate,
    Stage08b2_ReleaseCreateGateAndDrain,
    Stage09a_FulfillmentConvergesToActive,
    Stage09b_SettlementReadyAndCredentials,
    Stage09c2_ArmTeardownGate,
    Stage09c_LeaseRecorded,
    Stage11a2_ReleaseTeardownGateAndDrain,
    Stage11b_TeardownCompletion,
)
from tests.e2e.roles.helpers.rate_dispute_stages import (
    RateDispute12_PayerReturned,
    RateDispute13_DealEnded,
    Unreachable07_SurrenderRulingInstalled,
    Unreachable08_PaymentsUnreachable,
    Unreachable09_BuyerSurrendersUnreachable,
    Unreachable10_BillingRuns,
    Unreachable11_StopAnswerLost,
    Unreachable12_StopAnsweredOnce,
    Unreachable13_SurrenderRuled,
    Unreachable14_StorefrontRecordsTheEnd,
)
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    Recurring04_MandateApproved,
    Recurring05_DeliveryRecoveredAtTheStart,
    Recurring06_RateStartedAfterActivation,
    Recurring07_AcceptedMoneyShown,
)
from tests.e2e.roles.scenarios.vms.host_registry import (
    E2E_RATE_BUYER_END_UNREACHABLE_GPU_MODEL,
    E2E_RATE_BUYER_END_UNREACHABLE_HOST,
    E2E_RATE_BUYER_END_UNREACHABLE_POOL_ID,
    E2E_RATE_BUYER_END_UNREACHABLE_RESOURCE_ID,
)
from tests.e2e.roles.scenarios.vms.rate_servicing.conftest import RateRow
from tests.e2e.roles.scenarios.vms.rate_servicing.stages import (
    VmRateCapacityEventCycle,
    VmRateListingCreated,
)

pytestmark = [
    # The payments target first, so a run without one is a blocked skip before
    # any hold or write. Then the holds, taken before, and released after,
    # every other fixture of the module; the lane's cleanup, the row's and the
    # doubles' rules follow them, so they run while the holds stand.
    pytest.mark.usefixtures(
        "payments_config", "storefront_loops_held", "alice_loops_held",
        "fulfillment_convergence_held", "lease_watchdog_held",
        "event_delivery_held", "capacity_reservation_watchdog_held", "alice_provisioning_held",
        "registry_loops_held",
        "ensure_storefront_resumed", "reap_buyer_settle_subprocess", "release_reserved_resources",
        "purchase_cleanup", "lane_doubles_evidence", "lane_double_rules",
    ),
    pytest.mark.e2e_vm_rate_dispute,
]


@pytest.fixture(scope="module")
def rate_row() -> RateRow:
    return RateRow(host=E2E_RATE_BUYER_END_UNREACHABLE_HOST,
                   pool_id=E2E_RATE_BUYER_END_UNREACHABLE_POOL_ID,
                   resource_id=E2E_RATE_BUYER_END_UNREACHABLE_RESOURCE_ID,
                   gpu_model=E2E_RATE_BUYER_END_UNREACHABLE_GPU_MODEL)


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


class TestStage00e_ProvisioningMockMode(Stage00e_ProvisioningMockMode):
    pass


class TestStage00f1_ExecutorHostRegistry(Stage00f1_ExecutorHostRegistry):
    pass


class TestStage00h_ProvisioningStorefrontLink(Stage00h_ProvisioningStorefrontLink):
    pass


class TestStage03_ListingCreated(VmRateListingCreated):
    pass


class TestPurchase01_PayerBalanceBefore(Purchase01_PayerBalanceBefore):
    pass


class TestPurchase02_ListingDiscovered(Purchase02_ListingDiscovered):
    pass


class TestStage07a_ArmCreateGate(Stage07a_ArmCreateGate):
    pass


class TestPurchase03_Bought(Purchase03_Bought):
    pass


class TestPurchase04_PurchaseCorrelated(Purchase04_PurchaseCorrelated):
    pass


class TestStage08b2_ReleaseCreateGateAndDrain(Stage08b2_ReleaseCreateGateAndDrain):
    pass


class TestRecurring04_MandateApproved(Recurring04_MandateApproved):
    pass


class TestStage09a_FulfillmentConvergesToActive(Stage09a_FulfillmentConvergesToActive):
    pass


class TestStage09a2_CapacityEventCycle(VmRateCapacityEventCycle):
    pass


class TestRecurring05_DeliveryRecoveredAtTheStart(Recurring05_DeliveryRecoveredAtTheStart):
    pass


class TestStage09b_SettlementReadyAndCredentials(Stage09b_SettlementReadyAndCredentials):
    pass


class TestStage09c_LeaseRecorded(Stage09c_LeaseRecorded):
    pass


class TestRecurring06_RateStartedAfterActivation(Recurring06_RateStartedAfterActivation):
    pass


class TestPurchase09_PurchaseRunEnded(Purchase09_PurchaseRunEnded):
    pass


class TestRecurring07_AcceptedMoneyShown(Recurring07_AcceptedMoneyShown):
    pass


class TestStage09c2_ArmTeardownGate(Stage09c2_ArmTeardownGate):
    pass


class TestUnreachable07_SurrenderRulingInstalled(Unreachable07_SurrenderRulingInstalled):
    pass


class TestUnreachable08_PaymentsUnreachable(Unreachable08_PaymentsUnreachable):
    pass


class TestUnreachable09_BuyerSurrendersUnreachable(Unreachable09_BuyerSurrendersUnreachable):
    pass


class TestUnreachable10_BillingRuns(Unreachable10_BillingRuns):
    pass


class TestUnreachable11_StopAnswerLost(Unreachable11_StopAnswerLost):
    pass


class TestUnreachable12_StopAnsweredOnce(Unreachable12_StopAnsweredOnce):
    pass


class TestUnreachable13_SurrenderRuled(Unreachable13_SurrenderRuled):
    pass


class TestUnreachable14_StorefrontRecordsTheEnd(Unreachable14_StorefrontRecordsTheEnd):
    pass


class TestStage11a2_ReleaseTeardownGateAndDrain(Stage11a2_ReleaseTeardownGateAndDrain):
    pass


class TestStage11b_TeardownCompletion(Stage11b_TeardownCompletion):
    pass


class TestRateDispute12_PayerReturned(RateDispute12_PayerReturned):
    pass


class TestRateDispute13_DealEnded(RateDispute13_DealEnded):
    pass
