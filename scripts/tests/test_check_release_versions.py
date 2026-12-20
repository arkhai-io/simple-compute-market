"""The version check, against real git in a scratch repository whose releases
carry bills of materials at their tags, in layouts 1 and 2.

The wheelhouse is a directory of wheel files whose bytes the tests choose; the
chart package is a tarball the tests write, read by the check as it reads any
package (`test_release_bom.py` covers that reading).
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import tarfile
from pathlib import Path

import pytest

from check_release_versions import check, main
from release_bom import PATH, BomError, PackageRefused, content_digest, read_chart_package
from release_bom_fixtures import (Repository, as_document, declared_components, digest,
                                  layout_2_record, wheel)


@pytest.fixture(autouse=True)
def _isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                       "GIT_AUTHOR_NAME": "fixture", "GIT_COMMITTER_NAME": "fixture",
                       "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
                       "GIT_COMMITTER_EMAIL": "fixture@example.invalid"}.items():
        monkeypatch.setenv(key, value)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    return Repository(tmp_path / "repo")


def _wheelhouse(repo: Repository, core: tuple[str, bytes],
                buyer: tuple[str, bytes] = ("0.1.0", b"buyer-1")) -> Path:
    """`.dist` holding the two declared wheels, each project at its version."""
    dist = repo.root / ".dist"
    dist.mkdir(exist_ok=True)
    for project, dist_name, (version, data) in (("core", "arkhai_core", core),
                                                ("core/buyer", "arkhai_core_buyer", buyer)):
        name = "arkhai-core" if project == "core" else "arkhai-core-buyer"
        repo.write({f"{project}/pyproject.toml":
                    f'[project]\nname = "{name}"\nversion = "{version}"\n'})
        (dist / f"{dist_name}-{version}-py3-none-any.whl").write_bytes(data)
    return dist


def _package(repo: Repository, values: bytes = b"image: {}\n", version: str = "0.1.0",
             name: str = "chart") -> Path:
    """A package of the scratch repository's chart, written outside its tree."""
    directory = repo.root.parent / "packages"
    directory.mkdir(exist_ok=True)
    package = directory / f"{name}-{version}-{_sha(values)[:8]}.tgz"
    with tarfile.open(package, "w:gz") as tar:
        for path, data in ((f"{name}/Chart.yaml",
                            f"apiVersion: v2\nname: {name}\nversion: {version}\n".encode()),
                           (f"{name}/values.yaml", values)):
            info = tarfile.TarInfo(path)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return package


def archive_digest(package: Path) -> str:
    """The package's layout-1 content digest, over its members, with none ignored."""
    return content_digest(read_chart_package(package, ignored=lambda _paths: set()))


def _release(repo: Repository, semver: str, core: tuple[str, bytes],
             buyer: tuple[str, bytes] = ("0.1.0", b"buyer-1"),
             chart: tuple[str, str] = ("0.1.0", digest("3")), layout: str = "1") -> None:
    point = repo.head("main")
    repo.cut(semver, layout=layout, components=declared_components(
        point, core=(core[0], _sha(core[1])), buyer=(buyer[0], _sha(buyer[1])),
        chart_identity=chart, layout=layout))


def _load(repo: Repository, package: Path) -> tuple[list[str], str]:
    return check(repo.root, package=package, dist_dir=repo.root / ".dist")


def test_an_unchanged_wheel_passes(repo: Repository) -> None:
    package = _package(repo)
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"), chart=("0.1.0", archive_digest(package)))
    _wheelhouse(repo, core=("0.1.0", b"core-1"))

    problems, summary = _load(repo, package)

    assert problems == []
    assert "match every earlier record (marketplace-v1.0.0)" in summary


def test_a_changed_wheel_with_a_bumped_version_passes(repo: Repository) -> None:
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"))
    _wheelhouse(repo, core=("0.2.0", b"core-2"))

    assert _load(repo, _package(repo, version="0.2.0"))[0] == []


def test_a_changed_wheel_at_the_previous_releases_version_fails(repo: Repository) -> None:
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"))
    _wheelhouse(repo, core=("0.1.0", b"core-2"))

    problems, _ = _load(repo, _package(repo, version="0.2.0"))

    assert len(problems) == 1
    assert problems[0].startswith(f"wheel/arkhai-core 0.1.0: its SHA-256 is {_sha(b'core-2')}, "
                                  f"but marketplace-v1.0.0 recorded that version as "
                                  f"{_sha(b'core-1')}")


