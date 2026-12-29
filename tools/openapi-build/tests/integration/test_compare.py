"""A specification's version says when it breaks: what a client sends and reads judged by
the pinned oasdiff itself, and each comparison over a temporary Git repository."""

from __future__ import annotations

import copy
import dataclasses
import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import pytest

from openapi_build.compare import Changelog, compare, differences, oasdiff_changelog
from openapi_build.errors import Refused
from openapi_build.history import release_tags
from openapi_build.report import Report
from openapi_build.settings import Settings, load
from tests.fixtures.git import commit, git, repository
from tests.fixtures.orders import (
    SPECIFICATION,
    Document,
    Edit,
    edit_specification,
    edited,
    operation,
    orders_document,
    orders_repository,
)
from tests.fixtures.programs import need_oasdiff

ORDERS = f"orders ({SPECIFICATION}): "


@pytest.fixture(scope="module")
def oasdiff(tmp_path_factory: pytest.TempPathFactory) -> Changelog:
    return oasdiff_changelog(need_oasdiff(tmp_path_factory.mktemp("oasdiff")))


def _nothing(old: object, new: object) -> list[dict[str, Any]]:
    """oasdiff left out: what a test finds with this is found without it."""

    return []


def _drop_quantity(document: Document) -> None:
    order = document["components"]["schemas"]["Order"]
    order["required"].remove("quantity")
    del order["properties"]["quantity"]


def _asks_for_a_key(document: Document) -> None:
    operation(document, "list_orders")["security"] = [{"customer_key": []}]


# -- between two documents -----------------------------------------------------------


def _query(document: Document, **stated: Any) -> None:
    operation(document, "list_orders")["parameters"] = [
        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}, **stated}]


@pytest.mark.parametrize(("edit", "name"), [
    (lambda d: d["components"]["schemas"]["OrderDraft"]["required"].append("note"), "place_order"),
    (lambda d: d["components"]["schemas"]["Order"]["properties"].update(quantity={"type": ["integer", "null"]}), "read_order"),
    (lambda d: operation(d, "place_order")["responses"].pop("409"), "place_order"),
    (lambda d: d["components"]["schemas"]["Order"]["properties"].pop("note"), "read_order"),
    (lambda d: d["components"]["schemas"]["Order"]["properties"]["note"].update(writeOnly=True), "read_order"),
    (lambda d: operation(d, "list_orders").pop("parameters"), "list_orders"),
    (lambda d: _query(d, schema={"type": "integer", "default": 5}), "list_orders"),
    (lambda d: _query(d, schema={"type": "integer"}), "list_orders"),
    (lambda d: d["components"]["schemas"]["OrderDraft"]["properties"]["note"].update(default="none"), "place_order"),
    (lambda d: operation(d, "list_orders")["responses"]["200"].pop("headers"), "list_orders"),
], ids=["request field required", "answer field nullable", "refusal removed",
        "optional answer field removed", "optional answer field withheld", "query removed", "default changed", "default removed",
        "default added", "optional answer header removed"])
def test_what_breaks_a_client_names_its_operation(oasdiff: Changelog, edit: Edit, name: str) -> None:
    old = edited(_query)
    operation(old, "list_orders")["responses"]["200"]["headers"] = {"X-Total": {"schema": {"type": "string"}}}
    new = copy.deepcopy(old)
    edit(new)

    assert any(each.startswith(f"operation {name}: ") for each in differences(old, new, oasdiff))


@pytest.mark.parametrize("edit", [
    lambda d: d["components"]["schemas"]["Order"]["properties"].update(extra={"type": "string"}),
    lambda d: d["components"]["schemas"]["OrderDraft"]["properties"].update(extra={"type": ["string", "null"]}),
    lambda d: d["components"]["schemas"]["Order"]["properties"].update(note={"type": "string"}),
    lambda d: d["paths"].update({"/more": {"get": {**operation(d, "list_orders"), "operationId": "list_more"}}}),
    lambda d: operation(d, "list_orders").update(description="Other words."),
], ids=["optional answer field", "optional request field", "answer never null", "operation", "description"])
def test_what_every_client_survives_needs_no_version(oasdiff: Changelog, edit: Edit) -> None:
    assert differences(orders_document(), edited(edit), oasdiff) == []


