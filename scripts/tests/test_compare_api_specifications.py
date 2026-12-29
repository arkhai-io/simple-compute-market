"""A specification's version says when it breaks: each comparison over a temporary Git
repository, what a client sends and reads judged by the pinned oasdiff itself."""

from __future__ import annotations

import copy
import hashlib
import io
import json
import tarfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from api_service_fixtures import SHELF, need_oasdiff, shelf_document
from change_diff_fixtures import change_repo, commit, git
from compare_api_specifications import (
    Changelog,
    admits_a_break,
    differences,
    main,
    oasdiff_changelog,
    read_pins,
    release_tags,
    unpack_oasdiff,
)
from pinned_artifacts import Artifact, InstallError

Document = dict[str, Any]
Edit = Callable[[Document], object]


def _nothing(old: object, new: object) -> list[dict[str, Any]]:
    """oasdiff left out: what a test finds with this is found without it."""

    return []


@pytest.fixture(scope="module")
def oasdiff(tmp_path_factory: pytest.TempPathFactory) -> Changelog:
    return oasdiff_changelog(need_oasdiff(tmp_path_factory.mktemp("oasdiff")))


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The shelf's specification, 0.1.0, on `dev`, and a change's branch off it."""

    return change_repo(tmp_path, monkeypatch, {SHELF.specification: json.dumps(shelf_document())})


def _operation(document: Document, name: str) -> Document:
    return next(stated for item in document["paths"].values() for stated in item.values()
                if isinstance(stated, dict) and stated["operationId"] == name)


def _declared(document: Document, name: str) -> Document:
    return _operation(document, name)["x-scm-operation"]


def _edited(edit: Edit, version: str | None = None) -> Document:
    document = shelf_document()
    edit(document)
    if version:
        document["info"]["version"] = version
    return document


def _change(repo: Path, edit: Edit, version: str | None = None) -> None:
    (repo / SHELF.specification).write_text(json.dumps(_edited(edit, version)), encoding="utf-8")


def _compare(repo: Path, changelog: Changelog) -> int:
    return main([], root=repo, services=(SHELF,), changelog=changelog)


def _drop_value(document: Document) -> None:
    item = document["components"]["schemas"]["Item"]
    item["required"].remove("value")
    del item["properties"]["value"]


def test_a_required_answer_field_removed_under_one_version_is_refused(
        repo: Path, oasdiff: Changelog, capsys: pytest.CaptureFixture[str]) -> None:
    _change(repo, _drop_value)

    assert _compare(repo, oasdiff) == 1
    said = capsys.readouterr().out
    assert "shelf: operation read_item: removed the required property `value`" in said
    assert "an incompatible difference from dev's 0.1.0 takes 0.2.0 or later, and info.version is 0.1.0" in said


def test_a_minor_version_takes_a_break_before_1_0_0(
        repo: Path, oasdiff: Changelog, capsys: pytest.CaptureFixture[str]) -> None:
    _change(repo, _drop_value, "0.2.0")

    assert _compare(repo, oasdiff) == 0, capsys.readouterr().out


def test_a_role_added_under_a_patch_version_is_refused(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _change(repo, lambda document: _declared(document, "set_time")["roles"].append("buyer"), "0.1.1")

    assert _compare(repo, _nothing) == 1
    assert "shelf: operation set_time: roles adds buyer" in capsys.readouterr().out


def test_a_conditional_operation_become_always_served_is_refused(
        repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _change(repo, lambda document: _declared(document, "set_time").pop("served_when"), "0.1.1")

    assert _compare(repo, _nothing) == 1
    assert 'shelf: operation set_time: served_when was "injected-time", and is absent' in capsys.readouterr().out


def test_where_no_release_holds_it_the_branch_alone_is_compared_with(
        repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    git(repo, "tag", "marketplace-v0.5.0", "dev~1")

    assert _compare(repo, _nothing) == 0
    said = capsys.readouterr().out
    assert f"shelf: no release holds {SHELF.specification}" in said
    assert "shelf: compared with dev, which holds 0.1.0" in said


def test_a_specification_new_on_the_branch_has_nothing_to_compare_with(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    repo = change_repo(tmp_path, monkeypatch, {})
    (repo / SHELF.package).mkdir(parents=True)
    _change(repo, lambda document: None)

    assert _compare(repo, _nothing) == 0
    assert f"shelf: dev holds no {SHELF.specification}" in capsys.readouterr().out


def test_the_newest_release_holding_one_is_compared_with_beside_the_branch(
        repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A break `dev` holds already still differs from what was released."""

    git(repo, "tag", "marketplace-v0.9.0", "dev~1")
    git(repo, "tag", "marketplace-v0.10.0")
    broken = json.dumps(_edited(lambda document: _declared(document, "set_time")["roles"].append("buyer")))
    commit(repo, {SHELF.specification: broken})
    git(repo, "branch", "-f", "dev")
    git(repo, "tag", "unrelated-v9.0.0")

    assert _compare(repo, _nothing) == 1
    said = capsys.readouterr().out
    assert "compared with dev, which holds 0.1.0: 0 incompatible" in said
    assert "an incompatible difference from marketplace-v0.10.0's 0.1.0" in said


