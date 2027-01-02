"""
Integration tests for the Registry REST API.

Scope
-----
These tests validate *deployment* concerns only:
  - The service is reachable and healthy
  - The service can connect to its dependencies (health_checks_enabled)
  - The service has been seeded with at least one agent
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest
from registry_client import RefusalError, RegistryClient

from tests.helpers.registry import settings_registry_client

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-scoped fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def registry_client(registry_settings: dict, buyer_settings: dict) -> Iterator[RegistryClient]:
    """One client shared across all tests in this module."""
    if not registry_settings.get("api_url"):
        pytest.fail(
            "registry.api_url is not configured.\n"
            "Set it via ARKHAI_REGISTRY__API_URL, config.yml, or --registry-api-url."
        )
    with settings_registry_client(registry_settings, buyer_settings) as client:
        yield client


# ---------------------------------------------------------------------------
# Test suite 1 — Service health
# ---------------------------------------------------------------------------

@pytest.mark.registry
class TestRegistryHealth:
    """Verify the Registry service is live and all dependency checks pass."""

    def test_health_endpoint_returns_200(self, registry_client: RegistryClient) -> None:
        try:
            health = registry_client.get_health_sync()
        except RefusalError as exc:
            pytest.fail(
                f"Registry health check failed — service may be down or unreachable.\n{exc}"
            )

        log.info("Health response: %s", health)

        assert health.status == "ok", f"The registry reports itself {health.status}: {health}"

    def test_health_checks_enabled(self, registry_client: RegistryClient) -> None:
        try:
            health = registry_client.get_health_sync()
        except RefusalError as exc:
            pytest.fail(f"Could not reach /health to check dependency status.\n{exc}")

        assert health.checks.database == "ok", (
            f"Database health check is not 'ok'.\n"
            f"checks={health.checks}\n"
            "The registry may have lost its database connection."
        )

        log.info("✓ health checks present — database=%s", health.checks.database)


# ---------------------------------------------------------------------------
# Test suite 2 — Publisher registry population
# ---------------------------------------------------------------------------

@pytest.mark.registry
class TestRegistryPublishers:
    """Verify the deployed registry's publisher listing route is wired up."""

    def test_list_publishers_returns_200(self, registry_client: RegistryClient) -> None:
        """GET /publishers must respond with HTTP 200 and a parseable body.

        Publishers are created lazily on the first signed publish, so a
        fresh stack is empty — this smoke test verifies the endpoint
        contract, not population (the e2e suite covers data flow).
        """
        try:
            result = registry_client.list_publishers_sync(limit=1)
        except RefusalError as exc:
            pytest.fail(f"GET /publishers failed — route may be misconfigured.\n{exc}")

        assert result.count == len(result.items) <= 1, result

        log.info("GET /publishers responded (publishers_in_page=%d)", result.count)

