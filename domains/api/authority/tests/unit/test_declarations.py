"""The adapted contracts are the declarations, field for field, and the service's recorded table."""

import json
import re
from pathlib import Path

from arkhai_api_authority import capacity_route_contracts, route_table, site_route_contracts
from arkhai_api_contracts import operations
from arkhai_api_contracts.routes import AUTHORITY_ROUTES
from market_identity import ExactRetry
from market_site.auth import CAPACITY_ROUTE_CONTRACTS, SiteRouteContract

RECORDED = json.loads(
    (
        Path(__file__).resolve().parents[3]
        / "contracts" / "tests" / "fixtures" / "baseline" / "route_contracts.json"
    ).read_text(encoding="utf-8")
)["credits"]


def _as_recorded(contract: SiteRouteContract) -> dict:
    return {
        "allowed_roles": sorted(contract.allowed_roles),
        "body_resource": contract.body_resource,
        "exact_retry": contract.exact_retry.value,
        "method": contract.method,
        "operation": contract.operation,
        "path_resource": contract.path_resource,
        "pattern": contract.pattern.pattern,
    }


def test_the_adapted_contracts_are_the_declarations_field_for_field_in_order():
    adapted = site_route_contracts()
    assert [c.operation for c in adapted] == [d["operation"] for d in AUTHORITY_ROUTES]
    for contract, declaration in zip(adapted, AUTHORITY_ROUTES):
        assert contract.method == declaration["method"]
        assert contract.pattern == re.compile(declaration["path"])
        assert contract.allowed_roles == frozenset(declaration["roles"])
        assert contract.path_resource == declaration.get("path_resource")
        assert contract.body_resource == declaration.get("body_resource")
        assert contract.exact_retry is declaration["exact_retry"]
        assert "admin" in contract.roles


def test_the_adapted_contracts_equal_the_services_recorded_table():
    assert [_as_recorded(c) for c in site_route_contracts()] == RECORDED


def test_the_contracts_naming_no_role_admit_the_administrator_alone():
    contracts = {c.operation: c for c in site_route_contracts()}
    for operation in (
        operations.SYSTEM_STATUS,
        operations.SYSTEM_TIME,
        operations.ROUTE_DEFINITIONS_IMPORT,
        operations.ROUTE_DEFINITIONS_EXPORT,
        operations.ROUTE_PUT,
    ):
        contract = contracts[operation]
        assert contract.roles == {"admin"}
        assert contract.body_resource is None


#: Operation -> (exact-retry resolution, whether its operation has a target). A
#: relative balance adjustment is recorded: its domain cannot recognise a
#: repeat as applied. So is a route's registration, alone or by document, which
#: would restore the route over a later one. Consume and consume-batch are keyed by their
#: required idempotency key, issuance by its fulfillment and request digest,
#: revoke and the time-set only move forward, and the rest are reads.
DESIGNED = {
    operations.KEY_ADJUST: (ExactRetry.RECORDED, True),
    operations.KEY_CONSUME: (ExactRetry.RERUN, True),
    operations.KEY_CONSUME_BATCH: (ExactRetry.RERUN, False),
    operations.ISSUE: (ExactRetry.RERUN, True),
    operations.KEY_REVOKE: (ExactRetry.RERUN, True),
    operations.SYSTEM_TIME: (ExactRetry.RERUN, False),
    operations.KEY_VERIFY: (ExactRetry.RERUN, True),
    operations.ISSUANCE_GET: (ExactRetry.RERUN, True),
    operations.KEY_GRANTS_LIST: (ExactRetry.RERUN, True),
    operations.KEY_USAGE_LIST: (ExactRetry.RERUN, True),
    operations.KEYS_LIST: (ExactRetry.RERUN, False),
    operations.KEY_GET: (ExactRetry.RERUN, True),
    operations.SYSTEM_STATUS: (ExactRetry.RERUN, False),
    operations.ROUTE_PUT: (ExactRetry.RECORDED, True),
    operations.ROUTE_DEFINITIONS_IMPORT: (ExactRetry.RECORDED, False),
    operations.ROUTE_DEFINITIONS_EXPORT: (ExactRetry.RERUN, False),
    operations.ROUTES_LIST: (ExactRetry.RERUN, False),
}


def test_every_route_resolves_an_exact_retry_as_designed():
    declared = {c.operation: (c.exact_retry, c.has_target) for c in site_route_contracts()}

    assert declared == DESIGNED


def test_issuance_targets_the_fulfillment_its_body_names():
    (issue,) = [c for c in site_route_contracts() if c.operation == operations.ISSUE]

    assert (issue.body_resource, issue.path_resource) == ("fulfillment_id", None)


def test_the_route_table_holds_the_authoritys_contracts_then_the_sites():
    table = route_table()

    assert table.contracts == site_route_contracts() + capacity_route_contracts()
    assert [contract.operation for contract in capacity_route_contracts()] == [
        contract.operation for contract in CAPACITY_ROUTE_CONTRACTS
    ]


def test_only_the_operator_declares_capacity():
    served = {contract.operation: contract for contract in capacity_route_contracts()}
    site = {contract.operation: contract for contract in CAPACITY_ROUTE_CONTRACTS}

    assert served["capacity_resource_put"].roles == frozenset({"admin"})
    assert {operation for operation in served if served[operation] != site[operation]} == {"capacity_resource_put"}
