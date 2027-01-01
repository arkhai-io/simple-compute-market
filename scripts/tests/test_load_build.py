"""A load's build, `scripts/load.py build`: what it builds, refuses and records.

Every process the build runs goes through its `run` seam, answered by
`load_fixtures.Processes` over a synthetic tree, except where a test says it runs
Git itself: the tree's dirty state is Git's to judge, so those cases run the real
`git` over a repository the test makes.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path

import pytest

from load import BUILDS, RECORD, main, snapshot, tree_state
from load_fixtures import (
    CHART_NAME,
    CHART_VERSION,
    DESTINATION,
    IMAGE,
    MAKE,
    REPORT,
    REV9,
    SOURCE,
    STALE,
    TREE,
    WHEELS,
    Processes,
    make_tree,
    no_ignored,
    sha256,
)
from release_components import REPO_ROOT
from wheelhouse_digest import LABEL, wheelhouse_digest

DIRTY = f"{REV9}-dirty"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_tree(tmp_path / "tree")


def _build(root: Path, processes: Processes, *arguments: str) -> int:
    return main([*DESTINATION, "build", "--pack-image", IMAGE, *arguments], run=processes,
                root=root, ignored=no_ignored)


def _record(root: Path) -> dict:
    return json.loads((root / RECORD).read_text(encoding="utf-8"))


def _git(directory: Path, *arguments: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-c", "protocol.file.allow=always", *arguments], cwd=directory,
                          capture_output=True, text=True, check=True).stdout


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A committed repository with one tracked file and an ignore rule."""
    repository = tmp_path / "repository"
    repository.mkdir()
    _git(repository, "init", "-q")
    (repository / "tracked.txt").write_text("one\n", encoding="utf-8")
    (repository / ".gitignore").write_text("ignored/\n", encoding="utf-8")
    _git(repository, "add", ".")
    _git(repository, "commit", "-q", "-m", "first")
    return repository


def _staged(repository: Path) -> None:
    (repository / "tracked.txt").write_text("two\n", encoding="utf-8")
    _git(repository, "add", "tracked.txt")


def _unstaged(repository: Path) -> None:
    (repository / "tracked.txt").write_text("two\n", encoding="utf-8")


def _untracked(repository: Path) -> None:
    (repository / "new").mkdir()
    (repository / "new" / "file.txt").write_text("new\n", encoding="utf-8")


def _submodule_moved(repository: Path) -> None:
    other = repository.parent / "other"
    other.mkdir()
    _git(other, "init", "-q")
    (other / "a.txt").write_text("a\n", encoding="utf-8")
    _git(other, "add", ".")
    _git(other, "commit", "-q", "-m", "a")
    _git(repository, "submodule", "add", "-q", str(other), "module")
    _git(repository, "commit", "-q", "-m", "submodule")
    (repository / "module" / "a.txt").write_text("b\n", encoding="utf-8")
    _git(repository / "module", "commit", "-q", "-am", "b")


@pytest.mark.parametrize("change", [_staged, _unstaged, _untracked, _submodule_moved],
                         ids=lambda change: change.__name__.strip("_"))
def test_an_untracked_file_or_any_change_git_reports_makes_the_tree_uncommitted(
        repository: Path, change) -> None:
    """External-process integration with Git: the tree's state is read through the
    real `git`, for each kind of change the dirty rule counts."""
    change(repository)

    names = tree_state(repository, subprocess.run)

    head = _git(repository, "rev-parse", "HEAD").strip()
    assert (names.source_revision, names.uncommitted) == (head, True)


def test_a_tree_holding_only_what_git_ignores_is_committed(repository: Path) -> None:
    (repository / "ignored").mkdir()
    (repository / "ignored" / "state.json").write_text("{}\n", encoding="utf-8")

    assert tree_state(repository, subprocess.run).uncommitted is False


def test_the_repositorys_ignore_rules_keep_a_builds_copies_out_of_the_tree(
        tmp_path: Path) -> None:
    """External-process integration with Git: under the repository's own root
    `.gitignore`, the files a build copies into a fresh checkout's `.dist/` leave the
    tree committed, so a load of a clone never built before reads its own build."""
    repository = tmp_path / "repository"
    repository.mkdir()
    _git(repository, "init", "-q")
    (repository / ".gitignore").write_bytes((REPO_ROOT / ".gitignore").read_bytes())
    _git(repository, "add", ".")
    _git(repository, "commit", "-q", "-m", "first")
    (repository / ".dist" / "bin").mkdir(parents=True)
    (repository / RECORD).write_text("{}\n", encoding="utf-8")
    (repository / ".dist" / "bin" / "market").write_text("binary\n", encoding="utf-8")

    assert tree_state(repository, subprocess.run).uncommitted is False


