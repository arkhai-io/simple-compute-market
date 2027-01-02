"""Reading how a service's operations are admitted from its OpenAPI document.

The document states OpenAPI's part of each route and, in the two extensions
``x-scm-service`` and ``x-scm-operation``, how its requests are signed and admitted.
This module reads what serving a request needs and refuses a document whose
declarations are missing, unknown or contradictory, naming the operation and the
field. It reads plain JSON, so a service carries no code generator and no OpenAPI
library to start, and it takes the document's own OpenAPI structure as given.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from enum import Enum
from importlib import resources
from typing import Any

from market_identity import ExactRetry, RequestBinding, ResourceTemplate, ResourceTemplateError
from market_identity.wire import REQUEST_PROFILE, RESPONSE_PROFILE
from pydantic import ValidationError

SERVICE_EXTENSION = "x-scm-service"
OPERATION_EXTENSION = "x-scm-operation"
EXTENSION_VERSION = "1"

#: The name of a service's document inside its package.
SPECIFICATION_FILE = "openapi.json"

#: The members of a path that are its operations.
METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
_PARAMETER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_LITERAL = re.compile(r"[^{}/]+")

_SERVICE_FIELDS = {"version", "request_profile", "response_profile", "conditions"}


class SpecificationError(ValueError):
    """A document whose declarations are missing, unknown or contradictory."""


#: Builds one operation's refusal from the field and what is wrong with it.
_Refuse = Callable[[str, str], SpecificationError]


class Access(str, Enum):
    """Who signs an operation's messages."""

    #: The request and its answer are signed.
    SIGNED = "signed"
    #: The request states an identity and is unsigned; its answer is signed.
    PUBLIC = "public"
    #: Neither is signed.
    UNSIGNED = "unsigned"


#: The fields each access requires beside ``access``; ``served_when`` is every
#: operation's to add, and any other is refused.
_ACCESS_FIELDS = {
    Access.SIGNED: ("signed_operation", "roles", "resource", "exact_retry"),
    Access.PUBLIC: ("signed_operation",),
    Access.UNSIGNED: (),
}


@dataclass(frozen=True)
class PathSegment:
    """One segment of a path: literal text, or the parameter ``text`` names."""

    text: str
    parameter: bool


@dataclass(frozen=True)
class Operation:
    """One operation of a document: its route, and how a request to it is admitted.

    ``signed_operation`` is ``None`` for an unsigned operation, and ``roles`` empty and
    ``exact_retry`` ``None`` for any but a signed one. ``served_when`` names the
    condition it is served under, if any. ``security`` gives the alternatives of keys
    it asks for, an empty one where a gate may be off. ``success_status`` is the
    status its handler's return is answered with.
    """

    operation_id: str
    method: str
    path: str
    segments: tuple[PathSegment, ...]
    access: Access
    signed_operation: str | None
    roles: frozenset[str]
    resource: ResourceTemplate | None
    exact_retry: ExactRetry | None
    served_when: str | None
    security: tuple[frozenset[str], ...]
    success_status: int


@dataclass(frozen=True)
class Specification:
    """A service's document, its conditions by name, and its operations in order."""

    document: Mapping[str, Any]
    conditions: Mapping[str, str]
    operations: tuple[Operation, ...]


def load_specification(package: str) -> Specification:
    """The specification shipped in ``package``."""

    return read_specification(json.loads(resources.files(package).joinpath(SPECIFICATION_FILE).read_bytes()))


def read_specification(document: Mapping[str, Any]) -> Specification:
    """The specification ``document`` states, or :class:`SpecificationError`."""

    conditions = _conditions(document)
    operations: dict[str, Operation] = {}
    for method, path, path_item, stated in _stated_operations(document):
        operation = _operation(document, method, path, path_item, stated, conditions)
        earlier = operations.setdefault(operation.operation_id, operation)
        if earlier is not operation:
            raise SpecificationError(
                f"operation {operation.operation_id}: operationId is given to {earlier.method} "
                f"{earlier.path} and to {method} {path}"
            )
    named = {operation.served_when for operation in operations.values()}
    for condition in conditions:
        if condition not in named:
            raise SpecificationError(
                f"{SERVICE_EXTENSION}.conditions: no operation is served under {condition!r}"
            )
    return Specification(document=document, conditions=conditions, operations=tuple(operations.values()))


