"""What Git ignores under a chart's directory, for `read_chart_package`.

One of the wheel's two modules that start a process, beside `packing`; the core
never imports it, so a consumer reading documents needs no Git.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from build_inventory.package import Ignored, PackageRefused

# Makes Git read a path as a path, whatever character it begins with.
_LITERAL = "./"


def ignored_under(chart_dir: Path) -> Ignored:
    """The `ignored` answer for a chart whose directory is `chart_dir`.

    It runs `git check-ignore -z --stdin` in `chart_dir` over the member paths,
    each relative to it. Git judges each path by name, whether or not the tree
    holds it, so a package is judged by what it stores and not by what the
    directory holds today; a tracked path is never ignored. Each path is given to
    Git as `./<path>`, since Git reads a leading `:` as pathspec magic, and is
    answered as it was asked. A directory Git cannot answer for, such as
    one outside any repository, is refused.
    """
    def ignored(paths: list[str]) -> set[str]:
        listed = [path for path in paths if path]
        if not listed:
            return set()
        result = subprocess.run(
            ["git", "check-ignore", "-z", "--stdin"], cwd=chart_dir,
            input="".join(f"{_LITERAL}{path}\0" for path in listed).encode("utf-8"),
            capture_output=True)
        # check-ignore exits 1 when it ignores none of the paths.
        if result.returncode not in (0, 1):
            raise PackageRefused(
                f"cannot ask Git which of the package's paths it ignores under {chart_dir}: "
                + result.stderr.decode("utf-8", "replace").strip())
        return {path.removeprefix(_LITERAL)
                for path in result.stdout.decode("utf-8").split("\0") if path}

    return ignored