def _files(directory: Path) -> set[str]:
    return {path.relative_to(directory).as_posix() for path in directory.rglob("*")
            if path.is_file()}


def _index(directory: Path) -> Path:
    return directory / _git(directory, "rev-parse", "--git-path", "index").strip()


def _snapshot(directory: Path, scratch: Path) -> tuple[Path, str]:
    scratch.mkdir()
    return snapshot(directory, subprocess.run, scratch)


def test_a_snapshot_holds_what_git_would_stage_and_no_file_it_ignores(
        repository: Path, tmp_path: Path) -> None:
    """External-process integration with Git: the snapshot is extracted through the
    real `git` and `tar`. A file ignored by `.gitignore` or by `.git/info/exclude`
    stays out though the image ignore file beside it admits both; a tracked edit, a
    file Git neither tracks nor ignores, and a deletion are the working tree's."""
    (repository / "gone.txt").write_text("gone\n", encoding="utf-8")
    _git(repository, "add", "gone.txt")
    _git(repository, "commit", "-q", "-m", "second")
    (repository / ".git" / "info").mkdir(exist_ok=True)
    with (repository / ".git" / "info" / "exclude").open("a", encoding="utf-8") as exclude:
        exclude.write("excluded.txt\n")
    (repository / "ignored").mkdir()
    (repository / "ignored" / "state.json").write_text("{}\n", encoding="utf-8")
    (repository / "excluded.txt").write_text("local\n", encoding="utf-8")
    (repository / ".dockerignore").write_text("!ignored/\n!excluded.txt\n", encoding="utf-8")
    _unstaged(repository)
    _untracked(repository)
    (repository / "gone.txt").unlink()
    # `git status` refreshes the index it reads, so it runs before the index is read.
    status = _git(repository, "status", "--porcelain", "--untracked-files=all")
    index = _index(repository).read_bytes()

    tree_dir, tree = _snapshot(repository, tmp_path / "scratch")

    assert _files(tree_dir) == {".gitignore", ".dockerignore", "tracked.txt", "new/file.txt"}
    assert (tree_dir / "tracked.txt").read_text(encoding="utf-8") == "two\n"
    assert tree != _git(repository, "rev-parse", "HEAD^{tree}").strip()
    assert _index(repository).read_bytes() == index, "the snapshot wrote the real index"
    assert _git(repository, "status", "--porcelain", "--untracked-files=all") == status


def test_a_committed_trees_snapshot_is_heads_tree(repository: Path) -> None:
    """External-process integration with Git: with nothing but an ignored file beside
    HEAD, the dirty rule calls the tree committed and the snapshot is HEAD's tree,
    though the snapshot is made in a directory of the tree Git does not ignore."""
    (repository / "ignored").mkdir()
    (repository / "ignored" / "state.json").write_text("{}\n", encoding="utf-8")
    (repository / ".dist").mkdir()
    assert tree_state(repository, subprocess.run).uncommitted is False
    index = _index(repository).read_bytes()

    tree_dir, tree = _snapshot(repository, repository / ".dist" / "snapshot")

    assert _index(repository).read_bytes() == index
    assert tree == _git(repository, "rev-parse", "HEAD^{tree}").strip()
    assert _files(tree_dir) == {".gitignore", "tracked.txt"}


def test_a_linked_worktrees_snapshot_is_its_own_and_writes_neither_index(
        repository: Path, tmp_path: Path) -> None:
    """External-process integration with Git: a linked worktree has an index of its
    own, which the snapshot stages from and leaves as it was, as it does the main
    checkout's."""
    worktree = tmp_path / "worktree"
    _git(repository, "worktree", "add", "-q", "-b", "other", str(worktree))
    (worktree / "tracked.txt").write_text("three\n", encoding="utf-8")
    (worktree / "added.txt").write_text("added\n", encoding="utf-8")
    _git(worktree, "status", "--porcelain")
    indexes = {path: path.read_bytes() for path in (_index(repository), _index(worktree))}
    assert len(indexes) == 2

    tree_dir, _ = _snapshot(worktree, tmp_path / "scratch")

    assert _files(tree_dir) == {".gitignore", "tracked.txt", "added.txt"}
    assert (tree_dir / "tracked.txt").read_text(encoding="utf-8") == "three\n"
    assert {path: path.read_bytes() for path in indexes} == indexes