def test_release_tags_are_ordered_by_version(repo: Path) -> None:
    for tag in ("marketplace-v0.9.0", "marketplace-v0.10.0", "marketplace-v0.10.0-rc1", "registry-v3.0.0"):
        git(repo, "tag", tag)

    assert release_tags(repo) == ["marketplace-v0.10.0", "marketplace-v0.9.0"]


def test_what_dev_gained_since_the_change_left_it_is_not_the_change_s(
        repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    git(repo, "checkout", "-q", "dev")
    commit(repo, {SHELF.specification: json.dumps(
        _edited(lambda document: _declared(document, "set_time")["roles"].append("buyer"), "0.2.0"))})
    git(repo, "checkout", "-q", "feat/change")

    assert _compare(repo, _nothing) == 0, capsys.readouterr().out


@pytest.mark.parametrize(("edit", "problem"), [
    (lambda d: _declared(d, "read_item").update(signed_operation="item.get"),
     'operation read_item: signed_operation was "item.read", and is "item.get"'),
    (lambda d: _declared(d, "read_item")["roles"].remove("seller"), "operation read_item: roles removes seller"),
    (lambda d: _declared(d, "read_item").update(resource=None), "operation read_item: resource was "),
    (lambda d: _declared(d, "read_item").update(exact_retry="recorded"),
     'operation read_item: exact_retry was "rerun", and is "recorded"'),
    (lambda d: _declared(d, "read_archive").pop("resource"), "operation read_archive: resource was null, and is absent"),
    (lambda d: _operation(d, "list_items").update({"x-scm-operation": {"access": "public", "signed_operation": "x"}}),
     'operation list_items: access was "unsigned", and is "public"'),
    (lambda d: _declared(d, "read_item").update(served_when="archive"),
     'operation read_item: served_when was absent, and is "archive"'),
    (lambda d: _operation(d, "read_item")["security"].remove({}), "operation read_item: security was "),
    (lambda d: d["components"]["securitySchemes"]["read_key"].update(name="X-Key"),
     "operation read_item: security was "),
    (lambda d: d.update(security=[{"read_key": []}]), "operation list_items: security was [], and is "),
    (lambda d: d["x-scm-service"].update(request_profile="another"), "x-scm-service.request_profile was "),
    (lambda d: d["paths"].pop("/archive"), "operation read_archive: removed"),
    (lambda d: _operation(d, "list_items").update(operationId="all_items"), "operation list_items: removed, or given"),
    (lambda d: d["paths"].update({"/filed": d["paths"].pop("/archive")}),
     'operation read_archive: path was "/archive", and is "/filed"'),
    (lambda d: d["paths"]["/archive"].update(post=d["paths"]["/archive"].pop("get")),
     'operation read_archive: method was "GET", and is "POST"'),
])
def test_each_change_of_how_an_operation_is_called_is_incompatible(edit: Edit, problem: str) -> None:
    found = differences(shelf_document(), _edited(edit), _nothing)

    assert any(each.startswith(problem) for each in found), found


@pytest.mark.parametrize("edit", [
    lambda d: _declared(d, "read_item")["roles"].reverse(),
    lambda d: _operation(d, "read_item")["security"].reverse(),
    lambda d: d["components"]["securitySchemes"]["read_key"].update(description="A key."),
    lambda d: d["x-scm-service"]["conditions"].update(archive="Other words."),
    lambda d: _declared(d, "read_item")["roles"].append("seller"),
    lambda d: _declared(d, "raise_item")["resource"].setdefault("percent_encode", False),
])
def test_the_same_admission_stated_otherwise_is_no_difference(edit: Edit) -> None:
    assert differences(shelf_document(), _edited(edit), _nothing) == []


def _query(document: Document, **stated: Any) -> None:
    _operation(document, "list_items")["parameters"] = [
        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}, **stated}]


