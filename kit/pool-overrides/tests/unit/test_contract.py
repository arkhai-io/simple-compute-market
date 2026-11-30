"""The route contract binds every request unambiguously and declares each operation."""

from __future__ import annotations

import pytest
from market_identity import EMPTY_BODY, ExactRetry

from market_pool_overrides import (
    POOL_OVERRIDE_ROUTES,
    PoolOverrideContractError,
    pool_override_contract,
)
from market_pool_overrides.contract import address_resource

BODY = {"site_id": "site/a", "pool_id": "gpu?x=1&y=%", "offering_mode": "vm", "terms": {}}


def test_a_write_binds_its_body_and_its_encoded_address():
    contract = pool_override_contract("PUT", [], BODY)

    assert contract.operation == "admin_put_pool_override"
    assert contract.resource == "site%2Fa/gpu%3Fx%3D1%26y%3D%25/vm"
    assert contract.body == BODY


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (("a/b", "c", "vm"), ("a", "b/c", "vm")),
        (("a", "b%2Fc", "vm"), ("a", "b/c", "vm")),
        (("a", "b", "vm/x"), ("a", "b/vm", "x")),
    ],
)
def test_address_resources_are_injective(first, second):
    assert address_resource(*first) != address_resource(*second)


def test_a_delete_binds_its_query_and_signs_no_body():
    contract = pool_override_contract(
        "DELETE", [("site_id", "a"), ("pool_id", "gpu"), ("offering_mode", "vm")], EMPTY_BODY
    )

    assert (contract.operation, contract.resource) == ("admin_delete_pool_override", "a/gpu/vm")
    assert contract.body is EMPTY_BODY


def test_a_single_read_binds_the_address_its_query_names():
    contract = pool_override_contract(
        "GET", [("offering_mode", "vm"), ("pool_id", "gpu"), ("site_id", "a/b")], EMPTY_BODY
    )

    assert (contract.operation, contract.resource) == ("admin_get_pool_override", "a%2Fb/gpu/vm")


@pytest.mark.parametrize(
    "query",
    [[], [("site_id", "a/b")], [("site_id", "a"), ("pool_id", "gpu")]],
)
def test_the_list_read_has_no_target_and_its_filters_stay_in_the_query(query):
    contract = pool_override_contract("GET", query, EMPTY_BODY)

    assert (contract.operation, contract.resource) == ("admin_list_pool_overrides", None)


def test_every_operation_declares_its_exact_retry_resolution_and_target():
    declared = {
        operation: (route.method, route.roles, route.exact_retry, route.has_target)
        for operation, route in POOL_OVERRIDE_ROUTES.items()
    }

    assert declared == {
        "admin_put_pool_override": ("PUT", frozenset({"admin"}), ExactRetry.RECORDED, True),
        "admin_delete_pool_override": ("DELETE", frozenset({"admin"}), ExactRetry.RECORDED, True),
        "admin_get_pool_override": ("GET", frozenset({"admin"}), ExactRetry.RERUN, True),
        "admin_list_pool_overrides": ("GET", frozenset({"admin"}), ExactRetry.RERUN, False),
    }


def test_a_bound_request_names_its_declaration_and_states_a_resource_exactly_when_it_has_a_target():
    for method, query, body in [
        ("PUT", [], BODY),
        ("DELETE", [("site_id", "a"), ("pool_id", "gpu"), ("offering_mode", "vm")], EMPTY_BODY),
        ("GET", [("site_id", "a"), ("pool_id", "gpu"), ("offering_mode", "vm")], EMPTY_BODY),
        ("GET", [], EMPTY_BODY),
    ]:
        contract = pool_override_contract(method, query, body)
        assert contract.route.method == method
        assert (contract.resource is not None) == contract.route.has_target


@pytest.mark.parametrize(
    ("method", "query", "body"),
    [
        ("GET", [("pool_id", "gpu")], EMPTY_BODY),
        ("GET", [("site_id", "a"), ("offering_mode", "vm")], EMPTY_BODY),
        ("GET", [("site_id", "a"), ("site_id", "b")], EMPTY_BODY),
        ("GET", [("site_id", "a"), ("limit", "5")], EMPTY_BODY),
        ("DELETE", [("site_id", "a"), ("pool_id", "gpu")], EMPTY_BODY),
        ("PUT", [], ["not", "an", "object"]),
        ("PUT", [], {"site_id": "a", "pool_id": "gpu"}),
        ("PUT", [], {"site_id": "", "pool_id": "gpu", "offering_mode": "vm"}),
        ("POST", [], {}),
    ],
)
def test_an_unbindable_request_is_refused(method, query, body):
    with pytest.raises(PoolOverrideContractError):
        pool_override_contract(method, query, body)
