"""The repository's checks that walk its source answer the same with a package's
generated folder present and absent."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

import check_comment_hygiene
import check_environment_reads
import check_local_imports
import check_time_reads
from change_diff import merge_base
from change_diff_fixtures import change_repo, write
from test_architecture import Tree

PROJECT = "domains/dom/storefront"
SETTINGS = f"""[compare]
branch = "main"
release-tags = "v{{version}}"

[[services]]
name = "storefront"
specification = "{PROJECT}/src/dom_storefront/openapi.json"

[services.python-client]
folder = "{PROJECT}/src/dom_storefront/generated"
"""
#: What each check refuses in code written by hand: a wall-clock read, an environment
#: read, an undeclared internal import, a local import with no reason, and a reference to
#: a change's section, which is put together so that this file holds none.
OFFENDING = """import os
import time

import core_carrier

STAMP = time.time()
HOST = os.environ["HOST"]


def f():
    import json
    return json  # as {reference} says
""".format(reference="section" + " 9.9")


def _architecture(root: Path) -> list[object]:
    return [(finding.rule, finding.message) for finding in Tree(root).findings()]


def _time(root: Path) -> list[object]:
    return [finding.render() for finding in check_time_reads.check(root)[0]]


def _environment(root: Path) -> list[object]:
    return list(check_environment_reads.check(root, scope={PROJECT: frozenset()}, exempt={})[1])


def _comments(root: Path) -> list[object]:
    return list(check_comment_hygiene.change_history_matches(root))


@pytest.mark.parametrize("answer", [_architecture, _time, _environment, _comments])
def test_a_check_of_the_source_ignores_a_generated_folder(tmp_path: Path, answer: Callable[[Path], list[object]]) -> None:
    tree = Tree(tmp_path)
    tree.project("core", "core-carrier")
    tree.project(PROJECT, "dom-storefront")
    write(tmp_path, "openapi-build.toml", SETTINGS)
    package = tmp_path / PROJECT / "src" / "dom_storefront"
    absent = answer(tmp_path)

    write(package, "generated/client.py", OFFENDING)
    assert answer(tmp_path) == absent

    write(package, "client.py", OFFENDING)
    assert answer(tmp_path) != absent


def test_the_local_import_check_ignores_a_generated_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = change_repo(tmp_path, monkeypatch, {"src/pkg/__init__.py": "", ".gitignore": "generated/\n"})
    base = merge_base(repo, "dev")

    write(repo, "src/pkg/generated/client.py", OFFENDING)
    assert check_local_imports.problems(repo, base) == []

    write(repo, "src/pkg/client.py", OFFENDING)
    assert check_local_imports.problems(repo, base) != []
