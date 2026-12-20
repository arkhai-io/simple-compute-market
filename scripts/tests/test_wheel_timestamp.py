"""A wheel's bytes follow its sources alone, whatever `SOURCE_DATE_EPOCH` the
environment sets.

The build backend stamps every member's time into a wheel and takes it from
`SOURCE_DATE_EPOCH` when the variable is set. Every Makefile that builds a wheel
exports the time `.source-date-epoch` declares, Hatchling's own default, so an
ambient value changes nothing. This builds
`tools/injected-time`'s wheel through its root target, as `make dist` does, once
under another timestamp and once with none, with the `make` and `uv` every runner
has.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

from release_components import REPO_ROOT


def _built(dist_dir: Path, timestamp: str | None) -> str:
    """The SHA-256 of the one wheel `make dist-injected-time` writes to `dist_dir`."""
    environment = {key: value for key, value in os.environ.items()
                   if key not in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL",
                                  "SOURCE_DATE_EPOCH")}
    if timestamp is not None:
        environment["SOURCE_DATE_EPOCH"] = timestamp
    subprocess.run(["make", "--no-print-directory", "dist-injected-time",
                    f"DIST_DIR={dist_dir}"], cwd=REPO_ROOT, env=environment, check=True,
                   capture_output=True)
    (wheel,) = dist_dir.glob("arkhai_injected_time-*.whl")
    return hashlib.sha256(wheel.read_bytes()).hexdigest()


def test_the_environment_sets_another_timestamp(tmp_path: Path) -> None:
    assert _built(tmp_path / "epoch-zero", "0") == _built(tmp_path / "unset", None)
