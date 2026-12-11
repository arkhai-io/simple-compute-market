"""Earlier evidence after a seller's filed end on a running VM rate deal, revised.

The lane's buyer buys a recurring spot option through ``market buy``, and the
deal is delivered at the Agreement's start; the payments double reserves the
part through the Agreement's end. A minute into the second period, with event
delivery and the storefront's loops held, the site's operator terminates the
deal's lease: its report waits, and the storefront hears nothing. A period
later, with two periods held, a rule on the mediation double, held at its gate,
waits for the seller's filing, and the storefront's administrator ends the
delivery as a failure, which files ``delivery_end`` as the payee at that later
instant. Lane time passes another period's end and the ruling resumes as the
dispute authority documents a mechanical ruling: the authority's stop returns
the period in progress and the period earned since the end is reversed; a spot
option states no penalty, so the ruling carries none; the case closes. Then a
gated ruling of the payee's revision is installed as the authority's
``payee-revision-after-payee-ruling`` trace rules one. One event-delivery step
and one servicing step, which reads the deal's lease at the site, record the
site's earlier end and file the payee's ``delivery_end`` for it as a case of its
own, listed open by a second step while its ruling waits. The ruling resumes:
its stop, at the site's end, is answered with the authority's earlier stop, the
period earned between the two ends is reversed net of the earlier reversal,
with no penalty, and the case closes, asserted through
``assert_payee_revision_ruled``. A servicing step records the revised end, the deal is torn
down, the payer gets back all but the first period, and the seller's list shows
the deal ended with both cases closed. The stages are the recurring purchase's
through its accepted money, the rate rows' reservation, then
``rate_dispute_stages.py``'s. Lane-double evidence; mock delivery is never
evidence of a real guest.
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
    RateDispute07_FirstPeriodHeld,
    RateDispute12_PayerReturned,
    Revision07_SiteEndsTheLeaseUnheard,
    Revision08_SellerFailsLater,
    Revision10_EarlierRulingApplied,
    Revision11_RevisionRulingInstalled,
    Revision12_StorefrontFilesTheRevision,
    Revision13_RevisionListedOpen,
    Revision14_RevisionRuled,
    Revision15_StorefrontRecordsTheRevision,
    Revision16_DealEnded,
    SellerFiling08_MechanicalRulingInstalled,
    SellerFiling09_StorefrontFilesAsPayee,
)
from tests.e2e.roles.helpers.rate_servicing_stages import (
    SPOT_NOTICE_SECONDS,
    Reservation06_ThroughTheAgreementsEnd,
)
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    Recurring04_MandateApproved,
    Recurring05_DeliveryRecoveredAtTheStart,
    Recurring06_RateStartedAfterActivation,
    Recurring07_AcceptedMoneyShown,
)
from tests.e2e.roles.scenarios.vms.host_registry import (
    E2E_RATE_EARLIER_EVIDENCE_GPU_MODEL,
    E2E_RATE_EARLIER_EVIDENCE_HOST,
    E2E_RATE_EARLIER_EVIDENCE_POOL_ID,
    E2E_RATE_EARLIER_EVIDENCE_RESOURCE_ID,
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
    return RateRow(host=E2E_RATE_EARLIER_EVIDENCE_HOST, pool_id=E2E_RATE_EARLIER_EVIDENCE_POOL_ID,
                   resource_id=E2E_RATE_EARLIER_EVIDENCE_RESOURCE_ID,
                   gpu_model=E2E_RATE_EARLIER_EVIDENCE_GPU_MODEL,
                   payee_notice_seconds=SPOT_NOTICE_SECONDS)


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


class TestRevision07_SiteEndsTheLeaseUnheard(Revision07_SiteEndsTheLeaseUnheard):
    pass


class TestRevision08_SellerFailsLater(Revision08_SellerFailsLater):
    pass


class TestSellerFiling08_MechanicalRulingInstalled(SellerFiling08_MechanicalRulingInstalled):
    pass


class TestSellerFiling09_StorefrontFilesAsPayee(SellerFiling09_StorefrontFilesAsPayee):
    pass


class TestRevision10_EarlierRulingApplied(Revision10_EarlierRulingApplied):
    pass


class TestRevision11_RevisionRulingInstalled(Revision11_RevisionRulingInstalled):
    pass


class TestRevision12_StorefrontFilesTheRevision(Revision12_StorefrontFilesTheRevision):
    pass


class TestRevision13_RevisionListedOpen(Revision13_RevisionListedOpen):
    pass


class TestRevision14_RevisionRuled(Revision14_RevisionRuled):
    pass


class TestRevision15_StorefrontRecordsTheRevision(Revision15_StorefrontRecordsTheRevision):
    pass


class TestStage11a2_ReleaseTeardownGateAndDrain(Stage11a2_ReleaseTeardownGateAndDrain):
    pass


class TestStage11b_TeardownCompletion(Stage11b_TeardownCompletion):
    pass


class TestRateDispute12_PayerReturned(RateDispute12_PayerReturned):
    pass


class TestRevision16_DealEnded(Revision16_DealEnded):
    pass
