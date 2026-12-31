"""The component's boundary, which `make check-architecture` does not read, as its source
and its project state it.

It depends on no package of this repository and names no concept of the marketplace, so it
can be lifted into a repository of its own as it stands; and only the check depends on
anything but the standard library, so code is generated before any environment is made. The
built wheel's side is `tests/integration/test_wheel.py`.
"""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path

import pytest

from tests.fixtures.boundary import CHECK, PACKAGE, files, market_terms, modules_loading_check, third_party_imports

COMPONENT = Path(__file__).resolve().parents[2]
SOURCE = COMPONENT / "src" / PACKAGE


def test_the_check_alone_imports_a_third_party_library() -> None:
    assert third_party_imports(SOURCE) == {CHECK: ["openapi_spec_validator"]}


def test_no_module_loads_the_check_as_it_is_imported() -> None:
    assert modules_loading_check(SOURCE) == []


@pytest.mark.parametrize("planted", [
    "import httpx\n", "from change_diff import merge_base\n", "def later():\n    import yaml\n",
    "from .. import another\n",
])
def test_a_planted_import_is_found_by_its_module(tmp_path: Path, planted: str) -> None:
    (tmp_path / "clean.py").write_text("import json\nfrom openapi_build.errors import Refused\n", encoding="utf-8")
    (tmp_path / "planted.py").write_text(planted, encoding="utf-8")

    assert list(third_party_imports(tmp_path)) == ["planted.py"]


@pytest.mark.parametrize("planted", [
    "from openapi_build.check import check\n", "from openapi_build import check\n", "import openapi_build.check\n",
    "if True:\n    from openapi_build import check\n",
])
def test_a_module_that_loads_the_check_is_found(tmp_path: Path, planted: str) -> None:
    (tmp_path / "clean.py").write_text("def later():\n    from openapi_build import check\n", encoding="utf-8")
    (tmp_path / "planted.py").write_text(planted, encoding="utf-8")

    assert modules_loading_check(tmp_path) == ["planted.py"]


def test_the_source_the_readme_and_the_project_name_no_market_concept() -> None:
    shown = [COMPONENT / "README.md", COMPONENT / "pyproject.toml"]

    assert market_terms(COMPONENT, [*files(SOURCE), *shown]) == {}


@pytest.mark.parametrize("planted", ["# A buyer's client.\n", 'KEY = "x-scm-operation"\n', "arkhai-core-registry\n"])
def test_a_planted_market_term_is_found(tmp_path: Path, planted: str) -> None:
    (tmp_path / "clean.py").write_text('# A website is no term.\nNAME = "arkhai-openapi-build"\n', encoding="utf-8")
    (tmp_path / "planted.py").write_text(planted, encoding="utf-8")

    assert list(market_terms(tmp_path, files(tmp_path))) == ["planted.py"]


def test_the_project_declares_the_checks_library_alone() -> None:
    project = tomllib.loads((COMPONENT / "pyproject.toml").read_text("utf-8"))["project"]

    assert [each.split(">")[0] for each in project["dependencies"]] == ["openapi-spec-validator"]
    assert "optional-dependencies" not in project


def test_the_locks_resolve_everything_from_the_public_index() -> None:
    for lock, own in ((COMPONENT / "uv.lock", {"editable": "."}),
                      (SOURCE / "class_generator" / "uv.lock", {"virtual": "."})):
        packages = tomllib.loads(lock.read_text("utf-8"))["package"]

        assert [package["source"] for package in packages if "registry" not in package["source"]] == [own]
        assert {package["source"].get("registry") for package in packages} == {None, "https://pypi.org/simple"}


def test_the_source_is_written_for_the_oldest_python_it_declares() -> None:
    for path in sorted(SOURCE.rglob("*.py")):
        ast.parse(path.read_text("utf-8"), feature_version=(3, 11))
