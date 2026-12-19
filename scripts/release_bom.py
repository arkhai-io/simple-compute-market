"""Read a marketplace bill of materials, in layout 1 or 2, and check and digest a
chart's package.

A marketplace release is recorded by one commit on its release branch that adds
`manifests/release-bom.cdx.json`; `make check-release-versions`,
`make check-release-record` and `make check-release-bom` read it here, and only
in a layout this reader knows. Both layouts are CycloneDX 1.6, and this
repository owns both (`docs/guidance/repository/published-packages.md`, "The bill
of materials").

Layout 1:

- the subject, `metadata.component`, is the release: bom-ref and name
  `marketplace`, the release semver, the repository's public vcs link, and the
  properties `arkhai:bom-layout` = `1` and `arkhai:source-revision`, the full
  commit every component was built from;
- each component has bom-ref `<kind>/<name>` and one content identity: a wheel
  its SHA-256 and a `pkg:pypi` purl naming its file, an image its manifest
  digest and a `pkg:oci` purl tagged `<name>-<rev9>`, the chart its version and
  `arkhai:content-digest`, the binary its SHA-256 and `arkhai:platform`, and an
  npm package its version and SHA-512.

Layout 2 is layout 1 but for these:

- the subject's properties are `arkhai:bom-layout` = `2`,
  `arkhai:source-revision` (the nearest commit, for an uncommitted build) and
  `arkhai:uncommitted`, `true` or `false`, always present;
- a document whose subject has no version is a build's inventory; one whose
  subject has the release semver is a release's record, which also carries
  `arkhai:inventory` = `sha256:<64 hex>`, the digest of the inventory it was
  derived from;
- an image's purl tag is `<name>-<rev9>`, `<name>-<rev9>-dirty` for an
  uncommitted build;
- the chart's identity is its package's SHA-256, a hash, and an uncommitted
  build's chart is versioned `<x.y.z>-dirty.g<rev9>`;
- two kinds are added: `dev-image`, a development image held as an image is, and
  `file`, a plain file identified by its SHA-256.

The document's identity is the SHA-256 of its bytes as committed, so the reader
digests those bytes and never re-serializes them. It refuses a layout it does
not know, and any field, purl qualifier or URL the document's layout does not
admit: the document is committed to a public repository, so it may carry content
identities and nothing else, in particular no registry host, project or path
(`AGENTS.md`, "Public repository discipline"). What a release may hold beyond the
layout — no inventory, no uncommitted build, no development image — the release
checks refuse.

A chart's package is judged by its own members, read from the package file
alone. Its identity in layout 2 is the package's SHA-256; in layout 1 it is the
content digest, a dirhash of the package's regular files, computed from the
archive rather than the chart's directory because Helm rewrites every
`Chart.yaml` it packages. Neither may follow local state, so a package storing a
path twice, or a member path Git ignores under the chart's directory, is refused
rather than identified.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tarfile
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from release_components import REPO_ROOT, chart_field

PATH = "manifests/release-bom.cdx.json"
LAYOUTS = ("1", "2")
PUBLIC_VCS_URL = "https://github.com/arkhai-io/simple-compute-market"
HELM_VERSION_FILE = ".helm-version"

KINDS = ("wheel", "image", "dev-image", "chart", "binary", "file", "npm")

_HEX = {"SHA-256": re.compile(r"^[0-9a-f]{64}$"), "SHA-512": re.compile(r"^[0-9a-f]{128}$")}
_SHA256 = _HEX["SHA-256"]
_REVISION = re.compile(r"^[0-9a-f]{40}$")
_INVENTORY = re.compile(r"^sha256:[0-9a-f]{64}$")
_UNCOMMITTED = re.compile(r"^(true|false)$")
SEMVER = r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?"
_SEMVER = re.compile(rf"^{SEMVER}$")
# Every version a layout records — a wheel's, the chart's, an npm package's —
# begins with a digit.
_VERSION = re.compile(r"^[0-9][0-9A-Za-z.+!-]*$")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")

_HEADER_KEYS = ("bomFormat", "specVersion", "version", "metadata", "components")
_METADATA_KEYS = ("lifecycles", "component")
_SUBJECT_KEYS = ("type", "bom-ref", "name", "version", "externalReferences", "properties")
_INVENTORY_SUBJECT_KEYS = tuple(key for key in _SUBJECT_KEYS if key != "version")

# The subject's properties: layout 1's, a layout-2 inventory's, a layout-2 record's.
_LAYOUT_1_PROPERTIES = ("arkhai:bom-layout", "arkhai:source-revision")
_INVENTORY_PROPERTIES = (*_LAYOUT_1_PROPERTIES, "arkhai:uncommitted")
_RECORD_PROPERTIES = (*_INVENTORY_PROPERTIES, "arkhai:inventory")

_IMAGE_KEYS = ("type", "bom-ref", "name", "hashes", "purl")
# Each layout's kinds, each with its component type and the keys it gives it.
_COMPONENT_KEYS: dict[str, dict[str, tuple[str, tuple[str, ...]]]] = {
    "1": {
        "wheel": ("library", ("type", "bom-ref", "name", "version", "hashes", "purl")),
        "image": ("container", _IMAGE_KEYS),
        "chart": ("application", ("type", "bom-ref", "name", "version", "properties")),
        "binary": ("application", ("type", "bom-ref", "name", "hashes", "properties")),
        "npm": ("library", ("type", "bom-ref", "group", "name", "version", "hashes")),
    },
    "2": {
        "wheel": ("library", ("type", "bom-ref", "name", "version", "hashes", "purl")),
        "image": ("container", _IMAGE_KEYS),
        "dev-image": ("container", _IMAGE_KEYS),
        "chart": ("application", ("type", "bom-ref", "name", "version", "hashes")),
        "binary": ("application", ("type", "bom-ref", "name", "hashes", "properties")),
        "file": ("file", ("type", "bom-ref", "name", "hashes")),
        "npm": ("library", ("type", "bom-ref", "group", "name", "version", "hashes")),
    },
}
# The hash each kind's identity is, where a hash is; layout 1's chart has none.
_HASH_ALGORITHM = {"wheel": "SHA-256", "image": "SHA-256", "dev-image": "SHA-256",
                   "chart": "SHA-256", "binary": "SHA-256", "file": "SHA-256",
                   "npm": "SHA-512"}
_NPM_GROUP = "@arkhai"
_PLATFORM = "linux/amd64"


class BomError(ValueError):
    """A bill of materials this reader refuses, or a digest it cannot compute."""


@dataclass(frozen=True)
class Component:
    """One component by its bom-ref, its version where its kind has one, and its
    content identity: the hex digest its layout records for its kind."""

    bom_ref: str
    kind: str
    name: str
    version: str | None
    identity: str


@dataclass(frozen=True)
class Bom:
    """A bill of materials as read. `version` is the release semver, and None for
    a layout-2 inventory; `inventory` is a layout-2 record's `arkhai:inventory`;
    `uncommitted` is False in layout 1, which records only committed builds."""

    digest: str
    layout: str
    version: str | None
    source_revision: str
    uncommitted: bool
    inventory: str | None
    components: tuple[Component, ...]

    @property
    def is_inventory(self) -> bool:
        """A layout-2 document whose subject has no version describes a build, not
        a release."""
        return self.version is None

    def by_ref(self) -> dict[str, list[Component]]:
        """Each bom-ref with every component carrying it, in document order."""
        found: dict[str, list[Component]] = {}
        for component in self.components:
            found.setdefault(component.bom_ref, []).append(component)
        return found


class _Reader:
    """The problems found reading one document in one layout."""

    def __init__(self, layout: str):
        self.layout = layout
        self.problems: list[str] = []

    def add(self, problem: str) -> None:
        self.problems.append(problem)

    def keys(self, value: Any, allowed: tuple[str, ...], where: str) -> bool:
        if not isinstance(value, dict):
            self.add(f"{where} is not an object")
            return False
        for key in value:
            if key not in allowed:
                self.add(f"{where} has field {key!r}, which layout {self.layout} does not admit")
        for key in allowed:
            if key not in value:
                self.add(f"{where} has no {key!r}")
        return True

    def string(self, value: Any, pattern: re.Pattern[str], where: str) -> str | None:
        if isinstance(value, str) and pattern.match(value):
            return value
        self.add(f"{where} is {json.dumps(value)}, which layout {self.layout} does not admit")
        return None

    def properties(self, value: Any, names: tuple[str, ...], where: str) -> dict[str, Any]:
        """The named properties, refusing any other or a repeated one."""
        if not isinstance(value, list):
            self.add(f"{where}.properties is not a list")
            return {}
        found: dict[str, Any] = {}
        for index, item in enumerate(value):
            at = f"{where}.properties[{index}]"
            if not self.keys(item, ("name", "value"), at):
                continue
            name = item.get("name")
            if name not in names:
                self.add(f"{at} is property {json.dumps(name)}, which layout {self.layout} "
                         "does not admit")
            elif name in found:
                self.add(f"{where} has property {name!r} twice")
            else:
                found[name] = item.get("value")
        for name in names:
            if name not in found:
                self.add(f"{where} has no property {name!r}")
        return found

    def hash(self, value: Any, algorithm: str, where: str) -> str | None:
        if not isinstance(value, list) or len(value) != 1:
            self.add(f"{where}.hashes is not one {algorithm} hash")
            return None
        entry = value[0]
        if not self.keys(entry, ("alg", "content"), f"{where}.hashes[0]"):
            return None
        if entry.get("alg") != algorithm:
            self.add(f"{where}.hashes[0].alg is {json.dumps(entry.get('alg'))}, not {algorithm!r}")
            return None
        return self.string(entry.get("content"), _HEX[algorithm], f"{where}.hashes[0].content")

    def purl(self, component: dict[str, Any], kind: str, name: str, version: str | None,
             identity: str | None, tag: str, where: str) -> None:
        purl = component.get("purl")
        if not isinstance(purl, str):
            self.add(f"{where}.purl is not a string")
            return
        if "repository_url=" in purl:
            self.add(f"{where}.purl carries a repository_url, which names a registry")
            return
        if kind == "wheel":
            file_name = re.escape(re.sub(r"[-_.]+", "_", name))
            pattern = (rf"^pkg:pypi/{re.escape(name)}@{re.escape(version or '')}"
                       rf"\?file_name=(?i:{file_name})-{re.escape(version or '')}"
                       r"-[A-Za-z0-9_.-]+\.whl$")
            expected = f"pkg:pypi/{name}@{version}?file_name=<its wheel file>"
        else:
            pattern = rf"^pkg:oci/arkhai@sha256%3A{re.escape(identity or '')}\?tag={re.escape(tag)}$"
            expected = f"pkg:oci/arkhai@sha256%3A<its digest>?tag={tag}"
        if not re.match(pattern, purl):
            self.add(f"{where}.purl is {json.dumps(purl)}, not {expected}")

    def component(self, value: Any, index: int, revision: str | None,
                  uncommitted: bool) -> Component | None:
        where = f"components[{index}]"
        kinds = _COMPONENT_KEYS[self.layout]
        bom_ref = value.get("bom-ref") if isinstance(value, dict) else None
        kind, _, name = bom_ref.partition("/") if isinstance(bom_ref, str) else ("", "", "")
        if kind not in kinds:
            self.add(f"{where} has bom-ref {json.dumps(bom_ref)}, not <kind>/<name> with a "
                     f"kind layout {self.layout} admits: {', '.join(kinds)}")
            return None
        where = bom_ref
        component_type, keys = kinds[kind]
        before = len(self.problems)
        if not self.keys(value, keys, where) or len(self.problems) > before:
            return None
        if value.get("type") != component_type:
            self.add(f"{where}.type is {json.dumps(value.get('type'))}, not {component_type!r}")
        if self.string(name, _NAME, f"{where} name") and value.get("name") != name:
            self.add(f"{where}.name is {json.dumps(value.get('name'))}, not {name!r}")
        version = None
        if "version" in keys:
            version = self.string(value.get("version"), _VERSION, f"{where}.version")
        identity = None
        if "hashes" in keys:
            identity = self.hash(value.get("hashes"), _HASH_ALGORITHM[kind], where)
        rev9 = revision[:9] if revision else "<rev9>"
        if kind in ("wheel", "image", "dev-image"):
            tag = f"{name}-{rev9}" + ("-dirty" if uncommitted else "")
            self.purl(value, kind, name, version, identity, tag, where)
        if kind == "chart" and self.layout == "1":
            digest = self.properties(value.get("properties"), ("arkhai:content-digest",), where)
            if "arkhai:content-digest" in digest:
                identity = self.string(digest["arkhai:content-digest"], _SHA256,
                                       f"{where} arkhai:content-digest")
        if kind == "chart" and self.layout == "2" and version is not None:
            dirty = re.match(rf"^\d+\.\d+\.\d+-dirty\.g{re.escape(rev9)}$", version)
            if uncommitted and not dirty:
                self.add(f"{where}.version is {json.dumps(version)}; an uncommitted build's "
                         f"chart is versioned <x.y.z>-dirty.g{rev9}")
            elif not uncommitted and re.search(r"-dirty\.g[0-9a-f]{9}$", version):
                self.add(f"{where}.version is {json.dumps(version)}, an uncommitted build's "
                         "version, in a committed build's document")
        if kind == "binary":
            platform = self.properties(value.get("properties"), ("arkhai:platform",), where)
            if "arkhai:platform" in platform and platform["arkhai:platform"] != _PLATFORM:
                self.add(f"{where} arkhai:platform is "
                         f"{json.dumps(platform['arkhai:platform'])}, not {_PLATFORM!r}")
        if kind == "npm" and value.get("group") != _NPM_GROUP:
            self.add(f"{where}.group is {json.dumps(value.get('group'))}, not {_NPM_GROUP!r}")
        if len(self.problems) > before or identity is None:
            return None
        return Component(bom_ref=bom_ref, kind=kind, name=name, version=version,
                         identity=identity)


class _RepeatedKey(ValueError):
    pass


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """An object's members, refusing a key stated twice: JSON parsers keep one copy
    or the other, so a repeated key could hide a field from this reader."""
    found: dict[str, Any] = {}
    for key, value in pairs:
        if key in found:
            raise _RepeatedKey(key)
        found[key] = value
    return found


def _urls(value: Any, where: str, found: list[str]) -> None:
    """Every location holding a string that is a URL, a component's named by its
    bom-ref."""
    if isinstance(value, dict):
        for key, item in value.items():
            _urls(item, f"{where}.{key}" if where else key, found)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            label = f"{where}[{index}]"
            if where == "components" and isinstance(item, dict) and isinstance(
                    item.get("bom-ref"), str):
                label = item["bom-ref"]
            _urls(item, label, found)
    elif isinstance(value, str) and _URL.search(value):
        found.append(where)


def layout(document: Any) -> Any:
    """The `arkhai:bom-layout` the document's subject states, or None."""
    try:
        properties = document["metadata"]["component"]["properties"]
    except (KeyError, TypeError):
        return None
    if not isinstance(properties, list):
        return None
    for item in properties:
        if isinstance(item, dict) and item.get("name") == "arkhai:bom-layout":
            return item.get("value")
    return None