@pytest.mark.parametrize(("edit", "operation"), [
    (lambda d: d["components"]["schemas"]["ItemCreate"]["required"].append("note"), "create_item"),
    (lambda d: d["components"]["schemas"]["Item"]["properties"].update(value={"type": ["integer", "null"]}), "read_item"),
    (lambda d: _operation(d, "create_item")["responses"].pop("409"), "create_item"),
    (lambda d: d["components"]["schemas"]["Item"]["properties"].pop("note"), "read_item"),
    (lambda d: d["components"]["schemas"]["Item"]["properties"]["note"].update(writeOnly=True), "read_item"),
    (lambda d: _operation(d, "list_items").pop("parameters"), "list_items"),
    (lambda d: _query(d, schema={"type": "integer", "default": 5}), "list_items"),
    (lambda d: _query(d, schema={"type": "integer"}), "list_items"),
    (lambda d: d["components"]["schemas"]["ItemCreate"]["properties"]["note"].update(default="none"), "create_item"),
    (lambda d: _operation(d, "list_items")["responses"]["200"].pop("headers"), "list_items"),
], ids=["request field required", "answer field nullable", "refusal removed",
        "optional answer field removed", "optional answer field withheld", "query removed", "default changed", "default removed",
        "default added", "optional answer header removed"])
def test_what_breaks_a_client_names_its_operation(oasdiff: Changelog, edit: Edit, operation: str) -> None:
    old = _edited(_query)
    _operation(old, "list_items")["responses"]["200"]["headers"] = {"X-Total": {"schema": {"type": "string"}}}
    new = copy.deepcopy(old)
    edit(new)

    assert any(each.startswith(f"operation {operation}: ") for each in differences(old, new, oasdiff))


@pytest.mark.parametrize("edit", [
    lambda d: d["components"]["schemas"]["Item"]["properties"].update(extra={"type": "string"}),
    lambda d: d["components"]["schemas"]["ItemCreate"]["properties"].update(extra={"type": ["string", "null"]}),
    lambda d: d["components"]["schemas"]["Item"]["properties"].update(note={"type": "string"}),
    lambda d: d["paths"].update({"/more": {"get": {**_operation(d, "list_items"), "operationId": "list_more"}}}),
    lambda d: _operation(d, "list_items").update(description="Other words."),
], ids=["optional answer field", "optional request field", "answer never null", "operation", "description"])
def test_what_every_client_survives_needs_no_version(oasdiff: Changelog, edit: Edit) -> None:
    assert differences(shelf_document(), _edited(edit), oasdiff) == []


