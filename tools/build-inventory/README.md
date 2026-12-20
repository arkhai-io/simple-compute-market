# build-inventory

Layout 2 of a build's CycloneDX inventory and of a release's record, and the
library that reads and writes it. A build's inventory names every artifact one
build produced by its content identity; a release's record is the inventory that
ran, derived from it by one transform. A repository adopting the layout states its
own facts in a profile, and everything else is the layout's.

The component (distribution `arkhai-build-inventory`, import `build_inventory`)
depends on the standard library alone, Python 3.10 or later. This README is its
interface: the layout, the profile, the operations and their refusals, the
writer's form, and the test vectors that hold every reader to the layout, in
Python or in any other language.

## Layout 2

A document is one JSON object, CycloneDX 1.6, and it holds exactly what this
section admits; a reader refuses any other field, purl qualifier or URL. Its
identity is the SHA-256 of its bytes as stored, so a reader digests those bytes
and never re-serializes them. Hex is lowercase: 64 characters for SHA-256, 128 for
npm's SHA-512. Every field and purl is matched whole: a value carrying anything
past what its pattern admits, a trailing newline included, is refused.

### The document and its subject

- `bomFormat` is `"CycloneDX"`, `specVersion` `"1.6"` and `version` the number
  `1`, each compared with its JSON type. The document has no serial number,
  timestamp or tools, and `metadata.lifecycles` is `[{"phase": "post-build"}]`.
- The subject, `metadata.component`, is an `application` whose bom-ref and name are
  the profile's subject, with one `externalReferences` entry, `{"type": "vcs",
  "url": <the profile's vcs link>}`, the only URL a document holds.
- The subject's properties are `arkhai:bom-layout` = `"2"`,
  `arkhai:source-revision`, the full 40-hex commit the build was made from (the
  nearest one for an uncommitted build), and `arkhai:uncommitted` = `"true"` or
  `"false"`, always present.
- An object never states a key twice: JSON parsers keep one copy or the other, so
  a repeated key could hide a field from one reader.

### The inventory and the record

A document whose subject has no `version` is a build's **inventory**. A release's
**record** has the release semver (`<x.y.z>` with an optional pre-release) as its
subject's `version`, and carries `arkhai:inventory` = `sha256:<64 hex>`, the
document digest of the inventory it was derived from, as a fourth property; an
inventory carries none.

**The record transform.** A release's record is the inventory that ran with its
`dev-image` components dropped, the subject's `version` set to the release semver
after its `name`, and `arkhai:inventory` appended to the subject's properties;
`arkhai:bom-layout` stays `2`, and no other field or value changes. Whoever
releases applies it, by `record_from_inventory` or by hand.

### The kinds

Each component has bom-ref `<kind>/<name>`, unique in the document, its name
beginning with a letter or digit and holding only letters, digits, `.`, `_` and
`-`. A version begins with a digit.

| Kind | `type` | Keys | Version | Identity |
|---|---|---|---|---|
| `wheel` | `library` | `type`, `bom-ref`, `name`, `version`, `hashes`, `purl` | its own | SHA-256 of the wheel |
| `image` | `container` | `type`, `bom-ref`, `name`, `hashes`, `purl` | none | manifest digest |
| `dev-image` | `container` | as `image` | none | manifest digest |
| `chart` | `application` | `type`, `bom-ref`, `name`, `version`, `hashes` | its own | SHA-256 of the package |
| `binary` | `application` | `type`, `bom-ref`, `name`, `hashes`, `properties` | none | SHA-256 of the binary |
| `file` | `file` | `type`, `bom-ref`, `name`, `hashes` | none | SHA-256 of the file |
| `npm` | `library` | `type`, `bom-ref`, `group`, `name`, `version`, `hashes` | its own | SHA-512 of its tarball |

- `hashes` is exactly one `{"alg": …, "content": <hex>}`, the identity, `alg`
  `SHA-512` for `npm` and `SHA-256` for every other kind.
- An image's purl is `pkg:oci/<namespace>@sha256%3A<its digest>?tag=<its tag>`,
  the namespace the profile's and the tag the name its build was pushed under,
  `<name>-<rev9>`, `<rev9>` the first nine hex of `arkhai:source-revision`.
- A binary's `properties` are exactly `arkhai:platform`, one of the profile's
  platforms; an npm package's `group` is the profile's.
