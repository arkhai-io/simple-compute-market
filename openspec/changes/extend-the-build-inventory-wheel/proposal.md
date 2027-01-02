## Why

The tool wheel `arkhai-build-inventory` covers only the inventory document itself. It
reads and writes layout 2, derives a record (`record_from_inventory`), names a build's
artifacts (`Names`), judges a chart package by its own members (`read_chart_package`), and
holds the packing contract (`load-builds-as-inventories` D18). Everything a repository does
around that document, it writes beside the wheel:
- the load's stages and its build record;
- the store writes and their read-backs;
- the release checks;
- the layout-1 reader;
- the declaration reader.

This repository's copy is about 2,000 lines of `scripts/`:
- `load.py`
- `release_bom.py`
- `check_release_versions.py`
- `check_release_record.py`
- `release_components.py`
- `check_release_bom.py`

Each repository that has adopted layout 2 has written its own copy of the same operations
over the same formats. The copies agree today only because each was copied from this
repository's decisions, and they have already drifted:
- **Record versions.** One copy holds a record's version to SemVer 2.0.0. The wheel's
  `SEMVER` pattern (`reader.py`) and another copy admit a leading zero. So a record one
  repository accepts, another refuses.
- **The chart push.** This repository's load pushes the chart with a plain `helm push`
  (`load.py`, `load_charts`) and never reads it back. Other copies keep an unchanged version
  and read the pushed chart back once. Helm stamps each pushed manifest with its time, so
  every repository pushing a chart meets the same choice.
- **The layout-1 reader** is still this repository's own (`release_bom.py`, D25). Every
  adopter has a layout-1 record of its own, and so writes its own layout-1 reader under its
  own profile.

The owner decided on 2026-12-21 to extend the wheel so the release pipeline is not
implemented a different way in each repository. They agreed that keeping an unchanged chart
version and reading it back is the convention ("I agree with keep-plus-read-back."), and
that a record's version is strict SemVer.

## What Changes

The wheel offers each operation below as one generic function, named by no repository. Each
pure operation joins the core, which starts no process, reaches no network and needs no
credential. Each operation that runs a process joins a module the core never imports, as
`git` and `packing` do (D18). The wheel's test vectors and tests cover each.

### Pure operations

#### R1. Layout 1, its dispatch and the content digest

- The layout-1 reader, under a repository's `Profile`.
- The content digest over `read_chart_package(...).members`.
- A parse that dispatches on `arkhai:bom-layout`.

These take back D25, which kept them in this repository because no adopter had a layout-1
record. Every adopter now has one.

#### R2. The record checks' generic rules, with strict SemVer

The rules that belong to no one repository:
- an inventory refused as a record;
- an uncommitted record refused;
- a development image in a record refused;
- components held to a declared set, naming each missing and each extra;
- the source revision held to the parent;
- the version held to the tag's.

A record's version is strict SemVer 2.0.0, in place of the wheel's laxer pattern.

#### R3. The version check's core

Over parsed documents:
- each component is held to every earlier record, in that record's own identity;
- a version spanning two layouts is refused;
- the summary names every tag compared.

#### R4. The declaration reader

The reader of `manifests/release-components.json`'s format, which this repository has as
`scripts/release_components.py` (`parse`, `load`, `declared_wheels`). Every adopter
declares its release in the same format.

#### R5. The build record and the stages' refusals

The build record's form, with its reader and writer. Each later stage refuses, naming both
values:
- a moved `HEAD`;
- a changed dirty state;
- a local artifact no longer at its identity;
- a destination parameter that differs.

#### R6. An inventory from a build record

The mapping from pushed digests to `write_inventory`'s artifacts. An artifact never pushed
is refused, naming the stage that pushes it.

#### R7. The inventory store's facts that need no credential

- The object name, `inventories/<subject>/sha256-<hex>.cdx.json`.
- The metadata pairs, refusing a value with a comma.
- The read-back verdict: an object holds the inventory exactly when it hashes to its name.

#### R8. The public-binding verdict over an IAM policy

Refuses a policy that binds `allUsers` or `allAuthenticatedUsers`, and a policy that cannot
be parsed. It is for an adopter whose artifacts are private.

#### R9. The commands' exit contract

A `main` wrapper:
- one `OK:` line on stdout;
- every refusal on stderr;
- a bare run refused, naming its parameters.

### Operations that run a process

#### R10. Dirty detection

`git status --porcelain --untracked-files=all` and the nearest commit, as `load.py`'s
`tree_state` reads them.

#### R11. The chart push, keeping an unchanged version

