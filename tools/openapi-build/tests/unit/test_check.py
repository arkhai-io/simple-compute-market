"""What is refused of a specification, each refusal naming where it is."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import pytest

from openapi_build.check import check
from openapi_build.errors import Refused
from openapi_build.settings import Settings, load
from tests.fixtures.orders import (
    MAPPING,
    SPECIFICATION,
    Document,
    Edit,
    edit_specification,
    operation,
    orders_repository,
)

ORDERS = f"orders ({SPECIFICATION}): "


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return orders_repository(tmp_path)


class ShopRules:
    """Rules of a repository's own, which refuse an operation that states no owner."""

    def __init__(self) -> None:
        self.judged: list[Mapping[str, Any]] = []

    def problems(self, document: Mapping[str, Any]) -> Iterable[str]:
        self.judged.append(document)
        return ["operation place_order: states no owner"]

    def differences(self, old: Mapping[str, Any], new: Mapping[str, Any]) -> Iterable[str]:
        raise AssertionError("a check compares nothing")


def test_a_specification_a_client_can_be_made_from_passes(settings: Settings) -> None:
    report = check(settings, None)

    assert report.refusals == []
    assert report.done == "a client can be made from 1 specification."


def _renamed(**names: str) -> Edit:
    def edit(document: Document) -> None:
        for before, after in names.items():
            operation(document, before)["operationId"] = after
    return edit


def _order(document: Document) -> Document:
    members: Document = document["components"]["schemas"]["Order"]["properties"]
    return members


def _path_elsewhere(document: Document) -> None:
    document["components"]["pathItems"] = {"Orders": document["paths"]["/orders"]}
    document["paths"]["/orders"] = {"$ref": "#/components/pathItems/Orders"}


REFUSALS: dict[str, tuple[Edit, str]] = {
    "structure": (
        lambda document: operation(document, "list_orders").update(parameters=[{"name": "x"}]),
        "operation list_orders: parameters.0: "),
    "document structure": (lambda document: document.pop("info"), "document: "),
    "another version of OpenAPI": (lambda document: document.update(openapi="3.0.3"), "document: openapi: "),
    "no operationId": (
        lambda document: operation(document, "list_orders").pop("operationId"),
        "operation GET /orders: it states no operationId"),
    "one operationId twice": (_renamed(list_orders="read_order"), "read_order"),
    "camel case": (_renamed(list_orders="listOrders"), "operation listOrders: operationId is not a method name"),
    "a doubled underscore": (_renamed(list_orders="list__orders"), "operation list__orders: operationId is not"),
    "a keyword": (_renamed(list_orders="import"), "operation import: operationId is not a method name"),
    "a name another takes in TypeScript": (
        _renamed(list_orders="page_2_orders", read_order="page2_orders"),
        "operation page2_orders: operationId gives a client the method page2Orders, as page_2_orders's does"),
    "a name another takes in Python": (
        _renamed(read_order="list_orders_sync"),
        "operation list_orders_sync: operationId gives a client the method listOrdersSync, as list_orders's does"),
    "the raw form of another's in TypeScript": (
        _renamed(read_order="list_orders_raw"),
        "operation list_orders_raw: operationId gives a client the method listOrdersRaw, as list_orders's does"),
    "the request of another's in TypeScript": (
        _renamed(read_order="list_orders_request_opts"), "gives a client the method listOrdersRequestOpts, as list_orders's"),
    "a parameter a path shares": (
        lambda document: document["paths"]["/orders"].update(parameters=[{"name": "x"}]),
        "document: paths./orders.parameters.0: "),
    "a reference that leads nowhere": (
        lambda document: _order(document).update(basket={"$ref": "#/components/schemas/Basket"}),
        "document: it refers to /components/schemas/Basket, which it does not hold"),
    "a reference to another file": (
        lambda document: _order(document).update(basket={"$ref": "baskets.json#/Basket"}),
        "document: it refers to baskets.json#/Basket, which it does not hold"),
    "a path that refers to itself": (
        lambda document: document["paths"].update({"/orders": {"$ref": "#/paths/~1orders"}}),
        "document: it cannot be followed to its end: RecursionError"),
    "an operation of a path stated elsewhere": (
        lambda document: (_path_elsewhere(document), document["components"]["pathItems"]["Orders"]["get"].pop("operationId")),
        "operation GET /orders: it states no operationId"),
}


