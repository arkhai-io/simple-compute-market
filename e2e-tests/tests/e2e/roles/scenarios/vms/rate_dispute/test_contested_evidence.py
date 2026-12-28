"""A contested case carrying both parties' evidence on a running VM rate deal, on the mock VM lane.

The lane's buyer buys a recurring on-demand option through ``market buy
--watchdog``, run in the harness's process with its probe and every wait it
makes programmed by the harness (``helpers/in_process_buyer.py``), and the deal
is delivered at the Agreement's start; the buyer's watchdog probes the deal's
access from available and into the first period
(``helpers/rate_watchdog_stages.py``). Then the access stops answering: the
watchdog's probes fail twice, a minute apart, and it keeps its observation and
stops the part at the payments double, which charges the first period; the
storefront, its loops held, records the payer's end on the stop's hint. The
buyer files ``delivery_end`` at its first failed probe through the mediation
kit's dispute adapter, carrying its watchdog's observation and the payments
double's signed snapshot of its stop, and the storefront's respondent
discovery, its record holding the deal available since the start, contests the
claim with that record. The case's record holds both evidence classes, the
buyer's ``buyer_observation`` and the storefront's ``seller_assertion``. The
``contested-payer-end`` adjudicator's ruling, programmed, goes to the buyer, a
delivery end at the first failed probe and a reverse of the period the stop
charged; the storefront records the ruled end with no filing, the deal is torn
down, the payer gets everything back, and the seller's list shows the deal
ended. The stages are the recurring purchase's through the rate part's start,
the watchdog's first two, then ``rate_dispute_stages.py``'s. Blocked off
injected lane time or the lane's own doubles. Lane-double evidence; mock
delivery is never evidence of a real guest.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from arkhai_vms_buyer import buy_cli
from arkhai_vms_buyer.evidence import evidence_store
from market_deal_lifecycle_buyer import FileEvidenceStore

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
    Stage11a2_ReleaseTeardownGateAndDrain,
    Stage11b_TeardownCompletion,
)
from tests.e2e.roles.helpers.in_process_buyer import InProcessBuyer, in_process_buyer
from tests.e2e.roles.helpers.rate_dispute_stages import (
    ContestedEvidence08_WatchdogStops,
    ContestedEvidence09_BuyerFilesItsObservation,
    ContestedEvidence10_StorefrontContests,
    ContestedEvidence11_BothClassesRecorded,
    ContestedEvidence12_AdjudicatorRules,
    ContestedEvidence13_StorefrontRecordsTheRuling,
    RateDispute12_PayerReturned,
    RateDispute13_DealEnded,
)
from tests.e2e.roles.helpers.rate_watchdog_stages import (
    RateWatchdogState,
    Watchdog01_MonitoredFromAvailable,
    Watchdog02_IntoTheFirstPeriod,
    require_watchdog_lane,
)
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    Recurring04_MandateApproved,
    Recurring05_DeliveryRecoveredAtTheStart,
    Recurring06_RateStartedAfterActivation,
)
from tests.e2e.roles.scenarios.vms.host_registry import (
    E2E_RATE_CONTESTED_EVIDENCE_GPU_MODEL,
    E2E_RATE_CONTESTED_EVIDENCE_HOST,
    E2E_RATE_CONTESTED_EVIDENCE_POOL_ID,
    E2E_RATE_CONTESTED_EVIDENCE_RESOURCE_ID,
)
from tests.e2e.roles.scenarios.vms.purchase_driver import VmRateWatchdogDriver, vm_purchase_cli
from tests.e2e.roles.scenarios.vms.rate_dispute.conftest import VmRateDisputeState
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


@dataclass
class VmWatchedRateDisputeState(VmRateDisputeState, RateWatchdogState):
    """A VM rate-dispute row's state whose buyer watches its deal."""


@pytest.fixture(scope="module")
def rate_row() -> RateRow:
    return RateRow(host=E2E_RATE_CONTESTED_EVIDENCE_HOST,
                   pool_id=E2E_RATE_CONTESTED_EVIDENCE_POOL_ID,
                   resource_id=E2E_RATE_CONTESTED_EVIDENCE_RESOURCE_ID,
                   gpu_model=E2E_RATE_CONTESTED_EVIDENCE_GPU_MODEL)


@pytest.fixture(scope="module")
def purchase_cli(payments_config, buyer_cli_binary, tmp_path_factory,
                 lane_time) -> Iterator[InProcessBuyer]:
    """The lane's buyer, profiled with no wallet and no waivers, buying through
    Arkhai payments alone, run in the harness's process for the module so its
    watchdog's probe and waits are the stages' to program."""
    require_watchdog_lane(lane_time)
    cli = vm_purchase_cli(
        payments_config, buyer_cli_binary,
        tmp_path_factory.mktemp("vm_rate_contested_evidence_buyer"), lane_time_file=False,
    )
    with in_process_buyer(cli, command_module=buy_cli) as buyer:
        yield buyer


@pytest.fixture(scope="module")
def purchase_driver_type() -> type[VmRateWatchdogDriver]:
    """The purchase opting into the buyer's watchdog."""
    return VmRateWatchdogDriver


@pytest.fixture(scope="module")
def deal_state() -> VmWatchedRateDisputeState:
    return VmWatchedRateDisputeState()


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


class TestWatchdog01_MonitoredFromAvailable(Watchdog01_MonitoredFromAvailable):
    pass


class TestWatchdog02_IntoTheFirstPeriod(Watchdog02_IntoTheFirstPeriod):
    pass


class TestStage09c2_ArmTeardownGate(Stage09c2_ArmTeardownGate):
    pass


class TestContestedEvidence08_WatchdogStops(ContestedEvidence08_WatchdogStops):
    pass


class TestContestedEvidence09_BuyerFilesItsObservation(ContestedEvidence09_BuyerFilesItsObservation):
    pass


class TestContestedEvidence10_StorefrontContests(ContestedEvidence10_StorefrontContests):
    pass


class TestContestedEvidence11_BothClassesRecorded(ContestedEvidence11_BothClassesRecorded):
    pass


class TestContestedEvidence12_AdjudicatorRules(ContestedEvidence12_AdjudicatorRules):
    pass


class TestContestedEvidence13_StorefrontRecordsTheRuling(ContestedEvidence13_StorefrontRecordsTheRuling):
    pass


class TestStage11a2_ReleaseTeardownGateAndDrain(Stage11a2_ReleaseTeardownGateAndDrain):
    pass


class TestStage11b_TeardownCompletion(Stage11b_TeardownCompletion):
    pass


class TestRateDispute12_PayerReturned(RateDispute12_PayerReturned):
    pass


class TestRateDispute13_DealEnded(RateDispute13_DealEnded):
    pass