def test_another_way_of_writing_a_query_list_is_a_break() -> None:
    old = _edited(lambda d: _query(d, schema={"type": "array", "items": {"type": "string"}}))
    new = copy.deepcopy(old)
    limit = _operation(new, "list_items")["parameters"][0]
    limit.update(style="form", explode=True)

    assert differences(old, new, _nothing) == []
    limit.update(explode=False)
    assert differences(old, new, _nothing) == [
        "operation list_items: query parameter limit was written in the style form, exploded, "
        "and is written in the style form, joined"]


def test_a_change_of_security_is_reported_once(oasdiff: Changelog) -> None:
    found = differences(shelf_document(), _edited(lambda d: _operation(d, "read_item")["security"].remove({})), oasdiff)

    assert len(found) == 1


@pytest.mark.parametrize("marks", [
    {"deprecated": True, "x-sunset": "2020-01-01"}, {"x-stability-level": "alpha"}], ids=["past its sunset", "alpha"])
def test_a_mark_excuses_no_break(oasdiff: Changelog, marks: dict[str, Any]) -> None:
    """oasdiff alone says nothing of these."""

    old = _edited(_query)
    for marked in (_operation(old, "read_archive"), _operation(old, "read_item"),
                   _operation(old, "list_items")["parameters"][0], old["components"]["schemas"]["Item"]["properties"]["value"]):
        marked.update(marks)
    new = copy.deepcopy(old)
    del new["paths"]["/archive"]
    _operation(new, "list_items").pop("parameters")
    _drop_value(new)

    found = differences(old, new, oasdiff)

    assert any(each.startswith("operation read_archive: removed") for each in found), found
    assert any(each.startswith("operation list_items: ") and "`limit`" in each for each in found), found
    assert any(each.startswith("operation read_item: ") and "`value`" in each for each in found), found


def test_a_property_named_as_a_mark_is_compared(oasdiff: Changelog) -> None:
    old = _edited(lambda d: d["components"]["schemas"]["Item"]["properties"].update(deprecated={"type": "boolean"}))

    assert any("`deprecated`" in each for each in differences(old, shelf_document(), oasdiff))


_LAMP, _BOOK, _CHAIR = ({"type": "object", "required": [name], "properties": {name: {"type": "string"}}}
                        for name in ("lamp", "book", "chair"))
_ANY_OBJECT = {"type": "object", "additionalProperties": True}
_NULL = {"type": "null"}


def _noted(schema: str, note: Document) -> Document:
    """The shelf's specification, with `note` as the schema of that field of `schema`."""

    return _edited(lambda d: d["components"]["schemas"][schema]["properties"].update(note=note))


@pytest.mark.parametrize("union", ["anyOf", "oneOf"])
def test_a_union_breaks_what_it_narrows_and_not_what_it_adds_to(oasdiff: Changelog, union: str) -> None:
    two, three = {union: [_LAMP, _BOOK]}, {union: [_LAMP, _BOOK, _CHAIR]}

    def breaks(schema: str, old: Document, new: Document) -> bool:
        return bool(differences(_noted(schema, old), _noted(schema, new), oasdiff))

    for old, new in ((_ANY_OBJECT, two), ({"type": "object"}, {"type": "object", **two}), (three, two)):
        assert breaks("ItemCreate", old, new)
        assert breaks("Item", new, old)
    assert not breaks("ItemCreate", two, three)
    assert not breaks("Item", three, two)


@pytest.mark.parametrize(("old", "new", "breaks"), [
    ({"type": "integer", "maximum": 200}, {"type": "integer", "maximum": 50}, True),
    ({"type": "integer", "maximum": 50}, {"type": "integer", "maximum": 200}, False),
    ({"type": "string"}, {"type": "string", "maxLength": 5}, True),
    ({"type": "string"}, {"type": "string", "enum": ["a"]}, True),
    ({"type": "string", "enum": ["a"]}, {"type": "string", "enum": ["a", "b"]}, False),
])
def test_a_limit_of_an_optional_parameter_is_compared(
        oasdiff: Changelog, old: Document, new: Document, breaks: bool) -> None:
    """An optional value is written as a union with null, whose branches oasdiff alone does
    not compare."""

    before, after = (_edited(lambda d: _query(d, schema={"anyOf": [value, _NULL], "title": "Limit"}))
                     for value in (old, new))

    assert bool(differences(before, after, oasdiff)) is breaks


