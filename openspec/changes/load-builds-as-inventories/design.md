# Design: load-builds-as-inventories

## Context

`make load-candidate` (`scripts/load_candidate.py`) builds the wheelhouse once, checks its
versions, builds every declared image, development image, the chart's package and the
`market` binary from it, and stores them under HEAD's nine-character revision: images in
`<prefix>-docker` under `arkhai:<name>-<rev9>` and their bare `arkhai:<name>`, and the
wheels (as the generic package `wheelhouse`), the chart's package (`chart`) and the
binary (`market`) in one generic repository, `<prefix>-cli` (`AR_GENERIC`). It ends with
`OK: release candidate <rev9> is loaded.`, which names no digest, so a deployer reads
digests back from tags a later load may move. An edited tree is loaded under its clean
revision, marked nowhere.

The engineering guidance that landed in #466 and #467 states the convention this change
implements: a build is described by its inventory and identified by the inventory's
digest; an uncommitted build is named distinctly and never promoted or released; one
build per deployment; a load makes a build deployable and deploys nothing; only a load
overwrites; an artifact is identified by its digest
([`releasing.md`](../../../docs/guidance/engineering/releasing.md)); a deployment checks
each artifact against its inventory
([`deployment.md`](../../../docs/guidance/engineering/deployment.md)); an artifact whose
name outlives a build is packed deterministically and checked by its own members
([`packaging.md`](../../../docs/guidance/engineering/packaging.md)); a version moves on the
repository's own record of releases
([`versioning.md`](../../../docs/guidance/engineering/versioning.md)); and a repository
offers its consumers commands
([`operational-commands.md`](../../../docs/guidance/engineering/operational-commands.md)).
The repository guidance did not change with it: `published-packages.md` still says the
deployment owns the bill of materials' format, and `release_bom.py` reads layout 1 only.
Layout 2 enters the repository guidance through this change.

What the design found in the tree, measured at `97f39de5e`:

- **Helm v4.3.0 does not pack the umbrella chart reproducibly.** Six packings of `helm/`
  under `SOURCE_DATE_EPOCH=0` gave six package SHA-256s: Helm's loader iterates the nine
  `charts/<subchart>/` trees in Go map order, so their members land in a different order
  each time. The content digest (`archive_digest`) was the same every time. A chart
  without subcharts packs stably. No Helm release orders them; upstream's fix is
  Helm's pull request #32670.
- **Wheels are already reproducible.** Hatchling 1.33.0 fixes every member's time to
  2020-02-02 (`SOURCE_DATE_EPOCH=1580601600`) when the variable is unset:
  `arkhai-injected-time` 0.1.0 rebuilt gives `cb110a97…`, the SHA-256 `marketplace-v0.5.0`
  records. Set to anything else, the variable changes every wheel's bytes (`0` gives
  `37ef5479…`), which would force a patch bump of every declared distribution.
- **The release record.** `marketplace-v0.5.0` and `marketplace-v0.4.0` carry layout-1
  records; the tags through `marketplace-v0.3.0` carry none. The newest release read is
  `marketplace-v0.5.0`.
- **The charts' requirements are `deployment-state`'s**; no other capability holds them.
  No chart takes a pod-labels value; every chart already takes `image.digest`, and every
  default `pullPolicy` is `IfNotPresent`.

## Goals / Non-Goals

**Goals.** One `make load` stores every declared artifact in the repository for its kind,
writes the build's inventory once to the inventory store, and prints its digest; an
edited tree's build is marked in every name it owns and in its inventory; the chart packs
to identical bytes under one packing image, named by its digest, so it is identified by
its package's SHA-256; `check-release-bom`
holds a layout-2 record to the declaration offline; every chart takes a pod-labels value.

**Non-goals.** What a deployer does with a load: deploying, promoting, copying a build
between environments, recording what runs. Making images or the binary reproducible.
Immutable tags. A command that derives a release's record from an inventory (D3).

## Decisions

### D1 — The chart is packed only by the declared packing build, through `docker run`

The load packs the chart once, only by `docker run` of a packing image the deployer
supplies as `HELM_PACK_IMAGE=<ref>@sha256:<digest>`. Nothing is installed in the
developer's environment, and every other Helm command — lint, template, dependency, the
render tests — keeps the developer's own Helm, which `.helm-version` pins for CI.

