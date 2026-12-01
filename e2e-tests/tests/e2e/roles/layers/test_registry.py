"""Registry layer: what a marketplace operator runs.

A marketplace operator runs the registry service — nothing else. They
provide the discovery surface that lets independent buyers and sellers
find each other. They do NOT run agents.

Produces the ``registry_layer`` fixture for downstream tests.
"""

from __future__ import annotations

import logging
import urllib.error
import urllib.request
from collections.abc import Iterator

import pytest
from market_identity import Identity, TrustedIdentitySet, create_signer
from registry_client import ListingListResponse, PublisherListResponse, SyncRegistryClient

from e2e_harness.settings import settings

log = logging.getLogger(__name__)


def _http_get(url: str, timeout: float = 5) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status, resp.read().decode(errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")
    except urllib.error.URLError as exc:
        return 0, str(exc)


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


@pytest.fixture(scope="session")
def registry_reader(
    registry_layer: dict, registry_settings: dict, buyer_settings: dict,
) -> Iterator[SyncRegistryClient]:
    """Sign buyer reads and verify the configured registry's response identity."""
    for name in ("authority_id", "identifier"):
        value = registry_settings[name]
        assert isinstance(value, str) and value.strip(), f"REGISTRY.{name.upper()} required"
    credential = buyer_settings["marketplace_credential"]
    assert isinstance(credential, str) and credential.strip(), (
        "BUYER.MARKETPLACE_CREDENTIAL required"
    )
    registry_identity = Identity(
        scheme=settings.get("REGISTRY.AUTHORITY_SCHEME", "eip191"),
        identifier=registry_settings["identifier"],
    )
    with SyncRegistryClient(
        registry_layer["url"],
        signer=create_signer(settings.get("BUYER.MARKETPLACE_SCHEME", "eip191"), credential),
        caller_role="buyer",
        expected_registries=TrustedIdentitySet(identities=(registry_identity,)),
        registry_authority=registry_settings["authority_id"],
        timeout=5.0,
    ) as client:
        yield client


@pytest.mark.roles_layer_registry
class TestRegistryLayer:
    """Verify the marketplace operator's registry service is up."""

    def test_registry_reachable(self, registry_layer: dict):
        """Registry service responds to /health."""
        status, body = _http_get(f"{registry_layer['url']}/health")
        assert status == 200, (
            f"Registry at {registry_layer['url']} not healthy: "
            f"status={status} body={body[:200]}"
        )

    def test_registry_has_orders_endpoint(self, registry_reader: SyncRegistryClient):
        """Registry exposes /listings for querying."""
        assert isinstance(registry_reader.list_listings(), ListingListResponse)

    def test_registry_has_publishers_endpoint(self, registry_reader: SyncRegistryClient):
        """Registry exposes /publishers for querying."""
        assert isinstance(registry_reader.list_publishers(), PublisherListResponse)
