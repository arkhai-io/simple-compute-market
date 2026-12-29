"""A service's specification held to its application's routes: over routes a test states,
over a small application declaring each in turn as the services do, and over the
registry's own, read in its environment."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import replace
from importlib import resources
from pathlib import Path
from typing import Any

import pytest
from fastapi import Depends, FastAPI
from market_authenticated_requests import (
    BoundRequest,
    ContractAdmission,
    PublicAdmission,
    PublicBinding,
    ResourceUnbound,
    RouteAdmission,
    RouteBinding,
    RouteNotServed,
    Unauthenticated,
    install,
    path_resource,
    read_specification,
)
from market_identity import ExactRetry

import compare_service_routes
from api_specifications import settings
from compare_service_routes import (
    APPLICATIONS,
    DEFAULT,
    WHEELHOUSE,
    Declared,
    Probe,
    Route,
    differences,
    main,
    probes_of,
    read_routes,
    served,
)

Serving = dict[str, list[Route]]
#: The configuration each of the shelf's conditions holds in, and the default, where none does.
CONFIGURATIONS = (DEFAULT, "archive", "injected-time")


def shelf_document() -> dict[str, Any]:
    """The specification of the admission kit's fixture service."""

    return json.loads(resources.files("market_authenticated_requests.fixtures").joinpath("openapi.json").read_bytes())


def _operation(name: str) -> Any:
    return next(each for each in read_specification(shelf_document()).operations if each.operation_id == name)


def _agreeing() -> Serving:
    """The routes of a service that serves the shelf's specification to the letter."""

    document = shelf_document()
    serving: Serving = {name: [] for name in CONFIGURATIONS}
    for operation in read_specification(document).operations:
        route = Route(operation.method, operation.path, tuple(
            compare_service_routes._stated(operation, probe) for probe in probes_of(document, operation)))
        for configuration in CONFIGURATIONS:
            if operation.served_when in (None, configuration):
                serving[configuration].append(route)
    return serving


def _changed(name: str, change: Callable[[Declared], Declared]) -> Serving:
    """`_agreeing`, but what one operation's route declares for each request."""

    path, method = _operation(name).path, _operation(name).method
    return {configuration: [
        replace(route, declared=tuple(map(change, route.declared))) if (route.method, route.path) == (method, path)
        else route for route in routes] for configuration, routes in _agreeing().items()}


def test_an_application_serving_its_specification_differs_in_nothing() -> None:
    assert differences(shelf_document(), _agreeing()) == []


@pytest.mark.parametrize(("change", "problem"), [
    (lambda declared: Declared("unsigned"), "access is signed in the specification, and unsigned in the application"),
    (lambda declared: replace(declared, operation="item.get"),
     "signed_operation is item.read in the specification, and item.get in the application"),
    (lambda declared: replace(declared, roles=("seller",)),
     "roles is buyer, seller in the specification, and seller in the application"),
    (lambda declared: replace(declared, exact_retry="recorded"),
     "exact_retry is rerun in the specification, and recorded in the application"),
    (lambda declared: replace(declared, resource=None),
     "resource is 'item' in the specification, and null in the application, for GET /items/item"),
])
def test_each_field_that_differs_is_reported_once(change: Callable[[Declared], Declared], problem: str) -> None:
    assert differences(shelf_document(), _changed("read_item", change)) == [f"operation read_item: {problem}"]


def test_a_resource_that_differs_for_some_requests_alone_is_reported_for_one() -> None:
    (problem,) = differences(shelf_document(), _changed(
        "read_shelf_entry", lambda each: replace(each, resource=each.resource and each.resource.replace("%2F", "/"))))

    assert problem.startswith("operation read_shelf_entry: resource is 'shelf%3A1%20%2F%25/item%3A1%20%2F%25' in ")


def test_a_request_one_side_alone_refuses_is_reported() -> None:
    (problem,) = differences(shelf_document(), _changed(
        "create_item", lambda each: replace(each, unbound=None, resource=each.resource or "")))

    assert problem.startswith("operation create_item: resource is refused (")
    assert problem.endswith("in the application, for POST /items with the body {}")


def test_a_refusal_s_words_are_not_compared() -> None:
    assert differences(shelf_document(), _changed(
        "create_item", lambda each: each if each.unbound is None else Declared("signed", unbound="other words"))) == []


