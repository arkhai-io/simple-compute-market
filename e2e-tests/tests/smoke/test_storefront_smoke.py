"""Smoke tests for a deployed seller storefront.

Buyers host no storefront — they are a pure HTTP client surfaced via the
`market` CLI / arkhai_vms_buyer library — so what the helm smoke pod
confirms is "the seller storefront is reachable and on-chain registered".

Tagged ``@pytest.mark.storefront`` so the helm test pod's
``pytest -m storefront`` selector picks them up.
"""

from __future__ import annotations

import logging

import pytest

from market_identity import TrustedIdentitySet, create_signer
from vm_storefront_client.generated.models import SystemStatus

from tests.helpers.storefront import checked_storefront_client

log = logging.getLogger(__name__)


@pytest.fixture(scope="module")
def seller_api_url(seller_settings) -> str:
    url = seller_settings.get("api_url", "")
    if not url:
        pytest.fail(
            "seller.api_url is not configured.\n"
            "Set it via ARKHAI_SELLER__API_URL, config.yml, or --seller-api-url."
        )
    return url.rstrip("/")


@pytest.fixture(scope="module")
def status(seller_api_url: str, seller_settings: dict) -> SystemStatus:
    """The storefront's status, read as its administrator, who is a separate principal
    from the seller."""
    credential = seller_settings.get("admin_credential", "")
    if not credential:
        pytest.skip(
            "seller.admin_credential not configured — /api/v1/system/status is "
            "an administrator operation."
        )
    publisher = create_signer("eip191", seller_settings["private_key"]).identity
    with checked_storefront_client(
        seller_api_url,
        signer=create_signer(
            str(seller_settings.get("admin_scheme") or "eip191"), str(credential)
        ),
        role="admin",
        trusted=TrustedIdentitySet(identities=(publisher,)),
    ) as administrator:
        return administrator.get_system_status_sync()


@pytest.mark.storefront
class TestStorefrontRegistration:
    """Verify the deployed seller storefront is reachable and its identity is published."""

    def test_storefront_registry_connectivity(self, status: SystemStatus) -> None:
        """GET /api/v1/system/status must report checks.registry == 'ok'.

        Guards against misconfigured registry.url in config.toml — this
        failure would cause resume_listing to silently return
        registry_status='error' and the e2e deal test to fail at stage 05.
        """
        registry_check = status.checks.get("registry", "absent")
        assert registry_check == "ok", (
            f"Storefront cannot reach registry. checks.registry={registry_check!r}.\n"
            f"Verify registry.url in the storefront's config.toml points to a reachable\n"
            f"indexer endpoint from inside the storefront container.\n"
            f"Full status response: {status}"
        )
        log.info("✓ Storefront registry connectivity ok")

    def test_negotiation_strategy_viable(self, status: SystemStatus) -> None:
        """GET /api/v1/system/status must report a viable negotiation strategy.

        Guards against the rl strategy being configured but torch being
        unavailable in the container — in that case every /negotiate/new call
        returns exit_negotiation at round 0, causing stage 10 of the e2e test
        to fail with a 409 on force-accept.  Catching this here saves the entire
        multi-stage e2e run.
        """
        strat = status.checks.get("negotiation_strategy", "absent")
        assert strat != "absent", (
            "checks.negotiation_strategy absent from status response. "
            "Ensure the storefront image includes the updated system_controller.py."
        )
        assert "exit_on_probe" not in strat, (
            f"Negotiation strategy would exit on every round: {strat!r}\n"
            "Fix: set [seller.negotiation] policies = ['has_matching_inventory_guard', 'escrow_shape_guard', 'bisection'] in config.toml,\n"
            "or install torch in the container if rl is required."
        )
        log.info("✓ Negotiation strategy viable: %s", strat)

    def test_site_projections_loaded(self, status: SystemStatus) -> None:
        """GET /api/v1/system/status must report every site's projections loaded.

        The storefront holds no inventory of its own: every listing derives
        from the projections it loads from each configured site. A site whose
        projection is not loaded publishes nothing and refuses negotiations
        against its listings, which surfaces several layers away as
        ``409 no_matching_inventory``. ``site_projections`` reports each
        family's load state per site, outside ``checks``.
        """
        sites = status.site_projections or {}
        assert sites, (
            "site_projections absent or empty in /api/v1/system/status: the "
            "storefront has no capacity site configured, so it can publish nothing.\n"
            "Check [capacity.sites] in the storefront configuration."
        )
        unloaded = {
            f"{site}/{family}": view.state
            for site, families in sites.items()
            for family, view in families.items()
            if view.state != "loaded"
        }
        assert not unloaded, (
            f"site projections not loaded: {unloaded}.\n"
            "Check that each site's provisioning service is reachable and trusts "
            "this storefront, then refresh with POST /api/v1/admin/capacity/projections/refresh."
        )
        log.info("✓ Site projections loaded: %s", sorted(sites))
