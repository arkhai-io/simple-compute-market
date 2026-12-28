"""Live verification: the site's end before the buyer's case, on a VM on-demand rate deal.

Extends ``e2e_vm_rate_dispute``'s site's end before the buyer's case in the live
verification form: against the run's external payments target in test mode and
its hosted dispute authority, on wall time, with mock provisioning. The run's
buyer buys a recurring on-demand option through ``market buy`` under the run's
period and term, and the deal is delivered, through the recurring purchase's
shared stages. Before anything is bought, the advertisement of the dispute
authority the buyer's registry recommends, read through the mediation kit's
public client, names mechanical revisions. Once the payments authority holds the
first period's earnings, with event delivery and the storefront's loops held,
the site's operator terminates the deal's lease and its report waits; a minute
after the site's end, the buyer's ``market end --end-now-regardless`` surrenders
the deal, which the storefront, not having heard of the site's end,
acknowledges in a signed receipt carrying its concurrence, and the buyer files
``delivery_end(cause=payer)`` from that receipt. The authority rules that
payee-signed claim mechanically, its record and the payments snapshot held to
the lane twin's assertion (``assert_payer_surrender_ruled``). One event-delivery
step and one servicing step then record the site's earlier end and file the
payee's revision, the input its lane twin gave the mediation double; the
authority's ruling of it is held to the lane twin's revision assertion: basis
``payee_filed``, the delivery end at the site's end, a stop there whose reversal
returns what the payer's stop settled beyond it, the Agreement's premature-stop
penalty, which the surrender's ruling did not take, the extension lifted and the
case closed (``producer_assertions.assert_payee_revision_ruled``). No operator
endpoint is called, and no stage runs after the assertion.

Every stage requires the module's one observation, whose outcome the module
logs at its end (``helpers/qualification.py``). A recommended rule system whose
mechanical rules rule no revisions, or that the authority does not hold, is a
blocked skip naming the requirement at the module's ``rule_system`` fixture,
before anything is bought, so the observation is unproven, never made. In no
lane: a lane-owned payments or mediation target is a blocked skip. Its topology
requirements are ``e2e-tests/README.md``'s "Live verification".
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
    MECHANICAL_REVISIONS,
    Live00_LabelledLiveEvidence,
    LiveDispute07_FirstPeriodHeld,
    LiveSiteEnd08_SiteEndsTheLeaseUnheard,
    LiveSiteEnd09_BuyerSurrendersUnheard,
    LiveSiteEnd10_SurrenderRulingRead,
    LiveSiteEnd11_StorefrontFilesTheRevision,
    LiveSiteEnd12_RevisionRulingRead,
)
from tests.e2e.roles.helpers.live_verification import Provenance
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    Recurring04_MandateApproved,
    Recurring05_DeliveryRecoveredAtTheStart,
    Recurring06_RateStartedAfterActivation,
    Recurring07_AcceptedMoneyShown,
)
from tests.e2e.roles.scenarios.vms.host_registry import (
    E2E_LIVE_SITE_END_UNHEARD_GPU_MODEL,
    E2E_LIVE_SITE_END_UNHEARD_HOST,
    E2E_LIVE_SITE_END_UNHEARD_POOL_ID,
    E2E_LIVE_SITE_END_UNHEARD_RESOURCE_ID,
)
from tests.e2e.roles.scenarios.vms.rate_servicing.conftest import RateRow
from tests.e2e.roles.scenarios.vms.rate_servicing.stages import (
    VmRateCapacityEventCycle,
    VmRateListingCreated,
)

#: The observation every stage of this module requires.
OBSERVATIONS = ("the surrender ruling and the payee's revision after the site's unheard end",)

#: What the module needs of the rule system its deal names.
RULE_SYSTEM_NEED = MECHANICAL_REVISIONS

pytestmark = [
    # The prerequisites first — the payments and mediation targets, the rule
    # system the deal names, the provenance, mock provisioning and the buyer's
    # balance — so a topology missing one is a blocked skip naming it before
    # the module's holds or purchase. Then the holds, taken before, and
    # released after, every other fixture of the module, event delivery's among
    # them so the site's report waits until a stage steps it; the cleanup
    # follows them, so it runs while the holds stand.
    pytest.mark.usefixtures(
        "payments_config", "mediation_target", "rule_system", "live_provenance",
        "mock_provisioning", "funded_buyer",
        "storefront_loops_held", "fulfillment_convergence_held", "lease_watchdog_held",
        "event_delivery_held",
        "ensure_storefront_resumed", "reap_buyer_settle_subprocess",
        "release_reserved_resources", "purchase_cleanup",
    ),
    pytest.mark.e2e_vm_live_dispute,
]


@pytest.fixture(scope="module")
def rate_row() -> RateRow:
    """The row's own supply, its option on-demand, as its lane twin's, so the
    Agreement states the premature-stop penalty the revision takes."""
    return RateRow(host=E2E_LIVE_SITE_END_UNHEARD_HOST,
                   pool_id=E2E_LIVE_SITE_END_UNHEARD_POOL_ID,
                   resource_id=E2E_LIVE_SITE_END_UNHEARD_RESOURCE_ID,
                   gpu_model=E2E_LIVE_SITE_END_UNHEARD_GPU_MODEL)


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


class TestLiveDispute07_FirstPeriodHeld(LiveDispute07_FirstPeriodHeld):
    pass


class TestLiveSiteEnd08_SiteEndsTheLeaseUnheard(LiveSiteEnd08_SiteEndsTheLeaseUnheard):
    pass


class TestLiveSiteEnd09_BuyerSurrendersUnheard(LiveSiteEnd09_BuyerSurrendersUnheard):
    pass


class TestLiveSiteEnd10_SurrenderRulingRead(LiveSiteEnd10_SurrenderRulingRead):
    pass


class TestLiveSiteEnd11_StorefrontFilesTheRevision(LiveSiteEnd11_StorefrontFilesTheRevision):
    pass


class TestLiveSiteEnd12_RevisionRulingRead(LiveSiteEnd12_RevisionRulingRead):
    pass