def parse(data: bytes, source: str = PATH) -> Bom:
    """The bill of materials in `data`, or `BomError` naming every problem.

    `Bom.digest` is the SHA-256 of `data` exactly as given.
    """
    try:
        document = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_keys)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BomError(f"{source}: not UTF-8 JSON: {error}") from error
    except _RepeatedKey as error:
        raise BomError(f"{source}: an object states {str(error)!r} twice; a reader taking "
                       "either copy would read another document") from error
    stated = layout(document)
    if stated not in LAYOUTS:
        raise BomError(f"{source}: arkhai:bom-layout is {json.dumps(stated)}; "
                       f"this reader knows only layouts {' and '.join(LAYOUTS)}")

    reader = _Reader(stated)
    reader.keys(document, _HEADER_KEYS, "the document")
    for key, expected in (("bomFormat", "CycloneDX"), ("specVersion", "1.6"), ("version", 1)):
        # Compared with its type, since Python takes `true` and `1.0` to equal 1.
        if key in document and (type(document[key]), document[key]) != (type(expected), expected):
            reader.add(f"{key} is {json.dumps(document[key])}, not {json.dumps(expected)}")

    metadata = document.get("metadata")
    subject: dict[str, Any] = {}
    # A layout-2 subject with no version is an inventory, which holds no
    # `arkhai:inventory`; with one it is a record, which must.
    is_inventory = (stated == "2" and isinstance(metadata, dict)
                    and isinstance(metadata.get("component"), dict)
                    and "version" not in metadata["component"])
    if reader.keys(metadata, _METADATA_KEYS, "metadata"):
        if metadata.get("lifecycles") != [{"phase": "post-build"}]:
            reader.add("metadata.lifecycles is not [{\"phase\": \"post-build\"}]")
        if reader.keys(metadata.get("component"),
                       _INVENTORY_SUBJECT_KEYS if is_inventory else _SUBJECT_KEYS,
                       "the subject"):
            subject = metadata["component"]
    version = revision = inventory = None
    uncommitted = False
    if subject:
        for key, expected in (("type", "application"), ("bom-ref", "marketplace"),
                              ("name", "marketplace")):
            if subject.get(key) != expected:
                reader.add(f"the subject's {key} is {json.dumps(subject.get(key))}, "
                           f"not {expected!r}")
        if not is_inventory:
            version = reader.string(subject.get("version"), _SEMVER, "the subject's version")
        if subject.get("externalReferences") != [{"type": "vcs", "url": PUBLIC_VCS_URL}]:
            reader.add("the subject's externalReferences are not the one vcs link "
                       f"{PUBLIC_VCS_URL}")
        names = (_LAYOUT_1_PROPERTIES if stated == "1"
                 else _INVENTORY_PROPERTIES if is_inventory else _RECORD_PROPERTIES)
        properties = reader.properties(subject.get("properties"), names, "the subject")
        if "arkhai:source-revision" in properties:
            revision = reader.string(properties["arkhai:source-revision"], _REVISION,
                                     "the subject's arkhai:source-revision")
        if "arkhai:uncommitted" in properties:
            uncommitted = reader.string(properties["arkhai:uncommitted"], _UNCOMMITTED,
                                        "the subject's arkhai:uncommitted") == "true"
        if "arkhai:inventory" in properties:
            inventory = reader.string(properties["arkhai:inventory"], _INVENTORY,
                                      "the subject's arkhai:inventory")

    components: list[Component] = []
    raw_components = document.get("components")
    if isinstance(raw_components, list):
        for index, value in enumerate(raw_components):
            component = reader.component(value, index, revision, uncommitted)
            if component is not None:
                components.append(component)
    elif "components" in document:
        reader.add("components is not a list")

    urls: list[str] = []
    _urls(document, "", urls)
    for where in urls:
        if where != "metadata.component.externalReferences[0].url":
            reader.add(f"{where} holds a URL; the only URL layout {stated} admits is the "
                       "vcs link")

    if reader.problems:
        raise BomError(f"{source}:\n" + "\n".join(f"  {line}" for line in reader.problems))
    assert revision is not None and (is_inventory or version is not None)
    return Bom(digest=hashlib.sha256(data).hexdigest(), layout=stated, version=version,
               source_revision=revision, uncommitted=uncommitted, inventory=inventory,
               components=tuple(components))