def test_a_change_of_security_is_reported_once(oasdiff: Changelog) -> None:
    found = differences(orders_document(), edited(lambda d: operation(d, "read_order")["security"].remove({})), oasdiff)

    assert len(found) == 1


@pytest.mark.parametrize("marks", [
    {"deprecated": True, "x-sunset": "2020-01-01"}, {"x-stability-level": "alpha"}], ids=["past its sunset", "alpha"])
def test_a_mark_excuses_no_break(oasdiff: Changelog, marks: dict[str, Any]) -> None:
    """oasdiff alone says nothing of these."""

    old = edited(_query)
    for marked in (operation(old, "change_order"), operation(old, "read_order"),
                   operation(old, "list_orders")["parameters"][0], old["components"]["schemas"]["Order"]["properties"]["quantity"]):
        marked.update(marks)
    new = copy.deepcopy(old)
    del new["paths"]["/orders/{order}"]["patch"]
    operation(new, "list_orders").pop("parameters")
    _drop_quantity(new)

    found = differences(old, new, oasdiff)

    assert any(each.startswith("operation change_order: removed") for each in found), found
    assert any(each.startswith("operation list_orders: ") and "`limit`" in each for each in found), found
    assert any(each.startswith("operation read_order: ") and "`quantity`" in each for each in found), found


def test_a_property_named_as_a_mark_is_compared(oasdiff: Changelog) -> None:
    old = edited(lambda d: d["components"]["schemas"]["Order"]["properties"].update(deprecated={"type": "boolean"}))

    assert any("`deprecated`" in each for each in differences(old, orders_document(), oasdiff))


_LAMP, _BOOK, _CHAIR = ({"type": "object", "required": [name], "properties": {name: {"type": "string"}}}
                        for name in ("lamp", "book", "chair"))
_ANY_OBJECT = {"type": "object", "additionalProperties": True}
_NULL = {"type": "null"}


def _noted(schema: str, note: Document) -> Document:
    """The orders' specification, with `note` as the schema of that field of `schema`."""

    return edited(lambda d: d["components"]["schemas"][schema]["properties"].update(note=note))


@pytest.mark.parametrize("union", ["anyOf", "oneOf"])
def test_a_union_breaks_what_it_narrows_and_not_what_it_adds_to(oasdiff: Changelog, union: str) -> None:
    two, three = {union: [_LAMP, _BOOK]}, {union: [_LAMP, _BOOK, _CHAIR]}

    def breaks(schema: str, old: Document, new: Document) -> bool:
        return bool(differences(_noted(schema, old), _noted(schema, new), oasdiff))

    for old, new in ((_ANY_OBJECT, two), ({"type": "object"}, {"type": "object", **two}), (three, two)):
        assert breaks("OrderDraft", old, new)
        assert breaks("Order", new, old)
    assert not breaks("OrderDraft", two, three)
    assert not breaks("Order", three, two)


@pytest.mark.parametrize(("old", "new", "breaks"), [
    ({"type": "integer", "maximum": 200}, {"type": "integer", "maximum": 50}, True),
    ({"type": "integer", "maximum": 50}, {"type": "integer", "maximum": 200}, False),
    ({"type": "string"}, {"type": "string", "maxLength": 5}, True),
    ({"type": "string"}, {"type": "string", "enum": ["a"]}, True),
    ({"type": "string", "enum": ["a"]}, {"type": "string", "enum": ["a", "b"]}, False),
    ({"type": "string"}, {"type": "string", "const": "a"}, True),
    ({"type": "string"}, {"type": "string", "not": {"const": "a"}}, True),
])
def test_a_limit_of_an_optional_parameter_is_compared(
        oasdiff: Changelog, old: Document, new: Document, breaks: bool) -> None:
    """An optional value is written as a union with null, whose branches oasdiff alone does
    not compare."""

    before, after = (edited(lambda d: _query(d, schema={"anyOf": [value, _NULL], "title": "Limit"}))
                     for value in (old, new))

    assert bool(differences(before, after, oasdiff)) is breaks


