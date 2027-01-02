"""The reader of a service's specification, over altered copies of the shelf service's."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest
from market_identity import ExactRetry

from market_authenticated_requests import Access, Operation, SpecificationError, read_specification
from market_authenticated_requests.fixtures.shelf_service import load_shelf_specification

Document = dict[str, Any]


def altered(change: Callable[[Document], Any]) -> Document:
    document = copy.deepcopy(dict(load_shelf_specification().document))
    change(document)
    return document


def operation(document: Document, method: str, path: str) -> dict[str, Any]:
    stated: dict[str, Any] = document["paths"][path][method]
    return stated


def declaration(document: Document, method: str = "post", path: str = "/items") -> dict[str, Any]:
    stated: dict[str, Any] = operation(document, method, path)["x-scm-operation"]
    return stated


def read(operation_id: str) -> Operation:
    (found,) = [each for each in load_shelf_specification().operations if each.operation_id == operation_id]
    return found


def test_a_signed_operation_is_read_whole() -> None:
    entry = read("read_shelf_entry")

    assert (entry.method, entry.path, entry.access) == ("GET", "/shelves/entry", Access.SIGNED)
    assert entry.signed_operation == "shelf.entry.read"
    assert entry.roles == {"seller"}
    assert entry.resource is not None and entry.resource.percent_encode
    assert entry.exact_retry is ExactRetry.RERUN
    assert entry.served_when is None


def test_a_public_and_an_unsigned_operation_state_no_admission_of_their_own() -> None:
    public, unsigned = read("describe_search"), read("list_items")

    assert (public.access, public.signed_operation) == (Access.PUBLIC, "search.describe")
    assert (unsigned.access, unsigned.signed_operation) == (Access.UNSIGNED, None)
    for each in (public, unsigned):
        assert (each.roles, each.resource, each.exact_retry) == (frozenset(), None, None)


def test_conditions_security_and_the_success_status_are_read() -> None:
    specification = load_shelf_specification()

    assert set(specification.conditions) == {"archive", "injected-time"}
    assert read("read_archive").served_when == "archive"
    assert read("read_item").security == (frozenset({"read_key"}), frozenset())
    assert read("create_item").success_status == 201


def test_the_documents_security_is_an_operations_that_states_none() -> None:
    document = altered(lambda document: document.update(security=[{"read_key": []}]))
    by_id = {each.operation_id: each for each in read_specification(document).operations}

    assert by_id["create_item"].security == (frozenset({"read_key"}),)
    assert by_id["read_item"].security == (frozenset({"read_key"}), frozenset())


def move(document: Document, path: str, to: str) -> None:
    document["paths"][to] = document["paths"].pop(path)


REFUSALS: dict[str, tuple[Callable[[Document], Any], str]] = {
    # The document's own declaration.
    "no service extension": (lambda d: d.pop("x-scm-service"), "x-scm-service is missing"),
    "no version": (lambda d: d["x-scm-service"].pop("version"), "x-scm-service.version is None, not '1'"),
    "another version": (lambda d: d["x-scm-service"].update(version="2"), "x-scm-service.version is '2', not '1'"),
    "another request profile": (
        lambda d: d["x-scm-service"].update(request_profile="v4"), "x-scm-service.request_profile is 'v4'"),
    "another response profile": (
        lambda d: d["x-scm-service"].update(response_profile="v4"), "x-scm-service.response_profile is 'v4'"),
    "an unknown service field": (
        lambda d: d["x-scm-service"].update(audience="x"), "x-scm-service.audience is unknown"),
    "conditions that are a list": (
        lambda d: d["x-scm-service"].update(conditions=["archive"]), "x-scm-service.conditions is not an object"),
    "a condition with no description": (
        lambda d: d["x-scm-service"]["conditions"].update(archive=""), "conditions.archive has no name or no description"),
    "a condition with no name": (
        lambda d: d["x-scm-service"]["conditions"].update({"": "Nameless."}), "conditions. has no name or no description"),
    "a condition no operation names": (
        lambda d: d["x-scm-service"]["conditions"].update(rfqs="RFQs."), "no operation is served under 'rfqs'"),
    # One operation's declaration.
    "no operationId": (lambda d: operation(d, "post", "/items").pop("operationId"), "POST /items: operationId is missing"),
    "an operationId given twice": (
        lambda d: operation(d, "post", "/items").update(operationId="list_items"),
        "operation list_items: operationId is given to GET /items and to POST /items"),
    "no declaration": (
        lambda d: operation(d, "post", "/items").pop("x-scm-operation"), "operation create_item: x-scm-operation is missing"),
    "no access": (lambda d: declaration(d).pop("access"), "operation create_item: x-scm-operation.access is missing"),
    "an unknown access": (
        lambda d: declaration(d).update(access="open"), "create_item: x-scm-operation.access is 'open'"),
    "no signed operation": (
        lambda d: declaration(d).pop("signed_operation"), "create_item: x-scm-operation.signed_operation is missing"),
    "a signed operation no signature can cover": (
        lambda d: declaration(d).update(signed_operation="item create"), "create_item: x-scm-operation.signed_operation is 'item create'"),
    "no roles": (lambda d: declaration(d).pop("roles"), "create_item: x-scm-operation.roles is missing"),
    "an empty list of roles": (lambda d: declaration(d).update(roles=[]), "create_item: x-scm-operation.roles names no role"),
    "no resource": (lambda d: declaration(d).pop("resource"), "create_item: x-scm-operation.resource is missing"),
    "no exact retry": (
        lambda d: declaration(d).pop("exact_retry"), "create_item: x-scm-operation.exact_retry is missing"),
    "an unknown exact retry": (
        lambda d: declaration(d).update(exact_retry="once"), "create_item: x-scm-operation.exact_retry is 'once'"),
    "an unknown field": (lambda d: declaration(d).update(audience="x"), "create_item: x-scm-operation.audience is unknown"),
    "a public operation with a resource": (
        lambda d: declaration(d, "get", "/items/search").update(resource=None),
        "describe_search: x-scm-operation.resource contradicts 'public' access"),
    "an unsigned operation with a signed name": (
        lambda d: declaration(d, "get", "/items").update(signed_operation="item.list"),
        "list_items: x-scm-operation.signed_operation contradicts 'unsigned' access"),
    # Its resource.
    "a resource that is text": (
        lambda d: declaration(d).update(resource="{$request.body#/item}"), "create_item: x-scm-operation.resource is neither"),
    "a resource with an unknown field": (
        lambda d: declaration(d)["resource"].update(encode=True), "create_item: x-scm-operation.resource has the unknown field encode"),
    "a percent_encode that is text": (
        lambda d: declaration(d)["resource"].update(percent_encode="yes"), "create_item: x-scm-operation.resource has percent_encode 'yes'"),
    "a resource that is not a template": (
        lambda d: declaration(d)["resource"].update(value="{item}"), "create_item: x-scm-operation.resource is not a template"),
    "a path value the path does not have": (
        lambda d: declaration(d)["resource"].update(value="{$request.path.item}"),
        r"create_item: x-scm-operation.resource reads \$request.path.item"),
    "a query value the operation does not take": (
        lambda d: declaration(d)["resource"].update(value="{$request.query.item}"),
        r"create_item: x-scm-operation.resource reads \$request.query.item"),
    "a body value where there is no body": (
        lambda d: operation(d, "post", "/items").pop("requestBody"),
        r"create_item: x-scm-operation.resource reads \$request.body#/item"),
    # Its condition and keys.
    "an undeclared condition": (
        lambda d: declaration(d, "get", "/archive").update(served_when="archives"),
        "read_archive: x-scm-operation.served_when names 'archives'"),
    "a conditional operation with no 404": (
        lambda d: operation(d, "get", "/archive")["responses"].pop("404"), "read_archive: responses declares no 404"),
    "an undeclared key": (
        lambda d: operation(d, "post", "/items").update(security=[{"write_key": []}]), "create_item: security names 'write_key'"),
    # Its path.
    "a trailing slash": (lambda d: move(d, "/archive", "/archive/"), "read_archive: path /archive/ has a trailing slash"),
    "a segment of text and a parameter": (
        lambda d: move(d, "/archive", "/archive/v{n}"), r"read_archive: path /archive/v\{n\} has a segment 'v\{n\}'"),
    "a parameter with a converter": (
        lambda d: move(d, "/archive", "/archive/{n:path}"), r"read_archive: path /archive/\{n:path\} has a segment '\{n:path\}'"),
    "an empty segment": (lambda d: move(d, "/archive", "/a//b"), "read_archive: path /a//b has a segment ''"),
    "a path kept elsewhere": (lambda d: d["paths"].update({"/x": {"$ref": "#/x"}}), "path /x: \\$ref is not read"),
}


@pytest.mark.parametrize("name", REFUSALS)
def test_a_faulty_document_is_refused_naming_the_operation_and_the_field(name: str) -> None:
    change, message = REFUSALS[name]

    with pytest.raises(SpecificationError, match=message):
        read_specification(altered(change))
