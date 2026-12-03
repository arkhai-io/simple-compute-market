"""Every mounted route is declared by a contract or marked unauthenticated.

Checked against the routes the application registered, through the admission
core's own inventory, the check that refuses the service's startup: a route
neither table declares nor any mark covers is refused at startup, so it fails
here first. The other direction is checked too: a contract no mounted route
serves reads as coverage of a route that does not exist.

The application is composed under injected time, so the time-setting route is
mounted and its contract served.
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Iterator
from types import ModuleType

import injected_time
import pytest
from market_authenticated_requests import (
    DOCUMENTATION_PATHS,
    RouteInventoryError,
    Unauthenticated,
    install,
    undeclared_routes,
)
from arkhai_api_authority import site_route_contracts
from market_authenticated_requests.application import served_routes
from market_site.auth import CAPACITY_ROUTE_CONTRACTS, SiteRouteTable

CREDITS_ROUTE_CONTRACTS = site_route_contracts()
ALL_CONTRACTS = CREDITS_ROUTE_CONTRACTS + CAPACITY_ROUTE_CONTRACTS

#: The paths served without authentication: liveness, the versioned health and
#: version probes an orchestrator holding no credential reads, and the OpenAPI
#: pages.
UNAUTHENTICATED_PATHS = frozenset(
    {
        "/health",
        "/api/v1/system/health",
        "/api/v1/system/version",
        "/docs",
        "/docs/oauth2-redirect",
        "/openapi.json",
        "/redoc",
    }
)

_MODULES = (
    "apicredits_service.main",
    "apicredits_service.admission",
    "apicredits_service.identity",
    "apicredits_service.config",
    "apicredits_service.container",
)


@pytest.fixture(scope="module")
def main() -> Iterator[ModuleType]:
    before = injected_time.installed()
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("APICREDITS_TIME__SOURCE", "injected")
        for name in _MODULES:
            sys.modules.pop(name, None)
        yield importlib.import_module("apicredits_service.main")
    for name in _MODULES:
        sys.modules.pop(name, None)
    injected_time.install(before)


def _mounted(main: ModuleType) -> list[tuple[str, str]]:
    mounted = [
        (method, route.path)
        for route in served_routes(main.api)
        for method in sorted(getattr(route, "methods", None) or ())
        if method not in {"HEAD", "OPTIONS"}
    ]
    assert mounted, "no routes enumerated; this test would check nothing"
    return mounted


def test_the_service_marks_exactly_its_probes_and_the_openapi_pages(main: ModuleType) -> None:
    assert main.UNAUTHENTICATED.paths == UNAUTHENTICATED_PATHS
    assert set(DOCUMENTATION_PATHS) <= UNAUTHENTICATED_PATHS


def test_every_mounted_route_is_declared_or_marked(main: ModuleType) -> None:
    assert undeclared_routes(main.api, routes=SiteRouteTable(ALL_CONTRACTS), unauthenticated=main.UNAUTHENTICATED) == []


def test_each_mark_names_a_mounted_route(main: ModuleType) -> None:
    served = {path for _, path in _mounted(main)}

    assert UNAUTHENTICATED_PATHS <= served


def test_every_contract_serves_a_mounted_route(main: ModuleType) -> None:
    mounted = _mounted(main)
    unserved = [
        contract.operation
        for contract in ALL_CONTRACTS
        if not any(contract.serves_template(method, path) for method, path in mounted)
    ]

    assert unserved == []


def test_the_core_refuses_to_start_over_an_unmarked_version_probe(main: ModuleType) -> None:
    """Without its mark, the version probe is a route the core neither admits
    nor serves unauthenticated, and the core refuses the composition naming it."""
    unmarked = Unauthenticated.of("/health", "/api/v1/system/health")

    with pytest.raises(RouteInventoryError) as refused:
        install(main.api, main.credits_core, routes=SiteRouteTable(ALL_CONTRACTS), unauthenticated=unmarked)

    assert "/api/v1/system/version" in str(refused.value)


def test_operations_are_unique_across_both_tables() -> None:
    """One operation name per route, across the tables composed together: the
    operation is what a caller signs, so two routes sharing one would let a
    signature for one verify against the other."""
    operations = [contract.operation for contract in ALL_CONTRACTS]
    duplicates = {name for name in operations if operations.count(name) > 1}
    assert not duplicates, f"duplicate signed operation names: {duplicates}"


def test_consume_and_verify_are_reachable_by_the_gated_service_only() -> None:
    """The gated application may spend credits but not mint or revoke them; the
    storefront mints and revokes but does not spend."""
    by_operation = {contract.operation: contract for contract in CREDITS_ROUTE_CONTRACTS}
    for operation in ("credits_key_consume", "credits_key_consume_batch"):
        assert by_operation[operation].roles == {"service", "admin"}, operation
    for operation in ("credits_issue", "credits_key_revoke", "credits_key_adjust"):
        assert by_operation[operation].roles == {"seller", "admin"}, operation
