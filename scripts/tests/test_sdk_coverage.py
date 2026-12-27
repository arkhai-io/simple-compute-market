"""The SDK coverage inventory's check, over route listings a test injects, and the
registry's own listing, read in its environment."""

from __future__ import annotations

import copy
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import sdk_coverage
from sdk_coverage import DEFAULT, Route

SEARCH = Route("GET", "/listings", ("listing.list",), ("buyer", "seller"))
PUBLISH = Route("POST", "/listings", ("listing.publish",), ("seller",))
RFQ = Route("GET", "/rfqs", ("rfq.search",), ("buyer",))
DOCS = Route("GET", "/docs")
TIME = Route("POST", "/admin/time")
MOUNTED = {"registry": {
    DEFAULT: [SEARCH, PUBLISH, DOCS],
    "rfqs": [SEARCH, PUBLISH, DOCS, RFQ],
    "injected-time": [SEARCH, PUBLISH, DOCS, TIME],
}}
CONTRACT = {"listing.list": ("registry", "GET", "/listings")}
TEST_ONLY = {"registry": frozenset({"injected-time"})}


def _row(route: Route, status: str, configuration: str | None = None, **fields: Any) -> dict[str, Any]:
    return {
        "application": "registry", "method": route.method, "path": route.path,
        "signed_operations": list(route.signed_operations), "configuration": configuration,
        "consumers": list(route.roles), "status": {"python": status}, **fields,
    }


@pytest.fixture
def inventory() -> dict[str, Any]:
    return {"bindings": ["python"], "routes": [
        _row(SEARCH, "supported"),
        _row(PUBLISH, "pending"),
        _row(RFQ, "pending", "rfqs"),
        _row(DOCS, "excluded", exclusion="documentation"),
        _row(TIME, "excluded", "injected-time", exclusion="test-control"),
    ]}


def _problems(inventory: dict[str, Any], mounted: Any = MOUNTED, contract: Any = CONTRACT) -> list[str]:
    return list(sdk_coverage.problems(inventory, mounted, contract, TEST_ONLY))


def _find(inventory: dict[str, Any], route: Route) -> dict[str, Any]:
    return next(r for r in inventory["routes"] if (r["method"], r["path"]) == (route.method, route.path))


def test_an_inventory_agreeing_with_every_configuration_is_accepted(inventory: dict[str, Any]) -> None:
    assert _problems(inventory) == []


def test_a_mounted_route_without_a_row_is_refused(inventory: dict[str, Any]) -> None:
    inventory["routes"].remove(_find(inventory, PUBLISH))

    assert _problems(inventory) == ["registry POST /listings: is mounted and has no row"]


def test_an_optional_route_without_a_row_is_refused_until_it_has_a_status_for_each_binding(
        inventory: dict[str, Any]) -> None:
    row = _find(inventory, RFQ)
    inventory["routes"].remove(row)
    inventory["bindings"].append("typescript")
    for other in inventory["routes"]:
        other["status"]["typescript"] = other["status"]["python"]

    assert _problems(inventory) == ["registry GET /rfqs: is mounted in its rfqs configuration and has no row"]

    inventory["routes"].append(row)
    assert "registry GET /rfqs: the row does not give a status for each binding: python, typescript" in (
        _problems(inventory))

    row["status"]["typescript"] = "pending"
    assert _problems(inventory) == []


def test_a_row_for_a_route_nothing_mounts_is_refused(inventory: dict[str, Any]) -> None:
    mounted = copy.deepcopy(MOUNTED)
    mounted["registry"]["rfqs"].remove(RFQ)

    assert _problems(inventory, mounted) == ["registry GET /rfqs: has a row and is not mounted in any configuration"]


def test_a_route_with_two_rows_is_refused(inventory: dict[str, Any]) -> None:
    inventory["routes"].append(_row(PUBLISH, "pending"))

    assert _problems(inventory) == ["registry POST /listings: has two rows"]


@pytest.mark.parametrize("exclusion", ["documentation", "test-control", "operators only"])
def test_a_public_route_is_never_excluded(inventory: dict[str, Any], exclusion: str) -> None:
    _find(inventory, RFQ).update(status={"python": "excluded"}, exclusion=exclusion)

    assert _problems(inventory) == [f"registry GET /rfqs: is a public route, and {exclusion!r} does not exclude it"]


def test_an_exclusion_gives_its_reason(inventory: dict[str, Any]) -> None:
    del _find(inventory, DOCS)["exclusion"]
    _find(inventory, DOCS)["consumers"] = ["anyone"]

    assert _problems(inventory)[0] == (
        "registry GET /docs: the row gives an exclusion reason exactly when it is excluded")


@pytest.mark.parametrize("status", ["pending", "excluded"])
def test_an_operation_in_the_contract_is_supported(inventory: dict[str, Any], status: str) -> None:
    row = _find(inventory, SEARCH)
    row["status"]["python"] = status
    if status == "excluded":
        row["exclusion"] = "documentation"

    assert _problems(inventory)[-1] == (
        "registry GET /listings: listing.list is in the discovery contract, which generates its python binding, "
        f"and is {status}")