_TEXT = {"type": "string"}


def _listed(values: Document) -> Document:
    """The orders' specification, its list of orders taking a list of `values` in its query."""

    return edited(lambda d: _query(d, schema={"anyOf": [{"type": "array", "items": values}, _NULL]}))


@pytest.mark.parametrize(("old", "new", "breaks"), [
    ({**_TEXT, "maxLength": 20}, {**_TEXT, "maxLength": 5}, True),
    ({**_TEXT, "maxLength": 5}, {**_TEXT, "maxLength": 20}, False),
    (_TEXT, {**_TEXT, "minLength": 2}, True),
    (_TEXT, {**_TEXT, "pattern": "^[a-z]+$"}, True),
    ({**_TEXT, "enum": ["a", "b"]}, {**_TEXT, "enum": ["a"]}, True),
    ({**_TEXT, "enum": ["a"]}, {**_TEXT, "enum": ["a", "b"]}, False),
    (_TEXT, {"type": "integer"}, True),
])
def test_a_limit_of_a_query_lists_values_is_compared_and_reported_once(
        oasdiff: Changelog, old: Document, new: Document, breaks: bool) -> None:
    """oasdiff alone is silent on the length, the pattern and the bounds of a parameter's
    list's values."""

    found = differences(_listed(old), _listed(new), oasdiff)

    assert len(found) == breaks, found
    assert all(each.startswith("operation list_orders: ") and "`query parameter limit" in each for each in found)


_TAGS = {"$ref": "#/components/schemas/Tags"}


@pytest.mark.parametrize("named", [
    _TAGS, {"$ref": "#/components/schemas/Labels"}, {"anyOf": [_TAGS, _NULL]}, {"allOf": [_TAGS]},
], ids=["named", "named twice", "or null", "allOf"])
def test_a_query_list_is_compared_however_its_schema_names_it(oasdiff: Changelog, named: Document) -> None:
    def tagged(tags: Document) -> Document:
        document = edited(lambda d: _query(d, schema=named))
        document["components"]["schemas"].update(Labels=_TAGS, Tags={"type": "array", "items": _TEXT, **tags})
        return document

    for narrower in ({"items": {**_TEXT, "maxLength": 5}}, {"uniqueItems": True}, {"maxItems": 2}):
        found = differences(tagged({}), tagged(narrower), oasdiff)
        assert found and all(each.startswith("operation list_orders: ") for each in found)
        assert differences(tagged(narrower), tagged(narrower), oasdiff) == []


def test_a_parameters_constant_and_an_objects_members_are_compared(oasdiff: Changelog) -> None:
    """Of a parameter stated as one, oasdiff alone is silent on these."""

    sort = {"type": "object", "properties": {"by": _TEXT}}
    for old, new in ((_TEXT, {**_TEXT, "const": "a"}), (sort, {**sort, "additionalProperties": False}),
                     (sort, {"type": "object", "properties": {"by": {**_TEXT, "maxLength": 5}}})):
        before, after = (edited(lambda d: _query(d, schema=schema)) for schema in (old, new))
        found = differences(before, after, oasdiff)

        assert found and all(each.startswith("operation list_orders: ") for each in found), (new, found)
        assert differences(after, before, oasdiff) == []


def test_a_parameter_that_states_a_media_type_is_compared(oasdiff: Changelog) -> None:
    def stated(schema: Document) -> Document:
        return edited(lambda d: operation(d, "list_orders").update(
            parameters=[{"name": "sort", "in": "query", "content": {"application/json": {"schema": schema}}}]))

    assert differences(stated(_TEXT), stated(_TEXT), oasdiff) == []
    assert len(differences(stated(_TEXT), stated({"type": "integer"}), oasdiff)) == 1


