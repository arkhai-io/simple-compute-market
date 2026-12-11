"""The route table this service authenticates, assembled from every owner.

The service hosts routes several owners declare: the compute family's, the site
capacity authority's, the resource-pool authority's, the Ansible
implementation's host import, and each domain adapter's. Each owner keeps its
route contracts in its own package, and its typed client signs from them; this
module assembles them into the one table the admission core reads, so the two
sides use the same contract data and cannot diverge.

A site contract admits ``admin`` on every route through its own rule rather than
by naming it, so it is translated here into a contract that names its roles,
keeping its exact-retry declaration.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from compute_provisioning_ansible.host_import import HOST_IMPORT_ROUTES
from compute_provisioning_contracts import (
    ProvisioningRouteContract,
    ProvisioningRouteMethodNotAllowed,
    ProvisioningRouteNotFound,
    ProvisioningRouteResourceUnbound,
    ProvisioningRouteTable,
    assemble_provisioning_route_table,
)
from market_authenticated_requests import ResourceUnbound, RouteBinding, RouteNotServed
from market_resource_pools_contracts import RESOURCE_POOL_ROUTES
from market_site.auth import (
    ADMIN_ROLE,
    CAPACITY_DEFINITION_ROUTE_CONTRACTS,
    CAPACITY_ROUTE_CONTRACTS,
    SiteRouteContract,
)


def site_route_contracts(
    contracts: Sequence[SiteRouteContract],
) -> tuple[ProvisioningRouteContract, ...]:
    """The site's contracts with their roles named, ``admin`` among them."""

    return tuple(
        ProvisioningRouteContract(
            contract.method,
            contract.pattern,
            contract.operation,
            body_resource=contract.body_resource,
            path_resource=contract.path_resource,
            roles=tuple(sorted(contract.allowed_roles - {ADMIN_ROLE})) + (ADMIN_ROLE,),
            exact_retry=contract.exact_retry,
        )
        for contract in contracts
    )


def assemble_service_route_table(
    *domain_declarations: Iterable[ProvisioningRouteContract | Mapping[str, Any]],
) -> ProvisioningRouteTable:
    """The family's routes, the hosted capabilities', and each domain's."""

    return assemble_provisioning_route_table(
        site_route_contracts(CAPACITY_ROUTE_CONTRACTS),
        site_route_contracts(CAPACITY_DEFINITION_ROUTE_CONTRACTS),
        RESOURCE_POOL_ROUTES,
        HOST_IMPORT_ROUTES,
        *domain_declarations,
    )


class AdmissionRouteTable:
    """The assembled table as the admission core's middleware-form table.

    A route binding its resource from the body reads it from the request's JSON
    body; a body that is not JSON names no resource, and the core refuses the
    request as unbound.
    """

    def __init__(self, table: ProvisioningRouteTable) -> None:
        self._table = table

    def resolve(self, method: str, path: str, body: bytes) -> RouteBinding:
        try:
            contract = self._table.contract(method, path)
        except ProvisioningRouteMethodNotAllowed as not_allowed:
            raise RouteNotServed(allowed_methods=not_allowed.allowed_methods) from None
        except ProvisioningRouteNotFound:
            raise RouteNotServed() from None
        matched = contract.matches(method, path)
        assert matched is not None
        try:
            resource = contract.resource(matched, _json(body) if contract.body_resource else None)
        except ProvisioningRouteResourceUnbound as unbound:
            raise ResourceUnbound(unbound.detail) from None
        return RouteBinding(
            operation=contract.operation,
            resource=resource,
            roles=frozenset(contract.allowed_roles),
            exact_retry=contract.exact_retry,
        )

    def declares(self, method: str, path_template: str) -> bool:
        return self._table.declares(method, path_template)


def _json(body: bytes) -> Any:
    try:
        return json.loads(body) if body else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


__all__ = [
    "AdmissionRouteTable",
    "assemble_service_route_table",
    "site_route_contracts",
]
