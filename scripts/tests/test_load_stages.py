"""A load's stages, `scripts/load.py wheels|images|charts|cli`: what each pushes, to
which store, and what it refuses; and `make load`, which runs the build, the stages
and the inventory in order.

Every process goes through the script's `run` seam, answered by
`load_fixtures.Processes` over a synthetic tree, whose store keeps what the stages
upload and delete. Each test builds first, as `make load-build` does, then runs the
stages it is about. `make load`'s own cases read its recipe by a Makefile dry run,
and run it once with each step's command replaced, to show what Make itself adds to
its output.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from load import RECORD, main
from release_bom import parse
from release_components import REPO_ROOT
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


LOAD_STEPS = ("build", "wheels", "images", "charts", "cli", "inventory")
# The parameters of a load, and none from the environment a developer exported.
PARAMETERS = ("AR_PROJECT=project", "AR_LOCATION=region", "AR_PREFIX=prefix",
              "INVENTORY_BUCKET=bucket", f"HELM_PACK_IMAGE={IMAGE}")


def _make_environment() -> dict[str, str]:
    # A make running these tests passes its variables down, and a developer who
    # loads may have exported the destination.
    return {key: value for key, value in os.environ.items()
            if key not in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL", "AR_PROJECT",
                           "AR_LOCATION", "AR_PREFIX", "INVENTORY_BUCKET", "HELM_PACK_IMAGE")}


def _load_commands() -> list[list[str]]:
    """The `scripts/load.py` command lines `make load` runs, in order, read by a
    Makefile dry run, which runs each `$(MAKE)` step and prints its recipe."""
    printed = subprocess.run(["make", "-n", "--no-print-directory", "load", *PARAMETERS],
                             cwd=REPO_ROOT, capture_output=True, text=True, check=True,
                             env=_make_environment()).stdout
    return [shlex.split(line) for line in printed.replace("\\\n", " ").splitlines()
            if "scripts/load.py" in line]


def test_make_load_runs_the_build_its_four_stages_and_the_inventory_in_order() -> None:
    commands = _load_commands()

    assert [words[10] for words in commands] == list(LOAD_STEPS)
    assert all(words[:10] == ["python3", "scripts/load.py", "--project", "project",
                              "--location", "region", "--prefix", "prefix",
                              "--inventory-bucket", "bucket"] for words in commands)
    assert commands[0][11:] == ["--pack-image", IMAGE]


def test_the_loads_steps_print_the_inventorys_digest_alone_on_standard_output(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Each command line `make load` runs, run in order through the runner seam: the
    one line on standard output names the stored inventory's digest, and every
    step's report is on standard error."""
    processes = Processes(root)
    for words in _load_commands():
        assert main(words[2:], run=processes, root=root, ignored=no_ignored) == 0

    out, err = capsys.readouterr()
    (name, data), = processes.objects.items()
    digest = hashlib.sha256(data).hexdigest()
    assert out == f"OK: simple-compute-market inventory sha256:{digest}\n"
    assert name.endswith(f"/sha256-{digest}.cdx.json")
    assert [line.split(":", 1)[0] for line in err.splitlines()
            if not line.startswith("Copying file://")] == [
        "load-build", "load-wheels", "load-images", "load-charts", "load-cli", "inventory"]
    record = _record(root)
    bom = parse(data, source="the inventory")
    identities = {component.bom_ref: component.identity for component in bom.components}
    assert identities == {
        **{f"wheel/{dist}": record["wheels"][dist]["sha256"] for dist in WHEELS},
        **{f"image/{name}": digest for name, digest in record["pushed"]["images"].items()},
        **{f"dev-image/{name}": digest
           for name, digest in record["pushed"]["development-images"].items()},
        f"chart/{CHART_NAME}": record["chart"]["sha256"],
        "binary/market": record["binaries"]["market"]}


STEP_STAND_IN = """\
import os, sys
step = sys.argv[sys.argv.index("--inventory-bucket") + 2]
with open(os.environ["STEPS_LOG"], "a", encoding="utf-8") as log:
    log.write(step + "\\n")
print(f"{step}: its progress", file=sys.stderr)
if step == os.environ.get("REFUSING_STEP"):
    print(f"{step}: refused", file=sys.stderr)
    sys.exit(1)
if step == "inventory":
    print("OK: simple-compute-market inventory sha256:" + "a" * 64)
"""


def _run_load(tmp_path: Path, refusing: str = "", parent: bool = False
              ) -> tuple[subprocess.CompletedProcess, list[str]]:
    """`make load` itself, each step's command replaced by a stand-in that logs its
    step and prints as the step does, so what Make adds to the output shows. It runs
    in this checkout, so a dry run first shows that every command it would run is
    the stand-in's: were the steps to stop reading `LOAD_COMMAND`, it runs nothing."""
    stand_in = tmp_path / "step.py"
    stand_in.write_text(STEP_STAND_IN, encoding="utf-8")
    log = tmp_path / "steps.log"
    environment = {**_make_environment(), "STEPS_LOG": str(log), "REFUSING_STEP": refusing}
    if parent:
        environment["MAKELEVEL"] = "1"
    command = ["make", "load", *PARAMETERS,
               f"LOAD_COMMAND={sys.executable} {stand_in} --inventory-bucket $(INVENTORY_BUCKET)"]
    planned = subprocess.run([command[0], "-n", "--no-print-directory", *command[1:]],
                             cwd=REPO_ROOT, capture_output=True, text=True, check=True,
                             env=environment).stdout.splitlines()
    # A dry run prints each `$(MAKE)` step's own command beside the recipes it runs.
    recipes = [line for line in planned if not line.startswith(("make load-", "make inventory"))]
    assert len(recipes) == len(LOAD_STEPS) and all(
        line.startswith(f"{sys.executable} {stand_in} ") for line in recipes), planned
    completed = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True,
                               env=environment)
    steps = log.read_text(encoding="utf-8").split() if log.exists() else []
    return completed, steps


@pytest.mark.parametrize("parent", [False, True], ids=["alone", "under-a-parent-make"])
def test_make_load_prints_one_line_on_standard_output_and_the_rest_on_standard_error(
        tmp_path: Path, parent: bool) -> None:
    completed, steps = _run_load(tmp_path, parent=parent)

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "OK: simple-compute-market inventory sha256:" + "a" * 64 + "\n"
    assert steps == list(LOAD_STEPS)
    assert [line for line in completed.stderr.splitlines()] == [
        f"{step}: its progress" for step in LOAD_STEPS]


@pytest.mark.parametrize("refusing", ["build", "images", "inventory"])
def test_make_load_stops_non_zero_at_the_first_step_that_refuses(
        tmp_path: Path, refusing: str) -> None:
    completed, steps = _run_load(tmp_path, refusing=refusing)

    assert completed.returncode != 0
    assert completed.stdout == ""
    assert steps == list(LOAD_STEPS[:LOAD_STEPS.index(refusing) + 1])
    assert f"{refusing}: refused" in completed.stderr
