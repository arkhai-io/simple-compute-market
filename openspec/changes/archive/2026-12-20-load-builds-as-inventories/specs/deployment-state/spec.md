## ADDED Requirements

### Requirement: A load stores a build and its inventory

`make load` MUST take its destination only as `AR_PROJECT`, `AR_LOCATION`, `AR_PREFIX`
(default `$(AR_PROJECT)`), `INVENTORY_BUCKET` (default `$(AR_PROJECT)-inventories`) and
`HELM_PACK_IMAGE`, and MUST run, in order, `load-build`, `load-wheels`, `load-images`,
`load-charts`, `load-cli` and `inventory`. `load-build` MUST build the wheelhouse once,
run the version check, pack the chart, build the binary and every declared image and
development image from that wheelhouse, refuse an image labelled with another wheelhouse
digest, and write a local build record naming each artifact's identity and the load's
destination — its project, location, prefix and inventory bucket, defaults applied. Each
stage MUST
push only what the record names to its one store — the wheels to `<prefix>-wheels` as
package `<distribution>` version `<rev9>[-dirty]`, each image and development image to
`<prefix>-docker` as `arkhai:<name>-<rev9>[-dirty]` and its bare `arkhai:<name>`, the chart
to `<prefix>-helm` as an OCI chart at its version, the binary to `<prefix>-cli` as package
`market` version `<rev9>[-dirty]` — replacing only its own revision's versions, and MUST
refuse, uploading nothing, when there is no record, when HEAD or the dirty state differs
from it, when a local artifact no longer has its recorded identity, or when a destination
parameter differs from the record's, naming the parameter. A later load of the same
revision MUST leave an earlier build's images and chart in their stores, retrievable by
digest, and replaces the revision's binary and wheels. `make inventory`, run by the load
or alone, MUST refuse an `INVENTORY_BUCKET` differing from the record's, MUST write the
layout-2 inventory from the record, refusing unless every recorded artifact has been
pushed, and MUST store it in `INVENTORY_BUCKET` as
`inventories/simple-compute-market/sha256-<hex>.cdx.json`, where `<hex>` is the SHA-256 of
the exact file uploaded, only if no object of that name exists, with content type
`application/vnd.cyclonedx+json` and metadata `arrived-by=load`, `principal` (the account
gcloud reports at run time) and `tool-revision` (the full HEAD commit), refusing a value
holding a comma. A write whose precondition fails MUST succeed only when the object read
back hashes to its name. An inventory MUST NOT be amended. The load's stdout MUST be
exactly `OK: simple-compute-market inventory sha256:<hex>`, everything else going to
stderr, and it MUST exit non-zero when any step refuses.

#### Scenario: A clean build is loaded

- **WHEN** `make load` runs on a clean tree with every parameter
- **THEN** each declared artifact is in the store for its kind under the revision's name,
  the inventory names each by digest and is stored under its own SHA-256, and stdout is the
  one `OK:` line naming that digest

#### Scenario: The same bytes are loaded again

- **WHEN** a reload produces an inventory whose object already exists with those bytes
- **THEN** the write's precondition fails, the object read back hashes to its name, and the
  load succeeds without amending it

#### Scenario: A stage runs after the build moved

- **WHEN** a stage runs and an image named in the build record has been rebuilt since
- **THEN** the stage uploads nothing and names the image

#### Scenario: A stage runs against another destination

- **WHEN** a stage or `make inventory` runs with a destination parameter other than the
  one the build record holds
- **THEN** it uploads nothing, names the parameter and both values, and exits non-zero

#### Scenario: A clean revision is loaded twice

- **WHEN** a committed revision is loaded, then loaded again into the same environment
- **THEN** the second inventory's binary digest differs from the first's, the first
  build's binary is no longer held, and the first build's images and chart are still held
  by their digests and its wheels with their bytes

#### Scenario: The inventory is written before every push

- **WHEN** `make inventory` runs and the build record has an artifact with no pushed digest
- **THEN** no inventory is written, and the command names the artifact and exits non-zero

#### Scenario: The load's output is read by a script

- **WHEN** `make load` succeeds
- **THEN** its stdout is exactly one line, and every phase name and tool's progress is on
  stderr

### Requirement: An uncommitted build is loadable and marked

A build MUST be uncommitted when `git status --porcelain --untracked-files=all` prints
anything. A load MUST accept an uncommitted build, record the nearest commit and
`arkhai:uncommitted` = `true` in its inventory, name its images, wheels and binary
`<name>-<rev9>-dirty` or `<rev9>-dirty`, and pack its chart at `<x.y.z>-dirty.g<rev9>`. A
committed build's inventory MUST record `arkhai:uncommitted` = `false`. Every load, clean or
uncommitted, MUST move each image's bare `arkhai:<name>` tag, which no inventory records.