def _expected_record(root: Path, processes: Processes, uncommitted: bool) -> dict:
    revision = DIRTY if uncommitted else REV9
    version = f"{CHART_VERSION}-dirty.g{REV9}" if uncommitted else CHART_VERSION
    package = root / ".dist" / f"{CHART_NAME}-{version}.tgz"

    def image_id(local: str) -> str:
        return processes.images[f"arkhai:{local}-{revision}"]["Id"]

    return {
        "source-revision": SOURCE,
        "uncommitted": uncommitted,
        "destination": {"project": "project", "location": "region", "prefix": "prefix",
                        "inventory-bucket": "bucket"},
        "wheelhouse": wheelhouse_digest(root),
        "wheels": {dist: {"file": wheel,
                          "sha256": sha256((root / ".dist" / wheel).read_bytes())}
                   for dist, wheel in WHEELS.items()},
        "chart": {"name": CHART_NAME, "version": version, "file": package.name,
                  "sha256": sha256(package.read_bytes())},
        "images": {"registry": image_id("registry"),
                   "provisioning": image_id("compute-provisioning"),
                   "frp-grant-admission": image_id("frp-grant-admission")},
        "development-images": {"dev-env": image_id("dev-env")},
        "binaries": {"market": sha256((root / ".dist" / "bin" / "market").read_bytes())},
        "pushed": {},
    }


@pytest.mark.parametrize("uncommitted", [False, True], ids=["clean", "dirty"])
def test_the_build_writes_its_record_in_the_one_shape(root: Path, uncommitted: bool) -> None:
    processes = Processes(root, status="?? new-file\n" if uncommitted else "")

    assert _build(root, processes) == 0

    record = _record(root)
    assert list(record) == ["source-revision", "uncommitted", "destination", "wheelhouse",
                            "wheels", "chart", "images", "development-images", "binaries",
                            "pushed"]
    assert record == _expected_record(root, processes, uncommitted)
    assert (root / RECORD).read_text(encoding="utf-8") == json.dumps(record, indent=2) + "\n"


@pytest.mark.parametrize("uncommitted", [False, True], ids=["clean", "dirty"])
def test_the_build_runs_its_steps_in_order_under_the_builds_names(
        root: Path, uncommitted: bool) -> None:
    """The snapshot, then the wheelhouse built in it, the packing, the version check
    over the package it packed, and every image's earlier tag removed before the
    images are built in the snapshot under the build's revision name."""
    processes = Processes(root, status=" M core/pyproject.toml\n" if uncommitted else "")
    revision = DIRTY if uncommitted else REV9
    version = f"{CHART_VERSION}-dirty.g{REV9}" if uncommitted else CHART_VERSION

    assert _build(root, processes) == 0

    (tree,) = processes.snapshots
    archive = str(tree.parent / "tree.tar")
    steps = [command for command in processes.commands
             if command[:1] in (["make"], ["tar"]) or command[:3] == ["docker", "run", "--rm"]
             or command[:3] == ["docker", "image", "rm"]
             or command[:2] in (["git", "add"], ["git", "write-tree"], ["git", "archive"])]
    assert steps[:4] == [["git", "add", "-A"], ["git", "write-tree"],
                         ["git", "archive", "--format=tar", "-o", archive, TREE],
                         ["tar", "-x", "-f", archive, "-C", str(tree)]]
    steps = steps[4:]
    pack = steps[2]
    assert steps[:2] == [[*MAKE, "-C", str(tree), "dist", f"DIST_DIR={tree / '.dist'}"],
                         ["docker", "run", "--rm", IMAGE, "version"]]
    assert pack[:3] == ["docker", "run", "--rm"] and "package" in pack
    assert steps[3:] == [
        [*MAKE, "check-release-versions",
         f"PACKAGE={root / '.dist' / f'{CHART_NAME}-{version}.tgz'}"],
        *[["docker", "image", "rm", f"arkhai:{local}-{revision}"]
          for local in ("registry", "compute-provisioning", "frp-grant-admission", "dev-env")],
        [*MAKE, "-C", str(tree), BUILDS, f"IMAGE_SUFFIX=-{revision}",
         f"DIST_DIR={tree / '.dist'}"]]