@pytest.mark.parametrize("schema", [
    True, {"anyOf": [True, _NULL]}, {"$ref": "#/components/schemas/Order/properties/note"},
    {"anyOf": [{"$ref": "#/components/schemas/Order/properties/note"}, _NULL]},
], ids=["true", "a branch of true", "a property's", "a property's or null"])
def test_a_parameter_of_any_schema_is_compared(oasdiff: Changelog, schema: Any) -> None:
    document = edited(lambda d: _query(d, schema=schema))

    assert differences(document, document, oasdiff) == []


def test_a_query_list_made_one_value_is_a_break(oasdiff: Changelog) -> None:
    one, several = (edited(lambda d: _query(d, schema=schema))
                    for schema in (_TEXT, {"type": "array", "items": _TEXT}))

    assert len(differences(several, one, oasdiff)) == 1
    assert differences(one, several, oasdiff) == []


def _headed(value: Document) -> Document:
    """The orders' specification, its list of orders answering a header of `value`."""

    return edited(lambda d: operation(d, "list_orders")["responses"]["200"].update(
        headers={"X-Sort": {"required": True, "schema": value}}))


@pytest.mark.parametrize(("old", "new", "breaks"), [
    ({**_TEXT, "enum": ["a"]}, {**_TEXT, "enum": ["a", "b"]}, True),
    ({**_TEXT, "enum": ["a", "b"]}, {**_TEXT, "enum": ["a"]}, False),
    ({**_TEXT, "enum": ["a"]}, _TEXT, True),
    ({"type": "integer"}, _TEXT, True),
    ({**_TEXT, "maxLength": 20}, {**_TEXT, "maxLength": 5}, False),
    ({**_TEXT, "maxLength": 5}, _TEXT, True),
])
def test_what_an_answers_header_may_hold_is_compared_and_reported_once(
        oasdiff: Changelog, old: Document, new: Document, breaks: bool) -> None:
    """oasdiff alone is silent on a header's enum and pattern."""

    found = differences(_headed(old), _headed(new), oasdiff)

    assert len(found) == breaks, found
    assert all(each.startswith("operation list_orders: ") and "`header X-Sort`" in each for each in found)


def test_a_parameter_or_header_that_comes_or_goes_is_judged_where_it_stands(oasdiff: Changelog) -> None:
    for stating in (_listed(_TEXT), _headed(_TEXT)):
        without = edited(lambda d: operation(d, "list_orders").pop("parameters", None))

        assert len(differences(stating, without, oasdiff)) == 1
        assert differences(without, stating, oasdiff) == []


def test_a_shared_parameter_and_answer_are_compared_where_they_are_used(oasdiff: Changelog) -> None:
    def shared(values: Document, header: Document) -> Document:
        document = orders_document()
        for kind, name, stated in (
            ("schemas", "Tags", {"type": "array", "items": values}),
            ("parameters", "Tags", {"name": "tags", "in": "query", "schema": {"$ref": "#/components/schemas/Tags"}}),
            ("headers", "Sort", {"schema": header}),
            ("responses", "Orders", {"description": "Orders.", "headers": {"X-Sort": {"$ref": "#/components/headers/Sort"}}}),
        ):
            document["components"].setdefault(kind, {})[name] = stated
        for name in ("list_orders", "change_order"):
            operation(document, name).update(
                parameters=[{"$ref": "#/components/parameters/Tags"}],
                responses={"200": {"$ref": "#/components/responses/Orders"}})
        return document

    found = differences(shared(_TEXT, {**_TEXT, "enum": ["a"]}), shared({**_TEXT, "maxLength": 5}, _TEXT), oasdiff)

    assert sorted((each.split(":")[0], "header" in each) for each in found) == [
        (f"operation {name}", header) for name in ("change_order", "list_orders") for header in (False, True)]


def test_a_path_stated_elsewhere_is_compared_as_one_stated_in_place(oasdiff: Changelog) -> None:
    def elsewhere(document: Document) -> Document:
        document["components"]["pathItems"] = {"Orders": document["paths"]["/orders"]}
        document["paths"]["/orders"] = {"$ref": "#/components/pathItems/Orders"}
        return document

    old, narrower = _listed(_TEXT), _listed({**_TEXT, "maxLength": 5})

    assert differences(old, elsewhere(copy.deepcopy(old)), oasdiff) == []
    assert (differences(elsewhere(old), elsewhere(copy.deepcopy(narrower)), oasdiff)
            == differences(_listed(_TEXT), narrower, oasdiff) != [])