def dirhash(files: Iterable[tuple[str, bytes]]) -> str:
    """The content digest of a set of files, each given by its path and contents.

    Its lines, one per file in bytewise order of path, are the file's lowercase
    SHA-256 hex, two spaces, its path and a newline; the digest is the lowercase
    SHA-256 hex of those lines. Only the paths and contents enter it, so two
    archives holding the same files under different metadata share a digest.
    """
    entries = sorted(files, key=lambda entry: entry[0].encode("utf-8"))
    paths = [path for path, _ in entries]
    for path in paths:
        if "\n" in path or not path:
            raise BomError(f"cannot digest a file named {path!r}")
    repeated = sorted({path for path in paths if paths.count(path) > 1})
    if repeated:
        raise BomError("cannot digest two files at one path: " + ", ".join(repeated))
    lines = "".join(f"{hashlib.sha256(data).hexdigest()}  {path}\n" for path, data in entries)
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def files_digest(paths: Iterable[Path]) -> str:
    """The dirhash of files named by their base names, as the wheelhouse digest is."""
    return dirhash((path.name, path.read_bytes()) for path in paths)


def archive_files(archive: Path) -> dict[str, bytes]:
    """A gzipped tar archive's regular files by archive path.

    An archive storing a path more than once is refused, even with the same
    contents each time: a reader that counts every stored file and one that
    collapses repeats would see two packages in one. `helm package` stores a path
    twice only when a subchart's archive lies beside its directory, which the
    chart's `.helmignore` keeps out of every package.
    """
    files: dict[str, bytes] = {}
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar.getmembers():
                if not member.isreg():
                    continue
                if member.name in files:
                    raise BomError(f"{archive.name} stores {member.name} more than once")
                handle = tar.extractfile(member)
                assert handle is not None
                files[member.name] = handle.read()
    except (OSError, tarfile.TarError) as error:
        raise BomError(f"cannot read {archive} as a gzipped tar archive: {error}") from error
    return files


