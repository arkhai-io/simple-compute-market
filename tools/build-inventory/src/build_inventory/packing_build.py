"""The packing contract's pure half: a declared packing build, the check of an
image's `helm version` report against it, and the exact `docker run` that packs a
chart with that image.

A chart is packed only by a packing image a deployer supplies, named by its
digest, whose entrypoint is `helm`. The repository declares the build the image
must report (`PackingBuild`) and records no image: the digest's one source is
whoever supplies it, so the build check confirms what the image reports of
itself, and one image, named by its digest, packs an unchanged chart to one
package. Running the image is `build_inventory.packing`'s, which the core never
imports.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from pathlib import PurePosixPath
from typing import Any

from build_inventory.reader import Refusal


class PackingCode(str, Enum):
    """Every refusal of the packing contract, by its stable code."""

    NOT_JSON = "not-json"
    REPEATED_KEY = "repeated-key"
    UNKNOWN_FIELD = "unknown-field"
    MISSING_FIELD = "missing-field"
    VALUE = "value"
    REPORT = "report"
    BUILD_DIFFERS = "build-differs"
    IMAGE_DIGEST = "image-digest"
    PATH = "path"
    VERSION = "version"
    RUN = "run"
    EMITTED = "emitted"


class PackingRefused(ValueError):
    """A declared build, an image or a packing refused, with every refusal found."""

    def __init__(self, source: str, refusals: Iterable[Refusal]):
        self.source = source
        self.refusals = tuple(refusals)
        super().__init__(f"{source}:\n" + "\n".join(
            f"  {refusal.where}: {refusal.message} ({refusal.code})"
            for refusal in self.refusals))


# The declared build's fields, in their order, each with the `helm version` field
# it is compared with and the values it admits.
_FIELDS: dict[str, tuple[str, re.Pattern[str]]] = {
    "version": ("Version", re.compile(r"v[0-9][^\s\"]*")),
    "commit": ("GitCommit", re.compile(r"[0-9a-f]{40}")),
    "tree": ("GitTreeState", re.compile(r"clean|dirty")),
    "go": ("GoVersion", re.compile(r"go[0-9][^\s\"]*")),
}

# `version.BuildInfo{Version:"v4.3.0", GitCommit:"…", …}`, the one line Helm prints,
# with at most a final newline.
_REPORT = re.compile(r"version\.BuildInfo\{(?P<fields>[^{}\n]*)\}\n?")
_REPORT_FIELD = re.compile(r'(?P<key>[A-Za-z]+):"(?P<value>[^"\n]*)"')
_REPORT_SEPARATOR = ", "

# An image reference ending in its digest. Its name may not begin with `-`, so it
# cannot be read as an option of `docker run`.
_IMAGE = re.compile(r"[A-Za-z0-9][^\s@]*@sha256:[0-9a-f]{64}")
_DIRTY_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+-dirty\.g[0-9a-f]{9}")


@dataclass(frozen=True)
class PackingBuild:
    """The Helm build a packing image must report: its `version`, `commit`, `tree`
    state and `go` version, compared with the report's `Version`, `GitCommit`,
    `GitTreeState` and `GoVersion`."""

    version: str
    commit: str
    tree: str
    go: str

    @classmethod
    def parse(cls, data: bytes, *, source: str = "packing build") -> PackingBuild:
        """The declared build in `data`, a JSON object holding exactly `version`,
        `commit`, `tree` and `go`, each a string; or `PackingRefused`, naming every
        problem."""
        def refuse(code: PackingCode, where: str, message: str) -> PackingRefused:
            return PackingRefused(source, [Refusal(code.value, where, message)])

        repeated: list[str] = []

        def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
            found: dict[str, Any] = {}
            for key, value in items:
                if key in found:
                    repeated.append(key)
                found.setdefault(key, value)
            return found

        try:
            document = json.loads(data.decode("utf-8"), object_pairs_hook=pairs)
        except (UnicodeDecodeError, ValueError) as error:
            raise refuse(PackingCode.NOT_JSON, "document",
                         f"is not UTF-8 JSON: {error}") from error
        if repeated:
            raise refuse(PackingCode.REPEATED_KEY, repeated[0], "is stated more than once")
        if not isinstance(document, dict):
            raise refuse(PackingCode.VALUE, "document", "is not a JSON object")
        refusals = [Refusal(PackingCode.UNKNOWN_FIELD.value, key,
                            "is no field of a packing build")
                    for key in document if key not in _FIELDS]
        for key, (_, pattern) in _FIELDS.items():
            if key not in document:
                refusals.append(Refusal(PackingCode.MISSING_FIELD.value, key, "is missing"))
            elif not isinstance(document[key], str) or not pattern.fullmatch(document[key]):
                refusals.append(Refusal(PackingCode.VALUE.value, key,
                                        f"{document[key]!r} is not a {key} a build reports"))
        if refusals:
            raise PackingRefused(source, refusals)
        return cls(**{key: document[key] for key in _FIELDS})


def check_report(report: str, build: PackingBuild) -> list[Refusal]:
    """Every way the image's `helm version` report differs from `build`: one
    refusal per differing or missing field, naming the report's field, or one for a
    report that is not a single `version.BuildInfo{…}` line. Any field compared
    with none, `KubeClientVersion` among them, is ignored: it names the Kubernetes
    client Helm was built against, which the build's commit already fixes."""
    shape = _REPORT.fullmatch(report)
    stated: dict[str, str] = {}
    if shape is not None:
        fields = shape.group("fields")
        found = list(_REPORT_FIELD.finditer(fields))
        rebuilt = _REPORT_SEPARATOR.join(field.group(0) for field in found)
        keys = [field.group("key") for field in found]
        if rebuilt == fields and len(set(keys)) == len(keys):
            stated = {field.group("key"): field.group("value") for field in found}
    if not stated:
        return [Refusal(PackingCode.REPORT.value, "report",
                        f"is not one `version.BuildInfo{{…}}` line: {report[:200]!r}")]
    refusals = []
    for key, (field, _) in _FIELDS.items():
        declared = getattr(build, key)
        if field not in stated:
            refusals.append(Refusal(PackingCode.BUILD_DIFFERS.value, field,
                                    f"is not reported; the declared build's is {declared}"))
        elif stated[field] != declared:
            refusals.append(Refusal(PackingCode.BUILD_DIFFERS.value, field,
                                    f"is {stated[field]}, not the declared build's {declared}"))
    return refusals


