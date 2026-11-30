"""Resolving a request against the site's route table, and why it fails.

The admission core answers a request by what the table resolves it to: a binding
of the route's operation, resource, roles and exact-retry resolution, or the
failure naming why no route binds it. These tests hold each case; the core's
answers to them are asserted in the integration tests.
"""

from __future__ import annotations

import re

import pytest
from market_authenticated_requests import ResourceUnbound, RouteBinding, RouteNotServed
from market_identity import ExactRetry
from market_site import auth as server_auth

TABLE = server_auth.SiteRouteTable(server_auth.CAPACITY_ROUTE_CONTRACTS)


def test_a_path_no_contract_names_is_not_found():
    with pytest.raises(RouteNotServed) as not_served:
        server_auth.resolve_site_route("GET", "/api/v1/capacity/not-a-route")
    assert not_served.value.status_code == 404
    assert not_served.value.allowed_methods == ()


def test_a_known_path_under_another_method_names_the_methods_served_there():
    with pytest.raises(RouteNotServed) as not_served:
        TABLE.resolve("DELETE", "/api/v1/capacity/reservations", b"")
    assert not_served.value.status_code == 405
    assert not_served.value.allowed_methods == ("GET", "POST")


@pytest.mark.parametrize(
    "body",
    (
        b'{"capacity_reservation_id": ""}',
        b'{"capacity_reservation_id": 7}',
        b'{"failure_reason": "operator"}',
        b'["capacity_reservation_id"]',
        b"not json",
        b"",
    ),
    ids=("empty", "not-a-string", "absent", "not-an-object", "not-json", "no-body"),
)
def test_a_body_that_names_no_resource_leaves_the_route_unbound(body: bytes):
    with pytest.raises(ResourceUnbound) as unbound:
        TABLE.resolve("POST", "/api/v1/capacity/releases", body)
    assert "capacity_reservation_id" in unbound.value.detail


def test_a_body_resource_is_the_field_its_body_names():
    binding = TABLE.resolve("POST", "/api/v1/capacity/releases", b'{"capacity_reservation_id": "reservation-1"}')
    assert binding == RouteBinding(
        operation="capacity_release",
        resource="reservation-1",
        roles=frozenset({"seller", server_auth.ADMIN_ROLE}),
        exact_retry=ExactRetry.RERUN,
    )


def test_a_path_resource_is_its_capture():
    binding = TABLE.resolve("POST", "/api/v1/capacity/reservations/reservation-1/commit", b"{}")
    assert (binding.operation, binding.resource) == ("capacity_commit", "reservation-1")


def test_a_route_with_no_target_binds_no_resource_whatever_its_body():
    binding = TABLE.resolve("POST", "/api/v1/capacity/reservations", b'{"capacity_reservation_id": "reservation-1"}')
    assert (binding.operation, binding.resource) == ("capacity_reserve", None)


def test_the_first_contract_matching_method_and_path_decides():
    """A later contract never claims what an earlier one matched."""
    first = server_auth.SiteRouteContract(
        method="GET",
        pattern=re.compile(r"/things/latest"),
        operation="things_latest",
        allowed_roles=frozenset({"seller"}),
        exact_retry=ExactRetry.RERUN,
    )
    second = server_auth.SiteRouteContract(
        method="GET",
        pattern=re.compile(r"/things/(?P<thing_id>[^/]+)"),
        operation="thing_get",
        allowed_roles=frozenset({"seller"}),
        exact_retry=ExactRetry.RERUN,
        path_resource="thing_id",
    )
    binding = server_auth.SiteRouteTable((first, second)).resolve("GET", "/things/latest", b"")
    assert (binding.operation, binding.resource) == ("things_latest", None)


@pytest.mark.parametrize(
    "method,template,declared",
    (
        ("POST", "/api/v1/capacity/reservations/{capacity_reservation_id}/commit", True),
        ("GET", "/api/v1/capacity/reservations/{capacity_reservation_id}", True),
        ("GET", "/api/v1/capacity/reservations/{capacity_reservation_id}/commit", False),
        ("GET", "/api/v1/capacity/not-a-route", False),
    ),
)
def test_a_route_template_is_declared_exactly_where_a_contract_serves_it(
    method: str, template: str, declared: bool
):
    assert TABLE.declares(method, template) is declared
