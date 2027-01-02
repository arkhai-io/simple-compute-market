"""The Tests workflow runs what `make test` runs, target for target, and every job that
builds wheels keeps the generated API code between runs."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "tests.yml"
MAKEFILE = REPO_ROOT / "Makefile"
DOMAINS_MAKEFILE = REPO_ROOT / "domains" / "Makefile"


def _test_prerequisites(makefile: Path) -> list[str]:
    """The prerequisites of a Makefile's `test` target, in order."""

    match = re.search(r"^test:([^#\n]*)", makefile.read_text(encoding="utf-8"), re.MULTILINE)
    assert match, f"{makefile} has no `test` target"
    return match.group(1).split()


def _make_test_targets() -> list[str]:
    """The jobs `make test` is made of: the root `test` target's prerequisites in
    order, with `test-domains` standing for one `domains-<target>` per prerequisite
    of domains/Makefile's `test`, the root Makefile's way of running each."""

    targets = []
    for target in _test_prerequisites(MAKEFILE):
        if target == "test-domains":
            targets.extend(f"domains-{name}" for name in _test_prerequisites(DOMAINS_MAKEFILE))
        else:
            targets.append(target)
    return targets


def _matrix_targets() -> list[str]:
    """The `target` list of the workflow's test matrix.

    Read line by line rather than through a YAML parser, which the scripts
    suite does not install: the list is the indented `- name` lines under
    `target:`.
    """

    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "target:")
    indent = len(lines[start]) - len(lines[start].lstrip())
    targets = []
    for line in lines[start + 1:]:
        if len(line) - len(line.lstrip()) <= indent:
            break
        item = line.strip()
        assert item.startswith("- "), f"unexpected matrix line {line!r}"
        targets.append(item[2:].strip())
    return targets


def test_the_matrix_is_make_tests_targets() -> None:
    """A target added to `make test` but not to the matrix would pass a
    change's validation locally and never run in CI, and one only in the
    matrix would run in CI alone; either way the two stop agreeing."""

    assert _matrix_targets() == _make_test_targets()


def test_no_step_installs_the_change_workflow() -> None:
    """The workflow is how this repository is changed, not part of how it is
    validated, so no job installs it: a suite that needed it would fail here rather
    than pass where a developer has it installed."""

    text = WORKFLOW.read_text(encoding="utf-8")

    # The distribution, `arkhai-change-workflow`, and its command alike.
    assert "change-workflow" not in text


def test_the_scripts_job_names_each_test_file_and_each_skipped_test() -> None:
    """The job running the scripts' suites names each test file it runs, `-v`
    cancelling the target's `-q`, so its log shows that a file ran, where a total alone
    does not. It also reports every test that skips, with its reason, so its log shows
    which test skipped rather than a bare count: a skip no gate turns into a failure is
    then read, not inferred. `-r` replaces pytest's default summary, so it keeps `fE`,
    the failures and errors whose lines the CI evidence reads failing tests from."""

    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    run = next(i for i, line in enumerate(lines)
               if line.strip() == "run: make ${{ matrix.target }}")
    step = max(i for i in range(run) if lines[i].startswith("      - "))
    env = [line.strip() for line in lines[step:run]]

    assert lines[step].strip() == "- name: make ${{ matrix.target }}"
    assert ("PYTEST_ADDOPTS: ${{ matrix.target == 'test-deployment-packaging' "
            "&& '-rfEs -v' || '' }}") in env
    assert not any(line.startswith("SANDBOX_REQUIRED:") for line in env)


def _jobs(workflow: Path) -> dict[str, str]:
    """Each job's text by its key, whose line is indented by two spaces."""

    jobs = workflow.read_text(encoding="utf-8").partition("\njobs:\n")[2]
    parts = re.split(r"^  ([a-z0-9-]+):\n", jobs, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


#: What a job runs that builds the repository's wheels, itself or through a lane or an image.
_BUILDS_WHEELS = re.compile(r"^(?! *#).*\bmake (dist|build-|lock|check-packaging|test-release-tooling|-C e2e-tests test-e2e-|check-api-specifications|compare-api-specifications)", re.MULTILINE)


def test_each_job_that_builds_wheels_caches_the_generated_code_first() -> None:
    """Without it each job of the matrix would download the generators and generate anew."""

    cached = {
        (workflow.name, name): "- uses: ./.github/actions/api-code-cache" in text[:built.start()]
        for workflow in WORKFLOW.parent.glob("*.yml") for name, text in _jobs(workflow).items()
        if (built := _BUILDS_WHEELS.search(text)) is not None
    }

    assert {("tests.yml", "test"), ("tests.yml", "api-specifications"), ("e2e.yml", "e2e-vm")} <= set(cached)
    assert [job for job, caches in cached.items() if not caches] == []


def test_the_specifications_job_runs_each_check_in_order_against_dev() -> None:
    job = _jobs(WORKFLOW)["api-specifications"]

    assert "name: check · api specifications" in job
    # The whole history: `dev`, and the release tags.
    assert "fetch-depth: 0" in job
    assert re.findall(r"^        run: (make .*)", job, re.MULTILINE) == [
        "make check-api-specifications", "make compare-api-specifications CHANGE_BASE=dev",
        "make check-typescript-clients"]
