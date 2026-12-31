---
tags: [repository, versioning]
---

# Package versions

How this repository's packages and versioned contracts are versioned, as
[`versioning.md`](../engineering/versioning.md) describes. Why the pre-1.0 rules suit
this repository is
[`ARCHITECTURE.md`, "Operators"](../../development/ARCHITECTURE.md#operators).

## Before 1.0.0

Sites and storefronts are deployed and upgraded together by one business, so until
the first major release a package's incompatible change takes a minor version, as
[`versioning.md`, "Before 1.0.0"](../engineering/versioning.md#before-100)
allows, and a contract that carries its own version is versioned rather than changed
in place; the rule lapses at 1.0.0. Before a package reaches 1.0.0, the meaning of a
configuration key it reads may change incompatibly in a minor release too.

Before 1.0.0 no interface owes backward compatibility: clients and CLIs upgrade with
every release, so an incompatible interface takes its version bump and no
compatibility path. State owes roll-forward migration only: what a user or a service
holds migrates to what the new release expects, and nothing is deleted or started
fresh.

## Versioning policy

This repository's packages follow
[`versioning.md`](../engineering/versioning.md), and `make
check-version-bumps` holds its one bump per change against the branch the change
merges into. A `VersionedEnvelope`'s `(kind, schema_version)` is a versioned
contract.

A service's API specification is one too, and its version is its own: `info.version` in
its `openapi.json`, apart from its package's version, so an internal fix of the service
changes no client. An incompatible difference takes a minor version before 1.0.0, and any
other edit needs none. `make compare-api-specifications` compares each specification with
itself where the branch left `dev`, and at the newest release tag that holds it, and refuses
an incompatible difference whose version does not say so. A change to who may call an
operation, how its request is signed, how its retry is resolved or when it is served is
incompatible in either direction
([`service-api-contracts`, "Versions and breaks"](../../../openspec/specs/service-api-contracts/architecture.md#versions-and-breaks)).

Dependencies
between its packages declare lower bounds in `pyproject.toml`
([`versioning-python.md`](../engineering/versioning-python.md)).

## Compatibility is owed to what a release has shipped

A decision made on the development branch and changed again before any release ships
it affects no one, so revising it needs no compatibility path, migration or
deprecation. A change to anything a release has shipped — its API, a wire format, a
configuration key or a hint it reads — is judged under the rules above, so a key a
release accepted keeps the meaning it had, or loses it only with the bump an
incompatible change takes.

A released client or CLI is not owed compatibility with a later storefront, provided
the client shipped with that storefront reads everything it serves: buyers and
sellers upgrade their clients and CLIs with the storefront, so a storefront's new
wire form takes the incompatible bump on its contracts and ships its readers beside
it. Backwards client compatibility stays available, through the staged pattern of
[`versioning.md`, "A field may be renamed or retired in stages"](../engineering/versioning.md#a-field-may-be-renamed-or-retired-in-stages),
where a change chooses it, but is not owed.

Migration and backwards compatibility are engineered only for what has been released,
as
[`versioning.md`, "Compatibility is owed to what has been released"](../engineering/versioning.md#compatibility-is-owed-to-what-has-been-released)
states, and this repository's release record is its release tags. A
marketplace release is tagged `marketplace-v<semver>` only once production runs it, on
`releases/<semver>` with its bill of materials
([the release handbook, "The release"](../../release-handbook.md#the-release);
[`published-packages.md`, "The release record"](published-packages.md#the-release-record));
the tags through `marketplace-v0.3.0` predate that record and sit on `main`. What
a tagged release carried is owed its path. A step fetches the release tags and reads
them with `git log --tags --no-walk --decorate`, and a design that leaves out a
migration or compatibility path names the tag it read. A form no tagged release
carried — a kind of deal, a record, a key's use — owes no migration path, compatibility
shim or recovery machinery.

## Compatibility paths retire on a schedule

This repository retires its compatibility paths as
[`retiring-compatibility.md`](../engineering/retiring-compatibility.md) says, and
its list of pending retirements is the release handbook's
["Compatibility to retire"](../../release-handbook.md#compatibility-to-retire).
A change adding a path adds its row at closeout, with the rest of its promotion;
a change retiring one removes the row. A retirement names a marketplace release
counted from the release that first carries the path, and may name a version
beside the count, whichever is later, since a planned minor release can become a
major one. A migration is not a row: the migration floor absorbs migrations when
a release is cut ([the release handbook, "The migration floor"](../../release-handbook.md#the-migration-floor)).

## A version changes when its contents change

A contributor bumps a package's version where its contents change, and merges; the
release procedure decides when those bytes ship
([the release handbook](../../release-handbook.md)). A wheel or the chart whose bytes
differ from what an earlier marketplace release recorded at the same version is refused.
The chart's version follows its own semver and changes only when its packaged files do.

Every wheel's build requirements are pinned in `build-constraints.txt`
([`python-version.md`, "Build requirements"](python-version.md#build-requirements)).
The build backend stamps its version into every wheel, so moving a pin changes every
wheel's bytes: a pin move bumps every declared distribution's patch version once, and
the version check enforces that with no special handling.

### The version check

`make check-release-versions` holds every (component, version) pair an earlier
marketplace release recorded to the content identity that record gives it, in the
record's own layout ([`published-packages.md`, "The bill of materials"](published-packages.md#the-bill-of-materials)):
a wheel's SHA-256 in either layout; the chart's content digest in a layout-1 record, and
its package's SHA-256 in a layout-2 record. It reads the bill of materials at every
`marketplace-v*` tag carrying one, except the tag being checked, and refuses a layout
it does not know. A refusal names the component and the release that recorded it, and
means "bump the version"; the check never chooses one. With no earlier record it passes
and says so. Its result names every tag it compared, on a refusal as on a pass: the
`OK:` line names them, and a refusal of a component's version ends with one more line
on standard error naming them, so a subject refused against one record says which
others it was compared with. A record or package the check cannot read is refused
alone, naming what it could not read.

Its subject is one of two, and it never packs a chart:

- **`PACKAGE=<chart package>`**, the package a load packed, with the declared wheels in
  the wheelhouse `.dist`. The package is judged from its own file: its members, below,
  give its content digest, and its bytes its SHA-256, so it is held to records of
  either layout. A load's build, `make load-build`, runs the check over its wheelhouse
  and that package on every build, committed or not, before it builds an image: a
  changed wheel at a released version is refused then, telling the developer to bump
  it before committing, rather than at the next committed build, and an uncommitted
  build's chart version, `<x.y.z>-dirty.g<rev9>`, is in no record and passes.
- **`TAG=marketplace-v<semver>`**, at the cut, that tag's own bill of materials, with
  no build.

A record holds its chart in one identity, so with `TAG=` naming a layout-2 record, a
layout-1 record of the same chart version is compared by nothing the check can compute
offline: the one holds a package SHA-256, the other a content digest, and the check
fetches no package. That pair is refused, naming the chart, the version and the earlier
record, and saying to bump the chart; so is the reverse pair. A chart's version moving
with its first layout-2 record keeps it from arising.

It compares the release tags the checkout holds, and stays offline: it needs git and
the files it is given, and no remote name is common to every checkout. A checkout that
has not fetched since the last cut, or a shallow or single-branch clone, holds fewer
records than were published, and the check passes against what it holds; the release
handbook says how the owner fetches first.

The chart's content digest, layout 1's identity, is computed from a package, never
from the source directory, because Helm rewrites every `Chart.yaml` when packaging. It
is computed here, by `release_bom.content_digest`, over the members the build-inventory
wheel's `read_chart_package` reads; it serves layout 1 alone, so it is no part of the
wheel. `make chart-content-digest PACKAGE=<package>` prints it, to compare a package with
a record already cut:

1. list the package's regular files by archive path, sorted bytewise;
2. for each, write `<sha256 hex of contents>  <archive path>\n`, with two spaces;
3. take the lowercase SHA-256 hex of that text.

A package is judged by its members alone (the build-inventory wheel's
`read_chart_package`, with `ignored_under` asking Git). One storing
a path more than once is refused, and so is one storing a member path Git ignores under
`helm/`: `git check-ignore` runs over the package's member paths, relative to the chart's
directory, so a package is refused for what it stores and never for what the directory
happens to hold. `helm package` reads whatever the directory holds, and
`helm dependency update` leaves a time-stamped `Chart.lock` and subchart archives there.
`helm/.helmignore` names those files. It also names every tracked file under `helm/`
that is not the chart, so none reaches the package: the Makefiles and scripts that
deploy and test it, its packing build (`helm-build.json`), the release values a
deployment layers on it
(`local-values.yaml`, `bare-metal-release-values.yaml`), each chart's example values
(`charts/*/examples/`), which sellers read from the repository, the validation's
capacity record, and the render tests and their fixtures. An edit to one of those takes no chart
version bump; an edit to anything the package stores — a template, a Helm test pod's
template under `templates/tests/`, a values or schema file, a subchart's files — does. A
file added under `helm/` is packaged unless `.helmignore` names it, and so is an untracked
file Git does not ignore, as an edit of the tree is.

The chart is packed only by the declared packing build. `make pack-chart
HELM_PACK_IMAGE=<ref>@sha256:<digest>`, a developer's packing, and the load's build
(`make load-build`) each pack it by
`docker run` of the packing image the deployer supplies, through the build-inventory
wheel's packing contract
([`tools/build-inventory/README.md`, "The packing contract"](../../../tools/build-inventory/README.md#the-packing-contract)).
`helm/helm-build.json` declares the Helm build that image must report: its version,
commit, tree state and Go. Before anything else the packing refuses an absent image
or one not named by its digest. It then refuses, packing nothing, an image whose
`helm version` report differs from the declaration in any of those fields, naming
the field. The package is judged by its members as above before it reaches `.dist/`,
and its path and SHA-256 are printed: that SHA-256 is the chart's identity in a
layout-2 record, and one image, named by its digest, packs an unchanged chart to one
package. A new packing build edits `helm-build.json` alone; the repository names no
image.

`.helm-version` pins the official Helm that every other Helm command runs — lint,
template, dependency updates, the render tests — and that CI installs; no Helm
command but the packing needs the packing build. A Helm bump edits `.helm-version`
and `tests.yml`'s `azure/setup-helm` version together; a test holds them equal.

The check guards the versions recorded releases name. It is not a complete guard
against PyPI, whose history includes versions no record names. The complete guard is
the deployer's PyPI read
([the release handbook, "The deployment's part"](../../release-handbook.md#the-deployments-part));
this repository reads no package registry, so its checks stay offline and
deterministic.
