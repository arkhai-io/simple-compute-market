"""The release checks' exit contract, through the `make` targets a consumer runs.

Each command exits 0 with exactly one `OK:` line on stdout, or non-zero with
nothing on stdout and every refusal on stderr; run bare, it refuses, naming what
it needs, and changes nothing. GNU make exits 2 whenever a recipe fails, so the
contract promises no status beyond zero and non-zero.

The commands that read releases read the checkout's git, which here is a scratch
repository the environment names to git (`GIT_DIR`, `GIT_WORK_TREE`), git's own
interface for choosing a repository, so the targets run unchanged from this
checkout's Makefile over releases the tests cut. `chart-content-digest` reads this
checkout's chart directory, as a consumer's run does. Each command runs with
`PYTHONPATH` unset, so the scripts reach the build-inventory wheel only through its
source in this checkout, as a consumer's plain `python3` does; one case sets it, to
another `build_inventory`, and the checkout's source still comes first.
"""

from __future__ import annotations

import io
import os
import subprocess
import tarfile
from pathlib import Path

import pytest

from release_bom_fixtures import (
    Repository,
    as_document,
    declared_components,
    digest,
    inventory,
    layout_2_record,
    serialize,
)
from release_components import REPO_ROOT

GIT_IDENTITY = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_AUTHOR_NAME": "fixture", "GIT_COMMITTER_NAME": "fixture",
                "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
                "GIT_COMMITTER_EMAIL": "fixture@example.invalid"}


@pytest.fixture(autouse=True)
def _isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in GIT_IDENTITY.items():
        monkeypatch.setenv(key, value)


