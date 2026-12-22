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

`make inventory` reads the build record a load leaves in its checkout's `.dist/` and
writes to a bucket through `gcloud`, so its cases run the target in a scratch
checkout holding this one's Makefile, scripts and build-inventory source, committed,
with a stand-in `gcloud` first on the path whose bucket is a directory.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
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
    # A developer who loads may have exported a load's destination.
    run_in = {key: value for key, value in os.environ.items()
              if key not in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL", "PYTHONPATH",
                             "AR_PROJECT", "AR_LOCATION", "AR_PREFIX", "INVENTORY_BUCKET",
                             "HELM_PACK_IMAGE")}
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


GCLOUD_STAND_IN = """\
import hashlib, os, sys
from pathlib import Path
bucket = Path(os.environ["BUCKET_DIR"])
arguments = sys.argv[1:]
with open(os.environ["GCLOUD_LOG"], "a", encoding="utf-8") as log:
    log.write(" ".join(arguments) + "\\n")
if arguments[:3] == ["config", "get-value", "account"]:
    print("operator@example.invalid")
elif arguments[:2] == ["storage", "cp"]:
    target = bucket / arguments[3].removeprefix("gs://")
    if target.exists():
        sys.exit("Precondition Failed")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(Path(arguments[2]).read_bytes())
elif arguments[:2] == ["storage", "cat"]:
    target = bucket / arguments[2].removeprefix("gs://")
    if not target.exists():
        sys.exit("not found")
    sys.stdout.buffer.write(target.read_bytes())
else:
    sys.exit("unexpected: " + " ".join(arguments))
"""

# What `make inventory` needs of a checkout: the Makefile and the files it reads as
# it starts, and the scripts and the wheel's source the load runs.
CHECKOUT = (".python-version", ".source-date-epoch", "build-constraints.txt", "Makefile",
            "manifests/release-components.json")


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    """A committed scratch checkout the load's scripts run in, and a stand-in gcloud
    first on the path."""
    root = tmp_path / "checkout"
    for name in CHECKOUT:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / name, root / name)
    (root / "scripts").mkdir()
    for script in (REPO_ROOT / "scripts").glob("*.py"):
        shutil.copy2(script, root / "scripts" / script.name)
    shutil.copytree(REPO_ROOT / "tools" / "build-inventory" / "src",
                    root / "tools" / "build-inventory" / "src",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (root / ".gitignore").write_text(".dist/\n__pycache__/\n", encoding="utf-8")
    for command in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "c"]):
        subprocess.run(["git", *command], cwd=root, check=True, capture_output=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gcloud = bin_dir / "gcloud"
    gcloud.write_text(f"#!{sys.executable}\n" + GCLOUD_STAND_IN, encoding="utf-8")
    gcloud.chmod(0o755)
    (tmp_path / "bucket").mkdir()
    return root


def _head(root: Path) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
                          text=True, check=True).stdout.strip()


def _pushed_record(root: Path) -> None:
    """The record a load's build and four stages leave, every artifact pushed."""
    sha = {digit: digit * 64 for digit in "1234567"}
    record = {
        "source-revision": _head(root), "uncommitted": False,
        "destination": {"project": "project", "location": "region", "prefix": "prefix",
                        "inventory-bucket": "bucket"},
        "wheelhouse": sha["7"],
        "wheels": {"arkhai-core": {"file": "arkhai_core-1.0.0-py3-none-any.whl",
                                   "sha256": sha["1"]}},
        "chart": {"name": "arkhai-node-operator", "version": "0.1.0",
                  "file": "arkhai-node-operator-0.1.0.tgz", "sha256": sha["2"]},
        "images": {"registry": "sha256:" + sha["3"]}, "development-images": {},
        "binaries": {"market": sha["4"]},
        "pushed": {"wheels": {"arkhai-core": sha["1"]}, "images": {"registry": sha["5"]},
                   "development-images": {}, "chart": sha["2"], "binaries": {"market": sha["4"]}},
    }
    (root / ".dist").mkdir(exist_ok=True)
    (root / ".dist" / "build-record.json").write_text(json.dumps(record), encoding="utf-8")


def _inventory(root: Path, *arguments: str,
               environment: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    stand_ins = root.parent
    return _make("inventory", *arguments, cwd=root, environment={
        "PATH": f"{stand_ins / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "BUCKET_DIR": str(stand_ins / "bucket"), "GCLOUD_LOG": str(stand_ins / "gcloud.log"),
        **(environment or {})})


DESTINATION = ("AR_PROJECT=project", "AR_LOCATION=region", "AR_PREFIX=prefix",
               "INVENTORY_BUCKET=bucket")


def _stored(checkout: Path) -> list[Path]:
    return sorted(path for path in (checkout.parent / "bucket").rglob("*") if path.is_file())


def test_make_inventory_keeps_the_contract(checkout: Path) -> None:
    _pushed_record(checkout)

    result = _inventory(checkout, *DESTINATION)

    _passes(result)
    (stored,) = _stored(checkout)
    digest = hashlib.sha256(stored.read_bytes()).hexdigest()
    assert result.stdout == f"OK: simple-compute-market inventory sha256:{digest}\n"
    assert stored == (checkout.parent / "bucket" / "bucket" / "inventories"
                      / "simple-compute-market" / f"sha256-{digest}.cdx.json")
    _refuses(_inventory(checkout, *DESTINATION[:3], "INVENTORY_BUCKET=elsewhere"),
             "INVENTORY_BUCKET is 'elsewhere', and the build record's is 'bucket'")


def test_make_inventory_run_under_a_parent_make_prints_one_line(checkout: Path) -> None:
    _pushed_record(checkout)

    _passes(_inventory(checkout, *DESTINATION, environment={"MAKELEVEL": "1"}))


def test_make_inventory_run_bare_refuses_naming_what_it_needs_and_changes_nothing(
        checkout: Path) -> None:
    _pushed_record(checkout)
    record = (checkout / ".dist" / "build-record.json").read_bytes()

    result = _inventory(checkout)

    _refuses(result, "AR_PROJECT is required")
    assert "AR_LOCATION is required" in result.stderr
    assert "INVENTORY_BUCKET is required" in result.stderr
    assert _stored(checkout) == []
    assert (checkout / ".dist" / "build-record.json").read_bytes() == record
    assert not (checkout.parent / "gcloud.log").exists()