def test_a_dirty_build_packs_the_chart_at_its_dirty_version(root: Path) -> None:
    processes = Processes(root, status="?? new-file\n")

    assert _build(root, processes) == 0

    (pack,) = [command for command in processes.matching(["docker", "run", "--rm"])
               if "package" in command]
    assert pack[-2:] == ["--version", f"{CHART_VERSION}-dirty.g{REV9}"]
    assert (root / ".dist" / f"{CHART_NAME}-{CHART_VERSION}-dirty.g{REV9}.tgz").is_file()


def test_a_clean_build_packs_the_chart_at_its_own_version(root: Path) -> None:
    processes = Processes(root)

    assert _build(root, processes) == 0

    (pack,) = [command for command in processes.matching(["docker", "run", "--rm"])
               if "package" in command]
    assert "--version" not in pack
    assert pack[pack.index(IMAGE):] == [IMAGE, "package", "/chart", "-d", "/out"]


@pytest.mark.parametrize("image", ["registry.example/helm-pack:v4", ""],
                         ids=["tag", "absent"])
def test_the_packing_image_named_by_a_tag_is_refused_before_anything_builds(
        root: Path, image: str, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root)

    assert main([*DESTINATION, "build", "--pack-image", image], run=processes, root=root,
                ignored=no_ignored) == 1

    assert processes.commands == []
    err = capsys.readouterr().err
    assert "HELM_PACK_IMAGE" in err and "built nothing" in err
    assert not (root / RECORD).exists()


@pytest.mark.parametrize(("flag", "variable"), [
    ("--project", "AR_PROJECT"), ("--location", "AR_LOCATION"), ("--prefix", "AR_PREFIX"),
    ("--inventory-bucket", "INVENTORY_BUCKET")])
def test_a_missing_destination_parameter_is_refused_before_anything_builds(
        root: Path, flag: str, variable: str, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root)
    destination = list(DESTINATION)
    destination[destination.index(flag) + 1] = ""

    assert main([*destination, "build", "--pack-image", IMAGE], run=processes, root=root,
                ignored=no_ignored) == 1

    assert processes.commands == []
    assert f"{variable} is required" in capsys.readouterr().err


