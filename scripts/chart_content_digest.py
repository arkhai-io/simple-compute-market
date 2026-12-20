#!/usr/bin/env python3
"""Print a chart package's layout-1 content digest.

A layout-1 bill of materials identifies its chart by a content digest, a dirhash
of the package's regular files, where layout 2 records the package's SHA-256
(`scripts/release_bom.py`). `make chart-content-digest PACKAGE=<package>` computes
it from the package file alone, so a package can be compared offline with a
record already cut in layout 1. It refuses the package that a release check
refuses: one storing a path twice, or a member path Git ignores under the
declared chart's directory (the build-inventory wheel's `read_chart_package`,
with `ignored_under`).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from release_bom import (
    BomError,
    PackageRefused,
    content_digest,
    ignored_under,
    read_chart_package,
)
from release_components import DECLARATION_PATH, REPO_ROOT, DeclarationError, load


def main(argv: list[str] | None = None, root: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("package", type=Path, help="the chart package to digest")
    arguments = parser.parse_args(argv)
    try:
        if not arguments.package.is_file():
            raise BomError(f"there is no chart package at {arguments.package}")
        chart_dir = root / load(root / DECLARATION_PATH).chart.path
        chart = read_chart_package(arguments.package, ignored=ignored_under(chart_dir))
        digest = content_digest(chart)
    except (BomError, PackageRefused, DeclarationError) as error:
        print(f"chart-content-digest: {error}", file=sys.stderr)
        return 1
    print(f"OK: {chart.name} {chart.version} content digest {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