def archive_digest(archive: Path) -> str:
    """The dirhash of a gzipped tar archive's regular files, by archive path."""
    return dirhash(archive_files(archive).items())


def archive_paths(archive: Path) -> list[str]:
    """The paths of a gzipped tar archive's regular files, in the order stored."""
    with tarfile.open(archive, "r:gz") as tar:
        return [member.name for member in tar.getmembers() if member.isreg()]


def git_ignored_members(chart_dir: Path, paths: Iterable[str]) -> set[str]:
    """Those of `paths`, each relative to `chart_dir`, that Git ignores there.

    `git check-ignore` judges each path by name, whether or not the tree holds
    it, so a package is judged by what it stores and not by what the directory
    holds today. A tracked path is never ignored.
    """
    listed = [path for path in paths if path]
    if not listed:
        return set()
    result = subprocess.run(
        ["git", "check-ignore", "-z", "--stdin"], cwd=chart_dir,
        input="".join(f"{path}\0" for path in listed).encode("utf-8"), capture_output=True)
    # check-ignore exits 1 when it ignores none of the paths.
    if result.returncode not in (0, 1):
        raise BomError(f"cannot ask Git which of the package's paths it ignores under "
                       f"{chart_dir}: {result.stderr.decode('utf-8', 'replace').strip()}")
    return {path for path in result.stdout.decode("utf-8").split("\0") if path}