def test_a_changed_wheel_at_a_version_two_releases_old_fails_and_names_that_release(
        repo: Repository) -> None:
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"))
    _release(repo, "1.1.0", core=("0.2.0", b"core-2"))
    _wheelhouse(repo, core=("0.1.0", b"core-3"))

    problems, _ = _load(repo, _package(repo, version="0.2.0"))

    assert len(problems) == 1
    assert "wheel/arkhai-core 0.1.0" in problems[0]
    assert "marketplace-v1.0.0 recorded that version" in problems[0]


def test_a_changed_chart_digest_at_an_unchanged_chart_version_fails(repo: Repository) -> None:
    recorded = _package(repo)
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"),
             chart=("0.1.0", archive_digest(recorded)))
    _wheelhouse(repo, core=("0.1.0", b"core-1"))
    changed = _package(repo, values=b"image: {tag: other}\n")

    problems, _ = _load(repo, changed)

    assert len(problems) == 1
    assert problems[0].startswith(f"chart/chart 0.1.0: its content digest is "
                                  f"{archive_digest(changed)}, but marketplace-v1.0.0 "
                                  "recorded that version")


def test_a_changed_chart_at_a_layout_2_records_version_fails(repo: Repository) -> None:
    recorded = _package(repo)
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"),
             chart=("0.1.0", _sha(recorded.read_bytes())), layout="2")
    _wheelhouse(repo, core=("0.1.0", b"core-1"))
    changed = _package(repo, values=b"image: {tag: other}\n")

    problems, _ = _load(repo, changed)

    assert len(problems) == 1
    assert problems[0].startswith(f"chart/chart 0.1.0: its package SHA-256 is "
                                  f"{_sha(changed.read_bytes())}, but marketplace-v1.0.0 "
                                  f"recorded that version as {_sha(recorded.read_bytes())}")


def test_a_package_matching_a_layout_2_records_sha256_passes(repo: Repository) -> None:
    package = _package(repo)
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"),
             chart=("0.1.0", _sha(package.read_bytes())), layout="2")
    _wheelhouse(repo, core=("0.1.0", b"core-1"))

    problems, summary = _load(repo, package)

    assert problems == []
    assert summary == ("3 versioned components of the wheelhouse and "
                       f"{package.name} match every earlier record (marketplace-v1.0.0)")


def test_a_package_is_held_to_each_record_in_that_records_layout(repo: Repository) -> None:
    package = _package(repo)
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"), chart=("0.1.0", archive_digest(package)))
    repo.write({"README": "a later change\n"})
    repo.commit("a later change")
    _release(repo, "1.1.0", core=("0.1.0", b"core-1"),
             chart=("0.1.0", _sha(package.read_bytes())), layout="2")
    _wheelhouse(repo, core=("0.1.0", b"core-1"))

    problems, summary = _load(repo, package)

    assert problems == []
    assert summary.endswith("(marketplace-v1.0.0, marketplace-v1.1.0)")


@pytest.mark.parametrize("layout", ["1", "2"])
def test_each_wheel_scenario_holds_over_either_layout(repo: Repository, layout: str) -> None:
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"), layout=layout)
    repo.write({"README": "a later change\n"})
    repo.commit("a later change")
    _release(repo, "1.1.0", core=("0.2.0", b"core-2"), layout=layout)
    package = _package(repo, version="0.2.0")

    _wheelhouse(repo, core=("0.2.0", b"core-2"))
    assert _load(repo, package)[0] == []
    _wheelhouse(repo, core=("0.3.0", b"core-3"))
    assert _load(repo, package)[0] == []
    _wheelhouse(repo, core=("0.2.0", b"core-3"))
    assert [problem.split(":")[0] for problem in _load(repo, package)[0]] == [
        "wheel/arkhai-core 0.2.0"]
    _wheelhouse(repo, core=("0.1.0", b"core-3"))
    (problem,) = _load(repo, package)[0]
    assert "marketplace-v1.0.0 recorded that version" in problem


def test_a_package_of_another_chart_is_refused(repo: Repository) -> None:
    _wheelhouse(repo, core=("0.1.0", b"core-1"))

    with pytest.raises(BomError, match="is a package of the chart other, not of the declared "
                                       "chart chart"):
        _load(repo, _package(repo, name="other"))


def test_a_package_storing_a_file_git_ignores_is_refused(repo: Repository) -> None:
    repo.write({".gitignore": "helm/Chart.lock\n"})
    repo.commit("ignore the lock")
    _wheelhouse(repo, core=("0.1.0", b"core-1"))
    package = _package(repo)
    with tarfile.open(package, "w:gz") as tar:
        for path in ("chart/Chart.yaml", "chart/Chart.lock"):
            data = b"apiVersion: v2\nname: chart\nversion: 0.1.0\n"
            info = tarfile.TarInfo(path)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))

    with pytest.raises(PackageRefused, match="stores 1 file\\(s\\) the chart's repository "
                                             "ignores; keep them out of the package: "
                                             "Chart.lock$"):
        _load(repo, package)


