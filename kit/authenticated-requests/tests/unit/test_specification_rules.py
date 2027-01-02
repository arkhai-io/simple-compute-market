"""What the marketplace refuses of a specification, and which changes of one break a caller,
over altered copies of the shelf service's."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest

from market_authenticated_requests.fixtures.shelf_service import load_shelf_specification
from market_authenticated_requests.specification_rules import differences, problems

Document = dict[str, Any]
Edit = Callable[[Document], object]


def _altered(edit: Edit) -> Document:
    document = copy.deepcopy(dict(load_shelf_specification().document))
    edit(document)
    return document


def _operation(document: Document, name: str) -> Document:
    (found,) = [stated for item in document["paths"].values() for stated in item.values()
                if isinstance(stated, dict) and stated.get("operationId") == name]
    return found


def _declared(document: Document, name: str) -> Document:
    declared: Document = _operation(document, name)["x-scm-operation"]
    return declared


SERVERS = "servers is stated; a service adds its own from the request's root path"


@pytest.mark.parametrize(("edit", "says"), [
    (lambda d: _declared(d, "create_item").update(access="secret"),
     "operation create_item: x-scm-operation.access is 'secret', not one of 'signed', 'public', 'unsigned'"),
    (lambda d: d.pop("x-scm-service"), "x-scm-service is missing"),
    (lambda d: d.update(servers=[{"url": "/x"}]), SERVERS),
    (lambda d: d["paths"]["/items"].update(servers=[{"url": "/x"}]), f"path /items: {SERVERS}"),
    (lambda d: _operation(d, "list_items").update(servers=[{"url": "/x"}]), f"operation list_items: {SERVERS}"),
], ids=["an operation's extension", "the service's extension", "servers", "a path's servers", "an operation's servers"])
def test_each_problem_names_where_it_is(edit: Edit, says: str) -> None:
    assert list(problems(_altered(edit))) == [says]


def test_what_a_service_can_serve_has_no_problem() -> None:
    assert list(problems(load_shelf_specification().document)) == []


@pytest.mark.parametrize("held", [3, "text", {"get": {"operationId": "none"}}])
def test_an_extension_among_the_paths_is_no_path(held: object) -> None:
    extended = _altered(lambda d: d["paths"].update({"x-notes": held}))

    assert list(problems(extended)) == []
    assert list(differences(load_shelf_specification().document, extended)) == []


def test_what_the_reader_refuses_and_an_address_are_both_said() -> None:
    document = _altered(lambda d: (d.pop("x-scm-service"), d.update(servers=[])))

    assert list(problems(document)) == ["x-scm-service is missing", SERVERS]


@pytest.mark.parametrize(("edit", "says"), [
    (lambda d: d["x-scm-service"].update(version="2"), 'x-scm-service.version was "1", and is "2"'),
    (lambda d: d["x-scm-service"].update(request_profile="another"),
     'x-scm-service.request_profile was "arkhai.market-request-signature.v3", and is "another"'),
    (lambda d: d["x-scm-service"].update(response_profile="another"),
     'x-scm-service.response_profile was "arkhai.market-response-signature.v3", and is "another"'),
    (lambda d: _declared(d, "list_items").update(access="public"),
     'operation list_items: access was "unsigned", and is "public"'),
    (lambda d: _declared(d, "read_item").update(signed_operation="item.show"),
     'operation read_item: signed_operation was "item.read", and is "item.show"'),
    (lambda d: _declared(d, "set_time")["roles"].append("buyer"), "operation set_time: roles adds buyer"),
    (lambda d: _declared(d, "read_item").update(roles=["admin", "buyer"]),
     "operation read_item: roles adds admin and removes seller"),
    (lambda d: _declared(d, "read_item").update(resource=None),
     'operation read_item: resource was {"percent_encode": false, "value": "{$request.path.item}"}, and is null'),
    (lambda d: _declared(d, "raise_item")["resource"].update(percent_encode=True),
     'operation raise_item: resource was {"percent_encode": false, "value": "{$request.path.item}"}, '
     'and is {"percent_encode": true, "value": "{$request.path.item}"}'),
    (lambda d: _declared(d, "read_archive").pop("resource"), "operation read_archive: resource was null, and is absent"),
    (lambda d: _declared(d, "read_item").update(exact_retry="recorded"),
     'operation read_item: exact_retry was "rerun", and is "recorded"'),
    (lambda d: _declared(d, "read_item").update(served_when="archive"),
     'operation read_item: served_when was absent, and is "archive"'),
    (lambda d: _declared(d, "set_time").pop("served_when"),
     'operation set_time: served_when was "injected-time", and is absent'),
], ids=["version", "request profile", "response profile", "access", "signed name", "a role added", "roles exchanged",
        "no resource", "resource encoded", "resource absent", "retry", "a condition", "no condition"])
def test_each_change_of_an_admission_is_a_difference(edit: Edit, says: str) -> None:
    assert list(differences(load_shelf_specification().document, _altered(edit))) == [says]


@pytest.mark.parametrize("edit", [
    lambda d: _declared(d, "read_item")["roles"].reverse(),
    lambda d: _declared(d, "read_item")["roles"].append("seller"),
    lambda d: _declared(d, "raise_item")["resource"].setdefault("percent_encode", False),
    lambda d: d["x-scm-service"]["conditions"].update(archive="Other words."),
], ids=["roles in another order", "a role twice", "a default stated", "a condition described otherwise"])
def test_the_same_admission_written_otherwise_is_no_difference(edit: Edit) -> None:
    assert list(differences(load_shelf_specification().document, _altered(edit))) == []


def test_an_operation_that_came_or_went_is_not_named() -> None:
    without = _altered(lambda d: d["paths"].pop("/archive"))

    for old, new in ((load_shelf_specification().document, without), (without, load_shelf_specification().document)):
        assert list(differences(old, new)) == []