The image's entrypoint is `helm`, it has no shell, it writes only `/tmp` and `/out`, and it
runs as any user:

```
docker run --rm --user <uid>:<gid> -e HOME=/tmp -e SOURCE_DATE_EPOCH=0 \
  -v <repo>/helm:/chart:ro -v <out>:/out $(HELM_PACK_IMAGE) \
  package /chart -d /out [--version <x.y.z>-dirty.g<rev9>]
```

`helm/helm-build.json` declares the packing build, and only the build:

```json
{"version": "v4.3.3-pr32670", "commit": "7dd2eb882911afb029c0145f6c01d257f40f8511", "tree": "clean", "go": "go1.27.5"}
```

Before packing, the load runs `docker run --rm $(HELM_PACK_IMAGE) version` and compares
the report's `Version`, `GitCommit`, `GitTreeState` and `GoVersion` with the file's four
fields, ignoring `KubeClientVersion`. It refuses, naming the field, on any difference or
on a report it cannot parse; it refuses a `HELM_PACK_IMAGE` that is absent or carries no
`@sha256:` digest. The repository records no image digest and names no image reference:
the digest's one source is the deployer, who supplies the parameter, so the repository's
refusals confirm what the image reports of itself and the determinism rests on the
digest supplied. The validation evidence records the digest that packed the chart beside
the package's SHA-256. The build is Helm at upstream commit `7dd2eb88`, which carries
#32670; at `97f39de5e` it packed the umbrella to
`sha256:1a0336cd76a428dc4852764bf1a4a9dceaee073c860aeeb4c47d8de16398455e` on every run.
When an official Helm release carries #32670's change, the image is rebuilt from it and
`helm-build.json` moves to it.

One packing image, named by its digest, packs an unchanged chart to one package; two
images reporting the same build need not (Risks). The chart's identity is its package's
SHA-256, a `hashes` entry, which is also its OCI layer digest in `<prefix>-helm`: the store, the inventory, a deployer's check and
promotion's byte comparison agree on one digest. `make pack-chart HELM_PACK_IMAGE=` runs
the same packing for a developer outside a load. `make dist-helm`'s host packing and
`release_bom.package_chart`'s host-Helm packing are retired with their refusal of a host
Helm other than the pin. The containerised packing is this change's answer to there being
no provided Helm build that orders subcharts, not a general rule.

Decided by the owner, relayed by the coordinator. Rejected: the package SHA-256 of an
official Helm's output (it differs on every packing); a canonical repack of Helm's
archive in a pinned image (members sorted, fixed headers and gzip), the design's
recommendation before the patched build existed, which rewrites what Helm wrote; the same
repack on the host, whose compressor varies by machine; keeping the content digest as the
chart's identity, which changes the shared layout and leaves the stored bytes changing
under an unchanged version; and committing the image's digest beside the build, which the
owner declined.

### D2 — The inventory is written once to the inventory bucket

`make inventory` writes the inventory to `INVENTORY_BUCKET`, default
`$(AR_PROJECT)-inventories`, as `inventories/simple-compute-market/sha256-<hex>.cdx.json`,
where `<hex>` is the lowercase SHA-256 of the exact file uploaded: the file hashed is the
file uploaded, never re-serialized. The write is `gcloud storage cp
--if-generation-match=0` with content type `application/vnd.cyclonedx+json` and custom
metadata `arrived-by=load`, `principal=<gcloud config get-value account>` read at run time
and never written into the repository, and `tool-revision=<the full HEAD commit>`; a
metadata value holding a comma is refused before the write. When the precondition fails,
the object is read back, and the write is success only when the object hashes to its
name, never judged from gcloud's text. An inventory is never amended. The load's stdout is
exactly one line, `OK: simple-compute-market inventory sha256:<hex>`.

These are the store's facts, fixed with the deployer; an AR repository in place of the
bucket was weighed and ruled out by them.

### D3 — No command derives a release's record from an inventory

The deployer is the one producer of a committed release record: it applies layout 2's
record transform to the inventory that ran and runs `make check-release-bom` on the result.
This repository therefore offers no `release-bom` command; one offered later, for this
repository's own use, would never be a source of the committed record. The transform is
stated exactly in `published-packages.md` so an outside producer can apply it.