_TEXT = {"type": "string"}


def _listed(values: Document) -> Document:
    """The shelf's specification, its list of items taking a list of `values` in its query."""

    return _edited(lambda d: _query(d, schema={"anyOf": [{"type": "array", "items": values}, _NULL]}))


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
    assert all(each.startswith("operation list_items: ") and "`query parameter limit" in each for each in found)


_TAGS = {"$ref": "#/components/schemas/Tags"}


@pytest.mark.parametrize("named", [
    _TAGS, {"$ref": "#/components/schemas/Labels"}, {"anyOf": [_TAGS, _NULL]}, {"allOf": [_TAGS]},
], ids=["named", "named twice", "or null", "allOf"])
def test_a_query_list_is_compared_however_its_schema_names_it(oasdiff: Changelog, named: Document) -> None:
    def tagged(tags: Document) -> Document:
        document = _edited(lambda d: _query(d, schema=named))
        document["components"]["schemas"].update(Labels=_TAGS, Tags={"type": "array", "items": _TEXT, **tags})
        return document

    for narrower in ({"items": {**_TEXT, "maxLength": 5}}, {"uniqueItems": True}, {"maxItems": 2}):
        found = differences(tagged({}), tagged(narrower), oasdiff)
        assert found and all(each.startswith("operation list_items: ") for each in found)
        assert differences(tagged(narrower), tagged(narrower), oasdiff) == []


@pytest.mark.parametrize("schema", [
    True, {"anyOf": [True, _NULL]}, {"$ref": "#/components/schemas/Item/properties/note"},
], ids=["true", "a branch of true", "a property's"])
def test_a_parameter_of_any_schema_is_compared(oasdiff: Changelog, schema: Any) -> None:
    document = _edited(lambda d: _query(d, schema=schema))

    assert differences(document, document, oasdiff) == []


def test_a_query_list_made_one_value_is_a_break(oasdiff: Changelog) -> None:
    one, several = (_edited(lambda d: _query(d, schema=schema))
                    for schema in (_TEXT, {"type": "array", "items": _TEXT}))

    assert len(differences(several, one, oasdiff)) == 1
    assert differences(one, several, oasdiff) == []


def _headed(value: Document) -> Document:
    """The shelf's specification, its list of items answering a header of `value`."""

    return _edited(lambda d: _operation(d, "list_items")["responses"]["200"].update(
        headers={"X-Order": {"required": True, "schema": value}}))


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
    assert all(each.startswith("operation list_items: ") and "`header X-Order`" in each for each in found)


def test_a_parameter_or_header_that_comes_or_goes_is_judged_where_it_stands(oasdiff: Changelog) -> None:
    for stating in (_listed(_TEXT), _headed(_TEXT)):
        without = _edited(lambda d: _operation(d, "list_items").pop("parameters", None))

        assert len(differences(stating, without, oasdiff)) == 1
        assert differences(without, stating, oasdiff) == []


