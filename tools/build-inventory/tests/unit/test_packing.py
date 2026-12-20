"""`pack` through its runner seam: the build check first, then the packing, into a
directory of its own. The runner stands in for Docker, answering the report and
writing the package where the `docker run` mounts `/out`."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from build_inventory import PackingBuild, PackingRefused, pack_arguments
from build_inventory.packing import pack, run

BUILD = PackingBuild(version="v4.3.3-pr32670", commit="7dd2eb882911afb029c0145f6c01d257f40f8511",
                     tree="clean", go="go1.27.5")
IMAGE = "registry.example/helm-pack@sha256:" + "1" * 64
REPORT = ('version.BuildInfo{Version:"v4.3.3-pr32670", '
          'GitCommit:"7dd2eb882911afb029c0145f6c01d257f40f8511", GitTreeState:"clean", '
          'GoVersion:"go1.27.5", KubeClientVersion:"v1.37"}\n')


class Docker:
    """Answers `version` with `report`, and `package` by writing `emits` into the
    directory mounted at `/out`; records every command."""

    def __init__(self, report: str = REPORT, emits: Sequence[str] = ("chart-0.1.0.tgz",),
                 fails: str | None = None):
        self.report, self.emits, self.fails = report, emits, fails
        self.calls: list[list[str]] = []

    def __call__(self, argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        argv = list(argv)
        self.calls.append(argv)
        command = argv[argv.index(IMAGE) + 1]
        if command == self.fails:
            return subprocess.CompletedProcess(argv, 1, "", "denied\n")
        if command == "version":
            return subprocess.CompletedProcess(argv, 0, self.report, "")
        out = next(mount.split(":")[0] for mount in argv if mount.endswith(":/out"))
        for name in self.emits:
            (Path(out) / name).write_bytes(b"package")
        return subprocess.CompletedProcess(argv, 0, "", "")


def _chart(tmp_path: Path) -> Path:
    chart = tmp_path / "chart"
    chart.mkdir()
    return chart


def test_the_report_is_checked_then_the_chart_packed_and_the_package_returned(
        tmp_path: Path) -> None:
    docker = Docker()
    chart, out = _chart(tmp_path), tmp_path / "out"

    package = pack(BUILD, image=IMAGE, chart_dir=chart, out_dir=out, runner=docker)

    assert docker.calls == [
        ["docker", "run", "--rm", IMAGE, "version"],
        pack_arguments(image=IMAGE, chart_dir=chart.resolve(), out_dir=out.resolve(),
                       uid=os.getuid(), gid=os.getgid()),
    ]
    assert package == out.resolve() / "chart-0.1.0.tgz"
    assert package.read_bytes() == b"package"


def test_an_uncommitted_build_is_packed_under_its_version(tmp_path: Path) -> None:
    docker = Docker()

    pack(BUILD, image=IMAGE, chart_dir=_chart(tmp_path), out_dir=tmp_path / "out",
         version="0.1.0-dirty.g97f39de5e", runner=docker)

    assert docker.calls[1][-2:] == ["--version", "0.1.0-dirty.g97f39de5e"]


def test_an_image_reports_another_commit_and_pack_packs_nothing(tmp_path: Path) -> None:
    docker = Docker(report=REPORT.replace("7dd2eb88", "bec5b06e"))
    out = tmp_path / "out"

    with pytest.raises(PackingRefused) as refused:
        pack(BUILD, image=IMAGE, chart_dir=_chart(tmp_path), out_dir=out, runner=docker)

    assert [(r.code, r.where) for r in refused.value.refusals] == [("build-differs", "GitCommit")]
    assert docker.calls == [["docker", "run", "--rm", IMAGE, "version"]]
    assert not out.exists()


def test_an_image_named_by_a_tag_runs_nothing(tmp_path: Path) -> None:
    docker = Docker()

    with pytest.raises(PackingRefused) as refused:
        pack(BUILD, image="registry.example/helm-pack:v4.3.3", chart_dir=_chart(tmp_path),
             out_dir=tmp_path / "out", runner=docker)

    assert [(r.code, r.where) for r in refused.value.refusals] == [("image-digest", "image")]
    assert docker.calls == []


def test_an_output_directory_already_there_runs_nothing(tmp_path: Path) -> None:
    docker = Docker()
    out = tmp_path / "out"
    out.mkdir()

    with pytest.raises(PackingRefused) as refused:
        pack(BUILD, image=IMAGE, chart_dir=_chart(tmp_path), out_dir=out, runner=docker)

    assert [(r.code, r.where) for r in refused.value.refusals] == [("path", "out_dir")]
    assert docker.calls == []


def test_a_command_that_cannot_start_is_answered_as_one_that_failed() -> None:
    result = run(["build-inventory-test-no-such-command", "version"])

    assert result.returncode == 127 and "build-inventory-test-no-such-command" in result.stderr


@pytest.mark.parametrize("fails", ["version", "package"])
def test_a_command_that_fails_is_refused_with_its_output(tmp_path: Path, fails: str) -> None:
    with pytest.raises(PackingRefused) as refused:
        pack(BUILD, image=IMAGE, chart_dir=_chart(tmp_path), out_dir=tmp_path / "out",
             runner=Docker(fails=fails))

    (refusal,) = refused.value.refusals
    assert (refusal.code, refusal.where) == ("run", "docker")
    assert refusal.message.endswith("exited 1: denied")


@pytest.mark.parametrize("emits", [(), ("a-0.1.0.tgz", "b-0.1.0.tgz"), ("chart-0.1.0.tar",)])
def test_a_run_emitting_other_than_one_package_is_refused(
        tmp_path: Path, emits: tuple[str, ...]) -> None:
    with pytest.raises(PackingRefused) as refused:
        pack(BUILD, image=IMAGE, chart_dir=_chart(tmp_path), out_dir=tmp_path / "out",
             runner=Docker(emits=emits))

    assert [(r.code, r.where) for r in refused.value.refusals] == [("emitted", "out_dir")]