Decided by the owner, relayed by the coordinator ("make release-bom is optional").

### D4 — `make load` is composed of stages over one recorded build

`make load` runs, in order:

| Step | Writes |
|---|---|
| `load-build` | Nothing remote: builds everything once and writes the build record |
| `load-wheels` | `<prefix>-wheels`, generic: package `<distribution>`, version `<rev9>[-dirty]` |
| `load-images` | `<prefix>-docker`: each release and development image as `arkhai:<name>-<rev9>[-dirty]` and its bare `arkhai:<name>` (D17) |
| `load-charts` | `<prefix>-helm`, OCI: the chart at its version, or `<x.y.z>-dirty.g<rev9>` |
| `load-cli` | `<prefix>-cli`, generic: package `market`, version `<rev9>[-dirty]` |
| `inventory` | `INVENTORY_BUCKET`: the inventory, written once (D2) |

Every `<rev9>` and `-dirty` a stage writes is the build record's: `<rev9>` the first nine
hex of its `source-revision`, and `-dirty` exactly when its `uncommitted` is `true`.

`load-build` runs `make dist`, the version check (D12) on the wheelhouse and on the chart
it packs (D1), builds the binary and every declared image and development image from the
wheelhouse, checks the wheelhouse label (D10), and writes the build record, gitignored
under `.dist/` and no published interface. The record holds the load's destination as
`load-build` resolved it, defaults applied, so `load-build` takes the destination
parameters though it writes nothing remote:

```json
{"source-revision": "97f39de5e64198c66766d574eea6088ceea633f6", "uncommitted": false,
 "destination": {"project": "<AR_PROJECT>", "location": "<AR_LOCATION>", "prefix": "<AR_PREFIX>",
                 "inventory-bucket": "<INVENTORY_BUCKET>"},
 "wheelhouse": "<64 hex: wheelhouse digest>",
 "wheels": {"arkhai-kit-identity": {"file": "arkhai_kit_identity-0.8.0-py3-none-any.whl", "sha256": "<64 hex>"}},
 "chart": {"name": "arkhai-node-operator", "version": "0.9.0", "file": "arkhai-node-operator-0.9.0.tgz", "sha256": "<64 hex>"},
 "images": {"registry": "<local image id>", "dev-env": "<local image id>"},
 "binaries": {"market": "<64 hex>"},
 "pushed": {}}
```

Each stage pushes only what the record names to its one store and adds what it pushed to
`pushed`, the images' manifest digests among it. A stage refuses, uploading nothing, when
there is no record, when HEAD or the dirty state differs from the record, when a local
artifact no longer has its recorded identity, when a destination parameter is missing,
or when a destination parameter differs from the record's, naming the parameter and both
values. Run again, a stage replaces only its own revision's artifacts: a generic upload
cannot replace a file its version holds, so a stage deletes the revision's version of
each package it writes before uploading, as the load does today. `make inventory`, as the
last step or run alone, takes `INVENTORY_BUCKET`, refuses one differing from the
record's, and writes the inventory from the record alone, refusing unless every artifact
the record names has a pushed digest, so an inventory always describes one complete load
of one build into one environment; a retry after a failed bucket write is a plain `make
inventory`. Loading into another environment is a new `make load`, a new build: only
promotion moves a build between environments.