def test_the_packing_image_reporting_another_build_stops_the_build(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    other = REPORT.replace("7dd2eb882911afb029c0145f6c01d257f40f8511", "a" * 40)
    processes = Processes(root, report=other)
    (root / RECORD).write_text("{}\n", encoding="utf-8")

    assert _build(root, processes) == 1

    assert not [command for command in processes.matching(["docker", "run", "--rm"])
                if "package" in command]
    assert not processes.matching([*MAKE, "check-release-versions"])
    assert not processes.matching([*MAKE, BUILDS])
    assert "GitCommit" in capsys.readouterr().err
    assert not (root / RECORD).exists(), "an earlier build's record outlived a failed build"


def test_a_package_storing_a_file_git_ignores_is_refused_and_named(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root, extra_member="Chart.lock")

    def ignored(_chart_dir: Path):
        return lambda paths: {path for path in paths if path == "Chart.lock"}

    assert main([*DESTINATION, "build", "--pack-image", IMAGE], run=processes, root=root,
                ignored=ignored) == 1

    assert "Chart.lock" in capsys.readouterr().err
    assert not list((root / ".dist").glob("*.tgz")), "a refused package reached .dist"
    assert not processes.matching([*MAKE, "check-release-versions"])
    assert not (root / RECORD).exists()


def test_an_image_built_from_another_wheelhouse_is_refused_and_named(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root, labels={"compute-provisioning": {LABEL: "f" * 64}})

    assert _build(root, processes) == 1

    err = capsys.readouterr().err
    assert f"arkhai:compute-provisioning-{REV9} was built from another wheelhouse" in err
    assert f"its {LABEL} is {'f' * 64}, the wheelhouse's is {wheelhouse_digest(root)}" in err
    assert not (root / RECORD).exists()


def test_an_image_the_build_did_not_write_is_refused_and_named(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root, on_build=lambda _root: processes.images.pop(
        f"arkhai:dev-env-{REV9}"))

    assert _build(root, processes) == 1

    assert f"arkhai:dev-env-{REV9} was not built" in capsys.readouterr().err
    assert not (root / RECORD).exists()


def test_a_binary_the_build_did_not_write_is_refused_and_named(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root, on_build=lambda tree: (tree / ".dist/bin/market").unlink())

    assert _build(root, processes) == 1

    assert "the binary market was not built at .dist/bin/market" in capsys.readouterr().err
    assert not (root / RECORD).exists()


def test_a_wheelhouse_changed_while_the_images_were_built_is_refused(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    wheel = root / ".dist" / WHEELS["arkhai-core"]
    processes = Processes(root, on_build=lambda _root: wheel.write_bytes(b"other bytes"))

    assert _build(root, processes) == 1

    assert "changed while the load built from it" in capsys.readouterr().err
    assert not (root / RECORD).exists()


def test_an_earlier_tag_that_cannot_be_removed_stops_the_build(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root, untag_error="Error response from daemon: conflict")

    assert _build(root, processes) == 1

    assert not processes.matching([*MAKE, BUILDS])
    assert f"cannot remove the earlier arkhai:registry-{REV9}" in capsys.readouterr().err


def test_a_chart_with_no_declared_packing_build_is_refused_before_anything_runs(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (root / "helm" / "helm-build.json").unlink()
    processes = Processes(root)

    assert _build(root, processes) == 1

    assert processes.commands == []
    assert "helm-build.json is missing" in capsys.readouterr().err


def test_a_chart_declaring_no_version_is_refused_before_it_is_packed(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (root / "helm" / "Chart.yaml").write_text(f"apiVersion: v2\nname: {CHART_NAME}\n",
                                              encoding="utf-8")
    processes = Processes(root)

    assert _build(root, processes) == 1

    assert not [command for command in processes.commands if "package" in command]
    assert "Chart.yaml declares no version" in capsys.readouterr().err


def test_a_refused_wheel_version_stops_the_build(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root, version_refused=True)

    assert _build(root, processes) == 1

    assert not processes.matching([*MAKE, BUILDS])
    assert "check-release-versions" in capsys.readouterr().err
    assert not (root / RECORD).exists()


def test_the_wheels_and_images_are_built_in_a_snapshot_git_cannot_see_above(
        root: Path) -> None:
    """The snapshot is a directory of its own under `.dist/`, its wheelhouse's build
    and its images' build run with that directory as Git's ceiling, and it is gone
    once the build ends."""
    processes = Processes(root)

    assert _build(root, processes) == 0

    (tree,) = processes.snapshots
    assert tree.parent.parent == root / ".dist"
    assert {target: environment["GIT_CEILING_DIRECTORIES"]
            for target, environment in processes.environments.items()} == {
        "dist": str(tree.parent), BUILDS: str(tree.parent)}
    assert not tree.parent.exists()


def test_the_snapshots_wheelhouse_holds_only_the_wheels_its_own_build_made(
        root: Path) -> None:
    """The images install from a wheelhouse that starts empty, so no wheel an earlier
    build left in the tree's `.dist/` reaches one."""
    held: dict[str, bytes] = {}
    processes = Processes(root, on_build=lambda tree: held.update(
        {path.name: path.read_bytes() for path in (tree / ".dist").iterdir() if path.is_file()}))

    assert _build(root, processes) == 0

    assert held == {wheel: f"the bytes of {wheel}".encode() for wheel in WHEELS.values()}


def test_the_tree_receives_and_the_record_names_only_the_wheels_the_snapshot_built(
        root: Path) -> None:
    """Each built wheel replaces the tree's file of its name, so its stage pushes the
    bytes the images installed; an earlier build's other wheels stay, named by no
    record, so no stage pushes one."""
    processes = Processes(root)

    assert _build(root, processes) == 0

    record = _record(root)
    for wheel in WHEELS.values():
        assert (root / ".dist" / wheel).read_bytes() == f"the bytes of {wheel}".encode()
    assert {entry["file"]: entry["sha256"] for entry in record["wheels"].values()} == {
        wheel: sha256(f"the bytes of {wheel}".encode()) for wheel in WHEELS.values()}
    for wheel in STALE:
        assert (root / ".dist" / wheel).read_bytes() == f"an earlier build of {wheel}".encode()


def test_the_recorded_binary_is_the_snapshots_copied_to_its_declared_path(root: Path) -> None:
    written: dict[str, bytes] = {}
    processes = Processes(root, on_build=lambda tree: written.update(
        market=(tree / ".dist" / "bin" / "market").read_bytes()))

    assert _build(root, processes) == 0

    assert (root / ".dist" / "bin" / "market").read_bytes() == written["market"]
    assert _record(root)["binaries"] == {"market": sha256(written["market"])}


@pytest.mark.parametrize("uncommitted", [False, True], ids=["clean", "dirty"])
def test_a_snapshot_other_than_the_named_commits_tree_is_refused_only_for_a_committed_tree(
        root: Path, uncommitted: bool, capsys: pytest.CaptureFixture[str]) -> None:
    """A committed build is named for the HEAD its tree state read, so it is built from
    that commit's tree or not at all, even once a commit holding the snapshot's tree
    has landed; an uncommitted build's snapshot differs from it by its changes."""
    other = "8" * 40
    processes = Processes(root, status="?? new-file\n" if uncommitted else "", head_tree=other)

    assert _build(root, processes) == (0 if uncommitted else 1)

    if not uncommitted:
        assert (f"its snapshot is tree {TREE}, not {SOURCE[:9]}'s {other}, the commit the "
                "build is named for") in capsys.readouterr().err
        assert not processes.matching([*MAKE, "dist"])
        assert not (root / RECORD).exists()
        assert not list((root / ".dist").glob("snapshot-*"))


def test_a_declared_wheel_the_snapshots_wheelhouse_lacks_is_refused_before_any_image_builds(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A wheel the tree's `.dist/` holds from an earlier build does not stand in for
    one the snapshot's `make dist` did not write."""
    processes = Processes(root, unbuilt=WHEELS["arkhai-core-buyer"])

    assert _build(root, processes) == 1

    assert WHEELS["arkhai-core-buyer"] in capsys.readouterr().err
    assert not processes.matching([*MAKE, "-C", str(processes.snapshots[0]), BUILDS])
    assert not (root / RECORD).exists()


def test_a_snapshot_wheel_changed_while_the_images_were_built_is_refused(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    wheel = WHEELS["arkhai-core"]
    processes = Processes(root, on_build=lambda tree: (tree / ".dist" / wheel).write_bytes(
        b"other bytes"))

    assert _build(root, processes) == 1

    assert "changed while the load built from it" in capsys.readouterr().err
    assert not (root / RECORD).exists()


@pytest.mark.parametrize("uncommitted", [False, True], ids=["clean", "dirty"])
def test_the_build_runs_no_command_writing_anything_remote(root: Path, uncommitted: bool) -> None:
    processes = Processes(root, status="?? new-file\n" if uncommitted else "")

    assert _build(root, processes) == 0

    assert processes.remote_writes() == []
    assert not processes.matching(["docker", "tag"])


def test_the_build_reports_on_standard_error_alone(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _build(root, Processes(root)) == 0

    out, err = capsys.readouterr()
    assert out == ""
    assert err == f"load-build: built {REV9} and wrote its record, {RECORD}\n"


def _make_n(*arguments: str) -> list[str]:
    # A make running these tests passes its variables down, and a developer who loads
    # may have exported the destination, which would override its defaults.
    environment = {key: value for key, value in os.environ.items()
                   if key not in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL",
                                  "AR_PROJECT", "AR_LOCATION", "AR_PREFIX",
                                  "INVENTORY_BUCKET", "HELM_PACK_IMAGE")}
    printed = subprocess.run(["make", "-n", "--no-print-directory", *arguments], cwd=REPO_ROOT,
                             capture_output=True, text=True, check=True, env=environment).stdout
    line = next(line for line in printed.replace("\\\n", " ").splitlines()
                if "scripts/load.py" in line)
    return shlex.split(line)


def test_make_load_build_resolves_the_destinations_defaults() -> None:
    """A Makefile dry run: `AR_PREFIX` defaults to `AR_PROJECT`, and the inventory
    bucket to `<AR_PROJECT>-inventories`."""
    words = _make_n("load-build", "AR_PROJECT=p", "AR_LOCATION=l", f"HELM_PACK_IMAGE={IMAGE}")

    assert words == ["python3", "scripts/load.py", "--project", "p", "--location", "l",
                     "--prefix", "p", "--inventory-bucket", "p-inventories", "build",
                     "--pack-image", IMAGE]


def test_make_passes_the_destination_it_is_given_to_every_stage() -> None:
    for target, stage in (("load-wheels", "wheels"), ("load-images", "images"),
                          ("load-charts", "charts"), ("load-cli", "cli"),
                          ("inventory", "inventory")):
        words = _make_n(target, "AR_PROJECT=p", "AR_LOCATION=l", "AR_PREFIX=x",
                        "INVENTORY_BUCKET=b")

        assert words == ["python3", "scripts/load.py", "--project", "p", "--location", "l",
                         "--prefix", "x", "--inventory-bucket", "b", stage]