@pytest.mark.parametrize("refusal", list(REFUSALS))
def test_each_refusal_names_the_specification_the_operation_and_the_field(settings: Settings, refusal: str) -> None:
    edit, expected = REFUSALS[refusal]
    edit_specification(settings.root, edit)

    found = check(settings, None).refusals

    assert found and all(each.startswith(ORDERS) for each in found)
    assert any(expected in each for each in found), found


@pytest.mark.parametrize("edit", [
    lambda document: document["paths"]["/orders"].update({"x-owner": {"team": "a"}}),
    lambda document: document["paths"].update({"x-owners": ["a", "b"]}),
    _path_elsewhere,
], ids=["a path's extension", "an extension of the paths", "a path stated elsewhere"])
def test_what_openapi_admits_beside_an_operation_is_admitted(settings: Settings, edit: Edit) -> None:
    edit_specification(settings.root, edit)

    assert check(settings, None).refusals == []


def test_a_mapping_that_outlives_its_schema_is_refused(settings: Settings) -> None:
    (settings.root / MAPPING).write_text('[classes]\nLost = "orders_service.lines.Line"\n', encoding="utf-8")

    assert check(settings, None).refusals == [f"{ORDERS}{MAPPING}: Lost is no schema of the specification"]


@pytest.mark.parametrize(("text", "says"), [
    (None, "it cannot be read: "), ("[classes", "it cannot be read: "),
    ('[clases]\nLine = "a.Line"\n', "it states clases, and may state the table classes alone"),
    ("classes = 1\n", "classes is not a table"), ("[classes]\nLine = 1\n", "classes is not a table"),
])
def test_a_mapping_that_cannot_be_read_is_a_problem_of_its_service(
        settings: Settings, text: str | None, says: str) -> None:
    if text is None:
        (settings.root / MAPPING).unlink()
    else:
        (settings.root / MAPPING).write_text(text, encoding="utf-8")
    edit_specification(settings.root, _renamed(list_orders="listOrders"))

    (named, refusal) = check(settings, None).refusals

    assert named.startswith(f"{ORDERS}operation listOrders: ")
    assert refusal.startswith(f"{ORDERS}{MAPPING}: {says}")


def test_an_absent_or_unreadable_specification_is_named(settings: Settings) -> None:
    (settings.root / SPECIFICATION).write_text("{", encoding="utf-8")
    (unreadable,) = check(settings, None).refusals
    (settings.root / SPECIFICATION).unlink()

    assert unreadable.startswith(f"{ORDERS}it is not JSON")
    assert check(settings, None).refusals == [f"{ORDERS}it does not exist"]
    (settings.root / SPECIFICATION).mkdir()
    assert check(settings, None).refusals == [f"{ORDERS}it cannot be read: Is a directory"]


def test_a_repositorys_own_rules_are_reported_under_the_specifications_name(settings: Settings) -> None:
    assert check(settings, ShopRules()).refusals == [f"{ORDERS}operation place_order: states no owner"]


def test_rules_that_fail_on_a_specification_are_a_problem_of_it_beside_the_tools_own(settings: Settings) -> None:
    class Failing(ShopRules):
        def problems(self, document: Mapping[str, Any]) -> Iterable[str]:
            raise Refused("the rules module shop_rules failed")

    edit_specification(settings.root, _renamed(list_orders="listOrders"))

    assert check(settings, Failing()).refusals == [
        f"{ORDERS}operation listOrders: operationId is not a method name in snake case",
        f"{ORDERS}the rules module shop_rules failed"]


def test_a_repositorys_own_rules_judge_only_a_document_whose_structure_holds(settings: Settings) -> None:
    edit_specification(settings.root, lambda document: document.pop("info"))
    rules = ShopRules()

    assert check(settings, rules).refusals
    assert rules.judged == []


def test_a_test_clients_specification_is_not_checked(settings: Settings) -> None:
    (settings.root / "clients/orders/tests/prices.json").write_text("{", encoding="utf-8")

    assert check(settings, ShopRules()).refusals == [f"{ORDERS}operation place_order: states no owner"]
    assert load(settings.root / "openapi-build.toml").test_clients