def test_an_application_refusing_every_request_asked_is_reported() -> None:
    (problem,) = differences(shelf_document(), _changed(
        "create_item", lambda each: Declared("signed", unbound="no item")))

    assert problem.startswith("operation create_item: the application refuses every request asked (no item)")


def _with_examples(document: dict[str, Any]) -> dict[str, Any]:
    create = document["paths"]["/items"]["post"]
    create["requestBody"]["content"]["application/json"]["example"] = {"item": "lamp", "value": 3}
    return document


def _asked(document: dict[str, Any], name: str, declare: Callable[[Probe], Declared]) -> list[str]:
    """Where one operation's route, declaring each request so, differs from `document`."""

    operation = next(each for each in read_specification(document).operations if each.operation_id == name)
    asked = probes_of(document, operation)
    route = Route(operation.method, operation.path, tuple(map(declare, asked)))
    return list(compare_service_routes._declaration_problems(operation, asked, route))


def test_an_application_asking_more_of_a_value_is_held_to_the_example() -> None:
    def declare(probe: Probe, resource: str = "lamp") -> Declared:
        bound = {"resource": resource} if probe.example else {"unbound": "no such lamp"}
        return Declared("signed", "item.create", ("seller",), "recorded", **bound)

    assert _asked(_with_examples(shelf_document()), "create_item", declare) == []
    (problem,) = _asked(_with_examples(shelf_document()), "create_item", lambda probe: declare(probe, "other"))
    assert problem.startswith("resource is 'lamp' in the specification, and 'other' in the application")


def test_a_resource_no_request_asked_names_is_reported() -> None:
    document = shelf_document()
    document["components"]["schemas"]["ItemCreate"] = {"type": "object", "properties": {"note": {"type": "string"}}}

    (problem,) = _asked(document, "create_item", lambda probe: Declared(
        "signed", "item.create", ("seller",), "recorded", unbound="none"))

    assert problem.startswith("no request asked names the resource it states")


def test_the_conditions_an_operation_is_served_under_are_compared() -> None:
    serving = _agreeing()
    archive = next(route for route in serving["archive"] if route.path == "/archive")
    serving[DEFAULT].append(archive)
    shown = next(route for route in serving["injected-time"] if route.path == "/items/search")
    for name in (DEFAULT, "archive"):
        serving[name].remove(shown)

    assert differences(shelf_document(), serving) == [
        "operation describe_search: served_when is absent, and the application serves it in: injected-time",
        "operation read_archive: served_when is archive, and the application serves it in: default, archive",
    ]


def test_a_condition_no_configuration_is_named_for_is_reported() -> None:
    serving = _agreeing()
    del serving["archive"]

    assert differences(shelf_document(), serving)[0] == (
        "condition archive: no configuration the application is read in is named for it")


def test_an_operation_nothing_serves_and_a_route_nothing_declares_are_reported() -> None:
    serving = {name: [replace(route, path="/items/{item}/lift", declared=()) if route.path == "/items/{item}/raise"
                      else route for route in routes] for name, routes in _agreeing().items()}

    assert differences(shelf_document(), serving) == [
        "operation raise_item: the application serves no POST /items/{item}/raise",
        "the application serves POST /items/{item}/lift, which no operation declares, "
        "in: default, archive, injected-time",
    ]


def test_a_parameter_s_name_is_not_compared() -> None:
    serving = {name: [replace(route, path=route.path.replace("{item}", "{name}")) for route in routes]
               for name, routes in _agreeing().items()}

    assert differences(shelf_document(), serving) == []


# --- What is asked ------------------------------------------------------------------------


def test_the_requests_asked_cover_what_a_resource_may_be_read_from() -> None:
    document = shelf_document()
    document["components"]["examples"] = {"Lamp": {"value": {"item": "lamp", "value": 3}}}
    create = document["paths"]["/items"]["post"]
    create["requestBody"]["content"]["application/json"]["examples"] = {
        "lamp": {"$ref": "#/components/examples/Lamp"}}

    bodies = [probe.body for probe in probes_of(document, _operation("create_item"))]
    entries = probes_of(document, _operation("read_shelf_entry"))
    items = probes_of(document, _operation("read_item"))

    assert bodies == ['{"item": "lamp", "value": 3}',
                      '{"item": "body.item", "value": 1, "note": "body.note"}',
                      '{"item": "body.item:1 /%", "value": 1, "note": "body.note:1 /%"}',
                      '{"item": "body.item", "value": 1}',
                      "{}"]
    assert [probe.query for probe in entries] == [
        "?shelf=shelf&item=item", "?shelf=shelf%3A1+%2F%25&item=item%3A1+%2F%25"]
    assert [probe.path_values for probe in items] == [("item",), ("item:1 %",)]


