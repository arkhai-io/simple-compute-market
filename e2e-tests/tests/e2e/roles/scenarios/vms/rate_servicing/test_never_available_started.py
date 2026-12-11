"""A VM rate deal on the setup-priced option, activated and billed and never
available, on the mock VM lane.

The lane's buyer buys a recurring on-demand option on the lane's setup-priced
option through ``market buy``. A payments double rule loses the answer to the
deal's billing start once the double has recorded it, so the delivery re-drive
at the Agreement's start has the site activate the deal and starts billing
before the delivery deadline, but never learns it did, and never records the
deal available. A ruling is installed on the mediation double, held at its
gate, as the dispute authority rules a payee's filing for a deal never
delivered. Lane time passes the deadline into the second period, the rule is
removed, and one servicing step records the seller's non-delivery and files
``delivery_end`` as the payee with ``delivered: false`` for the Agreement's
start; the accepted billing start stands as history, and the re-drive records
nothing available. The ruling resumes: it returns the setup charge, stops the
rate part and reverses the period it earned since the start, and its penalty
finds nothing held. The storefront records the ruling, tears the deal down, the
payer has back everything it paid, and the seller's list shows the deal ended.
The stages are the recurring purchase's through its delivery re-drive, then
``rate_servicing_stages.py``'s non-delivery stages. Lane-double evidence; mock
delivery is never evidence of a real guest.
"""

from __future__ import annotations

import pytest

from tests.e2e.roles.helpers.buyer_purchase_stages import (
    Purchase01_PayerBalanceBefore,
    Purchase02_ListingDiscovered,
    Purchase03_Bought,
    Purchase04_PurchaseCorrelated,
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
    Stage09c2_ArmTeardownGate,
    Stage11a2_ReleaseTeardownGateAndDrain,
    Stage11b_TeardownCompletion,
)
from tests.e2e.roles.helpers.rate_servicing_stages import (
    SETUP_AMOUNT,
    NonDelivery07_RulingInstalled,
    NonDelivery08_DeadlinePasses,
    NonDelivery09_RulingApplied,
    NonDelivery10_StorefrontRecordsTheRuling,
    NonDelivery11_TeardownDispatched,
    NonDelivery12_PayerReturnedEverything,
    NonDelivery13_DealEnded,
    Unavailable05_BillingStartAnswerLost,
    Unavailable06_BillingStartedAndNotAvailable,
    Unavailable09_StillNotAvailablePastTheDeadline,
)
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    Recurring04_MandateApproved,
    Recurring05_DeliveryRecoveredAtTheStart,
)
from tests.e2e.roles.scenarios.vms.host_registry import (
    E2E_RATE_UNAVAILABLE_GPU_MODEL,
    E2E_RATE_UNAVAILABLE_HOST,
    E2E_RATE_UNAVAILABLE_POOL_ID,
    E2E_RATE_UNAVAILABLE_RESOURCE_ID,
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
    pytest.mark.e2e_vm_rate_servicing,
]


@pytest.fixture(scope="module")
def rate_row() -> RateRow:
    return RateRow(host=E2E_RATE_UNAVAILABLE_HOST, pool_id=E2E_RATE_UNAVAILABLE_POOL_ID,
                   resource_id=E2E_RATE_UNAVAILABLE_RESOURCE_ID,
                   gpu_model=E2E_RATE_UNAVAILABLE_GPU_MODEL, setup_amount=SETUP_AMOUNT)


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


class TestUnavailable05_BillingStartAnswerLost(Unavailable05_BillingStartAnswerLost):
    pass


class TestStage09a_FulfillmentConvergesToActive(Stage09a_FulfillmentConvergesToActive):
    pass


class TestStage09a2_CapacityEventCycle(VmRateCapacityEventCycle):
    pass


class TestRecurring05_DeliveryRecoveredAtTheStart(Recurring05_DeliveryRecoveredAtTheStart):
    pass


class TestUnavailable06_BillingStartedAndNotAvailable(Unavailable06_BillingStartedAndNotAvailable):
    pass


class TestStage09c2_ArmTeardownGate(Stage09c2_ArmTeardownGate):
    pass


class TestNonDelivery07_RulingInstalled(NonDelivery07_RulingInstalled):
    pass


class TestNonDelivery08_DeadlinePasses(NonDelivery08_DeadlinePasses):
    pass


class TestUnavailable09_StillNotAvailablePastTheDeadline(Unavailable09_StillNotAvailablePastTheDeadline):
    pass


class TestNonDelivery09_RulingApplied(NonDelivery09_RulingApplied):
    pass


class TestNonDelivery10_StorefrontRecordsTheRuling(NonDelivery10_StorefrontRecordsTheRuling):
    pass


class TestNonDelivery11_TeardownDispatched(NonDelivery11_TeardownDispatched):
    pass


class TestStage11a2_ReleaseTeardownGateAndDrain(Stage11a2_ReleaseTeardownGateAndDrain):
    pass


class TestStage11b_TeardownCompletion(Stage11b_TeardownCompletion):
    pass


class TestNonDelivery12_PayerReturnedEverything(NonDelivery12_PayerReturnedEverything):
    pass


class TestNonDelivery13_DealEnded(NonDelivery13_DealEnded):
    pass
