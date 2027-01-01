"""Typed clients for the bare-metal end-to-end lane.

Every client reaches its service the way its real caller does: the storefront's
administrator steps publication, the site's administrator declares pools, the
storefront's own principal declares capacity (the site binds its seller role to
that principal), and a buyer reads the registry. Each response is verified
against the principal the lane pins for that service.

The lane provides every setting under ``bare_metal_lane`` in
``config/config-docker.yml``, so a missing one fails the scenario rather than
skipping it: a skip is how bare-metal publication once went unexercised.

The mock-provisioned deal (``test_bare_metal_mock_deal.py``) runs the canonical
compute deal's shared stages, which request the fixtures every compute domain's
conftest provides under one set of names (see ``helpers/compute_deal_stages.py``),
and bare metal's ``deal_driver``.
"""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass
from typing import Any, Optional

import pytest
from arkhai_bare_metal_buyer.fulfillment import BareMetalFulfillmentTransport
from market_identity import Identity, TrustedIdentitySet, create_signer
from market_site_client import SiteCapacityAdminClient
from registry_client import SyncRegistryClient
from storefront_client import SyncStorefrontClient
from compute_provisioning_client import SyncComputeProvisioningClient
from market_resource_pools_client import SyncResourcePoolClient

from e2e_harness.provisioning_test_client import ProvisioningTestClient
from e2e_harness.settings import settings
from tests.e2e.roles.helpers import compute_deal
from tests.e2e.roles.helpers.compute_deal import SiteCapacity
from tests.e2e.roles.helpers.compute_deal_stages import ComputeDealState
from tests.e2e.roles.helpers.domain_deal import kept_transport
from tests.e2e.roles.helpers.lane_time import lane_time_settings, registry_admins_from
from tests.e2e.roles.scenarios.bare_metal.compute_deal_driver import (
    BareMetalComputeDealDriver,
)


def lane_setting(name: str) -> str:
    """One bare-metal lane setting, failing the scenario when it is absent."""
    value = settings.get("BARE_METAL_LANE", {}).get(name)
    if not value:
        pytest.fail(f"bare-metal lane setting BARE_METAL_LANE.{name} is not configured")
    return str(value)


def _signer(role: str) -> Any:
    return create_signer(lane_setting(f"{role}_scheme"), lane_setting(f"{role}_credential"))


def _pinned(role: str) -> TrustedIdentitySet:
    return TrustedIdentitySet(
        identities=(
            Identity(
                scheme=lane_setting(f"{role}_scheme"),
                identifier=lane_setting(f"{role}_identifier"),
            ),
        )
    )


@pytest.fixture(scope="module")
def bare_metal_storefront_admin():
    """The storefront's administrator: publication steps and system reads."""
    client = SyncStorefrontClient(
        lane_setting("storefront_url"),
        _signer("storefront_admin"),
        caller_role="admin",
        expected_publishers=_pinned("storefront"),
        transport=kept_transport(),
    )
    yield client
    client.close()


@pytest.fixture(scope="module")
def bare_metal_storefront_public():
    """Unauthenticated reads a buyer makes of the storefront."""
    client = SyncStorefrontClient(
        lane_setting("storefront_url"), transport=kept_transport())
    yield client
    client.close()


@pytest.fixture(scope="module")
def bare_metal_registry():
    """Buyer-role registry reads: discovery, as a buyer performs it."""
    client = SyncRegistryClient(
        lane_setting("registry_url"),
        signer=_signer("buyer"),
        caller_role="buyer",
        expected_registries=_pinned("registry"),
        registry_authority=lane_setting("registry_authority_id"),
        transport=kept_transport(),
    )
    yield client
    client.close()


@pytest.fixture(scope="module")
def bare_metal_site_operator():
    """The site's administrator, which declares and changes resource pools.

    Pool administration is the resource-pool authority's typed client over the
    provisioning service's family client, signed as that service's admin.
    """
    client = SyncComputeProvisioningClient(
        lane_setting("site_url"),
        _signer("site_admin"),
        "admin",
        _pinned("site_authority"),
        transport=kept_transport(),
    )
    yield SyncResourcePoolClient(client)
    client.close()