def test_a_supported_route_is_described_by_a_contract(inventory: dict[str, Any]) -> None:
    _find(inventory, PUBLISH)["status"]["python"] = "supported"

    assert _problems(inventory) == ["registry POST /listings: is supported, and no contract describes it"]


@pytest.mark.parametrize(("field", "value", "problem"), [
    ("signed_operations", ["rfq.list"], 'is served for ["rfq.search"], not ["rfq.list"]'),
    ("configuration", None, "is mounted by the rfqs configuration, not default"),
    ("consumers", ["seller"], 'admits ["buyer"], not ["seller"]'),
])
def test_a_row_that_misstates_its_route_is_refused(
        inventory: dict[str, Any], field: str, value: Any, problem: str) -> None:
    _find(inventory, RFQ)[field] = value

    assert _problems(inventory) == [f"registry GET /rfqs: {problem}"]


class _Contract:
    def __init__(self, operation: str, pattern: str) -> None:
        self.operation, self.pattern = operation, re.compile(pattern)

    def serves_template(self, method: str, path: str) -> bool:
        return method == "GET" and "{" in path or self.pattern.fullmatch(path) is not None


@pytest.mark.parametrize(("path", "operation"), [("/pools/export", "export"), ("/pools/{pool_id}", "read")])
def test_a_literal_path_s_contract_and_a_parameter_s_are_told_apart(path: str, operation: str) -> None:
    contracts = [_Contract("export", "/pools/export"), _Contract("read", "/pools/[^/]+")]

    assert [c.operation for c in sdk_coverage._deciding(contracts, "GET", path)] == [operation]


def test_the_contract_s_operations_are_the_registry_s() -> None:
    document = {"paths": {"/listings": {"get": {"x-scm-operation": {"signed_operation": "listing.list"}}}}}

    assert sdk_coverage.contract_operations(document) == CONTRACT


@pytest.mark.parametrize(("alter", "problem"), [
    (lambda row: row.pop("configuration"), "does not have exactly the fields"),
    (lambda row: row.update(note="later"), "does not have exactly the fields"),
    (lambda row: row.update(status={}), "does not give a status for each binding"),
    (lambda row: row.update(status={"python": "later"}), "has the unknown status 'later'"),
    (lambda row: row.update(consumers=[]), "names no consumer"),
])
def test_a_malformed_row_is_refused(
        inventory: dict[str, Any], alter: Callable[[dict[str, Any]], Any], problem: str) -> None:
    alter(_find(inventory, PUBLISH))

    assert any(line.startswith("registry POST /listings: the row") and problem in line for line in _problems(inventory))


def test_a_route_excluded_for_one_binding_alone_is_refused(inventory: dict[str, Any]) -> None:
    inventory["bindings"].append("typescript")
    for row in inventory["routes"]:
        row["status"]["typescript"] = row["status"]["python"]
    _find(inventory, DOCS)["status"]["typescript"] = "pending"

    assert any("is excluded for one binding and not for another" in line for line in _problems(inventory))


def test_an_unsigned_route_s_consumers_are_admin_or_anyone(inventory: dict[str, Any]) -> None:
    health = Route("GET", "/health")
    mounted = {"registry": {name: [*routes, health] for name, routes in MOUNTED["registry"].items()}}
    row = _row(health, "pending", consumers=["buyer"])
    inventory["routes"].append(row)

    assert _problems(inventory, mounted) == [
        'registry GET /health: admits no caller role, so its consumers are admin or anyone, not ["buyer"]']
    row["consumers"] = ["anyone"]
    assert _problems(inventory, mounted) == []


def test_a_contract_s_operation_without_a_row_is_refused(inventory: dict[str, Any]) -> None:
    contract = {**CONTRACT, "listing.get": ("registry", "GET", "/listings/{listing_id}")}

    assert _problems(inventory, contract=contract) == [
        "registry GET /listings/{listing_id}: listing.get is in the discovery contract, which generates its python "
        "binding, and is without a row"]


@pytest.mark.skipif(os.environ.get("SDK_COVERAGE_REQUIRED") != "1"
                    and not list(sdk_coverage.WHEELHOUSE.glob("arkhai_core-*.whl")),
                    reason="the registry's environment needs the wheels `make dist` builds")
def test_the_registry_serves_rfqs_only_where_it_offers_them(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Runs the registry's own environment twice, as `make check-sdk-coverage` does. Its
    operator's routes under `/admin/rfqs` are mounted either way."""

    # A developer's own settings, which must not reach the registry read here.
    (tmp_path / ".env").write_text("REGISTRY_RFQS_ENABLED=true\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("REGISTRY_RFQS_ENABLED", "true")

    registry = next(a for a in sdk_coverage.APPLICATIONS if a.name == "registry")
    listed = {c.name: sdk_coverage.enumerate_routes(registry, c)
              for c in registry.configurations if c.name in (DEFAULT, "rfqs")}

    def rfqs(routes: list[Route]) -> list[str]:
        return [route.path for route in routes if route.path.startswith("/rfqs")]

    assert Route("GET", "/listings", ("listing.list",), ("buyer", "seller", "service")) in listed[DEFAULT]
    assert rfqs(listed[DEFAULT]) == []
    assert "/rfqs/{rfq_id}/responses" in rfqs(listed["rfqs"])
    assert set(listed[DEFAULT]) < set(listed["rfqs"])
