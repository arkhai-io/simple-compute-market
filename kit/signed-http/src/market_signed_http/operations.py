"""Which operation of an API specification a request is for.

The specification is the document the build has checked and copied beside its generated
client, so what it declares is read here as it stands.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote

import httpx
from market_identity import ResourceTemplate

_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")


class UnknownOperation(ValueError):
    """A request the specification declares no operation for."""


class PathValueRefused(ValueError):
    """A value given for a path's parameter that is not one segment of a path."""


def require_path_segments(values: Mapping[str, Any]) -> None:
    """Refuse a value no service could receive as the path parameter it is given for.

    An empty value, or one holding a slash, makes the request one for another path, and
    ``httpx`` resolves ``.`` and ``..`` before a transport sees them, so a client asks
    this of the values it is given, before it builds a URL from them.
    """

    for name, value in values.items():
        text = str(value)
        if text in {"", ".", ".."} or "/" in text:
            raise PathValueRefused(f"{name} must be one path segment, not {text!r}")


@dataclass(frozen=True)
class Operation:
    """One operation: its route, its OpenAPI object, and how its request is signed.

    ``signed_operation`` is ``None`` for an unsigned operation, whose answer is unsigned
    too. ``signs_request`` is false for a public one, whose answer alone is signed.
    ``query_defaults`` holds each query parameter the operation declares, with its default,
    ``None`` where the specification gives none.
    """

    operation_id: str
    method: str
    segments: tuple[str, ...]
    stated: Mapping[str, Any]
    signed_operation: str | None
    signs_request: bool
    resource: ResourceTemplate | None
    query_defaults: Mapping[str, Any]

    def path_values(self, segments: list[str]) -> dict[str, str] | None:
        """The decoded values of the path's parameters, or ``None`` for another path."""

        if len(segments) != len(self.segments):
            return None
        values = {}
        for declared, given in zip(self.segments, segments):
            if declared.startswith("{"):
                values[declared[1:-1]] = given
            elif declared != given:
                return None
        return values


class Operations:
    """A specification's operations, served beneath ``base_url``'s path."""

    def __init__(self, document: Mapping[str, Any], base_url: str) -> None:
        self._root = _raw_path(httpx.URL(base_url)).rstrip("/")
        self._operations = [
            _operation(document, method.upper(), path, stated)
            for path, stated in document["paths"].items()
            for method in _METHODS
            if method in stated
        ]

    def of(self, request: httpx.Request) -> tuple[Operation, dict[str, str]]:
        """The operation ``request`` is for, and its decoded path values.

        The path is split before it is decoded, so a slash within a value does not make
        the request one for another operation.
        """

        path = _raw_path(request.url)
        found: list[tuple[Operation, dict[str, str]]] = []
        if path.startswith(f"{self._root}/"):
            segments = [unquote(segment) for segment in path.removeprefix(self._root).split("/")[1:]]
            for operation in self._operations:
                if operation.method == request.method:
                    values = operation.path_values(segments)
                    if values is not None:
                        found.append((operation, values))
        if not found:
            raise UnknownOperation(f"the specification declares no operation for {request.method} {request.url.path}")
        # Literal text decides before a parameter, as the service decides.
        return min(found, key=lambda each: [segment.startswith("{") for segment in each[0].segments])


def _raw_path(url: httpx.URL) -> str:
    return url.raw_path.partition(b"?")[0].decode("ascii")


def _operation(document: Mapping[str, Any], method: str, path: str, path_item: Mapping[str, Any]) -> Operation:
    stated = path_item[method.lower()]
    declared = stated["x-scm-operation"]
    resource = declared.get("resource")
    return Operation(
        operation_id=stated["operationId"],
        method=method,
        segments=tuple(path.split("/")[1:]),
        stated=stated,
        signed_operation=declared.get("signed_operation"),
        signs_request=declared["access"] == "signed",
        resource=resource and ResourceTemplate(resource["value"], percent_encode=resource.get("percent_encode", False)),
        query_defaults=_query_defaults(document, [*path_item.get("parameters", []), *stated.get("parameters", [])]),
    )


def _query_defaults(document: Mapping[str, Any], parameters: list[Mapping[str, Any]]) -> dict[str, Any]:
    components = document.get("components", {}).get("parameters", {})
    declared = [
        components[parameter["$ref"].rpartition("/")[2]] if "$ref" in parameter else parameter
        for parameter in parameters
    ]
    return {
        parameter["name"]: parameter.get("schema", {}).get("default")
        for parameter in declared
        if parameter["in"] == "query"
    }
