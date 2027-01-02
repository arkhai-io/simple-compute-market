"""Refuses a specification that is no valid OpenAPI 3.1, or that no client can be made
from."""

from __future__ import annotations

import keyword
import re
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from openapi_spec_validator import OpenAPIV31SpecValidator

from openapi_build.documents import METHODS, operations, read
from openapi_build.errors import Refused
from openapi_build.report import Report, specifications
from openapi_build.rules import Rules
from openapi_build.settings import Service, Settings
from openapi_build.writers import mapped_classes

_SNAKE_CASE = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")
#: What a generated client adds to an operation's name for its other methods: a Python one,
#: then a TypeScript one.
_METHOD_FORMS = ("", "_sync", "_with_http_info", "_without_preload_content",
                 "_sync_with_http_info", "_sync_without_preload_content",
                 "_raw", "_request_opts")


def _structure_problem(document: Any, error: Any) -> str:
    where = [str(part) for part in error.absolute_path]
    subject = "document"
    if where[:1] == ["paths"] and len(where) > 2 and where[2] in METHODS:
        stated = document["paths"][where[1]][where[2]]
        identifier = stated.get("operationId") if isinstance(stated, dict) else None
        subject, where = f"operation {identifier or ' '.join((where[2].upper(), where[1]))}", where[3:]
    return f"{subject}: {'.'.join(where) or 'it'}: {error.message}"


def _structure_problems(document: Any) -> Iterator[str]:
    # What the validator checks beyond OpenAPI's own schema reads members the schema
    # requires, and fails where they are absent.
    errors = list(OpenAPIV31SpecValidator.schema_validator.iter_errors(document))
    if errors:
        yield from (_structure_problem(document, error) for error in errors)
        return
    # It takes every member of `paths` for a path, an extension too.
    paths = {path: item for path, item in document.get("paths", {}).items() if path.startswith("/")}
    try:
        for error in OpenAPIV31SpecValidator({**document, "paths": paths}).iter_errors():
            yield _structure_problem(document, error)
    # A reference it cannot follow ends the validation with an error of another library's,
    # whose text holds the whole document.
    except Exception as exc:
        reference = getattr(exc, "ref", None)
        yield (f"document: it refers to {reference}, which it does not hold" if reference
               else f"document: it cannot be followed to its end: {type(exc).__name__}: {exc}")


def _camel_case(name: str) -> str:
    first, *rest = name.split("_")
    return first + "".join(part[:1].upper() + part[1:] for part in rest)


def _name_problems(document: Mapping[str, Any]) -> Iterator[str]:
    """An operation with no `operationId`, one that is no method name, or one that gives a
    client a method another gives it."""

    methods: dict[str, str] = {}
    for path, method_, _, stated in operations(document):
        name = stated.get("operationId")
        if name is None:
            yield f"operation {method_.upper()} {path}: it states no operationId"
            continue
        if not _SNAKE_CASE.fullmatch(name) or keyword.iskeyword(name):
            yield f"operation {name}: operationId is not a method name in snake case"
            continue
        # In the case a TypeScript client gives them, where the underscores that keep two
        # names apart are gone. The Python forms' names stay apart wherever these do.
        for method in {_camel_case(name + form) for form in _METHOD_FORMS}:
            if (other := methods.setdefault(method, name)) != name:
                yield f"operation {name}: operationId gives a client the method {method}, as {other}'s does"


def _mapping_problems(root: Path, service: Service, document: Mapping[str, Any]) -> Iterator[str]:
    schemas = document.get("components", {}).get("schemas", {})
    for output in service.outputs:
        try:
            mapped = mapped_classes(root, output)
        except Refused as exc:
            yield str(exc)
            continue
        for schema in mapped:
            if schema not in schemas:
                yield f"{output.mapping}: {schema} is no schema of the specification"


def problems(root: Path, service: Service, rules: Rules | None) -> Sequence[str]:
    """What is wrong with one service's specification, structure first: the rest reads a
    document whose structure holds."""

    try:
        document = read(root / service.specification)
    except Refused as exc:
        return [str(exc)]
    if found := list(_structure_problems(document)):
        return found
    found = [*_name_problems(document), *_mapping_problems(root, service, document)]
    if rules:
        try:
            found += rules.problems(document)
        except Refused as exc:
            found.append(str(exc))
    return found


def check(settings: Settings, rules: Rules | None) -> Report:
    """Judge every service's specification, by the tool's rules and the repository's own."""

    return Report(
        done=f"a client can be made from {specifications(len(settings.services))}.",
        refusals=[f"{service.label}: {problem}" for service in settings.services
                  for problem in problems(settings.root, service, rules)])
