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
- **No timestamp is fixed.** The chart is packed without `SOURCE_DATE_EPOCH`, and `.helm-version`
  is enforced only by the release checks' own packing (`scripts/release_bom.py:448-480`), not by
  `make dist-helm`, whose output the load stores.
- **Ignored files are found by listing the directory.** `git ls-files --others --ignored`
  (`release_bom.py:410-418`) misses a file that was packed and then deleted.
- **Wheels are not built under a fixed timestamp.** No `SOURCE_DATE_EPOCH` is set when they are
  built. `check-release-versions` already refuses a wheel that differs from an earlier
  release's at the same version, so it already assumes they are reproducible.

An edited tree is loaded unmarked. The load names `HEAD` as "the operator's word"
(`load_candidate.py:35-37`). Nothing in what it stores says the bytes came from other sources.

The bill of materials reads one layout, and does not yet own it. `release_bom.py` reads
layout 1 only. `published-packages.md` ("The bill of materials") says the deployment builds
each record and owns its format.

No chart can say what revision its pods run. The pod templates carry only their selector
labels, and no chart takes a pod-labels value.

## What Changes

The layout and the naming rules below are being written into this repository's guidance in
parallel. This change implements them, and reconciles its wording with the guidance when that
lands.

### R1. `make load` replaces `make load-candidate` outright

```
make load AR_PROJECT= AR_LOCATION= AR_PREFIX= [INVENTORY_BUCKET=]
```

- `INVENTORY_BUCKET` defaults to `$(AR_PROJECT)-inventories`.
- The load takes its destination only as these parameters. It names no environment.
- **It pushes each artifact into the repository for its kind, per revision:**

  | Kind | Repository | Name the load writes |
  |---|---|---|
  | Images and development images | `<prefix>-docker` | `arkhai:<name>-<rev9>[-dirty]` |
  | Chart | `<prefix>-helm` (OCI) | the chart's name at its version |
  | Wheels | `<prefix>-wheels`, generic | package `<distribution>`, version `<rev9>[-dirty]` |
  | `market` binary | `<prefix>-cli`, generic | package `market`, version `<rev9>[-dirty]` |

  A load replaces only its own revision's wheels and binary, never another build's.
- After the pushes, it runs `make inventory` and stores the inventory in `INVENTORY_BUCKET`.
- The inventory is stored as `inventories/simple-compute-market/sha256-<hex>.cdx.json`, where
  `<hex>` is the SHA-256 of the exact bytes written. The write is made only if no object of
  that name exists; a reload of identical bytes succeeds once the object read back hashes to
  its name. An inventory is never amended.
- It prints one line on stdout, `OK: simple-compute-market inventory sha256:<hex>`, with the
  same digest.
- There is no `load-candidate` alias, no text receipt and no other upload. The generic
  `wheelhouse` and `chart` packages and `AR_GENERIC` go.
- A load writes over what the environment holds. It makes no check against any other
  environment.

### R2. An uncommitted build is loadable and marked everywhere

- A load accepts a dirty tree.
- The inventory records the nearest commit and `arkhai:uncommitted` = `true`.
- **Dirty names:**
  - images, wheels and the binary are named `<name>-<rev9>-dirty` or `<rev9>-dirty`;
  - the chart is packed as `<x.y.z>-dirty.g<rev9>` with `helm package --version`, so a dirty
    load never clobbers a clean chart version. The `g` keeps the identifier alphanumeric: a
    `<rev9>` of digits with a leading zero would otherwise be a numeric SemVer identifier,
    which Helm refuses.
- A later dirty load of the same commit moves those tags and replaces the chart at the dirty
  version.
- An uncommitted build is never released: `check-release-bom` refuses one as a record.

### R3. `make inventory`, in layout 2

`make inventory` writes the inventory of what was just built and pushed. It is the post-build
phase, after the pushes, so manifest digests are known. The load runs it.

