"""The scripts' tests import the scripts' own modules and packages by name, as the
scripts themselves do, so `scripts/` is on the path before any test is collected,
and the build-inventory wheel's source in this checkout beside it, which
`release_bom` puts on the path for the scripts.

A suite run inside an unattended step of the change workflow inherits the step's
marker, `CHANGE_WORKFLOW_UNATTENDED`, under which the step's `git` refuses every
push, a test's own push to a remote in its temporary directory among them. Each test
runs as the owner's own command does, without it.

A test's `make` includes no change workflow, as in CI, which installs none: asking the
installed command for its fragment would start it once for every make a test runs. A
test of the include unsets `WITHOUT_CHANGE_WORKFLOW`."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "build-inventory" / "src"))

# The workflow's unattended-run marker, as its make fragment names it.
UNATTENDED_RUN = "CHANGE_WORKFLOW_UNATTENDED"


@pytest.fixture(autouse=True)
def _outside_any_step(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(UNATTENDED_RUN, raising=False)


@pytest.fixture(autouse=True)
def _without_the_workflow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WITHOUT_CHANGE_WORKFLOW", "1")
