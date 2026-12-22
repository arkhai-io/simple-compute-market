"""Every `docker build` in the repository's Makefiles pins what it builds and pushes.

Each build states `--platform=<the profile's one platform>`, `--provenance=false` and
`--sbom=false`: without the platform BuildKit builds for the machine running it, so
an arm64 host would write images the amd64 cluster cannot run and nothing would
refuse them; without the other two, BuildKit under Docker's containerd image store
attaches attestations, so an image's pushed artifact is an index rather than an
image manifest, its form set by the builder's Docker setup. The market binary's
`--output type=local` build is held too: its platform decides the binary's, and an
attestation would land in its output directory. The Makefiles are read as text, so
a target no build reaches yet is held as well.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from release_bom import PROFILE
from release_components import REPO_ROOT

(PLATFORM,) = PROFILE.platforms
FLAGS = (f"--platform={PLATFORM}", "--provenance=false", "--sbom=false")
# A build's own words run to the next command on its line.
_BUILD = re.compile(r"\bdocker (?:buildx )?build\b([^;&|]*)")


def makefiles() -> list[Path]:
    """Every Makefile the repository tracks."""
    listed = subprocess.run(["git", "ls-files", "-z", "--", "*Makefile", "*.mk"],
                            cwd=REPO_ROOT, capture_output=True, text=True, check=True).stdout
    return [REPO_ROOT / name for name in listed.split("\0")
            if Path(name).name == "Makefile" or name.endswith(".mk")]


def builds(text: str) -> list[str]:
    """Each `docker build` command in a Makefile's text, its continued lines joined
    and its comments dropped."""
    joined = re.sub(r"\\\n\s*", " ", text)
    return [match.group(0).strip() for line in joined.splitlines()
            if not line.lstrip().startswith("#") for match in _BUILD.finditer(line)]


def unpinned(command: str) -> list[str]:
    """What `command` lacks of the pinned flags, and any other platform it names."""
    words = command.split()
    problems = [f"no {flag}" for flag in FLAGS if flag not in words]
    problems += [f"{word}, not {FLAGS[0]}" for word in words
                 if word.startswith("--platform") and word != FLAGS[0]]
    return problems


def test_every_docker_build_in_a_makefile_pins_its_platform_and_attestations() -> None:
    found: list[str] = []
    problems: list[str] = []
    for makefile in makefiles():
        for command in builds(makefile.read_text(encoding="utf-8")):
            found.append(command)
            problems += [f"{makefile.relative_to(REPO_ROOT)}: `{command}`: {problem}"
                         for problem in unpinned(command)]

    assert found, "no Makefile holds a docker build, so this test reads none"
    assert problems == []


@pytest.mark.parametrize(("text", "expected"), [
    ("build:\n\tdocker build -t arkhai:x .\n",
     [f"no {flag}" for flag in FLAGS]),
    ("build:\n\tdocker build --platform=linux/amd64 \\\n\t\t--provenance=false -t x .\n",
     ["no --sbom=false"]),
    ("build:\n\tdigest=$$(d) && docker buildx build --platform=linux/arm64 "
     "--provenance=false --sbom=false -t x .\n",
     [f"no {FLAGS[0]}", f"--platform=linux/arm64, not {FLAGS[0]}"]),
], ids=["bare", "continued", "buildx-other-platform"])
def test_a_build_missing_a_flag_is_named(text: str, expected: list[str]) -> None:
    (command,) = builds(text)

    assert unpinned(command) == expected


def test_a_commented_build_and_the_command_after_a_build_are_not_read() -> None:
    text = ("# docker build -t arkhai:x .\n"
            "build:\n\tdocker build --platform=linux/amd64 --provenance=false --sbom=false "
            "-t x . && docker tag x y\n")

    assert [unpinned(command) for command in builds(text)] == [[]]
