"""Write a build's layout-2 inventory, and derive a release's record from one.

Both write one form: keys in the order of the layout's normative inventory,
components sorted by bom-ref, two-space indentation and a final newline, so one
build gives one byte string, and so one document digest. Layout 2 promises a
document's fields and values, not its bytes: a record derived by hand in another
form is as valid, though its digest differs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Union

from build_inventory.names import Names
from build_inventory.profile import Profile
from build_inventory.reader import KIND_KEYS, LAYOUT, BomRefused, Refusal, parse

NOT_AN_INVENTORY = "not-an-inventory"
"""The transform's refusal of a document whose subject has a version."""


@dataclass(frozen=True)
class Wheel:
    """A wheel by its distribution, version, file name and SHA-256 hex."""

    name: str
    version: str
    file_name: str
    sha256: str


@dataclass(frozen=True)
class Image:
    """An image by its name and manifest digest hex; a development image, which a
    release's record drops, where `development`."""

    name: str
    digest: str
    development: bool = False


@dataclass(frozen=True)
class Chart:
    """A chart by its name, the version its `Chart.yaml` states, and its package's
    SHA-256 hex. The writer gives an uncommitted build's chart its dirty version."""

    name: str
    version: str
    sha256: str


@dataclass(frozen=True)
class Binary:
    """A binary by its name, SHA-256 hex and platform, one of the profile's."""

    name: str
    sha256: str
    platform: str


@dataclass(frozen=True)
class File:
    """A plain file by its name and SHA-256 hex."""

    name: str
    sha256: str


@dataclass(frozen=True)
class Npm:
    """An npm package of the profile's group by its name, version and tarball's
    SHA-512 hex."""

    name: str
    version: str
    sha512: str


Artifact = Union[Wheel, Image, Chart, Binary, File, Npm]


def _hashes(algorithm: str, content: str) -> list[dict[str, str]]:
    return [{"alg": algorithm, "content": content}]


def _component(profile: Profile, names: Names, artifact: Artifact) -> dict[str, Any]:
    """One component, its keys in the normative inventory's order."""
    if isinstance(artifact, Image):
        kind = "dev-image" if artifact.development else "image"
        tag = names.image_tag(artifact.name)
        return {"type": "container", "bom-ref": f"{kind}/{artifact.name}",
                "name": artifact.name, "hashes": _hashes("SHA-256", artifact.digest),
                "purl": f"pkg:oci/{profile.oci_namespace}@sha256%3A{artifact.digest}?tag={tag}"}
    if isinstance(artifact, Chart):
        return {"type": "application", "bom-ref": f"chart/{artifact.name}",
                "name": artifact.name, "version": names.chart_version(artifact.version),
                "hashes": _hashes("SHA-256", artifact.sha256)}
    if isinstance(artifact, Wheel):
        return {"type": "library", "bom-ref": f"wheel/{artifact.name}", "name": artifact.name,
                "version": artifact.version, "hashes": _hashes("SHA-256", artifact.sha256),
                "purl": f"pkg:pypi/{artifact.name}@{artifact.version}"
                        f"?file_name={artifact.file_name}"}
    if isinstance(artifact, Binary):
        return {"type": "application", "bom-ref": f"binary/{artifact.name}",
                "name": artifact.name, "hashes": _hashes("SHA-256", artifact.sha256),
                "properties": [{"name": "arkhai:platform", "value": artifact.platform}]}
    if isinstance(artifact, File):
        return {"type": "file", "bom-ref": f"file/{artifact.name}", "name": artifact.name,
                "hashes": _hashes("SHA-256", artifact.sha256)}
    return {"type": "library", "bom-ref": f"npm/{artifact.name}", "group": profile.npm_group,
            "name": artifact.name, "version": artifact.version,
            "hashes": _hashes("SHA-512", artifact.sha512)}


def _in_order(component: dict[str, Any]) -> dict[str, Any]:
    """A component the reader admitted, its keys, and its hashes' and properties',
    in the writer's order."""
    kind = str(component["bom-ref"]).partition("/")[0]
    ordered = {key: component[key] for key in KIND_KEYS[kind]}
    ordered["hashes"] = [{"alg": entry["alg"], "content": entry["content"]}
                         for entry in component["hashes"]]
    if "properties" in ordered:
        ordered["properties"] = [{"name": item["name"], "value": item["value"]}
                                 for item in component["properties"]]
    return ordered


def serialize(document: dict[str, Any]) -> bytes:
    """The writer's form of a document whose keys are already in order."""
    return (json.dumps(document, indent=2) + "\n").encode("utf-8")


def write_inventory(profile: Profile, *, source_revision: str, uncommitted: bool,
                    components: list[Artifact]) -> bytes:
    """The layout-2 inventory of one build of `components`, in the writer's form.

    Every image's tag, and an uncommitted build's chart version, follow `Names`.
    What it writes is read back under `profile` before it is returned, so it
    refuses, as `BomRefused`, an artifact the layout does not admit, such as a
    malformed digest, rather than write it.
    """
    names = Names(source_revision, uncommitted)
    entries = sorted((_component(profile, names, artifact) for artifact in components),
                     key=lambda entry: str(entry["bom-ref"]))
    document = {
        "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "metadata": {
            "lifecycles": [{"phase": "post-build"}],
            "component": {
                "type": "application", "bom-ref": profile.subject, "name": profile.subject,
                "externalReferences": [{"type": "vcs", "url": profile.vcs}],
                "properties": [
                    {"name": "arkhai:bom-layout", "value": LAYOUT},
                    {"name": "arkhai:source-revision", "value": source_revision},
                    {"name": "arkhai:uncommitted", "value": "true" if uncommitted else "false"},
                ],
            },
        },
        "components": entries,
    }
    data = serialize(document)
    parse(data, profile, source="the inventory written")
    return data


def record_from_inventory(data: bytes, profile: Profile, *, semver: str) -> bytes:
    """The release record derived from the inventory `data` by layout 2's record
    transform, in the writer's form.

    The inventory's `dev-image` components are dropped, the subject's version is
    set to `semver`, and `arkhai:inventory` = `sha256:<hex>`, the SHA-256 of `data`
    as given, is appended to the subject's properties; no other field or value
    changes. Whatever form the inventory was written in, the record is written in
    the writer's. A document that is no inventory is refused with `not-an-inventory`,
    and a `semver` the layout does not admit as the reader refuses it.
    """
    inventory = parse(data, profile, source="the inventory")
    if not inventory.is_inventory:
        raise BomRefused("the inventory", [Refusal(
            NOT_AN_INVENTORY, "metadata.component.version",
            f"the document is a record of release {inventory.version}, not an inventory")])
    source = json.loads(data.decode("utf-8"))
    subject = source["metadata"]["component"]
    document = {
        "bomFormat": source["bomFormat"], "specVersion": source["specVersion"],
        "version": source["version"],
        "metadata": {
            "lifecycles": source["metadata"]["lifecycles"],
            "component": {
                **{key: subject[key] for key in ("type", "bom-ref", "name")},
                "version": semver,
                "externalReferences": [{"type": link["type"], "url": link["url"]}
                                       for link in subject["externalReferences"]],
                "properties": [*({"name": item["name"], "value": item["value"]}
                                 for item in subject["properties"]),
                               {"name": "arkhai:inventory",
                                "value": f"sha256:{inventory.digest}"}],
            },
        },
        "components": sorted((_in_order(component) for component in source["components"]
                              if not component["bom-ref"].startswith("dev-image/")),
                             key=lambda entry: str(entry["bom-ref"])),
    }
    record = serialize(document)
    parse(record, profile, source="the record derived")
    return record
