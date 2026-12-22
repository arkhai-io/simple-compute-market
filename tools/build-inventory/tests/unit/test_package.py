"""A chart package judged by its own members, over packages the tests write, with
what the repository ignores given through the `ignored` seam."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path

import pytest

from build_inventory import PackageRefused, read_chart_package
from tests.fixtures.packages import CHART_FILES, archive, nothing_ignored


def test_a_package_is_read_from_its_own_file(tmp_path: Path) -> None:
    package = archive(tmp_path / "chart-0.1.0.tgz", CHART_FILES)

    read = read_chart_package(package, ignored=nothing_ignored)

    assert (read.name, read.version) == ("chart", "0.1.0")
    assert read.sha256 == hashlib.sha256(package.read_bytes()).hexdigest()
    assert dict(read.members) == dict(CHART_FILES)


# A package of `CHART_FILES`, its bytes fixed here: a package written at run time
# carries the time and the zlib build it was compressed with.
FIXED_PACKAGE = base64.b64decode(
    "H4sICAMUJ2sC/2MudGd6AO3UvQrCMBiF4cy9ilxBTWJroav34P5RihbaKv0DEe/dWHCwCE6tqO8z"
    "5AtZMpycZAdpupWalfE2UTRObzpf7BMTrZWO1QL6tpPGX6n+Uzbmv72v4Vmq8iP5x+45f2uSxCht"
    "yH92cip2edMWxzrVgwtqqfJUj48iGB7nJrShCRR+tv+DlH3ezvUBvO2/nfbfOufo/xKKSva+8Zcr"
    "/QYAAAAAAAAAAAAA4GvdAEOTgeYAKAAA")


def test_the_members_and_the_sha256_of_a_fixed_package_by_value(tmp_path: Path) -> None:
    package = tmp_path / "chart-0.1.0.tgz"
    package.write_bytes(FIXED_PACKAGE)

    read = read_chart_package(package, ignored=nothing_ignored)

    assert dict(read.members) == {
        "chart/Chart.yaml": b"apiVersion: v2\nname: chart\nversion: 0.1.0\n",
        "chart/values.yaml": b"image: {}\n"}
    assert read.sha256 == "4242b540ff34e4b6d5fb9bb8f1e490789f9be7528125edc525517f377b6eb21b"


def test_packages_differing_in_order_and_metadata_hold_the_same_members(tmp_path: Path) -> None:
    first = archive(tmp_path / "first.tgz", CHART_FILES)
    second = archive(tmp_path / "second.tgz", list(reversed(CHART_FILES)), mtime=1_700_000_000,
                     uid=1000, mode=0o600)

    one = read_chart_package(first, ignored=nothing_ignored)
    other = read_chart_package(second, ignored=nothing_ignored)

    assert dict(one.members) == dict(other.members)
    assert one.sha256 != other.sha256


def test_a_member_path_the_answer_names_is_refused_and_named(tmp_path: Path) -> None:
    package = archive(tmp_path / "chart-0.1.0.tgz",
                      [*CHART_FILES, ("chart/charts/sub-0.1.0.tgz", b"sub"),
                       ("chart/tests/__pycache__/test_render.pyc", b"\x00")])
    asked: list[list[str]] = []

    def ignored(paths: list[str]) -> set[str]:
        asked.append(paths)
        return {"charts/sub-0.1.0.tgz", "tests/__pycache__/test_render.pyc", "not/stored"}

    with pytest.raises(PackageRefused, match=r"stores 2 file\(s\) the chart's repository "
                                             r"ignores; keep them out of the package: "
                                             r"charts/sub-0\.1\.0\.tgz, "
                                             r"tests/__pycache__/test_render\.pyc$"):
        read_chart_package(package, ignored=ignored)
    # The answer is asked about the member paths, relative to the chart's directory.
    assert asked == [["Chart.yaml", "charts/sub-0.1.0.tgz", "tests/__pycache__/test_render.pyc",
                      "values.yaml"]]


def test_a_package_storing_a_path_twice_is_refused(tmp_path: Path) -> None:
    package = archive(tmp_path / "chart-0.1.0.tgz", [*CHART_FILES, CHART_FILES[1]])

    with pytest.raises(PackageRefused, match="stores chart/values.yaml more than once"):
        read_chart_package(package, ignored=nothing_ignored)


def test_a_package_with_two_top_directories_or_a_file_at_its_root_is_refused(
        tmp_path: Path) -> None:
    spread = archive(tmp_path / "spread.tgz", [*CHART_FILES, ("other/values.yaml", b"")])
    rooted = archive(tmp_path / "rooted.tgz", [*CHART_FILES, ("values.yaml", b"")])

    with pytest.raises(PackageRefused, match="outside one chart directory: chart, other$"):
        read_chart_package(spread, ignored=nothing_ignored)
    with pytest.raises(PackageRefused, match="outside one chart directory: values.yaml$"):
        read_chart_package(rooted, ignored=nothing_ignored)


@pytest.mark.parametrize("chart_yaml", [None, b"apiVersion: v2\nversion: 0.1.0\n",
                                        b"apiVersion: v2\nname: chart\n",
                                        b"dependencies:\n  - name: sub\n    version: 0.1.0\n"])
def test_a_package_stating_no_name_or_no_version_is_refused(tmp_path: Path,
                                                           chart_yaml: bytes | None) -> None:
    files = CHART_FILES[1:] + ([("chart/Chart.yaml", chart_yaml)] if chart_yaml else [])
    package = archive(tmp_path / "chart.tgz", files)

    with pytest.raises(PackageRefused, match="chart/Chart.yaml states no name or no version"):
        read_chart_package(package, ignored=nothing_ignored)


@pytest.mark.parametrize("content", [b"not a package", b""])
def test_a_file_that_is_no_gzipped_tar_is_refused(tmp_path: Path, content: bytes) -> None:
    (tmp_path / "chart.tgz").write_bytes(content)

    with pytest.raises(PackageRefused, match="cannot read .*chart.tgz as a gzipped tar archive"):
        read_chart_package(tmp_path / "chart.tgz", ignored=nothing_ignored)


def test_a_truncated_package_is_refused(tmp_path: Path) -> None:
    whole = archive(tmp_path / "whole.tgz", [*CHART_FILES, ("chart/big", bytes(range(256)) * 512)])
    truncated = tmp_path / "chart.tgz"
    truncated.write_bytes(whole.read_bytes()[: len(whole.read_bytes()) // 2])

    with pytest.raises(PackageRefused, match="cannot read .*chart.tgz as a gzipped tar archive"):
        read_chart_package(truncated, ignored=nothing_ignored)


def test_a_missing_package_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PackageRefused, match="cannot read .*absent.tgz"):
        read_chart_package(tmp_path / "absent.tgz", ignored=nothing_ignored)
