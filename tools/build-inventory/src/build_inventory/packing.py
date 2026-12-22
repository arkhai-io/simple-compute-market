"""Pack a chart with a packing image, through `docker run`.

One of the wheel's two modules that start a process; the core never imports it, so
a consumer reading documents needs no Docker. The contract it runs — the declared
build, the build check and the exact `docker run` — is the core's
`build_inventory.packing_build`.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path, PurePosixPath

from build_inventory.packing_build import (
    PackingBuild,
    PackingCode,
    PackingRefused,
    check_report,
    pack_arguments,
)
from build_inventory.reader import Refusal

Runner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]
"""Runs one command, capturing its standard output and error as text."""


def run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """Run `argv`; a command that cannot start, such as a `docker` not on `PATH`,
    is answered as one that failed, exit 127, so it is refused as any failure is."""
    try:
        return subprocess.run(list(argv), capture_output=True, text=True)
    except OSError as error:
        return subprocess.CompletedProcess(list(argv), 127, "", str(error))


def _failed(argv: Sequence[str], result: subprocess.CompletedProcess[str]) -> PackingRefused:
    return PackingRefused("packing", [Refusal(
        PackingCode.RUN.value, "docker", f"`{' '.join(argv)}` exited {result.returncode}: "
        + (result.stderr or result.stdout).strip())])


def _out_dir_exists(out_dir: Path) -> PackingRefused:
    return PackingRefused("packing", [Refusal(
        PackingCode.PATH.value, "out_dir",
        f"{out_dir} already exists; the package is emitted into a directory of its own")])


def pack(build: PackingBuild, *, image: str, chart_dir: Path, out_dir: Path,
         version: str | None = None, runner: Runner = run) -> Path:
    """Pack the chart at `chart_dir` with `image` into `out_dir`, which this
    creates, and return the package's path.

    The image is refused before any command runs where it is not named by its
    digest, and its `helm version` report is checked against `build` before
    anything is packed, so an image reporting another build packs nothing. The
    package is written by the caller's own user, so it is the caller's. `version`
    is an uncommitted build's chart version, None for a committed build. Raises
    `PackingRefused` on any refusal, an `out_dir` that already exists, a command
    that fails, or a run emitting other than one package.
    """
    chart_dir, out_dir = chart_dir.resolve(), out_dir.resolve()
    argv = pack_arguments(image=image, chart_dir=PurePosixPath(chart_dir),
                          out_dir=PurePosixPath(out_dir), uid=os.getuid(), gid=os.getgid(),
                          version=version)
    if out_dir.exists():
        raise _out_dir_exists(out_dir)
    report_argv = ["docker", "run", "--rm", image, "version"]
    reported = runner(report_argv)
    if reported.returncode != 0:
        raise _failed(report_argv, reported)
    refusals = check_report(reported.stdout, build)
    if refusals:
        raise PackingRefused(f"the packing image {image}", refusals)
    # A directory made here holds only what this run emits, so the one package in
    # it is the run's own.
    try:
        out_dir.mkdir(parents=True)
    except FileExistsError as error:
        raise _out_dir_exists(out_dir) from error
    packed = runner(argv)
    if packed.returncode != 0:
        raise _failed(argv, packed)
    emitted = sorted(out_dir.iterdir())
    if len(emitted) != 1 or emitted[0].suffix != ".tgz":
        names = [path.name for path in emitted]
        raise PackingRefused("packing", [Refusal(
            PackingCode.EMITTED.value, "out_dir",
            f"the run emitted {names}, not one chart package")])
    return emitted[0]
