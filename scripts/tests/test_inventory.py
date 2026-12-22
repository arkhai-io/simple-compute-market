"""A load's inventory step, `scripts/load.py inventory`: what it writes, where, and
what it refuses.

Every process goes through the script's `run` seam, answered by
`load_fixtures.Processes`, whose inventory bucket keeps each object's bytes and
refuses a conditional copy onto a name it holds. A test writes the build record a
build and its stages would leave, so the inventory is read from a record whose every
digest the test fixes. What the record maps to, and what it refuses, is shown on
`inventory_components` itself, which reads nothing but the record.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from load import RECORD, LoadRefused, inventory_components, main
from load_fixtures import CHART_NAME, CHART_VERSION, DESTINATION, REV9, SOURCE, Processes, make_tree
from release_bom import PUBLIC_VCS_URL, Names, parse

WHEEL_FILE = "arkhai_core-1.0.0-py3-none-any.whl"
BUCKET = "gs://bucket/inventories/simple-compute-market"
ACCOUNT = "operator@example.invalid"


def _hex(digit: str) -> str:
    return digit * 64


def _record(uncommitted: bool) -> dict:
    """The record a build and its four stages leave, every digest fixed."""
    version = f"{CHART_VERSION}-dirty.g{REV9}" if uncommitted else CHART_VERSION
    return {
        "source-revision": SOURCE,
        "uncommitted": uncommitted,
        "destination": {"project": "project", "location": "region", "prefix": "prefix",
                        "inventory-bucket": "bucket"},
        "wheelhouse": _hex("f"),
        "wheels": {"arkhai-core": {"file": WHEEL_FILE, "sha256": _hex("1")}},
        "chart": {"name": CHART_NAME, "version": version,
                  "file": f"{CHART_NAME}-{version}.tgz", "sha256": _hex("2")},
        "images": {"registry": "sha256:" + _hex("3")},
        "development-images": {"dev-env": "sha256:" + _hex("4")},
        "binaries": {"market": _hex("5")},
        "pushed": {"wheels": {"arkhai-core": _hex("1")}, "images": {"registry": _hex("6")},
                   "development-images": {"dev-env": _hex("7")}, "chart": _hex("2"),
                   "binaries": {"market": _hex("5")}},
    }


def _expected(uncommitted: bool) -> bytes:
    """The inventory of `_record(uncommitted)`, in the writer's form: keys in the
    layout's normative order, components sorted by bom-ref, two-space indentation
    and a final newline."""
    revision = f"{REV9}-dirty" if uncommitted else REV9
    version = f"{CHART_VERSION}-dirty.g{REV9}" if uncommitted else CHART_VERSION
    document = {
        "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "metadata": {
            "lifecycles": [{"phase": "post-build"}],
            "component": {
                "type": "application", "bom-ref": "marketplace", "name": "marketplace",
                "externalReferences": [{"type": "vcs", "url": PUBLIC_VCS_URL}],
                "properties": [
                    {"name": "arkhai:bom-layout", "value": "2"},
                    {"name": "arkhai:source-revision", "value": SOURCE},
                    {"name": "arkhai:uncommitted", "value": "true" if uncommitted else "false"},
                ],
            },
        },
        "components": [
            {"type": "application", "bom-ref": "binary/market", "name": "market",
             "hashes": [{"alg": "SHA-256", "content": _hex("5")}],
             "properties": [{"name": "arkhai:platform", "value": "linux/amd64"}]},
            {"type": "application", "bom-ref": f"chart/{CHART_NAME}", "name": CHART_NAME,
             "version": version, "hashes": [{"alg": "SHA-256", "content": _hex("2")}]},
            {"type": "container", "bom-ref": "dev-image/dev-env", "name": "dev-env",
             "hashes": [{"alg": "SHA-256", "content": _hex("7")}],
             "purl": f"pkg:oci/arkhai@sha256%3A{_hex('7')}?tag=dev-env-{revision}"},
            {"type": "container", "bom-ref": "image/registry", "name": "registry",
             "hashes": [{"alg": "SHA-256", "content": _hex("6")}],
             "purl": f"pkg:oci/arkhai@sha256%3A{_hex('6')}?tag=registry-{revision}"},
            {"type": "library", "bom-ref": "wheel/arkhai-core", "name": "arkhai-core",
             "version": "1.0.0", "hashes": [{"alg": "SHA-256", "content": _hex("1")}],
             "purl": f"pkg:pypi/arkhai-core@1.0.0?file_name={WHEEL_FILE}"},
        ],
    }
    return (json.dumps(document, indent=2) + "\n").encode("utf-8")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_tree(tmp_path / "tree")


def _write_record(root: Path, record: dict) -> None:
    (root / RECORD).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def _processes(root: Path, uncommitted: bool = False) -> Processes:
    return Processes(root, status="?? new-file\n" if uncommitted else "")


def _inventory(root: Path, processes: Processes, destination=DESTINATION) -> int:
    return main([*destination, "inventory"], run=processes, root=root)


def _name(data: bytes) -> str:
    return f"{BUCKET}/sha256-{hashlib.sha256(data).hexdigest()}.cdx.json"


@pytest.mark.parametrize("uncommitted", [False, True], ids=["clean", "dirty"])
def test_the_inventory_is_the_records_build_in_the_writers_form(
        root: Path, uncommitted: bool) -> None:
    _write_record(root, _record(uncommitted))
    processes = _processes(root, uncommitted)

    assert _inventory(root, processes) == 0

    expected = _expected(uncommitted)
    assert processes.objects == {_name(expected): expected}
    bom = parse(expected, source="the inventory")
    assert bom.is_inventory and bom.uncommitted is uncommitted
    assert bom.source_revision == SOURCE
    revision = f"{REV9}-dirty" if uncommitted else REV9
    assert {component.name: component.tag for component in bom.components
            if component.tag is not None} == {"registry": f"registry-{revision}",
                                             "dev-env": f"dev-env-{revision}"}
    assert [component.file_name for component in bom.components
            if component.file_name is not None] == [WHEEL_FILE]


def test_the_inventory_is_stored_once_under_its_own_digest_with_its_metadata(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write_record(root, _record(False))
    processes = _processes(root)

    assert _inventory(root, processes) == 0

    expected = _expected(False)
    digest = hashlib.sha256(expected).hexdigest()
    gcloud = [command for command in processes.commands if command[:1] == ["gcloud"]]
    assert gcloud == [
        ["gcloud", "config", "get-value", "account"],
        ["gcloud", "storage", "cp", gcloud[1][3], _name(expected), "--if-generation-match=0",
         "--content-type=application/vnd.cyclonedx+json",
         f"--custom-metadata=arrived-by=load,principal={ACCOUNT},tool-revision={SOURCE}"]]
    out, err = capsys.readouterr()
    assert out == f"OK: simple-compute-market inventory sha256:{digest}\n"
    assert ACCOUNT not in (root / RECORD).read_text(encoding="utf-8")
    assert "inventory: stored the build's inventory in bucket" in err
    # gcloud's progress reaches standard error, as gcloud writes it, uncaptured.
    assert f"Copying file://{gcloud[1][3]} to {_name(expected)}" in err


def test_the_bytes_uploaded_are_the_bytes_hashed(root: Path) -> None:
    _write_record(root, _record(True))
    processes = _processes(root, uncommitted=True)

    assert _inventory(root, processes) == 0

    (uploaded,) = processes.copied
    (name,) = processes.objects
    assert name == _name(uploaded)
    assert processes.objects[name] == uploaded == _expected(True)


def test_a_metadata_value_holding_a_comma_is_refused_before_the_write(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write_record(root, _record(False))
    processes = _processes(root)
    processes.account = "operator,admin@example.invalid"

    assert _inventory(root, processes) == 1

    assert processes.matching(["gcloud", "storage"]) == []
    out, err = capsys.readouterr()
    assert out == ""
    assert "the metadata principal='operator,admin@example.invalid' holds a comma" in err


def test_no_account_is_refused_before_the_write(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write_record(root, _record(False))
    processes = _processes(root)
    processes.account = ""

    assert _inventory(root, processes) == 1

    assert processes.matching(["gcloud", "storage"]) == []
    assert "gcloud reports no account" in capsys.readouterr().err


def test_the_same_bytes_loaded_again_succeed_without_amending_the_object(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write_record(root, _record(False))
    processes = _processes(root)
    expected = _expected(False)
    processes.objects[_name(expected)] = expected

    assert _inventory(root, processes) == 0

    assert processes.objects == {_name(expected): expected}
    assert processes.matching(["gcloud", "storage", "cat"]) == [
        ["gcloud", "storage", "cat", _name(expected)]]
    digest = hashlib.sha256(expected).hexdigest()
    out, err = capsys.readouterr()
    assert out == f"OK: simple-compute-market inventory sha256:{digest}\n"
    assert "inventory: found the build's inventory, these bytes, already in bucket" in err


def test_a_held_name_whose_object_hashes_otherwise_is_refused(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write_record(root, _record(False))
    processes = _processes(root)
    name = _name(_expected(False))
    processes.objects[name] = b"other bytes"

    assert _inventory(root, processes) == 1

    assert processes.objects == {name: b"other bytes"}
    out, err = capsys.readouterr()
    assert out == ""
    assert (f"could not store the inventory as {name}, and the object there hashes to "
            f"{hashlib.sha256(b'other bytes').hexdigest()}") in err


def test_a_failed_write_with_no_object_to_read_back_is_refused(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write_record(root, _record(False))
    processes = _processes(root)
    processes.failing = ("gcloud", "storage", "cp")

    assert _inventory(root, processes) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert "no object there could be read back" in err


def test_no_write_but_the_conditional_copy_reaches_the_bucket(root: Path) -> None:
    """An inventory is never amended: the one write is the copy that only an absent
    name admits, run whether or not an object holds the name."""
    for held in (False, True):
        _write_record(root, _record(False))
        processes = _processes(root)
        if held:
            processes.objects[_name(_expected(False))] = _expected(False)

        assert _inventory(root, processes) == 0

        writes = processes.remote_writes()
        assert len(writes) == 1 and writes[0][:3] == ["gcloud", "storage", "cp"]
        assert "--if-generation-match=0" in writes[0]


def _components(record: dict, uncommitted: bool = False) -> list:
    return inventory_components(record, Names(SOURCE, uncommitted))


@pytest.mark.parametrize(("key", "name", "stage"), [
    ("wheels", "arkhai-core", "load-wheels"),
    ("images", "registry", "load-images"),
    ("development-images", "dev-env", "load-images"),
    ("chart", CHART_NAME, "load-charts"),
    ("binaries", "market", "load-cli"),
])
def test_an_artifact_with_no_pushed_digest_is_named(key: str, name: str, stage: str) -> None:
    record = _record(False)
    del record["pushed"][key]

    with pytest.raises(LoadRefused) as refused:
        _components(record)

    assert str(refused.value) == (f"wrote no inventory:\n  {'the chart ' if key == 'chart' else ''}"
                                  f"{name} has no pushed digest in the build record; "
                                  f"run make {stage}")


@pytest.mark.parametrize(("key", "name", "stage"), [
    ("wheels", "arkhai-core", "load-wheels"),
    ("chart", CHART_NAME, "load-charts"),
    ("binaries", "market", "load-cli"),
])
def test_a_pushed_identity_other_than_the_recorded_one_names_both(
        key: str, name: str, stage: str) -> None:
    record = _record(False)
    if key == "chart":
        record["pushed"]["chart"] = _hex("9")
        recorded = record["chart"]["sha256"]
    else:
        record["pushed"][key][name] = _hex("9")
        recorded = record[key][name]["sha256"] if key == "wheels" else record[key][name]

    with pytest.raises(LoadRefused) as refused:
        _components(record)

    assert (f"{name} was pushed as {_hex('9')}, and the build record's is {recorded}; "
            f"run make {stage}") in str(refused.value)


def test_a_chart_packed_at_another_version_than_its_builds_is_refused() -> None:
    record = _record(True)
    record["chart"]["version"] = CHART_VERSION

    with pytest.raises(LoadRefused) as refused:
        _components(record, uncommitted=True)

    assert str(refused.value) == (f"the build record's chart {CHART_NAME} is packed at "
                                  f"{CHART_VERSION}, which is not the version this build "
                                  "names it")


def test_an_incomplete_load_writes_nothing(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    record = _record(False)
    del record["pushed"]["binaries"]
    _write_record(root, record)
    processes = _processes(root)

    assert _inventory(root, processes) == 1

    assert processes.matching(["gcloud"]) == []
    out, err = capsys.readouterr()
    assert out == ""
    assert "inventory: wrote no inventory" in err


@pytest.mark.parametrize(("option", "variable", "recorded"), [
    ("--inventory-bucket", "INVENTORY_BUCKET", "bucket"), ("--project", "AR_PROJECT", "project")])
def test_another_destination_writes_nothing_and_names_both_values(
        root: Path, option: str, variable: str, recorded: str,
        capsys: pytest.CaptureFixture[str]) -> None:
    _write_record(root, _record(False))
    processes = _processes(root)
    destination = list(DESTINATION)
    destination[destination.index(option) + 1] = "elsewhere"

    assert _inventory(root, processes, destination) == 1

    assert processes.matching(["gcloud"]) == []
    out, err = capsys.readouterr()
    assert out == ""
    assert f"{variable} is 'elsewhere', and the build record's is {recorded!r}" in err


def test_a_tree_other_than_the_records_writes_nothing(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write_record(root, _record(False))
    processes = _processes(root, uncommitted=True)

    assert _inventory(root, processes) == 1

    assert processes.matching(["gcloud"]) == []
    assert "the tree is uncommitted, and the build record's was committed" in (
        capsys.readouterr().err)
