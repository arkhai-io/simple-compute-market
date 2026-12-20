"""Layout-2 documents for the reader's and the writer's tests: one build of every
kind, written by the writer, and the helpers that change one field of it.

Every digest is a placeholder, a character repeated; none names a real artifact.
"""

from __future__ import annotations

import json
from typing import Any

from build_inventory import (
    Artifact,
    Binary,
    Chart,
    File,
    Image,
    Npm,
    Profile,
    Wheel,
    write_inventory,
)

PROFILE = Profile(subject="marketplace",
                  vcs="https://github.com/arkhai-io/simple-compute-market",
                  oci_namespace="arkhai", npm_group="@arkhai", platforms=("linux/amd64",))
REVISION = "97f39de5e64198c66766d574eea6088ceea633f6"


def digest(fill: str, length: int = 64) -> str:
    """A placeholder hex digest, `fill` repeated to `length` characters."""
    return (fill * length)[:length]


def every_kind() -> list[Artifact]:
    """One artifact of every kind, as the normative inventory names them, with a
    file and an npm package beside them."""
    return [
        Image("registry", digest("a")),
        Image("dev-env", digest("b"), development=True),
        Chart("arkhai-node-operator", "0.9.0", digest("c")),
        Wheel("arkhai-kit-identity", "0.8.0", "arkhai_kit_identity-0.8.0-py3-none-any.whl",
              digest("d")),
        Binary("market", digest("e"), "linux/amd64"),
        File("notes.txt", digest("f")),
        Npm("credits-middleware", "0.2.0", digest("6", 128)),
    ]


def inventory(uncommitted: bool = False, components: list[Artifact] | None = None) -> bytes:
    return write_inventory(PROFILE, source_revision=REVISION, uncommitted=uncommitted,
                           components=every_kind() if components is None else components)


def loads(data: bytes) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(data)
    return document


def dumps(document: Any) -> bytes:
    return (json.dumps(document, indent=2) + "\n").encode("utf-8")


def component(document: dict[str, Any], bom_ref: str) -> dict[str, Any]:
    found: dict[str, Any] = next(item for item in document["components"]
                                 if item["bom-ref"] == bom_ref)
    return found


def subject_property(document: dict[str, Any], name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(item for item in document["metadata"]["component"]["properties"]
                                 if item["name"] == name)
    return found