def _conditions(document: Mapping[str, Any]) -> dict[str, str]:
    service = document.get(SERVICE_EXTENSION)
    if not isinstance(service, dict):
        raise SpecificationError(f"{SERVICE_EXTENSION} is missing")
    # The version first: it says which fields and values the rest may hold.
    for name, known in (
        ("version", EXTENSION_VERSION),
        ("request_profile", REQUEST_PROFILE),
        ("response_profile", RESPONSE_PROFILE),
    ):
        if service.get(name) != known:
            raise SpecificationError(f"{SERVICE_EXTENSION}.{name} is {service.get(name)!r}, not {known!r}")
    for name in service:
        if name not in _SERVICE_FIELDS:
            raise SpecificationError(f"{SERVICE_EXTENSION}.{name} is unknown")
    conditions = service.get("conditions", {})
    if not isinstance(conditions, dict):
        raise SpecificationError(f"{SERVICE_EXTENSION}.conditions is not an object")
    for name, description in conditions.items():
        if not name or not isinstance(description, str) or not description:
            raise SpecificationError(f"{SERVICE_EXTENSION}.conditions.{name} has no name or no description")
    return dict(conditions)


def stated_paths(document: Mapping[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Each path of a specification, and what it holds. Any other member of `paths` is an
    extension, of any type."""

    return ((path, item) for path, item in document.get("paths", {}).items() if path.startswith("/"))


def _stated_operations(document: Mapping[str, Any]) -> Iterator[tuple[str, str, dict[str, Any], dict[str, Any]]]:
    for path, path_item in stated_paths(document):
        if "$ref" in path_item:
            raise SpecificationError(f"path {path}: $ref is not read; state its operations in place")
        for method in METHODS:
            if method in path_item:
                yield method.upper(), path, path_item, path_item[method]


def _operation(
    document: Mapping[str, Any],
    method: str,
    path: str,
    path_item: dict[str, Any],
    stated: dict[str, Any],
    conditions: Mapping[str, str],
) -> Operation:
    operation_id = stated.get("operationId")
    if not isinstance(operation_id, str) or not operation_id:
        raise SpecificationError(f"{method} {path}: operationId is missing")

    def refuse(field: str, problem: str) -> SpecificationError:
        return SpecificationError(f"operation {operation_id}: {field} {problem}")

    segments = _segments(path, refuse)
    declaration = stated.get(OPERATION_EXTENSION)
    if not isinstance(declaration, dict):
        raise refuse(OPERATION_EXTENSION, "is missing")

    def declared(name: str) -> str:
        return f"{OPERATION_EXTENSION}.{name}"

    if "access" not in declaration:
        raise refuse(declared("access"), "is missing")
    try:
        access = Access(declaration["access"])
    except ValueError:
        raise refuse(declared("access"), f"is {declaration['access']!r}, not one of {_names(Access)}") from None
    required = _ACCESS_FIELDS[access]
    for name in required:
        if name not in declaration:
            raise refuse(declared(name), "is missing")
    for name in declaration:
        if name in ("access", "served_when", *required):
            continue
        known = any(name in fields for fields in _ACCESS_FIELDS.values())
        raise refuse(declared(name), f"contradicts {access.value!r} access" if known else "is unknown")

    signed_operation = declaration.get("signed_operation")
    if "signed_operation" in required:
        try:
            RequestBinding(method=method, operation=signed_operation, request_id="any")
        except ValidationError:
            raise refuse(
                declared("signed_operation"), f"is {signed_operation!r}, not a name a signature can cover"
            ) from None

    roles = declaration.get("roles", [])
    if "roles" in required and (
        not isinstance(roles, list) or not roles or not all(isinstance(role, str) and role for role in roles)
    ):
        raise refuse(declared("roles"), "names no role")

    exact_retry = None
    if "exact_retry" in required:
        try:
            exact_retry = ExactRetry(declaration["exact_retry"])
        except ValueError:
            raise refuse(
                declared("exact_retry"), f"is {declaration['exact_retry']!r}, not one of {_names(ExactRetry)}"
            ) from None

    resource = None
    if declaration.get("resource") is not None:
        resource = _resource(declaration["resource"], lambda problem: refuse(declared("resource"), problem))
        parameters = _parameters(document, path_item, stated)
        for value in resource.values:
            if value.source == "path":
                given = PathSegment(value.name, parameter=True) in segments
            elif value.source == "query":
                given = ("query", value.name) in parameters
            else:
                given = "requestBody" in stated
            if not given:
                raise refuse(declared("resource"), f"reads {value.expression}, which the operation does not take")

    served_when = declaration.get("served_when")
    if "served_when" in declaration:
        if not isinstance(served_when, str) or served_when not in conditions:
            raise refuse(declared("served_when"), f"names {served_when!r}, a condition the document does not declare")
        if "404" not in stated.get("responses", {}):
            raise refuse("responses", f"declares no 404, which it answers when {served_when!r} does not hold")

    return Operation(
        operation_id=operation_id,
        method=method,
        path=path,
        segments=segments,
        access=access,
        signed_operation=signed_operation,
        roles=frozenset(roles),
        resource=resource,
        exact_retry=exact_retry,
        served_when=served_when,
        security=_security(document, stated, refuse),
        success_status=_success_status(stated),
    )


def _segments(path: str, refuse: _Refuse) -> tuple[PathSegment, ...]:
    if path == "/":
        return ()
    if path.endswith("/"):
        raise refuse(f"path {path}", "has a trailing slash")
    segments = []
    for text in path.removeprefix("/").split("/"):
        parameter = _PARAMETER.fullmatch(text)
        if parameter is None and not _LITERAL.fullmatch(text):
            raise refuse(f"path {path}", f"has a segment {text!r} that is neither literal text nor one parameter")
        segments.append(PathSegment(parameter[1] if parameter else text, parameter is not None))
    return tuple(segments)


def _resource(stated: Any, refuse: Callable[[str], SpecificationError]) -> ResourceTemplate:
    if not isinstance(stated, dict) or not isinstance(stated.get("value"), str):
        raise refuse("is neither null nor a template with a value")
    if unknown := set(stated) - {"value", "percent_encode"}:
        raise refuse(f"has the unknown field {sorted(unknown)[0]}")
    percent_encode = stated.get("percent_encode", False)
    if not isinstance(percent_encode, bool):
        raise refuse(f"has percent_encode {percent_encode!r}, not true or false")
    try:
        return ResourceTemplate(stated["value"], percent_encode=percent_encode)
    except ResourceTemplateError as error:
        raise refuse(f"is not a template: {error}") from error


def _parameters(
    document: Mapping[str, Any], path_item: dict[str, Any], stated: dict[str, Any]
) -> set[tuple[str, str]]:
    """Where each parameter the operation takes is, and its name."""

    components = document.get("components", {}).get("parameters", {})
    found = set()
    for parameter in [*path_item.get("parameters", []), *stated.get("parameters", [])]:
        if "$ref" in parameter:
            parameter = components.get(parameter["$ref"].rpartition("/")[2], {})
        found.add((parameter.get("in"), parameter.get("name")))
    return found


def _security(
    document: Mapping[str, Any], stated: dict[str, Any], refuse: _Refuse
) -> tuple[frozenset[str], ...]:
    schemes = document.get("components", {}).get("securitySchemes", {})
    alternatives = stated.get("security", document.get("security", []))
    for alternative in alternatives:
        for scheme in alternative:
            if scheme not in schemes:
                raise refuse("security", f"names {scheme!r}, a scheme the document does not declare")
    return tuple(frozenset(alternative) for alternative in alternatives)


def _success_status(stated: dict[str, Any]) -> int:
    """The status a handler's return is answered with: the lowest success the
    operation declares, and 200 where it declares none."""

    return min((int(status) for status in stated.get("responses", {}) if re.fullmatch("2[0-9]{2}", status)), default=200)


def _names(values: type[Enum]) -> str:
    return ", ".join(repr(value.value) for value in values)
