"""The OpenSpec command's status, as the repository's scripts read it, through a
stand-in at the subprocess boundary."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from openspec_command import OpenSpecRefused, artifact_files
from openspec_stand_in import put, write_command

_NO_LIST = "printed no `artifactPaths.proposal.existingOutputPaths` list of paths"


def _command(root: Path, body: str) -> None:
    write_command(root, f"import json, sys\n{body}\n")


def test_the_artifacts_files_are_the_ones_status_lists(tmp_path: Path) -> None:
    _command(tmp_path, (
        "assert sys.argv[1:] == ['status', '--change', 'shape-bounds', '--json']\n"
        "print(json.dumps({'artifactPaths': {"
        "'proposal': {'existingOutputPaths': ['/elsewhere/intent.md', 'relative/intent.md']},"
        " 'other': {'existingOutputPaths': ['other.md']}}}))"))

    assert artifact_files(tmp_path, "shape-bounds", "proposal") == (
        Path("/elsewhere/intent.md"), tmp_path / "relative/intent.md")


def test_an_artifact_with_no_file_yet_has_none(tmp_path: Path) -> None:
    put(tmp_path, "intent.md")

    assert artifact_files(tmp_path, "shape-bounds", "proposal") == ()


def test_the_command_runs_in_the_checkout_it_asks_about(tmp_path: Path) -> None:
    put(tmp_path, "intent.md")
    (tmp_path / "openspec/changes/shape-bounds").mkdir(parents=True)
    (tmp_path / "openspec/changes/shape-bounds/intent.md").write_text("x", "utf-8")

    assert artifact_files(tmp_path, "shape-bounds", "proposal") == (
        tmp_path / "openspec/changes/shape-bounds/intent.md",)


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("sys.exit(\"Error: Change 'shape-bounds' not found\")",
         "exited 1: Error: Change 'shape-bounds' not found"),
        ("print('not json')", "printed no JSON object"),
        ("print(json.dumps({'artifactPaths': {'other': {'existingOutputPaths': []}}}))",
         _NO_LIST),
        ("print(json.dumps({'artifactPaths': {'proposal': {'existingOutputPaths': ['']}}}))",
         _NO_LIST),
        ("print(json.dumps({'artifactPaths': {'proposal': {'outputPath': 'intent.md'}}}))",
         _NO_LIST),
        ("print(json.dumps([]))", _NO_LIST),
    ],
    ids=["refused", "no-json", "no-artifact", "an-empty-path", "no-file-list",
         "not-an-object"],
)
def test_a_status_without_the_artifacts_files_is_refused(tmp_path: Path, body: str,
                                                          reason: str) -> None:
    _command(tmp_path, body)

    with pytest.raises(OpenSpecRefused, match=re.escape(reason)):
        artifact_files(tmp_path, "shape-bounds", "proposal")


def test_a_command_given_is_run_in_the_pinned_ones_place(tmp_path: Path) -> None:
    root = tmp_path / "checkout"
    root.mkdir()
    command = write_command(tmp_path / "elsewhere", (
        "import json\nprint(json.dumps({'artifactPaths': {'proposal': "
        "{'existingOutputPaths': ['/given/intent.md']}}}))\n"))

    assert artifact_files(root, "shape-bounds", "proposal", command) == (
        Path("/given/intent.md"),)


def test_a_command_that_cannot_run_is_refused(tmp_path: Path) -> None:
    with pytest.raises(OpenSpecRefused, match="cannot run"):
        artifact_files(tmp_path, "shape-bounds", "proposal")
