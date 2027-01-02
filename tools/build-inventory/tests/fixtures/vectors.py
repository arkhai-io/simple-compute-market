"""The layout's vectors, read as an adopter of the wheel reads them, and the
comparisons the vector and structure tests share."""

from __future__ import annotations

import json
from collections.abc import Iterable
from importlib.resources import files
from importlib.resources.abc import Traversable
from typing import Any

from build_inventory import Profile

LAYOUT_2 = files("build_inventory") / "vectors" / "layout-2"


def manifest() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((LAYOUT_2 / "manifest.json").read_text(encoding="utf-8"))
    return loaded


def profile(stated: dict[str, Any]) -> Profile:
    """The manifest's profile, under the profile's own field names."""
    return Profile(**{**stated, "platforms": tuple(stated["platforms"])})


def vector_files(root: Traversable, prefix: str = "") -> list[str]:
    """Every file under `root`, by its path relative to it."""
    found: list[str] = []
    for entry in root.iterdir():
        if entry.is_dir():
            found.extend(vector_files(entry, f"{prefix}{entry.name}/"))
        else:
            found.append(f"{prefix}{entry.name}")
    return sorted(found)


def codes_without_a_case(codes: Iterable[str], cases: list[dict[str, Any]]) -> list[str]:
    """Those of `codes` no refused case names."""
    named = {refusal["code"] for case in cases for refusal in case.get("refusals", [])}
    return sorted(set(codes) - named)


def missing_from_wheel(source_files: Iterable[str], wheel_members: Iterable[str]) -> list[str]:
    """Those of the source's vector files, by their path under `build_inventory/`,
    that the wheel's members lack."""
    return sorted(set(source_files) - set(wheel_members))
