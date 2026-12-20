"""Read a marketplace bill of materials, in layout 1 or 2, and digest a chart's
package.

A marketplace release is recorded by one commit on its release branch that adds
`manifests/release-bom.cdx.json`; `make check-release-versions`,
`make check-release-record` and `make check-release-bom` read it here, and only
in a layout this reader knows (`docs/guidance/repository/published-packages.md`,
"The bill of materials").

`parse` dispatches on the document's `arkhai:bom-layout`:

- `2` goes to the build-inventory wheel's reader, under this repository's
  `PROFILE`. Layout 2 is the wheel's: its README and test vectors define it, and
  its reader refuses with a stable code and `where` per refusal (`BomRefused`).
- `1` goes to the layout-1 reader kept here, in which the records through
  `marketplace-v0.5.0` are cut. It is frozen, since no layout-1 record is cut
  again, and it builds the wheel's own `Bom` and `Component`, so every check
  sees one type whichever layout it read.
- Any other layout is refused, never skipped.

The release checks run under the host's plain `python3`, offline, with nothing
built or installed first, so this module puts the wheel's source in this
checkout on the path, as the scripts reach each other, and is the scripts' one
way into it: they take the wheel's names they need from here.

A chart's package is judged by the wheel's `read_chart_package`, from its own
members, with `ignored_under` answering what Git ignores under the chart's
directory. Its layout-1 identity, the content digest, is a dirhash of the
package's regular files, computed from the archive rather than the chart's
directory because Helm rewrites every `Chart.yaml` it packages; it serves only
layout 1, so it stays here.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from release_components import REPO_ROOT, chart_field

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "build-inventory" / "src"))

# The wheel's names the scripts use, re-exported so that each reaches the wheel
# through this module's path entry.
from build_inventory import (  # noqa: E402
    Bom,
    BomRefused,
    ChartPackage,
    Component,
    Ignored,
    PackageRefused,
    Profile,
    read_chart_package,
)
from build_inventory import parse as parse_layout_2  # noqa: E402
from build_inventory.git import ignored_under  # noqa: E402

__all__ = [
    "LAYOUTS", "PATH", "PROFILE", "PUBLIC_VCS_URL", "SEMVER", "Bom", "BomError", "BomRefused",
    "ChartPackage", "Component", "PackageRefused", "content_digest", "dirhash", "files_digest",
    "ignored_under", "package_chart", "parse", "pinned_helm", "read_chart_package", "run_helm",
]

PATH = "manifests/release-bom.cdx.json"
LAYOUTS = ("1", "2")
PUBLIC_VCS_URL = "https://github.com/arkhai-io/simple-compute-market"
HELM_VERSION_FILE = ".helm-version"

# This repository's facts, which layout 2 leaves to each repository: its subject,
# its public vcs link, its images' OCI namespace, its npm group and the platform
# its binary is built for.
PROFILE = Profile(subject="marketplace", vcs=PUBLIC_VCS_URL, oci_namespace="arkhai",
                  npm_group="@arkhai", platforms=("linux/amd64",))

SEMVER = r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?"


class BomError(ValueError):
    """A layout-1 bill of materials this reader refuses, a document in no layout it
    knows, or a digest it cannot compute."""


# The layout-1 reader. Every field and purl is matched whole (`re.fullmatch`), so
# no value carries a trailing newline past what its pattern admits.

_HEX = {"SHA-256": re.compile(r"[0-9a-f]{64}"), "SHA-512": re.compile(r"[0-9a-f]{128}")}
_SHA256 = _HEX["SHA-256"]
_REVISION = re.compile(r"[0-9a-f]{40}")
_SEMVER = re.compile(SEMVER)
# Every version layout 1 records — a wheel's, the chart's, an npm package's —
# begins with a digit, so none can carry a host.
_VERSION = re.compile(r"[0-9][0-9A-Za-z.+!-]*")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")

_HEADER_KEYS = ("bomFormat", "specVersion", "version", "metadata", "components")
_METADATA_KEYS = ("lifecycles", "component")
_SUBJECT_KEYS = ("type", "bom-ref", "name", "version", "externalReferences", "properties")
_SUBJECT_PROPERTIES = ("arkhai:bom-layout", "arkhai:source-revision")

# Layout 1's kinds, each with its component type and the keys it gives it.
_COMPONENT_KEYS: dict[str, tuple[str, tuple[str, ...]]] = {
    "wheel": ("library", ("type", "bom-ref", "name", "version", "hashes", "purl")),
    "image": ("container", ("type", "bom-ref", "name", "hashes", "purl")),
    "chart": ("application", ("type", "bom-ref", "name", "version", "properties")),
    "binary": ("application", ("type", "bom-ref", "name", "hashes", "properties")),
    "npm": ("library", ("type", "bom-ref", "group", "name", "version", "hashes")),
}
# The hash each kind's identity is; the chart's is a property instead.
_HASH_ALGORITHM = {"wheel": "SHA-256", "image": "SHA-256", "binary": "SHA-256",
                   "npm": "SHA-512"}


class _Layout1Reader:
    """The problems found reading one layout-1 document."""

    def __init__(self) -> None:
        self.problems: list[str] = []

    def add(self, problem: str) -> None:
        self.problems.append(problem)

    def keys(self, value: Any, allowed: tuple[str, ...], where: str) -> bool:
        if not isinstance(value, dict):
            self.add(f"{where} is not an object")
            return False
        for key in value:
            if key not in allowed:
                self.add(f"{where} has field {key!r}, which layout 1 does not admit")
        for key in allowed:
            if key not in value:
                self.add(f"{where} has no {key!r}")
        return True

    def string(self, value: Any, pattern: re.Pattern[str], where: str) -> str | None:
        if isinstance(value, str) and pattern.fullmatch(value):
            return value
        self.add(f"{where} is {json.dumps(value)}, which layout 1 does not admit")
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
                self.add(f"{at} is property {json.dumps(name)}, which layout 1 does not admit")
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
            pattern = (rf"pkg:pypi/{re.escape(name)}@{re.escape(version or '')}"
                       rf"\?file_name=(?i:{file_name})-{re.escape(version or '')}"
                       r"-[A-Za-z0-9_.-]+\.whl")
            expected = f"pkg:pypi/{name}@{version}?file_name=<its wheel file>"
        else:
            pattern = (rf"pkg:oci/{re.escape(PROFILE.oci_namespace)}@sha256%3A"
                       rf"{re.escape(identity or '')}\?tag={re.escape(tag)}")
            expected = f"pkg:oci/{PROFILE.oci_namespace}@sha256%3A<its digest>?tag={tag}"
        if not re.fullmatch(pattern, purl):
            self.add(f"{where}.purl is {json.dumps(purl)}, not {expected}")

    def component(self, value: Any, index: int, revision: str | None) -> Component | None:
        where = f"components[{index}]"
        bom_ref = value.get("bom-ref") if isinstance(value, dict) else None
        kind, _, name = bom_ref.partition("/") if isinstance(bom_ref, str) else ("", "", "")
        if kind not in _COMPONENT_KEYS:
            self.add(f"{where} has bom-ref {json.dumps(bom_ref)}, not <kind>/<name> with a "
                     f"kind layout 1 admits: {', '.join(_COMPONENT_KEYS)}")
            return None
        assert isinstance(bom_ref, str)
        where = bom_ref
        component_type, keys = _COMPONENT_KEYS[kind]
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
        if kind in _HASH_ALGORITHM:
            identity = self.hash(value.get("hashes"), _HASH_ALGORITHM[kind], where)
        if kind in ("wheel", "image"):
            rev9 = revision[:9] if revision else "<rev9>"
            self.purl(value, kind, name, version, identity, f"{name}-{rev9}", where)
        if kind == "chart":
            digest = self.properties(value.get("properties"), ("arkhai:content-digest",), where)
            if "arkhai:content-digest" in digest:
                identity = self.string(digest["arkhai:content-digest"], _SHA256,
                                       f"{where} arkhai:content-digest")
        if kind == "binary":
            platform = self.properties(value.get("properties"), ("arkhai:platform",), where)
            if "arkhai:platform" in platform and platform["arkhai:platform"] not in (
                    PROFILE.platforms):
                self.add(f"{where} arkhai:platform is "
                         f"{json.dumps(platform['arkhai:platform'])}, not "
                         f"{' or '.join(map(repr, PROFILE.platforms))}")
        if kind == "npm" and value.get("group") != PROFILE.npm_group:
            self.add(f"{where}.group is {json.dumps(value.get('group'))}, not "
                     f"{PROFILE.npm_group!r}")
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


def _stated_layout(document: Any) -> Any:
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


def _parse_layout_1(data: bytes, document: dict[str, Any], source: str) -> Bom:
    reader = _Layout1Reader()
    reader.keys(document, _HEADER_KEYS, "the document")
    for key, expected in (("bomFormat", "CycloneDX"), ("specVersion", "1.6"), ("version", 1)):
        # Compared with its type, since Python takes `true` and `1.0` to equal 1.
        if key in document and (type(document[key]), document[key]) != (type(expected), expected):
            reader.add(f"{key} is {json.dumps(document[key])}, not {json.dumps(expected)}")

    metadata = document.get("metadata")
    subject: dict[str, Any] = {}
    if reader.keys(metadata, _METADATA_KEYS, "metadata"):
        assert isinstance(metadata, dict)
        if metadata.get("lifecycles") != [{"phase": "post-build"}]:
            reader.add("metadata.lifecycles is not [{\"phase\": \"post-build\"}]")
        if reader.keys(metadata.get("component"), _SUBJECT_KEYS, "the subject"):
            subject = metadata["component"]
    version = revision = None
    if subject:
        for key, expected in (("type", "application"), ("bom-ref", PROFILE.subject),
                              ("name", PROFILE.subject)):
            if subject.get(key) != expected:
                reader.add(f"the subject's {key} is {json.dumps(subject.get(key))}, "
                           f"not {expected!r}")
        version = reader.string(subject.get("version"), _SEMVER, "the subject's version")
        if subject.get("externalReferences") != [{"type": "vcs", "url": PROFILE.vcs}]:
            reader.add(f"the subject's externalReferences are not the one vcs link {PROFILE.vcs}")
        properties = reader.properties(subject.get("properties"), _SUBJECT_PROPERTIES,
                                       "the subject")
        if "arkhai:source-revision" in properties:
            revision = reader.string(properties["arkhai:source-revision"], _REVISION,
                                     "the subject's arkhai:source-revision")

    components: list[Component] = []
    raw_components = document.get("components")
    if isinstance(raw_components, list):
        for index, value in enumerate(raw_components):
            component = reader.component(value, index, revision)
            if component is not None:
                components.append(component)
    elif "components" in document:
        reader.add("components is not a list")

    urls: list[str] = []
    _urls(document, "", urls)
    for where in urls:
        if where != "metadata.component.externalReferences[0].url":
            reader.add(f"{where} holds a URL; the only URL layout 1 admits is the vcs link")

    if reader.problems:
        raise BomError(f"{source}:\n" + "\n".join(f"  {line}" for line in reader.problems))
    assert revision is not None and version is not None
    return Bom(layout="1", version=version, source_revision=revision, uncommitted=False,
               inventory=None, digest=hashlib.sha256(data).hexdigest(),
               components=tuple(components))


def parse(data: bytes, source: str = PATH) -> Bom:
    """The bill of materials in `data`, in the wheel's `Bom`.

    A layout-2 document is refused with the wheel's `BomRefused`, listing each
    refusal's code and `where`; any other with `BomError`, naming every problem.
    `Bom.digest` is the SHA-256 of `data` exactly as given. A layout-1 record
    keeps a component named twice for the record check to name; layout 2 refuses
    one.
    """
    # The layout is found before any reader refuses a key stated twice, so that a
    # layout-2 document's every refusal is the wheel's own; a repeat that hides
    # the stated layout leaves either reader refusing the document.
    try:
        stated = _stated_layout(json.loads(data.decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BomError(f"{source}: not UTF-8 JSON: {error}") from error
    if stated == "2":
        return parse_layout_2(data, PROFILE, source=source)
    if stated != "1":
        raise BomError(f"{source}: arkhai:bom-layout is {json.dumps(stated)}; "
                       f"this reader knows only layouts {' and '.join(LAYOUTS)}")
    try:
        document = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_keys)
    except _RepeatedKey as error:
        raise BomError(f"{source}: an object states {str(error)!r} twice; a reader taking "
                       "either copy would read another document") from error
    return _parse_layout_1(data, document, source)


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


def content_digest(package: ChartPackage) -> str:
    """A chart package's layout-1 identity: the dirhash of its regular files by
    archive path, as `read_chart_package` read them."""
    return dirhash(package.members.items())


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
    if not re.fullmatch(r"v\d+\.\d+\.\d+", version):
        raise BomError(f"{pin} holds {version!r}, not a Helm release such as v4.3.0")
    return version


def package_chart(chart_dir: Path, root: Path = REPO_ROOT,
                  helm: Callable[[list[str]], str] = run_helm,
                  ignored: Ignored | None = None) -> ChartPackage:
    """Package the chart at `chart_dir` with the pinned Helm, as `make dist-helm`
    does, and read the package (`read_chart_package`), judging its member paths by
    `ignored`, or by what Git ignores under `chart_dir` where none is given.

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
        return read_chart_package(archive, ignored=ignored or ignored_under(chart_dir))
