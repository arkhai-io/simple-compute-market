"""A load's stages, `scripts/load.py wheels|images|charts|cli`: what each pushes, to
which store, and what it refuses.

Every process goes through the script's `run` seam, answered by
`load_fixtures.Processes` over a synthetic tree, whose store keeps what the stages
upload and delete. Each test builds first, as `make load-build` does, then runs the
stages it is about.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from load import RECORD, main
from load_fixtures import (
    CHART_NAME,
    CHART_VERSION,
    DESTINATION,
    HELM_REGISTRY,
    IMAGE,
    REGISTRY,
    REV9,
    SOURCE,
    WHEELS,
    Processes,
    flag,
    make_tree,
    no_ignored,
    sha256,
)

STAGES = ("wheels", "images", "charts", "cli")
DIRTY = f"{REV9}-dirty"
IMAGES = {"images": {"registry": "registry", "provisioning": "compute-provisioning",
                     "frp-grant-admission": "frp-grant-admission"},
          "development-images": {"dev-env": "dev-env"}}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_tree(tmp_path / "tree")


def _build(root: Path, processes: Processes) -> dict:
    assert main([*DESTINATION, "build", "--pack-image", IMAGE], run=processes, root=root,
                ignored=no_ignored) == 0
    return _record(root)


def _stage(root: Path, processes: Processes, stage: str, destination=DESTINATION) -> int:
    return main([*destination, stage], run=processes, root=root)


def _record(root: Path) -> dict:
    return json.loads((root / RECORD).read_text(encoding="utf-8"))


def _since(processes: Processes, start: int) -> list[list[str]]:
    return processes.commands[start:]


def _without_reads(commands: list[list[str]]) -> list[list[str]]:
    """The commands that change something: no `git`, listing or inspection."""
    return [command for command in commands
            if command[:1] != ["git"] and "list" not in command
            and command[:3] != ["docker", "image", "inspect"]]


@pytest.mark.parametrize("uncommitted", [False, True], ids=["clean", "dirty"])
def test_each_store_receives_exactly_its_kind_under_the_builds_names(
        root: Path, uncommitted: bool) -> None:
    processes = Processes(root, status="?? new-file\n" if uncommitted else "")
    record = _build(root, processes)
    revision = DIRTY if uncommitted else REV9
    version = f"{CHART_VERSION}-dirty.g{REV9}" if uncommitted else CHART_VERSION
    written: dict[str, list[list[str]]] = {}
    for stage in STAGES:
        start = len(processes.commands)
        assert _stage(root, processes, stage) == 0
        written[stage] = _without_reads(_since(processes, start))

    def upload(repository: str, package: str, source: Path) -> list[str]:
        return ["gcloud", "artifacts", "generic", "upload", "--project=project",
                "--location=region", f"--repository={repository}", f"--package={package}",
                f"--version={revision}", f"--source={source}"]

    assert written["wheels"] == [upload("prefix-wheels", dist, root / ".dist" / wheel)
                                 for dist, wheel in WHEELS.items()]
    assert written["images"] == [
        command
        for kind, images in IMAGES.items() for name in images
        for command in (
            ["docker", "tag", record[kind][name], f"{REGISTRY}/arkhai:{name}-{revision}"],
            ["docker", "tag", record[kind][name], f"{REGISTRY}/arkhai:{name}"],
            ["docker", "push", f"{REGISTRY}/arkhai:{name}-{revision}"],
            ["docker", "push", f"{REGISTRY}/arkhai:{name}"])]
    assert written["charts"] == [
        ["helm", "push", str(root / ".dist" / f"{CHART_NAME}-{version}.tgz"), HELM_REGISTRY]]
    assert written["cli"] == [upload("prefix-cli", "market", root / ".dist" / "bin" / "market")]


def test_every_stage_records_what_it_pushed(root: Path) -> None:
    processes = Processes(root)
    record = _build(root, processes)

    for stage in STAGES:
        assert _stage(root, processes, stage) == 0

    def manifest(image_id: str) -> str:
        return sha256(image_id.encode())

    assert _record(root)["pushed"] == {
        "wheels": {dist: wheel["sha256"] for dist, wheel in record["wheels"].items()},
        "images": {name: manifest(image_id) for name, image_id in record["images"].items()},
        "development-images": {name: manifest(image_id)
                               for name, image_id in record["development-images"].items()},
        "chart": record["chart"]["sha256"],
        "binaries": record["binaries"],
    }
    assert {key: value for key, value in _record(root).items() if key != "pushed"} == {
        key: value for key, value in record.items() if key != "pushed"}


def test_a_stage_runs_alone_resuming_a_recorded_load(root: Path) -> None:
    processes = Processes(root)
    _build(root, processes)

    assert _stage(root, processes, "cli") == 0
    assert list(_record(root)["pushed"]) == ["binaries"]
    assert _stage(root, processes, "charts") == 0

    assert list(_record(root)["pushed"]) == ["binaries", "chart"]


def test_a_stage_failing_part_way_leaves_nothing_of_its_own_recorded_as_pushed(
        root: Path) -> None:
    processes = Processes(root)
    _build(root, processes)
    assert _stage(root, processes, "wheels") == 0
    assert _stage(root, processes, "cli") == 0
    processes.failing = ("gcloud", "artifacts", "generic", "upload")

    assert _stage(root, processes, "wheels") == 1

    assert list(_record(root)["pushed"]) == ["binaries"]


def test_a_stage_runs_after_an_image_was_rebuilt(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root)
    _build(root, processes)
    processes.rebuild_image(f"arkhai:compute-provisioning-{REV9}")
    start = len(processes.commands)

    assert _stage(root, processes, "images") == 1

    assert _without_reads(_since(processes, start)) == []
    err = capsys.readouterr().err
    assert (f"arkhai:compute-provisioning-{REV9} is no longer the image the build recorded"
            in err)
    assert _record(root)["pushed"] == {}


@pytest.mark.parametrize(("stage", "path", "label"), [
    ("wheels", ".dist/" + WHEELS["arkhai-core"], "the wheel"),
    ("charts", f".dist/{CHART_NAME}-{CHART_VERSION}.tgz", "the chart's package"),
    ("cli", ".dist/bin/market", "the binary market"),
])
def test_a_stage_refuses_a_local_artifact_that_is_no_longer_the_builds(
        root: Path, stage: str, path: str, label: str,
        capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root)
    _build(root, processes)
    (root / path).write_bytes(b"other bytes")
    start = len(processes.commands)

    assert _stage(root, processes, stage) == 1

    assert _without_reads(_since(processes, start)) == []
    err = capsys.readouterr().err
    assert label in err and "is no longer the build's" in err


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize(("option", "variable", "recorded"), [
    ("--project", "AR_PROJECT", "project"), ("--location", "AR_LOCATION", "region"),
    ("--prefix", "AR_PREFIX", "prefix"), ("--inventory-bucket", "INVENTORY_BUCKET", "bucket")])
def test_a_stage_against_another_destination_uploads_nothing_and_names_both_values(
        root: Path, stage: str, option: str, variable: str, recorded: str,
        capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root)
    _build(root, processes)
    destination = list(DESTINATION)
    destination[destination.index(option) + 1] = "elsewhere"
    start = len(processes.commands)

    assert _stage(root, processes, stage, destination) == 1

    assert _without_reads(_since(processes, start)) == []
    assert f"{variable} is 'elsewhere', and the build record's is {recorded!r}" in (
        capsys.readouterr().err)


@pytest.mark.parametrize("stage", STAGES)
def test_a_stage_with_a_missing_destination_parameter_uploads_nothing(
        root: Path, stage: str, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root)
    _build(root, processes)
    destination = list(DESTINATION)
    destination[destination.index("--location") + 1] = ""
    start = len(processes.commands)

    assert _stage(root, processes, stage, destination) == 1

    assert _without_reads(_since(processes, start)) == []
    assert "AR_LOCATION is required" in capsys.readouterr().err


@pytest.mark.parametrize("stage", STAGES)
def test_a_stage_with_no_build_record_uploads_nothing(
        root: Path, stage: str, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root)

    assert _stage(root, processes, stage) == 1

    assert _without_reads(processes.commands) == []
    assert f"there is no build record at {RECORD}" in capsys.readouterr().err


@pytest.mark.parametrize("stage", STAGES)
def test_a_stage_with_a_record_that_is_not_json_uploads_nothing(
        root: Path, stage: str, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root)
    _build(root, processes)
    (root / RECORD).write_text("{", encoding="utf-8")
    start = len(processes.commands)

    assert _stage(root, processes, stage) == 1

    assert _without_reads(_since(processes, start)) == []
    assert f"{RECORD} is not JSON" in capsys.readouterr().err


def test_a_stage_refuses_a_recorded_file_no_longer_there(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root)
    _build(root, processes)
    (root / ".dist" / WHEELS["arkhai-core-buyer"]).unlink()
    start = len(processes.commands)

    assert _stage(root, processes, "wheels") == 1

    assert _without_reads(_since(processes, start)) == []
    assert f"the wheel {WHEELS['arkhai-core-buyer']} is no longer at" in (
        capsys.readouterr().err)


@pytest.mark.parametrize("stage", STAGES)
def test_a_stage_after_head_moved_uploads_nothing(
        root: Path, stage: str, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root)
    _build(root, processes)
    processes.head = "f" * 40
    start = len(processes.commands)

    assert _stage(root, processes, stage) == 1

    assert _without_reads(_since(processes, start)) == []
    assert f"HEAD is {'f' * 40}, and the build record's source revision is {SOURCE}" in (
        capsys.readouterr().err)


@pytest.mark.parametrize("stage", STAGES)
def test_a_stage_after_the_trees_dirty_state_changed_uploads_nothing(
        root: Path, stage: str, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root)
    _build(root, processes)
    processes.status = "?? new-file\n"
    start = len(processes.commands)

    assert _stage(root, processes, stage) == 1

    assert _without_reads(_since(processes, start)) == []
    assert "the tree is uncommitted, and the build record's was committed" in (
        capsys.readouterr().err)


def test_a_dirty_load_moves_the_bare_tags(root: Path) -> None:
    processes = Processes(root, status="?? new-file\n")
    record = _build(root, processes)

    assert _stage(root, processes, "images") == 0

    pushed = [command[2] for command in processes.matching(["docker", "push"])]
    names = [name for images in IMAGES.values() for name in images]
    assert pushed == [tag for name in names for tag in (f"{REGISTRY}/arkhai:{name}-{DIRTY}",
                                                        f"{REGISTRY}/arkhai:{name}")]
    assert processes.tags[f"{REGISTRY}/arkhai:registry"] == record["images"]["registry"]


def _load(root: Path, processes: Processes) -> dict:
    _build(root, processes)
    for stage in STAGES:
        assert _stage(root, processes, stage) == 0
    return _record(root)


def test_an_uncommitted_build_leaves_the_clean_builds_names_untouched(root: Path) -> None:
    """An uncommitted build of a commit whose clean build is loaded writes none of
    the clean build's names: not its revision tags, its chart version, or its
    generic versions, which it neither deletes nor uploads."""
    processes = Processes(root)
    clean = _load(root, processes)
    start = len(processes.commands)
    processes.status = " M core/pyproject.toml\n"

    dirty = _load(root, processes)

    commands = _since(processes, start)
    clean_names = {f"{REGISTRY}/arkhai:{name}-{REV9}"
                   for images in IMAGES.values() for name in images}
    assert not [command for command in commands
                if command[:2] in (["docker", "tag"], ["docker", "push"])
                and command[-1] in clean_names]
    generic = [command for command in commands
               if command[:4] in (["gcloud", "artifacts", "generic", "upload"],
                                  ["gcloud", "artifacts", "versions", "delete"])]
    assert generic and all(flag(command, "version") == DIRTY
                           if "upload" in command else command[4] == DIRTY
                           for command in generic)
    assert [command[2] for command in processes.matching(["helm", "push"])] == [
        str(root / ".dist" / f"{CHART_NAME}-{CHART_VERSION}.tgz"),
        str(root / ".dist" / f"{CHART_NAME}-{CHART_VERSION}-dirty.g{REV9}.tgz")]
    assert all(REV9 in versions and DIRTY in versions
               for versions in processes.stored.values())
    assert processes.tags[f"{REGISTRY}/arkhai:registry"] == dirty["images"]["registry"]
    assert processes.tags[f"{REGISTRY}/arkhai:registry-{REV9}"] == clean["images"]["registry"]


def test_a_clean_revision_loaded_twice_replaces_only_its_generic_versions(root: Path) -> None:
    """The second load deletes and re-uploads the revision's version of each wheel
    and of the binary, and of nothing else: the wheels rebuild to their bytes, the
    binary does not, and the first build's images and chart are deleted nowhere."""
    processes = Processes(root)
    first = _load(root, processes)
    start = len(processes.commands)

    second = _load(root, processes)

    commands = _since(processes, start)
    deletes = [(flag(command, "repository"), flag(command, "package"), command[4])
               for command in commands
               if command[:4] == ["gcloud", "artifacts", "versions", "delete"]]
    assert deletes == [*(("prefix-wheels", dist, REV9) for dist in WHEELS),
                       ("prefix-cli", "market", REV9)]
    for repository in ("prefix-wheels", "prefix-cli"):
        positions = [(index, command[3]) for index, command in enumerate(commands)
                     if command[:4] in (["gcloud", "artifacts", "versions", "delete"],
                                        ["gcloud", "artifacts", "generic", "upload"])
                     and flag(command, "repository") == repository]
        kinds = [kind for _, kind in positions]
        assert kinds == sorted(kinds), f"{repository}: an upload preceded a delete"
    writes = {tuple(command[:4] if command[0] == "gcloud" else command[:2])
              for command in commands
              if command[:2] in (["docker", "push"], ["helm", "push"])
              or command[:1] == ["gcloud"] and "list" not in command}
    assert writes == {("docker", "push"), ("helm", "push"),
                      ("gcloud", "artifacts", "generic", "upload"),
                      ("gcloud", "artifacts", "versions", "delete")}
    assert second["pushed"]["wheels"] == first["pushed"]["wheels"]
    assert second["pushed"]["binaries"]["market"] != first["pushed"]["binaries"]["market"]
    assert second["pushed"]["chart"] == first["pushed"]["chart"]