def test_a_parameter_s_examples_are_asked_with_the_body_s_in_order() -> None:
    document = shelf_document()
    shelf, item = document["components"]["parameters"]["Shelf"], document["paths"]["/shelves/entry"]["get"]["parameters"][1]
    shelf["example"] = "top"
    item["examples"] = {"lamp": {"value": "7"}, "book": {"value": "8"}}

    probes = probes_of(document, _operation("read_shelf_entry"))

    assert [probe.query for probe in probes if probe.example] == ["?shelf=top&item=7", "?shelf=top&item=8"]


def test_an_example_given_by_its_address_is_not_asked() -> None:
    document = shelf_document()
    create = document["paths"]["/items"]["post"]["requestBody"]["content"]["application/json"]
    create["examples"] = {"far": {"externalValue": "https://example.invalid/lamp.json"}, "near": {"value": {"item": "lamp"}}}

    assert [probe.body for probe in probes_of(document, _operation("create_item")) if probe.example] == ['{"item": "lamp"}']


def test_a_path_s_value_is_one_its_parameter_admits() -> None:
    document = shelf_document()
    document["paths"]["/items/{item}"]["parameters"][0]["schema"]["enum"] = ["lamp"]

    assert [probe.path_values for probe in probes_of(document, _operation("read_item"))] == [("lamp",)]


@pytest.mark.parametrize(("schema", "value"), [
    ({"type": ["null", "integer"]}, 1),
    ({"anyOf": [{"type": "null"}, {"const": "x"}]}, "x"),
    ({"enum": ["a", "b"]}, "a"),
    ({"type": "array", "items": {"type": "boolean"}}, [True]),
    ({"allOf": [{"properties": {"a": {"type": "string"}}}, {"properties": {"b": {"type": "number"}}}]},
     {"a": "body.a", "b": 1.5}),
    ({"allOf": [{"properties": {"a": {}}}], "properties": {"b": {}}}, {"a": "body.a", "b": "body.b"}),
    ({"anyOf": [{"required": ["a"]}, {"required": ["b"]}], "properties": {"a": {}, "b": {}}}, {"a": "body.a", "b": "body.b"}),
    ({"oneOf": [{"properties": {"a": {}}}, {"type": "null"}], "properties": {"b": {}}}, {"a": "body.a", "b": "body.b"}),
])
def test_a_body_is_made_from_its_schema(schema: dict[str, Any], value: Any) -> None:
    assert compare_service_routes._sample({}, schema, "body") == value


# --- What an application declares ---------------------------------------------------------

_CORE: Any = object()
_ASKED = {"GET /shelves/{}": [Probe(("top",), "?item=lamp", ""), Probe(("",), "", "")]}
_READ = Declared("signed", "shelf.read", ("admin", "seller"), "rerun", "top")


def _binding(resource: str) -> RouteBinding:
    if not resource:
        raise ResourceUnbound("the request names no shelf")
    return RouteBinding("shelf.read", resource, frozenset({"seller", "admin"}), ExactRetry.RERUN)


def _shelf(params: dict[str, str], body: bytes) -> str:
    return _binding(params["shelf"]).resource or ""


def _app(*dependencies: Any) -> FastAPI:
    app = FastAPI()
    app.add_api_route("/shelves/{shelf}", lambda: None, methods=["GET"],
                      dependencies=[Depends(each) for each in dependencies])
    return app


class _Table:
    """A table of the middleware form, which reads the path itself."""

    def resolve(self, method: str, path: str, body: bytes) -> RouteBinding | PublicBinding:
        return _binding(path.removeprefix("/shelves/"))

    def declares(self, method: str, path_template: str) -> bool:
        return path_template != "/open"


def _served(app: Any, asked: dict[str, list[Probe]] = _ASKED) -> tuple[Declared, ...]:
    (route,) = served(app, (), asked)
    assert (route.method, route.path) == ("GET", next(iter(asked)).removeprefix("GET ").replace("{}", "{shelf}"))
    return route.declared


