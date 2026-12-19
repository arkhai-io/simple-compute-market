## Why

A load does not yet describe the build it made. `make load-candidate`
(`scripts/load_candidate.py`) builds the release's images, development images, wheels, chart
and `market` binary, and stores them in an environment's registries. It ends with one line,
`OK: release candidate <rev9> is loaded.`, which names no digest. A deployer must then read
digests back from tags. Tags a later load may move, since a load overwrites.

The load's stores and names follow the stage, not the artifact:
- **One store holds three kinds.** The wheels (as one generic package, `wheelhouse`), the
  chart's package and the binary are all generic packages in one repository, `<prefix>-cli`
  by default (`AR_GENERIC`). That name is for the binary alone. The change index records this
  as "Unowned: the candidate store is named for the binary", against `releasing.md`'s "A
  store is named for the kind of artifact it holds".
- **The chart is not pushed as a chart.** The load stores the chart's `.tgz` as a generic
  package. Only the developer target `push-charts` pushes it to `<prefix>-helm`.

Its packing does not yet hold a version to its bytes:
- **The chart does not pack reproducibly.** Helm v4.3.0 iterates the umbrella's nine
  subcharts in Go map order, so every packing of `helm/` has another SHA-256, even under
  `SOURCE_DATE_EPOCH=0`; only the content digest is stable. The stored package is packed by
  `make dist-helm`, separately from the packing the version check digests
  (`scripts/release_bom.py:448-480`).
- **Ignored files are found by listing the directory.** `git ls-files --others --ignored`
  (`release_bom.py:410-418`) reads the tree, not the package's members.
- **The wheels' timestamp is undeclared.** Hatchling fixes it to 2020-02-02 when
  `SOURCE_DATE_EPOCH` is unset, so the wheels are reproducible today, but an ambient
  `SOURCE_DATE_EPOCH` changes every wheel's bytes.

An edited tree is loaded unmarked. The load names `HEAD` as "the operator's word"
(`load_candidate.py:35-37`). Nothing in what it stores says the bytes came from other sources.

The bill of materials reads one layout, and does not yet own it. `release_bom.py` reads
layout 1 only. `published-packages.md` ("The bill of materials") says the deployment builds
each record and owns its format.

No chart can say what revision its pods run. The pod templates carry only their selector
labels, and no chart takes a pod-labels value.

Layout 2 has one executable form, and no other repository can use it. Its reader is a script
module that names this repository's subject, vcs link and namespaces, and reads its
declaration. Every other repository adopting the convention writes its own reader, writer
and packing. Two readers of the one layout have already drifted on the dirty names.

## What Changes

The engineering guidance this change implements landed in #466 and #467; layout 2 and its
naming enter this repository's guidance through this change. `design.md` records each
decision (D1–D31) and layout 2 in full.

### R1. `make load` replaces `make load-candidate` outright

```
make load AR_PROJECT= AR_LOCATION= [AR_PREFIX=] [INVENTORY_BUCKET=] HELM_PACK_IMAGE=<ref>@sha256:<digest>
```

- `AR_PREFIX` defaults to `$(AR_PROJECT)` and `INVENTORY_BUCKET` to
  `$(AR_PROJECT)-inventories` (D8). The load takes its destination only as these
  parameters and names no environment.
- **It is composed of stages over one recorded build (D4):** `load-build` builds
  everything once and writes a local build record; `load-wheels`, `load-images`,
  `load-charts` and `load-cli` each push what the record names to their one store;
  `inventory` writes the inventory. The record holds the load's destination, and a stage
  run alone resumes that load and refuses when the record is absent, the build has moved,
  or its destination differs from the record's, so an inventory describes one load into
  one environment.

  | Kind | Repository | Name the load writes |
  |---|---|---|
  | Images and development images | `<prefix>-docker` | `arkhai:<name>-<rev9>[-dirty]`, and the bare `arkhai:<name>` |
  | Chart | `<prefix>-helm` (OCI) | the chart's name at its version |
  | Wheels | `<prefix>-wheels`, generic | package `<distribution>`, version `<rev9>[-dirty]` |
  | `market` binary | `<prefix>-cli`, generic | package `market`, version `<rev9>[-dirty]` |

  A load replaces only its own revision's wheels and binary, never another revision's. An
  earlier build of the same revision keeps its images and chart, retrievable by digest,
  and loses its binary and, uncommitted, its changed wheels, which a deployer's check
  then refuses (D4). Every load moves the bare tags, which name the images the
  environment's most recent `load-images` pushed, whether or not that load stored its
  inventory (D17).
