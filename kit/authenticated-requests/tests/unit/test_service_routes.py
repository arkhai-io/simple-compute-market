"""The routes built from a specification, a service's handlers and its conditions."""

from __future__ import annotations

import copy
from types import ModuleType
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI

from market_authenticated_requests import (
    MatchedRequest,
    ServiceRoutes,
    ServiceRoutesError,
    handlers_named,
    install_service,
    read_specification,
)
from market_authenticated_requests.application import served_routes
from market_authenticated_requests.fixtures.shelf_service import ShelfService, load_shelf_specification

CONDITIONS = {"archive": False, "injected-time": False}


def build(*handlers: dict[str, Any], **conditions: Any) -> ServiceRoutes:
    return ServiceRoutes(load_shelf_specification(), *handlers, conditions={**CONDITIONS, **conditions})


def without(handlers: dict[str, Any], operation_id: str) -> dict[str, Any]:
    return {name: handler for name, handler in handlers.items() if name != operation_id}


def test_an_operation_with_no_handler_is_refused_whether_or_not_it_is_served() -> None:
    handlers = ShelfService().handlers()

    with pytest.raises(ServiceRoutesError, match="no handler: read_item"):
        build(without(handlers, "read_item"))
    with pytest.raises(ServiceRoutesError, match="no handler: read_archive"):
        build(without(handlers, "read_archive"))


def test_a_handler_with_no_operation_is_refused() -> None:
    with pytest.raises(ServiceRoutesError, match="does not declare: drop_item"):
        build({**ShelfService().handlers(), "drop_item": lambda: None})


def test_two_contributions_naming_one_operations_handler_are_refused() -> None:
    handlers = ShelfService().handlers()

    with pytest.raises(ServiceRoutesError, match="operation read_item is given two handlers"):
        build(handlers, {"read_item": handlers["read_item"]})
    assert build(without(handlers, "read_item"), {"read_item": handlers["read_item"]}).served


def module_of(name: str, **members: Any) -> ModuleType:
    """A module holding ``members``, its functions defined in it unless they say another."""

    module = ModuleType(name)
    for member, value in members.items():
        if callable(value) and value.__module__ == __name__:
            value.__module__ = name
        setattr(module, member, value)
    return module


def test_a_handler_is_the_function_a_module_defines_by_its_operations_name() -> None:
    def read_item() -> None: ...
    def list_items() -> None: ...
    def helper() -> None: ...

    items = module_of("items", read_item=read_item, helper=helper, create_item="a value")
    shelf = module_of("shelf", list_items=list_items, read_item=read_item)

    assert handlers_named(load_shelf_specification(), items, shelf) == {
        "read_item": read_item,
        "list_items": list_items,
    }


def test_a_renamed_handler_is_refused_by_its_operation() -> None:
    handlers = ShelfService().handlers()

    def get_item() -> None: ...

    with pytest.raises(ServiceRoutesError, match="no handler: read_item"):
        build(
            without(handlers, "read_item"),
            handlers_named(load_shelf_specification(), module_of("items", get_item=get_item)),
        )


def test_two_modules_defining_one_operations_handler_are_refused() -> None:
    def defined(name: str) -> ModuleType:
        def read_item() -> None: ...

        return module_of(name, read_item=read_item)

    with pytest.raises(ServiceRoutesError, match="read_item is given two handlers, by items and shelf"):
        handlers_named(load_shelf_specification(), defined("items"), defined("shelf"))


def test_every_condition_and_no_other_is_stated() -> None:
    specification, handlers = load_shelf_specification(), ShelfService().handlers()

    with pytest.raises(ServiceRoutesError, match="does not state: injected-time"):
        ServiceRoutes(specification, handlers, conditions={"archive": True})
    with pytest.raises(ServiceRoutesError, match="does not declare: rfqs"):
        build(handlers, rfqs=True)
    with pytest.raises(ServiceRoutesError, match="condition archive is stated as None"):
        build(handlers, archive=None)


def test_an_operation_is_served_where_its_condition_holds() -> None:
    def served(**conditions: bool) -> set[str]:
        return {operation.operation_id for operation in build(ShelfService().handlers(), **conditions).served}

    assert "read_archive" not in served() and "set_time" not in served()
    assert served(archive=True) - served() == {"read_archive"}


