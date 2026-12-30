"""`make check-citations` runs under the change workflow's own interpreter."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _executable(path: Path, text: str) -> None:
    path.write_text(text, "utf-8")
    path.chmod(0o755)


@pytest.mark.parametrize("first_line", ["#!{directory}/python", "#!/bin/sh"])
def test_the_interpreter_is_the_python_beside_the_command(tmp_path: Path, first_line: str) -> None:
    installed, on_path = tmp_path / "tool/bin", tmp_path / "bin"
    installed.mkdir(parents=True)
    on_path.mkdir()
    # The Makefile has the target only where the command names a fragment to include, so
    # the stand-in answers one, under either interpreter.
    fragment = tmp_path / "fragment.mk"
    fragment.touch()
    _executable(installed / "python", '#!/bin/sh\nexec /bin/sh "$@"\n')
    _executable(installed / "change-workflow",
                f"{first_line.format(directory=installed)}\necho '{fragment}'\n")
    (on_path / "change-workflow").symlink_to(installed / "change-workflow")
    environment = {**os.environ, "PATH": f"{on_path}{os.pathsep}{os.environ['PATH']}"}
    # The target passes on a change its caller names, in the environment or on the
    # command line of a make this runs under, which MAKEFLAGS carries; and the suite's
    # own make leaves the workflow out.
    for name in ("CHANGE", "MAKEFLAGS", "WITHOUT_CHANGE_WORKFLOW"):
        environment.pop(name, None)

    ran = subprocess.run(["make", "--no-print-directory", "--dry-run", "check-citations"],
                         cwd=ROOT, env=environment, capture_output=True, text=True, check=True)

    assert ran.stdout.split() == [f"{installed}/python", "scripts/check_citations.py"]
