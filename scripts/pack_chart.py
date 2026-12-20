#!/usr/bin/env python3
"""Pack the declared chart with the declared packing build, into the wheelhouse
directory.

`make pack-chart HELM_PACK_IMAGE=<ref>@sha256:<digest>` packs the chart only by
`docker run` of the packing image the deployer supplies, named by its digest,
through the build-inventory wheel's packing contract
(`docs/guidance/repository/package-versions.md`, "The version check"). Before
anything else it refuses an absent image or one with no digest. It reads the build
the image must report from the chart's `helm-build.json`, checks the image's
`helm version` report against it and refuses, packing nothing, where any field
differs. The package is then held to its own members — no path stored twice, no
member path Git ignores under the chart's directory — before it replaces
`<name>-<version>.tgz` in the directory given, so a refused package never reaches
it. It prints the package's path and SHA-256, its identity: one image, named by its
digest, packs an unchanged chart to one package.

Every other Helm command keeps the developer's own Helm, which `.helm-version`
pins for CI.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from release_bom import (
    Ignored,
    PackageRefused,
    PackingBuild,
    PackingRefused,
    Runner,
    check_image,
    ignored_under,
    pack,
    read_chart_package,
    run_command,
)
from release_components import DECLARATION_PATH, REPO_ROOT, DeclarationError, load

BUILD_FILE = "helm-build.json"


def main(argv: list[str] | None = None, root: Path = REPO_ROOT, runner: Runner = run_command,
         ignored: Callable[[Path], Ignored] = ignored_under) -> int:
    """`runner` runs each `docker` command and `ignored` answers, for the chart's
    directory, which member paths its repository ignores."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", default="",
                        help="the packing image, <ref>@sha256:<digest> (HELM_PACK_IMAGE)")
    parser.add_argument("--dist-dir", required=True, type=Path,
                        help="the directory the package is written to")
    arguments = parser.parse_args(argv)
    refusals = check_image(arguments.image)
    if refusals:
        for refusal in refusals:
            print(f"pack-chart: HELM_PACK_IMAGE: {refusal.message} ({refusal.code})",
                  file=sys.stderr)
        return 1
    try:
        chart_dir = root / load(root / DECLARATION_PATH).chart.path
        build_file = chart_dir / BUILD_FILE
        if not build_file.is_file():
            print(f"pack-chart: {build_file} is missing; it declares the build the packing "
                  "image must report", file=sys.stderr)
            return 1
        build = PackingBuild.parse(build_file.read_bytes(),
                                   source=str(build_file.relative_to(root)))
        arguments.dist_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=arguments.dist_dir) as scratch:
            packed = pack(build, image=arguments.image, chart_dir=chart_dir,
                          out_dir=Path(scratch) / "out", runner=runner)
            chart = read_chart_package(packed, ignored=ignored(chart_dir))
            package = arguments.dist_dir.resolve() / packed.name
            os.replace(packed, package)
    except (PackingRefused, PackageRefused, DeclarationError, OSError) as error:
        print(f"pack-chart: {error}", file=sys.stderr)
        return 1
    print(f"OK: packed {chart.name} {chart.version} to {package}, SHA-256 {chart.sha256}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