It:
1. resolves the version to its manifest digest;
2. pulls by digest;
3. compares the SHA-256, keeping the stored chart if it matches, and pushes otherwise;
4. reads the pushed chart back once, by digest.

#### R12. A pushed image's digest

Exactly one `RepoDigests` entry in the image's path, as `load.py`'s `_repo_digest` reads it.

#### R13. The stand-in packing image and its end-to-end test helper

The packing image every adopter's tests stand in for. One stand-in, so no adopter builds its
own.

### Beside the wheel

#### R14. The wheelhouse fill

The fill can't live in the wheel it vendors. Adopters fill their wheelhouse from three
sources, each with its re-pin:
- a store;
- a directory;
- a checkout.

Each adopter has its own fill today. This change gives it a home of its own beside the
wheel.

#### R17. An operator handbook for the tool

The tool has an operator handbook of its own, which names no repository. It gives the
procedures an operator runs with the wheel's operations:
- loading a build, and resuming a load that failed part-way;
- restoring an overwritten chart version;
- checking a release's record, and cutting the release;
- diagnosing each refusal.

Each adopter's release procedure, this repository's included, refers to that handbook. It
states only what is the adopter's own: its profile, its parameters' defaults, and where it
departs.

Today these procedures are written in this repository's `docs/release-handbook.md`, among
what is this repository's own. An adopter either reads that handbook and filters out what
does not apply to it, or writes the same procedures again. The owner decided on 2026-12-26
that the tool has a handbook of its own, which each repository's release procedures refer
to.

### This repository

#### R15. This repository uses each operation it shares

Its scripts call the wheel's operation for each one above, and lose their own copy. No
repository, this one included, keeps a second implementation of what the wheel offers.

#### R16. One release of the wheel carries all of it

The release also carries 0.1.1's fix (#476), which hands Git each member path as `./<path>`
so a name beginning with `:` is not read as pathspec magic. No adopter pins 0.1.1 yet.

## Capabilities

### Modified Capabilities

- `build-inventory`: the operations R1 to R13, with their vectors, the wheel's release
  (R16), and the tool's operator handbook (R17).
- `deployment-state`: this repository's load, record checks and version check, each now
  through the wheel (R15).

### New Capabilities

- None decided. Where the wheelhouse fill lives (R14) may be a component and capability of
  its own.

## Non-Goals

- **Moving any other repository onto the new operations.** Each adopter moves by a change of
  its own, when a wheel it pins offers them.
- **Distributing the wheel.** Publishing it and pushing it to any store are outside this
  repository (D22).
- **Changing layout 2**, its naming, or any record already cut.
- **Retiring layout 1.** That stays the change index's unowned row, "retire layout 1 once
  the first layout-2 record is cut".
- **Store writes other than the chart push (R11).** The wheel still writes no inventory and
  uploads no generic package.

## Open questions

- **A command-line interface to the wheel** (D18's non-goal). Every adopter now writes its
  release tooling in Python, which bears on whether one is still wanted.
- **Where the wheelhouse fill lives (R14):** a component of its own under `tools/`, or
  elsewhere.
- **Where the tool's handbook is written (R17),** and whether the wheel ships it, for an
  adopter that reads it from the installed wheel.
- **The wheel's floor.** The wheel requires Python 3.10 or later. The release tooling of
  every repository using it now runs on 3.13.
- **This repository's chart push (R11):** whether it moves to keeping an unchanged version
  in this change or a later one.
- **The wheel's next version**, and whether the API change needs a major bump under
  `package-versions.md`.
- **Which records the strict SemVer pattern still admits.** It must still admit every
  record already cut, layout 1 included.

## Dependencies and Related Changes

- **`load-builds-as-inventories`** (archived) added the wheel. D18, D22 and D25 are the
  decisions this change revisits.
- **The engineering guidance's** `packaging.md`, "An artifact is checked by its own
  contents", and `operational-commands.md`. Each operation keeps their rules.
- **The change index's unowned rows:**
  - "three stand-in packing cases errored once, undiagnosed", which R13 moves;
  - "retire layout 1 once the first layout-2 record is cut", which R1 bears on.

## Impact

- **`tools/build-inventory/`:**
  - the new operations;
  - the vectors and tests;
  - the README;
  - its operator handbook;
  - its version.
- **`scripts/`:**
  - `load.py`
  - `release_bom.py`
  - `check_release_versions.py`
  - `check_release_record.py`
  - `release_components.py`
  - `check_release_bom.py`
  - `pack_chart.py`
  - their tests in `scripts/tests/`.
- **Specs and documents:**
  - `openspec/specs/build-inventory/`
  - `openspec/specs/deployment-state/`
  - `docs/release-handbook.md`
  - `tools/README.md`