def test_a_route_s_own_admission_is_read() -> None:
    admission = RouteAdmission(_CORE, operation="shelf.read", roles=("seller", "admin"),
                               exact_retry=ExactRetry.RERUN, resource=_shelf)

    assert _served(_app(admission)) == (
        _READ, replace(_READ, resource=None, unbound="the request names no shelf"))


def test_a_public_operation_s_admission_is_read() -> None:
    assert _served(_app(PublicAdmission(_CORE, operation="shelf.describe"))) == (
        Declared("public", "shelf.describe"),) * 2


def test_a_contract_s_admission_is_read_for_each_request() -> None:
    def bind(bound: BoundRequest) -> RouteBinding:
        return _binding(bound.path_params["shelf"] if bound.query else "")

    assert _served(_app(ContractAdmission(_CORE, bind=bind, label="shelf"))) == (
        _READ, Declared("signed", unbound="the request names no shelf"))


def test_an_installed_table_s_binding_is_read() -> None:
    app = install(_app(), _CORE, routes=_Table())

    assert _served(app) == (_READ, Declared("signed", unbound="the request names no shelf"))


def test_a_route_nothing_admits_is_unsigned() -> None:
    open_route = {"GET /open": [Probe((), "", "")]}
    app = FastAPI()
    app.add_api_route("/open", lambda: None, methods=["GET"])

    assert _served(app, open_route) == (Declared("unsigned"),)
    marked = install(app, _CORE, routes=_Table(), unauthenticated=Unauthenticated.of("/open"))
    assert _served(marked, open_route) == (Declared("unsigned"),)


def test_a_path_a_table_does_not_admit_is_refused_and_not_open() -> None:
    """A contract may admit certain values of a parameter alone."""

    class Certain(_Table):
        def resolve(self, method: str, path: str, body: bytes) -> RouteBinding | PublicBinding:
            raise RouteNotServed()

    declared = _served(install(_app(), _CORE, routes=Certain()))

    assert [each.access for each in declared] == ["signed", "signed"]
    assert all(each.unbound for each in declared)


def test_a_declaration_that_fails_on_a_request_is_read_as_refusing_it() -> None:
    admission = RouteAdmission(_CORE, operation="shelf.read", roles=("seller",), exact_retry=ExactRetry.RERUN,
                               resource=path_resource("absent"))

    assert _served(_app(admission))[0].unbound == "KeyError: 'absent'"


# --- The command, and the registry --------------------------------------------------------


def test_a_service_with_no_specification_is_an_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["compare", "unheard-of"]) == 1
    assert "'unheard-of' is not in openapi-build.toml" in capsys.readouterr().err


def test_every_listed_service_has_an_application() -> None:
    assert {service.name for service in settings().services} <= {application.name for application in APPLICATIONS}


def test_the_registry_serves_rfqs_only_where_it_offers_them(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Imports the registry in its own environment twice, as the comparison does. Its
    operator's routes under `/admin/rfqs` are mounted either way."""

    if os.environ.get("SERVICE_WHEELS_REQUIRED") != "1" and not list(WHEELHOUSE.glob("arkhai_core-*.whl")):
        pytest.skip("the registry's environment needs the wheels `make dist` builds")
    # A developer's own settings, which must not reach the registry read here.
    (tmp_path / ".env").write_text("REGISTRY_RFQS_ENABLED=true\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("REGISTRY_RFQS_ENABLED", "true")

    registry = next(application for application in APPLICATIONS if application.name == "registry")
    asked = {"GET /listings": [Probe((), "", "")], "GET /listings/{}": [Probe(("one",), "", "")]}
    routes = {configuration.name: read_routes(registry, configuration, asked)
              for configuration in registry.configurations if configuration.name in (DEFAULT, "rfqs")}

    def paths(name: str) -> set[tuple[str, str]]:
        return {(route.method, route.path) for route in routes[name]}

    gained = paths("rfqs") - paths(DEFAULT)
    assert gained and all(path.startswith("/rfqs") for _, path in gained)
    assert paths(DEFAULT) < paths("rfqs")
    declared = {(route.method, route.path): route.declared for route in routes[DEFAULT] if route.declared}
    reading = Declared("signed", "listing.list", ("buyer", "seller", "service"), "rerun")
    assert declared["GET", "/listings"] == (reading,)
    (read,) = declared["GET", "/listings/{listing_id}"]
    assert (read.access, read.resource) == ("signed", "one")
