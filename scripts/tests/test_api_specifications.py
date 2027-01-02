"""The settings the build tool reads, held to this repository's projects."""

from __future__ import annotations

from pathlib import Path

import pytest

import api_specifications
from api_specifications import (
    ROOT,
    SETTINGS_FILE,
    class_mappings,
    generated_folders,
    settings,
    undefined_classes,
    unlisted_specifications,
    without_generated,
)
from change_diff_fixtures import write

_COMPARE = '[compare]\nbranch = "main"\nrelease-tags = "v{version}"\n'
_SETTINGS = f"""{_COMPARE}
[[services]]
name = "shelf"
specification = "shelf/src/shelf_service/openapi.json"

[services.python-classes]
folder = "shelf/src/shelf_service/generated"
mapping = "shelf/src/shelf_service/api-classes.toml"

[[test-clients]]
name = "fixture"
specification = "shelf/src/shelf_service/fixtures/openapi.json"

[test-clients.python-client]
folder = "shelf/tests/client/generated"
"""


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A repository of one project, its settings naming every specification it ships."""

    for path, text in {
        SETTINGS_FILE: _SETTINGS,
        "shelf/pyproject.toml": '[project]\nname = "shelf"\nversion = "0.1.0"\n',
        "shelf/src/shelf_service/__init__.py": "class Shelf:\n    pass\n",
        "shelf/src/shelf_service/items.py": "class Item:\n    pass\n\n\ndef Shown():\n    pass\n",
        "shelf/src/shelf_service/openapi.json": "{}",
        "shelf/src/shelf_service/api-classes.toml":
            '[classes]\nItem = "shelf_service.items.Item"\nShelf = "shelf_service.Shelf"\n',
        "shelf/src/shelf_service/fixtures/openapi.json": "{}",
    }.items():
        write(tmp_path, path, text)
    return tmp_path


def test_every_service_is_where_the_settings_say() -> None:
    stated = settings()
    assert "registry" in {service.name for service in stated.services}
    for service in (*stated.services, *stated.test_clients):
        assert (ROOT / service.specification).is_file()
    for folder in generated_folders(ROOT):
        assert (folder.parent / "__init__.py").is_file()


def test_this_repository_passes() -> None:
    assert api_specifications.main() == 0


def test_a_tree_whose_settings_name_all_it_ships_passes(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert api_specifications.main(tree) == 0
    assert capsys.readouterr().out.startswith("OK: ")


@pytest.mark.parametrize("path", ["shelf/src/shelf_service/other/openapi.json", "shelf/src/shelf_service/v2/openapi.json"])
def test_a_specification_the_settings_do_not_name_is_refused(
        tree: Path, capsys: pytest.CaptureFixture[str], path: str) -> None:
    write(tree, path, "{}")

    assert unlisted_specifications(tree) == [path]
    assert api_specifications.main(tree) == 1
    assert capsys.readouterr().err == f"ERROR: {path}: {SETTINGS_FILE} does not name it\n"


def test_a_generated_folders_copy_and_a_file_outside_a_package_need_no_name(tree: Path) -> None:
    write(tree, "shelf/src/shelf_service/generated/openapi.json", "{}")
    write(tree, "shelf/tests/openapi.json", "{}")

    assert unlisted_specifications(tree) == []


@pytest.mark.parametrize("missing", [
    "shelf_service.items.Gone", "shelf_service.items.Shown", "shelf_service.gone.Item", "elsewhere.Item", "Item"])
def test_a_mapped_class_no_project_defines_is_refused(
        tree: Path, capsys: pytest.CaptureFixture[str], missing: str) -> None:
    mapping = "shelf/src/shelf_service/api-classes.toml"
    write(tree, mapping, f'[classes]\nShelf = "shelf_service.Shelf"\nItem = "{missing}"\n')

    problem = f"{mapping}: Item is mapped to {missing}, which no module here defines"
    assert list(undefined_classes(tree)) == [problem]
    assert api_specifications.main(tree) == 1
    assert capsys.readouterr().err == f"ERROR: {problem}\n"


def test_settings_that_cannot_be_read_are_a_refusal(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tree, SETTINGS_FILE, _COMPARE + "surprise = 1\n")

    assert api_specifications.main(tree) == 1
    assert "surprise" in capsys.readouterr().err


def test_a_mapping_that_cannot_be_read_hides_no_other_problem(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tree, "shelf/src/shelf_service/api-classes.toml", "[classes\n")
    write(tree, "shelf/src/shelf_service/v2/openapi.json", "{}")

    assert api_specifications.main(tree) == 1
    unlisted, unreadable = capsys.readouterr().err.splitlines()
    assert "v2/openapi.json" in unlisted
    assert "api-classes.toml" in unreadable


def test_the_folders_and_the_mappings_are_those_the_settings_name(tree: Path) -> None:
    assert generated_folders(tree) == [
        tree / "shelf/src/shelf_service/generated", tree / "shelf/tests/client/generated"]
    assert class_mappings(tree) == [tree / "shelf/src/shelf_service/api-classes.toml"]


def test_a_tree_with_no_settings_generates_nothing(tmp_path: Path) -> None:
    assert generated_folders(tmp_path) == class_mappings(tmp_path) == []


def test_only_a_folder_the_settings_name_is_left_out(tree: Path) -> None:
    source = tree / "shelf/src"
    written = [source / "shelf_service/main.py", source / "shelf_service/generated.py",
               source / "shelf_service/api/generated/x.py", tree / "other/src/other/generated/x.py"]
    generated = [source / "shelf_service/generated/__init__.py", source / "shelf_service/generated/models/item.py"]

    assert without_generated(tree, [*written, *generated]) == written
