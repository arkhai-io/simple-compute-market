"""A VM on-demand rate deal whose funds run out while the payment authority is
out of reach, on the mock VM lane.

The row's pool states an unconfirmed-funding bound of 900 seconds before the
deal is registered. The lane's buyer buys a recurring on-demand option through
``market buy``, paying from the lane's second payer, which the row first funds
with the price of the part's first reservation and nothing beyond it, so the
payments double's further reservation adds no period. A servicing step saves
the funded instant the storefront's read verifies; the payments double's
unavailable rule then answers nothing, and lane time set to that instant plus
900 has the storefront end delivery there, pending, and tear the deal down.
With the rule removed, one more step reads the authority's ``terms`` stop at
the funded instant, which governs, nothing filed, after which the buyer's read
says a top-up cannot revive the deal. The stages are the row's funding of the
second payer, the recurring purchase's through its accepted money, then
``rate_servicing_stages.py``'s reservation and out-of-reach rows, and the
funds-running-out row's buyer read. Lane-double evidence; mock delivery is
never evidence of a real guest.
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
from tests.e2e.roles.helpers.rate_servicing_stages import (
    UNCONFIRMED_FUNDING_SECONDS,
    Exhaustion08_BuyerToldANewDealIsNeeded,
    Reservation06_ThroughTheAgreementsEnd,
    Unconfirmed00_PayerFundedThroughTheFirstReservation,
    Unconfirmed06_StorefrontReadsTheFundedInstant,
    Unconfirmed07_PaymentAuthorityOutOfReach,
    Unconfirmed08_EndedAtTheBound,
    Unconfirmed09_FundsHadRunOut,
)
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    Recurring04_MandateApproved,
    Recurring05_DeliveryRecoveredAtTheStart,
    Recurring06_RateStartedAfterActivation,
    Recurring07_AcceptedMoneyShown,
)
from tests.e2e.roles.scenarios.vms.host_registry import (
    E2E_RATE_UNCONFIRMED_EXHAUSTED_GPU_MODEL,
    E2E_RATE_UNCONFIRMED_EXHAUSTED_HOST,
    E2E_RATE_UNCONFIRMED_EXHAUSTED_POOL_ID,
    E2E_RATE_UNCONFIRMED_EXHAUSTED_RESOURCE_ID,
)
from tests.e2e.roles.scenarios.vms.rate_servicing.conftest import RateRow
from tests.e2e.roles.scenarios.vms.rate_servicing.stages import (
    VmRateCapacityEventCycle,
    VmRateListingCreated,
)

pytestmark = [
    # The payments target first, so a run without one is a blocked skip before
    # any hold or write. Then the holds, taken before, and released after,
    # every other fixture of the module; the lane's cleanup and the row's
    # follow them, so they run while the holds stand.
    pytest.mark.usefixtures(
        "payments_config", "storefront_loops_held", "alice_loops_held",
        "fulfillment_convergence_held", "lease_watchdog_held",
        "event_delivery_held", "capacity_reservation_watchdog_held", "alice_provisioning_held",
        "registry_loops_held",
        "ensure_storefront_resumed", "reap_buyer_settle_subprocess", "release_reserved_resources",
        "purchase_cleanup", "lane_doubles_evidence",
    ),
    pytest.mark.e2e_vm_rate_servicing,
]


@pytest.fixture(scope="module")
def rate_row() -> RateRow:
    return RateRow(host=E2E_RATE_UNCONFIRMED_EXHAUSTED_HOST,
                   pool_id=E2E_RATE_UNCONFIRMED_EXHAUSTED_POOL_ID,
                   resource_id=E2E_RATE_UNCONFIRMED_EXHAUSTED_RESOURCE_ID,
                   gpu_model=E2E_RATE_UNCONFIRMED_EXHAUSTED_GPU_MODEL,
                   rate_payer=True, unconfirmed_funding=UNCONFIRMED_FUNDING_SECONDS)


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


class TestUnconfirmed00_PayerFundedThroughTheFirstReservation(
        Unconfirmed00_PayerFundedThroughTheFirstReservation):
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


class TestReservation06_ThroughTheAgreementsEnd(Reservation06_ThroughTheAgreementsEnd):
    pass


class TestUnconfirmed06_StorefrontReadsTheFundedInstant(
        Unconfirmed06_StorefrontReadsTheFundedInstant):
    pass


class TestUnconfirmed07_PaymentAuthorityOutOfReach(Unconfirmed07_PaymentAuthorityOutOfReach):
    pass


class TestUnconfirmed08_EndedAtTheBound(Unconfirmed08_EndedAtTheBound):
    pass


class TestUnconfirmed09_FundsHadRunOut(Unconfirmed09_FundsHadRunOut):
    pass


class TestStage11a2_ReleaseTeardownGateAndDrain(Stage11a2_ReleaseTeardownGateAndDrain):
    pass


class TestStage11b_TeardownCompletion(Stage11b_TeardownCompletion):
    pass


class TestExhaustion08_BuyerToldANewDealIsNeeded(Exhaustion08_BuyerToldANewDealIsNeeded):
    pass
