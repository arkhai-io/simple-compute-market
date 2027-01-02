"""Reading an OpenAPI document and its parts."""

from __future__ import annotations

import contextlib
import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from openapi_build.errors import Refused

#: The members of a path that are its operations.
METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")


class Unreadable(Refused):
    """A document that is no specification. The sentence leaves it to the caller to name the
    file."""


def parse(content: str | bytes) -> Any:
    try:
        return json.loads(content)
    except ValueError as exc:
        raise Unreadable(f"it is not JSON: {exc}") from None


def read(path: Path) -> Any:
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        raise Unreadable("it does not exist") from None
    except OSError as exc:
        raise Unreadable(f"it cannot be read: {exc.strerror}") from None
    return parse(content)


@contextlib.contextmanager
def reading(what: str = "it") -> Iterator[None]:
    """Refuse a document whose parts are not where a specification has them: only the check
    judges the structure, and says what is wrong with it."""

    try:
        yield
    # A schema that is a branch of itself has no end.
    except (AttributeError, KeyError, TypeError, RecursionError) as exc:
        raise Unreadable(f"{what} is not a specification `openapi-build check` accepts: {exc!r}") from exc


def resolved(document: Mapping[str, Any], stated: Any) -> Any:
    """`stated`, or the part of `document` it refers to, through as many references as there
    are. One that leads nowhere is a `KeyError`."""

    followed = set()
    while isinstance(stated, dict) and "$ref" in stated:
        reference = stated["$ref"]
        if reference in followed or not reference.startswith("#/"):
            raise KeyError(reference)
        followed.add(reference)
        stated = document
        try:
            for part in unquote(reference).removeprefix("#/").split("/"):
                name = part.replace("~1", "/").replace("~0", "~")
                stated = stated[int(name) if isinstance(stated, list) else name]
        except (LookupError, TypeError, ValueError):
            raise KeyError(reference) from None
    return stated


def path_items(document: Mapping[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Each path and its members, those it refers to among them. A member of `paths` that is
    no path is an extension."""

    for path, item in document.get("paths", {}).items():
        if path.startswith("/"):
            beside = {member: stated for member, stated in item.items() if member != "$ref"}
            yield path, {**(resolved(document, item) if "$ref" in item else {}), **beside}


def operations(document: Mapping[str, Any]) -> Iterator[tuple[str, str, Mapping[str, Any], dict[str, Any]]]:
    """Each operation's path, method, the path's own members, and what it states."""

    for path, item in path_items(document):
        for method, stated in item.items():
            if method in METHODS:
                yield path, method, item, stated