- No purl carries a `repository_url`, and no value names a registry host, project
  or path.

**A wheel's file name.** A wheel's purl is
`pkg:pypi/<name>@<version>?file_name=<file name>`, its name and version the
component's own. The file name follows the binary distribution format, matched
whole:

```text
<distribution>-<version>[-<build tag>]-<python tag>-<abi tag>-<platform tag>.whl
```

- `<distribution>` is the component's name with each run of `-`, `_` and `.` as one
  `_`, compared without regard to case: `arkhai-kit-identity` is
  `arkhai_kit_identity` or `Arkhai_Kit_Identity`, never `arkhai.kit.identity`.
- `<version>` is the component's version exactly.
- `<build tag>`, when present, begins with a digit and holds only letters, digits,
  `_` and `.`: `[0-9][A-Za-z0-9_.]*`.
- Each of the three tags is a compressed set of one or more members joined by
  `.`, each member one or more letters, digits or `_`:
  `[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)*`, such as `py3`, `py2.py3` or
  `manylinux_2_17_x86_64.manylinux2014_x86_64`. No tag or member is empty.
- `.whl` is lowercase.

So a file name has three or four `-`-separated parts after its version, the first
of four being the build tag. A reader gives the file name back unchanged, so a
deployer fetching a wheel by its name needs to parse no purl.

### The dirty names

The names follow `arkhai:uncommitted` exactly. When it is `true`, every image's tag
is `<name>-<rev9>-dirty` and the chart's version is `<x.y.z>-dirty.g<rev9>`; when
it is `false`, no image's tag ends `-dirty` and the chart's version carries no
`-dirty` at all. Every other combination is refused, in an inventory or a record.
The `g` keeps a `<rev9>` of digits from being read as a numeric pre-release
identifier, which semver forbids a leading zero. The wheels', files' and
binaries' components state no `<rev9>[-dirty]` name: a store keeping them by
revision derives it from `arkhai:source-revision` and `arkhai:uncommitted`
(`Names`).

### The normative inventory

An inventory of one build, under the example profile of "The profile" below; its
digests are placeholders. Its fields and values are normative, its whitespace not.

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

A `file` component is `{"type": "file", "bom-ref": "file/<name>", "name": <name>,
"hashes": [<its SHA-256>]}`, and an `npm` component `{"type": "library",
"bom-ref": "npm/<name>", "group": <the profile's>, "name": <name>, "version": …,
"hashes": [<its SHA-512>]}`.

## The profile

A repository's own facts reach the library as a `Profile` it constructs; the
reader holds each exactly, and the writer writes them. The example profile, which
the normative inventory and the vectors are written under:

```python
from build_inventory import Profile

PROFILE = Profile(subject="marketplace",
                  vcs="https://github.com/arkhai-io/simple-compute-market",
                  oci_namespace="arkhai", npm_group="@arkhai",
                  platforms=("linux/amd64",))
```

| Field | What it sets |
|---|---|
| `subject` | the subject's bom-ref and name |
| `vcs` | the subject's one vcs link, the only URL a document holds |
| `oci_namespace` | every image purl's namespace |
| `npm_group` | every npm package's group |
| `platforms` | the platforms a binary may name |

## Operations

The core — every module but `build_inventory.git` — starts no process, reaches no
network and needs no credential, so a consumer reading documents needs neither Git
nor Docker.

