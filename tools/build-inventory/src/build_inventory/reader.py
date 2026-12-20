"""Read a layout-2 document — a build's inventory or a release's record — under a
repository's profile.

The reader admits exactly what layout 2 states and the profile sets, and refuses
everything else at once: every problem it finds is a `Refusal` with a stable code,
the component or field it names, and a message, and `BomRefused` lists them all.
A document is committed to public repositories and read by deployers, so it may
carry content identities and nothing else; in particular it names no registry's
hostname, project or path, and no URL but the profile's vcs link.

Every field and purl is matched whole (`re.fullmatch`), so no value carries a
trailing newline or anything else past what its pattern admits. The document's
identity is the SHA-256 of its bytes as given, so the reader digests those bytes
and never re-serializes them.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import Enum
from typing import Any

from build_inventory.names import REVISION, Names
from build_inventory.profile import Profile

LAYOUT = "2"

KINDS = ("wheel", "image", "dev-image", "chart", "binary", "file", "npm")


class Code(str, Enum):
    """Every refusal the reader makes, by its stable code. Each has a case in the
    layout's vectors."""

    NOT_JSON = "not-json"
    REPEATED_KEY = "repeated-key"
    LAYOUT = "layout"
    UNKNOWN_FIELD = "unknown-field"
    MISSING_FIELD = "missing-field"
    REPEATED_PROPERTY = "repeated-property"
    VALUE = "value"
    PROFILE = "profile"
    KIND = "kind"
    DUPLICATE_COMPONENT = "duplicate-component"
    PURL = "purl"
    FILE_NAME = "file-name"
    DIRTY_NAME = "dirty-name"
    REPOSITORY_URL = "repository-url"
    URL = "url"


@dataclass(frozen=True)
class Refusal:
    """One problem: its stable code, the component (by bom-ref) or field it names,
    and free text. Only the code and `where` are part of the interface."""

    code: str
    where: str
    message: str


class BomRefused(ValueError):
    """A document refused, with every refusal found in it."""

    def __init__(self, source: str, refusals: Iterable[Refusal]):
        self.source = source
        self.refusals = tuple(refusals)
        super().__init__(f"{source}:\n" + "\n".join(
            f"  {refusal.where}: {refusal.message} ({refusal.code})"
            for refusal in self.refusals))


@dataclass(frozen=True)
class Component:
    """One component: its kind and name (its bom-ref is `<kind>/<name>`), its version
    where its kind has one, and its identity, the hex digest of its kind. `tag` is
    an image's purl tag and `file_name` a wheel's purl file name, each None for
    every other kind."""

    bom_ref: str
    kind: str
    name: str
    version: str | None
    identity: str
    tag: str | None = None
    file_name: str | None = None


@dataclass(frozen=True)
class Bom:
    """A document as read. `version` is a record's release semver, None for an
    inventory; `inventory` is a record's `arkhai:inventory`; `digest` is the SHA-256
    hex of the bytes read."""

    layout: str
    version: str | None
    source_revision: str
    uncommitted: bool
    inventory: str | None
    digest: str
    components: tuple[Component, ...]

    @property
    def is_inventory(self) -> bool:
        """A document whose subject has no version describes a build, not a
        release."""
        return self.version is None

    @property
    def revision_name(self) -> str:
        """`<rev9>` or `<rev9>-dirty`, the generic stores' version for the build's
        wheels and binary."""
        return Names(self.source_revision, self.uncommitted).revision

    def by_ref(self) -> dict[str, list[Component]]:
        """Each bom-ref with every component carrying it, in document order. The
        layout-2 reader refuses a bom-ref named twice, so each list it gives holds
        one."""
        found: dict[str, list[Component]] = {}
        for component in self.components:
            found.setdefault(component.bom_ref, []).append(component)
        return found


_HEX = {"SHA-256": re.compile(r"[0-9a-f]{64}"), "SHA-512": re.compile(r"[0-9a-f]{128}")}
_INVENTORY = re.compile(r"sha256:[0-9a-f]{64}")
_UNCOMMITTED = re.compile(r"true|false")
SEMVER = re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?")
# Every version a component records begins with a digit, so none can carry a hostname.
_VERSION = re.compile(r"[0-9][0-9A-Za-z.+!-]*")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")
_DIRTY_CHART = r"\d+\.\d+\.\d+-dirty\.g{rev9}"