- **The inventory is written once (D2)** as
  `inventories/simple-compute-market/sha256-<hex>.cdx.json` in `INVENTORY_BUCKET`, where
  `<hex>` is the SHA-256 of the exact file uploaded, with `gcloud storage cp
  --if-generation-match=0`, content type `application/vnd.cyclonedx+json`, and metadata
  `arrived-by=load`, `principal` (the account read at run time) and `tool-revision` (the
  full HEAD commit). A reload of identical bytes succeeds once the object read back hashes
  to its name. An inventory is never amended.
- Its stdout is exactly one line, `OK: simple-compute-market inventory sha256:<hex>`; all
  else goes to stderr, and it exits non-zero when any step refuses.
- There is no `load-candidate` alias and no text receipt. The generic `wheelhouse` and
  `chart` packages, `AR_GENERIC`, `build-candidate` and the developer push targets
  (`push-images`, `push-dev-images`, `push-charts`, `push-cli`, `push-runtime-artifacts`)
  go (D4, D14).
- A load writes over what the environment holds. It makes no check against any other
  environment.

### R2. An uncommitted build is loadable and marked

- A load accepts a dirty tree: one for which `git status --porcelain --untracked-files=all`
  prints anything (D9).
- The inventory records the nearest commit and `arkhai:uncommitted` = `true`.
- **Dirty names:** images, wheels and the binary are named `<name>-<rev9>-dirty` or
  `<rev9>-dirty`; the chart is packed as `<x.y.z>-dirty.g<rev9>` with `--version`, so a
  dirty load never clobbers a clean chart version. The `g` keeps the identifier
  alphanumeric: a `<rev9>` of digits with a leading zero would otherwise be a numeric SemVer
  identifier, which Helm refuses.
- A later dirty load of the same commit moves those names and replaces the chart at the
  dirty version.
- An uncommitted build is never released: `check-release-bom` and `check-release-record`
  refuse one as a record.

### R3. `make inventory`, in layout 2

`make inventory` writes the inventory of what was just built and pushed, from the build
record, refusing unless every recorded artifact has been pushed. It is the load's last
step and runs alone too, taking `INVENTORY_BUCKET`.

**Layout 2** is layout 1 with the differences `design.md` ("Layout 2") lists: the subject
has no version and carries `arkhai:bom-layout` = `2`, `arkhai:source-revision` and
`arkhai:uncommitted`; an image's purl tag is the name the load writes; a chart is
identified by its package's SHA-256; `dev-image` and `file` are added (D6). A release's
record is the inventory that ran with its `dev-image` components dropped, the subject's
`version` set to the release semver, and `arkhai:inventory` = `sha256:<64 hex>` added. The
deployer applies that transform; this repository offers no command for it (D3).

### R4. Commands for consumers

- **`make check-release-bom BOM=`** reads layouts 1 and 2. It holds a layout-2 record to the
  declaration at the record's own source revision, as a layout-1 record is held,
  development images excluded, refusing offline when the checkout lacks that commit. It
  refuses an inventory as a record, since an inventory's subject has no version (D11).
- **`make check-release-versions`** reads layouts 1 and 2, judging a chart against each
  record in that record's identity; its subject is `PACKAGE=` or `TAG=`, and it never packs.
- **`make check-release-record TAG=`** accepts a layout-2 record.
- **`make chart-content-digest PACKAGE=`** serves layout-1 records only.
- **The exit contract.** Each of these, and `make inventory`, exits 0 with one `OK:` line on
  stdout, or non-zero with every refusal on stderr. Run bare, each refuses, saying what it
  needs, and changes nothing.