def test_a_missing_package_is_refused(repo: Repository) -> None:
    _wheelhouse(repo, core=("0.1.0", b"core-1"))

    with pytest.raises(BomError, match="there is no chart package at .*absent.tgz"):
        _load(repo, repo.root / "absent.tgz")


def test_at_the_cut_the_tags_own_record_is_the_subject_and_never_compared_with_itself(
        repo: Repository) -> None:
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"))

    problems, summary = check(repo.root, tag="marketplace-v1.0.0",
                              dist_dir=repo.root / "absent")

    assert problems == []
    assert summary == ("no earlier marketplace release carries a bill of materials, so there "
                       "is nothing to compare marketplace-v1.0.0's record with")


@pytest.mark.parametrize("earlier", ["1", "2"])
def test_at_the_cut_a_layout_2_tag_is_compared_without_building(repo: Repository,
                                                                earlier: str) -> None:
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"), chart=("0.1.0", digest("3")),
             layout=earlier)
    repo.write({"README": "a later change\n"})
    repo.commit("a later change")
    _release(repo, "1.1.0", core=("0.1.0", b"core-1"), chart=("0.2.0", digest("4")), layout="2")

    problems, summary = check(repo.root, tag="marketplace-v1.1.0",
                              dist_dir=repo.root / "absent")

    assert problems == []
    assert summary == ("3 versioned components of marketplace-v1.1.0's record match every "
                       "earlier record (marketplace-v1.0.0)")


@pytest.mark.parametrize("subject, earlier", [("2", "1"), ("1", "2")])
def test_a_chart_version_spanning_both_layouts_is_refused(repo: Repository, subject: str,
                                                          earlier: str) -> None:
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"), chart=("0.1.0", digest("3")),
             layout=earlier)
    repo.write({"README": "a later change\n"})
    repo.commit("a later change")
    _release(repo, "1.1.0", core=("0.1.0", b"core-1"), chart=("0.1.0", digest("3")),
             layout=subject)

    problems, _ = check(repo.root, tag="marketplace-v1.1.0")

    kind = "content digest" if earlier == "1" else "package SHA-256"
    assert problems == [
        f"chart/chart 0.1.0: marketplace-v1.0.0 records that version in layout {earlier}, "
        f"by its {kind}, which cannot be computed offline from a record in the other "
        "layout; bump the chart's version"]


def test_a_bare_check_and_one_naming_both_subjects_are_refused(repo: Repository,
                                                              capsys) -> None:
    assert main([], root=repo.root) == 1
    assert capsys.readouterr() == ("", "check-release-versions: name the subject: "
                                       "PACKAGE=<the chart package>, with the wheelhouse in "
                                       ".dist, or TAG=marketplace-v<semver>\n")
    assert main(["--tag", "marketplace-v1.0.0", "--package", "chart.tgz"],
                root=repo.root) == 1
    assert "name one subject" in capsys.readouterr().err


def test_at_the_cut_a_record_reusing_an_earlier_version_with_other_bytes_fails(
        repo: Repository) -> None:
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"))
    repo.write({"README": "a later change\n"})
    repo.commit("a later change")
    _release(repo, "1.1.0", core=("0.1.0", b"core-2"))

    problems, summary = check(repo.root, tag="refs/tags/marketplace-v1.1.0")

    assert len(problems) == 1
    assert "marketplace-v1.0.0 recorded that version" in problems[0]
    assert summary.endswith("every earlier record (marketplace-v1.0.0)")


def test_the_command_reports_a_pass_and_a_refusal(repo: Repository, capsys) -> None:
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"))
    repo.write({"README": "a later change\n"})
    repo.commit("a later change")
    _release(repo, "1.1.0", core=("0.2.0", b"core-2"))

    assert main(["--tag", "marketplace-v1.1.0"], root=repo.root) == 0
    assert capsys.readouterr().out == ("OK: 3 versioned components of marketplace-v1.1.0's "
                                       "record match every earlier record "
                                       "(marketplace-v1.0.0).\n")
    repo.write({"README": "another change\n"})
    repo.commit("another change")
    _release(repo, "1.2.0", core=("0.1.0", b"core-3"))

    assert main(["--tag", "marketplace-v1.2.0"], root=repo.root) == 1
    assert capsys.readouterr().err.startswith("check-release-versions:\n  wheel/arkhai-core 0.1.0")


