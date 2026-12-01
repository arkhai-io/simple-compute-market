"""The provisioning service authenticates every route each owner declares.

The family's routes, the site's capacity and capacity-definition contracts, the
pool declarations, the Ansible host import, and each adapter's declarations are
assembled into one table; every route resolves to its own contract, with no two
contributions claiming one path.
"""

from __future__ import annotations

import re

import pytest
from bare_metal_provisioning_adapter.routers import bare_metal_route_contracts
from compute_provisioning_ansible.host_import import HOST_IMPORT_ROUTES
from compute_provisioning_contracts import (
    PROVISIONING_ROUTE_CONTRACTS,
    MockRouteMount,
    ProvisioningRouteResourceUnbound,
)
from market_resource_pools_contracts import RESOURCE_POOL_ROUTES
from market_site.auth import (
    CAPACITY_DEFINITION_ROUTE_CONTRACTS,
    CAPACITY_ROUTE_CONTRACTS,
)
from vm_provisioning_adapter.routers import vm_route_contracts

from compute_provisioning_service.main import provisioning_route_table
from compute_provisioning_service.route_table import assemble_service_route_table

_TABLE = assemble_service_route_table(vm_route_contracts(), bare_metal_route_contracts())


def _concrete_path(pattern: str) -> str:
    path = re.sub(r"\(\?P<[^>]+>\[\^/\]\+\)", "resource-1", pattern)
    path = path.replace("(?P<trust_role>admin|seller)", "admin")
    return path.replace("/?", "")


def test_the_composition_root_builds_the_complete_table() -> None:
    """Every contribution the service ships composes under the route grammar
    and the overlap check: building the table refuses either at startup."""
    served = {contract.operation for contract in provisioning_route_table.contracts}
    contributions = {
        "family": PROVISIONING_ROUTE_CONTRACTS,
        "site": CAPACITY_ROUTE_CONTRACTS,
        "capacity definitions": CAPACITY_DEFINITION_ROUTE_CONTRACTS,
        "resource pools": RESOURCE_POOL_ROUTES,
        "Ansible host import": HOST_IMPORT_ROUTES,
        "VM": vm_route_contracts(),
        "bare metal": bare_metal_route_contracts(),
    }
    for name, contribution in contributions.items():
        operations = {
            item.operation if hasattr(item, "operation") else item["operation"]
            for item in contribution
        }
        assert operations and operations <= served, name


def test_the_host_definitions_routes_are_composed_once_each() -> None:
    operations = [contract.operation for contract in provisioning_route_table.contracts]

    for operation in ("provisioning_host_definitions_export", "provisioning_host_definitions_import"):
        assert operations.count(operation) == 1, operation
    assert provisioning_route_table.resolve("GET", "/api/v1/hosts/definitions/export", {})[0].operation == (
        "provisioning_host_definitions_export"
    )
    assert provisioning_route_table.resolve("POST", "/api/v1/hosts/definitions/import", {})[0].operation == (
        "provisioning_host_definitions_import"
    )


def test_the_lease_routes_read_and_end_leases_and_none_activates_one() -> None:
    """Activation is written only through the site's capacity API, so the lease
    routes every contribution serves are exactly the reads and the release
    controls."""
    lease_routes = {
        (contract.method, contract.operation)
        for contract in provisioning_route_table.contracts
        if contract.pattern.pattern.startswith(("/api/v1/contract/leases", "/api/v1/leases"))
    }

    assert lease_routes == {
        ("GET", "provisioning_lease_list"),
        ("GET", "provisioning_lease_get"),
        ("POST", "provisioning_lease_release_oversight"),
        ("POST", "provisioning_lease_terminate"),
        ("POST", "provisioning_lease_retry_release"),
        ("POST", "provisioning_lease_force_release"),
    }


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/jobs"),
        ("GET", "/api/v1/hosts"),
        ("POST", "/api/v1/hosts"),
        ("GET", "/api/v1/hosts/kvm1/vms"),
        ("POST", "/api/v1/hosts/kvm1/vms"),
        ("GET", "/api/v1/relays"),
        ("POST", "/api/v1/relays"),
        ("GET", "/api/v1/pools"),
        ("POST", "/api/v1/pools"),
    ],
)
def test_a_slashed_and_an_unslashed_path_resolve_to_one_route(method, path) -> None:
    unslashed, _ = provisioning_route_table.resolve(method, path, {})
    slashed, _ = provisioning_route_table.resolve(method, path + "/", {})

    assert slashed is unslashed


@pytest.mark.parametrize("contract", _TABLE.contracts, ids=lambda contract: contract.operation)
def test_every_assembled_route_resolves_to_itself(contract) -> None:
    path = _concrete_path(contract.pattern.pattern)
    body = {contract.body_resource: "resource-1"} if contract.body_resource else {}

    resolved, resource = _TABLE.resolve(contract.method, path, body)

    assert resolved is contract
    assert resource == contract.resource(contract.matches(contract.method, path), body)


def _signed(declarations) -> list[tuple]:
    return [
        (d["method"], d["path"], d["operation"], tuple(d["roles"]), d.get("path_resource"))
        for d in declarations
    ]


def test_each_domain_contributes_its_mock_routes_from_the_family_template() -> None:
    vm_mount = MockRouteMount("/test", "provisioning_test")
    bare_metal_mount = MockRouteMount("/test/bare-metal", "provisioning_test_bare_metal")
    vm_mock = [d for d in vm_route_contracts() if d["path"].startswith("/test/")]

    assert _signed(vm_mock) == _signed(vm_mount.route_declarations())
    assert _signed(bare_metal_route_contracts()) == _signed(
        bare_metal_mount.route_declarations()
    )


def test_vm_mock_routes_are_served_at_their_signed_paths_and_operations() -> None:
    vm_mock = {
        (d["method"], d["path"], d["operation"])
        for d in vm_route_contracts()
        if d["path"].startswith("/test/")
    }

    assert vm_mock == {
        ("POST", "/test/mock-rules", "provisioning_test_rule_add"),
        ("GET", "/test/mock-rules", "provisioning_test_rules_list"),
        ("DELETE", "/test/mock-rules/(?P<rule_id>[^/]+)", "provisioning_test_rule_delete"),
        ("POST", "/test/mock-rules/(?P<rule_id>[^/]+)/resume", "provisioning_test_rule_resume"),
        ("POST", "/test/evaluate-job", "provisioning_test_job_evaluate"),
    }


def test_every_contributed_route_admits_admin() -> None:
    family = {contract.operation for contract in PROVISIONING_ROUTE_CONTRACTS}
    refused = [
        contract.operation
        for contract in _TABLE.contracts
        if contract.operation not in family and "admin" not in contract.allowed_roles
    ]
    assert refused == []


def test_site_routes_admit_their_named_role_and_admin() -> None:
    routes = {contract.operation: contract for contract in _TABLE.contracts}
    assert routes["capacity_reserve"].allowed_roles == ("seller", "admin")
    assert routes["provisioning_capacity_definitions_import"].allowed_roles == ("admin",)


def test_a_release_binds_the_reservation_it_names() -> None:
    contract, resource = _TABLE.resolve(
        "POST", "/api/v1/capacity/releases", {"capacity_reservation_id": "reservation-1"}
    )

    assert (contract.operation, resource) == ("capacity_release", "reservation-1")


def test_a_release_naming_only_an_escrow_binds_no_reservation() -> None:
    with pytest.raises(ProvisioningRouteResourceUnbound):
        _TABLE.resolve(
            "POST",
            "/api/v1/capacity/releases",
            {"deal_ref": {"settlement_obligation_ref": "obligation-1"}},
        )