def test_an_image_with_no_single_repo_digest_is_refused(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Two manifests in the store's repository for one image would leave the
    inventory to choose between them."""
    processes = Processes(root)
    _build(root, processes)
    answer = processes._answer
    digests = [f"{REGISTRY}/arkhai@sha256:{'1' * 64}", f"{REGISTRY}/arkhai@sha256:{'2' * 64}"]

    def two_digests(command: list[str]) -> subprocess.CompletedProcess:
        if command[:4] == ["docker", "image", "inspect", "--format"]:
            return subprocess.CompletedProcess(command, 0, json.dumps(digests), "")
        return answer(command)

    processes._answer = two_digests

    assert _stage(root, processes, "images") == 1

    assert "has 2 repo digests" in capsys.readouterr().err
    assert "images" not in _record(root)["pushed"]


@pytest.mark.parametrize("stage", STAGES)
def test_a_stage_reports_on_standard_error_alone(
        root: Path, stage: str, capsys: pytest.CaptureFixture[str]) -> None:
    processes = Processes(root)
    _build(root, processes)
    capsys.readouterr()

    assert _stage(root, processes, stage) == 0

    out, err = capsys.readouterr()
    assert out == ""
    assert err == f"load-{stage}: pushed the build's {stage} and recorded them in {RECORD}\n"