@dataclass(frozen=True)
class ChartPackage:
    """A chart's package by the name and version its `Chart.yaml` states, its
    SHA-256 (layout 2's identity), and its content digest (layout 1's)."""

    name: str
    version: str
    sha256: str
    content_digest: str


def read_chart_package(package: Path, chart_dir: Path,
                       ignored: Callable[[Path, list[str]], set[str]] = git_ignored_members
                       ) -> ChartPackage:
    """The identities of the chart package `package`, packed from `chart_dir`.

    Everything is read from the package file: its members, its `Chart.yaml`, its
    bytes. It is refused when it stores a path twice, stores anything outside
    one top-level directory, states no name or version, or stores a member path
    that Git ignores under `chart_dir` (`ignored` answers which): such a file —
    a lock `helm dependency update` writes, a test run's cache — is local state,
    so an identity counting it would change with no tracked file changing. The
    chart's `.helmignore` keeps the known ones out; this refusal catches the next.
    """
    files = archive_files(package)
    tops = {path.split("/", 1)[0] for path in files}
    outside = sorted(path for path in files if "/" not in path)
    if outside or len(tops) != 1:
        raise BomError(f"{package.name} stores files outside one chart directory: "
                       + ", ".join(outside or sorted(tops)))
    (top,) = tops
    chart_yaml = files.get(f"{top}/Chart.yaml")
    text = chart_yaml.decode("utf-8", "replace") if chart_yaml is not None else ""
    name, version = chart_field(text, "name"), chart_field(text, "version")
    if not name or not version:
        raise BomError(f"{package.name}'s {top}/Chart.yaml states no name or no version")
    stored = sorted(path.split("/", 1)[1] for path in files)
    found = sorted(set(stored) & ignored(chart_dir, stored))
    if found:
        raise BomError(f"{package.name} stores {len(found)} file(s) Git ignores under "
                       f"{chart_dir}; name them in its .helmignore: " + ", ".join(found))
    return ChartPackage(name=name, version=version,
                        sha256=hashlib.sha256(package.read_bytes()).hexdigest(),
                        content_digest=dirhash(files.items()))