def test_one_earlier_record_matches_and_another_conflicts(repo: Repository, capsys) -> None:
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"))
    repo.write({"README": "a later change\n"})
    repo.commit("a later change")
    _release(repo, "1.1.0", core=("0.2.0", b"core-2"))
    _wheelhouse(repo, core=("0.2.0", b"core-3"))
    package = _package(repo, version="0.2.0")

    assert main(["--package", str(package)], root=repo.root) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert err == (
        "check-release-versions:\n"
        f"  wheel/arkhai-core 0.2.0: its SHA-256 is {_sha(b'core-3')}, but marketplace-v1.1.0 "
        f"recorded that version as {_sha(b'core-2')}; bump its version\n"
        f"check-release-versions: compared the wheelhouse and {package.name} with every "
        "earlier record (marketplace-v1.0.0, marketplace-v1.1.0).\n")


def test_a_distribution_respelled_is_still_the_project_an_earlier_record_named(
        repo: Repository) -> None:
    point = repo.head("main")
    components = declared_components(point, buyer=("0.1.0", _sha(b"buyer-1")))
    components[0] = wheel("arkhai_core", "0.1.0", _sha(b"core-1"))
    repo.cut("1.0.0", components=components)
    _wheelhouse(repo, core=("0.1.0", b"core-2"))

    problems, _ = _load(repo, _package(repo, version="0.2.0"))

    assert len(problems) == 1
    assert problems[0].startswith("wheel/arkhai-core 0.1.0:")
    assert "marketplace-v1.0.0 recorded that version" in problems[0]


def test_a_tag_carrying_no_record_cannot_be_checked(repo: Repository) -> None:
    repo.git("tag", "-a", "marketplace-v1.0.0", "-m", "no record")

    with pytest.raises(BomError, match=f"marketplace-v1.0.0 carries no {PATH}"):
        check(repo.root, tag="marketplace-v1.0.0")


def test_a_tag_a_branch_of_its_name_shadows_is_still_read(repo: Repository) -> None:
    _release(repo, "1.0.0", core=("0.1.0", b"core-1"))
    repo.git("branch", "marketplace-v1.0.0", "main")
    _wheelhouse(repo, core=("0.1.0", b"core-2"))

    problems, _ = _load(repo, _package(repo, version="0.2.0"))

    assert len(problems) == 1
    assert "marketplace-v1.0.0 recorded that version" in problems[0]


def test_no_earlier_record_passes_and_says_so(repo: Repository) -> None:
    _wheelhouse(repo, core=("0.1.0", b"core-1"))

    problems, summary = _load(repo, _package(repo))

    assert problems == []
    assert summary.startswith("no earlier marketplace release carries a bill of materials")


def test_a_tag_without_a_record_is_not_an_earlier_record(repo: Repository) -> None:
    repo.git("tag", "-a", "marketplace-v0.3.0", "-m", "released before records existed")
    _wheelhouse(repo, core=("0.1.0", b"core-1"))

    assert _load(repo, _package(repo))[1].startswith("no earlier marketplace release carries")


def test_an_earlier_record_in_an_unknown_layout_is_refused_not_skipped(
        repo: Repository) -> None:
    repo.cut("1.0.0", bom=b'{"metadata": {"component": {"properties": '
                          b'[{"name": "arkhai:bom-layout", "value": "3"}]}}}\n')
    _wheelhouse(repo, core=("0.1.0", b"core-1"))

    with pytest.raises(BomError, match=f"marketplace-v1.0.0:{PATH}: arkhai:bom-layout is \"3\""):
        _load(repo, _package(repo))


def test_an_earlier_record_the_wheels_reader_refuses_names_its_artifacts(
        repo: Repository, capsys) -> None:
    point = repo.head("main")
    record = as_document(layout_2_record("1.0.0", point, declared_components(
        point, core=("0.1.0", _sha(b"core-1")), layout="2")))
    for component in record["components"]:
        if component["bom-ref"] == "image/registry":
            component["purl"] += "-dirty"
    repo.cut("1.0.0", bom=json.dumps(record).encode())
    _wheelhouse(repo, core=("0.1.0", b"core-1"))

    assert main(["--package", str(_package(repo))], root=repo.root) == 1

    out, err = capsys.readouterr()
    assert out == ""
    first, *refusals = err.splitlines()
    assert first == f"check-release-versions: marketplace-v1.0.0:{PATH}:"
    assert [line.split(":", 1)[0] for line in refusals] == ["  image/registry"]
    assert refusals[0].endswith("(dirty-name)")


def test_a_declared_wheel_missing_from_the_wheelhouse_is_refused(repo: Repository) -> None:
    _wheelhouse(repo, core=("0.1.0", b"core-1"))
    (repo.root / ".dist" / "arkhai_core_buyer-0.1.0-py3-none-any.whl").unlink()

    with pytest.raises(BomError, match=r"no wheel for 1 declared distribution.*make dist.*"
                                       r"arkhai_core_buyer-0\.1\.0"):
        _load(repo, _package(repo))
