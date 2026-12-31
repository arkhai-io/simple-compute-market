"""No image holds a code generator, the build tool that runs them, or a runtime only a
generator needs: what an image installs is a project's lock, and what else it holds its
Dockerfile names."""

from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path

import pytest

from api_specifications import ROOT
from uv_project import declared_distribution, locked_projects, normalise

GENERATORS = {"arkhai-openapi-build", "datamodel-code-generator", "openapi-generator", "openapi-generator-cli"}
#: The build tool, and the locked project of the class generator it runs, which no image installs.
GENERATOR_PROJECTS = {"tools/openapi-build", "tools/openapi-build/src/openapi_build/class_generator"}
_NAMED = re.compile(
    r"datamodel-code(?:gen|-generator)|openapi-generator|openapi_generator|openapi[-_]build"
    r"|\b(?:open)?jdk\b|\bjre\b|\bjava\b|temurin|openjdk|default-jre", re.IGNORECASE)


def _installed_groups(dockerfile: Path) -> set[str]:
    """The dependency groups a project's Dockerfile installs: those it names, and `dev`,
    which uv installs unless it is told not to."""

    if not dockerfile.is_file():
        return set()
    commands = dockerfile.read_text("utf-8").replace("\\\n", " ").splitlines()
    installs = [command for command in commands
                if not command.lstrip().startswith("#") and re.search(r"uv_project\.py image|\buv (?:sync|run)\b", command)]
    groups = {group for command in installs for group in re.findall(r"--group[ =](\S+)", command)}
    return groups | {"dev" for command in installs if "--no-dev" not in command}


def _runtime_dependencies(project: Path) -> set[str]:
    """What the lock installs of a project with every extra, and of its dependency groups
    those its Dockerfile does."""

    packages: dict[str, list[dict]] = {}
    for package in tomllib.loads((project / "uv.lock").read_text("utf-8"))["package"]:
        packages.setdefault(package["name"], []).append(package)
    own, groups = normalise(declared_distribution(project)[0]), _installed_groups(project / "Dockerfile")
    reached, pending = set(), [own]
    for package in packages.get(own, []):
        for name, group in package.get("dev-dependencies", {}).items():
            pending += [dependency["name"] for dependency in group if name in groups]
    while pending:
        if (name := pending.pop()) not in reached:
            reached.add(name)
            for package in packages.get(name, []):
                needed = [package.get("dependencies", []), *package.get("optional-dependencies", {}).values()]
                pending += [dependency["name"] for group in needed for dependency in group]
    return reached


def projects_installing_a_generator(root: Path) -> list[str]:
    installing = []
    for project in locked_projects(root):
        name = project.relative_to(root).as_posix()
        if name not in GENERATOR_PROJECTS and (held := _runtime_dependencies(project) & GENERATORS):
            installing.append(f"{name}: installs {', '.join(sorted(held))}")
    return installing


def dockerfiles_naming_a_generator(root: Path, dockerfiles: list[str]) -> list[str]:
    return [f"{path}:{number}: {match.group()}"
            for path in dockerfiles
            for number, line in enumerate((root / path).read_text("utf-8").splitlines(), 1)
            if not line.lstrip().startswith("#") and (match := _NAMED.search(line))]


def test_no_project_installs_a_generator_at_run_time() -> None:
    assert projects_installing_a_generator(ROOT) == []


def test_no_dockerfile_names_a_generator_or_a_java_runtime() -> None:
    dockerfiles = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "--", "*Dockerfile", "*Dockerfile.*"],
        cwd=ROOT, check=True, capture_output=True, text=True).stdout.split()

    assert "core/registry/Dockerfile" in dockerfiles
    assert dockerfiles_naming_a_generator(ROOT, dockerfiles) == []


@pytest.mark.parametrize("generator", sorted(GENERATORS))
def test_a_generator_beneath_a_service_is_found_and_one_it_develops_with_is_not(tmp_path: Path, generator: str) -> None:
    project = tmp_path / "core/registry"
    project.mkdir(parents=True)
    (project / "pyproject.toml").write_text((ROOT / "core/registry/pyproject.toml").read_text("utf-8"), encoding="utf-8")
    lock = (ROOT / "core/registry/uv.lock").read_text("utf-8")
    beneath = 'name = "fastapi"\n'
    assert lock.count(beneath) == 1
    locked = f'{lock}\n[[package]]\nname = "{generator}"\nversion = "1.0.0"\n'

    (project / "uv.lock").write_text(locked, encoding="utf-8")
    assert projects_installing_a_generator(tmp_path) == []

    before, after = locked.split(beneath)
    (project / "uv.lock").write_text(
        before + beneath + after.replace("dependencies = [\n", f'dependencies = [\n    {{ name = "{generator}" }},\n', 1),
        encoding="utf-8")
    assert projects_installing_a_generator(tmp_path) == [f"core/registry: installs {generator}"]


@pytest.mark.parametrize(("options", "installed"), [
    ("--no-dev", False), ("", True), ("--no-dev \\\n    --group dev", True), ("--no-dev --group freeze", False)])
def test_a_generator_in_a_group_the_dockerfile_installs_is_found(tmp_path: Path, options: str, installed: bool) -> None:
    project = tmp_path / "core/registry"
    project.mkdir(parents=True)
    (project / "pyproject.toml").write_text((ROOT / "core/registry/pyproject.toml").read_text("utf-8"), encoding="utf-8")
    lock, group = (ROOT / "core/registry/uv.lock").read_text("utf-8"), "[package.dev-dependencies]\ndev = [\n"
    assert lock.count(group) == 1
    (project / "uv.lock").write_text(
        lock.replace(group, f'{group}    {{ name = "datamodel-code-generator" }},\n'), encoding="utf-8")
    (project / "Dockerfile").write_text(
        f"FROM python\nRUN python3 /scripts/uv_project.py image --project /app -- {options}\n", encoding="utf-8")

    assert bool(projects_installing_a_generator(tmp_path)) is installed


@pytest.mark.parametrize("line", [
    "RUN apt-get install -y default-jre-headless",
    "RUN apt-get install -y openjdk-21-jre",
    "FROM eclipse-temurin:21-jre AS builder",
    "COPY --from=java /opt/java /opt/java",
    "RUN pip install datamodel-code-generator",
    "COPY tools/openapi-build /repo/tools/openapi-build",
    "RUN python -m openapi_build generate",
    "ADD https://example.invalid/openapi-generator-cli.jar /opt/",
])
def test_a_dockerfile_naming_one_in_any_stage_is_found(tmp_path: Path, line: str) -> None:
    text = (ROOT / "core/registry/Dockerfile").read_text("utf-8")
    first, rest = text.split("\n", 1)
    (tmp_path / "Dockerfile").write_text(f"{first}\n{line}\n{rest}", encoding="utf-8")

    (found,) = dockerfiles_naming_a_generator(tmp_path, ["Dockerfile"])
    assert found.startswith("Dockerfile:2: ")
