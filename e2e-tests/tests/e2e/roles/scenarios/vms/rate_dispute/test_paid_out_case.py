"""A case over a VM rate part already paid out, dismissed with nothing held, on the mock VM lane.

The lane's buyer buys a recurring on-demand option through ``market buy``, the
deal is delivered at the Agreement's start, and the buyer ends it by its own
stop a minute into the first period, which charges the started period; the
deal is torn down. The part's hold runs from its stop for the Agreement's
dispute window, so lane time — every party's, the doubles' among them — is set
past the release instant the signed snapshot states, and the part pays out.
The buyer then files ``delivery_end`` through the mediation kit's dispute
adapter, as its lifecycle would: payments will not extend a stopped part
holding nothing, so the mediation double accepts the filing with the part
``not_held``, ``paid_out``, and dismisses the case with nothing held, and no
money moves. The seller's list shows the deal ended with no open case. The
stages are the recurring purchase's through the buyer's stop, then
``rate_dispute_stages.py``'s paid-out case. Lane time only moves forward, so
the modules after this one start where it left it. Lane-double evidence; mock
delivery is never evidence of a real guest.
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
    PaidOut10_PartPaidOut,
    PaidOut11_BuyerFilesOverThePaidOutPart,
    RateDispute13_DealEnded,
)
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    Recurring04_MandateApproved,
    Recurring05_DeliveryRecoveredAtTheStart,
    Recurring06_RateStartedAfterActivation,
    Recurring07_AcceptedMoneyShown,
    Recurring08_BuyerEnds,
    Recurring09_PayerChargedOnePeriod,
)
from tests.e2e.roles.scenarios.vms.host_registry import (
    E2E_RATE_PAID_OUT_GPU_MODEL,
    E2E_RATE_PAID_OUT_HOST,
    E2E_RATE_PAID_OUT_POOL_ID,
    E2E_RATE_PAID_OUT_RESOURCE_ID,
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
    return RateRow(host=E2E_RATE_PAID_OUT_HOST, pool_id=E2E_RATE_PAID_OUT_POOL_ID,
                   resource_id=E2E_RATE_PAID_OUT_RESOURCE_ID,
                   gpu_model=E2E_RATE_PAID_OUT_GPU_MODEL)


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


class TestRecurring08_BuyerEnds(Recurring08_BuyerEnds):
    pass


class TestStage11a2_ReleaseTeardownGateAndDrain(Stage11a2_ReleaseTeardownGateAndDrain):
    pass


class TestStage11b_TeardownCompletion(Stage11b_TeardownCompletion):
    pass


class TestRecurring09_PayerChargedOnePeriod(Recurring09_PayerChargedOnePeriod):
    pass


class TestPaidOut10_PartPaidOut(PaidOut10_PartPaidOut):
    pass


class TestPaidOut11_BuyerFilesOverThePaidOutPart(PaidOut11_BuyerFilesOverThePaidOutPart):
    pass


class TestRateDispute13_DealEnded(RateDispute13_DealEnded):
    pass
