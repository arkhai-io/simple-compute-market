"""What each generator is run with."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from openapi_build import writers
from openapi_build.openapi_generator import Installed
from openapi_build.settings import Settings
from tests.fixtures.orders import (
    SPECIFICATION,
    Document,
    edit_specification,
    operation,
    orders_repository,
    orders_service,
)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return orders_repository(tmp_path / "repository")


class Recorded:
    """Runs nothing, keeps what it was asked to run and the document it was given, and
    leaves the folder or the file its generator would."""

    def __init__(self) -> None:
        self.command: list[str] = []
        self.environment: Mapping[str, str] | None = None
        self.document: dict[str, object] = {}

    def __call__(self, command: Sequence[str], directory: Path, environment: Mapping[str, str] | None = None) -> str:
        self.command, self.environment = list(command), environment
        if "--input-spec" in command:
            self.document = json.loads(Path(command[command.index("--input-spec") + 1]).read_bytes())
            (directory / "output" / "orders_client" / "generated").mkdir(parents=True)
        else:
            self.document = json.loads(Path(command[command.index("--input") + 1]).read_bytes())
            Path(command[command.index("--output") + 1]).touch()
        return ""


def _client(settings: Settings, into: Path) -> Recorded:
    service, run = orders_service(settings), Recorded()
    writers.write(settings.root, service, service.outputs[1], into, run, lambda: Installed(Path("java"), Path("g.jar")))
    return run


def test_the_client_generator_is_handed_no_template_and_no_setting_of_the_users(
        settings: Settings, tmp_path: Path) -> None:
    run = _client(settings, tmp_path / "into")

    stated = run.command[run.command.index("generate") + 1:]
    assert stated[::2] == [
        "--generator-name", "--input-spec", "--output", "--additional-properties", "--global-property"]
    assert stated[1] == "python"
    assert "packageName=orders_client.generated" in stated[7]
    assert run.environment is not None and set(run.environment) == {"HOME", "LC_ALL"}


def test_the_client_generator_reads_no_tag_and_no_boolean_held_to_one_value(
        settings: Settings, tmp_path: Path) -> None:
    edit_specification(settings.root, lambda document: operation(document, "list_orders").update(
        tags=["Orders"], parameters=[{"name": "open", "in": "query", "schema": {"type": "boolean", "const": True}}]))

    document = json.dumps(_client(settings, tmp_path / "into").document)

    assert '"tags"' not in document and '"const"' not in document
    assert '"const"' in (settings.root / SPECIFICATION).read_text("utf-8")


def test_the_client_generator_reads_in_place_a_path_stated_elsewhere(settings: Settings, tmp_path: Path) -> None:
    def elsewhere(document: Document) -> None:
        document["components"]["pathItems"] = {"Orders": document["paths"]["/orders"]}
        document["paths"]["/orders"] = {"$ref": "#/components/pathItems/Orders"}

    in_place = _client(settings, tmp_path / "in place").document["paths"]
    edit_specification(settings.root, elsewhere)

    assert _client(settings, tmp_path / "elsewhere").document["paths"] == in_place


def test_a_client_holds_its_specification_as_it_is_written(settings: Settings, tmp_path: Path) -> None:
    _client(settings, tmp_path / "into")

    assert (tmp_path / "into" / "openapi.json").read_bytes() == (settings.root / SPECIFICATION).read_bytes()


def test_the_class_generator_runs_from_its_lock_on_its_own_python(settings: Settings, tmp_path: Path) -> None:
    into, run = tmp_path / "into", Recorded()
    into.mkdir()
    service = orders_service(settings)

    writers.write(settings.root, service, service.outputs[0], into, run)

    before = run.command[:run.command.index("datamodel-codegen")]
    assert before == ["uv", "run", "--isolated", "--locked", "--python", ">=3.13,<3.14",
                      "--project", str(writers.CLASS_GENERATOR)]
    assert json.loads(run.command[-1]) == {"Line": "orders_service.lines.Line"}


def _classes_schemas(settings: Settings, into: Path) -> dict[str, Document]:
    into.mkdir()
    service, run = orders_service(settings), Recorded()
    writers.write(settings.root, service, service.outputs[0], into, run)
    schemas: dict[str, Document] = run.document["components"]["schemas"]  # type: ignore[index]
    return schemas


def test_the_class_generator_reads_every_open_schema_as_stated_open(settings: Settings, tmp_path: Path) -> None:
    closed, typed = {"type": "object", "additionalProperties": False}, {"additionalProperties": {"type": "integer"}}
    inner = {"properties": {"a": {"type": "string"}}}
    edit_specification(settings.root, lambda document: document["components"]["schemas"].update(
        Closed=closed, Typed={"type": "object", **typed}, Unevaluated={**inner, "unevaluatedProperties": False},
        Listed={"type": "array", "items": inner}, Mapped={"type": "object", "additionalProperties": inner},
        Either={"oneOf": [inner, closed]}, Both={"allOf": [inner]}, Nullable={"type": ["object", "null"]},
        Named={"type": "object", "properties": {"properties": inner, "type": {"type": "string", "default": "object"}}},
        Text={"type": "string", "default": "object"},
        Any={"anyOf": [inner]}, Tuple={"prefixItems": [inner]}, Patterned={"patternProperties": {"^x-": inner}},
        Defining={"$defs": {"Inner": inner}}))

    schemas = _classes_schemas(settings, tmp_path / "into")

    opened = {**inner, "additionalProperties": True}
    assert schemas["Order"]["additionalProperties"] is True
    assert schemas["OrderChange"]["additionalProperties"] is False
    assert (schemas["Closed"], schemas["Typed"]) == (closed, {"type": "object", **typed})
    assert schemas["Unevaluated"] == {**inner, "unevaluatedProperties": False}
    assert schemas["Listed"]["items"] == schemas["Mapped"]["additionalProperties"] == opened
    assert (schemas["Either"]["oneOf"], schemas["Both"]["allOf"]) == ([opened, closed], [opened])
    assert schemas["Any"]["anyOf"] == schemas["Tuple"]["prefixItems"] == [opened]
    assert schemas["Patterned"]["patternProperties"] == {"^x-": opened}
    assert schemas["Defining"]["$defs"] == {"Inner": opened}
    assert schemas["Nullable"]["additionalProperties"] is True
    assert schemas["Named"]["properties"] == {"properties": opened, "type": {"type": "string", "default": "object"}}
    assert schemas["Text"] == {"type": "string", "default": "object"}


def test_marking_a_schema_open_leaves_the_specification_as_it_is(settings: Settings, tmp_path: Path) -> None:
    before = (settings.root / SPECIFICATION).read_bytes()

    _classes_schemas(settings, tmp_path / "into")

    assert (settings.root / SPECIFICATION).read_bytes() == before
