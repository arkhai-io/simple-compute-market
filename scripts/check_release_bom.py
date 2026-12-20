#!/usr/bin/env python3
"""Hold a release's bill of materials to the declaration at its own source revision.

`make check-release-bom BOM=<path>` reads a bill of materials from a file — a
release's record, such as the one a deployer derives from the inventory that ran
by the record transform (`docs/guidance/repository/published-packages.md`, "The
bill of materials") — and refuses unless:

1. it is well formed in layout 1 or 2, with only its layout's fields and no URL
   but the public vcs link (`scripts/release_bom.py`), a layout-2 record carrying
   a well-formed `arkhai:inventory` and every dirty name following its
   `arkhai:uncommitted`;
2. it is a release's record: not a layout-2 inventory, whose subject has no
   version, nor a record of an uncommitted build, which is never released;
3. its components, by bom-ref, are each named once and are exactly the release
   components `manifests/release-components.json` declares at the record's own
   `arkhai:source-revision`, no development image among them.

The declaration is read through git at that revision, so the verdict follows the
record and not whatever commit the checkout holds; a checkout lacking the commit
is refused, naming it and the fetch that brings it. It reads git and the file
alone: no store, no inventory, no credential.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from check_release_record import component_problems, not_a_release
from check_release_versions import git
from release_bom import BomError, BomRefused, parse
from release_components import REPO_ROOT


def check(path: Path, root: Path = REPO_ROOT) -> tuple[list[str], str]:
    """Every refusal for the record at `path`, and what it was found to record."""
    try:
        data = path.read_bytes()
    except OSError as error:
        return [f"cannot read {path}: {error.strerror or error}"], ""
    try:
        bom = parse(data, str(path))
    except BomRefused as error:
        # The output already names the record, so each refusal stands alone.
        return ["\n".join(line.strip() for line in str(error).splitlines()[1:])], ""
    except BomError as error:
        return [str(error)], ""
    refused = not_a_release(bom)
    if refused:
        return refused, ""
    revision = bom.source_revision
    if git(root, "cat-file", "-e", f"{revision}^{{commit}}").returncode != 0:
        return [f"the checkout lacks {revision}, the record's arkhai:source-revision, so the "
                "declaration it was built from cannot be read; fetch it with "
                f"`git fetch <remote> {revision}` and run the check again"], ""
    problems = component_problems(bom, root, revision, f"its source revision {revision[:9]}",
                                  f"its source revision {revision[:9]}")
    return problems, (f"{path} records marketplace {bom.version} in layout {bom.layout}, "
                      "naming exactly the release components the declaration at its source "
                      f"revision {revision[:9]} declares")


def main(argv: list[str] | None = None, root: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bom", type=Path, help="the bill of materials to check")
    arguments = parser.parse_args(argv)
    problems, summary = check(arguments.bom, root)
    if problems:
        print(f"check-release-bom: {arguments.bom}:", file=sys.stderr)
        for problem in problems:
            for line in problem.splitlines():
                print(f"  {line}", file=sys.stderr)
        return 1
    print(f"OK: {summary}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
