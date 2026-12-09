"""The declarations are the API-credits service's signed route table, field for field."""

import json
import re
from pathlib import Path

import pytest
from market_identity import ExactRetry

from arkhai_api_contracts import operations
from arkhai_api_contracts.routes import AUTHORITY_ROUTES, route

BASELINE = Path(__file__).resolve().parents[1] / "fixtures" / "baseline"
ROUTE_CONTRACTS = json.loads((BASELINE / "route_contracts.json").read_text(encoding="utf-8"))
MOUNTED = json.loads((BASELINE / "routes.json").read_text(encoding="utf-8"))
AUTHORITY_PATHS = ("/api/v1/issuance", "/api/v1/keys", "/api/v1/routes", "/api/v1/system/status")
# Declared, and mounted only under injected time, which the recorded service does not run.
UNMOUNTED = {operations.SYSTEM_TIME}


def _as_recorded(declaration: dict) -> dict:
    return {
        "allowed_roles": sorted(declaration["roles"]),
        "body_resource": declaration.get("body_resource"),
        "exact_retry": ExactRetry(declaration["exact_retry"]).value,
        "method": declaration["method"],
        "operation": declaration["operation"],
        "path_resource": declaration.get("path_resource"),
        "pattern": declaration["path"],
    }


def _matching(method: str, path: str) -> list[dict]:
    sample = re.sub(r"\{[^}]+\}", "x", path)
    return [d for d in AUTHORITY_ROUTES if d["method"] == method and re.fullmatch(d["path"], sample)]


def test_the_declarations_match_the_services_table_field_for_field():
    assert [_as_recorded(d) for d in AUTHORITY_ROUTES] == ROUTE_CONTRACTS["credits"]


def test_every_mounted_authority_route_resolves_to_exactly_one_declaration():
    mounted = [r for r in MOUNTED if r["path"].startswith(AUTHORITY_PATHS)]
    resolved = []
    for mounted_route in mounted:
        matches = _matching(mounted_route["method"], mounted_route["path"])
        assert len(matches) == 1, mounted_route
        resolved.append(matches[0]["operation"])
    assert sorted(resolved) == sorted(
        d["operation"] for d in AUTHORITY_ROUTES if d["operation"] not in UNMOUNTED
    )
    for path in ROUTE_CONTRACTS["unsigned_paths"]:
        assert not any(_matching(method, path) for method in ("GET", "POST", "PUT", "DELETE")), path


def test_each_operation_is_declared_once_and_looked_up_by_name():
    declared = [d["operation"] for d in AUTHORITY_ROUTES]
    assert len(declared) == len(set(declared))
    assert sorted(declared) == sorted(
        value for name, value in vars(operations).items() if name.isupper()
    )
    # Each replaces state a later write may have changed, so its retry is answered from the record.
    recorded = {operations.KEY_ADJUST, operations.ROUTE_PUT, operations.ROUTE_DEFINITIONS_IMPORT}
    assert {d["operation"] for d in AUTHORITY_ROUTES if d["exact_retry"] is ExactRetry.RECORDED} == recorded
    assert all(d["exact_retry"] is ExactRetry.RERUN for d in AUTHORITY_ROUTES if d["operation"] not in recorded)
    assert route(operations.ISSUE)["body_resource"] == "fulfillment_id"
    # No role named: request authentication admits the administrator alone.
    assert route(operations.SYSTEM_STATUS)["roles"] == ()
    assert route(operations.SYSTEM_TIME)["roles"] == ()
    assert route(operations.ROUTE_PUT)["roles"] == ()
    assert route(operations.ROUTE_DEFINITIONS_IMPORT)["roles"] == ()
    assert route(operations.ROUTE_DEFINITIONS_EXPORT)["roles"] == ()
    assert route(operations.ROUTES_LIST)["roles"] == ("seller", "service")
    with pytest.raises(KeyError):
        route("credits_unknown")