def test_a_named_enum_beside_null_is_compared_by_its_values(oasdiff: Changelog) -> None:
    text, kind = _noted("OrderDraft", {"type": "string"}), {"$ref": "#/components/schemas/Kind"}
    named = _noted("OrderDraft", {"anyOf": [kind, _NULL]})
    named["components"]["schemas"]["Kind"] = {"type": "string", "enum": ["lamp", "book"]}

    assert any(each.startswith("operation place_order: ") for each in differences(text, named, oasdiff))


def test_a_document_oasdiff_cannot_read_is_refused(oasdiff: Changelog) -> None:
    unreadable = edited(lambda d: d.update(components=[]))

    with pytest.raises(Refused, match="oasdiff failed with exit"):
        oasdiff(orders_document(), unreadable)


# -- in a Git repository -------------------------------------------------------------


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """The orders' repository, its specification at 0.3.0 on `main`, on a branch off it."""

    settings = orders_repository(tmp_path / "repository")
    repository(settings.root)
    git(settings.root, "checkout", "-q", "-b", "change")
    return settings


def _compare(settings: Settings, changelog: Changelog = _nothing) -> Report:
    return compare(settings, settings.branch, None, changelog)


def test_a_required_answer_field_removed_under_a_patch_version_is_refused(
        settings: Settings, oasdiff: Changelog) -> None:
    edit_specification(settings.root, _drop_quantity, "0.3.1")

    refusals = _compare(settings, oasdiff).refusals

    assert f"{ORDERS}operation read_order: removed the required property `quantity`" in " ".join(refusals)
    assert refusals[-1] == (f"{ORDERS}an incompatible difference from main's 0.3.0 takes 0.4.0 or later, "
                            "and info.version is 0.3.1")


def test_a_minor_version_takes_a_break_before_1_0_0(settings: Settings, oasdiff: Changelog) -> None:
    edit_specification(settings.root, _drop_quantity, "0.4.0")

    assert _compare(settings, oasdiff).refusals == []


def test_where_no_release_holds_it_the_branch_alone_is_compared_with(settings: Settings) -> None:
    git(settings.root, "tag", "orders-v0.1.0", "main~1")

    assert _compare(settings) == Report(
        done="1 specification compared with main and the newest release: each version is one its differences may take.",
        refusals=[], notes=[f"{ORDERS}no release holds it, so there is none to compare with there",
                            f"{ORDERS}compared with main, which holds 0.3.0: 0 incompatible difference(s)"])


def test_a_specification_new_on_the_branch_has_nothing_to_compare_with(settings: Settings) -> None:
    git(settings.root, "branch", "-f", "main", "main~1")

    report = _compare(settings)

    assert report.refusals == []
    assert report.notes == [f"{ORDERS}main does not hold it, so there is none to compare with there",
                            f"{ORDERS}no release holds it, so there is none to compare with there"]


def test_the_newest_release_holding_one_is_compared_with_beside_the_branch(settings: Settings) -> None:
    """A break the branch holds already still differs from what was released."""

    root = settings.root
    git(root, "tag", "orders-v0.9.0")
    git(root, "tag", "orders-v0.10.0")
    git(root, "tag", "another-v9.0.0")
    edit_specification(root, _asks_for_a_key)
    commit(root)
    git(root, "branch", "-f", "main")

    report = _compare(settings)

    assert f"{ORDERS}compared with main, which holds 0.3.0: 0 incompatible difference(s)" in report.notes
    assert "an incompatible difference from orders-v0.10.0's 0.3.0" in report.refusals[-1]


def test_release_tags_are_those_of_the_pattern_ordered_by_version(settings: Settings) -> None:
    for tag in ("orders-v0.9.0", "orders-v0.10.0", "orders-v0.10.0-rc1", "my-orders-v3.0.0", "ordersXv4.0.0"):
        git(settings.root, "tag", tag)

    assert release_tags(settings.root, "orders-v{version}") == ["orders-v0.10.0", "orders-v0.9.0"]


