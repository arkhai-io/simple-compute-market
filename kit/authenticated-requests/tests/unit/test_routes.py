from __future__ import annotations

import pytest
from market_identity import ExactRetry

from market_authenticated_requests import (
    DOCUMENTATION_PATHS,
    PublicBinding,
    ResourceUnbound,
    RouteBinding,
    RouteNotServed,
    Unauthenticated,
    body_resource,
    fixed_resource,
)


def test_a_binding_without_a_resolution_is_refused_naming_its_operation() -> None:
    with pytest.raises(TypeError, match="item_set declares no exact-retry resolution"):
        RouteBinding("item_set", "a", frozenset({"seller"}), None)  # type: ignore[arg-type]


def test_a_binding_of_an_empty_resource_is_refused_where_it_is_declared() -> None:
    with pytest.raises(ValueError, match="binds None"):
        RouteBinding("item_publish", "", frozenset({"seller"}), ExactRetry.RECORDED)
    assert RouteBinding("item_publish", None, frozenset({"seller"}), ExactRetry.RECORDED).resource is None
    with pytest.raises(ValueError, match="names its object"):
        fixed_resource("")


def test_a_binding_admitting_no_role_is_refused() -> None:
    with pytest.raises(ValueError, match="admits no role"):
        RouteBinding("item_set", "a", frozenset(), ExactRetry.RECORDED)


def test_a_path_served_under_other_methods_is_a_405_naming_them() -> None:
    assert RouteNotServed().status_code == 404
    assert RouteNotServed(allowed_methods=["POST", "GET"]).status_code == 405
    assert RouteNotServed(allowed_methods=["POST", "GET"]).allowed_methods == ("GET", "POST")


def test_the_unauthenticated_marks_carry_the_openapi_document_by_default() -> None:
    marks = Unauthenticated.of("/health")

    assert marks.marks("/health") and all(marks.marks(path) for path in DOCUMENTATION_PATHS)
    assert not Unauthenticated.of("/health", documentation=False).marks("/openapi.json")


def test_a_public_route_binds_its_operation() -> None:
    assert PublicBinding("toy.descriptor.read").operation == "toy.descriptor.read"
    with pytest.raises(ValueError, match="operation"):
        PublicBinding("")


def test_a_body_resource_is_the_member_its_keys_name() -> None:
    assert body_resource("listing_id")({}, b'{"listing_id": "lst-1"}') == "lst-1"
    assert body_resource("deal_ref", "id")({}, b'{"deal_ref": {"id": "d-1"}}') == "d-1"


@pytest.mark.parametrize("body", [b"", b"not json", b"[]", b'{"listing_id": ""}', b'{"listing_id": 5}', b"{}"])
def test_a_body_naming_no_resource_is_unbound(body: bytes) -> None:
    with pytest.raises(ResourceUnbound, match="names no listing_id"):
        body_resource("listing_id")({}, body)