_OCI_PURL = re.compile(r"pkg:oci/(?P<namespace>[^\s@/?#&=]+)@sha256%3A(?P<digest>[0-9a-f]{64})"
                       r"\?tag=(?P<tag>[^\s@/?#&=]+)")
_PYPI_PURL = re.compile(r"pkg:pypi/(?P<name>[^\s@/?#&=]+)@(?P<version>[^\s@/?#&=]+)"
                        r"\?file_name=(?P<file_name>[^\s@/?#&=]+)")
# The binary distribution format's tags: each a compressed set of one or more
# members separated by `.`, such as `py2.py3`; a build tag begins with a digit.
_WHEEL_TAG = r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*"
_WHEEL_BUILD_TAG = r"[0-9][A-Za-z0-9_.]*"

_HEADER_KEYS = ("bomFormat", "specVersion", "version", "metadata", "components")
_HEADER_VALUES: tuple[tuple[str, object], ...] = (
    ("bomFormat", "CycloneDX"), ("specVersion", "1.6"), ("version", 1))
_METADATA_KEYS = ("lifecycles", "component")
_LIFECYCLES = [{"phase": "post-build"}]
_RECORD_SUBJECT_KEYS = ("type", "bom-ref", "name", "version", "externalReferences",
                        "properties")
_INVENTORY_SUBJECT_KEYS = tuple(key for key in _RECORD_SUBJECT_KEYS if key != "version")
_INVENTORY_PROPERTIES = ("arkhai:bom-layout", "arkhai:source-revision", "arkhai:uncommitted")
_RECORD_PROPERTIES = (*_INVENTORY_PROPERTIES, "arkhai:inventory")

_IMAGE_KEYS = ("type", "bom-ref", "name", "hashes", "purl")
# Each kind's component type, its keys, and the algorithm of its identity's hash.
_KINDS: dict[str, tuple[str, tuple[str, ...], str]] = {
    "wheel": ("library", ("type", "bom-ref", "name", "version", "hashes", "purl"), "SHA-256"),
    "image": ("container", _IMAGE_KEYS, "SHA-256"),
    "dev-image": ("container", _IMAGE_KEYS, "SHA-256"),
    "chart": ("application", ("type", "bom-ref", "name", "version", "hashes"), "SHA-256"),
    "binary": ("application", ("type", "bom-ref", "name", "hashes", "properties"), "SHA-256"),
    "file": ("file", ("type", "bom-ref", "name", "hashes"), "SHA-256"),
    "npm": ("library", ("type", "bom-ref", "group", "name", "version", "hashes"), "SHA-512"),
}

# Each kind's keys, in the order the writer writes them.
KIND_KEYS = {kind: keys for kind, (_, keys, _) in _KINDS.items()}

# The one location a URL may appear, the subject's vcs link, which the profile
# holds exactly.
_VCS_LINK = "metadata.component.externalReferences"


def wheel_file_name_pattern(name: str, version: str) -> re.Pattern[str]:
    """The file names a wheel `name` at `version` may have, matched whole.

    `<distribution>-<version>[-<build tag>]-<python tag>-<abi tag>-<platform
    tag>.whl`: the distribution is `name` with each run of `-`, `_` and `.` as one
    `_`, compared without regard to case; the version is `version` exactly.
    """
    distribution = re.escape(re.sub(r"[-_.]+", "_", name))
    return re.compile(rf"(?i:{distribution})-{re.escape(version)}(?:-{_WHEEL_BUILD_TAG})?"
                      rf"-{_WHEEL_TAG}-{_WHEEL_TAG}-{_WHEEL_TAG}\.whl")


class _RepeatedKey(ValueError):
    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """An object's members, refusing a key stated twice: JSON parsers keep one copy
    or the other, so a repeated key could hide a field from one reader."""
    found: dict[str, Any] = {}
    for key, value in pairs:
        if key in found:
            raise _RepeatedKey(key)
        found[key] = value
    return found


