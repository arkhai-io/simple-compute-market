"""Fail if a project departs from the repository's one project layout.

Every repository distribution builds its wheel from exactly one import
package at `src/<package>` with hatchling, and every project environment
installs it editable. This check rejects:

- a distribution whose wheel target is anything but
  `packages = ["src/<package>"]` naming a package that exists, or that
  remaps, includes, or excludes files through other build settings. One more
  entry stands beside it, `artifacts`, exactly where `openapi-build.toml` puts
  generated code in the project's source, naming each of its folders: Git ignores
  them, and hatchling leaves out what Git ignores;
- a project that declares the build tool, `tools/openapi-build`, as a dependency, or
  imports it. What a project shares with the tool is the files it reads and writes;
- a `[tool.uv]` `find-links` declaration or `cache-keys` list;
- a `[tool.uv.sources]` entry that names a path;
- `UV_NO_EDITABLE`, `--no-editable`, or `no_editable` in a Makefile, shell
  script, or CI workflow.

A virtual project (`[tool.uv] package = false`) builds no wheel, so the wheel
rule does not reach it. Dockerfiles are not scanned for editability: an image
installs its project's own wheel, which is not an editable install.

Rules: docs/guidance/engineering/packaging-python.md, with packaging-uv.md and
packaging-hatchling.md beside it.
Conventions: docs/guidance/repository/project-layout.md and wheelhouse.md beside it.
"""

from __future__ import annotations

import ast
import json
import re
import sys
import tomllib
from collections.abc import Iterable, Iterator
from pathlib import Path

from api_specifications import Refused, generated_folders
from uv_project import normalise

ROOT = Path(__file__).resolve().parents[1]
SKIPPED_DIRS = {".venv", "node_modules", "openspec", ".git"}
_PACKAGE = re.compile(r"src/([A-Za-z_][A-Za-z0-9_]*)")
_REQUIREMENT = re.compile(r"[A-Za-z0-9._-]+")
BUILD_TOOL = Path("tools/openapi-build")
BUILD_TOOL_DISTRIBUTION = "arkhai-openapi-build"
BUILD_TOOL_PACKAGE = "openapi_build"
_EDITABLE_OFF = re.compile(r"UV_NO_EDITABLE|--no-editable|\bno_editable\b")


def _files(root: Path, pattern: str) -> list[Path]:
    return sorted(
        path for path in root.rglob(pattern)
        if path.is_file() and not SKIPPED_DIRS & set(path.relative_to(root).parts)
    )


def pyproject_problems(pyproject: Path, root: Path, generated: Iterable[Path] = ()) -> list[str]:
    where = pyproject.parent.relative_to(root)
    declared = tomllib.loads(pyproject.read_text("utf-8"))
    if "project" not in declared:
        return []
    tool = declared.get("tool", {})
    uv = tool.get("uv", {})
    problems = []
    for key in ("find-links", "cache-keys"):
        if key in uv:
            problems.append(f"{where}: declares [tool.uv] {key}")
    for name, source in (uv.get("sources") or {}).items():
        for entry in source if isinstance(source, list) else [source]:
            if isinstance(entry, dict) and "path" in entry:
                problems.append(f"{where}: resolves {name} from the path {entry['path']}; use the wheelhouse")
    if uv.get("package") is False:
        return problems
    backend = declared.get("build-system", {}).get("build-backend", "")
    if not backend.startswith("hatchling"):
        problems.append(f"{where}: builds with {backend or 'no backend'}; use hatchling")
        return problems
    build = tool.get("hatch", {}).get("build", {})
    target = build.get("targets", {}).get("wheel", {})
    extra = sorted(k for k in build if k != "targets") + sorted(k for k in target if k != "packages")
    packages = target.get("packages", [])
    expected = [f"{folder.relative_to(pyproject.parent).as_posix()}/" for folder in generated
                if folder.is_relative_to(pyproject.parent / "src")]
    stated = target.get("artifacts", [])
    if expected and sorted(stated) == sorted(expected):
        extra.remove("artifacts")
    elif set(expected) - set(stated):
        problems.append(f"{where}: its wheel leaves out its generated code; set artifacts = {json.dumps(expected)}")
        if set(stated) < set(expected) and "artifacts" in extra:
            extra.remove("artifacts")
    if extra or not (len(packages) == 1 and _PACKAGE.fullmatch(packages[0])):
        problems.append(
            f"{where}: the wheel target must be exactly packages = [\"src/<package>\"]"
            + (f" (also sets {', '.join(extra)})" if extra else "")
        )
    elif wheel_package(pyproject.parent, declared) is None:
        problems.append(f"{where}: {packages[0]} is not a package")
    return problems


