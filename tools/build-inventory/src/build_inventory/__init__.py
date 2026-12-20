"""Layout 2 of a build's CycloneDX inventory and a release's record.

The core — this package but its `git` module — reads a document under a
repository's `Profile` (`parse`), writes an inventory (`write_inventory`), derives
a release's record from one (`record_from_inventory`), names a build's artifacts
(`Names`), and judges a chart package by its own members (`read_chart_package`).
It starts no process, reaches no network and needs no credential.
`build_inventory.git.ignored_under` answers which member paths Git ignores. The
layout's test vectors are package data under `build_inventory/vectors/`. The
component depends on the standard library alone, Python 3.10 or later.
"""

from build_inventory.names import Names
from build_inventory.package import ChartPackage, Ignored, PackageRefused, read_chart_package
from build_inventory.profile import Profile
from build_inventory.reader import (
    KINDS,
    LAYOUT,
    Bom,
    BomRefused,
    Code,
    Component,
    Refusal,
    parse,
    wheel_file_name_pattern,
)
from build_inventory.writer import (
    NOT_AN_INVENTORY,
    Artifact,
    Binary,
    Chart,
    File,
    Image,
    Npm,
    Wheel,
    record_from_inventory,
    write_inventory,
)

__all__ = [
    "KINDS",
    "LAYOUT",
    "NOT_AN_INVENTORY",
    "Artifact",
    "Binary",
    "Bom",
    "BomRefused",
    "Chart",
    "ChartPackage",
    "Code",
    "Component",
    "File",
    "Ignored",
    "Image",
    "Names",
    "Npm",
    "PackageRefused",
    "Profile",
    "Refusal",
    "Wheel",
    "parse",
    "read_chart_package",
    "record_from_inventory",
    "wheel_file_name_pattern",
    "write_inventory",
]