**Layout 2** is layout 1 (`published-packages.md`, "The bill of materials", and
`release_bom.py`) with the differences listed here. Everything not listed is layout 1's, and
the example is normative.

What stays from layout 1:
- the header: `bomFormat` `CycloneDX`, `specVersion` `1.6`, `version` `1`, no serial number,
  timestamp or tools entry;
- `metadata.lifecycles` `[{"phase": "post-build"}]`;
- the subject's type, `application`. Its bom-ref and name are both the product's subject name,
  with one `vcs` external reference to the product's own repository. This repository's values
  are `marketplace` and `https://github.com/arkhai-io/simple-compute-market`;
- bom-ref `<kind>/<name>`;
- every hash value is lowercase hex, 64 characters for SHA-256 and 128 for npm's SHA-512;
- no registry host, project or path anywhere: a purl carries no `repository_url`.

Differences:
- **The subject has no version.** Its properties are `arkhai:bom-layout` = `2`,
  `arkhai:source-revision` (the full 40-character commit, or the nearest one for a dirty
  tree), and `arkhai:uncommitted` = `true` or `false`, which is always present.
- **An image's purl tag** is the name a load writes, `<name>-<rev9>`, with `-dirty` appended
  for an uncommitted build.
- **A wheel's purl** is layout 1's, `pkg:pypi/<name>@<version>?file_name=<its wheel file>`.
- **A chart's identity** is its package's SHA-256, as a `hashes` entry. It replaces
  `arkhai:content-digest`. A dirty chart's version is `<x.y.z>-dirty.g<rev9>`.
- **Two kinds are added**, `dev-image` and `file`. An inventory may carry development images.
  A record never does.

Each kind's component:

| Kind | `type` | Keys | Version | Identity |
|---|---|---|---|---|
| `wheel` | `library` | `type`, `bom-ref`, `name`, `version`, `hashes`, `purl` | its own | SHA-256 of the wheel file |
| `image` | `container` | `type`, `bom-ref`, `name`, `hashes`, `purl` | none | manifest digest |
| `dev-image` | `container` | as `image` | none | manifest digest |
| `chart` | `application` | `type`, `bom-ref`, `name`, `version`, `hashes` | its own | SHA-256 of the package |
| `binary` | `application` | `type`, `bom-ref`, `name`, `hashes`, `properties` (`arkhai:platform` = `linux/amd64`) | none | SHA-256 of the binary |
| `file` | `file` | `type`, `bom-ref`, `name`, `hashes` | none | SHA-256 of the file |
| `npm` | `library` | layout 1's | its own | layout 1's SHA-512 |

An image's or development image's name is its declaration's name.

**The record transform.** A release's record is the inventory that ran, with:
- the `dev-image` components dropped;
- the subject's `version` set to the release semver;
- `arkhai:inventory` added to the subject's properties, as `sha256:<64 hex>`, naming the source
  inventory's document digest.

`arkhai:bom-layout` stays `2`.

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
    "version": "0.8.0", "hashes": [{"alg": "SHA-256", "content": "<64 hex: package SHA-256>"}]},
   {"type": "library", "bom-ref": "wheel/arkhai-kit-identity", "name": "arkhai-kit-identity",
    "version": "0.7.0", "hashes": [{"alg": "SHA-256", "content": "<64 hex: wheel SHA-256>"}],
    "purl": "pkg:pypi/arkhai-kit-identity@0.7.0?file_name=arkhai_kit_identity-0.7.0-py3-none-any.whl"},
   {"type": "application", "bom-ref": "binary/market", "name": "market",
    "hashes": [{"alg": "SHA-256", "content": "<64 hex: binary SHA-256>"}],
    "properties": [{"name": "arkhai:platform", "value": "linux/amd64"}]}]}
