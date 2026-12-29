"""A seller's filing whose penalty exceeds everything held, on the VM lane's setup-priced option.

The lane's buyer buys the lane's setup-priced recurring on-demand option
through ``market buy``: its mandate holds the setup charge as a once part
before the rate part. The deal is delivered at the Agreement's start and the
payments double reserves the rate part through the Agreement's end. A minute
into the second period, with the setup charge and the first period's earnings
held, a rule on the mediation double, held at its gate, waits for the seller's
filing and rules it as the dispute authority documents a mechanical ruling of
a delivered deal's filing, which keeps the setup charge, with the Agreement's
penalty. The
storefront's administrator ends the delivery as a failure, and the storefront
files ``delivery_end`` as the payee, holding both parts. Lane time passes the
second period's end and the ruling resumes: the authority's stop returns the
period in progress, the period earned since the end is reversed, and the
Agreement's penalty, 24 periods' price, exceeds what the parts then hold, so it
takes both, the setup charge and the first period; the case closes. The
storefront records the authority's stop with no further filing, the deal is
torn down, the payer gets back everything it paid, and the seller's list shows
the deal ended. The stages are the recurring
purchase's through its accepted money, the rate rows' reservation, then
``rate_dispute_stages.py``'s seller filing and its penalty's cap. No
published trace rules a penalty on a delivered deal's setup charge; the
mediation double's rule that takes it is the one the live verification of the
setup charge alone held (``e2e_vm_live_dispute``'s
``test_setup_alone_held.py``) qualifies against the dispute authority. That module
observes no penalty taking two parts at once. Lane-double evidence; mock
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
    PenaltyCap10b_EveryHoldingTaken,
    RateDispute07_FirstPeriodHeld,
    RateDispute12_PayerReturned,
    RateDispute13_DealEnded,
    SellerFiling08_MechanicalRulingInstalled,
    SellerFiling09_StorefrontFilesAsPayee,
    SellerFiling10_RulingApplied,
    SellerFiling11_StorefrontRecordsTheRuling,
)
from tests.e2e.roles.helpers.rate_servicing_stages import (
    SETUP_AMOUNT,
    Reservation06_ThroughTheAgreementsEnd,
)
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    Recurring04_MandateApproved,
    Recurring05_DeliveryRecoveredAtTheStart,
    Recurring06_RateStartedAfterActivation,
    Recurring07_AcceptedMoneyShown,
)
from tests.e2e.roles.scenarios.vms.host_registry import (
    E2E_RATE_PENALTY_ABOVE_HOLDINGS_GPU_MODEL,
    E2E_RATE_PENALTY_ABOVE_HOLDINGS_HOST,
    E2E_RATE_PENALTY_ABOVE_HOLDINGS_POOL_ID,
    E2E_RATE_PENALTY_ABOVE_HOLDINGS_RESOURCE_ID,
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
    return RateRow(host=E2E_RATE_PENALTY_ABOVE_HOLDINGS_HOST,
                   pool_id=E2E_RATE_PENALTY_ABOVE_HOLDINGS_POOL_ID,
                   resource_id=E2E_RATE_PENALTY_ABOVE_HOLDINGS_RESOURCE_ID,
                   gpu_model=E2E_RATE_PENALTY_ABOVE_HOLDINGS_GPU_MODEL,
                   setup_amount=SETUP_AMOUNT)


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


class TestReservation06_ThroughTheAgreementsEnd(Reservation06_ThroughTheAgreementsEnd):
    pass


class TestRateDispute07_FirstPeriodHeld(RateDispute07_FirstPeriodHeld):
    pass


class TestSellerFiling08_MechanicalRulingInstalled(SellerFiling08_MechanicalRulingInstalled):
    pass


class TestSellerFiling09_StorefrontFilesAsPayee(SellerFiling09_StorefrontFilesAsPayee):
    pass


class TestSellerFiling10_RulingApplied(SellerFiling10_RulingApplied):
    pass


class TestPenaltyCap10b_EveryHoldingTaken(PenaltyCap10b_EveryHoldingTaken):
    pass


class TestSellerFiling11_StorefrontRecordsTheRuling(SellerFiling11_StorefrontRecordsTheRuling):
    pass


class TestStage11a2_ReleaseTeardownGateAndDrain(Stage11a2_ReleaseTeardownGateAndDrain):
    pass


class TestStage11b_TeardownCompletion(Stage11b_TeardownCompletion):
    pass


class TestRateDispute12_PayerReturned(RateDispute12_PayerReturned):
    pass


class TestRateDispute13_DealEnded(RateDispute13_DealEnded):
    pass
