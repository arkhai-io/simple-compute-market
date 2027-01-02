"""Every distribution is one import package under src/ and installs editable."""

from __future__ import annotations

import importlib.util
import subprocess
import zipfile
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "check_project_layout", Path(__file__).resolve().parents[1] / "check_project_layout.py"
)
assert _SPEC and _SPEC.loader
checker = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(checker)

HATCH = '[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n'


def _project(root: Path, path: str, body: str, package: str | None = "pkg") -> Path:
    project = root / path
    project.mkdir(parents=True)
    (project / "pyproject.toml").write_text(
        f'[project]\nname = "{path.replace("/", "-")}"\nversion = "0.1.0"\n\n' + body, "utf-8"
    )
    if package:
        (project / "src" / package).mkdir(parents=True)
        (project / "src" / package / "__init__.py").write_text("", "utf-8")
    return project


def _generated(root: Path, *folders: str) -> None:
    """Settings under which the build generates a client into each folder."""

    (root / "openapi-build.toml").write_text(
        '[compare]\nbranch = "main"\nrelease-tags = "v{version}"\n' + "".join(
            f'\n[[services]]\nname = "s{number}"\nspecification = "s{number}.json"\n'
            f'[services.python-client]\nfolder = "{folder}"\n' for number, folder in enumerate(folders)), "utf-8")


CONFORMING = HATCH + '\n[tool.hatch.build.targets.wheel]\npackages = ["src/pkg"]\n'


def test_a_conforming_project_passes(tmp_path):
    _project(tmp_path, "kit/a", CONFORMING)

    assert checker.problems(tmp_path) == []


def test_a_wheel_names_each_folder_generated_into_its_package(tmp_path):
    _project(tmp_path, "kit/a", CONFORMING + 'artifacts = ["src/pkg/generated/", "src/pkg/remote/client/"]\n')
    _generated(tmp_path, "kit/a/src/pkg/remote/client", "kit/a/src/pkg/generated", "kit/a/tests/client")

    assert checker.problems(tmp_path) == []


@pytest.mark.parametrize("artifacts", ['["src/pkg/generated/", "src/pkg/data/"]', '["src/pkg/generated/", "generated/"]'])
def test_any_other_artifact_is_refused(tmp_path, artifacts):
    _project(tmp_path, "a", CONFORMING + f"artifacts = {artifacts}\n")
    _generated(tmp_path, "a/src/pkg/generated")

    assert checker.problems(tmp_path) == [
        'a: the wheel target must be exactly packages = ["src/<package>"] (also sets artifacts)'
    ]


@pytest.mark.parametrize("artifacts", ['["src/pkg/generated/"]', '[]'])
def test_a_wheel_nothing_is_generated_into_names_no_artifact(tmp_path, artifacts):
    _project(tmp_path, "a", CONFORMING + f"artifacts = {artifacts}\n")

    assert checker.problems(tmp_path) == [
        'a: the wheel target must be exactly packages = ["src/<package>"] (also sets artifacts)'
    ]


@pytest.mark.parametrize("artifacts", ["", "artifacts = []\n", 'artifacts = ["src/pkg/generated/"]\n'])
def test_a_wheel_that_leaves_out_generated_code_is_refused(tmp_path, artifacts):
    _project(tmp_path, "client", CONFORMING + artifacts)
    _generated(tmp_path, "client/src/pkg/generated", "client/src/pkg/other")

    assert checker.problems(tmp_path) == [
        'client: its wheel leaves out its generated code; '
        'set artifacts = ["src/pkg/generated/", "src/pkg/other/"]'
    ]


def test_a_wheel_laid_out_so_carries_generated_code_git_ignores(tmp_path):
    project = _project(tmp_path / "tree", "client", CONFORMING + 'artifacts = ["src/pkg/generated/"]\n')
    (project / "src/pkg/generated/models").mkdir(parents=True)
    (project / "src/pkg/generated/models/item.py").write_text("", "utf-8")
    (project / "src/pkg/generated/stamp.json").write_text("{}", "utf-8")
    (tmp_path / "tree/.gitignore").write_text("generated/\n", "utf-8")
    # Hatchling reads the ignore file of the repository it finds itself in.
    subprocess.run(["git", "init", "-q", str(tmp_path / "tree")], check=True)

    subprocess.run(["uv", "build", "--wheel", "--out-dir", str(tmp_path)], cwd=project, check=True, capture_output=True)

    (wheel,) = tmp_path.glob("*.whl")
    assert {name for name in zipfile.ZipFile(wheel).namelist() if name.startswith("pkg/generated/")} == {
        "pkg/generated/models/item.py", "pkg/generated/stamp.json"}


@pytest.mark.parametrize("declared", [
    'dependencies = ["arkhai-openapi-build>=0.1,<0.2"]\n',
    '[project.optional-dependencies]\nbuild = ["Arkhai_OpenAPI.Build"]\n',
    '[dependency-groups]\ndev = [{ include-group = "x" }, "arkhai-openapi-build[extra]"]\nx = []\n',
    '[tool.uv]\ndev-dependencies = ["arkhai-openapi-build"]\n',
    '[build-system]\nrequires = ["hatchling", "arkhai-openapi-build"]\nbuild-backend = "hatchling.build"\n',
])
def test_a_project_that_declares_the_build_tool_is_refused(tmp_path, declared):
    (tmp_path / "service").mkdir()
    (tmp_path / "service/pyproject.toml").write_text(f'[project]\nname = "service"\nversion = "0"\n{declared}', "utf-8")

    assert checker.build_tool_problems(tmp_path) == [
        "service: declares arkhai-openapi-build, which no project depends on"]