def stated_layout(document: Any) -> Any:
    """The value of `arkhai:bom-layout` among the subject's properties, or None."""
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


class _Reader:
    """The refusals found reading one document under one profile."""

    def __init__(self, profile: Profile):
        self.profile = profile
        self.refusals: list[Refusal] = []

    def refuse(self, code: Code, where: str, message: str) -> None:
        self.refusals.append(Refusal(code.value, where, message))

    def keys(self, value: dict[str, Any], allowed: tuple[str, ...],
             where: str | Callable[[str], str], label: str) -> None:
        """Refuse every key of `value` not in `allowed`, and every one missing.
        `where` is what each refusal names, or gives it from the key; `label` is how
        its message names `value`."""
        def at(key: str) -> str:
            return where(key) if callable(where) else where

        for key in value:
            if key not in allowed:
                self.refuse(Code.UNKNOWN_FIELD, at(key),
                            f"{label} has field {key!r}, which layout 2 does not admit")
        for key in allowed:
            if key not in value:
                self.refuse(Code.MISSING_FIELD, at(key), f"{label} has no {key!r}")

    def string(self, value: Any, pattern: re.Pattern[str], where: str, label: str) -> str | None:
        if isinstance(value, str) and pattern.fullmatch(value):
            return value
        self.refuse(Code.VALUE, where, f"{label} is {json.dumps(value)}, which layout 2 "
                    "does not admit")
        return None

    # The header and the subject

    def header(self, document: dict[str, Any]) -> None:
        self.keys(document, _HEADER_KEYS, lambda key: key, "the document")
        for key, expected in _HEADER_VALUES:
            # Compared with its type, since Python takes `true` and `1.0` to equal 1.
            if key in document and (type(document[key]), document[key]) != (
                    type(expected), expected):
                self.refuse(Code.VALUE, key,
                            f"{key} is {json.dumps(document[key])}, not {json.dumps(expected)}")

    def subject(self, document: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """The subject's properties by name, and whether the document is an
        inventory."""
        metadata = document.get("metadata")
        if not isinstance(metadata, dict):
            if "metadata" in document:
                self.refuse(Code.VALUE, "metadata", "metadata is not an object")
            return {}, False
        self.keys(metadata, _METADATA_KEYS, lambda key: f"metadata.{key}", "metadata")
        if "lifecycles" in metadata and metadata["lifecycles"] != _LIFECYCLES:
            self.refuse(Code.VALUE, "metadata.lifecycles",
                        f"metadata.lifecycles is {json.dumps(metadata['lifecycles'])}, not "
                        f"{json.dumps(_LIFECYCLES)}")
        subject = metadata.get("component")
        if not isinstance(subject, dict):
            if "component" in metadata:
                self.refuse(Code.VALUE, "metadata.component", "the subject is not an object")
            return {}, False
        # A subject with no version is an inventory, which holds no
        # `arkhai:inventory`; with one it is a record, which must.
        is_inventory = "version" not in subject
        self.keys(subject, _INVENTORY_SUBJECT_KEYS if is_inventory else _RECORD_SUBJECT_KEYS,
                  lambda key: f"metadata.component.{key}", "the subject")
        if "type" in subject and subject["type"] != "application":
            self.refuse(Code.VALUE, "metadata.component.type",
                        f"the subject's type is {json.dumps(subject['type'])}, not 'application'")
        for key in ("bom-ref", "name"):
            if key in subject and subject[key] != self.profile.subject:
                self.refuse(Code.PROFILE, f"metadata.component.{key}",
                            f"the subject's {key} is {json.dumps(subject[key])}, not the "
                            f"profile's {self.profile.subject!r}")
        if "version" in subject:
            self.string(subject["version"], SEMVER, "metadata.component.version",
                        "the subject's version")
        vcs = [{"type": "vcs", "url": self.profile.vcs}]
        if "externalReferences" in subject and subject["externalReferences"] != vcs:
            self.refuse(Code.PROFILE, _VCS_LINK,
                        "the subject's externalReferences are not the profile's one vcs link "
                        f"{self.profile.vcs}")
        names = _INVENTORY_PROPERTIES if is_inventory else _RECORD_PROPERTIES
        properties = self.properties(subject.get("properties"), names,
                                     "metadata.component.properties", "the subject",
                                     where_named=True) if "properties" in subject else {}
        return properties, is_inventory

    def properties(self, value: Any, names: tuple[str, ...], location: str, label: str,
                   where_named: bool) -> dict[str, Any]:
        """The named properties' values, refusing any other or a repeated one. A
        refusal names the property itself where `where_named`, else `location`."""
        def at(name: str) -> str:
            return name if where_named else location

        if not isinstance(value, list):
            self.refuse(Code.VALUE, location, f"{label}'s properties are not a list")
            return {}
        found: dict[str, Any] = {}
        for item in value:
            if not isinstance(item, dict) or set(item) != {"name", "value"} or not isinstance(
                    item["name"], str):
                self.refuse(Code.VALUE, location, f"{label}'s properties hold "
                            f"{json.dumps(item)}, not a name and a value")
            elif item["name"] not in names:
                self.refuse(Code.UNKNOWN_FIELD, at(item["name"]),
                            f"{label} has property {item['name']!r}, which layout 2 does "
                            "not admit")
            elif item["name"] in found:
                self.refuse(Code.REPEATED_PROPERTY, at(item["name"]),
                            f"{label} has property {item['name']!r} twice")
            else:
                found[item["name"]] = item["value"]
        for name in names:
            if name not in found:
                self.refuse(Code.MISSING_FIELD, at(name), f"{label} has no property {name!r}")
        return found

    # The components

    def component(self, value: Any, index: int, names: Names | None,
                  seen: set[str]) -> Component | None:
        at = f"components[{index}]"
        if not isinstance(value, dict):
            self.refuse(Code.VALUE, at, f"{at} is not an object")
            return None
        bom_ref = value.get("bom-ref")
        kind, slash, name = bom_ref.partition("/") if isinstance(bom_ref, str) else ("", "", "")
        if kind not in _KINDS or not slash or not _NAME.fullmatch(name):
            self.refuse(Code.KIND, at, f"{at} has bom-ref {json.dumps(bom_ref)}, not "
                        f"<kind>/<name> with a kind layout 2 admits: {', '.join(KINDS)}")
            return None
        assert isinstance(bom_ref, str)
        if bom_ref in seen:
            self.refuse(Code.DUPLICATE_COMPONENT, bom_ref,
                        f"{bom_ref} is named twice; a bom-ref names one component")
            return None
        seen.add(bom_ref)
        component_type, keys, algorithm = _KINDS[kind]
        self.keys(value, keys, bom_ref, bom_ref)
        if "type" in value and value["type"] != component_type:
            self.refuse(Code.VALUE, bom_ref, f"{bom_ref}'s type is {json.dumps(value['type'])}, "
                        f"not {component_type!r}")
        if "name" in value and value["name"] != name:
            self.refuse(Code.VALUE, bom_ref,
                        f"{bom_ref}'s name is {json.dumps(value['name'])}, not {name!r}")
        version = None
        if "version" in keys and "version" in value:
            version = self.string(value["version"], _VERSION, bom_ref, f"{bom_ref}'s version")
        identity = None
        if "hashes" in keys and "hashes" in value:
            identity = self.hash(value["hashes"], algorithm, bom_ref)
        tag = file_name = None
        if kind in ("image", "dev-image") and "purl" in value:
            tag = self.image_purl(value["purl"], name, identity, names, bom_ref)
        if kind == "wheel" and "purl" in value:
            file_name = self.wheel_purl(value["purl"], name, version, bom_ref)
        if kind == "chart" and version is not None and names is not None:
            self.chart_version(version, names, bom_ref)
        if kind == "binary" and "properties" in value:
            platform = self.properties(value["properties"], ("arkhai:platform",), bom_ref,
                                       bom_ref, where_named=False).get("arkhai:platform")
            if platform is not None and platform not in self.profile.platforms:
                self.refuse(Code.PROFILE, bom_ref,
                            f"{bom_ref}'s arkhai:platform is {json.dumps(platform)}, not one "
                            f"of the profile's {', '.join(self.profile.platforms)}")
        if kind == "npm" and "group" in value and value["group"] != self.profile.npm_group:
            self.refuse(Code.PROFILE, bom_ref, f"{bom_ref}'s group is "
                        f"{json.dumps(value['group'])}, not the profile's "
                        f"{self.profile.npm_group!r}")
        if identity is None:
            return None
        return Component(bom_ref=bom_ref, kind=kind, name=name, version=version,
                         identity=identity, tag=tag, file_name=file_name)

    def hash(self, value: Any, algorithm: str, bom_ref: str) -> str | None:
        if not (isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict)
                and set(value[0]) == {"alg", "content"}):
            self.refuse(Code.VALUE, bom_ref, f"{bom_ref}'s hashes are not one {algorithm} hash")
            return None
        if value[0]["alg"] != algorithm:
            self.refuse(Code.VALUE, bom_ref, f"{bom_ref}'s hash is "
                        f"{json.dumps(value[0]['alg'])}, not {algorithm!r}")
            return None
        return self.string(value[0]["content"], _HEX[algorithm], bom_ref, f"{bom_ref}'s hash")

    def purl_string(self, purl: Any, bom_ref: str) -> str | None:
        if not isinstance(purl, str):
            self.refuse(Code.PURL, bom_ref, f"{bom_ref}'s purl is not a string")
            return None
        if "repository_url=" in purl:
            self.refuse(Code.REPOSITORY_URL, bom_ref,
                        f"{bom_ref}'s purl carries a repository_url, which names a registry")
            return None
        return purl

    def image_purl(self, value: Any, name: str, identity: str | None, names: Names | None,
                   bom_ref: str) -> str | None:
        purl = self.purl_string(value, bom_ref)
        if purl is None:
            return None
        match = _OCI_PURL.fullmatch(purl)
        if match is None:
            self.refuse(Code.PURL, bom_ref, f"{bom_ref}'s purl is {json.dumps(purl)}, not "
                        "pkg:oci/<namespace>@sha256%3A<its digest>?tag=<its tag>")
            return None
        if match["namespace"] != self.profile.oci_namespace:
            self.refuse(Code.PROFILE, bom_ref, f"{bom_ref}'s purl names namespace "
                        f"{match['namespace']!r}, not the profile's "
                        f"{self.profile.oci_namespace!r}")
        if identity is not None and match["digest"] != identity:
            self.refuse(Code.PURL, bom_ref, f"{bom_ref}'s purl names digest {match['digest']}, "
                        "not its hash")
        tag = match["tag"]
        if names is not None:
            if tag.endswith("-dirty") != names.uncommitted:
                state = "an uncommitted" if names.uncommitted else "a committed"
                self.refuse(Code.DIRTY_NAME, bom_ref, f"{bom_ref}'s tag is {tag!r} in {state} "
                            f"build's document, not {names.image_tag(name)!r}")
            elif tag != names.image_tag(name):
                self.refuse(Code.PURL, bom_ref, f"{bom_ref}'s tag is {tag!r}, not "
                            f"{names.image_tag(name)!r}")
        return tag

    def wheel_purl(self, value: Any, name: str, version: str | None,
                   bom_ref: str) -> str | None:
        purl = self.purl_string(value, bom_ref)
        if purl is None:
            return None
        match = _PYPI_PURL.fullmatch(purl)
        if match is None or match["name"] != name or (
                version is not None and match["version"] != version):
            self.refuse(Code.PURL, bom_ref, f"{bom_ref}'s purl is {json.dumps(purl)}, not "
                        f"pkg:pypi/{name}@{version}?file_name=<its wheel file>")
            return None
        file_name = match["file_name"]
        if version is not None and not wheel_file_name_pattern(name, version).fullmatch(
                file_name):
            self.refuse(Code.FILE_NAME, bom_ref, f"{bom_ref}'s file name is {file_name!r}, not "
                        f"a wheel file of {name} {version}")
            return None
        return file_name

    def chart_version(self, version: str, names: Names, bom_ref: str) -> None:
        if names.uncommitted:
            if not re.fullmatch(_DIRTY_CHART.format(rev9=names.rev9), version):
                self.refuse(Code.DIRTY_NAME, bom_ref, f"{bom_ref}'s version is {version!r}; an "
                            f"uncommitted build's chart is versioned <x.y.z>-dirty.g{names.rev9}")
        elif "-dirty" in version:
            self.refuse(Code.DIRTY_NAME, bom_ref, f"{bom_ref}'s version is {version!r}, which "
                        "carries -dirty in a committed build's document")

    # URLs anywhere

    def urls(self, value: Any, path: str, names: str | None = None) -> None:
        """Refuse every string holding a URL, but the vcs link the profile holds.
        A refusal names the component the string is in, by `names`, or else the
        string's path."""
        if path == _VCS_LINK:
            return
        if isinstance(value, dict):
            for key, item in value.items():
                self.urls(item, f"{path}.{key}" if path else key, names)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                inside = names
                if path == "components" and names is None:
                    bom_ref = item.get("bom-ref") if isinstance(item, dict) else None
                    inside = bom_ref if isinstance(bom_ref, str) else f"components[{index}]"
                self.urls(item, f"{path}[{index}]", inside)
        elif isinstance(value, str) and _URL.search(value):
            self.refuse(Code.URL, names or path, f"{path} holds a URL; the only URL layout 2 "
                        "admits is the subject's vcs link")