```python
from build_inventory import (Names, parse, write_inventory, record_from_inventory,
                             Wheel, Image, Chart, Binary, File, Npm,
                             read_chart_package, BomRefused, PackageRefused)
from build_inventory.git import ignored_under

bom = parse(data, PROFILE, source="inventory.cdx.json")  # a Bom, or BomRefused
bom.layout, bom.version, bom.is_inventory          # "2"; None for an inventory
bom.source_revision, bom.uncommitted, bom.inventory, bom.digest
bom.revision_name                                  # "97f39de5e" or "97f39de5e-dirty"
bom.by_ref()["wheel/arkhai-kit-identity"]          # every component of a bom-ref, a list
for c in bom.components:                           # in document order
    c.bom_ref, c.kind, c.name, c.version, c.identity
    c.tag, c.file_name     # an image's purl tag, a wheel's file name; None otherwise

names = Names(source_revision, uncommitted)
names.revision                      # what bom.revision_name gives
names.image_tag("registry")         # "registry-97f39de5e-dirty"
names.chart_version("0.9.0")        # "0.9.0-dirty.g97f39de5e"; "0.9.0" when committed

data = write_inventory(PROFILE, source_revision="97f39de5e64198c6…", uncommitted=False,
                       components=[
    Image("registry", digest="ab12…"), Image("dev-env", digest="cd34…", development=True),
    Chart("arkhai-node-operator", version="0.9.0", sha256="ef56…"),
    Wheel("arkhai-kit-identity", version="0.8.0",
          file_name="arkhai_kit_identity-0.8.0-py3-none-any.whl", sha256="0a1b…"),
    Binary("market", sha256="2c3d…", platform="linux/amd64"),
    File("notes.txt", sha256="4e5f…"), Npm("credits-middleware", version="0.2.0",
                                           sha512="6a7b…")])

record = record_from_inventory(data, PROFILE, semver="0.6.0")

package = read_chart_package(path, ignored=ignored_under(chart_dir))
package.name, package.version, package.sha256, package.members
```

- `parse(data, profile, source=)` reads the bytes of a layout-2 document into a
  `Bom` of `Component`s. Bytes that are not UTF-8 JSON, a document that is not an
  object, one stating a key twice (the first found) and one of another layout are
  each refused with that one refusal. Otherwise every problem is found and refused
  at once, but for one: where the subject's revision or uncommitted flag is refused,
  the images' tags and the chart's version, which follow from them, are not judged,
  so the subject's fault is refused once. `Bom.by_ref()`
  gives each bom-ref with the components carrying it, a list, which the reader
  holds to one.
- `wheel_file_name_pattern(name, version)` is the compiled file-name grammar of a
  wheel `name` at `version`, for `fullmatch`. `LAYOUT` is `"2"`, and `KINDS` the
  kinds of the table, in its order.
- `write_inventory` writes an inventory of the artifacts given — `Wheel`, `Image`,
  `Chart`, `Binary`, `File` and `Npm`, together `Artifact` — naming each
  image's tag, and an uncommitted build's chart version, by `Names`. It reads
  what it wrote back under the profile, so an artifact the layout does not admit,
  such as a malformed digest, is refused as `BomRefused` rather than written.
- `record_from_inventory(data, profile, semver=)` applies the record transform
  to an inventory's bytes, `arkhai:inventory` being their SHA-256. A document that
  is no inventory is refused with `not-an-inventory` (`NOT_AN_INVENTORY`), and a
  semver the layout does not admit as the reader refuses it.
- `Names(source_revision, uncommitted)` refuses a revision that is not 40 lowercase
  hex, as `ValueError`.
- `read_chart_package(path, ignored=)` reads a chart package from its file alone,
  as a `ChartPackage`: the name and version its `Chart.yaml` states, the package's
  SHA-256, and `members`, its regular files' bytes by archive path. It raises `PackageRefused` for a package storing
  a path twice, storing anything outside one top-level directory, stating no name
  or version, a file that is no gzipped tar, or one storing a member path that
  `ignored` names. `ignored`, an `Ignored`, is given the member paths relative to
  the chart's directory and answers those its repository ignores: such a file — a lock a
  dependency update writes, a test run's cache — is local state, so an identity
  counting it would change with no tracked file changing.
- `build_inventory.git.ignored_under(chart_dir)` is that answer from Git: it runs
  `git check-ignore -z --stdin` in `chart_dir`, which judges each path by name,
  whether or not the directory holds it, and never ignores a tracked path. A
  directory Git cannot answer for, such as one outside any repository, raises
  `PackageRefused`.

### Refusals

`BomRefused.refusals` lists every `Refusal(code, where, message)`. The code and
`where` are the interface; the message is free text. `Code` holds every code the
reader makes, by its value. `where` is the component's
bom-ref for anything inside a component (`components[<index>]` where its bom-ref
is unreadable), the property's name for a subject property, `document` for the
document as a whole, the repeated key for `repeated-key`, and otherwise the
field's dotted path, such as `specVersion` or `metadata.component.name`.