What a later load of the same revision leaves of an earlier build differs by kind. Its
images and chart stay in their OCI stores, retrievable by manifest digest, though their
tags move; a committed build's wheels are reproducible (D5), so the later load uploads
identical bytes. Its `market` binary, which is not reproducible, and an uncommitted
build's changed wheels and binary are replaced, so an earlier inventory of the revision
no longer has them in the environment: a deployer's check and a promotion refuse them by
digest (`deployment.md`, `releasing.md`'s "Only a load overwrites"). A build meant for
promotion is promoted before its revision is loaded again, or the later build is
validated in its place. The load keeps no earlier generic bytes.

`make load` takes `AR_PROJECT`, `AR_LOCATION`, `AR_PREFIX`, `INVENTORY_BUCKET` and
`HELM_PACK_IMAGE`; its stdout is exactly the `OK:` line, everything else — recipe echoes,
docker's and gcloud's progress, the steps' names — going to stderr; it exits non-zero
when any step refuses. A stage run alone resumes that load, and what it writes is
described by no stored inventory, so no deployment may run it, until `make inventory`
stores one. The developer push targets — `push-images`, `push-dev-images`, `push-charts`,
`push-cli`, `push-runtime-artifacts` — retire with `publish_artifacts.py`'s push
subcommands: the stages are steps of the release process's load, not developer aids. The
deployer calls only `make load`.

Decided by the owner. Rejected: retiring the push targets and keeping one `make load`
with no stage targets, the design's recommendation, which offers no step to retry without
a rebuild; the push targets kept as developer pushes, which write artifacts no inventory
describes and, from an edited tree, a clean build's names; stage targets that refuse to run
alone, which name steps no one can call.

The destination's binding and the retention by kind settle 24 F1 and 24 F2, decided by
the owner. Rejected for 24 F1: a pushed state per destination, which loads one build into
several environments, a promotion this change does not offer. Rejected for 24 F2: keeping
earlier generic bytes under names carrying their digests, which changes the names a
deployer reads and accumulates versions with no cleanup; refusing a replacement while an
inventory or deployment needs it, which needs deployed state this repository does not
hold (`releasing.md`, "What runs is recorded apart from what is built and how it is
deployed").

### D5 — Wheels are built under a declared `SOURCE_DATE_EPOCH`

Every Makefile that runs `uv build` exports `SOURCE_DATE_EPOCH=1580601600`, Hatchling's own
default, declared once in `python-version.md`'s "Build requirements" beside the backend
pin, and `check-build-requirements` refuses a Makefile that runs `uv build` without it or
with another value, as it refuses one without `UV_BUILD_CONSTRAINT`. No wheel's bytes
change, so no bump is owed. A release-tooling test builds one wheel with another
`SOURCE_DATE_EPOCH` in the outer environment and asserts its SHA-256 is unchanged; every
load's version check holds each rebuilt wheel to every record.

Rejected: `SOURCE_DATE_EPOCH=0`, which changes every wheel and bumps every distribution
for nothing a user sees; clearing the variable and relying on Hatchling's default, which
leaves the setting undeclared; doing nothing, which lets an ambient variable change every
wheel's bytes. Moving off 2020-02-02 is a release-wide bump, best taken with a backend pin
move.

### D6 — Layout 2 keeps the `file` kind

Layout 2 is the one layout every repository adopting this convention writes, and `file`
is in it for artifacts that are plain files. Its component is `type` `file`, with keys
`type`, `bom-ref`, `name`, `hashes`, identified by its SHA-256. This repository declares no
file, so a record holding one is refused as undeclared. Dropping it would narrow the
shared layout.

### D7 — The pod-labels value stays in this change, in its first round

A label reaches a running pod only through a chart a new load has stored, and a deployer
takes a chart only through an inventory from the new load, so landing the value before the
load advances nothing. Keeping it here costs one workflow and one chart bump. Rejected:
splitting it into a change of its own, which would close sooner and land nothing sooner.

### D8 — `AR_PREFIX` keeps its default

`AR_PREFIX` defaults to `$(AR_PROJECT)`, as `INVENTORY_BUCKET`'s default derives from
`AR_PROJECT`. `AR_PROJECT` and `AR_LOCATION` are required, which meets
`operational-commands.md`'s rule for a destination. Rejected: requiring it, which adds a
refusal inconsistent with the bucket's default.

### D9 — A tree is dirty when Git reports anything

A build is uncommitted when `git status --porcelain --untracked-files=all` prints anything:
staged and unstaged changes, untracked files Git does not ignore, and a submodule at
another commit. `helm package` packs an untracked file Git does not ignore, and Docker
build contexts take one, so counting tracked changes alone would leave such a build
unmarked. An uncommitted build's inventory records the nearest commit and
`arkhai:uncommitted` = `true`; its images, wheels and binary are named
`<name>-<rev9>-dirty` or `<rev9>-dirty`, and its chart is packed as
`<x.y.z>-dirty.g<rev9>` with `--version`, the `g` keeping a `<rev9>` of digits a
non-numeric SemVer identifier. A later dirty load of the same commit moves those names. An
uncommitted build is never released: `check-release-bom` and `check-release-record`
refuse a record with `arkhai:uncommitted` = `true`.

### D10 — The wheelhouse digest label survives

`load-build` keeps the `org.arkhai.wheelhouse-digest` check: every image built from the
wheelhouse carries its digest, and the build record holds it, so a stage refuses once the
wheelhouse has moved. The stored wheels are the ones the images installed, as
`releasing.md`'s "built, deployed and validated together" requires.

### D11 — The release checks read layouts 1 and 2 and stay offline

`release_bom.py` reads layouts 1 and 2. `make check-release-versions` holds each wheel's
SHA-256 against every record, and the chart against each record in that record's own
identity: a layout-1 record's content digest, computed from the package, and a layout-2
record's package SHA-256. Its subject is the package `PACKAGE=` names — the load's own —
or, with `TAG=`, that tag's record; it never packs. `make check-release-record TAG=` and
`make check-release-bom BOM=` accept a layout-2 record and refuse an inventory (its subject
has no version), `arkhai:uncommitted` = `true`, a `dev-image` component, and a missing or
malformed `arkhai:inventory` (`sha256:<64 hex>`). The reader holds every dirty name a
layout-2 document states to its `arkhai:uncommitted`, in an inventory or a record: an
image's tag carries `-dirty` and the chart's version is `<x.y.z>-dirty.g<rev9>` exactly
when it is `true`, `<rev9>` the first nine hex of `arkhai:source-revision`, and a
committed document's chart version carries no `-dirty` at all; every other combination is
refused, so a record stating `false` while naming a dirty artifact is never cut. The
wheels' and the binary's components state no `<rev9>[-dirty]` name: that is only their
version in the generic stores, which the load derives from the build record's source
revision and dirty state (D4), and a deployer from the inventory's
`arkhai:source-revision` and `arkhai:uncommitted`, holding the bytes to each component's
SHA-256. `check-release-bom` holds the record to
the declaration at the record's own `arkhai:source-revision`, read through git, and
refuses offline when the checkout lacks that commit, naming the fetch. Neither fetches the
inventory `arkhai:inventory` names. `make chart-content-digest PACKAGE=` serves layout-1
records. Each of these, and `make inventory`, exits 0 with one `OK:` line on stdout, or
non-zero with every refusal on stderr; run bare, each refuses, saying what it needs, and
changes nothing (`operational-commands.md`, "A repository offers its consumers commands,
not internals"). GNU make exits 2 whenever a recipe fails, whatever status the recipe
returned, so through `make` no command can tell a refusal from a bare run by its status,
and the contract promises none. The deployer trusts the `OK:` line only with exit 0, and
treats any other exit as a failed load.

With `TAG=` naming a layout-2 record, the chart is held to a layout-1 record of the same
version by nothing the check can compute: the record holds the package's SHA-256, the
layout-1 record a content digest, and the check never fetches the package. That pair is
refused, naming the chart, the version and the layout-1 record, and telling the user to
bump the chart. It arises only when a chart version spans both layouts, which this
change's own chart bump (D13) prevents for every layout-2 record it makes.

Release facts come only from this repository — its `releases/<semver>` branches and their
records — and never need cloud state, as the owner stated for R5: whether a chart's
version must move is judged against those records alone, and a version moves again
otherwise only on a deployer's report of a refusal (`versioning.md`).

Rejected: reading layout 2 only, which leaves `marketplace-v0.4.0` and `v0.5.0` unguarded;
`check-release-bom` reading the checkout's own declaration, whose verdict would follow
whatever commit the checkout holds. For the exit contract, settled by the owner on
planning's question: keeping 1 and 2 on the scripts while the targets promise only 0 and
non-zero, which offers a script path as the interface; and a second entry point beside
`make` keeping the three statuses. The spanning pair's refusal is the coordinator's,
taken up by the owner.

### D12 — The version check runs on every load

`load-build` runs the version check on clean and dirty loads alike. A dirty chart's
version is in no record and passes; a changed wheel at a released version is refused,
telling the developer to bump before committing. Skipping it on dirty loads would only
defer the refusal to the next clean load.

### D13 — Every chart takes `podLabels`, and the umbrella passes `global.podLabels`

Every chart takes `podLabels`, a map of strings, default `{}`:

```json
"podLabels": {"type": "object", "additionalProperties": {"type": "string"}, "default": {}}
```

An umbrella install sets `global.podLabels`, and a subchart installed alone — the
provisioning and bare-metal storefront charts are — sets `podLabels`:

```yaml
global:
  podLabels:
    arkhai.io/source-revision: "97f39de5e64198c66766d574eea6088ceea633f6"
```

Every workload pod a chart renders, the umbrella's own templates included, carries
`global.podLabels` merged with the chart's own `podLabels`, the chart's own winning, after
its selector labels. `global.podLabels` reaches a subchart under any parent, this
repository's umbrella or a deployer's own chart taking it as a dependency, as Helm's
globals do: no chart sets a default for `global.podLabels`, each reads it with an empty
default, and each subchart's schema admits it. Rendering refuses a key that collides with
a selector label. Helm test pods take no pod labels. The charts bump once. A deployment
selecting an image by digest sets no `pullPolicy: Always`: that is a deployer's values,
stated in the handbook; the charts' default stays `IfNotPresent`, and every chart already
takes `image.digest`.

Rejected: a per-subchart value alone, which the umbrella would repeat nine times; an
annotation, where the deployer sets a label.

### D14 — `make load` replaces `make load-candidate` outright

`make load-candidate`, its summary line, `AR_GENERIC`, `build-candidate` and the generic
`wheelhouse` and `chart` packages are removed with no compatibility path; a deployer
reads the inventory instead. Before 1.0.0 no interface owes backward compatibility
(`package-versions.md`), and the release read is `marketplace-v0.5.0`. Layout 1 stays
readable for the records already cut. `check-release-components`' enumeration rule names
`load`, its stages and `inventory` where it named the push targets and `load-candidate`.
The change index's "Unowned: the candidate store is named for the binary" row leaves at
closeout. Rejected: a `load-candidate` alias, which no caller wants and which is a second
path into the stores.

### D15 — Implementation cadence

Two rounds of two sessions each, each round reviewed before the next:

- **Round 1, offline.** Session 1: the pod-labels value on every chart, its schemas and
  collision refusal, the render tests (each chart alone, under the umbrella, under a
  stand-in parent), one chart bump, and its requirement. Session 2: the layout-2 reader,
  `check-release-versions` over both layouts with `PACKAGE=`, `check-release-record`,
  `check-release-bom` with its declaration rule, `chart-content-digest`, the exit
  contract, and the wheels' `SOURCE_DATE_EPOCH` with its check and test.
- **Round 2, the load.** Session 1: `helm-build.json`, the build check, `make pack-chart`
  over the `docker run` contract, `load-build` and its record with the wheelhouse label,
  dirty detection and the version check, and D16's tests and stand-in image. Session 2:
  the four stages with the bare tags, `make inventory` with its write, read-back, content
  type and metadata, `make load`'s single-line stdout and its test, the removals, and the
  handbook's and terms' text.

The first real load into dev is the last task of round 2's second session: that
implementation session runs `make load` under a session mode the owner grants, never into
pre-production or production. The load's parameters, its destination and
`HELM_PACK_IMAGE`, are supplied in the running session's environment by the coordinator
when the owner grants the mode, and are never written into this change's files, tasks,
evidence or commits. The session records only the `OK:` line, the inventory read back by
its name, and the packing image's digest beside the chart package's SHA-256 (D1). The load
is accepted on its own run's effects (`operational-commands.md`), and the round's review
and validation read what it recorded; the coordinator reports the `OK:` line on to the
deployer. Settled by the owner on planning's question, with the coordinator's condition.
Rejected: an evidence kind making a load, which makes every validation an external
mutation; a load the owner makes in a detour outside the plan.

### D16 — CI tests the packing path with public Helm, and no CI step proves determinism

The packing image is private, so CI cannot pull it, and only the packing needs it: every
other check reads a package, a record or git. CI tests:

- **unit tests, with no Docker**, through the runner seam the load's tests already use:
  the exact `docker run` arguments of D1 (the read-only chart mount, the output mount,
  `--user`, `HOME=/tmp`, `SOURCE_DATE_EPOCH=0`, the image reference with no `helm` after
  it, `--version` on a dirty build), the build check against the report string
  `version.BuildInfo{…}` and variants differing in each field, and each refusal;
- **the real-Helm cases under `HELM_REQUIRED=1`**, with `.helm-version`'s Helm, re-aimed at
  the checks of a package: the ignored-file check (`git check-ignore -z --stdin` over the
  package's member paths, replacing `git ls-files --others --ignored`), the refusal of a
  path stored twice, `.helmignore` coverage, and the content digest, none of which depends
  on member order;
- **a stand-in packing image** CI builds from the public Helm `.helm-version` pins, on a
  pinned base, with `helm` as its entrypoint, running the real `docker run` path end to end
  — the mounts, the emitted package's ownership, `HOME=/tmp`, `--version` — against a
  declared build matching the stand-in, and the build check's refusal against one that
  does not.

The patched Helm is not built in CI, and CI does not verify that packing is
deterministic; validation packs with the deployer's image and records its digest and the
package's SHA-256. `.helm-version` stays beside `helm-build.json`, pinning the official Helm
for CI, the render tests and every command but the packing, and its test holding
`tests.yml`'s `azure/setup-helm` to it stays.

### D17 — Every load moves the bare tags

`load-images` pushes each release and development image's bare `arkhai:<name>` beside its
revision name on every load, clean or dirty. A bare tag names the image the environment's
most recent `load-images` pushed, of any build, whether or not that load went on to store
its inventory: it is no build's own name, so a dirty load moving it takes no committed
build's name, and it does not mean a completed load. The inventory records no bare tag: a
purl's tag is the revision name. A load that fails after `load-images` leaves the bare
tags on a build with no stored inventory, and the chart in `<prefix>-helm` may be an
earlier load's; no deployment selects a bare tag. The charts' defaults keep naming
`arkhai:<stem>`.

Decided by the owner. Rejected: retiring the bare tags, the design's recommendation; then
moving them only on clean loads, read from `releasing.md`'s naming rule for uncommitted
builds, which protects a build's own names and not a pointer. For 24 F3, the owner kept
the bare tags' timing and corrected their meaning. Rejected: moving them in a final step
after the inventory is stored, the triage's recommendation, which would make a bare tag
name a completed load at the cost of a seventh step.

## Layout 2

Layout 2 is layout 1 (`published-packages.md`, "The bill of materials") with the
differences below; what is not listed is layout 1's, and the example is normative.

Kept from layout 1: CycloneDX 1.6, `version` 1, no serial number, timestamp or tools;
`metadata.lifecycles` `[{"phase": "post-build"}]`; the subject `application`, bom-ref and
name `marketplace`, one `vcs` reference to `https://github.com/arkhai-io/simple-compute-market`;
bom-ref `<kind>/<name>`; lowercase hex, 64 characters for SHA-256 and 128 for npm's
SHA-512; no registry host, project or path anywhere, so a purl carries no `repository_url`.

Different:

- the subject has no version; its properties are `arkhai:bom-layout` = `2`,
  `arkhai:source-revision` (the full commit, or the nearest one for an uncommitted build)
  and `arkhai:uncommitted` = `true` or `false`, always present;
- an image's purl tag is the name the load writes, `<name>-<rev9>`, with `-dirty` for an
  uncommitted build;
- a chart's identity is its package's SHA-256, a `hashes` entry, in place of
  `arkhai:content-digest`; an uncommitted chart's version is `<x.y.z>-dirty.g<rev9>`;
- the dirty names follow `arkhai:uncommitted` exactly: `-dirty` on every image's tag and
  `<x.y.z>-dirty.g<rev9>` as the chart's version when it is `true`, with `<rev9>` the
  first nine hex of `arkhai:source-revision`, and no `-dirty` in either when it is
  `false`; a reader refuses every other combination (D11);
- two kinds are added, `dev-image` and `file`.

| Kind | `type` | Keys | Version | Identity |
|---|---|---|---|---|
| `wheel` | `library` | `type`, `bom-ref`, `name`, `version`, `hashes`, `purl` | its own | SHA-256 of the wheel |
| `image` | `container` | `type`, `bom-ref`, `name`, `hashes`, `purl` | none | manifest digest |
| `dev-image` | `container` | as `image` | none | manifest digest |
| `chart` | `application` | `type`, `bom-ref`, `name`, `version`, `hashes` | its own | SHA-256 of the package |
| `binary` | `application` | `type`, `bom-ref`, `name`, `hashes`, `properties` (`arkhai:platform` = `linux/amd64`) | none | SHA-256 of the binary |
| `file` | `file` | `type`, `bom-ref`, `name`, `hashes` | none | SHA-256 of the file |
| `npm` | `library` | layout 1's | its own | layout 1's SHA-512 |

```json
{"bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
 "metadata": {"lifecycles": [{"phase": "post-build"}],
   "component": {"type": "application", "bom-ref": "marketplace", "name": "marketplace",
     "externalReferences": [{"type": "vcs", "url": "https://github.com/arkhai-io/simple-compute-market"}],
     "properties": [{"name": "arkhai:bom-layout", "value": "2"},
                    {"name": "arkhai:source-revision", "value": "<40 hex>"},
                    {"name": "arkhai:uncommitted", "value": "false"}]}},
 "components": [
   {"type": "container", "bom-ref": "image/registry", "name": "registry",
    "hashes": [{"alg": "SHA-256", "content": "<64 hex: manifest digest>"}],
    "purl": "pkg:oci/arkhai@sha256%3A<64 hex>?tag=registry-<rev9>"},
   {"type": "container", "bom-ref": "dev-image/dev-env", "name": "dev-env",
    "hashes": [{"alg": "SHA-256", "content": "<64 hex: manifest digest>"}],
    "purl": "pkg:oci/arkhai@sha256%3A<64 hex>?tag=dev-env-<rev9>"},
   {"type": "application", "bom-ref": "chart/arkhai-node-operator", "name": "arkhai-node-operator",
    "version": "0.9.0", "hashes": [{"alg": "SHA-256", "content": "<64 hex: package SHA-256>"}]},
   {"type": "library", "bom-ref": "wheel/arkhai-kit-identity", "name": "arkhai-kit-identity",
    "version": "0.8.0", "hashes": [{"alg": "SHA-256", "content": "<64 hex: wheel SHA-256>"}],
    "purl": "pkg:pypi/arkhai-kit-identity@0.8.0?file_name=arkhai_kit_identity-0.8.0-py3-none-any.whl"},
   {"type": "application", "bom-ref": "binary/market", "name": "market",
    "hashes": [{"alg": "SHA-256", "content": "<64 hex: binary SHA-256>"}],
    "properties": [{"name": "arkhai:platform", "value": "linux/amd64"}]}]}
```

**The record transform.** A release's record is the inventory that ran with the
`dev-image` components dropped, the subject's `version` set to the release semver, and
`arkhai:inventory` = `sha256:<64 hex>`, the source inventory's document digest, added to
the subject's properties; `arkhai:bom-layout` stays `2`, and nothing else changes. The
deployer applies it (D3).

## Risks / Trade-offs

- **The packing rests on a supplied digest.** The repository checks only what the image
  reports (D1); an image reporting the declared build with other code would pass, and
  may pack other bytes. A load through such a second image pushes them under an
  unchanged, unreleased chart version to `<prefix>-helm`, overwriting the chart an
  earlier load stored there; a released version is refused by the version check, which
  holds the package's SHA-256 to every layout-2 record. Preventing a second image that
  reports the same build is the deployer's, who supplies one image by digest; validation
  records the digest that packed.
- **Two Helms.** `.helm-version`'s official Helm renders and tests; the packing build
  packs. A chart change that renders under one and packs differently under the other is
  caught only at validation.
- **Bare tags move on every load**, dirty ones included, and before the inventory is
  stored (D17), so a consumer that follows one may run an uncommitted build, or one whose
  load failed. No deployment selects one.
- **A reload of a revision strands an earlier build's generic artifacts** (D4): the
  `market` binary of a committed build, and an uncommitted build's changed wheels and
  binary. The earlier inventory's images and chart stay retrievable by digest; a
  deployer's check and promotion refuse what was replaced.
- **A stage run alone leaves artifacts no inventory describes** until `make inventory`
  runs (D4); nothing may deploy them.

## Open Questions

None. The packing image's reference is a parameter the deployer supplies, and an official
Helm release carrying #32670 moves `helm-build.json` when one exists (D1). Planning, on
2026-12-19, raised two questions, which the owner settled without another design review:
the exit contract `make` can deliver (D11) and the step that makes the first real load
(D15). With them, the owner took up the coordinator's refusal of a chart version spanning
both layouts (D11).
