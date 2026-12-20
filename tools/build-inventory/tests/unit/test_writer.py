"""The writer, the record transform and `Names`."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest

from build_inventory import (
    NOT_AN_INVENTORY,
    BomRefused,
    Chart,
    Image,
    Names,
    parse,
    record_from_inventory,
    write_inventory,
)
from tests.fixtures.documents import (
    PROFILE,
    REVISION,
    component,
    digest,
    dumps,
    every_kind,
    inventory,
    loads,
)

# The normative inventory of the layout, its placeholders filled: its fields and
# values, as the writer must give them for the same components.
NORMATIVE: dict[str, Any] = {
    "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
    "metadata": {"lifecycles": [{"phase": "post-build"}],
                 "component": {"type": "application", "bom-ref": "marketplace",
                               "name": "marketplace",
                               "externalReferences": [{
                                   "type": "vcs",
                                   "url": "https://github.com/arkhai-io/simple-compute-market"}],
                               "properties": [
                                   {"name": "arkhai:bom-layout", "value": "2"},
                                   {"name": "arkhai:source-revision", "value": REVISION},
                                   {"name": "arkhai:uncommitted", "value": "false"}]}},
    "components": [
        {"type": "container", "bom-ref": "image/registry", "name": "registry",
         "hashes": [{"alg": "SHA-256", "content": digest("a")}],
         "purl": f"pkg:oci/arkhai@sha256%3A{digest('a')}?tag=registry-97f39de5e"},
        {"type": "container", "bom-ref": "dev-image/dev-env", "name": "dev-env",
         "hashes": [{"alg": "SHA-256", "content": digest("b")}],
         "purl": f"pkg:oci/arkhai@sha256%3A{digest('b')}?tag=dev-env-97f39de5e"},
        {"type": "application", "bom-ref": "chart/arkhai-node-operator",
         "name": "arkhai-node-operator", "version": "0.9.0",
         "hashes": [{"alg": "SHA-256", "content": digest("c")}]},
        {"type": "library", "bom-ref": "wheel/arkhai-kit-identity", "name": "arkhai-kit-identity",
         "version": "0.8.0", "hashes": [{"alg": "SHA-256", "content": digest("d")}],
         "purl": "pkg:pypi/arkhai-kit-identity@0.8.0"
                 "?file_name=arkhai_kit_identity-0.8.0-py3-none-any.whl"},
        {"type": "application", "bom-ref": "binary/market", "name": "market",
         "hashes": [{"alg": "SHA-256", "content": digest("e")}],
         "properties": [{"name": "arkhai:platform", "value": "linux/amd64"}]},
    ],
}


def _keys(value: Any) -> Any:
    """Every object's keys, in order, throughout a document."""
    if isinstance(value, dict):
        return [(key, _keys(item)) for key, item in value.items()]
    if isinstance(value, list):
        return [_keys(item) for item in value]
    return None


# The writer


def test_the_writer_writes_the_normative_inventory_for_its_components() -> None:
    data = inventory(components=every_kind()[:5])

    written = json.loads(data)

    expected = dict(NORMATIVE, components=sorted(NORMATIVE["components"],
                                                 key=lambda item: item["bom-ref"]))
    assert written == expected
    # Keys in the normative inventory's order, throughout.
    assert _keys(written) == _keys(expected)


def test_the_writer_writes_its_one_form() -> None:
    data = inventory()

    assert data == (json.dumps(json.loads(data), indent=2) + "\n").encode("utf-8")
    assert data.endswith(b"}\n") and not data.endswith(b"\n\n")
    assert [item["bom-ref"] for item in json.loads(data)["components"]] == sorted(
        item["bom-ref"] for item in json.loads(data)["components"])


def test_the_writer_writes_a_file_and_an_npm_package_in_the_tables_order() -> None:
    document = loads(inventory())

    assert list(component(document, "file/notes.txt")) == ["type", "bom-ref", "name", "hashes"]
    assert list(component(document, "npm/credits-middleware")) == [
        "type", "bom-ref", "group", "name", "version", "hashes"]
    assert component(document, "npm/credits-middleware")["group"] == "@arkhai"


def test_one_build_written_twice_gives_the_same_bytes() -> None:
    components = every_kind()

    once = inventory(components=components)
    again = inventory(components=list(reversed(components)))

    assert once == again


@pytest.mark.parametrize("uncommitted", [False, True])
def test_what_the_writer_writes_parses(uncommitted: bool) -> None:
    data = inventory(uncommitted=uncommitted)

    bom = parse(data, PROFILE)

    assert (bom.is_inventory, bom.uncommitted, len(bom.components)) == (True, uncommitted, 7)


def test_an_uncommitted_build_is_written_with_its_dirty_names() -> None:
    document = loads(inventory(uncommitted=True))

    assert component(document, "image/registry")["purl"].endswith("?tag=registry-97f39de5e-dirty")
    assert component(document, "dev-image/dev-env")["purl"].endswith(
        "?tag=dev-env-97f39de5e-dirty")
    assert component(document, "chart/arkhai-node-operator")["version"] == (
        "0.9.0-dirty.g97f39de5e")
    assert document["metadata"]["component"]["properties"][2] == {
        "name": "arkhai:uncommitted", "value": "true"}


