"""The one list of the services with a specification, held to the tree."""

from __future__ import annotations

from pathlib import Path

from api_service_fixtures import SHELF, shelf_tree
from api_specifications import (
    FIXTURE_CLIENTS,
    ROOT,
    SERVICES,
    Service,
    mapped_classes,
    unlisted_specifications,
    without_generated,
)


def test_every_listed_service_is_where_the_list_says() -> None:
    assert len({service.name for service in SERVICES}) == len(SERVICES)
    for service in (*SERVICES, *FIXTURE_CLIENTS):
        assert (ROOT / service.specification).is_file()
        assert (ROOT / service.package / "__init__.py").is_file()
        assert (ROOT / service.client / "__init__.py").is_file()


def test_every_specification_a_package_ships_is_listed() -> None:
    assert unlisted_specifications(ROOT) == []


def test_a_specification_no_entry_names_is_found(tmp_path: Path) -> None:
    shelf_tree(tmp_path)
    fixture = tmp_path / "shelf/src/shelf_service/fixtures/openapi.json"
    fixture.parent.mkdir()
    fixture.write_text("{}", encoding="utf-8")
    copied = tmp_path / SHELF.client / "generated" / "openapi.json"
    copied.parent.mkdir()
    copied.write_text("{}", encoding="utf-8")

    assert unlisted_specifications(tmp_path, ()) == [SHELF.specification]
    assert unlisted_specifications(tmp_path, (SHELF,)) == []


def test_a_mapping_is_read_where_there_is_one(tmp_path: Path) -> None:
    shelf_tree(tmp_path)

    assert mapped_classes(tmp_path, SHELF) == {"Item": "shelf_service.items.Item"}
    assert mapped_classes(tmp_path, Service("other", "other/src/other", "client/src/client")) == {}


def test_only_a_packages_own_generated_folder_is_left_out() -> None:
    source = Path("/tree/src")
    written = [source / "pkg/main.py", source / "pkg/generated.py", source / "pkg/api/generated/x.py",
               source / "generated/main.py"]
    generated = [source / "pkg/generated/__init__.py", source / "pkg/generated/models/item.py"]

    assert without_generated(source, [*written, *generated]) == written
