"""What is incompatible in how an operation is called, and the version a break takes."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

import pytest

from openapi_build.compare import admits_a_break, differences
from tests.fixtures.orders import Edit, edited, operation, orders_document


def _nothing(old: object, new: object) -> list[dict[str, Any]]:
    """oasdiff left out: what a test finds with this is found without it."""

    return []


@pytest.mark.parametrize(("edit", "difference"), [
    (lambda d: d["paths"]["/orders/{order}"].pop("patch"), "operation change_order: removed"),
    (lambda d: operation(d, "list_orders").update(operationId="all_orders"), "operation list_orders: removed, or given"),
    (lambda d: d["paths"].update({"/filed": d["paths"].pop("/orders")}),
     'operation list_orders: path was "/orders", and is "/filed"'),
    (lambda d: d["paths"]["/orders"].update(put=d["paths"]["/orders"].pop("post")),
     'operation place_order: method was "POST", and is "PUT"'),
    (lambda d: operation(d, "read_order")["security"].remove({}), "operation read_order: security was "),
    (lambda d: d["components"]["securitySchemes"]["customer_key"].update(name="X-Key"),
     "operation read_order: security was "),
    (lambda d: d.update(security=[{"customer_key": []}]), "operation list_orders: security was [], and is "),
], ids=["removed", "renamed", "path", "method", "a key required", "another key", "a key for every operation"])
def test_each_change_of_how_an_operation_is_called_is_incompatible(edit: Edit, difference: str) -> None:
    found = differences(orders_document(), edited(edit), _nothing)

    assert any(each.startswith(difference) for each in found), found


@pytest.mark.parametrize("edit", [
    lambda d: operation(d, "read_order")["security"].reverse(),
    lambda d: d["components"]["securitySchemes"]["customer_key"].update(description="A key."),
    lambda d: d["paths"]["/orders"].update({"x-owner": {"team": "another"}}),
], ids=["keys in another order", "a key described", "a path's own extension"])
def test_the_same_call_stated_otherwise_is_no_difference(edit: Edit) -> None:
    old = edited(lambda d: d["paths"]["/orders"].update({"x-owner": {"team": "one"}}))
    new = copy.deepcopy(old)
    edit(new)

    assert differences(old, new, _nothing) == []


def test_another_way_of_writing_a_query_list_is_a_break() -> None:
    limit = {"name": "limit", "in": "query", "schema": {"type": "array", "items": {"type": "string"}}}
    old = edited(lambda d: operation(d, "list_orders").update(parameters=[limit]))
    new = copy.deepcopy(old)
    written = operation(new, "list_orders")["parameters"][0]
    written.update(style="form", explode=True)

    assert differences(old, new, _nothing) == []
    written.update(explode=False)
    assert differences(old, new, _nothing) == [
        "operation list_orders: query parameter limit was written in the style form, exploded, "
        "and is written in the style form, joined"]


def test_a_parameter_stated_as_a_media_types_is_written_otherwise() -> None:
    schema = {"type": "string"}
    old, new = (edited(lambda d: operation(d, "list_orders").update(parameters=[{"name": "sort", "in": "query", **stated}]))
                for stated in ({"schema": schema}, {"content": {"application/json": {"schema": schema}}}))

    assert differences(new, new, _nothing) == []
    assert differences(old, new, _nothing) == [
        "operation list_orders: query parameter sort was written in the style form, exploded, "
        "and is written as application/json"]


@pytest.mark.parametrize("reference", [
    "#/paths/~1orders~1{order}/parameters/0", "#/paths/~1orders~1%7Border%7D/parameters/0"])
def test_a_reference_into_a_list_or_percent_encoded_is_followed(reference: str) -> None:
    document = edited(lambda d: d["components"]["parameters"].update(Order={"$ref": reference}))
    operation(document, "read_order")["parameters"] = [{"$ref": "#/components/parameters/Order"}]

    assert differences(document, document, _nothing) == []


@pytest.mark.parametrize(("identifier", "level", "breaks"), [
    ("response-required-property-removed", 3, True),
    ("request-parameter-pattern-added", 2, True),
    ("response-optional-property-added", 1, False),
    ("response-optional-property-removed", 1, True),
    ("response-non-success-status-removed", 1, True),
    ("request-property-default-value-changed", 1, True),
    ("api-path-removed-without-deprecation", 3, False),
], ids=["breaking", "a warning", "reported", "an answer's field", "a refusal", "a default", "judged elsewhere"])
def test_which_of_oasdiffs_changes_are_incompatible(identifier: str, level: int, breaks: bool) -> None:
    def changelog(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[dict[str, Any]]:
        return [{"id": identifier, "level": level, "operationId": "read_order", "text": "changed"}]

    found = differences(orders_document(), orders_document(), changelog)

    assert found == (["operation read_order: changed"] if breaks else [])


@pytest.mark.parametrize(("old", "new", "admits"), [
    ((0, 1, 0), (0, 1, 9), False),
    ((0, 1, 0), (0, 2, 0), True),
    ((0, 2, 0), (0, 1, 0), False),
    ((0, 9, 0), (1, 0, 0), True),
    ((1, 2, 0), (1, 3, 0), False),
    ((1, 2, 0), (2, 0, 0), True),
])
def test_the_version_a_break_takes(old: tuple[int, int, int], new: tuple[int, int, int], admits: bool) -> None:
    assert admits_a_break(old, new) is admits
