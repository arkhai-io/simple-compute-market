"""Live verification: a never-delivered VM rate deal's setup charge returned.

Extends ``e2e_vm_rate_servicing``'s undelivered row in the live verification
form, against the run's external payments target in test mode and a hosted
dispute authority, on wall time, with mock provisioning. The run's buyer buys
the topology's setup-priced recurring on-demand option through ``market buy``,
through the recurring purchase's shared stages to its mandate; the create job
stays at its gate past the delivery deadline, so the site never activates the
deal and no rate part starts. Once the deadline has passed, one servicing step
records the seller's non-delivery and files ``delivery_end`` as the payee with
``delivered: false`` for the Agreement's start. The authority's mechanical
ruling is polled until the case is closed and held to the lane twin's assertion
(``producer_assertions.assert_non_delivery_ruled``): the setup charge returned
whole, the rate part stopped returning everything it reserved, and the payer
returned everything it paid. No stage runs after it. Every stage requires the
module's one observation, whose outcome the module logs at its end. A
recommended rule system that rules no payee's ``delivery_end`` mechanically is
a blocked skip at the module's ``rule_system`` fixture, before anything is
bought, and leaves it unproven. In no lane: a lane-owned payments or mediation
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
    Stage09c2_ArmTeardownGate,
)
from tests.e2e.roles.helpers.live_stages import (
    MECHANICAL_RULES,
    Live00_LabelledLiveEvidence,
    LiveUndelivered05_NothingDeliveredAtTheStart,
    LiveUndelivered08_StorefrontFilesUndelivered,
    LiveUndelivered09_SetupChargeReturned,
)
from tests.e2e.roles.helpers.live_verification import Provenance
from tests.e2e.roles.helpers.rate_servicing_stages import SETUP_AMOUNT
from tests.e2e.roles.helpers.recurring_purchase_stages import Recurring04_MandateApproved
from tests.e2e.roles.scenarios.vms.host_registry import (
    E2E_LIVE_UNDELIVERED_GPU_MODEL,
    E2E_LIVE_UNDELIVERED_HOST,
    E2E_LIVE_UNDELIVERED_POOL_ID,
    E2E_LIVE_UNDELIVERED_RESOURCE_ID,
)
from tests.e2e.roles.scenarios.vms.rate_servicing.conftest import RateRow
from tests.e2e.roles.scenarios.vms.rate_servicing.stages import VmRateListingCreated

#: The observation every stage of this module requires.
OBSERVATIONS = ("a never-delivered deal's setup charge returned",)

#: What the module needs of the rule system its deal names.
RULE_SYSTEM_NEED = MECHANICAL_RULES

pytestmark = [
    # The prerequisites first — the payments and mediation targets, the rule
    # system the deal names, the provenance, mock provisioning and the buyer's
    # balance — so a topology missing one is a blocked skip naming it before
    # the module's holds or purchase. Then the holds, taken before, and
    # released after, every other fixture of the module; the cleanup follows
    # them, so it runs while the holds stand.
    pytest.mark.usefixtures(
        "payments_config", "mediation_target", "rule_system", "live_provenance",
        "mock_provisioning", "funded_buyer",
        "storefront_loops_held", "fulfillment_convergence_held", "lease_watchdog_held",
        "ensure_storefront_resumed", "reap_buyer_settle_subprocess",
        "release_reserved_resources", "purchase_cleanup",
    ),
    pytest.mark.e2e_vm_live_dispute,
]


@pytest.fixture(scope="module")
def rate_row() -> RateRow:
    return RateRow(host=E2E_LIVE_UNDELIVERED_HOST, pool_id=E2E_LIVE_UNDELIVERED_POOL_ID,
                   resource_id=E2E_LIVE_UNDELIVERED_RESOURCE_ID,
                   gpu_model=E2E_LIVE_UNDELIVERED_GPU_MODEL, setup_amount=SETUP_AMOUNT)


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


class TestRecurring04_MandateApproved(Recurring04_MandateApproved):
    pass


class TestLiveUndelivered05_NothingDeliveredAtTheStart(
        LiveUndelivered05_NothingDeliveredAtTheStart):
    pass


class TestStage09c2_ArmTeardownGate(Stage09c2_ArmTeardownGate):
    pass


class TestLiveUndelivered08_StorefrontFilesUndelivered(
        LiveUndelivered08_StorefrontFilesUndelivered):
    pass


class TestLiveUndelivered09_SetupChargeReturned(LiveUndelivered09_SetupChargeReturned):
    pass
