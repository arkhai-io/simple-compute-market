#!/usr/bin/env python3
"""Refuse a service's specification that no service could serve or no client be made from.

The services' own reader judges what a service would refuse as it starts; the rest is
judged here, each function saying what it refuses.

Usage: `make check-api-specifications`.
"""

from __future__ import annotations

import ast
import json
import keyword
import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from market_authenticated_requests import SpecificationError, read_specification
from openapi_spec_validator import OpenAPIV31SpecValidator

from api_specifications import ROOT, SERVICES, Service, mapped_classes
from uv_project import projects

_SNAKE_CASE = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")
#: What a generated Python client adds to an operation's name for its other forms.
_METHOD_FORMS = ("", "_sync", "_with_http_info", "_without_preload_content",
                 "_sync_with_http_info", "_sync_without_preload_content")


def _operations(document: Mapping[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Each operation, named by its `operationId` where it has one."""

    for path, item in document["paths"].items():
        for method, stated in item.items():
            # A path's own members, such as its parameters, are lists and text.
            if isinstance(stated, dict):
                yield str(stated.get("operationId") or f"{method.upper()} {path}"), stated


def _structure_problems(document: Any) -> Iterator[str]:
    # What the validator checks beyond OpenAPI's own schema reads members the schema
    # requires, and fails where they are absent.
    errors = list(OpenAPIV31SpecValidator.schema_validator.iter_errors(document))
    for error in errors or OpenAPIV31SpecValidator(document).iter_errors():
        where = [str(part) for part in error.absolute_path]
        subject = "document"
        if where[:1] == ["paths"] and len(where) > 2:
            stated = document["paths"][where[1]][where[2]]
            identifier = stated.get("operationId") if isinstance(stated, dict) else None
            subject, where = f"operation {identifier or ' '.join((where[2].upper(), where[1]))}", where[3:]
        yield f"{subject}: {'.'.join(where) or 'it'}: {error.message}"


def _servers_problems(document: Mapping[str, Any]) -> Iterator[str]:
    """A stated address: the reader of an answered document takes it from the request."""

    problem = "servers is stated; a service adds its own from the request's root path"
    if "servers" in document:
        yield problem
    for path, item in document["paths"].items():
        if "servers" in item:
            yield f"path {path}: {problem}"
    for name, stated in _operations(document):
        if "servers" in stated:
            yield f"operation {name}: {problem}"


def _camel_case(name: str) -> str:
    first, *rest = name.split("_")
    return first + "".join(part[:1].upper() + part[1:] for part in rest)


def _name_problems(names: Sequence[str]) -> Iterator[str]:
    """An `operationId` that is no method name, or gives a client a method another gives it."""

    methods: dict[str, str] = {}
    for name in names:
        if not _SNAKE_CASE.fullmatch(name) or keyword.iskeyword(name):
            yield f"operation {name}: operationId is not a method name in snake case"
            continue
        # In the case a TypeScript client gives them, where the underscores that keep two
        # names apart are gone. The Python forms' names stay apart wherever these do.
        for method in {_camel_case(name + form) for form in _METHOD_FORMS}:
            if (other := methods.setdefault(method, name)) != name:
                yield f"operation {name}: operationId gives a client the method {method}, as {other}'s does"


def _defines_class(root: Path, import_path: str) -> bool:
    """Whether a module of a project in the tree defines the class at `import_path`."""

    module, _, name = import_path.rpartition(".")
    if not module:
        return False
    where = Path(*module.split("."))
    return any(
        isinstance(node, ast.ClassDef) and node.name == name
        for project in projects(root)
        for source in (project / "src" / where.with_suffix(".py"), project / "src" / where / "__init__.py")
        if source.is_file()
        for node in ast.parse(source.read_text("utf-8")).body
    )


def _mapping_problems(root: Path, service: Service, document: Mapping[str, Any]) -> Iterator[str]:
    """A row of the class mapping that names no schema, or no class."""

    schemas = document.get("components", {}).get("schemas", {})
    for schema, import_path in mapped_classes(root, service).items():
        if schema not in schemas:
            yield f"{service.class_mapping}: {schema} is no schema of the specification"
        if not _defines_class(root, import_path):
            yield f"{service.class_mapping}: {schema} is mapped to {import_path}, which no module here defines"


def problems(root: Path, service: Service) -> list[str]:
    """What is wrong with one service's specification, structure first: the rest reads
    a document whose structure holds."""

    path = root / service.specification
    try:
        document = json.loads(path.read_bytes())
    except FileNotFoundError:
        return [f"{service.name}: {service.specification} does not exist"]
    except ValueError as exc:
        return [f"{service.name}: {service.specification} is not JSON: {exc}"]
    found = list(_structure_problems(document))
    if not found:
        try:
            read_specification(document)
        except SpecificationError as exc:
            found.append(str(exc))
        found += _servers_problems(document)
        found += _name_problems([name for name, _ in _operations(document)])
        found += _mapping_problems(root, service, document)
    return [f"{service.name}: {problem}" for problem in found]


def main(*, root: Path = ROOT, services: Sequence[Service] = SERVICES) -> int:
    found = [problem for service in services for problem in problems(root, service)]
    for problem in found:
        print(problem)
    if found:
        print(f"\n{len(found)} specification problem(s).")
        return 1
    print(f"OK: {len(services)} specifications can be served and generated from.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