#### Scenario: An untracked file is in the tree

- **WHEN** the tree holds a file Git neither tracks nor ignores
- **THEN** the build is uncommitted, and every name it owns carries `-dirty`

#### Scenario: An uncommitted build of a commit whose clean build is loaded

- **WHEN** an uncommitted build of a commit is loaded after that commit's clean build
- **THEN** the clean build's revision names, chart version and inventory are unchanged, and
  the bare tags name the uncommitted build's images

### Requirement: The chart is packed only by the declared packing build

The load MUST pack the chart only through the `build-inventory` wheel's packing contract,
by `docker run --rm --user <uid>:<gid> -e HOME=/tmp -e
SOURCE_DATE_EPOCH=0 -v <chart>:/chart:ro -v <out>:/out $(HELM_PACK_IMAGE) package /chart -d
/out`, adding `--version <x.y.z>-dirty.g<rev9>` for an uncommitted build. It MUST refuse a
`HELM_PACK_IMAGE` that is absent or names no `@sha256:` digest, and an image whose
`version` report differs from `helm/helm-build.json`'s version, commit, tree or Go,
naming the field. No other Helm command needs the packing build; `.helm-version` pins the
Helm every other command runs. A package storing a path twice, or a member path Git
ignores under the chart's directory, judged by `git check-ignore` over the package's
member paths, MUST be refused.

#### Scenario: The packing image reports another build

- **WHEN** `HELM_PACK_IMAGE`'s `version` report names a commit other than
  `helm-build.json`'s
- **THEN** the load packs nothing and names the commit

#### Scenario: The packing image is named by a tag

- **WHEN** `HELM_PACK_IMAGE` carries no `@sha256:` digest
- **THEN** the load refuses before building anything

#### Scenario: An unchanged chart is packed twice

- **WHEN** one packing image, named by its digest, packs an unchanged chart twice
- **THEN** both packages have one SHA-256

#### Scenario: A package stores a file Git ignores

- **WHEN** the packed chart stores a member path Git ignores
- **THEN** the load refuses and names the path

### Requirement: A release check is an offline command with one exit contract

`make check-release-bom BOM=`, `make check-release-versions`, `make check-release-record
TAG=`, `make chart-content-digest PACKAGE=` and `make inventory` MUST each exit 0 with one
line beginning `OK:` on stdout, or non-zero with every refusal on stderr; run bare, each
MUST refuse, saying what it needs, and change nothing.
`check-release-bom` MUST read layouts 1 and 2, hold a record to the declaration at the
record's own `arkhai:source-revision`, refusing offline when the checkout lacks that commit
and naming the fetch, and MUST refuse an inventory, a record with `arkhai:uncommitted` =
`true`, a development image, and a layout-2 record with no well-formed `arkhai:inventory`.
None of the four checks reads a store or needs credentials, and each MUST run under the host's
plain `python3`, reading layout 2 through the `build-inventory` wheel's source in the
checkout, with nothing built or installed first.

#### Scenario: An inventory is offered as a record

- **WHEN** `check-release-bom` reads a layout-2 document whose subject has no version
- **THEN** it exits non-zero and says the document is an inventory, not a record

#### Scenario: A record's source revision is not in the checkout

- **WHEN** `check-release-bom` reads a record whose source revision the checkout lacks
- **THEN** it exits non-zero, names the commit and the fetch, and reads no store

#### Scenario: A check is run bare

- **WHEN** `make check-release-bom` runs with no `BOM`
- **THEN** it exits non-zero, says it needs `BOM`, and changes nothing

### Requirement: Every chart takes a pod-labels value

Every chart MUST accept `podLabels`, a map of strings defaulting to `{}`, and MUST render
`global.podLabels` merged with its own `podLabels`, its own winning, on every workload pod
it renders, the umbrella's own templates included. A chart MUST NOT set a default for
`global.podLabels`, and each subchart's schema MUST admit it, so a parent's
`global.podLabels` reaches a subchart under any parent chart. Rendering MUST refuse a key
that collides with a selector label. Helm test pods MUST NOT take pod labels.

#### Scenario: The umbrella is installed with a source revision

- **WHEN** the umbrella renders with `global.podLabels` setting `arkhai.io/source-revision`
- **THEN** every workload pod of every enabled subchart carries that label, and no Helm
  test pod does

#### Scenario: A subchart is installed alone

- **WHEN** the provisioning chart renders alone with `podLabels` setting
  `arkhai.io/source-revision`