def check_image(image: str) -> list[Refusal]:
    """A refusal of an image reference that does not end in `@sha256:<64 hex>`, a
    tag alone naming whatever was last pushed under it; none otherwise."""
    if _IMAGE.fullmatch(image):
        return []
    return [Refusal(PackingCode.IMAGE_DIGEST.value, "image",
                    f"{image!r} is not named by its digest, `<ref>@sha256:<64 hex>`"
                    if image else "no packing image is given")]


def pack_arguments(*, image: str, chart_dir: PurePosixPath, out_dir: PurePosixPath, uid: int,
                   gid: int, version: str | None = None) -> list[str]:
    """The `docker run` that packs the chart at `chart_dir` into `out_dir` with
    `image`, as the user `uid:gid`; `version` is an uncommitted build's chart
    version, None for a committed build, which keeps its `Chart.yaml`'s own.

    The chart is mounted read-only, and the image writes only `/out` and its own
    `/tmp`, which is its `HOME`, so the package is the caller's and nothing else on
    the machine changes. `SOURCE_DATE_EPOCH=0` fixes the times Helm writes. The image
    reference is followed directly by `package`, the entrypoint being `helm`.
    Refuses (`PackingRefused`) an image not named by its digest, a path that is
    relative or holds `:`, which `-v` reads as its separator, and a version that is
    no uncommitted build's."""
    refusals = check_image(image)
    for where, path in (("chart_dir", chart_dir), ("out_dir", out_dir)):
        if not path.is_absolute() or ":" in str(path):
            refusals.append(Refusal(PackingCode.PATH.value, where,
                                    f"{str(path)!r} is not an absolute path without `:`"))
    if version is not None and not _DIRTY_VERSION.fullmatch(version):
        refusals.append(Refusal(PackingCode.VERSION.value, "version",
                                f"{version!r} is not an uncommitted build's chart version, "
                                "`<x.y.z>-dirty.g<rev9>`"))
    if refusals:
        raise PackingRefused("packing", refusals)
    return ["docker", "run", "--rm", "--user", f"{uid}:{gid}",
            "-e", "HOME=/tmp", "-e", "SOURCE_DATE_EPOCH=0",
            "-v", f"{chart_dir}:/chart:ro", "-v", f"{out_dir}:/out",
            image, "package", "/chart", "-d", "/out",
            *(["--version", version] if version is not None else [])]
