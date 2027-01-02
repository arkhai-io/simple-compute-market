"""Each specification's TypeScript client compiles under the pinned compiler, or the
specification is named."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from openapi_build.settings import Settings, load
from openapi_build.typescript import compile_typescript
from tests.fixtures.orders import SPECIFICATION, edit_specification, orders_repository
from tests.fixtures.programs import need_node, need_openapi_generator, need_typescript


@pytest.fixture
def settings(tmp_path: Path, tmp_path_factory: pytest.TempPathFactory) -> Settings:
    need_openapi_generator()
    need_node()
    need_typescript(tmp_path_factory.mktemp("typescript"))
    return orders_repository(tmp_path)


def _files(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def test_every_services_client_compiles_and_nothing_is_left_in_the_tree(settings: Settings) -> None:
    before = _files(settings.root)
    # A test client is not compiled: this one's specification could not be read.
    (settings.root / "clients/orders/tests/prices.json").write_text("{", encoding="utf-8")
    before["clients/orders/tests/prices.json"] = b"{"

    report = compile_typescript(settings)

    assert report.refusals == []
    assert report.done == "a TypeScript client of 1 specification compiles under strict checking."
    assert _files(settings.root) == before


def test_a_specification_whose_client_does_not_compile_is_named(settings: Settings) -> None:
    # Two members whose names a TypeScript client writes as one.
    edit_specification(settings.root, lambda document: document["components"]["schemas"]["Order"]["properties"].update(
        placed_by={"type": "string"}, placedBy={"type": "string"}))

    (refusal,) = compile_typescript(settings).refusals

    assert refusal.startswith(f"orders ({SPECIFICATION}): its TypeScript client does not compile: ")
    assert "error TS" in refusal


def test_a_specification_with_no_client_to_compile_is_named_beside_the_others(settings: Settings) -> None:
    file = settings.root / "openapi-build.toml"
    for name, document in (("broken", {"paths": []}), ("unnamed", {"info": {}, "paths": {}})):
        (settings.root / f"{name}.json").write_text(json.dumps(document), encoding="utf-8")
    file.write_text("".join([file.read_text("utf-8"), *(
        f'\n[[services]]\nname = "{name}"\nspecification = "{name}.json"\n' for name in ("absent", "broken", "unnamed"))]),
        encoding="utf-8")

    absent, broken, refused = compile_typescript(load(file)).refusals

    assert absent == "absent (absent.json): it does not exist"
    assert broken.startswith("broken (broken.json): it is not a specification `openapi-build check` accepts: ")
    assert refused.startswith("unnamed (unnamed.json): no TypeScript client can be made from it: ")