def parse(data: bytes, profile: Profile, source: str = "the document") -> Bom:
    """The layout-2 document in `data`, read under `profile`, or `BomRefused`
    naming every refusal. `source` names the document in the refusal's text."""
    reader = _Reader(profile)
    try:
        document = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_keys)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BomRefused(source, [Refusal(Code.NOT_JSON.value, "document",
                                          f"not UTF-8 JSON: {error}")]) from error
    except _RepeatedKey as error:
        raise BomRefused(source, [Refusal(Code.REPEATED_KEY.value, error.key,
                                          f"an object states {error.key!r} twice; a reader "
                                          "taking either copy would read another "
                                          "document")]) from error
    if not isinstance(document, dict):
        raise BomRefused(source, [Refusal(Code.VALUE.value, "document",
                                          "the document is not an object")])
    stated = stated_layout(document)
    if stated != LAYOUT:
        raise BomRefused(source, [Refusal(Code.LAYOUT.value, "arkhai:bom-layout",
                                          f"arkhai:bom-layout is {json.dumps(stated)}; this "
                                          f"reader reads layout {LAYOUT}")])

    reader.header(document)
    properties, is_inventory = reader.subject(document)
    revision: str | None = None
    uncommitted: bool | None = None
    inventory: str | None = None
    if "arkhai:source-revision" in properties:
        revision = reader.string(properties["arkhai:source-revision"], REVISION,
                                 "arkhai:source-revision", "arkhai:source-revision")
    if "arkhai:uncommitted" in properties:
        stated_uncommitted = reader.string(properties["arkhai:uncommitted"], _UNCOMMITTED,
                                           "arkhai:uncommitted", "arkhai:uncommitted")
        uncommitted = None if stated_uncommitted is None else stated_uncommitted == "true"
    if "arkhai:inventory" in properties:
        inventory = reader.string(properties["arkhai:inventory"], _INVENTORY,
                                  "arkhai:inventory", "arkhai:inventory")
    # The names a component must carry follow from the subject; where it states
    # neither a revision nor an uncommitted flag the layout admits, they are not
    # judged, rather than refused once per component for the subject's fault.
    names = (Names(revision, uncommitted)
             if revision is not None and uncommitted is not None else None)

    components: list[Component] = []
    raw = document.get("components")
    if isinstance(raw, list):
        seen: set[str] = set()
        for index, value in enumerate(raw):
            component = reader.component(value, index, names, seen)
            if component is not None:
                components.append(component)
    elif "components" in document:
        reader.refuse(Code.VALUE, "components", "components is not a list")
    reader.urls(document, "")

    if reader.refusals:
        raise BomRefused(source, reader.refusals)
    assert revision is not None and uncommitted is not None
    version = None if is_inventory else document["metadata"]["component"]["version"]
    return Bom(layout=LAYOUT, version=version, source_revision=revision,
               uncommitted=uncommitted, inventory=inventory,
               digest=hashlib.sha256(data).hexdigest(), components=tuple(components))