def routes_of(*paths: str) -> ServiceRoutes:
    """A service of one unsigned read at each of ``paths``."""

    document = copy.deepcopy(dict(load_shelf_specification().document))
    document["x-scm-service"]["conditions"] = {}
    document["paths"] = {
        path: {"get": {"operationId": f"read_{index}", "x-scm-operation": {"access": "unsigned"}, "responses": {}}}
        for index, path in enumerate(paths)
    }
    handlers = {f"read_{index}": lambda: None for index in range(len(paths))}
    return ServiceRoutes(read_specification(document), handlers, conditions={})


@pytest.mark.parametrize("order", [1, -1])
@pytest.mark.parametrize(
    "paths",
    [["/listings/search", "/listings/{listing_id}"], ["/{a}/b/c", "/{a}/{b}/c", "/{a}/{b}/{c}"]],
)
def test_the_more_literal_path_is_matched_first_in_either_order_of_declaration(paths: list[str], order: int) -> None:
    app = FastAPI()
    routes_of(*paths[::order]).mount(app)

    assert [route.path for route in served_routes(app) if route.path in paths] == paths


@pytest.mark.parametrize(
    ("first", "second"),
    [("/a/{x}/c", "/a/b/{y}"), ("/a/{x}", "/a/{y}"), ("/{x}/b/{z}", "/a/{y}/{z}")],
)
def test_two_paths_neither_of_which_is_the_more_literal_are_refused(first: str, second: str) -> None:
    with pytest.raises(ServiceRoutesError) as refused:
        routes_of(first, second)
    assert f"GET {first} and {second} could match one request" in str(refused.value)


def test_paths_no_one_request_matches_are_not_compared() -> None:
    assert routes_of("/a/{x}/c", "/b/{x}/{y}", "/a/{x}", "/a/b/d/{y}").served


def search_beside_read(*, read_when: str | None) -> ServiceRoutes:
    """A search served when ``archive`` holds, beside a read whose path also matches it."""

    def read(operation_id: str, served_when: str | None) -> dict[str, Any]:
        declared = {"access": "unsigned", **({"served_when": served_when} if served_when else {})}
        responses = {"404": {"description": "not served"}}
        return {"get": {"operationId": operation_id, "x-scm-operation": declared, "responses": responses}}

    conditions = {"archive"} | ({read_when} if read_when else set())
    document = copy.deepcopy(dict(load_shelf_specification().document))
    document["x-scm-service"]["conditions"] = {name: "stated by the test" for name in conditions}
    document["paths"] = {"/a/{x}": read("read", read_when), "/a/search": read("search", "archive")}
    handlers = {"search": lambda: None, "read": lambda: None}
    return ServiceRoutes(read_specification(document), handlers, conditions=dict.fromkeys(conditions, True))


@pytest.mark.parametrize("read_when", [None, "injected-time"])
def test_a_conditional_path_another_operation_would_answer_is_refused(read_when: str | None) -> None:
    with pytest.raises(ServiceRoutesError, match=r"GET /a/search is served when archive, and /a/\{x\} would answer"):
        search_beside_read(read_when=read_when)


def test_overlapping_paths_under_one_condition_are_served_together() -> None:
    assert len(search_beside_read(read_when="archive").served) == 2


def test_a_route_the_specification_does_not_declare_is_refused() -> None:
    app = FastAPI()
    app.add_api_route("/extra", lambda: None, methods=["POST"])

    with pytest.raises(ServiceRoutesError, match="does not declare: POST /extra"):
        install_service(app, build(ShelfService().handlers()), admission=None)


def test_an_undeclared_route_of_an_included_router_is_refused_by_its_whole_path() -> None:
    router = APIRouter()
    router.add_api_route("/extra", lambda: None, methods=["POST"])
    app = FastAPI()
    app.include_router(router, prefix="/api")

    with pytest.raises(ServiceRoutesError, match="does not declare: POST /api/extra"):
        install_service(app, build(ShelfService().handlers()), admission=None)


def test_unsigned_routes_are_named_by_method_and_path() -> None:
    routes = build(ShelfService().handlers())

    assert routes.unauthenticated("GET", "/items") and not routes.unauthenticated("POST", "/items")
    assert routes.unauthenticated("GET", "/docs")


def test_a_matched_request_is_bound_by_its_operations_declaration() -> None:
    routes = build(ShelfService().handlers())

    binding = routes.bind(
        MatchedRequest("GET", "/shelves/entry", {}, "?shelf=s&item=gpu%20%28east%29", b"")
    )

    assert (binding.operation, binding.resource) == ("shelf.entry.read", "s/gpu%20%28east%29")  # type: ignore[union-attr]
