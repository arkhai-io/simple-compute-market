"""What Git ignores under a chart's directory, asked of real Git in a scratch
repository: external-process integration with a tool every runner has."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from build_inventory import PackageRefused, read_chart_package
from build_inventory.git import ignored_under
from tests.fixtures.packages import CHART_FILES, archive


@pytest.fixture
def chart_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The chart directory `helm/` of a scratch repository, which ignores what a
    dependency update and a test run leave there."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = tmp_path / "repo"
    (root / "helm" / "charts").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".gitignore").write_text("helm/charts/*.tgz\n*.pyc\nhelm/Chart.lock\n", "utf-8")
    (root / "helm" / "Chart.yaml").write_text("name: chart\nversion: 0.1.0\n", "utf-8")
    return root / "helm"


def test_a_package_storing_a_path_git_ignores_is_refused_naming_it(chart_dir: Path,
                                                                  tmp_path: Path) -> None:
    package = archive(tmp_path / "chart-0.1.0.tgz",
                      [*CHART_FILES, ("chart/charts/sub-0.1.0.tgz", b"sub")])

    with pytest.raises(PackageRefused, match=r"ignores; keep them out of the package: "
                                             r"charts/sub-0\.1\.0\.tgz$"):
        read_chart_package(package, ignored=ignored_under(chart_dir))


def test_a_file_ignored_on_disk_but_not_packaged_passes(chart_dir: Path, tmp_path: Path) -> None:
    (chart_dir / "Chart.lock").write_text("generated: now\n", "utf-8")
    (chart_dir / "charts" / "sub-0.1.0.tgz").write_bytes(b"sub")
    package = archive(tmp_path / "chart-0.1.0.tgz", CHART_FILES)

    assert read_chart_package(package, ignored=ignored_under(chart_dir)).name == "chart"


def test_a_tracked_file_an_ignore_rule_matches_passes(chart_dir: Path, tmp_path: Path) -> None:
    (chart_dir / "files").mkdir()
    (chart_dir / "files" / "fixture.pyc").write_bytes(b"\x00")
    subprocess.run(["git", "add", "-f", "files/fixture.pyc"], cwd=chart_dir, check=True)
    package = archive(tmp_path / "chart-0.1.0.tgz",
                      [*CHART_FILES, ("chart/files/fixture.pyc", b"\x00")])

    assert read_chart_package(package, ignored=ignored_under(chart_dir)).name == "chart"


def test_paths_are_judged_by_name_relative_to_the_chart(chart_dir: Path) -> None:
    ignored = ignored_under(chart_dir)

    assert ignored(["Chart.yaml", "charts/sub-0.1.0.tgz", "render.pyc", "Chart.lock"]) == {
        "charts/sub-0.1.0.tgz", "render.pyc", "Chart.lock"}
    assert ignored([]) == set()


def test_a_path_beginning_with_a_colon_is_judged_as_a_path(chart_dir: Path) -> None:
    (chart_dir / ".gitignore").write_text(":notes\n*.local\n", "utf-8")

    assert ignored_under(chart_dir)([":notes", ":!x.local", ":kept", ":!kept"]) == {
        ":notes", ":!x.local"}


def test_a_chart_directory_outside_any_repository_is_refused(tmp_path: Path,
                                                            monkeypatch: pytest.MonkeyPatch
                                                            ) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    # Git looks for a repository no higher than the scratch directory.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))

    with pytest.raises(PackageRefused, match="cannot ask Git which of the package's paths"):
        ignored_under(outside)(["Chart.yaml"])
