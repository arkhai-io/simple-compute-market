# Release handbook

For the owner who releases this repository's packages and artifacts: how a marketplace
release goes, merging `dev` into `main` and describing the release, loading a release
candidate, what the deployment does with it, running the lanes on its images, cutting
a release, deciding a release's migration floor, the compatibility paths due to
retire, the import package renames consumers meet, and diagnosing a load or a cut that
fails. It sits beside the [operator handbook](operator-handbook.md), for whoever runs
a deployment, and the installed change workflow's handbook,
`arkhai-change-workflow`'s, for operating the workflow. What a change must satisfy for
its packages to release — what a release comprises, the published set, their names and
dependencies, how a release is recorded, and how a version changes — is the
repository's guidance:
[`published-packages.md`](guidance/repository/published-packages.md) and
[`package-versions.md`](guidance/repository/package-versions.md). The terms used here
— build, inventory, environment, load, promotion, bare tag, release candidate,
marketplace release, release component — are
[`ARCHITECTURE.md`, "Terms"](development/ARCHITECTURE.md#terms). The deployer is
whoever validates, promotes and deploys a build; a release is stated by this
repository's own record of it, its `releases/<semver>` branch, its tag and its bill of
materials.

This repository's continuous integration publishes nothing: merging to `dev` or `main`
publishes nothing, and pushing a tag runs no publishing workflow. A contributor bumps a
package's version where its contents change and merges; this procedure decides when
those bytes ship.

## The release

1. **Change.** Work lands on `dev` and then `main`, through a release pull request that
   describes the release to its users
   ([The release pull request](#the-release-pull-request)). CI builds and tests,
   including building the wheelhouse and resolving every declared distribution against
   it, and publishes nothing.
2. **Release candidate.** An operator loads a clean checkout of `main`'s commit into
   the development environment with `make load`, which prints the digest of the
   build's inventory ([Loading a release candidate](#loading-a-release-candidate)).
3. **Validation and promotion.** The deployer validates the build that inventory
   names, promotes it by digest through pre-production to production, and derives the
   release's bill of materials from the inventory
   ([The deployment's part](#the-deployments-part)).
4. **Cut.** Once production runs the release, its bill of materials is checked with
   `make check-release-bom`, recorded on `releases/<semver>` and tagged
   ([Cutting a release](#cutting-a-release)).
5. **Publication.** The deployer publishes the promoted bytes, after the cut and all or
   nothing.

A fault found during validation is fixed on `main`, by a hotfix commit landed there
directly, and that commit becomes the next release candidate. A release candidate that
fails before production gets no branch, no tag and no public artifact.

## The release pull request

`dev` reaches `main` through one pull request per release. It comes from a branch
`release/merge-dev-to-main-<semver>`, cut from `dev`, with `origin/main` merged into it
and any conflict resolved there, so neither long-lived branch changes until the pull
request merges. It is squash-merged, so `main` is a list of release candidates: one
commit per release pull request, and a hotfix commit wherever a candidate failed to
promote. The squash commit is the commit loaded as the release candidate.

`main` is merged back into `dev` after every squash and every hotfix, through a pull
request into `dev` merged with a merge commit, never squashed. A squash commit is a new
commit that `dev` does not contain, even where `dev` holds the same files. Without the
merge back, each later release branch merges `origin/main` against an ever older common
ancestor and conflicts on every file both releases changed, and a hotfix landed only on
`main` never reaches `dev`. Where the release branch was cut from `dev` and nothing else
has landed on `main`, the merge back changes no files: it makes `main`'s commit part of
`dev`'s history.

Its description is the release's notes, written for the people who use the release:
sellers running storefronts and buyers using `market`. It summarizes what they can
now do since the last merge to `main`, and is built in this order:

1. **The roadmap's goals.** Each goal's value statement in
   [`ROADMAP.md`](development/ROADMAP.md) says what its delivered work is worth to a
   user. The description is organized by goal and opens each section with that value,
   in one plain line.
2. **The archived changes.** Every change archived since the last merge to `main` is
   placed under the goal it serves, from its proposal's Why and What Changes.
3. **The merged pull requests.** The pull requests merged into `dev` in that window
   supply the line items, and their count.

The description has these sections, in order:

- a headline paragraph saying what the release brings since the last merge to `main`,
  with how many pull requests and changes it delivers, followed by "It is the first
  release where:" and its few headline features;
- **upgrade notes and breaking changes**: what an operator or a consumer must do or
  expect on upgrading, including each compatibility path the release first carries and
  any migration floor it sets;
- one section per goal with delivered work, opening with the goal's value, then grouped
  line items, each leading with what a user can now do in one or two lines; a goal the
  release completes is marked complete, and work that ships but is not yet switched on
  for users says so;
- **operations and deployment**: what changes for whoever runs a deployment;
- **known limits**: what the release does not do or has not shown, including
  observations its live evidence left unproven;
- **merge notes**: how `main` was merged into the release branch and any conflict
  resolved.

Work on how the repository adopts the change workflow, on its guidance, and on agent
tooling is not a user feature. Internal work a contributor would want to know of goes
in a collapsed "For contributors" section after the merge notes, if anywhere. Like
every description here, it is public
([`repository-content.md`](guidance/engineering/repository-content.md)): it names
what a user can see, never a private deployment, host or project.

### How the notes read

The notes are written as
[`releasing.md`, "Release notes are written for the release's users"](guidance/engineering/releasing.md#release-notes-are-written-for-the-releases-users)
asks, in this form:

- **The headline.** Each feature after "It is the first release where:" is one bullet
  that opens in bold with what a seller or buyer can now do, in their words, and names
  its goal in parentheses. A line after the list says the sections follow the goals in
  the roadmap.
- **Upgrade notes.** The heading carries ⚠️. Each bullet opens in bold with what the
  operator must do or expect, such as "**Upgrade every service and client together.**",
  then says why and how in a sentence or two.
- **Goal sections.** Each opens with the goal's value in one italic line,
  *Value: …*, said plainly rather than quoted from the roadmap. Its line items are
  grouped by who uses them, such as **For buyers**, **For sellers** or **For registry
  operators**. Each item opens in bold with what that reader can now do, and names the
  command, flag or setting they would use. A goal with no work a user sees in this
  release has no section.
- **Known limits.** Each limit opens in bold with what a user meets, such as "**RFQ
  search slows as open RFQs pile up.**", and does not name the change that will lift
  it.
- **No internal names.** Line items name no change, package path, kit, specification
  or pull request. Those belong to the "For contributors" section.
- **Layout.** A horizontal rule separates the sections.

The squash commit's subject is the pull request's title, such as `Release: merge dev
into main for marketplace <semver> (#<number>)`, and its body is the pull request's
description, so each release candidate on `main` carries its notes.

## Loading a release candidate

First, retire every row of [Compatibility to retire](#compatibility-to-retire)
due at this release, or move it. Then fetch the release tags
(`git fetch --tags <remote>`), since the version check compares only the tags the
checkout holds
([`package-versions.md`, "The version check"](guidance/repository/package-versions.md#the-version-check)),
and, in a clean checkout of the commit to load:

```bash
make load AR_PROJECT=<project> AR_LOCATION=<region> \
  HELM_PACK_IMAGE=<ref>@sha256:<digest>
```

The load (`scripts/load.py`) puts one build into one environment's stores and stores
its inventory there; it deploys nothing. It takes its destination as parameters, on
the make command line or in the environment: `AR_PROJECT` and `AR_LOCATION`, both
required; `AR_PREFIX`, which names the stores and defaults to `AR_PROJECT`; and
`INVENTORY_BUCKET`, the bucket the inventory is stored in, which defaults to
`<AR_PROJECT>-inventories`. The stores and the bucket are provisioned outside this
repository. The chart is packed only by the packing image `HELM_PACK_IMAGE` names, by
its digest: the image is the deployer's, and its reference is supplied only as this
parameter, never written into this repository
([`package-versions.md`, "The version check"](guidance/repository/package-versions.md#the-version-check)).
`make load-charts` pushes the chart with Helm, which needs its own registry login: log
Helm in to the chart store's registry (`helm registry login <registry>`) before loading.

`make load` runs six steps, in order, and stops at the first that refuses:

| Step | Writes |
|---|---|
| `make load-build` | Nothing remote. It snapshots the tree as Git would commit it, builds the wheelhouse once in the snapshot (`make -C <snapshot> dist`), packs the chart, runs `make check-release-versions PACKAGE=<that package>`, builds the binary and every declared image and development image in the snapshot from the wheelhouse (`make -C <snapshot> build-declared`), refuses an image labelled `org.arkhai.wheelhouse-digest` with another wheelhouse's digest, and writes the build record, `.dist/build-record.json` |
| `make load-wheels` | `<prefix>-wheels`: each wheel as generic package `<distribution>`, version `<rev9>[-dirty]` |
| `make load-images` | `<prefix>-docker`: each release image and development image as `arkhai:<name>-<rev9>[-dirty]`, and its bare `arkhai:<name>` |
| `make load-charts` | `<prefix>-helm`: the chart's package, at its version, or `<x.y.z>-dirty.g<rev9>` |
| `make load-cli` | `<prefix>-cli`: the `market` binary as generic package `market`, version `<rev9>[-dirty]` |
| `make inventory` | `INVENTORY_BUCKET`: the build's inventory, once |

The build record, under `.dist/` and ignored by Git, binds every later step to one
build and one destination: it holds the source revision, whether the tree was
uncommitted, the destination with its defaults applied, and each artifact's identity,
and each stage adds what it pushed. A stage or `make inventory` refuses, writing
nothing, when there is no record, when HEAD or the tree's dirty state is not the
record's, or when a destination parameter is missing or is not the record's, naming
the parameter and both values; a stage refuses too when a local artifact is no longer
the one recorded, and `make inventory`, which reads no local artifact, when any
artifact the record names has not been pushed as recorded.
Loading into another environment is a new `make load`, and so a new build. A step run
alone resumes that load: after a failed bucket write, a plain `make inventory` retries
it. What a stage run alone wrote is described by no stored inventory until `make
inventory` stores one, so no deployment runs it.

A tree is uncommitted when `git status --porcelain --untracked-files=all` prints
anything. Such a build loads, and every name it owns says so: `-dirty` on its image
tags and store versions, its chart at `<x.y.z>-dirty.g<rev9>`, and
`arkhai:uncommitted` = `true` in its inventory. It is never promoted or released.

The wheels, the images and the binary are built from a snapshot of the tree, so no
file Git ignores reaches one, whatever a package's build backend or an image's own
ignore file admits: the snapshot is the tree `git add -A` would stage, taken through
a copy of the index, so the checkout's own index is untouched, and a committed tree's
snapshot is the tree of the commit the build is named for, HEAD as the load first read it:
a commit landing while the load reads the tree is refused, not built under the earlier name. Tracked edits and files Git neither tracks nor ignores are
in it, as the dirty rule counts them. It is extracted into a directory of its own
under `.dist/`, removed when the build ends, and its builds find no Git repository
above it. Its `.dist/` starts empty: `make dist` builds the wheelhouse there and
`build-declared` builds the binary and the images from it, so a file the build needs
that Git ignores is absent, and the build fails, rather than being taken from the
checkout. Each declared wheel and the binary are then copied by name to the tree's
`.dist/`, replacing a file of that name, where the later stages read them, each held
to the SHA-256 the build recorded; another wheel `.dist/` holds from an earlier
build is named by no record and pushed by no stage.

**The inventory.** `make inventory` writes the layout-2 inventory from the build record
alone, through the build-inventory wheel's writer, refusing, naming each one, while any
artifact the record names is not pushed. It stores it as
`inventories/simple-compute-market/sha256-<hex>.cdx.json` in `INVENTORY_BUCKET`, where
`<hex>` is the SHA-256 of the exact bytes uploaded, with content type
`application/vnd.cyclonedx+json` and the metadata `arrived-by=load`, `principal` (the
account gcloud writes as, read when it runs) and `tool-revision` (the full commit). The
write succeeds only where no object holds the name; when one does, the object is read
back and the write is accepted only if it hashes to its name, the same inventory
stored by an earlier run. An inventory is never amended. The load's standard output
is exactly one line, which names the build:

```text
OK: simple-compute-market inventory sha256:<hex>
```

Everything else, every step's report and Docker's, Helm's and gcloud's progress, goes
to standard error, and a load that refuses exits non-zero. Trust the line only with
exit status 0, and confirm on standard error that the version check's summary, which
names every tag it compared, names the newest marketplace release.

**A later load of the same revision.** A generic upload cannot replace a file its
version holds, so the wheel and binary stages delete their own revision's version of
each package before uploading, and no other. What a later load of a revision leaves of
an earlier build differs by kind:

- its images and its chart stay in their OCI stores, retrievable by manifest digest,
  though their tags move;
- a committed build's wheels rebuild to the same bytes, so the later load uploads
  identical files;
- its `market` binary, which does not rebuild to the same bytes, and an uncommitted
  build's changed wheels and binary are replaced, so an earlier inventory of the
  revision no longer has them in the environment, and a deployer's check or a
  promotion refuses them by digest.

A build meant for promotion is promoted before its revision is loaded again, or the
later build is validated in its place.

**The bare tags.** Every load moves each image's bare `arkhai:<name>` to the image its
`make load-images` pushed, clean or uncommitted, whether or not that load went on to
store its inventory. A bare tag is no build's own name and means no completed load,
the inventory records none, and no deployment selects one.

A load that cannot remove a local image's earlier revision tag, for example because
a container still runs the image, refuses before building. Nothing installs from the
development Python index, so the load does not push to it.

## The deployment's part

The deployer owns validation, promotion, the bill of materials and publication. A
deployer outside this repository relies on its commands alone: `make load` to make a
build deployable, and `make check-release-bom` to check a record. This repository
relies on the deployer to:

- **validate the build the inventory names**, by digest, with its live end-to-end
  tests and with every one of this repository's local lanes run on the same images
  ([Running the lanes on a release candidate's images](#running-the-lanes-on-a-release-candidates-images)).
  The lanes' records together cover every release image but `frp-grant-admission`,
  which only the live tests run;
- **check every artifact against the inventory before it deploys it**: it selects each
  image by its manifest digest, and holds the chart's package and every wheel and
  binary it fetches to their SHA-256s. A deployment selecting an image by digest sets
  no `pullPolicy: Always`: the charts' default, `IfNotPresent`, serves it, and every
  chart takes `image.digest`. How a deployer finds each artifact in the stores is
  "[Finding a build's artifacts](#finding-a-builds-artifacts)" below;
- **derive the release's bill of materials from the inventory that ran**, by layout 2's
  record transform — the build-inventory wheel's `record_from_inventory`, or applied by
  hand as the wheel's README states it — refusing it unless the live pods and the
  lanes' records name the inventory's digests, and check it with
  `make check-release-bom BOM=<path>` before it is committed. This repository offers no
  command that derives a record: only the deployer knows which inventory ran;
- **read PyPI**, publicly and without a token, when it derives the bill of materials and
  again immediately before the cut, refusing a release any of whose wheel versions PyPI
  holds with other bytes. The same read surfaces a declared distribution whose PyPI
  project does not yet exist;
- **promote** the build's bytes unchanged, by digest, to pre-production and production,
  aliasing each image to `<service>-<semver>`;
- **cut only after production runs the release**;
- **publish only after the cut**, the promoted bytes, all or nothing: the wheels to
  PyPI, the images to ghcr and the binary to the GitHub release. It never replaces or
  deletes a version, skips a wheel PyPI already holds with the same SHA-256, and
  publishes wheels only, since no sdist is built.

The first upload of a new distribution creates its PyPI project under the publishing
operator's account; an owner then moves the project into the organization.

For a short while after the cut, production serves a release whose wheels are not yet
on PyPI; nothing in production installs from PyPI.

What the bill of materials holds is
[`published-packages.md`, "The bill of materials"](guidance/repository/published-packages.md#the-bill-of-materials).

### Finding a build's artifacts

An inventory names each artifact by its identity and states no store, so a deployer
finds each in the environment the load wrote by the names the load gives it
("[Loading a release candidate](#loading-a-release-candidate)"). An image is pulled by
its manifest digest, and a chart by its version, both read from the parsed inventory
([`published-packages.md`, "Layout 2"](guidance/repository/published-packages.md#layout-2)).
The wheels' and the binary's components state no store version: their
`<rev9>[-dirty]` version in the generic stores is the build-inventory wheel's
`Names.revision`, the parsed document's `revision_name`, derived from the inventory's
`arkhai:source-revision` and `arkhai:uncommitted`, and a wheel is found in its
distribution's package by its parsed `file_name`. Whatever it fetches, the deployer
holds the bytes to the component's SHA-256 before it deploys them.

## Running the lanes on a release candidate's images

Images do not rebuild to the same digest, so a lane that builds its own release images
tests different bytes. With `RELEASE_IMAGES=1`, a lane runs a release candidate's
images instead:

```bash
make -C e2e-tests pull-release-images DOCKER_REGISTRY=<registry> IMAGE_SUFFIX=-<rev9>
make -C e2e-tests test-e2e-vm RELEASE_IMAGES=1 IMAGE_SUFFIX=-<rev9>
make -C e2e-tests test-e2e-bare-metal RELEASE_IMAGES=1 IMAGE_SUFFIX=-<rev9>
make -C e2e-tests test-e2e-apicredits RELEASE_IMAGES=1 IMAGE_SUFFIX=-<rev9>
```

`pull-release-images` pulls each declared release image as
`<registry>/arkhai:<name><IMAGE_SUFFIX>` and tags it `arkhai:<local><IMAGE_SUFFIX>`,
the name the lanes' Compose files run. The registry is passed in and never committed.
A lane in this mode builds no release image, checks that each release image its Compose
files run is present under the suffix before it tears down or builds anything, and,
once its stack is up, writes and prints `.artifacts/e2e-release-images-<lane>.json`:

```json
{"lane": "bare-metal", "image_suffix": "-<rev9>",
 "images": {"registry": "sha256:…", "provisioning": "sha256:…", "bare-metal-storefront": "sha256:…"}}
```

Each value is the image's manifest digest, read from its repo digest from a registry,
under the image's published name. That value is the image's own manifest digest under a
registry's name: it shows neither that the image was pulled nor that the registry holds
it. The deployer's comparison of the records with the manifest digests the build's
inventory names is what ties the lanes to the release candidate.
[`TESTING.md`, "Release-image mode"](development/TESTING.md#release-image-mode)
describes the mode's refusals.

## Cutting a release

Once production runs the release, and the deployer's PyPI read has passed again:

1. Fetch the release tags, and run `make audit-secrets` on the release candidate's
   commit. Remove — and rotate wherever it was used — any credential it lists that is
   not a development fixture.
2. Run `make check-release-bom BOM=<path>` on the deployer's bill of materials, and
   resolve anything it refuses with the deployer.
3. In a fresh worktree at the release candidate's commit, create `releases/<semver>`,
   add that bill of materials as `manifests/release-bom.cdx.json` in one commit
   changing nothing else, and tag that commit `marketplace-v<semver>`; and on
   `main`, record the release in `First released in` for each row of
   [Compatibility to retire](#compatibility-to-retire) it first carries, and confirm
   no row names this release in `Retires in`.
4. Run `make check-release-record TAG=marketplace-v<semver>`, and confirm its version
   check names the newest marketplace release among the tags it compared.
5. Push the branch and the tag.

What `make check-release-record` refuses is
[`published-packages.md`, "The release record"](guidance/repository/published-packages.md#the-release-record).
A release branch never grows past its record: a fix lands on `main` and ships in the
next release.

`make audit-secrets` reports what gitleaks' rules find in the tracked tree,
including the rules the public-content checks turn off, and refuses
nothing; most of what it lists is the repository's development fixtures
([`market-change-workflow`'s "Public repository content checks"](../openspec/specs/market-change-workflow/README.md#public-repository-content-checks)).

## The migration floor

When a marketplace release is cut, weigh whether it becomes a
new migration floor: each stateful service's chain declares the floor release,
begins at baselines reproducing its schema, adopts a database that release ran on
whatever earlier releases recorded in it, and refuses an older one, directing it
through the floor release
([`DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup"](development/DEPLOYMENT_AND_CONFIG.md#migrations-at-startup);
the floor fixtures' rule is
[`migration-chain-tests.md`](guidance/repository/migration-chain-tests.md)).
A new floor replaces each chain's baselines and `Floor` with the new release's,
deletes the migrations it absorbs, and regenerates each service's floor fixture
from the release's published packages as the fixtures' READMEs describe. A real
upgraded database is committed beside a fixture only where the floor release kept
records outside its chain, which no release of the current engine does.
Deployments older than the new floor upgrade through the floor release first;
none is left to start from a fresh database. Setting aside the records earlier
releases wrote is a permanent rule of every floor, so it has no row in
["Compatibility to retire"](#compatibility-to-retire), and a new floor carries
nothing forward from the old one. Moving the floor decides which deployments
upgrade in one step and which go through the floor release, so it is made for
each release, not by default.

## Compatibility to retire

Code kept only for older deployments retires at a stated release
([`package-versions.md`, "Compatibility paths retire on a schedule"](guidance/repository/package-versions.md#compatibility-paths-retire-on-a-schedule)).
Before loading a release candidate, retire on `main` every row due at the release
it will become, removing what the row names, or move the row to a later release
with its reason in the row. When the release is cut, record it in `First
released in` for every row it is the first to carry.

| Compatibility path | First released in | Retires in | What retiring removes | A deployment still holding the old form |
|---|---|---|---|---|
| Adoption of hosts registered before host keys were pinned | 0.4.0 | 0.3.3, or the second release after the one first carrying it, whichever is later | The `hosts` row's pending-adoption flag; the `accept-new` path of the check before a job's start and of the connectivity check; readiness's list of pending hosts | Such a host is unpinned: its jobs are refused until an operator captures or states its key. Readiness lists pending hosts before then |
| Convergence of guests created before guest isolation | 0.4.0 | 0.3.3, or the second release after the one first carrying it, whichever is later | The host kit's `arkhai-guest-converge` command and the host-preparation step installing and running it, which set running guests' bridge isolation and filter | A guest it never converged keeps a port that is not isolated until it is torn down. The host kit reports such guests before then |
| Removal of the per-port guest rules hosts were prepared with before the guest policy | 0.4.0 | 0.3.3, or the second release after the one first carrying it, whichever is later | Host preparation's step deleting the old guest port-22 drops and logs, `ufw allow in on virbr0 from 192.168.122.0/24`, and `vm-network-isolation.service` with its script, and that step's tests | The old rules stay on the host, behind the guest policy's first-position jumps, which decide every guest packet first; an operator may delete them by hand |
| Migration of a buyer profile store from version 1 | 0.5.0 | The second release after the one first carrying it | The version 1 reader and `ProfileRepository.migrate()` in `market_identity.profiles`, their tests and fixtures, and the documents describing them | `market` refuses the version 1 store, naming its version and that a `market` of a release carrying the migration upgrades it |
| The mediation adapter's reading of the per-Agreement `delivery_end` writer reservation marketplace 0.4.0's adapter recorded, which names no claim | 0.5.0 | The second release after the one first carrying `arkhai-kit-arkhai-mediation` 0.4.0 | In `kit/arkhai-mediation`'s adapter, `_earlier_claim_unresolved`'s reading of `mediation-delivery-end:<identity>`: the `slotted` marker written there and the wait of every claim but that writer's own until a `delivery_end` is on the record; the adapter's two tests of an original so reserved, and `kit/deal-servicing`'s test of one filed before a changed claim; the comments naming the path in the adapter and in the dispatcher, `SellerServicing.dispatch_filings`. The dispatcher's journal-order hold, which the path relies on, stays | The reservation is not read, and an original it names that is still unanswered takes an order slot as any claim does. The storefront's dispatcher still sends a deal's filings in journal order, a later one only once every earlier one is accepted or rejected, so the storefront's own changed claim still follows that original. Before then, the seller's list names such a deal `filing_unanswered` |
| The VM storefront's refusal of `[negotiation].seller_model_path`, renamed `[negotiation.rl].seller_model_path` | — | The second release after the one first carrying it | `negotiation.seller_model_path` in `market_storefront.retired_settings`, its refusal tests, the regenerated schemas of the VM storefront's chart and the umbrella, and the sentence naming it in `DEPLOYMENT_AND_CONFIG.md`'s description of the retired keys | The key is ignored, and the packaged checkpoint runs whatever it names. Before then, startup, `config set` and the chart refuse it, naming the replacement |
| The buyer's reading of a run log whose messages hold the settlement selection inside the proposal, as buyers up to marketplace 0.5.0 sent it, and not beside it | — | The second release after the one first carrying it | In `load_negotiation_resume_point`, `core_buyer.deal_helpers`, the reading of `settlement_selection` from `our_message.proposal`, and the comment naming it | Resuming a negotiation begun by such a buyer recovers no selection from its messages, so the buyer starts that negotiation again |

## Import package renames

These releases moved each package to one import package under `src/`. The old
import paths were removed without an alias; consumers change their imports and
raise their lower bound to the version shown.

| Package | Release | Import package before | Import package after |
|---|---|---|---|
| `arkhai-vms-buyer` | 0.4.0 | `domains.vms.buyer` | `arkhai_vms_buyer` |
| `arkhai-vms-listings` | 0.4.0 | `domains.vms.listings` | `arkhai_vms_listings` |
| `arkhai-vms-negotiation` | 0.2.0 | `domains.vms.negotiation` | `arkhai_vms_negotiation` |
| `arkhai-vms-settlement` | 0.2.0 | `domains.vms.settlement` | `arkhai_vms_settlement` |
| `arkhai-apicredits-buyer` | 0.4.0 | `domains.apicredits.buyer` | `arkhai_apicredits_buyer` |
| `arkhai-apicredits-domain` | 0.4.0 | `domains.apicredits` | `arkhai_apicredits` |
| `arkhai-core-registry` | 0.3.0 | top-level `api`, `db`, `services`, `types` | `core_registry` |
| `arkhai-apicredits-service` | 0.4.0 | top-level `controllers`, `db`, `middleware`, `models`, `services` | `apicredits_service` |

`arkhai-vms-storefront` 0.8.0 and `arkhai-apicredits-storefront` 0.5.0 import the
renamed packages and require the releases above. The entry-point group
`domains.vms.buyer.aggregation_policies` keeps its name, so installed plugin
packages continue to register without change.

## Troubleshooting

- **The load refuses to remove a revision tag** — a container still runs that image.
  Stop it and load again.
- **The load names an image whose wheelhouse label differs, or a wheelhouse whose digest
  moved** — something rebuilt `.dist` or an image during the build. Load again; the
  build wrote no record and nothing was uploaded.
- **A stage or `make inventory` names a destination parameter or the tree** — it was
  run against another environment, or the tree changed since `make load-build`. Run
  `make load` again from the start, a new build.
- **`make inventory` names an artifact with no pushed digest** — a stage did not
  finish. Run that stage, then `make inventory`.
- **`make load-charts` is refused by the registry, `helm push` reporting it
  unauthorized or denied** — Helm's registry login is missing or expired, or is one
  the registry refuses. Log Helm in to the registry again, then resume the same build:
  `make load-charts`, `make load-cli`, `make inventory`.
- **`make inventory` cannot store the inventory and the object there hashes otherwise**
  — the bucket holds other bytes under the name, which no load writes. Stop and
  report it to the deployer; nothing was overwritten.
- **`make check-release-versions` refuses a wheel or the chart** — its contents changed
  since the release it names recorded that version. Bump the version and load again.
- **The version check's summary does not name the newest marketplace release** — the
  checkout lacks its tag. Fetch the release tags and run it again.
- **`make check-release-bom` or `make check-release-record` refuses** — its message
  names the rule. A component missing from, or extra in, the bill of materials means the
  deployer's record and the declaration at the release candidate's commit disagree; the
  record is the deployer's to derive again.
