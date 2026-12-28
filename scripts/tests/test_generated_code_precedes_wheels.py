"""Every root target that builds a wheel makes generated code current first, read from
the rules `make` itself reads from the committed Makefile."""

from __future__ import annotations

import re
import subprocess

from release_components import REPO_ROOT

#: A wheel's build as a recipe writes it: here, or handed to a subproject's Makefile.
_BUILD = re.compile(r"\buv build\b|\$\(MAKE\)[^\n;&|]*DIST_DIR=")


def _rules() -> dict[str, tuple[set[str], str]]:
    """Each target's prerequisites and recipe, from make's own database."""

    printed = subprocess.run(
        ["make", "--print-data-base", "--no-builtin-rules", "--no-builtin-variables", "--question", "help"],
        cwd=REPO_ROOT, capture_output=True, text=True).stdout
    rules = {}
    for entry in printed.split("\n\n"):
        stated = [line for line in entry.splitlines() if not line.startswith("#")]
        if stated and (rule := re.match(r"([\w.-]+):(?!=)(.*)", stated[0])):
            rules[rule[1]] = (set(rule[2].split()), "\n".join(line for line in stated if line.startswith("\t")))
    return rules


def test_no_wheel_is_built_before_generated_code_is_current() -> None:
    rules = _rules()
    building = {target for target, (_, recipe) in rules.items() if _BUILD.search(recipe)}

    # Named by the target itself and not through another's prerequisites, so the order
    # holds when make runs them at once.
    assert {target for target in building if "generate-api-code" not in rules[target][0]} == set()
    assert {"dist-registry-client", "dist-arkhai-core-registry", "dist-domains", "dist-ci-kits"} <= building
