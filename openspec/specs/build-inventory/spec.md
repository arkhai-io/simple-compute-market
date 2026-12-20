# Build Inventory

## Purpose

This specification defines the standalone tool wheel `arkhai-build-inventory` under `tools/build-inventory/`, which every repository adopting the build-inventory convention imports or holds its own reader to: layout 2 of a build's inventory and of the release record derived from it, read under a repository's profile; the deterministic inventory writer and the record transform; the checks of a chart package by its own members; the packing contract of a chart packed by a declared Helm build; and the test vectors that hold a reader in any language to the layout. The wheel's [README](../../../tools/build-inventory/README.md) states the layout whole and describes the component. This repository's use of it — its profile, the load and the release record's rules — is `deployment-state`'s.

## Requirements

### Requirement: The tool wheel stands alone, and its core is pure

The distribution `arkhai-build-inventory`, import `build_inventory`, in
`tools/build-inventory/`, MUST depend on no internal package and no other distribution,
and its core — the reader, the writer, the record transform, the chart package's member
checks and the packing build check — MUST make no subprocess call, no network call and
need no credential. Its `build_inventory.git` and `build_inventory.packing` modules MAY
call `git` and `docker`; the core MUST NOT import them. A structure test MUST hold both.
The wheel MUST NOT be a release component.

#### Scenario: The core gains a subprocess call

- **WHEN** a module of the core imports `subprocess`, or imports `build_inventory.git` or
  `build_inventory.packing`
- **THEN** the wheel's structure test fails and names the module

#### Scenario: A document is read by a consumer with no Git or Docker

- **WHEN** a consumer imports the core and parses a layout-2 document on a host with neither
  `git` nor `docker`
- **THEN** the document is read, and no process is started

### Requirement: Layout 2 is read under a repository's profile

