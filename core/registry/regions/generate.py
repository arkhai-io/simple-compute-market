#!/usr/bin/env python3
"""Regenerate the registry's packaged region table from a pinned CLDR release.

The table the registry matches regions by, ``src/core_registry/regions.json``,
is derived from two files of one Unicode CLDR release, kept verbatim beside this
script under ``cldr-<release>/`` with their licence:

* ``region.xml``, CLDR's region validity (``common/validity/region.xml`` of the
  CLDR repository's ``release-<release>`` tag): its ``regular`` regions are the
  two-letter countries, and its three-digit ``macroregion`` codes the UN M49
  areas. CLDR's two-letter macroregions -- ``EU``, ``EZ``, ``UN``, ``QO`` -- are
  groupings, not regions, and are left out.
* ``territoryContainment.json``, CLDR's territory containment as the cldr-json
  release ``<release>.0.0`` publishes it (``cldr-core/supplemental/``): each
  area's members. A deprecated group is left out. A member of an area's own
  group that is a grouping rather than a region is replaced by its members, so
  ``009`` keeps the territories it holds through ``QO``; a member of an area's
  grouping-status line that is not a region (``001``'s ``EU``, ``EZ``, ``UN``)
  is dropped, since its territories are the area's through its own groups.

The output is written deterministically, so running this script against the
same release reproduces the packaged file byte for byte, which a unit test of
the registry holds. Moving to another release adds its files under a new
``cldr-<release>/`` and names it with ``--release``.

Usage: ``python3 core/registry/regions/generate.py [--release 49] [--write]``. Run
bare, it reports whether the packaged table is current and writes nothing;
``--write`` rewrites it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGED = HERE.parent / "src" / "core_registry" / "regions.json"
DEFAULT_RELEASE = "49"

_COUNTRY = re.compile(r"[A-Z]{2}")
_AREA = re.compile(r"[0-9]{3}")


def _expand(item: str) -> list[str]:
    """CLDR validity's ``AC~G`` or ``013~5``: a code and the codes up to the
    last character the range names."""
    if "~" not in item:
        return [item]
    start, end = item.split("~")
    prefix, first = start[:-len(end)], start[-len(end):]
    if len(end) != 1:
        raise ValueError(f"unsupported validity range {item!r}")
    return [prefix + chr(code) for code in range(ord(first), ord(end) + 1)]


def _validity(region_xml: str, status: str) -> list[str]:
    root = ElementTree.fromstring(region_xml)
    codes: list[str] = []
    for element in root.iter("id"):
        if element.get("type") == "region" and element.get("idStatus") == status:
            for item in (element.text or "").split():
                codes.extend(_expand(item))
    return codes


def render(region_xml: str, containment_json: str, release: str) -> str:
    """The packaged table's exact text for one release's two files."""
    countries = sorted(code for code in _validity(region_xml, "regular") if _COUNTRY.fullmatch(code))
    areas = sorted(code for code in _validity(region_xml, "macroregion") if _AREA.fullmatch(code))
    regions = set(countries) | set(areas)

    groups: dict[str, set[str]] = {}
    for key, group in json.loads(containment_json)["supplemental"]["territoryContainment"].items():
        code, _, status = key.partition("-status-")
        if status == "deprecated":
            continue
        contained = set(group["_contains"])
        if status == "grouping":
            contained &= regions
        groups.setdefault(code, set()).update(contained)

    def members(code: str, seen: frozenset[str] = frozenset()) -> set[str]:
        if code in regions:
            return {code}
        if code in seen:
            raise ValueError(f"CLDR containment cycles through {code!r}")
        return {
            region for member in groups.get(code, ()) for region in members(member, seen | {code})
        }

    table = {
        "source": {
            "name": "Unicode CLDR",
            "release": release,
            "license": "Unicode-3.0",
            "files": [
                f"common/validity/region.xml at release-{release}",
                f"cldr-json cldr-core/supplemental/territoryContainment.json at {release}.0.0",
            ],
        },
        "countries": countries,
        "areas": {
            area: sorted({region for member in groups.get(area, ()) for region in members(member)})
            for area in areas
        },
    }
    unknown = sorted(code for code in groups if _AREA.fullmatch(code) and code not in regions)
    if unknown:
        raise ValueError(f"CLDR containment names areas its validity does not: {unknown}")
    return json.dumps(table, indent=2, sort_keys=True) + "\n"


def render_release(release: str) -> str:
    source = HERE / f"cldr-{release}"
    return render(
        (source / "region.xml").read_text(encoding="utf-8"),
        (source / "territoryContainment.json").read_text(encoding="utf-8"),
        release,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release", default=DEFAULT_RELEASE)
    parser.add_argument("--write", action="store_true", help="rewrite the packaged table")
    args = parser.parse_args(argv)
    text = render_release(args.release)
    if args.write:
        PACKAGED.write_text(text, encoding="utf-8")
        print(f"wrote {PACKAGED}")
        return 0
    current = PACKAGED.exists() and PACKAGED.read_text(encoding="utf-8") == text
    print("the packaged region table is current" if current else "the packaged region table differs")
    return 0 if current else 1


if __name__ == "__main__":
    sys.exit(main())