- **A chart version spans both layouts.** With `TAG=` naming a layout-2 record, a layout-1
  record of the same chart version is refused, telling the user to bump the chart: offline,
  the check cannot compute a content digest from a record.
- Layout 1's content digest stays readable for the records already cut.

### R5. Deterministic packing under a declared build

- **The chart is packed only by `docker run` of a packing image** the deployer supplies as
  `HELM_PACK_IMAGE`, the chart directory mounted read-only and the package emitted through
  a mounted output directory, under `SOURCE_DATE_EPOCH=0`; nothing is installed in the
  developer's environment (D1). `make pack-chart` runs it alone.
- **`helm/helm-build.json` declares the packing build**, version, commit, tree and Go:
  Helm with upstream's fix for the subchart order. The load refuses an image reporting
  another build, and a `HELM_PACK_IMAGE` without a digest. `.helm-version` stays, pinning
  the official Helm for CI and every other Helm command (D16).
- **Ignored files are judged by the package's own member paths.** `git check-ignore -z
  --stdin` runs over them, replacing `git ls-files --others --ignored`.
- **Wheels are built under a declared `SOURCE_DATE_EPOCH`,** `1580601600`, Hatchling's own
  default, so no wheel's bytes change (D5). The root file `.source-date-epoch` holds it, and
  every Makefile that runs `uv build` exports it from there (D27).
- **A chart's version is judged against this repository's releases.** A chart whose packaged
  bytes differ from the chart a release recorded at the same version takes a new version.
  The releases are the `releases/<semver>` branches off `main`, each recording its chart in
  its bill of materials, so whether a chart has changed since the last release is decided
  from the repository alone, with no cloud state. `versioning.md`'s "One bump per unit of
  work" stands: a version moves again only on a deployer's report that a store holds it
  with other bytes.

### R6. A pod-labels value on every chart

- Every chart, and every subchart a deployer may install as its own release, accepts
  `podLabels`; an umbrella install sets `global.podLabels`, which reaches every subchart
  under any parent and every workload pod the umbrella's own templates render (D13).
- A key colliding with a selector label is refused at render; Helm test pods take none.
- A deployment that selects an image by digest sets no `pullPolicy: Always`, which the
  handbook states for a deployer's values.

### R8. A tool wheel, `arkhai-build-inventory`, for every adopter of the layout

- **The wheel `arkhai-build-inventory`** (import `build_inventory`) is a standalone
  component in `tools/build-inventory/` (D18–D20). It holds:
  - the layout-2 reader, with the dirty-name rule and full-string matching (D28);
  - a deterministic inventory writer;
  - the record transform (D24);
  - the chart package's member checks;
  - the packing contract: the declared build, the build check, the digest refusal and D1's
    exact `docker run`.
- **Its layers.** Its core is pure: standard library only, with no subprocess, network or
  credential. Its `git` and `packing` modules are the ones that call out.
- **Each repository sets a `Profile`:** its subject, vcs link, OCI namespace, npm group and
  platforms (D19).
- **Test vectors** hold a reader in any language to the same rules (D18). They are
  committed valid and refused documents, report strings and `docker run` argument lists,
  each refusal named by a stable code, shipped in the wheel as package data.
- **This repository's own code.** The release checks import the wheel's source and keep
  running under plain `python3`, offline (D21). The layout-1 reader, the content digest and
  the profile stay in `scripts/release_bom.py`, which dispatches by layout (D25).
- **Distribution.** The wheel is built here, is no release component, and is neither
  published nor pushed by this repository (D22).
- **Layout 2's definition.** The wheel's README and vectors define layout 2, under a new
  `build-inventory` capability (D23). `published-packages.md` describes layout 1 only by a
  pointer to its own text at `marketplace-v0.5.0`.

### R7. The handbook describes its own load

`docs/release-handbook.md` ("The release", "Loading a release candidate", "The deployment's
part") describes `make load`, its stages, its inventory and its stores, naming the deployer
generically. So do `docs/development/ARCHITECTURE.md`'s terms and `published-packages.md`'s
bill of materials, which states layout 2 and that this repository owns it.
`ARCHITECTURE.md`'s Terms gains rows for *build*, *inventory*, *load*, *promotion*,
*environment* and *bare tag*, each giving this repository's form and citing the
definitions in `docs/guidance/engineering/releasing.md`, and the rows for release candidate
and candidate store are rewritten against them.

Two kinds of text tie a release to deployed state:
- definitions that make a release what a deployment promoted (`docs/development/ARCHITECTURE.md:332`
  and `:552`, `published-packages.md:17`);
- the handbook's steps that do the same.

Both state it by this repository's own record instead. A release is its `releases/<semver>`
branch off `main`, its tag and its bill of materials. What a deployer runs, and where, is not
recorded here.

The rule that nothing reaches a public channel but validated bytes is scoped to the
marketplace release components (D31), in `published-packages.md` and `ARCHITECTURE.md`.

## Capabilities

### New Capabilities

- `build-inventory`: the tool wheel `arkhai-build-inventory`, which covers:
  - layout 2 and its reader, writer and record transform;
  - the chart package's member checks;
  - the packing contract;
  - the vectors every reader meets (D18, D23).

### Modified Capabilities

- `deployment-state`:
  - "A release candidate is stored under its revision" is replaced by the load, its stages
    and its inventory;
  - the record's layout, the record check and the version check gain layout 2;
  - the pinned-backend requirement gains the declared `SOURCE_DATE_EPOCH`;
  - the chart's packing by the declared build, the release checks' exit contract, and every
    chart's pod-labels value are added;
  - the layout's requirements cite `build-inventory`, and the wheels' timestamp is read
    from the root declaration.

## Non-Goals

- **What a deployer does with a load,** including deploying, and copying a build between
  environments. The load deploys nothing and stages nothing in a store of its own.
- **Recording what any environment runs.** This repository records what it built and released.
- **Making images or the binary reproducible.** A build's bytes are identified, not
  reproduced: images by manifest digest, the binary by its SHA-256.
- **Immutable tags** or other registry-level protection.
- **A command deriving a release's record from an inventory** (D3, D24).
- **Distributing the tool wheel:** publishing it, pushing it to any store, or making it a
  release component (D22). The tools later move to a repository of their own, which
  publishes them.
- **A command-line interface to the wheel, and store writes in it** (D18).

## Dependencies and Related Changes

- **The engineering guidance for inventories,** landed in #466 and #467: `releasing.md`,
  `deployment.md`, `packaging.md`, `versioning.md` and `operational-commands.md`.
- **`publish-wheels-through-a-gate`** (archived): the declaration and the wheel set the load
  reads.
- **The change index's "Unowned: the candidate store is named for the binary"**, which R1
  takes up. Its row leaves at closeout.
- **The tool wheel's distribution** is the owner's or the coordinator's, outside this
  repository (D22).
- **External inputs, ready:** the packing image is published and supplied as
  `HELM_PACK_IMAGE`; the wheels repository and the inventory bucket exist. A load into a
  real environment is an external mutation and runs only under a session mode the owner
  grants, never into pre-production or production.

## Impact

- `scripts/`: `load_candidate.py` (replaced by the load and its stages),
  `publish_artifacts.py` (its push subcommands removed), `release_bom.py` (layout 2, member
  paths, host packing retired), `check_release_versions.py`, `check_release_record.py`,
  `check_release_components.py`, `check_build_requirements.py`, new inventory, packing and
  `check-release-bom` entry points; `scripts/tests/`.
- `tools/build-inventory/`: the new component, its README, vectors, tests and Makefile;
  `tools/README.md`'s entry for it; the root `make test-build-inventory` and the Tests
  workflow's matrix; `.source-date-epoch`.
- `Makefile`: `load` and its stages, `inventory`, `pack-chart`, `check-release-bom`,
  `chart-content-digest`, `check-release-versions PACKAGE=`; every `uv build` Makefile's
  `SOURCE_DATE_EPOCH`; `AR_GENERIC`, `load-candidate`, `build-candidate`, `dist-helm`'s host
  packing and the push targets removed.
- `helm/`: `helm-build.json` beside `.helm-version`; values, schemas and pod templates of
  every chart; one chart version bump.
- `.github/workflows/tests.yml`: the stand-in packing image's build and end-to-end packing
  test, with `.helm-version`'s Helm.
- Docs: `docs/release-handbook.md`, `docs/guidance/repository/published-packages.md`,
  `package-versions.md`, `python-version.md`, `images.md`, `packaging-checks.md`,
  `chart-render-tests.md`, `helm-charts.md`, `docs/development/ARCHITECTURE.md` (its
  public-channel line, D31),
  `openspec/specs/market-change-workflow/README.md:199`.
- **Compatibility:** `make load-candidate`, its summary line, `AR_GENERIC`, the push targets
  and the generic `wheelhouse` and `chart` packages are removed; a deployer reads the
  inventory instead. Before 1.0.0 no interface owes backward compatibility; the release
  read is `marketplace-v0.5.0`. Layout-1 records already cut stay readable.
- **External mutation:** none by designing it. Loads during validation run under the
  session mode the owner grants.

Designed against `dev` at `97f39de5e`; redesigned for the tool wheel (D18–D31) on this
branch at `259a0201a`, when `dev` had gained only guidance (#469, #471).

## New paths

The paths this change creates:

- `helm/helm-build.json`
- `.source-date-epoch`
- `tools/build-inventory/` (its `src/build_inventory/` with its `vectors/`, `tests/`,
  `README.md`, `LICENSE`, `Makefile` and `pyproject.toml`)
- `helm/tests/test_pod_labels.py`
- `helm/fixtures/stand-in-parent/`
- `scripts/tests/helm_pack_stand_in.Dockerfile`

It also creates, in `scripts/`, the entry points `check_release_bom.py`,
`chart_content_digest.py`, `pack_chart.py` and `load.py`, which `tasks.md` names.

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md` (terms: build, inventory, load, promotion,
  environment, bare tag; release candidate, candidate store; release facts from the
  repository's own record)
- [x] Existing capability specification (`deployment-state`)
- [x] New capability specification (`build-inventory`)
- [x] Repository guidance (`published-packages.md`, `package-versions.md`,
  `python-version.md`, `images.md`, `packaging-checks.md`, `chart-render-tests.md`,
  `helm-charts.md`), `tools/README.md` and `docs/release-handbook.md`
- [ ] No permanent documentation change

### Knowledge to promote

- D1: the packing by the declared build, `HELM_PACK_IMAGE` and `helm-build.json`, to
  `deployment-state` ("The chart is packed only by the declared packing build") and
  `package-versions.md`, "The version check"; that the packing image's digest is supplied
  by its deployer and never committed, to `published-packages.md`; the load's use of it, to
  the release handbook; the packing contract's own statement, to the wheel's README and
  `build-inventory`.
- D2: the inventory's object name, write, read-back, content type and metadata, to
  `deployment-state` ("A load stores a build and its inventory") and the release handbook.
- D3: that the deployer derives a release's record by the record transform and checks it
  with `check-release-bom`, and that this repository's Makefile offers no command applying
  it, to `published-packages.md`, "The bill of materials", and the handbook's deployer
  section.
- D4: the stages, the build record, its destination binding and `make load`'s interface,
  to `deployment-state` ("A load stores a build and its inventory") and the release
  handbook, "Loading a release candidate"; what a later load of the same revision leaves of
  an earlier build, by kind, to the same requirement and the handbook.
- D5: the declared `SOURCE_DATE_EPOCH` and its check (read from the root declaration,
  D27), to `deployment-state` ("Wheels build
  with a pinned backend"), `python-version.md`, "Build requirements", and
  `packaging-checks.md`.
- D6: the `file` kind, to the wheel's README and `build-inventory`, which state layout 2;
  that this repository declares no file, to `published-packages.md`.
- D7: no permanent destination — it sets this change's scope and cadence.
- D8: `AR_PREFIX`'s default, to the release handbook.
- D9: what counts as uncommitted and its names, to `deployment-state` ("An uncommitted build
  is loadable and marked") and `ARCHITECTURE.md`'s Terms.
- D10: the wheelhouse label's check in the load, to `images.md`.
- D11: the checks over layouts 1 and 2, `check-release-bom`'s declaration rule and the exit
  contract, to `deployment-state` and `published-packages.md`, "The release record"; that
  release facts come only from this repository and never need cloud state, to
  `ARCHITECTURE.md`'s release description.
- D12: the version check on every load, to `package-versions.md`, "The version check".
- D13: `podLabels` and `global.podLabels`, to `deployment-state` ("Every chart takes a
  pod-labels value"), `helm-charts.md` and `chart-render-tests.md`; the `pullPolicy`
  statement to the release handbook.
- D14: the removal of `load-candidate` and its store, to the release handbook and
  `packaging-checks.md` (the enumeration rule); the change index's unowned row leaves.
- D15: no permanent destination — it orders this change's implementation and gates its
  first real load.
- D16: which checks need the packing build and how CI tests packing, to
  `chart-render-tests.md` and `static-configuration-tests.md`'s `HELM_REQUIRED` cases, and
  `.helm-version`'s role beside `helm-build.json` to `package-versions.md`; the stand-in
  image's test of the wheel's packing, to `chart-render-tests.md`.
- D17: that a bare tag names the image an environment's most recent `load-images` pushed,
  of any build, complete or not, and is no build's own name, to `ARCHITECTURE.md`'s Terms (*bare tag*), as a candidate for `releasing.md`.
- D18: what the tool wheel holds, its two layers and its vectors, to `build-inventory` and
  the wheel's README, and its entry in `tools/README.md`. The owner's direction to share
  functionality rather than duplicate it where that helps is too discretionary for a rule.
  It is a candidate for a carefully worded suggestion in the engineering guidance, for a
  guidance review.
- D19: the operations, `Profile`, `Names`, refusals with their codes and the writer's form,
  to the wheel's README and `build-inventory`; this repository's profile, to
  `published-packages.md`.
- D20: the component's name, place and layout, to `tools/README.md`'s standalone
  components.
- D21: that the release checks import the wheel's source under plain `python3`, and why
  `packaging.md`'s built-artifact rule does not reach `scripts/`, to `packaging-checks.md`.
- D22: that the wheel is built here and is no release component, and that the tools are to
  move to a repository of their own which publishes them independently, to
  `tools/README.md`. That its distribution is no responsibility of this repository is not
  promoted, on the owner's word: it ends when the tools move.
- D23: layout 2's definition by the README and vectors, to `build-inventory`; this
  repository's instance, and layout 1 by its pointer to `marketplace-v0.5.0`, to
  `published-packages.md`, "The bill of materials".
- D24: the transform as a function of the wheel, to the wheel's README and
  `build-inventory`; that no command applies it here, to `published-packages.md`.
- D25: the layout-1 reader, the content digest and the dispatch kept here, to
  `published-packages.md` and `package-versions.md`, "The version check".
- D26: the wheel's version and the layout's number as separate contracts, to the wheel's
  README and `build-inventory`.
- D27: `.source-date-epoch` and its check, to `python-version.md`, "Build requirements",
  `packaging-checks.md` and `deployment-state` ("Wheels build with a pinned backend").
- D28: the fixes, to `build-inventory` (the dirty-name rule, full-string matching),
  `published-packages.md`'s statement of the rule, and `deployment-state` ("A version
  changes when its contents change", every compared tag).
- D29: the wheel's tests and those kept here, to `tools/README.md`'s entry and
  `chart-render-tests.md`.
- D30: no permanent destination — it orders this change's implementation.
- D31: the public-channel rule scoped to the marketplace release components, to
  `published-packages.md` and `ARCHITECTURE.md`. The owner's principle behind it, a rule
  scoped by the category it governs rather than naming exceptions, is a candidate for
  engineering `rules.md`, proposed where that guidance is shared.