def wheel_package(project: Path, declared: dict) -> str | None:
    """The one import package a distribution's wheel builds, or None.

    The wheel target must name exactly one ``src/<package>`` and that
    directory must be a package. The architecture check reads projects
    through this same rule, so the two checks cannot disagree about which
    projects can be read.
    """
    target = declared.get("tool", {}).get("hatch", {}).get("build", {}).get("targets", {}).get("wheel", {})
    packages = target.get("packages", [])
    match = _PACKAGE.fullmatch(packages[0]) if len(packages) == 1 else None
    if not match or not (project / packages[0] / "__init__.py").is_file():
        return None
    return match.group(1)


def editable_problems(root: Path) -> list[str]:
    sources = _files(root, "Makefile") + _files(root, "*.mk") + _files(root, "*.sh") + [
        p for p in _files(root, "*.yml") if p.relative_to(root).parts[:2] == (".github", "workflows")
    ]
    problems = []
    for path in sources:
        for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
            if not line.lstrip().startswith("#") and _EDITABLE_OFF.search(line):
                problems.append(f"{path.relative_to(root)}:{number}: disables editable installs")
    return problems


def _requirements(declared: dict) -> Iterator[str]:
    """Every requirement a project states: its own, each extra's, each group's and its
    build's."""

    project = declared.get("project", {})
    lists = [project.get("dependencies", []), *project.get("optional-dependencies", {}).values(),
             *declared.get("dependency-groups", {}).values(), declared.get("build-system", {}).get("requires", []),
             declared.get("tool", {}).get("uv", {}).get("dev-dependencies", [])]
    return (each for stated in lists for each in stated if isinstance(each, str))


def _imports_build_tool(module: Path) -> bool:
    text = module.read_text("utf-8")
    if BUILD_TOOL_PACKAGE not in text:
        return False
    names = [name for node in ast.walk(ast.parse(text)) for name in (
        [alias.name for alias in node.names] if isinstance(node, ast.Import)
        else [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else [])]
    return any(name.partition(".")[0] == BUILD_TOOL_PACKAGE for name in names)


def build_tool_problems(root: Path) -> list[str]:
    """Each project but the build tool that depends on it."""

    projects = [path.parent for path in _files(root, "pyproject.toml")]
    problems = []
    for project in projects:
        where = project.relative_to(root)
        if where.is_relative_to(BUILD_TOOL):
            continue
        declared = tomllib.loads((project / "pyproject.toml").read_text("utf-8"))
        if any(normalise(name.group()) == BUILD_TOOL_DISTRIBUTION
               for each in _requirements(declared) if (name := _REQUIREMENT.match(each.strip()))):
            problems.append(f"{where}: declares {BUILD_TOOL_DISTRIBUTION}, which no project depends on")
        beneath = [other for other in projects if other != project and other.is_relative_to(project)]
        for module in _files(project, "*.py"):
            if not any(module.is_relative_to(other) for other in beneath) and _imports_build_tool(module):
                problems.append(f"{where}: {module.relative_to(project)} imports {BUILD_TOOL_PACKAGE}, "
                                "which no project depends on")
    return problems


def problems(root: Path = ROOT) -> list[str]:
    generated = generated_folders(root)
    found = []
    for pyproject in _files(root, "pyproject.toml"):
        found += pyproject_problems(pyproject, root, generated)
    return found + build_tool_problems(root) + editable_problems(root)


def main(root: Path = ROOT) -> int:
    try:
        found = problems(root)
    except Refused as exc:
        found = [str(exc)]
    for problem in found:
        print(problem)
    if found:
        print(f"\n{len(found)} project layout problem(s). See docs/guidance/repository/packaging-checks.md.")
        return 1
    print("OK: every distribution is one package under src/ and installs editable.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
