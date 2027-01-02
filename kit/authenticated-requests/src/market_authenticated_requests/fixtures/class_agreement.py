"""Whether a service's hand-written classes agree with the schemas they stand in for.

A service's own suite asks it of every class its mapping names::

    assert disagreements("example_service", Order, Receipt) == []

Each class is tried on instances made from its schema: a whole one, one with the
required members alone and the schema's own ``examples``, and each of those with one
value removed, added or replaced, among the replacements the bounds and choices that
either the schema or the class states. The class and the schema must admit the same ones,
and what the class serializes must satisfy the schema.
"""

from __future__ import annotations

import copy
import json
import sys
from collections.abc import Iterator, Mapping
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match
from pydantic import BaseModel, ValidationError

from market_authenticated_requests.specification import SPECIFICATION_FILE

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

#: The mapping of a schema to the class standing in for it, beside the specification.
CLASS_MAPPING_FILE = "api-classes.toml"

#: One value of each JSON type, and those a conversion between two types would let through.
_REPLACEMENTS: tuple[Any, ...] = (None, True, 0, 1, -1, 1.5, 2**60, "", "1", "text", [], [None], {}, {"text": "text"})
_LENGTH_BOUNDS = ("minLength", "maxLength")
_ITEM_BOUNDS = ("minItems", "maxItems")
_VALUE_BOUNDS = ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum")
_FORMATS = {
    "date-time": "2026-01-02T03:04:05Z",
    "date": "2026-01-02",
    "uuid": "00000000-0000-4000-8000-000000000000",
    "uri": "https://example.invalid/",
}


def disagreements(package: str, *classes: type[BaseModel]) -> list[str]:
    """Every way a class that ``package``'s mapping names and its schema differ, each
    naming the class and the field.

    ``classes`` are those the mapping names, imported by the suite that asks; one left out
    is a disagreement.
    """

    files = resources.files(package)
    document = json.loads(files.joinpath(SPECIFICATION_FILE).read_bytes())
    mapping = tomllib.loads(files.joinpath(CLASS_MAPPING_FILE).read_text("utf-8")).get("classes", {})
    given = {f"{model.__module__}.{model.__qualname__}": model for model in classes}
    found = []
    for schema, import_path in mapping.items():
        if import_path in given:
            found += class_disagreements(document, schema, given[import_path])
        else:
            found.append(f"{import_path}: is mapped to {schema}, and was not given to compare")
    return found


def class_disagreements(document: Mapping[str, Any], schema: str, model: type[BaseModel]) -> list[str]:
    """Every way ``model`` and the document's ``schema`` differ, one for each field."""

    components = document.get("components", {})
    stated = components.get("schemas", {}).get(schema)
    if stated is None:
        return [f"{model.__name__}: the specification has no schema {schema}"]
    validator = Draft202012Validator({"$ref": f"#/components/schemas/{schema}", "components": components})
    bases = [_instance(document, stated, whole=whole) for whole in (True, False)] + list(stated.get("examples", []))
    if not all(validator.is_valid(base) for base in bases):
        return [f"{model.__name__}: no instance of {schema} could be made; give the schema an example that satisfies it"]
    of_the_class = model.model_json_schema()
    replacements = [*_REPLACEMENTS, *_stated_values(stated), *_stated_values(of_the_class)]
    lengths = {*_stated_lengths(stated), *_stated_lengths(of_the_class)}
    found: dict[tuple[str, str], str] = {}
    for base in bases:
        for instance in _variations(base, replacements, lengths):
            for field, problem in _disagreement(validator, model, instance):
                found.setdefault((field, problem.partition(":")[0]), f"{model.__name__}: {field or 'itself'} {problem}")
    return list(found.values())


def _disagreement(
    validator: Draft202012Validator, model: type[BaseModel], instance: Any
) -> Iterator[tuple[str, str]]:
    refusal = best_match(validator.iter_errors(instance))
    try:
        admitted = model.model_validate(instance)
    except ValidationError as invalid:
        if refusal is None:
            error = invalid.errors()[0]
            yield _field(error["loc"]), f"is refused by the class and not by the schema: {error['msg']}"
        return
    if refusal is not None:
        yield _field(refusal.absolute_path), f"is refused by the schema and not by the class: {refusal.message}"
        return
    unserved = best_match(validator.iter_errors(admitted.model_dump(mode="json", by_alias=True)))
    if unserved is not None:
        yield _field(unserved.absolute_path), f"is serialized as the schema refuses: {unserved.message}"


