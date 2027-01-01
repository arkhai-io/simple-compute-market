"""Bare metal's part of the live verification modules; each module names its own row.

A module supplies ``rate_row``, the bare-metal rate servicing rows' ``RateRow``:
whether its option is spot, and the setup charge it prices, if any. Its driver
seeds a pool and whole machine of its own, and a pool override stating its one
recurring option at the run's ``LIVE`` period, with the row's setup charge,
which the topology's bare-metal storefront publishes under its own rate
servicing declaration, the one the chart's payments example states
(``helm/charts/bare-metal-storefront/examples/payments-values.yaml``); a
storefront whose publication preview refuses that option as undeclared is a
blocked skip naming the requirement once the supply is declared
(``BareMetalLiveRatePurchaseDriver.require_servicing_declared``). The
purchase is the bare-metal recurring purchase's, through ``market bare-metal
buy`` and ``market bare-metal end``, against the run's external payments
target, which a lane's own double never is (``payments.live_payments``). The
storefront, its site and the registry are the ones the bare-metal fixtures'
settings name (``BARE_METAL_LANE``), whose absence fails a module naming the
setting.

The prerequisites every live module takes first among its fixtures are the
shared live stages' (``helpers/live_stages.py``), re-exported here. This
conftest adds the module's state under bare metal's domain identity
(``BareMetalLiveRateState``), the run's buyer (``purchase_cli``), its purchase
profile's fulfillment transport and registry (``purchase_fulfillment``,
``purchase_registry``, re-exported from ``purchase_fixtures.py``, which the
bare-metal purchase modules share), bare metal's live purchase driver (``deal_driver``)
and the cleanup (``purchase_cleanup``): a rate servicing row's, with the
module's machine withdrawn from publication. Only the session's fixtures set
up before the prerequisites.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from market_pool_overrides import SyncPoolOverrideClient

from tests.e2e.roles.buyer_cli import BuyerCli
from tests.e2e.roles.helpers.cleanup import run_cleanup
from tests.e2e.roles.helpers.live_stages import LiveRateState
from tests.e2e.roles.helpers.live_stages import (  # noqa: F401
    funded_buyer,
    live_provenance,
    live_rate_terms,
    live_settings,
    mock_provisioning,
    payments_config,
)
from tests.e2e.roles.helpers.live_verification import LiveSettings
from tests.e2e.roles.helpers.payments import payment_setting
from tests.e2e.roles.helpers.recurring_purchase_stages import RateTerms
from tests.e2e.roles.scenarios.bare_metal.conftest import _pinned, lane_setting
from tests.e2e.roles.scenarios.bare_metal.purchase_driver import (
    BareMetalLiveRatePurchaseDriver,
    bare_metal_purchase_cli,
)
from tests.e2e.roles.scenarios.bare_metal.purchase_fixtures import (
    buyer_ssh_config,
    purchase_cleanup_steps,
)
from tests.e2e.roles.scenarios.bare_metal.purchase_fixtures import (  # noqa: F401
    purchase_fulfillment,
    purchase_registry,
)
from tests.e2e.roles.scenarios.bare_metal.rate_servicing.conftest import RateRow


@dataclass
class BareMetalLiveRateState(LiveRateState):
    """A bare-metal live module's state, under bare metal's domain identity."""

    domain_identity: str = "bare_metal.v1"


@pytest.fixture(scope="module")
def purchase_cli(payments_config, buyer_cli_binary, tmp_path_factory,
                 rate_row: RateRow) -> BuyerCli:
    """The run's buyer, a profiled Ed25519 buyer with no wallet and a default
    buyer's terms, buying through Arkhai payments alone from the row's
    payer."""
    payer = str(payment_setting("RATE_PAYER_ACCOUNT")) if rate_row.rate_payer else None
    return bare_metal_purchase_cli(
        payments_config, buyer_cli_binary, tmp_path_factory.mktemp("bare_metal_live_rate_buyer"),
        payer=payer,
    )


@pytest.fixture(scope="module")
def deal_state() -> BareMetalLiveRateState:
    return BareMetalLiveRateState()


@pytest.fixture(scope="module")
def deal_driver(
    payments_config, purchase_cli, purchase_fulfillment, purchase_registry,
    bare_metal_site_operator, bare_metal_site_capacity, provisioning_client,
    provisioning_test_client, storefront_admin_client, site_capacity, rate_row: RateRow,
    live_settings: LiveSettings, live_rate_terms: RateTerms,
) -> BareMetalLiveRatePurchaseDriver:
    """Bare metal's part of the row's purchase, over a machine and pool of its
    own, under the run's period, notice and term, and the setup charge the row
    prices, if any."""
    return BareMetalLiveRatePurchaseDriver(
        site_operator=bare_metal_site_operator,
        site_capacity_admin=bare_metal_site_capacity,
        provisioning_client=provisioning_client,
        provisioning_test_client=provisioning_test_client,
        storefront_admin_client=storefront_admin_client,
        fulfillment=purchase_fulfillment,
        site_capacity=site_capacity,
        buyer_config=buyer_ssh_config(),
        site_id=lane_setting("site_id"),
        purchase_registry=purchase_registry,
        pool_overrides=SyncPoolOverrideClient(storefront_admin_client),
        storefront_pins=_pinned("storefront"),
        config_path=str(purchase_cli.config_path),
        seller_account=str(payment_setting("SELLER_ACCOUNT")),
        dispute_window=str(payment_setting("DISPUTE_WINDOW", "P7D")),
        payee_notice_seconds=(live_settings.payee_notice_seconds
                              if rate_row.payee_notice_seconds is not None else None),
        rate_terms=live_rate_terms,
        term_seconds=live_settings.maximum_term_seconds,
    )


@pytest.fixture(scope="module")
def purchase_cleanup(purchase_cli, deal_driver: BareMetalLiveRatePurchaseDriver,
                     deal_state: BareMetalLiveRateState, provisioning_test_client):
    """Whatever the module's stages left, as a rate servicing row's cleanup
    undoes it (``purchase_fixtures.purchase_cleanup_steps``), the machine the
    module declared withdrawn from publication besides.

    The cleanup opens the deal's gates still closed, ends an approved deal
    no input began to end by the buyer's own stop, removes the gates' rules,
    drains the jobs already dispatched, disables the machine's host and
    removes the pool override; it tears no deal down itself. The site
    dispatches a deal's access reclaim only on a fulfillment convergence
    cycle, which the module holds, so neither twin's reclaim has been
    dispatched by then and the drain does not wait for it: for the buyer's
    stop, whose end hint has already carried the end to the site, the
    reclaim waits for that cycle; for the preemption, the storefront carries
    the end to the site only once its loops run again. Each reclaim runs,
    ungated, once the module's holds are released, and nothing in the run
    observes it. The balance reset and the pool, host and machine the module
    declared at the site are the caller's.
    """
    yield
    run_cleanup(purchase_cleanup_steps(purchase_cli, deal_driver, deal_state,
                                       provisioning_test_client, withdraw_machine=True))