@pytest.mark.parametrize("text", [
    "import openapi_build\n", "import json, openapi_build.settings as s\n", "from openapi_build.cli import main\n",
    "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from openapi_build import settings\n",
    "def f():\n    from openapi_build import cli\n",
    "try:\n    import openapi_build\nexcept ImportError:\n    openapi_build = None\n",
])
@pytest.mark.parametrize("module", ["src/pkg/a.py", "tests/unit/test_a.py"])
def test_a_project_that_imports_the_build_tool_is_refused(tmp_path, text, module):
    project = _project(tmp_path, "service", CONFORMING)
    (project / module).parent.mkdir(parents=True, exist_ok=True)
    (project / module).write_text(text, "utf-8")

    assert checker.problems(tmp_path) == [f"service: {module} imports openapi_build, which no project depends on"]


def test_the_build_tool_itself_and_a_mere_mention_of_it_are_admitted(tmp_path):
    tool = _project(tmp_path, "tools/openapi-build", CONFORMING, package="pkg")
    (tool / "src/pkg/a.py").write_text("import openapi_build\n", "utf-8")
    service = _project(tmp_path, "service", CONFORMING.replace(
        'requires = ["hatchling"]', 'requires = ["hatchling", "arkhai-openapi-build-notes"]'))
    (service / "src/pkg/a.py").write_text('"""openapi_build wrote it."""\nfrom . import openapi_build_notes\n', "utf-8")

    assert checker.problems(tmp_path) == []


def test_a_directory_mapped_package_is_refused(tmp_path):
    _project(tmp_path, "domains/buyer", HATCH + '\n[tool.hatch.build.targets.wheel]\ninclude = ["/*.py"]\n\n'
             '[tool.hatch.build.targets.wheel.sources]\n"" = "domains/buyer/"\n', package=None)

    assert checker.problems(tmp_path) == [
        'domains/buyer: the wheel target must be exactly packages = ["src/<package>"] (also sets include, sources)'
    ]


def test_several_packages_or_another_backend_are_refused(tmp_path):
    _project(tmp_path, "a", HATCH + '\n[tool.hatch.build.targets.wheel]\npackages = ["src/pkg", "src/other"]\n')
    _project(tmp_path, "b", '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n')

    assert checker.problems(tmp_path) == [
        'a: the wheel target must be exactly packages = ["src/<package>"]',
        "b: builds with setuptools.build_meta; use hatchling",
    ]


def test_a_named_package_must_exist(tmp_path):
    _project(tmp_path, "a", CONFORMING, package="elsewhere")

    assert checker.problems(tmp_path) == ["a: src/pkg is not a package"]


def test_force_include_is_refused(tmp_path):
    _project(tmp_path, "a", CONFORMING + 'force-include = { "src/pkg/py.typed" = "pkg/py.typed" }\n')

    assert checker.problems(tmp_path) == [
        'a: the wheel target must be exactly packages = ["src/<package>"] (also sets force-include)'
    ]


def test_uv_settings_that_restate_the_layout_are_refused(tmp_path):
    _project(tmp_path, "a", CONFORMING + '\n[tool.uv]\nfind-links = ["../.dist"]\ncache-keys = [{ file = "*.py" }]\n'
             '\n[tool.uv.sources]\nsibling = { path = "../sibling", editable = true }\ntorch = { index = "cpu" }\n')

    assert checker.problems(tmp_path) == [
        "a: declares [tool.uv] find-links",
        "a: declares [tool.uv] cache-keys",
        "a: resolves sibling from the path ../sibling; use the wheelhouse",
    ]


def test_a_virtual_project_is_outside_the_wheel_rule(tmp_path):
    _project(tmp_path, "iac", "[tool.uv]\npackage = false\n", package=None)

    assert checker.problems(tmp_path) == []


def test_disabling_editable_installs_is_refused(tmp_path):
    _project(tmp_path, "kit/a", CONFORMING)
    (tmp_path / "kit/a/Makefile").write_text("export UV_NO_EDITABLE := 1\n# UV_NO_EDITABLE in a comment\n", "utf-8")
    (tmp_path / ".github/workflows").mkdir(parents=True)
    (tmp_path / ".github/workflows/tests.yml").write_text("matrix: { no_editable: true }\n", "utf-8")

    assert checker.problems(tmp_path) == [
        "kit/a/Makefile:1: disables editable installs",
        ".github/workflows/tests.yml:1: disables editable installs",
    ]


def test_settings_that_cannot_be_read_are_a_problem(tmp_path, capsys):
    (tmp_path / "openapi-build.toml").write_text("[compare]\n", "utf-8")

    assert checker.main(tmp_path) == 1
    assert "openapi-build.toml: compare states no release-tags" in capsys.readouterr().out


def test_the_current_tree_passes():
    assert checker.problems() == []
