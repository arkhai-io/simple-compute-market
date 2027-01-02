"""What each output holds: the settings each generator is given, and the files kept of what
it writes."""

from __future__ import annotations

import json
import shutil
import tempfile
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from openapi_build import documents, openapi_generator, programs
from openapi_build.errors import Refused
from openapi_build.openapi_generator import Tools
from openapi_build.programs import Run
from openapi_build.settings import Kind, Output, Service, import_name

CLASS_GENERATOR = Path(__file__).resolve().with_name("class_generator")
#: The module of a folder of classes that holds them.
CLASSES_MODULE = "models.py"
#: The name a client's own copy of its specification takes.
CLIENTS_SPECIFICATION = "openapi.json"

#: A schema's types are not converted and its formats are annotations, as the specification
#: says of an instance, so a class admits what its schema does and gives text back as it was
#: written. A member that may be left out and may not be null is pydantic's `MISSING` where
#: it is left out, so null is refused; one with a default may not be null either.
CLASS_SETTINGS = (
    "--input-file-type", "openapi",
    "--output-model-type", "pydantic_v2.BaseModel",
    "--target-python-version", "3.10",
    "--formatters", "black", "isort",
    "--strict-types", "str", "bytes", "int", "float", "bool",
    "--read-format-as-annotation",
    "--use-annotated",
    "--strict-nullable",
    "--use-missing-sentinel",
    "--target-pydantic-version", "2.14",
    "--disable-timestamp",
)
#: Where a schema holds others: by name, in a list, or alone.
_NAMED_SCHEMAS = ("properties", "patternProperties", "$defs")
_LISTED_SCHEMAS = ("allOf", "anyOf", "oneOf", "prefixItems")
_ONE_SCHEMA = ("items", "additionalProperties")
#: isort passes over a file with no setting for it, so this one states a default.
_NO_SETTINGS = "[tool.datamodel-codegen]\n[tool.black]\n[tool.isort]\nforce_sort_within_sections = false\n"
#: The stock Python templates' client over `httpx`, with a synchronous form of every
#: method beside the asynchronous one. A member the schema does not name is kept.
CLIENT_SETTINGS: Mapping[str, str] = {
    "library": "httpx",
    "supportHttpxSync": "true",
    "generateSourceCodeOnly": "true",
    "disallowAdditionalPropertiesIfNotPresent": "false",
}


def mapped_classes(root: Path, output: Output) -> dict[str, str]:
    """The import path of the class standing in for each schema an output's mapping names."""

    if output.mapping is None:
        return {}
    try:
        stated = tomllib.loads((root / output.mapping).read_text("utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused(f"{output.mapping}: it cannot be read: {exc}") from None
    classes = stated.pop("classes", {})
    if stated:
        raise Refused(f"{output.mapping}: it states {', '.join(stated)}, and may state the table classes alone")
    if not isinstance(classes, dict) or not all(isinstance(each, str) for each in classes.values()):
        raise Refused(f"{output.mapping}: classes is not a table giving each schema the import path of its class")
    return classes


def input_files(root: Path, service: Service, output: Output) -> list[Path]:
    """The files that determine an output's: its specification, what pins its generator, and
    the tool's own that run it."""

    own = [root / service.specification, Path(__file__).resolve(), Path(programs.__file__).resolve(),
           Path(documents.__file__).resolve()]
    if output.kind is Kind.PYTHON_CLASSES:
        mapping = [] if output.mapping is None else [root / output.mapping]
        return [*own, *mapping, CLASS_GENERATOR / "pyproject.toml", CLASS_GENERATOR / "uv.lock"]
    return [*own, Path(openapi_generator.__file__).resolve(), openapi_generator.PINS_FILE]


def _mark_open(schema: Any) -> None:
    """State of each object schema that says nothing of other members that it admits them.
    The generator's class would drop them, and its one setting for them opens the closed
    schemas too."""

    if not isinstance(schema, dict):
        return
    kinds = schema.get("type")
    is_object = "properties" in schema or "object" in (kinds if isinstance(kinds, list) else [kinds])
    if is_object and not {"additionalProperties", "unevaluatedProperties"} & schema.keys():
        schema["additionalProperties"] = True
    for keyword in _NAMED_SCHEMAS:
        for held in schema.get(keyword, {}).values():
            _mark_open(held)
    for keyword in _LISTED_SCHEMAS:
        for held in schema.get(keyword, []):
            _mark_open(held)
    for keyword in _ONE_SCHEMA:
        _mark_open(schema.get(keyword))


def _write_classes(root: Path, service: Service, output: Output, into: Path, run: Run) -> None:
    project = tomllib.loads((CLASS_GENERATOR / "pyproject.toml").read_text("utf-8"))["project"]
    # The generator and its formatters take their settings from the folders above what they
    # write, so it is written beside a file that ends the search.
    work = into / ".work"
    work.mkdir()
    (work / "pyproject.toml").write_text(_NO_SETTINGS, encoding="utf-8")
    document = documents.read(root / service.specification)
    with documents.reading():
        for schema in document.get("components", {}).get("schemas", {}).values():
            _mark_open(schema)
    # The classes name the file they are made from.
    specification = work / Path(service.specification).name
    specification.write_text(json.dumps(document), encoding="utf-8")
    run([
        # The interpreter is the lock's, whatever one the caller's environment names.
        "uv", "run", "--isolated", "--locked", "--python", project["requires-python"],
        "--project", str(CLASS_GENERATOR), "datamodel-codegen",
        "--input", str(specification), "--output", str(work / CLASSES_MODULE),
        *CLASS_SETTINGS, "--type-overrides", json.dumps(mapped_classes(root, output)),
    ], work)
    shutil.copyfile(work / CLASSES_MODULE, into / CLASSES_MODULE)
    shutil.rmtree(work)
    (into / "__init__.py").touch()


def _write_client(root: Path, service: Service, output: Output, into: Path, run: Run, tools: Tools) -> None:
    package = import_name(root, output.folder)
    with tempfile.TemporaryDirectory(prefix="api-client-") as work:
        written = openapi_generator.write(
            root / service.specification, "python", {**CLIENT_SETTINGS, "packageName": package}, Path(work), run, tools)
        shutil.copytree(written.joinpath(*package.split(".")), into, dirs_exist_ok=True)
    # Whoever wraps the client reads from it what the generated code does not carry.
    shutil.copyfile(root / service.specification, into / CLIENTS_SPECIFICATION)


def write(root: Path, service: Service, output: Output, into: Path, run: Run = programs.run,
          tools: Tools = openapi_generator.pinned) -> None:
    """Write an output's files with the generator its kind takes, into a folder that is
    empty."""

    if output.kind is Kind.PYTHON_CLASSES:
        _write_classes(root, service, output, into, run)
    else:
        _write_client(root, service, output, into, run, tools)
