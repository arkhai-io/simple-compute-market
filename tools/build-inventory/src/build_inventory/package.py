"""Judge a chart's package by its own members.

A package is read from its file alone — its members, its `Chart.yaml`, its bytes —
never from the chart's directory, so its identity cannot follow local state the
directory holds today.
"""

from __future__ import annotations

import hashlib
import re
import tarfile
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

Ignored = Callable[[list[str]], set[str]]
"""Which of a package's member paths, each relative to the chart's directory, the
chart's repository ignores."""


class PackageRefused(ValueError):
    """A chart package the checks refuse, or one that cannot be read."""


@dataclass(frozen=True)
class ChartPackage:
    """A chart's package: the name and version its `Chart.yaml` states, the SHA-256
    hex of the package file, and its regular files by archive path."""

    name: str
    version: str
    sha256: str
    members: Mapping[str, bytes]


def _chart_field(chart_yaml: str, field: str) -> str | None:
    """A top-level scalar of a `Chart.yaml`, read by pattern rather than by a YAML
    parser, which the standard library does not have."""
    match = re.search(rf"^{re.escape(field)}:[ \t]*['\"]?([^'\"\s#]+)", chart_yaml, re.MULTILINE)
    return match.group(1) if match else None


def _members(path: Path) -> dict[str, bytes]:
    """The package's regular files by archive path.

    A path stored twice is refused, even with one content each time: a reader that
    counts every stored file and one that collapses repeats would see two packages
    in one.
    """
    files: dict[str, bytes] = {}
    try:
        with tarfile.open(path, "r:gz") as tar:
            for member in tar.getmembers():
                if not member.isreg():
                    continue
                if member.name in files:
                    raise PackageRefused(f"{path.name} stores {member.name} more than once")
                handle = tar.extractfile(member)
                assert handle is not None
                files[member.name] = handle.read()
    except (OSError, EOFError, zlib.error, tarfile.TarError) as error:
        raise PackageRefused(f"cannot read {path} as a gzipped tar archive: {error}") from error
    return files


def read_chart_package(path: Path, *, ignored: Ignored) -> ChartPackage:
    """The chart package at `path`, or `PackageRefused`.

    It is refused when it stores a path twice, stores anything outside one
    top-level directory, states no name or no version in that directory's
    `Chart.yaml`, or stores a member path `ignored` names: such a file — a lock a
    dependency update writes, a test run's cache — is local state, so an identity
    counting it would change with no tracked file changing.
    """
    files = _members(path)
    tops = {member.split("/", 1)[0] for member in files}
    outside = sorted(member for member in files if "/" not in member)
    if outside or len(tops) != 1:
        raise PackageRefused(f"{path.name} stores files outside one chart directory: "
                             + ", ".join(outside or sorted(tops)))
    (top,) = tops
    chart_yaml = files.get(f"{top}/Chart.yaml")
    text = chart_yaml.decode("utf-8", "replace") if chart_yaml is not None else ""
    name, version = _chart_field(text, "name"), _chart_field(text, "version")
    if not name or not version:
        raise PackageRefused(f"{path.name}'s {top}/Chart.yaml states no name or no version")
    stored = sorted(member.split("/", 1)[1] for member in files)
    found = sorted(set(stored) & ignored(stored))
    if found:
        raise PackageRefused(f"{path.name} stores {len(found)} file(s) the chart's repository "
                             "ignores; keep them out of the package: " + ", ".join(found))
    return ChartPackage(name=name, version=version,
                        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                        members=MappingProxyType(files))
