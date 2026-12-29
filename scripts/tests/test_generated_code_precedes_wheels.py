"""A root target that builds a wheel carrying generated code makes that code current first,
read from the rules `make` itself reads from the committed Makefile."""

from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import PurePosixPath

from release_components import REPO_ROOT
from uv_project import projects

#: The directory whose wheels a recipe builds: here, or through a subproject's Makefile.
_BUILD = re.compile(r"cd ([\w./-]+) && (?:uv build|\$\(MAKE\)[^\n;&|]*DIST_DIR=)"
                    r"|\$\(MAKE\) -C ([\w./-]+) [^\n;&|]*DIST_DIR=")


def _rules() -> dict[str, tuple[set[str], str]]:
    """Each target's prerequisites and recipe, from make's own database."""

    printed = subprocess.run(
        ["make", "--print-data-base", "--no-builtin-rules", "--no-builtin-variables", "--question", "help"],
        cwd=REPO_ROOT, capture_output=True, text=True).stdout
    rules = {}
    for entry in printed.split("\n\n"):
        stated = [line for line in entry.splitlines() if not line.startswith("#")]
        if stated and (rule := re.match(r"(\w[\w.-]*):(?!=)(.*)", stated[0])):
            rules[rule[1]] = (set(rule[2].split()), "\n".join(line for line in stated if line.startswith("\t")))
    return rules


def _carrying_generated_code() -> set[PurePosixPath]:
    """Each project whose wheel packages a `generated/` folder, which Git ignores."""

    carrying = set()
    for project in projects(REPO_ROOT):
        stated = tomllib.loads((project / "pyproject.toml").read_text("utf-8"))
        wheel = stated.get("tool", {}).get("hatch", {}).get("build", {}).get("targets", {}).get("wheel", {})
        if any(PurePosixPath(artifact).name == "generated" for artifact in wheel.get("artifacts", ())):
            carrying.add(PurePosixPath(project.relative_to(REPO_ROOT).as_posix()))
    return carrying


def test_no_wheel_is_built_before_the_generated_code_it_carries_is_current() -> None:
    rules = _rules()
    built = {target: PurePosixPath(found[1] or found[2])
             for target, (_, recipe) in rules.items() if (found := _BUILD.search(recipe))}
    carrying = _carrying_generated_code()
    needed = set()
    for project in carrying:
        # The project's own directory, or the nearest above it a target builds wheels in.
        nearest = next(each for each in (project, *project.parents) if each in built.values())
        needed |= {target for target, directory in built.items() if directory == nearest}

    assert {PurePosixPath("core/registry"), PurePosixPath("core/registry-client")} <= carrying
    # Named by the target itself and not through another's prerequisites, so the order
    # holds when make runs them at once.
    assert {target for target, (prerequisites, _) in rules.items() if "generate-api-code" in prerequisites} == needed
