"""Bare metal's part of a buyer purchase: what the purchase stages ask of it.

The stages in ``helpers/buyer_purchase_stages.py`` hold the purchase's control
flow and every assertion that is not bare metal's. ``BareMetalPurchaseParts``
is what every bare-metal purchase adds to its canonical deal's driver, mock or
real: the listing as the buyer's purchase profile reads it and the payments
option it states; ``market bare-metal buy`` and ``market bare-metal end``
with the buyer's configuration; the deal's fulfillment as the seller reports it
to the buyer; and the lease view, which finds the purchase's hold by its
negotiation. ``BareMetalPurchaseDriver`` is the lane's, over
``BareMetalComputeDealDriver``: a storefront pool override offering the lane's
whole host in ``arkhai.payments.v1`` alone. ``BareMetalRecurringPurchaseDriver``
is the lane's recurring purchase, whose pool override's one settlement is a
recurring option, on-demand or spot, with a setup charge where its terms price
one, ``BareMetalLiveRatePurchaseDriver`` that purchase under a live run's own
terms, withdrawing the machine it declared from publication at its cleanup,
and ``BareMetalRateWatchdogDriver`` that purchase opting into the buyer's
watchdog.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from bare_metal_storefront_client import BareMetalStorefrontClient
from compute_provisioning_client import RefusalError
from core_buyer.profile_service import BuyerProfileService
from core_buyer.run_log import read_run_identity
from market_core.schemas import SettlementOption, compute_rate_total
from market_deal_lifecycle_contracts.models import LifecycleRead
from market_identity import IdentityScheme, ProfileRepository, TrustedIdentitySet, create_signer
from registry_client import RegistryClient, publisher_trust
from registry_client.generated.models import Listing

from tests.e2e.roles.buyer_cli import BuyerCli, _toml_quote, create_profiled_buyer_cli
from tests.e2e.roles.helpers.compute_deal import dry_run_storefront
from tests.e2e.roles.helpers.compute_deal_stages import DURATION_HOURS
from tests.e2e.roles.helpers.mediation import (
    buyer_dispute_credential_toml,
    buyer_mediation_environment,
    mediation_if_configured,
)
from tests.e2e.roles.helpers.payments import (
    buyer_payments_environment,
    dispute_window_seconds,
    payment_config_toml,
    payment_setting,
)
from tests.e2e.roles.helpers.rate_watchdog_stages import WATCHDOG_OPT_IN
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    LANE_RATE_TERMS,
    RateTerms,
    check_recurring_option,
    recurring_settlement,
)
from tests.e2e.roles.scenarios.bare_metal.conftest import _pinned, lane_setting
from tests.e2e.roles.scenarios.bare_metal.compute_deal_driver import (
    BARE_METAL,
    MACHINE_ADDRESS,
    BareMetalComputeDealDriver,
    BareMetalDealLease,
)
from tests.helpers.registry import checked_registry_client
from tests.helpers.storefront import checked_bare_metal_storefront_client, lifecycle_read

#: The listed price of an hour of the whole host, in USD/6 base units.
HOURLY_GROSS = 1_000_000
#: The delivery latency the seller allows for, which the dispute coverage
#: (``dispute_window_seconds``) covers.
DELIVERY_DEADLINE_SECONDS = 300
#: How long the buyer waits for its payment's receipt before giving up.
PAYMENT_TIMEOUT_SECONDS = 300
#: What a live module's option needs of the topology's bare-metal storefront,
#: as ``e2e-tests/README.md``'s "Live verification" states it.
LIVE_SERVICING_REQUIREMENT = (
    "the topology's bare-metal storefront declares rate servicing as the bare-metal "
    "chart's payments example does, for charged and returned with setup: true "
    "(e2e-tests/README.md, \"Live verification\")"
)
#: The publication diagnostic a storefront reports for a recurring option
#: whose treatments or setup charge its rate servicing declaration omits.
RATE_SERVICING_UNDECLARED = "rate_servicing_undeclared"


def bare_metal_purchase_cli(payments_config: Any, binary: Any, base: Path, *,
                            payer: str | None = None, lane_time_file: bool = True) -> BuyerCli:
    """A profiled Ed25519 buyer with no wallet (``PAYMENTS``'s buyer), under
    ``base``, buying through Arkhai payments from ``payer``, the run's buyer
    account unless named, with its dispute credential for the run's mediation
    target when the run names one, which its teardown files with. Each profile
    keeps its own run logs, so a purchase's compensation finds that purchase
    alone. A buyer run in the harness's process names no lane time file
    (``create_profiled_buyer_cli``)."""
    mediation = mediation_if_configured()
    payer = payer or str(payment_setting("BUYER_ACCOUNT"))
    url = lane_setting("registry_url")
    scheme = lane_setting("registry_scheme")
    identifier = lane_setting("registry_identifier")
    authority = lane_setting("registry_authority_id")
    sections = (
        "[bare_metal]",
        f"registry_url = {_toml_quote(url)}",
        f"registry_authority = {_toml_quote(authority)}",
        "registry_principals = [{ scheme = " + _toml_quote(scheme)
        + ", identifier = " + _toml_quote(identifier) + " }]",
        f"payer_account = {_toml_quote(payer)}",
        "",
        *payment_config_toml(payments_config, table="bare_metal.arkhai_payments"),
        "",
        *buyer_dispute_credential_toml(mediation),
    )
    return create_profiled_buyer_cli(
        binary=binary,
        base=base,
        domain_identity="bare_metal.v1",
        marketplace_scheme=IdentityScheme.ED25519,
        marketplace_credential=str(payment_setting("BUYER_MARKETPLACE_CREDENTIAL")),
        registries=(url,),
        registry_authorities={url: {"authority": authority,
                                   "identities": [{"scheme": scheme, "identifier": identifier}]}},
        credential_environment={
            **buyer_payments_environment(payments_config, payer),
            **buyer_mediation_environment(mediation),
        },
        toml_sections=sections,
        lane_time_file=lane_time_file,
    )


def purchase_signer(cli: BuyerCli, run_id: str | None = None) -> Any:
    """The purchase profile's signer, or, for ``run_id``, the one its run
    recorded."""
    service = BuyerProfileService(
        repository=ProfileRepository(cli.data_dir / "arkhai/buyer/profiles.json"),
        environ=cli.credential_env,
        run_logs_directory=cli.run_dir,
    )
    if run_id is None:
        return service.resolve_fresh_signer()[1]
    recorded = read_run_identity(run_id, directory=cli.run_dir)
    return service.resolve_recovery_signer(
        profile_id=recorded.profile_id, principal=recorded.principal,
    )[1]


def purchase_storefront_client(cli: BuyerCli) -> BareMetalStorefrontClient:
    """The storefront's client, signed as the purchase profile rather than the lane buyer."""
    return checked_bare_metal_storefront_client(
        lane_setting("storefront_url"), signer=purchase_signer(cli), role="buyer",
        trusted=_pinned("storefront"),
    )


def purchase_registry_client(cli: BuyerCli) -> RegistryClient:
    """The registry, signed as the purchase profile rather than the lane buyer."""
    return checked_registry_client(
        lane_setting("registry_url"), signer=purchase_signer(cli), role="buyer",
        trusted=_pinned("registry"),
    )


def seller_refund(negotiation_id: str) -> Any:
    """Refund the purchase as the storefront's pinned seller; a repeat returns
    the same result."""
    seller = create_signer(
        lane_setting("storefront_scheme"), str(payment_setting("SELLER_MARKETPLACE_CREDENTIAL")),
    )
    assert seller.identity in _pinned("storefront").identities
    with checked_bare_metal_storefront_client(
        lane_setting("storefront_url"), signer=seller, role="seller",
        trusted=_pinned("storefront"),
    ) as storefront:
        return storefront.refund_settlement_sync(negotiation_id)


class BareMetalPurchaseParts:
    """The ``PurchaseDriver`` parts every bare-metal purchase supplies the same way.

    Mixed into a bare-metal canonical deal's driver, whose ``storefront_client`` is
    the storefront's client, signed as the purchase profile; the driver supplies
    ``purchase_registry``, ``storefront_pins``, ``config_path`` and
    ``buyer_config``.
    """

    buy_command = "market bare-metal buy (arkhai.payments.v1)"
    teardown_command = "market bare-metal end"
    buy_timeout_seconds = PAYMENT_TIMEOUT_SECONDS + 30.0
    # After its approval, ``market bare-metal buy`` records its end only once
    # the seller has accepted its commit; a failed commit ends it unrecorded.
    committed_event = "run_ended"

    def discover(self, listing_id: str) -> Listing:
        return self.purchase_registry.get_listing_sync(listing_id).listing

    def check_payments_listing(self, listing: Listing, option: SettlementOption) -> None:
        """What any backed whole-host listing and its payments option state: a
        backed machine the pinned storefront publishes, priced by the hour in
        USD/6. The terms themselves are the seller's."""
        resource = listing.additional_properties["listing_resource"]
        assert resource["capacity_backing"] == "backed", listing
        assert publisher_trust(listing) == self.storefront_pins, listing
        assert option.price_asset == "USD/6", option
        assert option.price_rates[0].per == "hour", option

    def buy_arguments(self, listing_id: str, option_id: str) -> list[str]:
        return [
            "bare-metal", "buy", listing_id,
            "--option-id", option_id,
            "--ssh-public-key", self.buyer_config["ssh_public_key"],
            "--duration-seconds", str(DURATION_HOURS * 3600),
            "--payment-timeout-seconds", str(PAYMENT_TIMEOUT_SECONDS),
            "--config", self.config_path,
        ]

    def teardown_arguments(self, run_id: str) -> list[str]:
        return ["bare-metal", "end", "--run-id", run_id, "--config", self.config_path]

    def purchase_fulfillment(self, negotiation_id: str) -> dict[str, Any]:
        # The command ended after the seller accepted its commit, which
        # dispatches the fulfillment.
        return self.storefront_client.get_fulfillment_status_sync(negotiation_id).to_dict()

    def check_run_ended(self, ended: dict[str, Any], deal_state: Any) -> None:
        """The run ended agreed, naming the transaction and the fulfillment its
        commit began."""
        assert ended["status"] == "agreed", ended
        assert ended["transaction_id"] == deal_state.settlement_id, ended
        assert ended["fulfillment"]["settlement_ref"] == deal_state.settlement_id, ended
        assert ended["fulfillment"]["negotiation_id"] == deal_state.negotiation_id, ended

    def lease_view(self, deal_state: Any) -> BareMetalDealLease:
        # A payments fulfillment's hold names the deal's negotiation.
        return BareMetalDealLease(
            self.provisioning_client,
            self.site_capacity,
            negotiation_id=deal_state.negotiation_id,
        )


@dataclass(kw_only=True)
class BareMetalPurchaseDriver(BareMetalPurchaseParts, BareMetalComputeDealDriver):
    """Bare metal's ``PurchaseDriver`` and ``MockGates``, for the lane's
    whole-host purchase through ``market bare-metal buy``."""

    #: The registry, signed as the buyer's purchase profile.
    purchase_registry: RegistryClient
    #: The storefront principal every listing and response is pinned to.
    storefront_pins: TrustedIdentitySet
    #: The purchase profile's buyer configuration file.
    config_path: str
    seller_account: str
    #: The payments option's dispute window, as the lane's seller states it.
    dispute_window: str

    @property
    def declared_host_id(self) -> str:
        # The one host this purchase registered enabled for its machine.
        return self.host_id

    def seed_supply(self) -> None:
        """The canonical deal's supply, offered in ``arkhai.payments.v1`` alone."""
        super().seed_supply()
        self.storefront_admin_client.put_pool_override_sync({
            "site_id": self.site_id, "pool_id": self.pool_id,
            "offering_mode": BARE_METAL,
            "settlements": [self.pool_settlement()],
        })

    def pool_settlement(self) -> dict[str, Any]:
        """The pool override's one settlement: an hour of the whole host at
        USD 1.00, under the seller's dispute window."""
        return {
            "mechanism": "arkhai.payments.v1", "asset": "USD/6",
            "rate": "1.00", "per": "hour",
            "mechanism_input": {
                "payee_account": self.seller_account,
                "asset": "USD/6", "window": self.dispute_window,
                "dispute_window_seconds": dispute_window_seconds(
                    delivery_deadline_seconds=DELIVERY_DEADLINE_SECONDS,
                ),
                "case_hold_max_seconds": None,
                "delivery_deadline_seconds": DELIVERY_DEADLINE_SECONDS,
            },
        }

    def remove_pool_override(self) -> None:
        self.storefront_admin_client.delete_pool_override_sync(self.site_id, self.pool_id, BARE_METAL)

    def open_gates(self) -> None:
        """Resume this deal's gates that still hold, so no job stays parked."""
        rules = self.provisioning_test_client.bare_metal_rules
        ours = {self.create_rule_id, self.teardown_rule_id}
        for rule in rules.list_rules():
            if rule.rule_id in ours and rule.paused:
                rules.resume_rule(rule.rule_id)

    def check_purchase_option(self, listing: Listing, option: SettlementOption) -> None:
        """The listing and option, with the terms the lane's pool override
        states: an hour at ``HOURLY_GROSS``, with the seller's dispute window
        and the run's dispute coverage."""
        # The pool override offers the payments option alone.
        assert len(listing.additional_properties["settlement_options"]) == 1, listing
        self.check_payments_listing(listing, option)
        assert option.settlement_params["window"] == self.dispute_window, option
        adjudication = option.lifecycle["adjudication"]
        assert adjudication["dispute_window_seconds"] == dispute_window_seconds(
            delivery_deadline_seconds=DELIVERY_DEADLINE_SECONDS,
        ), option
        assert adjudication["case_hold_max_seconds"] is None, option
        assert option.lifecycle["delivery_deadline_seconds"] == DELIVERY_DEADLINE_SECONDS
        assert compute_rate_total(option.price_rates[0], 3600) == HOURLY_GROSS, option

    def assert_delivery(self, deal_state: Any) -> None:
        """The canonical deal's delivery, its receipt naming the purchase's
        fulfillment and host, and the whole machine held."""
        super().assert_delivery(deal_state)
        receipt = self.storefront_client.get_fulfillment_result_sync(deal_state.negotiation_id).to_dict()["receipt"]
        assert receipt["access_ref"]["fulfillment_id"] == deal_state.fulfillment_id, receipt
        assert receipt["host_id"] == self.host_id, receipt
        assert self.storefront_client.get_fulfillment_access_sync(deal_state.negotiation_id).host == MACHINE_ADDRESS
        assert self.available_units() == 0

    def available_units(self) -> int:
        """The whole machine's units the site reports available."""
        row = next(row for row in self.site_capacity.snapshot()
                   if row["resource_id"] == self.reserved_resource_id)
        return int(row["available"]["units"])


@dataclass(kw_only=True)
class BareMetalRecurringPurchaseDriver(BareMetalPurchaseDriver):
    """Bare metal's ``RecurringPurchaseDriver``, for the lane's purchase of a
    recurring on-demand option on a whole host through ``market bare-metal
    buy``."""

    #: The storefront loop whose servicing cycle reads its committed deals'
    #: payments and carries out their recorded ends at the site.
    servicing_loop = "deal-servicing"
    #: The seller's notice a spot option states; none for on-demand.
    payee_notice_seconds: int | None = None
    #: The option's per-period terms, the lanes', and the setup charge they
    #: price, if any.
    rate_terms: RateTerms = LANE_RATE_TERMS

    def pool_settlement(self) -> dict[str, Any]:
        """The pool override's one settlement: a recurring option, on-demand or
        spot, on the whole host, pricing the setup charge its terms price."""
        return recurring_settlement(
            seller_account=self.seller_account,
            delivery_deadline_seconds=DELIVERY_DEADLINE_SECONDS,
            payee_notice_seconds=self.payee_notice_seconds,
            terms=self.rate_terms,
        )

    def check_purchase_option(self, listing: Listing, option: SettlementOption) -> None:
        # The pool override offers the recurring payments option alone.
        assert len(listing.additional_properties["settlement_options"]) == 1, listing
        self.check_payments_listing(listing, option)
        check_recurring_option(option, delivery_deadline_seconds=DELIVERY_DEADLINE_SECONDS,
                               payee_notice_seconds=self.payee_notice_seconds,
                               terms=self.rate_terms)

    def read_arguments(self, run_id: str) -> list[str]:
        return ["bare-metal", "delivery", "--run-id", run_id, "--config", self.config_path]

    def lifecycle_read(self, negotiation_id: str) -> LifecycleRead:
        return lifecycle_read(self.storefront_client, negotiation_id)


@dataclass(kw_only=True)
class BareMetalLiveRatePurchaseDriver(BareMetalRecurringPurchaseDriver):
    """Bare metal's ``RecurringPurchaseDriver`` for a live verification
    scenario: the lane's recurring purchase under the run's own per-period
    terms, its ``market bare-metal buy`` asking for the run's term rather
    than the lanes' hour, against a topology's storefront whose servicing
    declaration it checks once its supply is seeded."""

    #: The Agreement's duration the buyer asks for, in whole seconds.
    term_seconds: int

    def buy_arguments(self, listing_id: str, option_id: str) -> list[str]:
        arguments = super().buy_arguments(listing_id, option_id)
        at = arguments.index("--duration-seconds")
        arguments[at + 1] = str(self.term_seconds)
        return arguments

    def seed_supply(self) -> None:
        """The lane's supply under the run's terms, then the storefront's
        servicing declaration checked against the module's option
        (``require_servicing_declared``) before anything is bought."""
        super().seed_supply()
        self.require_servicing_declared()

    def require_servicing_declared(self) -> None:
        """A storefront whose rate servicing declaration omits a treatment or
        the setup charge the module's option names refuses to publish it, and
        reports the refusal under the module's machine in a publication
        preview, which applies nothing. That is the topology's unmet
        requirement, a blocked skip naming it, so the observation is left
        unproven rather than failed at the publication stage."""
        preview = dry_run_storefront(self.storefront_admin_client, "publication")
        refusals = [
            str(item.get("detail", "")) for item in preview.get("actions", [])
            if item.get("reason") == RATE_SERVICING_UNDECLARED
            and item.get("source", {}).get("physical_resource_id") == self.reserved_resource_id
        ]
        if refusals:
            pytest.skip(f"blocked: {LIVE_SERVICING_REQUIREMENT}; its publication preview "
                        f"refuses the module's option: {'; '.join(refusals)}")

    def withdraw_machine(self) -> None:
        """Disable the host of the machine this run declared, so the site
        projects the machine not enabled and the topology's storefront does
        not list it again once the deal is torn down. The site still runs a
        teardown on a disabled host, refusing only a new delivery. A host the
        run never registered leaves nothing to withdraw."""
        try:
            self.provisioning_client.disable_host_sync(self.host_id)
        except RefusalError as error:
            if error.status != 404:
                raise


#: How often the watched purchase's ``buy`` reads its deal while it waits for it.
WATCH_POLL_SECONDS = 5


def _ssh_endpoint(access: Mapping[str, Any]) -> tuple[str, int]:
    return str(access["host"]), int(access["port"])


@dataclass(kw_only=True)
class BareMetalRateWatchdogDriver(BareMetalRecurringPurchaseDriver):
    """Bare metal's ``RateWatchdogDriver``: the lane's recurring purchase, its
    ``market bare-metal buy`` opting into the watchdog, whose probe bare metal
    builds from the access its caller read from the storefront."""

    def _watch_arguments(self) -> list[str]:
        return ["--delivery-timeout-seconds", str(DELIVERY_DEADLINE_SECONDS),
                "--poll-interval", str(WATCH_POLL_SECONDS)]

    def buy_arguments(self, listing_id: str, option_id: str) -> list[str]:
        return [*super().buy_arguments(listing_id, option_id), *WATCHDOG_OPT_IN,
                *self._watch_arguments()]

    def resume_arguments(self, run_id: str) -> list[str]:
        return ["bare-metal", "buy", "--from", run_id, "--config", self.config_path,
                *self._watch_arguments()]

    def disclosed_endpoint(self, negotiation_id: str) -> tuple[str, int]:
        # The purchase profile's own read of the deal's live access.
        return _ssh_endpoint(self.storefront_client.get_fulfillment_access_sync(negotiation_id).to_dict())

    def probed_endpoint(self, built_for: Any) -> tuple[str, int]:
        return _ssh_endpoint(built_for)
