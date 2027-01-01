"""Live verification: a contested case carrying both parties' evidence on a VM on-demand rate deal.

Extends ``e2e_vm_rate_dispute``'s contested case carrying both parties'
evidence in the live verification form: against the run's external payments
target in test mode and its hosted dispute authority, on wall time, with mock
provisioning. The run's buyer buys a recurring on-demand option through
``market buy --watchdog`` under the run's period and term, run in the harness's
process with its probe and every wait it makes programmed by the harness
(``helpers/in_process_buyer.py``), and the deal is delivered, through the
recurring purchase's shared stages; the buyer's watchdog probes the deal's
access from available and a minute into the first period. Then the access stops
answering: the watchdog's probes fail twice, the second once the Agreement's
start plus two minutes is reached, at most a minute after the first, and it
keeps its observation and stops the part at the payments authority, which
charges the first period; the storefront, its loops held, records the payer's
end on the stop's hint. The buyer files ``delivery_end`` at its first failed
probe through the mediation kit's dispute adapter, carrying its watchdog's
observation and the payments authority's signed snapshot of its stop, the input
its lane twin gave the mediation double, and the storefront's respondent
discovery contests the claim with its record of the deal's availability. The
hosted authority's signed record of the case is held to the lane twin's
assertion that it carries both evidence classes, the buyer's
``buyer_observation`` and the storefront's ``seller_assertion``
(``producer_assertions.assert_contested_evidence``), and the ruling the
``contested-payer-end`` adjudicator of the rule system the deal names makes of
the part its payer stopped, a delivery end and a reverse with no stop, with the
payments snapshot, to the lane twin's ruling assertion
(``producer_assertions.assert_payer_stopped_case_ruled``). No operator endpoint
is called, and no stage runs after the assertion.

Every stage requires the module's two observations, the evidence and the
adjudicator's ruling, but the record's stage the evidence alone and the
ruling's stage the ruling alone, and the module logs each outcome at its end
(``helpers/qualification.py``): a case left unruled leaves the ruling unproven,
naming the requirement, while the evidence stands, and a ruling on another
basis, or by another adjudicator, fails it; a rule system without that
adjudicator, a blocked skip at the module's ``rule_system`` fixture before
anything is bought, or a storefront holding no dispute credential leaves both
unproven. In no lane: a lane-owned payments or mediation target is a blocked
skip. Its topology requirements are ``e2e-tests/README.md``'s "Live
verification".
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from arkhai_vms_buyer import buy_cli
from arkhai_vms_buyer.evidence import evidence_store
from market_deal_lifecycle_buyer import FileEvidenceStore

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
    Stage08b2_ReleaseCreateGateAndDrain,
    Stage09a_FulfillmentConvergesToActive,
    Stage09b_SettlementReadyAndCredentials,
    Stage09c2_ArmTeardownGate,
    Stage09c_LeaseRecorded,
)
from tests.e2e.roles.helpers.in_process_buyer import InProcessBuyer, in_process_buyer
from tests.e2e.roles.helpers.live_stages import (
    CONTESTED_EVIDENCE,
    CONTESTED_RULINGS,
    PAYER_STOPPED_RULING,
    Live00_LabelledLiveEvidence,
    LiveContestedEvidence08_WatchdogStops,
    LiveContestedEvidence09_BuyerFilesItsObservation,
    LiveContestedEvidence10_StorefrontContests,
    LiveContestedEvidence11_BothClassesRecorded,
    LiveContestedEvidence12_AdjudicatorRuling,
    LiveWatchdog01_MonitoredFromAvailable,
    LiveWatchdog02_IntoTheFirstPeriod,
)
from tests.e2e.roles.helpers.live_verification import Provenance
from tests.e2e.roles.helpers.payments import payment_setting
from tests.e2e.roles.helpers.rate_watchdog_stages import RateWatchdogState
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    Recurring04_MandateApproved,
    Recurring05_DeliveryRecoveredAtTheStart,
    Recurring06_RateStartedAfterActivation,
)
from tests.e2e.roles.scenarios.vms.host_registry import (
    E2E_LIVE_CONTESTED_EVIDENCE_GPU_MODEL,
    E2E_LIVE_CONTESTED_EVIDENCE_HOST,
    E2E_LIVE_CONTESTED_EVIDENCE_POOL_ID,
    E2E_LIVE_CONTESTED_EVIDENCE_RESOURCE_ID,
)
from tests.e2e.roles.scenarios.vms.live.conftest import VmLiveRateState
from tests.e2e.roles.scenarios.vms.purchase_driver import VmLiveRateWatchdogDriver, vm_purchase_cli
from tests.e2e.roles.scenarios.vms.rate_servicing.conftest import RateRow
from tests.e2e.roles.scenarios.vms.rate_servicing.stages import (
    VmRateCapacityEventCycle,
    VmRateListingCreated,
)

#: The observations every stage of this module requires, unless it narrows them.
OBSERVATIONS = (CONTESTED_EVIDENCE, PAYER_STOPPED_RULING)

#: What the module needs of the rule system its deal names.
RULE_SYSTEM_NEED = CONTESTED_RULINGS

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


@dataclass
class VmLiveWatchedRateState(VmLiveRateState, RateWatchdogState):
    """A VM live module's state whose buyer watches its deal."""