def run_helm(args: list[str]) -> str:
    """Run Helm and return its standard output."""
    result = subprocess.run(["helm", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise BomError(f"helm {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def pinned_helm(root: Path = REPO_ROOT) -> str:
    """The Helm release `.helm-version` pins, such as `v4.3.0`."""
    pin = root / HELM_VERSION_FILE
    try:
        version = pin.read_text(encoding="utf-8").strip()
    except FileNotFoundError as error:
        raise BomError(f"{pin} is missing") from error
    if not re.match(r"^v\d+\.\d+\.\d+$", version):
        raise BomError(f"{pin} holds {version!r}, not a Helm release such as v4.3.0")
    return version


def package_chart(chart_dir: Path, root: Path = REPO_ROOT,
                  helm: Callable[[list[str]], str] = run_helm,
                  ignored: Callable[[Path, list[str]], set[str]] = git_ignored_members
                  ) -> ChartPackage:
    """Package the chart at `chart_dir` with the pinned Helm, as `make dist-helm`
    does, and return the package's identities (`read_chart_package`).

    Refuses under any other Helm, whose `Chart.yaml` rewrite may differ.
    """
    pinned = pinned_helm(root)
    reported = helm(["version", "--short"]).strip()
    if reported.split("+", 1)[0] != pinned:
        raise BomError(f"the chart's content digest needs Helm {pinned} ({HELM_VERSION_FILE}); "
                       f"`helm version --short` reports {reported or 'nothing'}")
    chart_yaml = (chart_dir / "Chart.yaml").read_text(encoding="utf-8")
    name, version = chart_field(chart_yaml, "name"), chart_field(chart_yaml, "version")
    if not name or not version:
        raise BomError(f"{chart_dir / 'Chart.yaml'} states no name or no version")
    with tempfile.TemporaryDirectory() as destination:
        helm(["package", str(chart_dir), "--destination", destination])
        archive = Path(destination) / f"{name}-{version}.tgz"
        if not archive.is_file():
            raise BomError(f"helm package wrote no {archive.name}")
        return read_chart_package(archive, chart_dir, ignored)
