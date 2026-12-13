"""VM's part of the live verification modules; each module names its own row.

A module supplies ``rate_row``, the rate servicing rows' ``RateRow``: the
resource, executor, pool and GPU model its deal is sold on, which no other
scenario on the stack lists, whether its option is spot, and whether it pays
from the rate payer. The run's ``LIVE`` settings give the option's period, the
spot seller's notice and the Agreement's term
(``helpers/live_verification.py``). The purchase and its cleanup are the VM
recurring purchase's, against the run's external payments target, which a
lane's own double never is (``payments.live_payments``).

The prerequisites every live module takes first among its fixtures are the
shared live stages' (``helpers/live_stages.py``), re-exported here; this
conftest adds only VM's purchase driver, which a module whose buyer watches its
deal replaces through ``purchase_driver_type``, the delivery deadline its
option states, the verification of its site's lease-ended reports, its buyer
and its cleanup. Only the session's
fixtures (lane time, the buyer binary) and the VM lane's autouse, idempotent
host registration set up before the prerequisites.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from compute_provisioning_contracts import LeaseEndedEvent, SignedLeaseEndedReport, verify_lease_end

from e2e_harness.settings import settings
from tests.e2e.roles.buyer_cli import BuyerCli
from tests.e2e.roles.helpers.cleanup import run_cleanup
from tests.e2e.roles.helpers.live_stages import (  # noqa: F401
    LiveRateState,
    SiteReportVerifier,
    buyer_evidence,
    funded_buyer,
    funded_rate_payer,
    live_provenance,
    live_rate_terms,
    live_settings,
    mechanical_revisions,
    mediation_target,
    mock_provisioning,
    payments_config,
    short_filing_window,
)
from tests.e2e.roles.helpers.live_verification import LiveSettings
from tests.e2e.roles.helpers.payments import payment_setting
from tests.e2e.roles.helpers.recurring_purchase_stages import RateTerms, recurring_purchase_cleanup
from tests.e2e.roles.scenarios.vms.composed_listing import delivery_deadline_seconds
from tests.e2e.roles.scenarios.vms.conftest import _provisioning_authority_trust, capacity_site_id
from tests.e2e.roles.scenarios.vms.purchase_driver import VmLiveRatePurchaseDriver, vm_purchase_cli
from tests.e2e.roles.scenarios.vms.rate_servicing.conftest import RateRow


@dataclass
class VmLiveRateState(LiveRateState):
    """A VM live module's state, under VM's domain identity."""

    domain_identity: str = "vms.compute"


@pytest.fixture(scope="module")
def purchase_cli(payments_config, buyer_cli_binary, tmp_path_factory,
                 rate_row: RateRow) -> BuyerCli:
    """The run's buyer, profiled with no wallet and no waivers, buying through
    Arkhai payments alone from the row's payer."""
    payer = str(payment_setting("RATE_PAYER_ACCOUNT")) if rate_row.rate_payer else None
    return vm_purchase_cli(
        payments_config, buyer_cli_binary, tmp_path_factory.mktemp("vm_live_rate_buyer"),
        payer=payer,
    )


@pytest.fixture(scope="module")
def deal_state() -> VmLiveRateState:
    return VmLiveRateState()


@pytest.fixture(scope="module")
def purchase_driver_type() -> type[VmLiveRatePurchaseDriver]:
    """The live purchase's driver; a module whose buyer watches its deal
    names the one opting into the watchdog."""
    return VmLiveRatePurchaseDriver


@pytest.fixture(scope="module")
def live_delivery_deadline_seconds() -> int:
    """The delivery deadline the VM live purchase's option states, the run's
    declared VM allowance."""
    return delivery_deadline_seconds()