| Code | Refuses |
|---|---|
| `not-json` | bytes that are not UTF-8 JSON |
| `repeated-key` | an object stating a key twice |
| `layout` | an `arkhai:bom-layout` other than `"2"`, refused alone |
| `unknown-field` | a key, or a property, the layout or the kind does not admit, `arkhai:inventory` on an inventory among them |
| `missing-field` | a key, or a property, the layout or the kind requires |
| `repeated-property` | a property stated twice |
| `value` | a value the layout does not admit: a header value, a lifecycle, a malformed revision, uncommitted flag, inventory digest, semver, version, hash or type, a document or component that is no object |
| `profile` | a subject, vcs link, namespace, npm group or platform other than the profile's |
| `kind` | a bom-ref that is not `<kind>/<name>` with a kind of the table |
| `duplicate-component` | a bom-ref named twice |
| `purl` | a purl not of its kind's form, or naming another digest, name, version or tag |
| `file-name` | a wheel's file name outside the grammar above, or naming another version |
| `dirty-name` | an image tag or chart version not following `arkhai:uncommitted` |
| `repository-url` | a purl carrying a `repository_url` |
| `url` | a URL anywhere but the subject's vcs link |

The record transform's own refusal is `not-an-inventory`, naming
`metadata.component.version`.

## The writer's form

`write_inventory` and `record_from_inventory` write one form: keys in the
normative inventory's order (`file` and `npm` components in the table's order),
components sorted by bom-ref, `json.dumps(…, indent=2)` with its default ASCII
escaping, and a final newline. One build therefore gives one byte string and one
document digest. The transform writes its record in the same form, whatever form
the inventory was written in, keeping the order of the subject's properties and
appending `arkhai:inventory` last. Layout 2 promises a document's fields and values,
not its bytes: a record derived by hand, in another form, is as valid, though its
digest differs.

## Test vectors

The layout's normative cases are package data, under
`build_inventory/vectors/layout-2/`: a `manifest.json` and the documents it
names, in `valid/` and `refused/`. The manifest states the profile, under the
field names above, and every case:

```json
{"layout": "2",
 "profile": {"subject": "marketplace", "vcs": "https://github.com/arkhai-io/simple-compute-market",
             "oci_namespace": "arkhai", "npm_group": "@arkhai", "platforms": ["linux/amd64"]},
 "cases": [
   {"file": "valid/inventory.cdx.json",
    "expect": {"version": null, "source_revision": "…", "uncommitted": false, "inventory": null,
               "digest": "…", "revision_name": "97f39de5e",
               "components": [{"bom_ref": "binary/market", "kind": "binary", "name": "market",
                               "version": null, "identity": "…", "tag": null,
                               "file_name": null}, …]}},
   {"file": "refused/committed-dirty-image-tag.cdx.json",
    "refusals": [{"code": "dirty-name", "where": "image/registry"}]}]}
```

A reader passes the vectors when, under the manifest's profile, it reads every
valid case to exactly its `expect` — the components in document order — and
refuses every refused case with exactly the `(code, where)` pairs its `refusals`
list, in any order. A refused case names its refusals by code and `where`, never
by message. Every code the reader makes has a refused case.

A Python adopter pinning the wheel reads the vectors the built wheel ships, with
no checkout of the component's source:

```python
from importlib.resources import files

layout_2 = files("build_inventory") / "vectors" / "layout-2"
manifest = json.loads((layout_2 / "manifest.json").read_text(encoding="utf-8"))
for case in manifest["cases"]:
    data = (layout_2 / case["file"]).read_bytes()
```

An adopter whose tooling is in another language keeps its own implementation and
runs the same cases, read from the component's source at a pinned revision, under
`src/build_inventory/vectors/layout-2/`, each case's `file` relative to the
manifest; so every reader is held to one set of rules whether or not it imports
this one.

## Versions

The wheel's version is its own, starting at `0.1.0`: it moves whenever its bytes
do, so a version once distributed never names other bytes. The layout's number is
apart from it. Layout 2 is a versioned contract and is never changed in place: a
layout 3 is a new value read beside `2`, with a vector set of its own beside
`vectors/layout-2/`, leaving layout 2 and its vectors unchanged.

## Development

From this directory:

- `make test` type-checks the package (`mypy --strict`) and runs its tests: the
  unit tests, the vectors and the structure test among them, and the
  external-process integration tests of the `git` helper, of the core in an
  interpreter where no process can start, and of the built wheel installed with no
  checkout.
- `make build` builds its wheel into `dist/`, or into `DIST_DIR`.