@pytest.fixture(scope="module")
def rate_row() -> RateRow:
    """The row's own supply, its option on-demand, as its lane twin's."""
    return RateRow(host=E2E_LIVE_CONTESTED_EVIDENCE_HOST,
                   pool_id=E2E_LIVE_CONTESTED_EVIDENCE_POOL_ID,
                   resource_id=E2E_LIVE_CONTESTED_EVIDENCE_RESOURCE_ID,
                   gpu_model=E2E_LIVE_CONTESTED_EVIDENCE_GPU_MODEL)


@pytest.fixture(scope="module")
def live_provenance() -> Provenance:
    """The run's provenance with the mediation authority's revision, since
    the evidence is also that authority's."""
    return live_verification.live_provenance(mediation=True)


@pytest.fixture(scope="module")
def purchase_cli(payments_config, buyer_cli_binary, tmp_path_factory,
                 rate_row: RateRow) -> Iterator[InProcessBuyer]:
    """The run's buyer, profiled with no wallet and no waivers, buying through
    Arkhai payments alone, run in the harness's process for the module so its
    watchdog's probe and waits are the stages' to program; its probes are
    stamped with the harness's clock, the wall's."""
    payer = str(payment_setting("RATE_PAYER_ACCOUNT")) if rate_row.rate_payer else None
    cli = vm_purchase_cli(
        payments_config, buyer_cli_binary,
        tmp_path_factory.mktemp("vm_live_contested_evidence_buyer"), payer=payer,
        lane_time_file=False,
    )
    with in_process_buyer(cli, command_module=buy_cli) as buyer:
        yield buyer


@pytest.fixture(scope="module")
def purchase_driver_type() -> type[VmLiveRateWatchdogDriver]:
    """The live purchase opting into the buyer's watchdog."""
    return VmLiveRateWatchdogDriver


@pytest.fixture(scope="module")
def deal_state() -> VmLiveWatchedRateState:
    return VmLiveWatchedRateState()


@pytest.fixture(scope="module")
def buyer_evidence_store(purchase_cli: InProcessBuyer) -> FileEvidenceStore:
    """The VM buyer's own evidence store, where its watchdog keeps what it
    observed; read under the buyer's profile, which the in-process buyer sets
    for the module."""
    return evidence_store()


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


class TestLiveWatchdog01_MonitoredFromAvailable(LiveWatchdog01_MonitoredFromAvailable):
    pass


class TestLiveWatchdog02_IntoTheFirstPeriod(LiveWatchdog02_IntoTheFirstPeriod):
    pass


class TestStage09c2_ArmTeardownGate(Stage09c2_ArmTeardownGate):
    pass


class TestLiveContestedEvidence08_WatchdogStops(LiveContestedEvidence08_WatchdogStops):
    pass


class TestLiveContestedEvidence09_BuyerFilesItsObservation(
        LiveContestedEvidence09_BuyerFilesItsObservation):
    pass


class TestLiveContestedEvidence10_StorefrontContests(LiveContestedEvidence10_StorefrontContests):
    pass


class TestLiveContestedEvidence11_BothClassesRecorded(LiveContestedEvidence11_BothClassesRecorded):
    pass


class TestLiveContestedEvidence12_AdjudicatorRuling(LiveContestedEvidence12_AdjudicatorRuling):
    pass