- **THEN** its workload pods carry the label

#### Scenario: A subchart is installed under another parent

- **WHEN** a stand-in parent chart takes a subchart as a dependency and sets
  `global.podLabels`
- **THEN** the subchart's workload pods carry the label

#### Scenario: A pod label collides with a selector label

- **WHEN** `podLabels` sets a key a chart's selector labels use
- **THEN** rendering fails and names the key

## MODIFIED Requirements

### Requirement: One declaration of release components

The distributions, service images, chart and binary a marketplace release comprises, and
the development images a build's validation runs, MUST have exactly one declaration,
`manifests/release-components.json`. Its release components MUST be only what a release
ships; development images are listed apart and are not release components. A package
whose bytes a load cannot store under the revision MUST NOT be a release component. Every
category MUST be present except the npm package's, which is absent until the package is
declared and MUST NOT be present and empty; a reader MUST refuse a missing or unknown
category and a duplicated entry. Each image MUST be declared by its published name and its
local build name. The load and its stages, the lanes' release-image check and image pull,
and the binary build MUST read it, and the packaging check MUST refuse a second list of
components or development images in a workflow, the load's targets or a lane target.

#### Scenario: A component is added

- **WHEN** a service image or distribution joins the release
- **THEN** one declaration is edited beside the component's own build, the load stores it
  without a second edit, and the packaging tests fail while the load's build does not
  build it

#### Scenario: A publish target names its own list

- **WHEN** the load, one of its stages or a workflow lists distributions, images, the
  chart or the binary itself
- **THEN** the packaging check fails and names it

### Requirement: Wheels build with a pinned backend

The wheel build backend MUST be pinned exactly in one root declaration beside
`.python-version`, which every build target applies, and every build target MUST export
`SOURCE_DATE_EPOCH` as the root declaration `.source-date-epoch` holds it, `1580601600`.
The packaging check MUST refuse a project with any `[build-system]` requirement that
declaration does not pin, a Makefile running `uv build` that does not export
`SOURCE_DATE_EPOCH` from `.source-date-epoch`, and a `.source-date-epoch` holding anything
but a non-negative integer.

#### Scenario: A project declares an unconstrained build requirement

- **WHEN** a project's `[build-system]` requires a backend or plugin the root declaration
  does not pin
- **THEN** the packaging check fails and names the project and the requirement

#### Scenario: The pin moves

- **WHEN** the pinned backend version changes
- **THEN** every declared wheel's bytes change, and the version check refuses each
  distribution whose version was not bumped

#### Scenario: The environment sets another timestamp

- **WHEN** a wheel is built by its target with another `SOURCE_DATE_EPOCH` in the outer
  environment
- **THEN** the wheel's SHA-256 is the one built without it

#### Scenario: A Makefile builds a wheel without the timestamp

- **WHEN** a Makefile runs `uv build` without exporting `SOURCE_DATE_EPOCH` from
  `.source-date-epoch`, or exports a literal value
- **THEN** the packaging check fails and names the Makefile

### Requirement: A version changes when its contents change

`make check-release-versions` MUST read the bill of materials at every `marketplace-v*`
tag carrying one, except the tag being checked, in layout 1 or 2, and refuse a layout it
does not know. It MUST refuse a wheel whose distribution and version an earlier record
names with a different SHA-256, and a chart whose version an earlier record names with
another identity: a layout-1 record's content digest, computed over the package's files, or
a layout-2 record's package SHA-256. A layout-2 record as its subject MUST be refused
against a layout-1 record naming the same chart version, telling the user to bump the
chart, since the check cannot compute the content digest offline from a record. Its subject is the chart package `PACKAGE=` names,
with the wheelhouse, or with `TAG=` that tag's own bill of materials; it MUST NOT pack a
chart or need a build at the cut. A load MUST run it on every build, committed or not, over
the package it stores. With no other bill of materials it MUST pass and say so. It
compares the release tags the checkout holds, and its result MUST name every tag it
compared, on a refusal as on a pass. It guards the versions recorded releases name and reads no package registry or
store.

#### Scenario: A wheel changed without a version bump

- **WHEN** a built wheel has the previous release's version and different bytes
- **THEN** the check fails and names the wheel

#### Scenario: An older version is reused with different bytes

- **WHEN** a built wheel has a version released two releases earlier, absent from the
  previous release, with different bytes
- **THEN** the check fails and names the wheel and the release that recorded it

#### Scenario: The chart changed without a version bump

- **WHEN** the packaged chart has a layout-1 record's version and a different content
  digest, or a layout-2 record's version and a different SHA-256