`parse` MUST read a layout-2 document under a `Profile` naming the repository's subject, vcs
link, OCI namespace, npm group and platforms, and MUST return its layout, its version (none
for an inventory), its source revision, whether it is uncommitted, a record's
`arkhai:inventory`, its digest (the SHA-256 of the bytes given), the generic stores'
revision name, and every component with its kind, name, version, identity, an image's
tag and a wheel's file name; or it MUST refuse, listing every refusal, each with a stable code, the component or
field it names, and a message. It MUST match every field and purl whole, and MUST refuse
a field, purl qualifier or URL layout 2 does not admit. When the subject states
`arkhai:uncommitted` = `true`, every image's purl tag MUST be `<name>-<rev9>-dirty` and the
chart's version `<x.y.z>-dirty.g<rev9>`, `<rev9>` the first nine hex of
`arkhai:source-revision`; when it states `false`, no image's tag may end `-dirty` and the
chart's version MUST NOT carry `-dirty`; every other combination MUST be refused, in an
inventory or a record. A wheel's purl `file_name` MUST match, whole, the binary distribution
format's grammar `<distribution>-<version>[-<build tag>]-<python tag>-<abi tag>-<platform
tag>.whl`: the distribution with each run of `-`, `_` and `.` as one `_`, compared without
regard to case; the version the component's own, exactly; a build tag beginning with a
digit (`[0-9][A-Za-z0-9_.]*`); and each tag a compressed set of one or more members joined
by `.` (`[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)*`).

#### Scenario: A committed document names a dirty image tag

- **WHEN** a document stating `arkhai:uncommitted` = `false` names an image tagged
  `registry-97f39de5e-dirty`
- **THEN** `parse` refuses with code `dirty-name`, naming `image/registry`

#### Scenario: A committed document names a dirty chart version

- **WHEN** a document stating `arkhai:uncommitted` = `false` names a chart versioned
  `0.9.0-dirty`
- **THEN** `parse` refuses with code `dirty-name`, naming the chart

#### Scenario: A wheel's file name names another version

- **WHEN** a wheel component versioned `0.8.0` has the purl `file_name`
  `arkhai_kit_identity-0.7.0-py3-none-any.whl`
- **THEN** `parse` refuses, naming the wheel

#### Scenario: A wheel's file name has two tags

- **WHEN** a wheel component versioned `0.8.0` has the purl `file_name`
  `arkhai_kit_identity-0.8.0-py3-any.whl`
- **THEN** `parse` refuses with code `file-name`, naming the wheel

#### Scenario: A deployer locates a wheel

- **WHEN** a valid document names the wheel `arkhai-kit-identity` with the purl `file_name`
  `arkhai_kit_identity-0.8.0-py3-none-any.whl`
- **THEN** its parsed component's file name is `arkhai_kit_identity-0.8.0-py3-none-any.whl`,
  and no other kind's component has a file name

#### Scenario: A field ends in a newline

- **WHEN** a record's `arkhai:inventory` is `sha256:` and 64 hex followed by a newline
- **THEN** `parse` refuses it, naming the field

#### Scenario: A document has several problems

- **WHEN** a document names a registry URL and carries a key its kind does not admit
- **THEN** `parse` refuses once, listing both refusals

### Requirement: The wheel writes an inventory and derives a record

`write_inventory` MUST write a layout-2 inventory of the components it is given under a
profile, a source revision and an uncommitted flag, naming every image's tag and an
uncommitted chart's version by the dirty-name rule, in one form: keys in the normative
example's order, components sorted by bom-ref, two-space indentation and a final newline,
so the same input gives the same bytes. What it writes MUST parse. `record_from_inventory`
MUST refuse a document that is no inventory, and otherwise MUST drop every `dev-image`
component, set the subject's version to the release semver and append `arkhai:inventory` =
`sha256:<hex>`, the SHA-256 of the inventory's bytes as given, changing no other field or
value. `Names` MUST give, from a source revision and an uncommitted flag, the generic
stores' revision name, an image's tag and a chart's version.

#### Scenario: One build is written twice

- **WHEN** `write_inventory` is given the same components in another order
- **THEN** it writes the same bytes

#### Scenario: A record is derived from an inventory

- **WHEN** `record_from_inventory` is given an inventory holding a `dev-image` and the semver
  `0.6.0`
- **THEN** the record parses as a record with version `0.6.0`, no `dev-image`, and
  `arkhai:inventory` the inventory's SHA-256

#### Scenario: A record is offered to the transform

- **WHEN** `record_from_inventory` is given a document whose subject has a version
- **THEN** it refuses, saying the document is no inventory

### Requirement: A chart package is judged by its own members

`read_chart_package` MUST read a chart package's name, version, SHA-256 and members from the
package file alone, and MUST refuse a package that stores a path twice, stores anything
outside one top-level directory, states no name or version in its `Chart.yaml`, or stores a
member path the `ignored` answer it is given names. `build_inventory.git` MUST offer an
answer running `git check-ignore -z --stdin` over the member paths in the chart's directory,
judging each path by name.

#### Scenario: A package stores a path Git ignores

- **WHEN** a package stores a member path that Git ignores under the chart's directory
- **THEN** the package is refused, naming the path

#### Scenario: A file is ignored on disk but not packaged

- **WHEN** the chart's directory holds an ignored file the package does not store
- **THEN** the package is not refused

### Requirement: The packing contract is the wheel's

`PackingBuild` MUST read a declared packing build — its version, commit, tree and Go — and
`check_report` MUST compare an image's `helm version` report with it field by field,
ignoring `KubeClientVersion`, refusing each differing field and a report it cannot parse.
`pack_arguments` MUST refuse an image reference with no `@sha256:` digest, a chart or output
path that is relative or holds `:`, and a version that is no uncommitted build's chart
version `<x.y.z>-dirty.g<rev9>`, and otherwise MUST give exactly `docker run --rm --user <uid>:<gid> -e HOME=/tmp -e SOURCE_DATE_EPOCH=0 -v
<chart>:/chart:ro -v <out>:/out <image> package /chart -d /out`, with `--version <version>`
for an uncommitted build. `build_inventory.packing.pack` MUST run the build check before
packing, through a runner seam, and return the package it emitted.

#### Scenario: An image reports another commit

- **WHEN** the image's report names a commit other than the declared build's
- **THEN** `check_report` refuses, naming `GitCommit`, and `pack` packs nothing

#### Scenario: An image is named by a tag

- **WHEN** `pack_arguments` is given an image reference with no `@sha256:` digest
- **THEN** it refuses before any command runs

### Requirement: Test vectors hold every reader to the layout

The wheel MUST carry as package data, under
`tools/build-inventory/src/build_inventory/vectors/`, a manifest per vector set stating its
profile and its cases, layout 2's set in `vectors/layout-2/`: valid and refused layout-2 documents, `helm version`
report strings with the declared build and their verdicts, and the expected `docker run`
argument lists for a clean and a dirty build. Each refused case MUST name its refusals by
code and by the component or field named, never by message text. Every refusal the
wheel's reader makes MUST have a case, and the wheel's own tests MUST run every vector. A
new layout MUST have a vector set of its own, leaving layout 2's unchanged. The built wheel
MUST carry every vector file and manifest, read through `importlib.resources`, and the
wheel's structure test MUST hold it.

#### Scenario: The built wheel is installed with no checkout

- **WHEN** a Python adopter installs the built wheel and has no checkout of this repository
- **THEN** `importlib.resources.files("build_inventory") / "vectors" / "layout-2"` reads the
  manifest and every case it names

#### Scenario: A vector is left out of the built wheel

- **WHEN** the built wheel lacks a file under `build_inventory/vectors/` that the source holds
- **THEN** the wheel's structure test fails and names the file

#### Scenario: The reader gains a refusal

- **WHEN** a refusal code is added to the reader with no vector exercising it
- **THEN** the wheel's tests fail and name the code

#### Scenario: A reader in another language is checked

- **WHEN** a reader in another language reads every case of the layout-2 manifest under
  its profile
- **THEN** it accepts every valid case and refuses every refused case with the codes and
  names the manifest states
