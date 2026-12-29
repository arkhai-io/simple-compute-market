"""Registry layer: what a marketplace operator runs.

A marketplace operator runs the registry service — nothing else. They
provide the discovery surface that lets independent buyers and sellers
find each other. They do NOT run agents.

Produces the ``registry_layer`` fixture for downstream tests.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest
from registry_client import RegistryClient

from e2e_harness.settings import settings
from tests.helpers.registry import settings_registry_client

log = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def registry_layer(external_world: dict) -> dict:
    """The registry/indexer service operated by a marketplace operator.

    Builds on top of ``external_world``. Consumed by any test that needs
    to talk to the registry (which is most stage tests).
    """
    url = settings.get("REGISTRY.API_URL")
    if not url:
        pytest.skip("REGISTRY.API_URL not configured — skipping registry-dependent tests")
    return {
        "external": external_world,
        "url": url,
    }


@pytest.fixture(scope="module")
def registry_client(
    registry_layer: dict, registry_settings: dict, buyer_settings: dict
) -> Iterator[RegistryClient]:
    """The layer's registry, read as a buyer reads it."""
    with settings_registry_client(registry_settings, buyer_settings) as client:
        yield client


@pytest.mark.roles_layer_registry
class TestRegistryLayer:
    """Verify the marketplace operator's registry service is up."""

    def test_registry_reachable(self, registry_client: RegistryClient):
        """The registry answers its unsigned health check."""
        assert registry_client.check_health_sync().status == "ok"

    def test_registry_serves_a_listing_search(self, registry_client: RegistryClient):
        """A buyer can search the registry's listings."""
        page = registry_client.list_listings_sync()
        assert page.count == len(page.items), page

    def test_registry_lists_its_publishers(self, registry_client: RegistryClient):
        """A buyer can list the registry's publishers."""
        page = registry_client.list_publishers_sync()
        assert page.count == len(page.items), page
