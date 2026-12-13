"""Fixtures every bare-metal rate servicing row takes; each module names its own row.

A row module supplies ``rate_row``: the seller's notice its option states, the
setup charge it prices, if any, whether it pays from the lane's second payer,
and the unconfirmed-funding bound its pool states, if any. Each row's driver
seeds a pool and machine of its own.
The purchase, its driver and its cleanup are the bare-metal recurring purchase's
(``test_bare_metal_recurring_purchase.py``) over that row; the purchase
profile's fixtures and cleanup steps are the ones the bare-metal live modules
also take (``purchase_fixtures.py``).
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from market_arkhai_payments import ArkhaiPaymentsConfig
from market_pool_overrides import SyncPoolOverrideClient

from tests.e2e.roles.buyer_cli import BuyerCli
from tests.e2e.roles.helpers.cleanup import run_cleanup
from tests.e2e.roles.helpers.mediation import MediationTarget, configured_mediation
from tests.e2e.roles.helpers.payments import configured_payments, payment_setting
from tests.e2e.roles.helpers.rate_servicing_stages import RateServicingState
from tests.e2e.roles.helpers.recurring_purchase_stages import PERIOD_SECONDS, RateTerms
from tests.e2e.roles.scenarios.bare_metal.conftest import _pinned, lane_setting
from tests.e2e.roles.scenarios.bare_metal.purchase_driver import (
    BareMetalRecurringPurchaseDriver,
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


@dataclass(frozen=True)
class RateRow:
    """What one bare-metal rate servicing row's option states and pays from."""

    #: The seller's notice the row's option states: a spot option's; none for
    #: on-demand.
    payee_notice_seconds: int | None = None
    #: The setup charge the row's option prices, which only the lane's setup
    #: baseline lists; none for every other row.
    setup_amount: int | None = None
    #: The row pays from the lane's second payer, which it funds itself.
    rate_payer: bool = False
    #: The ``unconfirmed_funding_seconds`` tag the row's pool states, a whole
    #: number of seconds or ``none``, written before the row's deal is
    #: registered; the pool states nothing when unset.
    unconfirmed_funding: int | str | None = None


@dataclass
class BareMetalRateServicingState(RateServicingState):
    """A bare-metal rate servicing row's state, under bare metal's domain identity."""

    domain_identity: str = "bare_metal.v1"


@pytest.fixture(scope="module")
def payments_config() -> ArkhaiPaymentsConfig:
    lane_setting("registry_url")
    lane_setting("storefront_url")
    config = configured_payments()
    assert config.livemode is False
    assert payment_setting("SELLER_ACCOUNT"), "PAYMENTS.SELLER_ACCOUNT is required for the pool override"
    return config


@pytest.fixture(scope="module")
def mediation_target() -> MediationTarget:
    """The lane's mediation target, which a seller's filing is read from: a
    blocked skip when none is configured, a failure when the lane's own is not
    ready."""
    return configured_mediation()


@pytest.fixture(scope="module")
def purchase_cli(payments_config, buyer_cli_binary, tmp_path_factory,
                 rate_row: RateRow) -> BuyerCli:
    payer = str(payment_setting("RATE_PAYER_ACCOUNT")) if rate_row.rate_payer else None
    return bare_metal_purchase_cli(
        payments_config, buyer_cli_binary, tmp_path_factory.mktemp("bare_metal_rate_buyer"),
        payer=payer,
    )


@pytest.fixture(scope="module")
def deal_state() -> BareMetalRateServicingState:
    return BareMetalRateServicingState()


@pytest.fixture(scope="module")
def deal_driver(
    payments_config, purchase_cli, purchase_fulfillment, purchase_registry,
    bare_metal_site_operator, bare_metal_site_capacity, provisioning_client,
    provisioning_test_client, storefront_admin_client, site_capacity, rate_row: RateRow,
) -> BareMetalRecurringPurchaseDriver:
    return BareMetalRecurringPurchaseDriver(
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
        payee_notice_seconds=rate_row.payee_notice_seconds,
        rate_terms=RateTerms(PERIOD_SECONDS, setup_amount=rate_row.setup_amount),
        unconfirmed_funding=rate_row.unconfirmed_funding,
    )


@pytest.fixture(scope="module")
def purchase_cleanup(purchase_cli, deal_driver: BareMetalRecurringPurchaseDriver,
                     deal_state: BareMetalRateServicingState, provisioning_test_client):
    """Whatever the row's stages left, undone after them
    (``purchase_fixtures.purchase_cleanup_steps``)."""
    yield
    run_cleanup(purchase_cleanup_steps(purchase_cli, deal_driver, deal_state,
                                       provisioning_test_client))
