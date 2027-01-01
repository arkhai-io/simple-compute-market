"""Live verification: a case over a VM on-demand rate part already paid out.

Extends ``e2e_vm_rate_dispute``'s case over a paid-out part in the live
verification form: against the run's external payments target in test mode and
its hosted dispute authority, on wall time, with mock provisioning. The run's
buyer buys a recurring on-demand option through ``market buy`` under the run's
period and term, and the deal is delivered, through the recurring purchase's
shared stages; the buyer's own ``market end`` a minute into the first period
stops the part, charging the started period, as the buyer's stop module sends
it. The part's hold runs from its stop for the Agreement's dispute window: the
release instant the payments authority's snapshot states is waited for and the
snapshot polled until the part has paid out. The buyer then files
``delivery_end`` at its stop's instant, the input its lane twin gave the
mediation double; the authority accepts it with the part ``not_held`` because it
``paid_out`` and dismisses it on its own schedule, its signed record and the
payments snapshots before and after held to the lane twin's assertion:
dismissed ``nothing_held``, no ruling, no payment event of the authority's, the
part as it was (``producer_assertions.assert_paid_out_case_dismissed``). No
operator endpoint is called, and no stage runs after the assertion.

Every stage requires the module's one observation, whose outcome the module
logs at its end (``helpers/qualification.py``). The release falls the dispute
window after the stop, a window the market holds to at least the authority's
advertised minimum filing window plus the delivery deadline, so before its
holds and anything it buys the module reads the advertisement of the authority
the buyer's registry recommends: one whose minimum, beside the deadline, a run
cannot wait out within its term — a production-shaped authority's — is a
blocked skip naming the short-filing-window requirement at the module's
``short_filing_window`` fixture, so the observation is unproven, never made. So
is a recommended rule system the authority does not hold, at its
``rule_system`` fixture; the module needs nothing of that rule system's chain,
which never sees the case. In no lane: a lane-owned payments or mediation
target is a blocked skip. Its topology requirements are
``e2e-tests/README.md``'s "Live verification".
"""

from __future__ import annotations

import pytest

from tests.e2e.roles.helpers import live_verification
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
)
from tests.e2e.roles.helpers.live_stages import (
    RULE_SYSTEM_HELD,
    Live00_LabelledLiveEvidence,
    LiveBuyerStop_PayerStopCharged,
    LivePaidOut08_PartPaidOut,
    LivePaidOut09_BuyerFilesOverThePaidOutPart,
)
from tests.e2e.roles.helpers.live_verification import Provenance
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    Recurring04_MandateApproved,
    Recurring05_DeliveryRecoveredAtTheStart,
    Recurring06_RateStartedAfterActivation,
    Recurring07_AcceptedMoneyShown,
)
from tests.e2e.roles.scenarios.vms.host_registry import (
    E2E_LIVE_PAID_OUT_GPU_MODEL,
    E2E_LIVE_PAID_OUT_HOST,
    E2E_LIVE_PAID_OUT_POOL_ID,
    E2E_LIVE_PAID_OUT_RESOURCE_ID,
)
from tests.e2e.roles.scenarios.vms.rate_servicing.conftest import RateRow
from tests.e2e.roles.scenarios.vms.rate_servicing.stages import (
    VmRateCapacityEventCycle,
    VmRateListingCreated,
)

#: The observation every stage of this module requires.
OBSERVATIONS = ("a case over a paid-out part dismissed",)

#: What the module needs of the rule system its deal names.
RULE_SYSTEM_NEED = RULE_SYSTEM_HELD

pytestmark = [
    # The prerequisites first — the payments and mediation targets, the rule
    # system the deal names, the dispute authority's short filing window, the
    # provenance, mock provisioning and the buyer's balance — so a topology
    # missing one is a blocked skip naming it before the module's holds or
    # purchase. Then the holds, taken before, and released after, every other
    # fixture of the module; the cleanup follows them, so it runs while the
    # holds stand.
    pytest.mark.usefixtures(
        "payments_config", "mediation_target", "rule_system", "short_filing_window",
        "live_provenance", "mock_provisioning", "funded_buyer",
        "storefront_loops_held", "fulfillment_convergence_held", "lease_watchdog_held",
        "ensure_storefront_resumed", "reap_buyer_settle_subprocess",
        "release_reserved_resources", "purchase_cleanup",
    ),
    pytest.mark.e2e_vm_live_dispute,
]


@pytest.fixture(scope="module")
def rate_row() -> RateRow:
    """The row's own supply, its option on-demand, as its lane twin's."""
    return RateRow(host=E2E_LIVE_PAID_OUT_HOST, pool_id=E2E_LIVE_PAID_OUT_POOL_ID,
                   resource_id=E2E_LIVE_PAID_OUT_RESOURCE_ID,
                   gpu_model=E2E_LIVE_PAID_OUT_GPU_MODEL)


@pytest.fixture(scope="module")
def live_provenance() -> Provenance:
    """The run's provenance with the mediation authority's revision, since
    the evidence is also that authority's."""
    return live_verification.live_provenance(mediation=True)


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


class TestLive00_LabelledLiveEvidence(Live00_LabelledLiveEvidence):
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


class TestLiveBuyerStop_PayerStopCharged(LiveBuyerStop_PayerStopCharged):
    pass


class TestLivePaidOut08_PartPaidOut(LivePaidOut08_PartPaidOut):
    pass


class TestLivePaidOut09_BuyerFilesOverThePaidOutPart(LivePaidOut09_BuyerFilesOverThePaidOutPart):
    pass