def test_a_shared_parameter_and_answer_are_compared_where_they_are_used(oasdiff: Changelog) -> None:
    def shared(values: Document, header: Document) -> Document:
        document = shelf_document()
        for kind, name, stated in (
            ("schemas", "Tags", {"type": "array", "items": values}),
            ("parameters", "Tags", {"name": "tags", "in": "query", "schema": {"$ref": "#/components/schemas/Tags"}}),
            ("headers", "Order", {"schema": header}),
            ("responses", "Items", {"description": "Items.", "headers": {"X-Order": {"$ref": "#/components/headers/Order"}}}),
        ):
            document["components"].setdefault(kind, {})[name] = stated
        for name in ("list_items", "read_archive"):
            _operation(document, name).update(
                parameters=[{"$ref": "#/components/parameters/Tags"}],
                responses={"200": {"$ref": "#/components/responses/Items"}})
        return document

    found = differences(shared(_TEXT, {**_TEXT, "enum": ["a"]}), shared({**_TEXT, "maxLength": 5}, _TEXT), oasdiff)

    assert sorted((each.split(":")[0], "header" in each) for each in found) == [
        (f"operation {name}", header) for name in ("list_items", "read_archive") for header in (False, True)]


def test_a_named_enum_beside_null_is_compared_by_its_values(oasdiff: Changelog) -> None:
    text, kind = _noted("ItemCreate", {"type": "string"}), {"$ref": "#/components/schemas/Kind"}
    named = _noted("ItemCreate", {"anyOf": [kind, _NULL]})
    named["components"]["schemas"]["Kind"] = {"type": "string", "enum": ["lamp", "book"]}

    assert any(each.startswith("operation create_item: ") for each in differences(text, named, oasdiff))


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


def test_a_document_oasdiff_cannot_read_is_an_error(
        repo: Path, oasdiff: Changelog, capsys: pytest.CaptureFixture[str]) -> None:
    _change(repo, lambda document: document.update(paths={"/items": {"get": {"operationId": []}}}))

    assert _compare(repo, oasdiff) == 2
    assert "ERROR: " in capsys.readouterr().err


@pytest.mark.parametrize("text", ["[]", "{}", '{"info": {"version": null}}'])
def test_a_document_that_is_no_specification_is_an_error(
        repo: Path, capsys: pytest.CaptureFixture[str], text: str) -> None:
    (repo / SHELF.specification).write_text(text, encoding="utf-8")

    assert _compare(repo, _nothing) == 2
    assert "is not a specification" in capsys.readouterr().err


@pytest.mark.parametrize("missing", ["operationId", "x-scm-operation"])
def test_an_operation_without_what_every_one_states_is_an_error(
        repo: Path, capsys: pytest.CaptureFixture[str], missing: str) -> None:
    _change(repo, lambda document: _operation(document, "read_item").pop(missing))

    assert _compare(repo, _nothing) == 2
    assert f"accepts: KeyError('{missing}')" in capsys.readouterr().err


def test_a_version_that_is_no_version_is_an_error(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _change(repo, lambda document: None, "next")

    assert _compare(repo, _nothing) == 2
    assert "info.version is 'next'" in capsys.readouterr().err


def test_the_repository_pins_one_archive_for_each_platform_by_its_digest() -> None:
    pins = read_pins()

    assert set(pins) == {"linux_x64", "linux_arm64", "darwin_x64", "darwin_arm64"}
    assert all("/oasdiff/oasdiff/releases/download/v" in pin.url and int(pin.sha256, 16) and len(pin.sha256) == 64
               for pin in pins.values())


def test_the_pinned_archive_alone_is_unpacked(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        info = tarfile.TarInfo("oasdiff")
        info.size = len(b"compare")
        tar.addfile(info, io.BytesIO(b"compare"))
    pin = Artifact("https://example.invalid/oasdiff.tgz", hashlib.sha256(buffer.getvalue()).hexdigest())

    def unpack(name: str, content: bytes, platform: str = "linux_x64") -> Path:
        return unpack_oasdiff(tmp_path / name, pins={"linux_x64": pin}, cache=tmp_path / name / "cache",
                              fetch=lambda url: content, platform_=platform)

    assert unpack("pinned", buffer.getvalue()).read_bytes() == b"compare"
    with pytest.raises(InstallError, match="nothing was installed"):
        unpack("another", b"another program")
    with pytest.raises(InstallError, match="pins no oasdiff for plan9_x64"):
        unpack("elsewhere", buffer.getvalue(), "plan9_x64")
