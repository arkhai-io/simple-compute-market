"""The server and client halves of the capacity wire contract must agree.

`kit/site` defines the capacity paths and the roles that may call them;
`kit/site-client` signs requests against its own table of the same paths. They
cannot share one table without the router depending on its own caller, so this
asserts the duplication stays honest instead: a route added to one table and not
the other fails here, at the cheapest point, rather than as a refusal from a live
authority against a client that signed a different operation or resource.

This covers the route tables -- method, path, operation, the resource each binds,
and roles. That the signed query and body agree is proven behaviourally, by the
real client against the router under the admission core, in the integration
tests.
"""

from __future__ import annotations

import re

import pytest
from market_authenticated_requests import RouteNotServed
from market_site import auth as server_auth
from market_site import capacity_definitions as server_models
from market_site_client import client as client_contracts
from market_site_client import models as client_models

_CAPTURE = re.compile(r"\(\?P<(\w+)>\[\^/\]\+\)")


def _server_index(
    contracts: tuple[server_auth.SiteRouteContract, ...] = server_auth.CAPACITY_ROUTE_CONTRACTS,
) -> dict[tuple[str, str], server_auth.SiteRouteContract]:
    return {(contract.method, contract.pattern.pattern): contract for contract in contracts}


def _client_index(
    contracts: tuple[client_contracts.CapacityRouteContract, ...] = client_contracts.CAPACITY_ROUTE_CONTRACTS,
) -> dict[tuple[str, str], client_contracts.CapacityRouteContract]:
    return {(contract.method, contract.pattern.pattern): contract for contract in contracts}


def _path(pattern: str) -> str:
    """A path the pattern matches, each capture the value ``<name>-1``."""

    return _CAPTURE.sub(lambda capture: f"{capture.group(1)}-1", pattern)


def test_both_tables_cover_the_same_method_and_path_pairs():
    server, client = _server_index(), _client_index()
    assert server.keys() == client.keys(), (
        "capacity route tables disagree on which routes exist: "
        f"server-only={sorted(server.keys() - client.keys())} "
        f"client-only={sorted(client.keys() - server.keys())}"
    )


@pytest.mark.parametrize("method,pattern", sorted(_client_index().keys()))
def test_operation_and_resource_binding_match(method: str, pattern: str):
    """The signed fields, not just the route set.

    The operation and the resource are both signed, so a disagreement here does
    not fail as a missing route: the client signs one, the core binds another,
    and the refusal names a mismatch rather than the mapping that caused it.
    """
    server = _server_index()[(method, pattern)]
    client = _client_index()[(method, pattern)]
    assert server.operation == client.operation
    assert server.path_resource == client.path_resource
    assert server.body_resource == client.body_resource


@pytest.mark.parametrize("method,pattern", sorted(_client_index().keys()))
def test_both_halves_resolve_a_request_to_the_same_operation_and_resource(method: str, pattern: str):
    """What the client signs for a request is what the route table binds for it,
    through each half's own resolution and the server table's ordering."""

    path = _path(pattern)
    body = {"capacity_reservation_id": "reservation-1"}
    signed = client_contracts.resolve_capacity_route(method, path, body)
    binding = server_auth.SiteRouteTable(server_auth.CAPACITY_ROUTE_CONTRACTS).resolve(
        method, path, b'{"capacity_reservation_id":"reservation-1"}'
    )
    assert signed == (binding.operation, binding.resource)


def test_every_capacity_route_names_at_least_one_caller_role():
    """An empty role set is a route only `admin` could ever reach.

    Easy to reach by omission, since every contract admits `admin`, so a
    contract with no roles would look functional to an operator and refuse the
    storefront that needs it.
    """
    for contract in server_auth.CAPACITY_ROUTE_CONTRACTS:
        assert contract.allowed_roles, f"{contract.operation} names no caller role"


def test_admin_is_admitted_on_every_route_without_being_enumerated():
    """`admin` is the operator's role, for manual operation and intervention, and
    every route admits it whatever roles its contract names."""

    for contract in (*server_auth.CAPACITY_ROUTE_CONTRACTS, *server_auth.CAPACITY_DEFINITION_ROUTE_CONTRACTS):
        assert server_auth.ADMIN_ROLE in contract.roles
        assert server_auth.ADMIN_ROLE not in contract.allowed_roles


def test_an_unknown_route_is_refused_by_both_halves_rather_than_defaulted():
    with pytest.raises(RouteNotServed):
        server_auth.resolve_site_route("GET", "/api/v1/capacity/not-a-route")
    with pytest.raises(ValueError, match="no authenticated capacity contract"):
        client_contracts.resolve_capacity_route("GET", "/api/v1/capacity/not-a-route")


def test_capacity_definition_import_contracts_agree():
    """The import route is declared by both halves, outside the capacity table.

    A standalone site serves only the capacity routes, so the import contract
    is a table of its own on each side; a service hosting the ledger assembles
    it. The two must still sign the same operation and resource, and only the
    operator reaches it.
    """
    server = _server_index(server_auth.CAPACITY_DEFINITION_ROUTE_CONTRACTS)
    client = _client_index(client_contracts.CAPACITY_DEFINITION_ROUTE_CONTRACTS)
    assert server.keys() == client.keys()
    for key, contract in server.items():
        assert contract.operation == client[key].operation
        assert contract.path_resource == client[key].path_resource
        assert contract.body_resource == client[key].body_resource
        assert contract.roles == {server_auth.ADMIN_ROLE}
    assert not set(server) & set(_server_index())


@pytest.mark.parametrize(
    "name",
    [
        "CapacityDefinitionProblem",
        "CapacityDefinitionsDiff",
        "CapacityDefinitionsImportRequest",
        "CapacityDefinitionsImportResponse",
    ],
)
def test_capacity_definition_models_agree(name: str):
    """The client keeps its own copies of the import models; their schemas match."""

    assert (
        getattr(server_models, name).model_json_schema()
        == getattr(client_models, name).model_json_schema()
    )
