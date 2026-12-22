# Design: load-builds-as-inventories

## Context

`make load-candidate` (`load_candidate.py`) builds the wheelhouse once, checks its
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
([`releasing.md`](../../../../docs/guidance/engineering/releasing.md)); a deployment checks
each artifact against its inventory
([`deployment.md`](../../../../docs/guidance/engineering/deployment.md)); an artifact whose
name outlives a build is packed deterministically and checked by its own members
([`packaging.md`](../../../../docs/guidance/engineering/packaging.md)); a version moves on the
repository's own record of releases
([`versioning.md`](../../../../docs/guidance/engineering/versioning.md)); and a repository
offers its consumers commands
([`operational-commands.md`](../../../../docs/guidance/engineering/operational-commands.md)).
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

Round 1 implemented the pod-labels value and the offline release checks, with layout 2's
reader in `scripts/release_bom.py`. Its triage returned the change to design on the
owner's word: the reader is the layout's only executable form, it names this repository's
subject, vcs link and namespaces, and every other repository adopting the convention would
write its own, as two readers of one layout had already drifted on the dirty names (the
triage's 79.1). What the redesign found:

- **The four tool wheels in `tools/` are release components.** `arkhai-injected-time`,
  `-keyset-aead`, `-request-replay` and `-eventing` are declared in
  `manifests/release-components.json`, because published packages depend on them, and reach
  a public channel only as bytes of a marketplace release. A tool wheel outside the
  declaration has no channel here.
- **Adopters do not all import Python.** An adopter may keep its release tooling in another
  language, and may already have its own reader; a Python library serves only those that
  can import it, so only something language-neutral holds every reader to one set of
  rules.
- **Every adopter packs its chart with the same Helm packing image** (D1), so the packing
  contract is theirs as much as this repository's.
- **The release checks run under the host's plain `python3`,** standard library only, and
  promise no network and no credential (`published-packages.md`, "The release record").

## Goals / Non-Goals

**Goals.** One `make load` stores every declared artifact in the repository for its kind,
writes the build's inventory once to the inventory store, and prints its digest; an
edited tree's build is marked in every name it owns and in its inventory; the chart packs
to identical bytes under one packing image, named by its digest, so it is identified by
its package's SHA-256; `check-release-bom`
holds a layout-2 record to the declaration offline; every chart takes a pod-labels value.
Layout 2, its writer, its record transform, the chart's package checks and the packing
contract are one tool wheel, `arkhai-build-inventory`, which any adopter of the convention
imports, with committed test vectors that hold a reader in any language to the same rules.

**Non-goals.** What a deployer does with a load: deploying, promoting, copying a build
between environments, recording what runs. Making images or the binary reproducible.
Immutable tags. A command that derives a release's record from an inventory (D3, D24).
Publishing, pushing or otherwise distributing the tool wheel (D22). A command-line interface
to the wheel, and store writes in it (D18).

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
digest supplied. The evidence a session or a validation records beside the package's
SHA-256 is the build the image reports, never the image's reference or digest, which
identify the deployer's private image and are part of the `HELM_PACK_IMAGE` value never
written into this repository (D15). The build is Helm at upstream commit `7dd2eb88`, which carries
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
Helm other than the pin. The containerised packing is the answer of this change, and of
every adopter packing with the same image, to there being no provided Helm build that
orders subcharts; it is no rule of the engineering guidance. Its contract — the declared
build's format, the build check over the image's report, the digest refusal and the exact
`docker run` — is the tool wheel's `packing` module (D18); `helm/helm-build.json` stays this
repository's declaration, as each adopter declares its own.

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
This repository's Makefile therefore offers no `release-bom` command; one offered later, for
this repository's own use, would never be a source of the committed record. The transform
is stated exactly where layout 2 is defined (D23), so an outside producer can apply it, and
the tool wheel offers it as a function any producer may call (D24).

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

As implemented, the build record keeps the development images in a map of their own,
`development-images`, beside `images`, so `make inventory` marks them `dev-image` from the
record alone, without reading the declaration. A stage reads each pushed identity from the
store's state — an image's one repo digest in `<registry>/arkhai`, refused unless there is
exactly one, and the chart package's SHA-256 — never from Helm's or Docker's push output;
the repo-digest check runs after the push, since the digest exists only then. A record
missing a key gets no named refusal: the record is the load's own file, and the guard would
serve no case.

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
default, read from the root declaration `.source-date-epoch` (D27) and described in
`python-version.md`'s "Build requirements" beside the backend pin, and
`check-build-requirements` refuses a Makefile that runs `uv build` without exporting it from
that declaration, as it refuses one without `UV_BUILD_CONSTRAINT`. No wheel's bytes
change, so no bump is owed. A release-tooling test builds one wheel with another
`SOURCE_DATE_EPOCH` in the outer environment and asserts its SHA-256 is unchanged; every
load's version check holds each rebuilt wheel to every record.

The root Makefile's export reaches every recipe it runs, its `docker build`s among them,
which buildx passes it to as a build argument; nothing reads an image's member times, and
the packing build sets its own `SOURCE_DATE_EPOCH=0` (D1), so the export is not scoped to
the wheel targets. `python-version.md` states its reach.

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

As implemented, `load-build` alone reads the wheelhouse digest: it refuses an image whose
label is another digest, and a wheelhouse whose digest moved during the build. No stage
reads the record's `wheelhouse`; the build record holds each wheel's SHA-256, and the
wheels' stage refuses a wheel that is no longer it, which refuses the same moves.

### D11 — The release checks read layouts 1 and 2 and stay offline

`release_bom.py` reads layouts 1 and 2: it dispatches on `arkhai:bom-layout`, a layout-2
document to the tool wheel's reader under this repository's profile and a layout-1 record
to the reader kept here (D25). `make check-release-versions` holds each wheel's
SHA-256 against every record, and the chart against each record in that record's own
identity: a layout-1 record's content digest, computed from the package, and a layout-2
record's package SHA-256. Its subject is the package `PACKAGE=` names — the load's own —
or, with `TAG=`, that tag's record; it never packs. `make check-release-record TAG=` and
`make check-release-bom BOM=` accept a layout-2 record and refuse an inventory (its subject
has no version), `arkhai:uncommitted` = `true`, a `dev-image` component, and a missing or
malformed `arkhai:inventory` (`sha256:<64 hex>`). The reader holds every dirty name a
layout-2 document states to its `arkhai:uncommitted`, in an inventory or a record — the
rule is the wheel's reader's (D28): an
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
its selector labels. The umbrella's own templates render no pod today — they are its Helm
tests' shared ConfigMap, Secret and ExternalSecret — so its helper is included nowhere,
and its comment says so. `global.podLabels` reaches a subchart under any parent, this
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

### D15 — Round 1's cadence, and the first real load

Round 1 implemented, offline, in two sessions: the pod-labels value on every chart, its
schemas, collision refusal, render tests and chart bump; and the layout-2 reader, the
release checks over both layouts, `check-release-bom`, `chart-content-digest`, the exit
contract and the wheels' `SOURCE_DATE_EPOCH`. Its triage returned the change to design for
the tool wheel, and the remaining rounds are D30's.

The first real load into dev is the last task of the load round's last session (D30): that
implementation session runs `make load` under a session mode the owner grants, never into
pre-production or production. The load's parameters, its destination and
`HELM_PACK_IMAGE`, are supplied in the running session's environment by the coordinator
when the owner grants the mode, and are never written into this change's files, tasks,
evidence or commits. The session records only the `OK:` line, the inventory read back by
its name, and the digests of this repository's own images beside the chart package's
SHA-256, never the packing image's reference or digest (D1). Decided by the owner, on the
coordinator's note in round 2's triage (workflow log seq 142): the packing image's digest
identifies the deployer's private image, so it is held to the parameter's rule. The load
is accepted on its own run's effects (`operational-commands.md`), and the round's review
and validation read what it recorded; the coordinator reports the `OK:` line on to the
deployer. Settled by the owner on planning's question, with the coordinator's condition.
Rejected: an evidence kind making a load, which makes every validation an external
mutation; a load the owner makes in a detour outside the plan.

### D16 — CI tests the packing path with public Helm, and no CI step proves determinism

The packing image is private, so CI cannot pull it, and only the packing needs it: every
other check reads a package, a record or git. CI tests:

- **unit tests, with no Docker**, in the tool wheel's suite through its `packing` module's
  runner seam (D29):
  the exact `docker run` arguments of D1 (the read-only chart mount, the output mount,
  `--user`, `HOME=/tmp`, `SOURCE_DATE_EPOCH=0`, the image reference with no `helm` after
  it, `--version` on a dirty build), the build check against the report string
  `version.BuildInfo{…}` and variants differing in each field, and each refusal;
- **the real-Helm cases under `HELM_REQUIRED=1`**, with `.helm-version`'s Helm, re-aimed at
  the checks of a package of this repository's chart, and kept in `scripts/tests` since they
  test `helm/` (D29): the ignored-file check (`git check-ignore -z --stdin` over the
  package's member paths, replacing `git ls-files --others --ignored`), the refusal of a
  path stored twice, `.helmignore` coverage, and the content digest, none of which depends
  on member order; the wheel's own member-check tests use package tarballs they write and
  need no Helm;
- **a stand-in packing image** CI builds from the public Helm `.helm-version` pins, on a
  pinned base, with `helm` as its entrypoint, running the wheel's real `docker run` path end
  to end from `tests.yml`
  — the mounts, the emitted package's ownership, `HOME=/tmp`, `--version` — against a
  declared build matching the stand-in, and the build check's refusal against one that
  does not.

The stand-in test's registry is published on the port it listens on, so its `127.0.0.1`
address is the same wherever the Docker daemon runs: Docker Desktop's daemon cannot reach a
remapped host port. The stand-in covers the mounts, the emitted package's ownership and
`--version`; `HOME=/tmp` is held by the argument list's unit tests and vectors, since no
stand-in case would fail without it.

The patched Helm is not built in CI, and CI does not verify that packing is
deterministic; validation packs with the deployer's image and records the build the image
reports beside the package's SHA-256, never the image's reference or digest (D1).
`.helm-version` stays beside `helm-build.json`, pinning the official Helm for CI, the
render tests and every command but the packing, and its test holding `tests.yml`'s
`azure/setup-helm` to it stays.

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

### D18 — The tool wheel holds the layout, its writer and transform, the chart's package checks and the packing contract

What an adopter's build and checks do with a document, a chart package and the packing
image is one tool wheel (D20), so no adopter writes its own and two readers cannot drift.
It holds:

- the layout-2 reader, with the dirty-name rule;
- a deterministic layout-2 inventory writer;
- the record transform (D24);
- the chart package's member checks, reading name, version, SHA-256 and members from the
  package alone;
- the packing contract: reading a declared packing build, checking an image's `helm version`
  report against it field by field, refusing an image reference with no `@sha256:` digest,
  the exact `docker run` of D1, and the run itself through a runner seam.

It is in two layers. The core — reader, writer, transform, member checks and the build
check over a report string — is pure: standard library only, no subprocess, no network,
no credential, so a consumer that only reads documents imports nothing that runs a
process. The calls out are modules the core never imports: `git`, the ignore helper
running `git check-ignore -z --stdin` over a package's member paths, and `packing`, the run
through Docker.

With no dependency, the member checks read `Chart.yaml`'s name and version by pattern, as
`scripts/release_components.py`'s `chart_field` does, since the standard library has no
YAML parser.

Out of it: the layout-1 reader and the content digest (D25); the wheelhouse digest, D10's
label, which is this repository's; the declaration of release components; and the store
writes — the bucket, the registries, `gcloud` — which take a destination and credentials,
and are each repository's own load.

Beside the library, the wheel carries test vectors (D23, D29): committed valid and refused
layout-2 documents, `helm version` report strings with the declared build and each
verdict, and the expected `docker run` argument lists for a clean and a dirty build; each
refused case names its refusal by a stable code and the component or field it names, never
by message text. The vectors are package data, inside `build_inventory`, so the built wheel
ships them and a Python adopter pinning the wheel reads them through
`importlib.resources.files("build_inventory") / "vectors"` with no checkout of this
repository; the wheel's own tests read them the same way. An adopter whose tooling is in
another language keeps its own implementation and runs the vectors, read from this
repository at a pinned revision, so every reader is held to one set of rules whether or not
it imports the wheel.

Decided by the owner: the packing contract joins because every adopter packs with the same
Helm packing image; the vectors because a Python import serves only the adopters that can
make one; the vectors as package data, settling the coordinator's question for an adopter
(workflow log seq 117), so a pinned wheel carries the cases its reader was tested against.
Rejected: the vectors in the source tree only, beside `src/`, which leaves a Python adopter
of the built wheel to pair its version with a repository revision itself; the reader
alone, or without the writer, which leaves every adopter its own serializer; the store writes, which tie the library to one store's facts and to
credentials; the packing contract kept here, the design's recommendation, which every
adopter of the one image would copy; a command-line interface beside the vectors, deferred
until an adopter in another language asks to switch (Open Questions); the library with no
vectors, which holds no reader in another language; vectors with no wheel, which leaves the
Python adopters to copy.

### D19 — The wheel's interface: its operations, and a profile each repository sets

A repository's own facts reach the wheel as a `Profile` value it constructs; everything else
is the layout's own: CycloneDX 1.6, `version` 1, `post-build`, the `arkhai:` property names,
the kinds and their keys, bom-ref `<kind>/<name>`, the tag grammar `<name>-<rev9>[-dirty]`,
the dirty chart version, the hash grammar, and no URL but the vcs link.

```python
# build_inventory — the pure core
from build_inventory import (Profile, Names, parse, write_inventory, record_from_inventory,
                             Wheel, Image, Chart, Binary, File, Npm,
                             read_chart_package, PackingBuild, check_report,
                             pack_arguments, BomRefused)

SCM = Profile(subject="marketplace",
              vcs="https://github.com/arkhai-io/simple-compute-market",
              oci_namespace="arkhai", npm_group="@arkhai",
              platforms=("linux/amd64",))

bom = parse(data, SCM, source="inventory.cdx.json")   # a Bom, or BomRefused with every refusal
bom.is_inventory, bom.source_revision, bom.uncommitted, bom.digest
bom.revision_name          # "97f39de5e" or "97f39de5e-dirty"
for c in bom.components:   # kind, name, version, identity (hex), tag (an image's purl tag),
    ...                    # file_name (a wheel's purl file_name); each None for other kinds

names = Names(source_revision, uncommitted)
names.revision             # what bom.revision_name returns: the generic stores' version
names.image_tag("registry")        # "registry-97f39de5e-dirty"
names.chart_version("0.9.0")       # "0.9.0-dirty.g97f39de5e"; "0.9.0" when committed

data = write_inventory(SCM, source_revision="97f39de5e64198c6…", uncommitted=False, components=[
    Image("registry", digest="ab12…"), Image("dev-env", digest="cd34…", development=True),
    Chart("arkhai-node-operator", version="0.9.0", sha256="ef56…"),
    Wheel("arkhai-kit-identity", version="0.8.0",
          file_name="arkhai_kit_identity-0.8.0-py3-none-any.whl", sha256="0a1b…"),
    Binary("market", sha256="2c3d…", platform="linux/amd64")])

record = record_from_inventory(data, SCM, semver="0.6.0")  # refuses a document no inventory

package = read_chart_package(path, ignored=lambda paths: set())  # name, version, sha256, members
build = PackingBuild.parse(Path("helm/helm-build.json").read_bytes())
problems = check_report(report_text, build)                      # [] or a refusal per field
argv = pack_arguments(image="…@sha256:…", chart_dir=…, out_dir=…, uid=1000, gid=1000,
                      version=names.chart_version("0.9.0"))      # refuses an image with no digest

from build_inventory.git import ignored_under     # ignored_under(chart_dir) -> the ignored callable
from build_inventory.packing import pack          # build check, then package; returns its path
```

A refusal is `Refusal(code, where, message)`, and `BomRefused.refusals` lists every one; the
code and `where` are what the vectors assert, the message free text. The writer is
deterministic: keys in the normative example's order, components sorted by bom-ref,
`json.dumps(…, indent=2)` and a final newline, so one build record gives one byte string and
one object name (D2). The transform writes in the same form: layout 2 promises its fields and
values unchanged, not its bytes.

How the reader groups its refusals: a component with an unknown key is still judged in its
other fields, so every fault of one component is listed together, and a refused subject
revision or flag stops the components' names being judged against it, so the subject's one
fault is one refusal. A bom-ref named twice is refused (`duplicate-component`), since
CycloneDX holds a bom-ref unique and a deployer's lookup by bom-ref needs one component; the
frozen layout-1 reader keeps a repeat for `check-release-record` to name. `pack_arguments`
takes `version` only for an uncommitted build, `<x.y.z>-dirty.g<rev9>`, and refuses any
other: a committed build passes `None` and gets no `--version`, so a caller passes
`names.chart_version(v)` only when the build is uncommitted, and the example above is the
uncommitted case.

Every caller uses these alone: this repository's release checks call `parse` through the
dispatch (D25), whose layout-1 reader builds the wheel's own `Bom` and `Component`; the
version check and `chart-content-digest` compute layout 1's content digest from
`members`; `load-build` calls `packing.pack` and `read_chart_package`; the stages name
their artifacts through `Names`; `make inventory` calls `write_inventory`; an adopter's
build makes the same calls under its own profile; a deployer reading documents calls
`parse`, `revision_name`, `Component.tag`, `Component.file_name` and
`record_from_inventory`, the core alone: this repository's deployer finds a wheel in the
generic store by its distribution, the revision name and its file name (D4), each from the
parsed document. An
adopter in another language meets the vectors, whose manifest states each case's profile
under the same field names:

```json
{"profile": {"subject": "example", "vcs": "https://git.example.org/example/product",
             "oci_namespace": "example", "npm_group": "@example", "platforms": ["linux/amd64"]},
 "cases": [{"file": "refused/committed-dirty-image-tag.cdx.json",
            "refusals": [{"code": "dirty-name", "where": "image/server"}]}]}
```

Decided by the owner, settling 60 F1: a parsed component gives a wheel's `file_name`, which
the reader validates and would otherwise drop, so no deployer parses a purl. Rejected for
60 F1: an operation returning a wheel's location, which puts D4's layout of this
repository's generic store into the wheel, as D18 refuses the store writes; the deployer
parsing the purl itself, a second copy of the format rule. Rejected: a profile document
each repository commits, a file and a format for what a value gives; only the subject and vcs link as parameters, which makes the OCI namespace, npm
group and platform layout facts an adopter may not share; a reader accepting any subject
for its caller to compare, which moves a rule out of the reader.

### D20 — `arkhai-build-inventory`, a standalone component in `tools/build-inventory/`

The wheel is distribution `arkhai-build-inventory`, import `build_inventory`, in
`tools/build-inventory/`, laid out as `tools/README.md`'s standalone components are: its own
`LICENSE` (MIT) and semantic version, its README as its interface, a Makefile with `build`,
`test` and `typecheck`, a structure test holding its boundary since `make
check-architecture` does not read `tools/`, and the root `make test-build-inventory` in
`make test` and the Tests workflow's matrix. It depends on no internal package and on no
distribution at all, and declares `requires-python = ">=3.10"`, as `arkhai-injected-time`
does. It is in neither `make dist` nor `make dist-release`: nothing here installs it (D21).
Its Makefile reads the build pins every Makefile reads (D27). Rejected:
`arkhai-bill-of-materials`, after the format's name, under which the packing contract sits
oddly; `arkhai-release-tools`, too broad for a later split to take apart.

### D21 — This repository's scripts import the wheel's source

`scripts/release_bom.py` puts `tools/build-inventory/src` on `sys.path` beside its own
directory, as the scripts already reach each other, so every release check keeps running
under the host's plain `python3`, offline, with no build, no uv and no Hatchling on a fresh
checkout, and a deployer's `make check-release-bom` needs what it needs today. The load
imports it the same way, so the checks and the load run one form of the library. The checks
run the wheel's source, not its built bytes; the wheel's own suite and build target cover
the built form. `scripts/` has no project and no lock, so `packaging.md`'s "Internal
packages are consumed as built artifacts" does not reach it, and the scripts' import is
stated where they are described.

The scripts take the wheel's names from `release_bom`, which re-exports them, and never
import `build_inventory` directly: such an import works only once `release_bom` has put the
source on the path, an order no import sorter keeps. Importing the source runs nothing, so
`tools/README.md`'s rule that a standalone component is not invoked through `scripts/`
still holds, and its `build-inventory/` entry says so. `published-packages.md`'s "The
release record" describes how the checks reach the wheel, since its rule that they run
offline with nothing installed needs that how and why beside it, and states the promise
rather than how the tests show it.

Decided by the owner, who expects the checks eventually to install the published wheel at a
pinned version (Open Questions). Rejected: the checks under `uv run --offline` with the
built wheel from `.dist`, which fails offline on a fresh checkout without Hatchling cached
and breaks the checks' promise; the same online; a copy of the modules in `scripts/`;
installing a published wheel, which does not yet exist.

### D22 — This repository builds the wheel and distributes it nowhere

The wheel is built here, by its Makefile's `build`, and nothing more: it is no release
component, this repository offers no target pushing it, names no store for it, and does
not publish it to PyPI in this change. Making it available to other repositories is the
owner's or the coordinator's, done outside this repository, and is no responsibility of
it. The tools are to move to a repository of their own, which publishes them independently
and lists them on PyPI; until then the tool wheels that are release components stay so,
and this one stays out of the declaration rather than join it only to leave again.

Decided by the owner. Rejected: publication deferred to an unowned row with a git reference
to a full commit as the shared form, the design's first recommendation; a push target to a
Python-format repository refusing a version already held with other bytes, the design's
second; joining the release components, which would take it out again when the tools move;
a release line of its own, a second release process.

### D23 — The wheel's README, its vectors and the `build-inventory` capability define layout 2

The wheel's README is its interface and states layout 2 whole — the kinds, the normative
inventory and record, the dirty-name rule, the record transform — and the packing
contract; the vectors under `tools/build-inventory/src/build_inventory/vectors/`, package
data the built wheel ships (D18), are its normative cases, layout 2's set in
`vectors/layout-2/` with its manifest. A new
capability, `build-inventory`, holds their requirements, as each of `injected-time`,
`keyset-aead` and `eventing` holds its component's. `deployment-state` keeps this
repository's use of them — its profile, the release record's rules, the load — and cites
the capability. `published-packages.md` keeps this repository's instance and the record's
rules, citing the README, and describes layout 1 only by a plain-text pointer to
`published-packages.md` at `marketplace-v0.5.0` (`git show
marketplace-v0.5.0:docs/guidance/repository/published-packages.md`), which the citation
check does not resolve. Rejected: the layout's requirements kept in `deployment-state` with
the README citing them, which puts an adopter's contract inside this repository's
deployment capability; layout 1 described in full on this branch, where the release
branches already hold it unchanging (37 O3).

The vectors, the README's examples and normative inventory, and the wheel's tests are
written under a neutral example profile — subject `example`, vcs link
`https://git.example.org/example/product`, namespace `example`, group `@example` — with
neutral artifacts (`server`, `example-chart`, `example-lib`, `example-cli`,
`example-widget`), never this repository's profile or artifacts, which D19's `SCM` and
`deployment-state` keep. The wheel's structure test holds its modules, its vectors, its
README and its project to naming no market concept, as its siblings' hold their source; it
admits only the layout's own five `arkhai:` property names, which every reader reads and
which only a new layout could rename, and the distribution's name. Decided by the owner in round 2's triage
(73 O2, workflow log seq 130): the design for a tool is applicable as a standalone
open-source library other companies could adopt. Rejected: this repository's profile in
the vectors, as section 3 first wrote them; a structure test admitting any `arkhai:<word>`,
which lets a market term pass as a property name.

### D24 — The record transform is a function of the wheel, and no command

`record_from_inventory` applies layout 2's transform, refusing a document that is no
inventory, and writes the record in the writer's form. This repository's Makefile offers no
command applying it (D3). The deployer stays the one producer of a committed record: it
calls the function or applies the published transform itself, and `make check-release-bom`
checks either. Rejected: a `make release-bom` target, which D3's reasoning refuses, since
only the deployer knows which inventory ran.

### D25 — Layout 1, the content digest and the dispatch stay in this repository

`scripts/release_bom.py` keeps this repository's `Profile`, a layout-1 reader, the content
digest (`dirhash` over `read_chart_package(...).members`, served by `make
chart-content-digest`) and `files_digest` for the wheelhouse label (D10). It dispatches on
`arkhai:bom-layout`: `2` to the wheel's `parse` under the profile, `1` to its own reader,
both returning the wheel's `Bom` and `Component`, so each check sees one type. The layout-1
reader is frozen — no new layout-1 record is cut — and copies the few field checks it needs
rather than importing the wheel's private helpers, so the wheel's interface stays its
public operations. Rejected: layout 1 as a variant inside the wheel, which no adopter has a
record of; the content digest in the wheel, which serves only layout 1, unless an adopter
shows another use (Open Questions).

### D26 — The wheel's version is its own, apart from the layout's number

The wheel starts at `0.1.0` and is versioned under `package-versions.md`'s rules before
1.0.0, held by `make check-version-bumps` and, being no release component, not by `make
check-release-versions`. Its version moves whenever its bytes do, so a version once
distributed never names other bytes. Layout 2 is a versioned contract apart from it
(`versioning.md`, "A versioned contract is never changed in place"): a layout 3 is a new
value read beside `2`, with a vector set beside `vectors/layout-2/`, never an edit of
either.

### D27 — The wheels' timestamp is read from `.source-date-epoch`

A root file, `.source-date-epoch`, holds `1580601600`, beside `.python-version` and
`.helm-version`. Every Makefile that runs `uv build`, the wheel's among them, exports it as
it exports `UV_PYTHON`:

```make
export SOURCE_DATE_EPOCH := $(or $(shell cat ../../.source-date-epoch 2>/dev/null),$(error ../../.source-date-epoch not found))
```

`check-build-requirements` reads the value from the file, refusing a Makefile running `uv
build` that does not export it from there and a file holding anything but a non-negative
integer; `python-version.md`'s "Build requirements" names the file. Decided by the owner
(37 O1). Rejected: the literal in every Makefile, which states one value in each of the 52
Makefiles that run `uv build`; one
shared include for all three build pins, which rewrites how the other two reach every
Makefile.

### D28 — The fixes round 1's triage accepted land in the wheel and the checks

- **The committed chart's dirty version (79.1):** a committed document's chart version
  carrying `-dirty` at all is refused, in the wheel's reader, with vectors for a committed
  document naming a dirty image tag or a dirty chart version, held through
  `check-release-record` too.
- **Full-string matching (35 F1):** every field and purl is matched whole (`fullmatch`), in
  the wheel's reader and in the layout-1 reader, which shares the flaw, with vectors and
  tests refusing a trailing newline on `arkhai:inventory`, a hash and a purl.
- **Every compared tag (35 F2):** a refused `check-release-versions` names, on one more
  stderr line, every tag it compared, tested over one matching and one conflicting record.

The dirty-name rule's sentence enters the README and `published-packages.md` with the code
that holds it.

### D29 — The wheel's tests, and those kept here

The wheel's `make test` runs `mypy --strict`, its unit tests and its vectors. Its structure
test holds that it imports only the standard library and no internal package, that the
core imports neither `subprocess` nor its `git` and `packing` modules, and that the built
wheel carries every file under `build_inventory/vectors/`, each manifest among them (D18).
The generic cases of `scripts/tests/test_release_bom.py` move into it, with package tarballs
the tests write, and the `packing` module's runner-seam tests of D16. `scripts/tests` keeps the layout-1 reader's,
the dispatch's and the checks' tests, as tooling tests apart from the component's, and the
real-Helm cases over this repository's chart (D16). The stand-in packing image's end-to-end
test stays in `tests.yml`, driving the wheel's `packing` module.

A package's SHA-256 is tested over fixed bytes embedded in the test, since a package
compressed at run time varies with the time and the zlib build. The external-process tests
run unskipped, since Git, `make` and `uv` are on every runner, and the component's
`test-unit` runs them, as its siblings' do. `test_load_stages.py` runs the load's six
command lines in order and checks the inventory's identities against the build record,
which shows that what the stages record is what the inventory lists; the
`inventory_components` cases test the mapping alone.

### D30 — Implementation cadence after round 1

Two more rounds, each reviewed before the next:

- **Round 2, the wheel, in three sessions.** Session 1: its core — the layout-2 reader with
  D28's fixes, the writer, the transform, the pure member checks and the `git` helper,
  `Names`, the vectors, the README, the structure test, `make test-build-inventory` in CI's
  matrix, and the `build-inventory` capability's requirements. Session 2: this repository
  onto it — `release_bom.py`'s profile, frozen layout-1 reader and dispatch, the checks
  over it, D28's F2, the tests kept here, D27's `.source-date-epoch`, and the documents of
  D23 and D31. Session 3: the packing contract — the `packing` module, `helm-build.json`,
  `make pack-chart`, the real-Helm cases re-aimed, and the stand-in image (D16).
- **Round 3, the load, in two sessions.** Session 1: `load-build` and its record (D4, D9,
  D10, D12), and the four stages with the bare tags. Session 2: `make inventory` through the
  wheel's writer, `make load`'s single stdout line, the removals, the handbook and terms,
  and the first real load into dev (D15).

The wheel's interface, packing included, is reviewed whole before anything writes an
inventory through it, and the wheel's rounds come before the load's because a load written
first against `release_bom.py` would then be moved into the wheel and tested again. Rejected: the packing moved into the load's round, which reviews the
packing interface only once its first caller uses it; a round for the core alone, worth an
extra cycle only if an adopter needed the core first; one round of all the rest, which
reviews the interface only once the load depends on it.

### D31 — The public-channel rule is scoped to the marketplace release components

`published-packages.md` and `ARCHITECTURE.md` state that nothing in the marketplace
release components reaches a public channel but the bytes a deployment validated. The tool
wheel is no release component, so the rule does not reach it, and it extends to any later
tool wheel without naming one; the tool wheels that are release components stay under it.
`deployment-state`'s "Continuous integration publishes nothing" is unchanged. Decided by
the owner. Rejected: the rule amended to name this wheel as its one exception, the design's
recommendation, which names packages; a row in `AGENTS.md`'s exceptions table, which holds
exceptions to shared guidance only, where `rules.md` has a repository's own rule amended,
never excepted.

## Layout 2

Layout 2 is stated whole here, as the wheel's README states it (D23); the example is
normative, and what a profile sets (D19) is shown with this repository's values. Layout 1,
in which the records through `marketplace-v0.5.0` are cut, is `published-packages.md` at
that tag.

- The document is CycloneDX 1.6, `version` 1, with no serial number, timestamp or tools,
  and `metadata.lifecycles` `[{"phase": "post-build"}]`; its identity is the SHA-256 of its
  bytes as stored.
- The subject is an `application` whose bom-ref and name are the profile's subject
  (`marketplace`), with one `vcs` reference, the profile's vcs link
  (`https://github.com/arkhai-io/simple-compute-market`), and the properties
  `arkhai:bom-layout` = `2`, `arkhai:source-revision` (the full commit, or the nearest one
  for an uncommitted build) and `arkhai:uncommitted` = `true` or `false`, always present.
- A document whose subject has no version is a build's inventory. A release's record has
  the release semver as its subject's version and carries `arkhai:inventory` =
  `sha256:<64 hex>`, the inventory's document digest, as a fourth property; an inventory
  carries none.
- Each component has bom-ref `<kind>/<name>`, the kinds below; hex is lowercase, 64
  characters for SHA-256 and 128 for npm's SHA-512; every field and purl is matched whole.
- An image's purl is `pkg:oci/<namespace>@sha256%3A<digest>?tag=<tag>`, the namespace the
  profile's (`arkhai`), the tag the name the load writes, `<name>-<rev9>`; a wheel's is
  `pkg:pypi/<distribution>@<version>?file_name=<its wheel file>`, the file name matched
  whole in the binary distribution format's grammar,
  `<distribution>-<version>[-<build tag>]-<python tag>-<abi tag>-<platform tag>.whl`: the
  distribution with each run of `-`, `_` and `.` as one `_`, compared without regard to
  case; the component's version exactly; a build tag beginning with a digit
  (`[0-9][A-Za-z0-9_.]*`); and each tag a compressed set of one or more members joined by
  `.` (`[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)*`, such as `py2.py3`). The grammar settles the
  coordinator's observation (workflow log seq 123) that "its tags" left two readers free
  to disagree; it is the coordinator's proposal but for one tightening, a compressed set's
  member never empty, where `[A-Za-z0-9_.]+` would admit `py3.` and `.py3`. No registry host, project
  or path appears anywhere, so no purl carries a `repository_url`, and no URL appears but
  the vcs link.
- A chart's identity is its package's SHA-256, a `hashes` entry.
- The dirty names follow `arkhai:uncommitted` exactly: when it is `true`, every image's tag
  ends `-dirty` and the chart's version is `<x.y.z>-dirty.g<rev9>`, `<rev9>` the first nine
  hex of `arkhai:source-revision`; when it is `false`, no image's tag ends `-dirty` and the
  chart's version carries no `-dirty` at all. A reader refuses every other combination
  (D11, D28). The wheels' and the binary's components state no `<rev9>[-dirty]` name: that
  is their version in the generic stores, which `Names` derives from the source revision
  and `arkhai:uncommitted` (D19).
- A binary's platform is one of the profile's (`linux/amd64`); an npm package's group is the
  profile's (`@arkhai`).

| Kind | `type` | Keys | Version | Identity |
|---|---|---|---|---|
| `wheel` | `library` | `type`, `bom-ref`, `name`, `version`, `hashes`, `purl` | its own | SHA-256 of the wheel |
| `image` | `container` | `type`, `bom-ref`, `name`, `hashes`, `purl` | none | manifest digest |
| `dev-image` | `container` | as `image` | none | manifest digest |
| `chart` | `application` | `type`, `bom-ref`, `name`, `version`, `hashes` | its own | SHA-256 of the package |
| `binary` | `application` | `type`, `bom-ref`, `name`, `hashes`, `properties` (`arkhai:platform`, one of the profile's) | none | SHA-256 of the binary |
| `file` | `file` | `type`, `bom-ref`, `name`, `hashes` | none | SHA-256 of the file |
| `npm` | `library` | `type`, `bom-ref`, `group` (the profile's), `name`, `version`, `hashes` | its own | SHA-512 of its tarball |

An inventory of one build under this repository's profile, its digests placeholders; its
fields and values are normative, its whitespace not (the writer's form is D19's). The
wheel's README states the same inventory under its neutral example profile (D23):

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
the subject's properties; `arkhai:bom-layout` stays `2`, and no other field or value
changes. The deployer applies it, by `record_from_inventory` or by hand (D3, D24).

## Risks / Trade-offs

- **The packing rests on a supplied digest.** The repository checks only what the image
  reports (D1); an image reporting the declared build with other code would pass, and
  may pack other bytes. A load through such a second image pushes them under an
  unchanged, unreleased chart version to `<prefix>-helm`, overwriting the chart an
  earlier load stored there; a released version is refused by the version check, which
  holds the package's SHA-256 to every layout-2 record. Preventing a second image that
  reports the same build is the deployer's, who supplies one image by digest and alone
  records which digest packed; this repository's evidence records the reported build.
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
- **The release checks run the wheel's source** (D21), not its built bytes; the wheel's own
  suite and build cover the built form, and a difference between the two would show only
  in an adopter's install.
- **A reader in another language is held only by the vectors** (D18): a rule the vectors do
  not exercise can still drift, so every refusal the wheel's reader makes has a vector.
- **The wheel reaches other repositories only out of band** (D22): an adopter pins what the
  owner or the coordinator distributed, and nothing in this repository records it.

## Open Questions

- **The checks install the published wheel (D21).** The owner expects the release checks
  eventually to install `arkhai-build-inventory` at a pinned, published version rather than
  import its source. Revisit once the tools' own repository publishes it; the checks' "no
  network" promise is restated then, since an install needs the network or a wheel fetched
  beforehand.
- **A command-line interface (D18).** The vectors serve an adopter whose tooling is in
  another language. Revisit when such an adopter asks to run the wheel instead of its own
  code: entry points for parsing and validating, the transform, the package checks and the
  packing, under the release checks' exit contract, as a minor version.
- **The content digest (D25).** It stays here, serving layout 1. Revisit if an adopter shows
  a use of it beyond layout-1 records, which would move it into the wheel and its vectors.

The packing image's reference is a parameter the deployer supplies, and an official Helm
release carrying #32670 moves every adopter's `helm-build.json` when one exists (D1).
Planning, on 2026-12-19, raised two questions, which the owner settled without another
design review: the exit contract `make` can deliver (D11) and the step that makes the first
real load (D15). With them, the owner took up the coordinator's refusal of a chart version
spanning both layouts (D11). Round 1's triage returned the change to design for the tool
wheel, settled as D18–D31.
