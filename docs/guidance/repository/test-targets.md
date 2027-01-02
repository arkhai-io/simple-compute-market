---
tags: [repository, testing]
---

# Test targets

How this repository's aggregate test targets run, locally and in CI.

## Aggregate test targets

The aggregate Make targets, `make test` among them, are held to [`test-levels.md`, "Aggregate test targets"](../engineering/test-levels.md#aggregate-test-targets).

## CI runs `make test`'s targets

CI's test matrix runs `make test` as a change's validation runs it locally: one
job per target `make test` is made of, each running that target after `make
dist-ci`, so the Make dependency graph, rather than the workflow, owns the wheel
inventory, the build order, and how each suite is invoked. `test-domains` runs as
one job per target of `domains/Makefile`'s `test`, each through the root
Makefile's `domains-<target>`, which runs that target with the root Makefile's
environment. A suite passes in CI
exactly when it passes under `make test`; `scripts/tests/test_tests_workflow.py`
holds the matrix to `make test`'s targets. The jobs set
`_TYPER_FORCE_DISABLE_TERMINAL`, because Typer forces Rich's terminal styling
whenever `GITHUB_ACTIONS` is set, which a local run never sees.

## A selection of the scripts' tests, and the repository's checks

A session runs some of the scripts' tests through the target that runs all of them,
`make test-release-tooling TESTS=<files or node ids> PYTEST_ARGS=<options>`, which
builds the wheels they import and runs pytest with the dependencies the whole suite
has, never a hand-written `uv run … pytest` naming its own dependencies, which tests
against an environment no other run of the suite has. Those dependencies are
`scripts/tests/requirements.txt`, which `scripts/test_before.py` reads too. A
repository check runs through its Make target — `make check-comment-hygiene`, `make
check-guidance` — never its script directly, and a helper a session starts is told so
in its prompt.

## Suites run in several processes

A suite that finishes sooner divided is run in several processes by its Make target, as
[`testing-python.md`, "Running a suite in several processes"](../engineering/testing-python.md#running-a-suite-in-several-processes)
gives the form. `TEST_PROCESSES` sets how many, 4 by default, on the command line or
in the environment and for every suite a target reaches; `TEST_PROCESSES=0` runs each
suite in one process, for debugging. `make test-kits` runs that many kits' suites side
by side instead, since each is small. A suite that gains nothing from it, such as a
package's quick unit tests, stays in one process, and the end-to-end lanes run
serially, since their scenarios share one stack.

The scripts' tests that share a Docker fixture carry one `xdist_group` mark, and
`make test-release-tooling` passes `--dist loadgroup`, which keeps a group in one
process, so a run starts the fixture's containers once.
