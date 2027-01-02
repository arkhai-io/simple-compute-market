"""The layout-1 content digest of a chart package, over tarballs the tests write,
judged against the chart directory of a scratch repository's declaration."""

from __future__ import annotations

import io
import os
import tarfile
from pathlib import Path

import pytest

from chart_content_digest import main
from release_bom_fixtures import Repository

FILES = [("arkhai-node-operator/Chart.yaml",
          b"apiVersion: v2\nname: arkhai-node-operator\nversion: 0.1.0\n"),
         ("arkhai-node-operator/values.yaml", b"image: {}\n")]


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key, value in {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                       "GIT_AUTHOR_NAME": "fixture", "GIT_COMMITTER_NAME": "fixture",
                       "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
                       "GIT_COMMITTER_EMAIL": "fixture@example.invalid"}.items():
        monkeypatch.setenv(key, value)
    return Repository(tmp_path / "repo").root


def _package(path: Path, files: list[tuple[str, bytes]]) -> Path:
    with tarfile.open(path, "w:gz") as tar:
        for name, data in files:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


def test_a_fixed_packages_digest_is_printed_on_one_ok_line(root: Path, tmp_path: Path, capsys) -> None:
    package = _package(tmp_path / "chart.tgz", FILES)

    assert main([str(package)], root=root) == 0

    # The digest is a function of the members' paths and contents alone, so it is
    # fixed here by value.
    assert capsys.readouterr() == (
        "OK: arkhai-node-operator 0.1.0 content digest "
        "8062bbdacb57d30ed34857166af726e273ab45155b240e538a3693470b262c14\n", "")


def test_a_package_storing_a_path_twice_is_refused(root: Path, tmp_path: Path, capsys) -> None:
    package = _package(tmp_path / "chart.tgz", [*FILES, FILES[1]])

    assert main([str(package)], root=root) == 1

    assert capsys.readouterr() == (
        "", "chart-content-digest: chart.tgz stores arkhai-node-operator/values.yaml more "
            "than once\n")


def test_a_missing_package_is_refused(root: Path, tmp_path: Path, capsys) -> None:
    assert main([str(tmp_path / "absent.tgz")], root=root) == 1

    assert capsys.readouterr().err == (
        f"chart-content-digest: there is no chart package at {tmp_path / 'absent.tgz'}\n")
