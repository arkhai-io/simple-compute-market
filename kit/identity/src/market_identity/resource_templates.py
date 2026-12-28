"""Deriving a signed resource from the template a service's API specification states.

An authority and every client of it derive the same resource from the same request,
so the rules leave no value to a language's own conversion: the marketplace identity
of a request depends on the bytes. ``fixtures/signed_resources.json`` records them as
examples, in data so that an implementation in any language can be held to them.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import parse_qsl, quote

from market_identity.records import MAX_RESOURCE_CHARACTERS, resource_is_signable

_EXPRESSION = re.compile(
    r"\{(?P<expression>\$request\.(?:"
    r"(?P<source>path|query)\.(?P<name>[^{}]+)"
    r"|body#(?P<pointer>(?:/(?:[^{}/~]|~[01])+)+)))\}"
)
_ARRAY_INDEX = re.compile(r"0|[1-9][0-9]*")


class ResourceTemplateError(ValueError):
    """A template that is not literal text and the three runtime expressions."""


class ResourceRefused(ValueError):
    """A request whose values make no resource.

    ``fields`` are the runtime expressions of the values refused, without their
    braces: the one value that names nothing, or every value of a resource that
    is refused whole.
    """

    def __init__(self, detail: str, *, fields: tuple[str, ...]) -> None:
        super().__init__(detail)
        self.detail = detail
        self.fields = fields


@dataclass(frozen=True)
class ResourceValue:
    """One runtime expression of a template: where its value is read from.

    ``name`` is the path parameter's or the query field's name, or the body
    member's JSON pointer.
    """

    expression: str
    source: Literal["path", "query", "body"]
    name: str

    @property
    def label(self) -> str:
        """The value as a refusal names it to a person."""

        return ".".join(self.pointer) if self.source == "body" else self.name

    @property
    def pointer(self) -> tuple[str, ...]:
        """The member names a body value's JSON pointer (RFC 6901) steps through."""

        return tuple(step.replace("~1", "/").replace("~0", "~") for step in self.name.split("/")[1:])


@dataclass(frozen=True)
class ResourceTemplate:
    """A resource as a specification states it: literal text and runtime expressions.

    ``percent_encode`` encodes each value, for a resource composed of parts that may
    hold its separator. A template that is not of this form is refused as it is made.
    """

    value: str
    percent_encode: bool = False
    parts: tuple[str | ResourceValue, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        parts: list[str | ResourceValue] = []
        end = 0
        for match in _EXPRESSION.finditer(self.value):
            parts.append(self.value[end : match.start()])
            source: Any = match["source"] or "body"
            parts.append(ResourceValue(match["expression"], source, match["name"] or match["pointer"]))
            end = match.end()
        parts.append(self.value[end:])
        literal = "".join(part for part in parts if isinstance(part, str))
        if "{" in literal or "}" in literal:
            raise ResourceTemplateError(
                f"{self.value!r} holds an expression that is not "
                "{$request.path.<name>}, {$request.query.<name>} or {$request.body#/<member>}"
            )
        if not self.value or not (literal.isascii() and literal.isprintable()):
            raise ResourceTemplateError(f"{self.value!r} is not printable ASCII text")
        object.__setattr__(self, "parts", tuple(part for part in parts if part != ""))
        if not self.values and not _signable(self.value):
            raise ResourceTemplateError(f"{self.value!r} is a resource no request can state")

    @property
    def values(self) -> tuple[ResourceValue, ...]:
        """The values the template reads, in order."""

        return tuple(part for part in self.parts if isinstance(part, ResourceValue))


def derive_resource(
    template: ResourceTemplate, *, path_params: Mapping[str, str], query: str, body: bytes
) -> str:
    """The resource ``template`` names for one request, or :class:`ResourceRefused`.

    ``path_params`` are the decoded path parameters, ``query`` the raw query string
    with or without its ``?``, and ``body`` the exact body.
    """

    derived = []
    for part in template.parts:
        if isinstance(part, str):
            derived.append(part)
            continue
        value = _READERS[part.source](part, path_params, query, body)
        derived.append(_percent_encoded(part, value) if template.percent_encode else value)
    resource = "".join(derived)
    if not _signable(resource):
        labels = ", ".join(value.label for value in template.values)
        raise ResourceRefused(
            f"the resource {labels} names is not printable ASCII with no surrounding space, "
            f"of at most {MAX_RESOURCE_CHARACTERS} characters",
            fields=tuple(value.expression for value in template.values),
        )
    return resource


def _signable(resource: str) -> bool:
    return len(resource) <= MAX_RESOURCE_CHARACTERS and resource_is_signable(resource)


def _path_value(value: ResourceValue, path_params: Mapping[str, str], query: str, body: bytes) -> str:
    text = path_params.get(value.name)
    if not text:
        raise ResourceRefused(f"the request path names no {value.label}", fields=(value.expression,))
    return text


def _query_value(value: ResourceValue, path_params: Mapping[str, str], query: str, body: bytes) -> str:
    given = [
        text for name, text in parse_qsl(query.removeprefix("?"), keep_blank_values=True) if name == value.name
    ]
    if len(given) > 1:
        raise ResourceRefused(
            f"the request query names {value.label} more than once", fields=(value.expression,)
        )
    if not given or not given[0]:
        raise ResourceRefused(f"the request query names no {value.label}", fields=(value.expression,))
    return given[0]


def _body_value(value: ResourceValue, path_params: Mapping[str, str], query: str, body: bytes) -> str:
    try:
        member: Any = json.loads(body)
        for step in value.pointer:
            if isinstance(member, list) and _ARRAY_INDEX.fullmatch(step):
                member = member[int(step)]
            else:
                member = member[step]
    except (ValueError, KeyError, TypeError, IndexError, RecursionError):
        member = None
    if not isinstance(member, str) or not member:
        raise ResourceRefused(f"the request body names no {value.label}", fields=(value.expression,))
    return member


_READERS = {"path": _path_value, "query": _query_value, "body": _body_value}


def _percent_encoded(value: ResourceValue, text: str) -> str:
    try:
        return quote(text, safe="")
    except UnicodeEncodeError:
        # A JSON string may escape half of a surrogate pair, which has no UTF-8 bytes.
        raise ResourceRefused(
            f"the request {value.source}'s {value.label} is not Unicode text", fields=(value.expression,)
        ) from None