@pytest.fixture(scope="module")
def verify_site_report() -> SiteReportVerifier:
    """The verification of a lease-ended report the VM site signed, through
    the provisioning contracts' ``verify_lease_end``: its proof by the
    provisioning service's identity the run pins
    (``PROVISIONING.AUTHORITY_IDENTIFIER``), the one identity it trusts for
    the site, and its event naming the reservation given and the storefront's
    capacity site. The storefront calls the same verification on the reports
    it ingests, trusting the identities its capacity client holds for the
    site (``site_authorities``); the run's pin is the scenario's own, so a
    site signing as another identity than the run pins fails here whatever
    the storefront trusts."""
    trust = _provisioning_authority_trust()
    site_id = capacity_site_id()

    def verify(report: SignedLeaseEndedReport, reservation: str) -> LeaseEndedEvent:
        return verify_lease_end(report, capacity_reservation_id=reservation, site_id=site_id,
                                expected_sites=trust)

    return verify


@pytest.fixture(scope="module")
def deal_driver(
    payments_config, provisioning_client, provisioning_test_client, storefront_client,
    storefront_admin_client, storefront_service_client, site_capacity_admin_client,
    site_capacity, registry_client, rate_row: RateRow, live_settings: LiveSettings,
    live_rate_terms: RateTerms, purchase_driver_type: type[VmLiveRatePurchaseDriver],
) -> VmLiveRatePurchaseDriver:
    """VM's part of the row's purchase, over the row's own resource, host, pool
    and GPU model, under the run's period, notice and term, and the setup
    charge the row prices, if any, through the module's driver type. The buyer has no
    wallet, so of the run buyer's configuration it takes only the SSH public
    key its provision terms carry."""
    ssh_public_key = str(
        getattr(settings.BUYER, "SSH_PUBLIC_KEY", None)
        or "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKeyForE2E test@e2e"
    )
    return purchase_driver_type(
        provisioning_client=provisioning_client,
        provisioning_test_client=provisioning_test_client,
        storefront_client=storefront_client,
        storefront_admin_client=storefront_admin_client,
        storefront_service_client=storefront_service_client,
        site_capacity_admin_client=site_capacity_admin_client,
        site_capacity=site_capacity,
        buyer_config={"ssh_public_key": ssh_public_key},
        site_id=capacity_site_id(),
        reserved_resource_id=rate_row.resource_id,
        host=rate_row.host,
        pool_id=rate_row.pool_id,
        gpu_model=rate_row.gpu_model,
        purchase_registry=registry_client,
        seller_account=str(payment_setting("SELLER_ACCOUNT")),
        dispute_window=str(payment_setting("DISPUTE_WINDOW", "P7D")),
        payee_notice_seconds=(live_settings.payee_notice_seconds
                              if rate_row.payee_notice_seconds is not None else None),
        rate_terms=live_rate_terms,
        term_seconds=live_settings.maximum_term_seconds,
    )


@pytest.fixture(scope="module")
def purchase_cleanup(purchase_cli, deal_driver: VmLiveRatePurchaseDriver,
                     deal_state: VmLiveRateState, provisioning_test_client):
    """Resume a job the row's gates still hold, stop a ``market buy`` still
    running, end an approved deal no input began to end, by the buyer's own
    stop, then remove the gates' rules; the lane's cleanup releases the
    module's holds and its reserved resources. A deal the module stopped, or
    whose stop it is waiting for, is the payments authority's to end; the
    balance reset, a case a module filed that the dispute authority left
    open, and anything else between runs are the caller's.

    The gates are opened before their rules are removed, since a removed rule
    leaves a job it holds waiting.
    """
    yield
    rules = provisioning_test_client.vm_rules
    run_cleanup([
        ("open the row's mock gates", deal_driver.open_gates),
        *recurring_purchase_cleanup(purchase_cli, deal_driver, deal_state),
        ("remove the create mock rule", lambda: rules.delete_rule(deal_driver.create_rule_id)),
        ("remove the teardown mock rule", lambda: rules.delete_rule(deal_driver.teardown_rule_id)),
    ])