def test_what_the_branch_gained_since_the_checkout_left_it_is_not_compared(settings: Settings) -> None:
    root = settings.root
    git(root, "checkout", "-q", "main")
    edit_specification(root, _asks_for_a_key, "0.4.0")
    commit(root)
    git(root, "checkout", "-q", "change")

    assert _compare(settings).refusals == []


def test_the_branch_is_found_on_a_remote_of_any_name(settings: Settings, tmp_path: Path) -> None:
    checkout = tmp_path / "checkout"
    git(tmp_path, "clone", "-q", "--origin", "upstream", "--branch", "change", str(settings.root), str(checkout))
    edit_specification(checkout, _asks_for_a_key)
    taken = Settings(checkout, "main", settings.release_tags, settings.services)

    report = _compare(taken)

    assert git(checkout, "branch", "--list", "main") == ""
    assert "an incompatible difference from main's 0.3.0" in report.refusals[-1]


def test_the_newest_common_commit_is_used_where_a_copy_of_the_branch_lags(
        settings: Settings, tmp_path: Path) -> None:
    """The local branch lags the remote's, whose newest commit the checkout holds."""

    checkout = tmp_path / "checkout"
    git(tmp_path, "clone", "-q", "--origin", "upstream", "--branch", "main", str(settings.root), str(checkout))
    git(settings.root, "checkout", "-q", "main")
    edit_specification(settings.root, _asks_for_a_key, "0.4.0")
    commit(settings.root)
    git(checkout, "checkout", "-q", "-b", "change")
    git(checkout, "pull", "-q", "upstream", "main")

    report = _compare(Settings(checkout, "main", settings.release_tags, settings.services))

    assert f"{ORDERS}compared with main, which holds 0.4.0: 0 incompatible difference(s)" in report.notes


def test_a_branch_that_cannot_be_found_is_refused_by_name(settings: Settings) -> None:
    git(settings.root, "remote", "add", "upstream", str(settings.root))

    with pytest.raises(Refused, match="the branch trunk shares no commit .* looked for in this checkout, upstream"):
        compare(settings, "trunk", None, _nothing)


def test_a_settings_file_below_the_repositorys_folder_is_compared_from_there(tmp_path: Path) -> None:
    settings = orders_repository(tmp_path / "repository" / "shop")
    repository(tmp_path / "repository")
    edit_specification(settings.root, _asks_for_a_key)

    assert _compare(settings).refusals


@pytest.mark.parametrize("text", ["[]", "{}", '{"info": {"version": null}}'])
def test_a_document_that_is_no_specification_is_refused(settings: Settings, text: str) -> None:
    (settings.root / SPECIFICATION).write_text(text, encoding="utf-8")

    (refusal,) = _compare(settings).refusals

    assert refusal.startswith(f"{ORDERS}it is not a specification `openapi-build check` accepts: ")


@pytest.mark.parametrize(("edit", "reads"), [
    (lambda d: operation(d, "read_order").pop("operationId"), "KeyError('operationId')"),
    (lambda d: d["paths"].update({"/orders": {"$ref": "#/paths/~1orders"}}), "KeyError('#/paths/~1orders')"),
    (lambda d: d["paths"].update({"/orders": {"$ref": "orders.json#/a"}}), "KeyError('orders.json#/a')"),
], ids=["no operationId", "a path that refers to itself", "a reference to another file"])
def test_an_operation_that_cannot_be_read_is_refused(settings: Settings, edit: Edit, reads: str) -> None:
    edit_specification(settings.root, edit)

    (refusal,) = _compare(settings).refusals

    assert refusal.startswith(ORDERS) and refusal.endswith(reads)