def _make(*arguments: str, repository: Path | None = None, cwd: Path = REPO_ROOT,
          environment: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """`make <arguments>` as a consumer runs it, at the top level in this checkout
    unless `cwd` or `environment` says otherwise, its git reading `repository` where
    one is given."""
    run_in = {key: value for key, value in os.environ.items()
              if key not in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL", "PYTHONPATH")}
    run_in.update(environment or {})
    if repository is not None:
        run_in.update(GIT_DIR=str(repository / ".git"), GIT_WORK_TREE=str(repository))
    return subprocess.run(["make", *arguments], cwd=cwd, capture_output=True, text=True,
                          env=run_in)


def _tree_state() -> tuple[str, str]:
    """This checkout's status and diff, which a bare run must leave as they were."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True,
                              check=True).stdout
    return git("status", "--porcelain", "--untracked-files=all"), git("diff", "HEAD")


def _passes(result: subprocess.CompletedProcess) -> None:
    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 1 and result.stdout.startswith("OK: "), (
        result.stdout)


def _refuses(result: subprocess.CompletedProcess, refusal: str) -> None:
    assert result.returncode != 0
    assert result.stdout == ""
    assert refusal in result.stderr


@pytest.fixture
def releases(tmp_path: Path) -> Repository:
    """A scratch repository with one well-formed release, marketplace-v1.0.0."""
    repo = Repository(tmp_path / "repo")
    repo.cut("1.0.0")
    return repo


def _later(repo: Repository) -> str:
    repo.write({"README": f"a change after {repo.head('main')[:9]}\n"})
    return repo.commit("a later change")


def _cut_an_inventory(repo: Repository) -> None:
    """marketplace-v2.0.0, whose record is an inventory."""
    point = _later(repo)
    repo.cut("2.0.0", bom=inventory(point, declared_components(
        point, chart_identity=("0.2.0", digest("3")), layout="2")))


def _committed_record_naming_a_dirty_image(point: str) -> bytes:
    record = as_document(layout_2_record("2.0.0", point, declared_components(
        point, chart_identity=("0.2.0", digest("3")), layout="2")))
    for component in record["components"]:
        if component["bom-ref"] == "image/registry":
            component["purl"] += "-dirty"
    return serialize(record)


def _package(path: Path, files: list[tuple[str, bytes]]) -> Path:
    with tarfile.open(path, "w:gz") as tar:
        for name, data in files:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


CHART = [("arkhai-node-operator/Chart.yaml",
          b"apiVersion: v2\nname: arkhai-node-operator\nversion: 0.1.0\n")]


def test_check_release_record_keeps_the_contract(releases: Repository) -> None:
    _passes(_make("check-release-record", "TAG=marketplace-v1.0.0", repository=releases.root))
    _cut_an_inventory(releases)
    _refuses(_make("check-release-record", "TAG=marketplace-v2.0.0", repository=releases.root),
             "it is an inventory, not a record")


def test_check_release_versions_keeps_the_contract(releases: Repository) -> None:
    _passes(_make("check-release-versions", "TAG=marketplace-v1.0.0", repository=releases.root))
    point = _later(releases)
    releases.cut("3.0.0", components=declared_components(point, core=("0.1.0", digest("9"))))
    _refuses(_make("check-release-versions", "TAG=marketplace-v3.0.0",
                   repository=releases.root),
             "wheel/arkhai-core 0.1.0: its SHA-256 is")


def test_check_release_bom_keeps_the_contract(releases: Repository, tmp_path: Path) -> None:
    _cut_an_inventory(releases)
    record, offered = tmp_path / "record.cdx.json", tmp_path / "inventory.cdx.json"
    for path, tag in ((record, "marketplace-v1.0.0"), (offered, "marketplace-v2.0.0")):
        path.write_bytes(subprocess.run(
            ["git", "show", f"{tag}:manifests/release-bom.cdx.json"], cwd=releases.root,
            capture_output=True, check=True).stdout)

    _passes(_make("check-release-bom", f"BOM={record}", repository=releases.root))
    _refuses(_make("check-release-bom", f"BOM={offered}", repository=releases.root),
             "it is an inventory, not a record")


def test_a_committed_record_naming_a_dirty_image_is_refused_naming_it(
        releases: Repository) -> None:
    point = _later(releases)
    releases.cut("2.0.0", bom=_committed_record_naming_a_dirty_image(point))

    result = _make("check-release-record", "TAG=marketplace-v2.0.0", repository=releases.root)

    _refuses(result, "    image/registry: ")
    assert "(dirty-name)" in result.stderr


def test_chart_content_digest_keeps_the_contract(tmp_path: Path) -> None:
    package = _package(tmp_path / "chart.tgz", CHART)
    twice = _package(tmp_path / "twice.tgz", CHART + CHART)

    _passes(_make("chart-content-digest", f"PACKAGE={package}"))
    _refuses(_make("chart-content-digest", f"PACKAGE={twice}"),
             "stores arkhai-node-operator/Chart.yaml more than once")


def test_a_check_reads_layout_2_through_the_checkouts_source(releases: Repository,
                                                             tmp_path: Path) -> None:
    # Another build_inventory on PYTHONPATH, one that fails to import, is never the
    # one a check reads: the checkout's source precedes it.
    shadow = tmp_path / "shadow" / "build_inventory"
    shadow.mkdir(parents=True)
    (shadow / "__init__.py").write_text("raise ImportError('not the checkout source')\n",
                                        encoding="utf-8")
    point = _later(releases)
    releases.cut("2.0.0", bom=layout_2_record("2.0.0", point, declared_components(
        point, chart_identity=("0.2.0", digest("3")), layout="2")))

    _passes(_make("check-release-record", "TAG=marketplace-v2.0.0", repository=releases.root,
                  environment={"PYTHONPATH": str(shadow.parent)}))


def test_a_check_run_from_elsewhere_or_under_a_parent_make_prints_one_line(
        releases: Repository, tmp_path: Path) -> None:
    _passes(_make("-C", str(REPO_ROOT), "check-release-record", "TAG=marketplace-v1.0.0",
                  repository=releases.root, cwd=tmp_path))
    _passes(_make("check-release-record", "TAG=marketplace-v1.0.0", repository=releases.root,
                  environment={"MAKELEVEL": "1"}))


@pytest.mark.parametrize("target, needs", [
    ("check-release-bom", "BOM="),
    ("check-release-versions", "PACKAGE="),
    ("check-release-versions", "TAG="),
    ("check-release-record", "TAG="),
    ("chart-content-digest", "PACKAGE="),
])
def test_a_check_run_bare_refuses_naming_what_it_needs_and_changes_nothing(
        target: str, needs: str) -> None:
    before = _tree_state()

    result = _make(target)

    _refuses(result, f"{target}: name the")
    assert needs in result.stderr
    assert _tree_state() == before