@pytest.fixture(scope="module")
def bare_metal_site_capacity() -> SiteCapacityAdminClient:
    """Capacity declarations, signed as the storefront the site serves.

    Declaring sellable capacity is a seller's act, and the site binds its
    seller role to the one storefront principal it is configured to serve.
    """
    return SiteCapacityAdminClient(
        lane_setting("site_url"),
        create_signer(
            lane_setting("storefront_scheme"), lane_setting("storefront_credential")
        ),
        _pinned("site_authority"),
    )


# ---------------------------------------------------------------------------
# The canonical compute deal's fixtures, under the names its shared stages use
# ---------------------------------------------------------------------------


@dataclass
class BareMetalDealState(ComputeDealState):
    """Bare metal's observations layered over the canonical compute deal's state.

    The fields bare metal's own stages hand each other: its publication preview
    and, for the second deal on the freed machine, the reopened listing, the
    second negotiation and escrow, and its two teardown responses.
    """

    domain_identity: str = "bare_metal.v1"
    _publication_previewed: bool = False
    _listing_reopened: bool = False
    second_negotiation_id: Optional[str] = None
    #: The second deal's escrow deadline, pinned at its negotiation.
    _second_escrow_expiration_unix: Optional[int] = None
    second_fulfillment_id: Optional[str] = None
    _second_deal_active: bool = False
    second_teardown: Optional[dict[str, Any]] = None
    #: 12e saw the second deal's machine released once, so the deal after it
    #: (13a) starts from a free machine.
    _second_deal_released: bool = False


@pytest.fixture(scope="module")
def deal_state() -> BareMetalDealState:
    return BareMetalDealState()


@pytest.fixture(scope="module")
def storefront_admin_client(bare_metal_storefront_admin):
    return bare_metal_storefront_admin


@pytest.fixture(scope="module")
def storefront_client():
    """Buyer-role storefront client: the buyer settling its own deal."""
    client = SyncStorefrontClient(
        lane_setting("storefront_url"),
        _signer("buyer"),
        caller_role="buyer",
        expected_publishers=_pinned("storefront"),
        transport=kept_transport(),
    )
    yield client
    client.close()


@pytest.fixture(scope="module")
def registry_client(bare_metal_registry):
    return bare_metal_registry


@pytest.fixture(scope="module")
def provisioning_client():
    """The site's family client, signed as its administrator."""
    client = SyncComputeProvisioningClient(
        lane_setting("site_url"),
        _signer("site_admin"),
        "admin",
        _pinned("site_authority"),
        transport=kept_transport(),
    )
    yield client
    client.close()


@pytest.fixture(scope="module")
def provisioning_test_client():
    """The site's ``/test/*`` controls, present in its mock profile."""
    with ProvisioningTestClient(
        lane_setting("site_url"),
        signer=_signer("site_admin"),
        expected_authorities=_pinned("site_authority"),
        timeout=20.0,
        transport=kept_transport(),
    ) as client:
        yield client


@pytest.fixture(scope="module")
def site_capacity() -> SiteCapacity:
    """The site's capacity reads, release, and lease truncation, as its admin."""
    return SiteCapacity(
        lane_setting("site_url"), _signer("site_admin"), _pinned("site_authority")
    )


def buyer_wallet_config(ssh_public_key: str) -> dict[str, str]:
    """EVM settlement wallet inputs, independent of marketplace signing."""
    private_key = settings.get("BARE_METAL_LANE", {}).get("buyer_wallet_private_key")
    return {
        "private_key": str(private_key) if private_key else lane_setting("buyer_credential"),
        "wallet_address": lane_setting("buyer_wallet_address"),
        "rpc_url": lane_setting("buyer_rpc_url"),
        "ssh_public_key": ssh_public_key,
    }


@pytest.fixture(scope="module")
def buyer_config() -> dict[str, str]:
    # Offline placeholder for mock provisioning only; never use on a public network.
    return buyer_wallet_config("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKeyForE2E test@e2e")