- **THEN** the check fails and names the chart

#### Scenario: A chart version spans both layouts

- **WHEN** the check runs with `TAG=` on a layout-2 record whose chart version a layout-1
  record also names
- **THEN** the check fails, names the chart, the version and the layout-1 record, and says
  to bump the chart

#### Scenario: The check runs at the cut

- **WHEN** the release's tag exists locally and the check runs against it
- **THEN** it compares the tag's own bill of materials with every other release's,
  without building, and never with itself

#### Scenario: One earlier record matches and another conflicts

- **WHEN** a built wheel matches one earlier record and conflicts with another
- **THEN** the check fails, names the conflicting record, and names every tag it compared

#### Scenario: No earlier release carries a record

- **WHEN** no `marketplace-v*` tag carries a bill of materials
- **THEN** the check passes and says that no earlier record exists

### Requirement: A marketplace release is recorded by a tagged commit on its release branch

A marketplace release MUST be recorded as a `releases/<semver>` branch at a
default-branch commit, one commit on it adding only `manifests/release-bom.cdx.json`, and
a `marketplace-v<semver>` tag on that commit. `make check-release-record` MUST accept a
record in layout 1 or 2 and refuse a record of any other shape, one whose source revision
is not the branch point or whose version is not the tag's, one whose components are not
exactly the release components the declaration at the branch point declares, each once,
a layout-2 record with `arkhai:uncommitted` = `true` or no well-formed `arkhai:inventory`,
and one the version check refuses with the record as its subject.

#### Scenario: A well-formed record is checked

- **WHEN** the tag's commit adds only the bill of materials on a release branch cut at a
  default-branch commit, and the document names every declared component
- **THEN** the record check passes

#### Scenario: The release commit changes another file

- **WHEN** the tag's commit changes any path besides the bill of materials
- **THEN** the record check fails and names the path

#### Scenario: The release branch has grown past its record

- **WHEN** a `releases/<semver>` branch, locally or as any remote-tracking branch, is at a
  commit other than the tag's
- **THEN** the record check fails and names the branch and its commit

#### Scenario: The record names an undeclared or duplicated component

- **WHEN** the bill of materials names a component the declaration does not declare, a
  development image, or one component twice
- **THEN** the record check fails and names each such component

#### Scenario: The record comes from an uncommitted build

- **WHEN** a layout-2 record states `arkhai:uncommitted` = `true`
- **THEN** the record check fails and says an uncommitted build is never released

### Requirement: The release bill of materials holds content identities only

The bill of materials MUST be CycloneDX 1.6 in layout 1 or 2, layout 2 being as the
`build-inventory` capability states it, read under this repository's profile: subject
`marketplace`, the public vcs link, OCI namespace `arkhai`, npm group `@arkhai` and platform
`linux/amd64`. Its subject carries the
release semver, the layout and the full source revision; a layout-2 record also carries
`arkhai:uncommitted` = `false` and `arkhai:inventory`, the digest of the inventory it was
derived from, with its `dev-image` components dropped. Each wheel carries its version and
SHA-256, each image its manifest digest, the chart its version and, in layout 1, the
content digest of its packaged files or, in layout 2, its package's SHA-256, the binary its
SHA-256, and a declared npm package its version and the SHA-512 of its tarball. A layout-2
document's dirty names MUST follow its `arkhai:uncommitted` as `build-inventory` states,
and the record checks MUST refuse every document its reader refuses. It MUST NOT name a
registry host, project or path; the record check refuses any field or URL its layout does
not admit.

#### Scenario: A bill of materials names a registry

- **WHEN** the release commit's bill of materials carries a purl with a `repository_url`
  or any URL but the repository's public vcs link
- **THEN** the record check fails and names the component

#### Scenario: A committed record names dirty artifacts

- **WHEN** a layout-2 record states `arkhai:uncommitted` = `false` and names an image tagged
  `<name>-<rev9>-dirty` or a chart versioned with `-dirty`
- **THEN** the record check fails and names each such component

#### Scenario: A product version is assigned

- **WHEN** a release's record is derived from the inventory that ran
- **THEN** the record carries the semver on its subject and the inventory's digest, and
  every wheel and the chart keep the versions they were built with

## REMOVED Requirements

### Requirement: A release candidate is stored under its revision

**Reason**: `make load` replaces `make load-candidate` outright: the load stores each
artifact in the store for its kind, not the wheels, chart package and binary in one
generic candidate store, and describes the build by its inventory.

**Migration**: A deployer reads the build's inventory, which "A load stores a build and
its inventory" requires, in place of the revision-keyed `wheelhouse`, `chart` and `market`
generic packages.
