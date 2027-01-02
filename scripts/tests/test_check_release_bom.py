"""The bill-of-materials check, over records written to files, against real git in
a scratch repository holding the declarations they are held to."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from check_release_bom import check, main
from release_bom_fixtures import (
    DECLARATION,
    Repository,
    as_document,
    declared_components,
    digest,
    document,
    image,
    inventory,
    layout_2_record,
    serialize,
)


@pytest.fixture(autouse=True)
def _isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                       "GIT_AUTHOR_NAME": "fixture", "GIT_COMMITTER_NAME": "fixture",
                       "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
                       "GIT_COMMITTER_EMAIL": "fixture@example.invalid"}.items():
        monkeypatch.setenv(key, value)


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    return Repository(tmp_path / "repo")


def _written(repo: Repository, record: dict | bytes) -> Path:
    path = repo.root.parent / "release-bom.cdx.json"
    path.write_bytes(record if isinstance(record, bytes) else serialize(record))
    return path


def _record(repo: Repository, revision: str | None = None) -> bytes:
    point = revision or repo.head("main")
    return layout_2_record("1.0.0", point, declared_components(point, layout="2"))


def test_a_layout_2_record_of_its_declared_components_passes(repo: Repository) -> None:
    path = _written(repo, _record(repo))

    problems, summary = check(path, repo.root)

    assert problems == []
    assert summary == (f"{path} records marketplace 1.0.0 in layout 2, naming exactly the "
                       "release components the declaration at its source revision "
                       f"{repo.head('main')[:9]} declares")


def test_a_layout_1_record_is_held_to_its_declaration_too(repo: Repository) -> None:
    point = repo.head("main")
    components = [c for c in declared_components(point) if c["bom-ref"] != "binary/market"]

    problems, _ = check(_written(repo, document("1.0.0", point, components)), repo.root)

    assert problems == [f"it does not name binary/market, which the declaration at its source "
                        f"revision {point[:9]} declares"]


def test_a_record_is_held_to_its_own_revisions_declaration_not_the_checkouts(
        repo: Repository) -> None:
    record = _record(repo)
    repo.write({"manifests/release-components.json":
                json.dumps({**DECLARATION, "images": DECLARATION["images"][:1]}) + "\n"})
    repo.commit("a declaration changed after the build")

    assert check(_written(repo, record), repo.root)[0] == []


def test_a_record_naming_a_component_its_revision_did_not_declare_is_refused(
        repo: Repository) -> None:
    repo.write({"manifests/release-components.json":
                json.dumps({**DECLARATION, "images": DECLARATION["images"][:1]}) + "\n"})
    point = repo.commit("a declaration with one image")

    problems, _ = check(_written(repo, _record(repo, point)), repo.root)

    assert problems == [f"it names image/provisioning, which the declaration at its source "
                        f"revision {point[:9]} does not declare"]


def test_an_inventory_is_offered_as_a_record(repo: Repository, capsys) -> None:
    point = repo.head("main")
    path = _written(repo, inventory(point, declared_components(point, layout="2")))

    assert main([str(path)], root=repo.root) == 1

    assert capsys.readouterr() == ("", f"check-release-bom: {path}:\n"
                                       "  it is an inventory, not a record: its subject has no "
                                       "version; a release's record is derived from the "
                                       "inventory that ran by the record transform\n")


def test_a_records_source_revision_is_not_in_the_checkout(repo: Repository) -> None:
    absent = "f" * 40

    problems, _ = check(_written(repo, _record(repo, absent)), repo.root)

    assert problems == [f"the checkout lacks {absent}, the record's arkhai:source-revision, so "
                        "the declaration it was built from cannot be read; fetch it with "
                        f"`git fetch <remote> {absent}` and run the check again"]


def test_an_uncommitted_record_is_refused(repo: Repository) -> None:
    point = repo.head("main")
    record = layout_2_record("1.0.0", point, declared_components(point, layout="2"),
                             uncommitted=True)

    assert check(_written(repo, record), repo.root)[0] == [
        "it records an uncommitted build (arkhai:uncommitted = true), and an uncommitted "
        "build is never released"]


def test_a_committed_record_names_dirty_artifacts(repo: Repository, capsys) -> None:
    point = repo.head("main")
    record = as_document(_record(repo))
    for component in record["components"]:
        if component["bom-ref"] == "image/registry":
            component["purl"] += "-dirty"
        if component["bom-ref"] == "chart/chart":
            component["version"] += f"-dirty.g{point[:9]}"
    path = _written(repo, record)

    assert main([str(path)], root=repo.root) == 1

    out, err = capsys.readouterr()
    assert out == ""
    lines = err.splitlines()
    assert lines[0] == f"check-release-bom: {path}:"
    assert [line.split(":", 1)[0] for line in lines[1:]] == [
        "  chart/chart", "  image/registry"]
    assert all(line.endswith("(dirty-name)") for line in lines[1:])


def test_a_development_image_is_refused(repo: Repository) -> None:
    point = repo.head("main")
    record = as_document(_record(repo))
    record["components"].append(image("dev-env", digest("7"), point, kind="dev-image"))

    assert check(_written(repo, record), repo.root)[0] == [
        "it names dev-image/dev-env, a development image, which is not a release component"]


@pytest.mark.parametrize("value", [None, "sha256:short"])
def test_a_missing_or_malformed_inventory_digest_is_refused(repo: Repository, value) -> None:
    record = as_document(_record(repo))
    properties = record["metadata"]["component"]["properties"]
    if value is None:
        properties.pop()
    else:
        properties[-1]["value"] = value

    (problem,) = check(_written(repo, record), repo.root)[0]

    assert problem.startswith("arkhai:inventory: ")
    assert problem.endswith("(missing-field)" if value is None else "(value)")


def test_a_file_that_cannot_be_read_is_refused(repo: Repository) -> None:
    problems, _ = check(repo.root / "absent.json", repo.root)

    assert len(problems) == 1 and problems[0].startswith(f"cannot read {repo.root / 'absent.json'}")


def test_the_command_prints_one_ok_line(repo: Repository, capsys) -> None:
    path = _written(repo, _record(repo))

    assert main([str(path)], root=repo.root) == 0

    out, err = capsys.readouterr()
    assert (out.count("\n"), out.startswith("OK: "), err) == (1, True, "")