@pytest.fixture(scope="module")
def seller_wallet() -> str:
    return lane_setting("seller_wallet_address")


@pytest.fixture(scope="module")
def buyer_principal():
    return _signer("buyer").identity


@pytest.fixture(scope="module")
def buyer_fulfillment() -> BareMetalFulfillmentTransport:
    """The production bare-metal buyer's own fulfillment transport."""
    signer = _signer("buyer")
    return BareMetalFulfillmentTransport(
        seller_url=lane_setting("storefront_url"),
        principal=signer.identity,
        signer=signer,
        resolve_seller_principals=lambda: _pinned("storefront"),
    )


@pytest.fixture(scope="module")
def deal_driver(
    bare_metal_site_operator,
    bare_metal_site_capacity,
    provisioning_client,
    provisioning_test_client,
    storefront_admin_client,
    buyer_fulfillment,
    site_capacity,
    buyer_config,
) -> BareMetalComputeDealDriver:
    """Bare metal's part of the canonical compute deal's shared stages."""
    return BareMetalComputeDealDriver(
        site_operator=bare_metal_site_operator,
        site_capacity_admin=bare_metal_site_capacity,
        provisioning_client=provisioning_client,
        provisioning_test_client=provisioning_test_client,
        storefront_admin_client=storefront_admin_client,
        fulfillment=buyer_fulfillment,
        site_capacity=site_capacity,
        buyer_config=buyer_config,
        site_id=lane_setting("site_id"),
    )


# Module holds of the lane's shared services. Each is a module-scoped fixture
# over one of `helpers/compute_deal.py`'s hold helpers, which state the
# module-hold rule. A module takes the holds it needs with
# `pytest.mark.usefixtures`, listed first; none is autouse, since a scenario that
# relies on a timer would be stalled rather than made deterministic by it.


@pytest.fixture(scope="module")
def storefront_loops_held(bare_metal_storefront_admin):
    """The bare-metal storefront's lifecycle loops, held for the module.

    The storefront publishes and polls its site on timers, so wherever a site
    changes a held module steps ``site-projections`` before publication: the
    held poller will not see the change.
    """
    with compute_deal.storefront_loops_held(bare_metal_storefront_admin) as held:
        yield held


@pytest.fixture(scope="module")
def bare_metal_storefront_loops_held(bare_metal_storefront_admin):
    """The bare-metal storefront's lifecycle loops, held for a module outside
    this lane's directory that also holds another storefront's under the
    lane's usual name."""
    with compute_deal.storefront_loops_held(bare_metal_storefront_admin) as held:
        yield held


@pytest.fixture(scope="module")
def fulfillment_convergence_held(provisioning_client):
    """The site's fulfillment convergence, held for the module; a module that
    needs a transition advances it itself."""
    with compute_deal.fulfillment_convergence_held(provisioning_client) as held:
        yield held


@pytest.fixture(scope="module")
def lease_watchdog_held(provisioning_client):
    """The site's lease watchdog, held for the module; a module that needs
    lease expiry steps it itself, and stages read the hold back through system
    status."""
    with compute_deal.lease_watchdog_held(provisioning_client) as held:
        yield held


@pytest.fixture(scope="module")
def event_delivery_held(provisioning_client):
    """The site's event delivery, held for the module: its lease-end reports and
    capacity-released callbacks reach the storefront only when a stage steps
    one delivery cycle."""
    with compute_deal.event_delivery_held(provisioning_client) as held:
        yield held


@pytest.fixture(scope="module")
def capacity_reservation_watchdog_held(provisioning_client):
    """The site's capacity-reservation watchdog, held for the module."""
    with compute_deal.capacity_reservation_watchdog_held(provisioning_client) as held:
        yield held


@pytest.fixture(scope="module")
def registry_loops_held():
    """The lifecycle loops of every registry the lane runs, held for the module:
    each registry the run's ``lane_time`` section names, since lane time moves
    every registry's clock. Released in the reverse order."""
    with ExitStack() as stack:
        yield [
            stack.enter_context(compute_deal.registry_loops_held(registry))
            for registry in registry_admins_from(lane_time_settings(settings))
        ]
