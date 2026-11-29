"""Each site route's exact-retry resolution and whether its operation has a target.

A route is ``recorded`` where an old retry would restore a state a later request
replaced, and ``rerun`` only where the ledger recognises a repeat as applied, so
a re-run after any later write changes nothing. A route has a target exactly
where its operation acts on one object, which its request states as its
resource.
"""

from __future__ import annotations

import re

import pytest
from market_identity import ExactRetry
from market_site.auth import (
    CAPACITY_DEFINITION_ROUTE_CONTRACTS,
    CAPACITY_ROUTE_CONTRACTS,
    SiteRouteContract,
)

RECORDED, RERUN = ExactRetry.RECORDED, ExactRetry.RERUN
TARGET, NO_TARGET = True, False

DECLARED = {
    "capacity_resource_put": (RECORDED, TARGET),
    "provisioning_capacity_definitions_import": (RECORDED, NO_TARGET),
    "capacity_reserve": (RERUN, NO_TARGET),
    "capacity_release": (RERUN, TARGET),
    "capacity_commit": (RERUN, TARGET),
    "capacity_activate_lease": (RERUN, TARGET),
    "capacity_truncate_lease": (RERUN, TARGET),
    "capacity_probe": (RERUN, NO_TARGET),
    "capacity_resources_list": (RERUN, NO_TARGET),
    "capacity_resource_pools_version": (RERUN, NO_TARGET),
    "capacity_resource_pools_get": (RERUN, NO_TARGET),
    "capacity_buckets_version": (RERUN, NO_TARGET),
    "capacity_buckets_get": (RERUN, NO_TARGET),
    "capacity_snapshot": (RERUN, NO_TARGET),
    "capacity_reservations_list": (RERUN, NO_TARGET),
    "capacity_events": (RERUN, NO_TARGET),
    "capacity_reservation_get": (RERUN, TARGET),
}


def test_every_site_route_declares_its_exact_retry_resolution_and_target():
    contracts = (*CAPACITY_ROUTE_CONTRACTS, *CAPACITY_DEFINITION_ROUTE_CONTRACTS)

    declared = {contract.operation: (contract.exact_retry, contract.has_target) for contract in contracts}

    assert len(declared) == len(contracts)
    assert declared == DECLARED


def _contract(**overrides: object) -> SiteRouteContract:
    fields: dict[str, object] = {
        "method": "GET",
        "pattern": re.compile(r"/things"),
        "operation": "things_list",
        "allowed_roles": frozenset({"seller"}),
        "exact_retry": RERUN,
    }
    fields.update(overrides)
    return SiteRouteContract(**fields)  # type: ignore[arg-type]


def test_a_contract_declaring_no_exact_retry_resolution_is_refused_where_it_is_built():
    with pytest.raises(TypeError):
        SiteRouteContract(  # type: ignore[call-arg]
            method="GET",
            pattern=re.compile(r"/things"),
            operation="things_list",
            allowed_roles=frozenset({"seller"}),
        )
    with pytest.raises(TypeError, match="things_list declares no exact-retry resolution"):
        _contract(exact_retry=None)
    with pytest.raises(TypeError, match="things_list declares no exact-retry resolution"):
        _contract(exact_retry="rerun")


def test_a_contract_binding_its_resource_from_both_the_path_and_the_body_is_refused():
    with pytest.raises(ValueError, match="from the path or the body, not both"):
        _contract(
            pattern=re.compile(r"/things/(?P<thing_id>[^/]+)"),
            path_resource="thing_id",
            body_resource="thing_id",
        )