def _field(path: Any) -> str:
    return ".".join(str(part) for part in path)


def _resolved(document: Mapping[str, Any], schema: Mapping[str, Any]) -> Mapping[str, Any]:
    while "$ref" in schema:
        target: Any = document
        for part in str(schema["$ref"]).removeprefix("#/").split("/"):
            target = target[part]
        schema = target
    return schema


def _instance(document: Mapping[str, Any], schema: Mapping[str, Any], *, whole: bool) -> Any:
    """An instance of ``schema``, with every member or with the required ones alone."""

    schema = _resolved(document, schema)
    if schema.get("examples"):
        return copy.deepcopy(schema["examples"][0])
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    for choices in ("anyOf", "oneOf"):
        if choices in schema:
            return _instance(document, schema[choices][0], whole=whole)
    if "allOf" in schema:
        parts = [_instance(document, part, whole=whole) for part in schema["allOf"]]
        return {name: value for part in parts for name, value in part.items()}
    stated = schema.get("type", "object" if "properties" in schema else "string")
    kind = stated if isinstance(stated, str) else stated[0]
    if kind == "object":
        required = schema.get("required", [])
        return {
            name: _instance(document, member, whole=whole)
            for name, member in schema.get("properties", {}).items()
            if whole or name in required
        }
    if kind == "array":
        length = max(schema.get("minItems", 0), int(whole))
        return [_instance(document, schema.get("items", {}), whole=whole) for _ in range(length)]
    if kind == "string":
        return _FORMATS.get(schema.get("format", ""), "x" * max(schema.get("minLength", 0), 1))
    if kind in ("integer", "number"):
        lowest = schema.get("minimum", schema.get("exclusiveMinimum", 0) + 1)
        return min(max(lowest, 1), schema.get("maximum", lowest))
    return {"boolean": True, "null": None}[kind]


def _stated_values(schema: Any) -> Iterator[Any]:
    """The choices a schema states, and the values either side of its bounds."""

    if isinstance(schema, list):
        for item in schema:
            yield from _stated_values(item)
    if not isinstance(schema, dict):
        return
    yield from schema.get("enum", []) if isinstance(schema.get("enum"), list) else []
    for name, bound in schema.items():
        if name in _LENGTH_BOUNDS and isinstance(bound, int):
            for length in (bound - 1, bound, bound + 1):
                yield "x" * length
        elif name in _VALUE_BOUNDS and isinstance(bound, (int, float)):
            yield from (bound - 1, bound, bound + 1)
        else:
            yield from _stated_values(bound)


def _stated_lengths(schema: Any) -> Iterator[int]:
    """The lengths either side of the bounds a schema states of its arrays."""

    if isinstance(schema, list):
        for item in schema:
            yield from _stated_lengths(item)
    if isinstance(schema, dict):
        for name, bound in schema.items():
            if name in _ITEM_BOUNDS and isinstance(bound, int):
                yield from (length for length in (bound - 1, bound, bound + 1) if length > 0)
            else:
                yield from _stated_lengths(bound)


def _variations(instance: Any, replacements: list[Any], lengths: set[int]) -> Iterator[Any]:
    """``instance``, and each instance one removal, addition or replacement away from it."""

    yield instance
    yield from replacements
    if isinstance(instance, dict):
        yield {**instance, "unstated": "text"}
        for name, value in instance.items():
            rest = {other: kept for other, kept in instance.items() if other != name}
            yield rest
            for varied in _variations(value, replacements, lengths):
                yield {**instance, name: varied}
    elif isinstance(instance, list) and instance:
        for length in sorted({len(instance) + 1, *lengths}):
            yield [instance[0]] * length
        for varied in _variations(instance[0], replacements, lengths):
            yield [varied, *instance[1:]]