```

A record differs from this example only by the subject's `"version": "<semver>"`, its
`arkhai:inventory` property, and the absence of `dev-image/dev-env`.

### R4. Commands for consumers

- **`make check-release-bom BOM=`** reads layouts 1 and 2, with layout 2's record transform. It
  holds a layout-2 record to the declaration as a layout-1 record is held, development images
  excluded. It refuses an inventory as a record, because an inventory's subject has no
  version.
- **`make chart-content-digest PACKAGE=`** serves layout-1 records only.
- **The exit contract.** Each of these, and `make inventory`, exits:
  - 0, with one `OK:` line on stdout;
  - 1, with every refusal on stderr;
  - 2, on a bare run.
- Layout 1's content digest stays readable for the records already cut.

### R5. Deterministic packing under a declared toolchain

- **`helm/helm-build.json` replaces `.helm-version`.** It declares the full Helm build:

  ```json
  {"version": "v4.3.0", "commit": "<40 hex>", "tree": "clean", "go": "<go version>"}
  ```

  The load refuses any other build. CI's Helm pin follows it.
- **The chart is packed with `helm package` under `SOURCE_DATE_EPOCH=0`**, so an unchanged
  chart gives identical bytes on every load.
- **Ignored files are judged by the package's own member paths.** `git check-ignore -z --stdin`
  runs over them, replacing `git ls-files --others --ignored`.
- **Wheels are built reproducibly**, under the declared backend with `SOURCE_DATE_EPOCH` set.
- **A chart's version is judged against this repository's releases.**
  - A chart whose packaged bytes differ from the chart a release recorded at the same version
    takes a new version.
  - The releases are what this repository holds: the `releases/<semver>` branches off `main`,
    each recording its chart in its bill of materials. So whether a chart has changed since
    the last release is decided from the repository alone, with no access to any environment.
  - No rule here depends on what an environment holds, or on where a build has been loaded.
  - `versioning.md`'s "One bump per unit of work" stands. A version moves again only on a
    deployer's report that a store holds it with other bytes, the one outside input that
    rule admits.

### R6. A pod-labels value on every chart

- Every chart, and every subchart a deployer may install as its own release, accepts a value
  of pod labels. A deployer sets a workload's source revision through it.
- The umbrella passes it to its subcharts.
- A deployment that selects an image by digest sets no `pullPolicy: Always`.

### R7. The handbook describes its own load

`docs/release-handbook.md` ("The release", "Loading a release candidate", "The deployment's
part") describes `make load`, its inventory and its stores, naming the deployer generically. So
do `docs/development/ARCHITECTURE.md`'s terms and `published-packages.md`'s bill of materials.
`ARCHITECTURE.md`'s Terms gains rows for *build*, *inventory*, *load*, *promotion* and
*environment*, each giving this repository's form and citing the definitions in
`docs/guidance/engineering/releasing.md`, and the rows for release candidate and candidate
store are rewritten against them. This change's wording reconciles with the engineering
sections that define the convention: `releasing.md` (the inventory, uncommitted builds, one
build per deployment, the load, promotion, where what runs is recorded, identity by digest),
`deployment.md`'s check against the inventory, `packaging.md`'s deterministic packing and
member-path checks, `versioning.md`'s bump on a deployer's reported refusal, and `operational-commands.md`'s
commands for consumers.

Two kinds of text tie a release to deployed state:
- definitions that make a release what a deployment promoted (`docs/development/ARCHITECTURE.md:332`
  and `:550`, `published-packages.md:17`);
- the handbook's steps that do the same.

Both state it by this repository's own record instead. A release is its `releases/<semver>`
branch off `main`, its tag and its bill of materials. What a deployer runs, and where, is not
recorded here.

## Capabilities

### New Capabilities

None expected. The design session decides.

### Modified Capabilities

- `deployment-state`:
  - "A release candidate is stored under its revision" becomes the load and its inventory;
  - the record's layout and the version check gain layout 2;
  - the pinned-backend requirement gains reproducible wheels and the declared Helm build.
- The charts' capability, for the pod-labels value.

## Non-Goals

- **What a deployer does with a load,** including deploying, and copying a build between
  environments. The load deploys nothing and stages nothing in a store of its own.
- **Recording what any environment runs.** This repository records what it built and released.
- **Making images or the binary reproducible.** A build's bytes are identified, not
  reproduced: images by manifest digest, the binary by its SHA-256.
- **Immutable tags** or other registry-level protection.
- **The engineering guidance's rules**, which are written in parallel.

## Questions for design

Listed neutrally for the design session:
- **The bare `arkhai:<name>` tags** the load pushes beside the revision tags
  (`publish_artifacts.py:62-69`). Does "no other uploads" retire them?
- **`AR_PREFIX`'s default.** It is `$(AR_PROJECT)` today (`Makefile:659`). Does it become
  required?
- **The wheelhouse digest label.** Does `org.arkhai.wheelhouse-digest`, and the built check
  that reads it, survive per-distribution wheel uploads?
- **`SOURCE_DATE_EPOCH`'s value for wheels**, and how reproducibility is shown (one wheel built
  twice and compared).
- **How dirtiness is detected:** tracked changes only, or untracked files Git does not ignore.
- **How the inventory is written to the bucket.** That covers its object name, and the tool and
  credentials it uses.
- **What `check-release-versions` and `check-release-record` read** once records may be layout
  2.
- **The pod-labels value's name**, and how the umbrella passes it to its subcharts.
- **Whether the developer push targets** (`push-images`, `push-dev-images`, `push-charts`,
  `push-cli`) stay.

## Dependencies and Related Changes

- **The engineering and repository guidance for inventories,** being written in parallel. It
  places the layout in this repository's guidance and changes `published-packages.md`'s
  ownership paragraph to make the layout this repository's. This change's design reconciles R3
  and R5 with its wording.
- **`publish-wheels-through-a-gate`** (archived): the declaration and the wheel set the load
  reads.
- **The change index's "Unowned: the candidate store is named for the binary"**, which R1
  takes up. Its row leaves at closeout.

## Impact

- `scripts/`: `load_candidate.py` (replaced), `publish_artifacts.py`, `release_bom.py`,
  `check_release_versions.py`, `check_release_record.py`, `check_release_components.py`, new
  inventory and command entry points; `scripts/tests/`.
- `Makefile`: `load`, `inventory`, `check-release-bom`, `chart-content-digest`, `dist-helm`,
  the wheel builds' `SOURCE_DATE_EPOCH`; `AR_GENERIC` and `load-candidate` removed.
- `helm/`: `helm-build.json` replacing `.helm-version`; values, schemas and pod templates of
  every chart; chart version bumps.
- `.github/workflows/tests.yml`'s Helm pin.
- Docs: `docs/release-handbook.md`, `docs/guidance/repository/published-packages.md`,
  `package-versions.md`, `chart-render-tests.md`, `docs/development/ARCHITECTURE.md`,
  `openspec/specs/market-change-workflow/README.md:199`.
- **Compatibility:**
  - `make load-candidate`, its summary line, `AR_GENERIC` and the generic `wheelhouse` and
    `chart` packages are removed. A deployer reads the inventory instead.
  - Layout-1 records already cut stay readable.
- **External mutation:** none by proposing it. Loads during implementation run under the
  session mode the owner grants.

Designed against `dev` at `2abb13c6987d`.

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md` (terms: build, inventory, load, promotion, environment;
  release candidate, candidate store)
- [x] Existing capability specification (`deployment-state`, the charts')
- [ ] New capability specification
- [x] Repository guidance (`published-packages.md`, `package-versions.md`,
  `chart-render-tests.md`) and `docs/release-handbook.md`
- [ ] No permanent documentation change

### Knowledge to promote

Settled by the design session, one bullet per decision.
