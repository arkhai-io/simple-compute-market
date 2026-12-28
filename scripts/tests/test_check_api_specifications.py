"""What the build refuses of a specification, each refusal naming where it is."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from api_service_fixtures import SHELF, edit_document, shelf_tree
from api_specifications import ROOT, SERVICES
from check_api_specifications import main, problems

Edit = Callable[[dict[str, Any]], object]


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    return shelf_tree(tmp_path)


def _renamed(**names: str) -> Edit:
    def edit(document: dict[str, Any]) -> None:
        for item in document["paths"].values():
            for stated in item.values():
                if isinstance(stated, dict) and stated.get("operationId") in names:
                    stated["operationId"] = names[stated["operationId"]]
    return edit


def test_every_listed_specification_passes() -> None:
    assert [problem for service in SERVICES for problem in problems(ROOT, service)] == []


def test_a_specification_that_can_be_served_and_generated_from_passes(
        tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(root=tree, services=(SHELF,)) == 0
    assert capsys.readouterr().out == "OK: 1 specifications can be served and generated from.\n"


SERVERS = "servers is stated; a service adds its own from the request's root path"
REFUSALS: dict[str, tuple[Edit, str]] = {
    "structure": (
        lambda document: document["paths"]["/items"]["get"].update(parameters=[{"name": "x"}]),
        "operation list_items: parameters.0: "),
    "document structure": (lambda document: document.pop("info"), "document: "),
    "the reader's": (
        lambda document: document["paths"]["/items"]["post"]["x-scm-operation"].update(access="secret"),
        "operation create_item: x-scm-operation.access is 'secret'"),
    "servers": (lambda document: document.update(servers=[{"url": "/x"}]), SERVERS),
    "a path's servers": (
        lambda document: document["paths"]["/items"].update(servers=[{"url": "/x"}]), f"path /items: {SERVERS}"),
    "an operation's servers": (
        lambda document: document["paths"]["/items"]["get"].update(servers=[{"url": "/x"}]),
        f"operation list_items: {SERVERS}"),
    "camel case": (_renamed(list_items="listItems"), "operation listItems: operationId is not a method name"),
    "a doubled underscore": (_renamed(list_items="list__items"), "operation list__items: operationId is not"),
    "a keyword": (_renamed(list_items="import"), "operation import: operationId is not a method name"),
    "a name another takes in TypeScript": (
        _renamed(list_items="page_2_items", read_item="page2_items"),
        "operationId gives a client the method page2Items, as "),
    "a name another takes in Python": (
        _renamed(read_item="list_items_sync"), "operationId gives a client the method listItemsSync, as "),
}


@pytest.mark.parametrize("refusal", list(REFUSALS))
def test_each_refusal_names_the_operation_and_the_field(tree: Path, refusal: str) -> None:
    edit, expected = REFUSALS[refusal]
    edit_document(tree, edit)

    found = problems(tree, SHELF)

    assert found and all(problem.startswith("shelf: ") for problem in found)
    assert any(expected in problem for problem in found), found


@pytest.mark.parametrize(("row", "expected"), [
    ('Lost = "shelf_service.items.Item"', "Lost is no schema of the specification"),
    ('Item = "shelf_service.items.Box"', "Item is mapped to shelf_service.items.Box, which no module here defines"),
    ('Item = "shelf_service.boxes.Item"', "Item is mapped to shelf_service.boxes.Item, which no module"),
    ('Item = "Item"', "Item is mapped to Item, which no module"),
])
def test_a_mapping_row_naming_no_schema_or_no_class_is_refused(tree: Path, row: str, expected: str) -> None:
    (tree / SHELF.class_mapping).write_text(f"[classes]\n{row}\n", encoding="utf-8")

    (problem,) = problems(tree, SHELF)

    assert problem.startswith(f"shelf: {SHELF.class_mapping}: {expected}")


def test_an_absent_or_unreadable_specification_is_named(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tree / SHELF.specification).write_text("{", encoding="utf-8")
    assert problems(tree, SHELF)[0].startswith(f"shelf: {SHELF.specification} is not JSON")

    (tree / SHELF.specification).unlink()
    assert main(root=tree, services=(SHELF,)) == 1
    assert f"shelf: {SHELF.specification} does not exist" in capsys.readouterr().out