def test_an_artifact_the_layout_does_not_admit_is_refused_not_written() -> None:
    with pytest.raises(BomRefused) as refused:
        inventory(components=[Image("registry", "sha256:" + digest("a")),
                              Chart("arkhai-node-operator", "next", digest("c"))])

    assert sorted((r.code, r.where) for r in refused.value.refusals) == [
        ("purl", "image/registry"), ("value", "chart/arkhai-node-operator"),
        ("value", "image/registry")]


def test_a_source_revision_that_is_no_full_commit_is_refused() -> None:
    with pytest.raises(ValueError, match="is not a full commit"):
        write_inventory(PROFILE, source_revision=REVISION[:9], uncommitted=False, components=[])


# The record transform


def test_a_record_is_derived_from_an_inventory() -> None:
    source = inventory()

    record = record_from_inventory(source, PROFILE, semver="0.6.0")

    bom = parse(record, PROFILE)
    assert (bom.version, bom.is_inventory) == ("0.6.0", False)
    assert bom.inventory == f"sha256:{hashlib.sha256(source).hexdigest()}"
    assert "dev-image/dev-env" not in bom.by_ref()
    # Nothing else changes: the record less its version and inventory digest is
    # the inventory less its development images, key for key.
    derived, original = json.loads(record), json.loads(source)
    subject = derived["metadata"]["component"]
    assert list(subject) == ["type", "bom-ref", "name", "version", "externalReferences",
                             "properties"]
    del subject["version"]
    assert subject["properties"].pop() == {"name": "arkhai:inventory",
                                           "value": f"sha256:{bom.inventory[7:]}"}
    original["components"] = [item for item in original["components"]
                              if item["bom-ref"] != "dev-image/dev-env"]
    assert _keys(derived) == _keys(original) and derived == original
    assert record == (json.dumps(json.loads(record), indent=2) + "\n").encode("utf-8")


def test_another_producers_inventory_gives_a_record_in_the_writers_form() -> None:
    written = inventory()
    document = loads(written)
    # Another producer's form: every object's keys and the components reversed,
    # with no whitespace.
    def reversed_keys(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: reversed_keys(value[key]) for key in reversed(list(value))}
        if isinstance(value, list):
            return [reversed_keys(item) for item in value]
        return value
    document = reversed_keys(document)
    document["components"].reverse()
    compact = json.dumps(document, separators=(",", ":")).encode("utf-8")

    record = record_from_inventory(compact, PROFILE, semver="0.6.0")

    # The same record as from the writer's own inventory, but for the digest of
    # the bytes it was derived from.
    expected = record_from_inventory(written, PROFILE, semver="0.6.0").replace(
        hashlib.sha256(written).hexdigest().encode(), hashlib.sha256(compact).hexdigest().encode())
    assert record == expected


def test_a_record_offered_to_the_transform_is_refused() -> None:
    record = record_from_inventory(inventory(), PROFILE, semver="0.6.0")

    with pytest.raises(BomRefused) as refused:
        record_from_inventory(record, PROFILE, semver="0.7.0")

    assert [(r.code, r.where) for r in refused.value.refusals] == [
        (NOT_AN_INVENTORY, "metadata.component.version")]
    assert "not an inventory" in str(refused.value)


def test_a_semver_the_layout_does_not_admit_is_refused() -> None:
    with pytest.raises(BomRefused) as refused:
        record_from_inventory(inventory(), PROFILE, semver="v0.6.0")

    assert [(r.code, r.where) for r in refused.value.refusals] == [
        ("value", "metadata.component.version")]


def test_an_inventory_the_reader_refuses_is_refused_by_the_transform() -> None:
    document = loads(inventory())
    document["serialNumber"] = "anything"

    with pytest.raises(BomRefused) as refused:
        record_from_inventory(dumps(document), PROFILE, semver="0.6.0")

    assert [(r.code, r.where) for r in refused.value.refusals] == [
        ("unknown-field", "serialNumber")]


# Names


def test_a_committed_builds_names() -> None:
    names = Names(REVISION, uncommitted=False)

    assert (names.revision, names.image_tag("registry"), names.chart_version("0.9.0")) == (
        "97f39de5e", "registry-97f39de5e", "0.9.0")


def test_an_uncommitted_builds_names() -> None:
    names = Names(REVISION, uncommitted=True)

    assert (names.revision, names.image_tag("registry"), names.chart_version("0.9.0")) == (
        "97f39de5e-dirty", "registry-97f39de5e-dirty", "0.9.0-dirty.g97f39de5e")


def test_a_revision_of_digits_keeps_its_chart_version_a_valid_pre_release() -> None:
    names = Names("0123456789" * 4, uncommitted=True)

    # Without the `g`, `012345678` would be a numeric pre-release identifier with a
    # leading zero, which semver refuses.
    assert names.chart_version("0.9.0") == "0.9.0-dirty.g012345678"
    assert names.revision == "012345678-dirty"


@pytest.mark.parametrize("revision", [REVISION[:9], REVISION.upper(), REVISION + "\n", ""])
def test_names_refuse_a_revision_that_is_no_full_commit(revision: str) -> None:
    with pytest.raises(ValueError, match="is not a full commit"):
        Names(revision, uncommitted=False)
