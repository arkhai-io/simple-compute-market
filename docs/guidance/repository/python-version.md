---
tags: [repository, packaging, python, uv, docker]
---

# One Python version

Where this repository declares its Python version, how every environment, image, and CI
job reads it, and what a build may assume of the machine. Here a project's manifest is its `pyproject.toml`
([`packaging.md`, "Nothing is maintained by hand"](../engineering/packaging.md#nothing-is-maintained-by-hand)),
and the runtime version's one declaration is the root `.python-version`, the one copy
that cannot read it being a Dockerfile's `ARG PYTHON_VERSION` default
([`packaging.md`, "One declaration of the runtime version"](../engineering/packaging.md#one-declaration-of-the-runtime-version)).

## One Python version

The root `.python-version` declares the version every environment and image uses, and
each consumer reads it explicitly
([`packaging-uv.md`, "The runtime version reaches every consumer"](../engineering/packaging-uv.md#the-runtime-version-reaches-every-consumer);
[`packaging-docker.md`, "One runtime version"](../engineering/packaging-docker.md#one-runtime-version)):

- `scripts/uv_project.py reinit` passes it as `--python`. `lock` needs no interpreter
  choice and `image` takes the image's own interpreter, which the base image fixes.
- Every Makefile that runs uv exports it as `UV_PYTHON`, by a path relative to the
  Makefile, so a target that creates an environment without `reinit` still creates it on
  the declared version:

  ```make
  export UV_PYTHON := $(or $(shell cat ../../.python-version 2>/dev/null),$(error ../../.python-version not found))
  ```

- Every CI job that runs uv sets it in a step after checkout that runs under the same
  `if:` condition as checkout:
  `echo "UV_PYTHON=$(cat .python-version)" >> "$GITHUB_ENV"`.
- Every Dockerfile declares `ARG PYTHON_VERSION=<declared>` before its first `FROM` and
  uses it in each `FROM`.

A change of the version edits `.python-version` and the Dockerfile defaults together,
and `make check-python-version` holds every consumer to the declaration. The `market`
binary's build image is pinned by digest, so a Python bump also pins a new digest for it
([`images.md`, "The `market` binary"](images.md#the-market-binary)).

## Build requirements

`build-constraints.txt`, beside `.python-version`, pins every wheel's build requirements
exactly. The root Makefile exports it as `UV_BUILD_CONSTRAINT`, as it exports
`UV_PYTHON`, and so does every subproject Makefile that runs `uv build`, since each also
runs on its own. The build backend stamps its version into every wheel, so moving a pin
changes every wheel's bytes and bumps every published distribution
([`package-versions.md`, "A version changes when its contents change"](package-versions.md#a-version-changes-when-its-contents-change)).

Beside the pin, the root `.source-date-epoch` declares the time the backend stamps on
every wheel member, `1580601600`, and every Makefile that runs `uv build` exports it, by
a path relative to the Makefile, as it exports `UV_PYTHON`:

```make
export SOURCE_DATE_EPOCH := $(or $(shell cat ../../.source-date-epoch 2>/dev/null),$(error ../../.source-date-epoch not found))
```

Hatchling fixes every member's time to 2020-02-02, `1580601600`, when
`SOURCE_DATE_EPOCH` is unset, and takes the variable's value when it is set, so an
ambient value would change every wheel's bytes. The declared value is Hatchling's own
default, the time every wheel carries, so it takes no bump, and one file states it once
for every Makefile. A makefile's variable holds
over the environment's, though not over one given on make's command line, so an ambient
`SOURCE_DATE_EPOCH` leaves a wheel's bytes to its sources and the pin. Moving off
it changes every wheel, and is best taken with a backend pin move, whose release-wide
bump it shares. `scripts/tests/test_wheel_timestamp.py` builds a wheel through its
target under another ambient timestamp and holds its SHA-256 to the one built with none.
The root Makefile's export reaches every recipe it runs, its Docker builds among
them, which may stamp the same time on what they build. The chart's packing passes
the packing image its own, `SOURCE_DATE_EPOCH=0`
([`package-versions.md`, "The version check"](package-versions.md#the-version-check)).

`make check-build-requirements` holds both, refusing any other line of any Makefile
that sets `SOURCE_DATE_EPOCH`, a recipe's own and a sub-make's command-line value
included, and a `.source-date-epoch` holding anything but a non-negative integer ([`packaging-checks.md`](packaging-checks.md#checks)).

## A build may assume Python

A machine that builds or checks this repository has Python, so a tool the build runs may be
written in it and started with plain `python3`. A tool that runs before anything is built
imports only the standard library or source in this checkout, as `scripts/uv_project.py`
and `tools/openapi-build`'s generation do. The assumption is the build's alone: a service's
image states its own runtime.