def test_a_schema_that_is_a_branch_of_itself_is_refused(settings: Settings) -> None:
    edit_specification(settings.root, lambda d: (
        d["components"]["schemas"].update(Endless={"anyOf": [{"$ref": "#/components/schemas/Endless"}, {"type": "string"}]}),
        _query(d, schema={"$ref": "#/components/schemas/Endless"})))
    commit(settings.root)
    git(settings.root, "branch", "-f", "main")

    (refusal,) = _compare(settings).refusals

    assert refusal.startswith(f"{ORDERS}it is not a specification")


def test_a_version_that_is_no_version_is_refused(settings: Settings) -> None:
    edit_specification(settings.root, lambda document: None, "next")

    assert _compare(settings).refusals == [f"{ORDERS}info.version is 'next', not a MAJOR.MINOR.PATCH version"]


def test_one_service_that_cannot_be_compared_leaves_the_others_compared(settings: Settings) -> None:
    file = settings.root / "openapi-build.toml"
    for name in ("absent", "broken"):
        file.write_text(f'{file.read_text("utf-8")}\n[[services]]\nname = "{name}"\nspecification = "{name}.json"\n',
                        encoding="utf-8")
    (settings.root / "broken.json").write_text("{", encoding="utf-8")
    edit_specification(settings.root, lambda d: d["paths"].pop("/orders/{order}"))
    (first, *others) = load(file).services

    refusals = _compare(dataclasses.replace(load(file), services=(*others, first))).refusals

    assert refusals[0] == "absent (absent.json): it does not exist"
    assert refusals[1].startswith("broken (broken.json): it is not JSON: ")
    assert f"{ORDERS}operation read_order: removed" in " ".join(refusals[2:])


@pytest.mark.parametrize(("edit", "says"), [
    (lambda d: d["info"].update(version="1.0"), "info.version is '1.0', not a MAJOR.MINOR.PATCH version"),
    (lambda d: operation(d, "read_order").pop("operationId"),
     "it is not a specification `openapi-build check` accepts: KeyError('operationId')"),
])
def test_what_the_branch_holds_that_is_no_specification_is_said_and_not_compared_with(
        settings: Settings, edit: Edit, says: str) -> None:
    good = (settings.root / SPECIFICATION).read_bytes()
    edit_specification(settings.root, edit)
    commit(settings.root)
    git(settings.root, "branch", "-f", "main")
    (settings.root / SPECIFICATION).write_bytes(good)

    report = _compare(settings)

    assert report.refusals == []
    assert f"{ORDERS}not compared with what main holds: {says}" in report.notes


class ShopRules:
    """Rules of a repository's own, which refuse a change of its region."""

    def problems(self, document: Mapping[str, Any]) -> Iterable[str]:
        raise AssertionError("a comparison checks nothing")

    def differences(self, old: Mapping[str, Any], new: Mapping[str, Any]) -> Iterable[str]:
        was, now = (document["info"].get("x-region") for document in (old, new))
        return [] if was == now else [f"the region was {was}, and is {now}"]


def test_a_repositorys_own_difference_is_reported_and_takes_a_version_as_the_tools_do(settings: Settings) -> None:
    def moved(document: Document) -> None:
        document["info"]["x-region"] = "north"

    edit_specification(settings.root, moved, "0.3.1")
    refusals = compare(settings, settings.branch, ShopRules(), _nothing).refusals
    edit_specification(settings.root, moved, "0.4.0")

    assert refusals == [
        f"{ORDERS}the region was None, and is north",
        f"{ORDERS}an incompatible difference from main's 0.3.0 takes 0.4.0 or later, and info.version is 0.3.1"]
    assert compare(settings, settings.branch, ShopRules(), _nothing).refusals == []


def test_rules_that_fail_leave_the_tools_own_differences(settings: Settings) -> None:
    class Failing(ShopRules):
        def differences(self, old: Mapping[str, Any], new: Mapping[str, Any]) -> Iterable[str]:
            raise Refused("the rules module shop_rules failed")

    edit_specification(settings.root, lambda d: operation(d, "read_order").update(operationId="show_order"))

    failed, own, _ = compare(settings, settings.branch, Failing(), _nothing).refusals

    assert failed == f"{ORDERS}compared with main: the rules module shop_rules failed"
    assert own.startswith(f"{ORDERS}operation read_order: removed")
