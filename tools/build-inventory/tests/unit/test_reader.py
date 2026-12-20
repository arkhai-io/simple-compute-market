"""The layout-2 reader under a profile: what it returns, and each refusal by its
code and the component or field it names.

The documents are written by the writer, then changed in one place; every case
the layout's vectors hold is run by `test_vectors.py`.
"""

from __future__ import annotations

import hashlib
from typing import Any

import pytest

from build_inventory import (
    Binary,
    Bom,
    BomRefused,
    Image,
    Profile,
    Wheel,
    parse,
    record_from_inventory,
    wheel_file_name_pattern,
    write_inventory,
)
from tests.fixtures.documents import (
    PROFILE,
    REVISION,
    component,
    digest,
    dumps,
    inventory,
    loads,
    subject_property,
)


def refusals(data: bytes, profile: Profile = PROFILE) -> list[tuple[str, str]]:
    with pytest.raises(BomRefused) as refused:
        parse(data, profile, source="the document")
    return sorted((refusal.code, refusal.where) for refusal in refused.value.refusals)


def refused(document: dict[str, Any]) -> list[tuple[str, str]]:
    return refusals(dumps(document))


# What it returns


def test_an_inventory_is_read_with_every_component() -> None:
    data = inventory()

    bom = parse(data, PROFILE)

    assert (bom.layout, bom.version, bom.is_inventory, bom.uncommitted, bom.inventory) == (
        "2", None, True, False, None)
    assert bom.source_revision == REVISION
    assert bom.digest == hashlib.sha256(data).hexdigest()
    assert bom.revision_name == "97f39de5e"
    assert [c.bom_ref for c in bom.components] == [
        "binary/market", "chart/arkhai-node-operator", "dev-image/dev-env", "file/notes.txt",
        "image/registry", "npm/credits-middleware", "wheel/arkhai-kit-identity"]
    chart = bom.by_ref()["chart/arkhai-node-operator"][0]
    assert (chart.kind, chart.name, chart.version, chart.identity) == (
        "chart", "arkhai-node-operator", "0.9.0", digest("c"))
    assert bom.by_ref()["npm/credits-middleware"][0].identity == digest("6", 128)


def test_a_record_is_read_with_its_version_and_inventory_digest() -> None:
    source = inventory()

    bom = parse(record_from_inventory(source, PROFILE, semver="0.6.0"), PROFILE)

    assert (bom.version, bom.is_inventory) == ("0.6.0", False)
    assert bom.inventory == f"sha256:{hashlib.sha256(source).hexdigest()}"


def test_an_uncommitted_build_is_read_with_its_dirty_names() -> None:
    bom = parse(inventory(uncommitted=True), PROFILE)

    assert bom.uncommitted is True
    assert bom.revision_name == "97f39de5e-dirty"
    by_ref = bom.by_ref()
    assert by_ref["image/registry"][0].tag == "registry-97f39de5e-dirty"
    assert by_ref["chart/arkhai-node-operator"][0].version == "0.9.0-dirty.g97f39de5e"


def test_a_deployer_locates_a_wheel() -> None:
    bom = parse(inventory(), PROFILE)

    wheel = bom.by_ref()["wheel/arkhai-kit-identity"][0]
    assert (wheel.name, wheel.version, wheel.file_name, wheel.identity) == (
        "arkhai-kit-identity", "0.8.0", "arkhai_kit_identity-0.8.0-py3-none-any.whl",
        digest("d"))
    assert {c.bom_ref for c in bom.components if c.file_name is not None} == {
        "wheel/arkhai-kit-identity"}
    assert {c.bom_ref: c.tag for c in bom.components if c.tag is not None} == {
        "image/registry": "registry-97f39de5e", "dev-image/dev-env": "dev-env-97f39de5e"}


# The dirty-name rule


def test_a_committed_document_naming_a_dirty_image_tag_is_refused() -> None:
    document = loads(inventory())
    component(document, "image/registry")["purl"] += "-dirty"

    assert refused(document) == [("dirty-name", "image/registry")]


@pytest.mark.parametrize("version", ["0.9.0-dirty", "0.9.0-dirty.g97f39de5e",
                                     "0.9.0-dirty.gfffffffff"])
def test_a_committed_document_naming_a_dirty_chart_version_is_refused(version: str) -> None:
    document = loads(inventory())
    component(document, "chart/arkhai-node-operator")["version"] = version

    assert refused(document) == [("dirty-name", "chart/arkhai-node-operator")]


def test_an_uncommitted_document_naming_clean_names_is_refused() -> None:
    document = loads(inventory(uncommitted=True))
    image = component(document, "image/registry")
    image["purl"] = image["purl"].removesuffix("-dirty")
    component(document, "chart/arkhai-node-operator")["version"] = "0.9.0-dirty.g012345678"

    assert refused(document) == [("dirty-name", "chart/arkhai-node-operator"),
                                 ("dirty-name", "image/registry")]


# A wheel's file name


def test_a_wheels_file_name_naming_another_version_is_refused() -> None:
    document = loads(inventory())
    wheel = component(document, "wheel/arkhai-kit-identity")
    wheel["purl"] = wheel["purl"].replace("identity-0.8.0-", "identity-0.7.0-")

    assert refused(document) == [("file-name", "wheel/arkhai-kit-identity")]


@pytest.mark.parametrize("file_name", [
    "arkhai_kit_identity-0.8.0-py3-none-any.whl",
    "Arkhai_Kit_Identity-0.8.0-py3-none-any.whl",
    "ARKHAI_KIT_IDENTITY-0.8.0-py3-none-any.whl",
    "arkhai_kit_identity-0.8.0-1-py3-none-any.whl",
    "arkhai_kit_identity-0.8.0-12b_2.x-py3-none-any.whl",
    "arkhai_kit_identity-0.8.0-py2.py3-none-any.whl",
    "arkhai_kit_identity-0.8.0-cp310-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
])
def test_a_wheel_file_name_in_the_binary_distribution_formats_grammar_is_admitted(
        file_name: str) -> None:
    assert wheel_file_name_pattern("arkhai-kit-identity", "0.8.0").fullmatch(file_name)


@pytest.mark.parametrize("file_name", [
    "arkhai_kit_identity-0.7.0-py3-none-any.whl",
    "arkhai_kit_identity-0.8.0-py3-any.whl",
    "arkhai_kit_identity-0.8.0-any.whl",
    "arkhai_kit_identity-0.8.0-1-2-py3-none-any.whl",
    "arkhai_kit_identity-0.8.0-py3--any.whl",
    "arkhai_kit_identity-0.8.0--py3-none-any.whl",
    "arkhai_kit_identity-0.8.0-py3.-none-any.whl",
    "arkhai_kit_identity-0.8.0-.py3-none-any.whl",
    "arkhai_kit_identity-0.8.0-a1-py3-none-any.whl",
    "arkhai-kit-identity-0.8.0-py3-none-any.whl",
    "arkhai.kit.identity-0.8.0-py3-none-any.whl",
    "arkhai__kit_identity-0.8.0-py3-none-any.whl",
    "arkhai_kit_identity-0.8.0-py3-none-any.WHL",
    "arkhai_kit_identity-0.8.0.tar.gz",
    "arkhai_kit_identity-0.8.0-py3-none-any.whl\n",
])
def test_a_wheel_file_name_outside_the_grammar_is_refused(file_name: str) -> None:
    assert not wheel_file_name_pattern("arkhai-kit-identity", "0.8.0").fullmatch(file_name)


def test_a_distribution_spelled_with_dots_and_underscores_has_one_file_name() -> None:
    pattern = wheel_file_name_pattern("Arkhai.Kit__Site", "1.2.0")

    assert pattern.fullmatch("arkhai_kit_site-1.2.0-py3-none-any.whl")
    assert not pattern.fullmatch("arkhai_kit__site-1.2.0-py3-none-any.whl")


# A field matched whole


def test_a_records_inventory_digest_ending_in_a_newline_is_refused() -> None:
    record = loads(record_from_inventory(inventory(), PROFILE, semver="0.6.0"))
    subject_property(record, "arkhai:inventory")["value"] += "\n"

    assert refused(record) == [("value", "arkhai:inventory")]


def test_a_hash_ending_in_a_newline_is_refused() -> None:
    document = loads(inventory())
    component(document, "image/registry")["hashes"][0]["content"] += "\n"

    assert refused(document) == [("value", "image/registry")]


@pytest.mark.parametrize("bom_ref", ["image/registry", "wheel/arkhai-kit-identity"])
def test_a_purl_ending_in_a_newline_is_refused(bom_ref: str) -> None:
    document = loads(inventory())
    component(document, bom_ref)["purl"] += "\n"

    assert refused(document) == [("purl", bom_ref)]


@pytest.mark.parametrize("name, value", [
    ("arkhai:source-revision", REVISION + "\n"),
    ("arkhai:uncommitted", "false\n"),
])
def test_a_subject_property_ending_in_a_newline_is_refused(name: str, value: str) -> None:
    document = loads(inventory())
    subject_property(document, name)["value"] = value

    assert refused(document) == [("value", name)]


# Several problems at once


def test_a_document_with_several_problems_is_refused_once_listing_each() -> None:
    document = loads(inventory())
    component(document, "image/registry")["purl"] += (
        "&repository_url=registry.example.invalid/project/docker")
    component(document, "file/notes.txt")["purl"] = "pkg:generic/notes.txt"

    with pytest.raises(BomRefused) as refusal:
        parse(dumps(document), PROFILE, source="inventory.cdx.json")

    assert sorted((r.code, r.where) for r in refusal.value.refusals) == [
        ("repository-url", "image/registry"), ("unknown-field", "file/notes.txt")]
    message = str(refusal.value)
    assert message.startswith("inventory.cdx.json:\n")
    assert "image/registry's purl carries a repository_url" in message
    assert "file/notes.txt has field 'purl', which layout 2 does not admit" in message


# What a kind admits


@pytest.mark.parametrize("bom_ref, key", [
    ("image/registry", "version"),
    ("dev-image/dev-env", "properties"),
    ("chart/arkhai-node-operator", "properties"),
    ("chart/arkhai-node-operator", "purl"),
    ("wheel/arkhai-kit-identity", "properties"),
    ("binary/market", "version"),
    ("file/notes.txt", "purl"),
    ("npm/credits-middleware", "purl"),
])
def test_a_key_a_kind_does_not_admit_is_refused_and_named(bom_ref: str, key: str) -> None:
    document = loads(inventory())
    component(document, bom_ref)[key] = "1.0.0"

    assert refused(document) == [("unknown-field", bom_ref)]


@pytest.mark.parametrize("bom_ref, key", [
    ("chart/arkhai-node-operator", "hashes"),
    ("wheel/arkhai-kit-identity", "purl"),
    ("npm/credits-middleware", "group"),
])
def test_a_key_a_kind_requires_is_refused_when_missing(bom_ref: str, key: str) -> None:
    document = loads(inventory())
    del component(document, bom_ref)[key]

    assert refused(document) == [("missing-field", bom_ref)]


def test_a_layout_1_chart_identity_is_refused() -> None:
    document = loads(inventory())
    chart = component(document, "chart/arkhai-node-operator")
    del chart["hashes"]
    chart["properties"] = [{"name": "arkhai:content-digest", "value": digest("c")}]

    assert refused(document) == [("missing-field", "chart/arkhai-node-operator"),
                                 ("unknown-field", "chart/arkhai-node-operator")]


def test_an_unknown_kind_and_a_component_named_twice_are_refused() -> None:
    document = loads(inventory())
    document["components"][0]["bom-ref"] = "tarball/market"
    document["components"].append(dict(component(document, "image/registry")))

    assert refused(document) == [("duplicate-component", "image/registry"),
                                 ("kind", "components[0]")]


# URLs


def test_a_registry_url_in_a_purl_is_refused_and_names_the_component() -> None:
    document = loads(inventory())
    component(document, "dev-image/dev-env")["purl"] += (
        "&repository_url=registry.example.invalid/project/docker")

    assert refused(document) == [("repository-url", "dev-image/dev-env")]


def test_a_url_anywhere_but_the_vcs_link_is_refused() -> None:
    document = loads(inventory())
    component(document, "binary/market")["properties"][0]["value"] = "https://example.invalid"
    document["metadata"]["lifecycles"] = [{"phase": "https://example.invalid"}]

    assert refused(document) == [("profile", "binary/market"), ("url", "binary/market"),
                                 ("url", "metadata.lifecycles[0].phase"),
                                 ("value", "metadata.lifecycles")]


# The profile


def test_a_subject_other_than_the_profiles_is_refused() -> None:
    document = loads(inventory())
    document["metadata"]["component"]["name"] = "market"
    document["metadata"]["component"]["bom-ref"] = "market"

    assert refused(document) == [("profile", "metadata.component.bom-ref"),
                                 ("profile", "metadata.component.name")]


@pytest.mark.parametrize("links", [
    [{"type": "vcs", "url": "https://example.invalid/fork"}],
    [{"type": "vcs", "url": "https://github.com/arkhai-io/simple-compute-market"},
     {"type": "distribution", "url": "https://example.invalid/dist"}],
    [],
])
def test_a_vcs_link_other_than_the_profiles_is_refused(links: list[dict[str, str]]) -> None:
    document = loads(inventory())
    document["metadata"]["component"]["externalReferences"] = links

    assert refused(document) == [("profile", "metadata.component.externalReferences")]


def test_a_namespace_group_or_platform_other_than_the_profiles_is_refused() -> None:
    document = loads(inventory())
    image = component(document, "image/registry")
    image["purl"] = image["purl"].replace("pkg:oci/arkhai@", "pkg:oci/someone@")
    component(document, "npm/credits-middleware")["group"] = "@someone"
    component(document, "binary/market")["properties"][0]["value"] = "darwin/arm64"

    assert refused(document) == [("profile", "binary/market"), ("profile", "image/registry"),
                                 ("profile", "npm/credits-middleware")]


def test_another_profile_reads_its_own_documents() -> None:
    profile = Profile(subject="node", vcs="https://example.invalid/node", oci_namespace="node",
                      npm_group="@node", platforms=("linux/amd64", "linux/arm64"))
    data = write_inventory(profile, source_revision=REVISION, uncommitted=False, components=[
        Image("agent", digest("a")), Binary("node", digest("b"), "linux/arm64")])

    assert isinstance(parse(data, profile), Bom)
    assert ("profile", "metadata.component.name") in refusals(data)


# The document as a whole


def test_a_layout_other_than_2_is_refused_alone() -> None:
    document = loads(inventory())
    subject_property(document, "arkhai:bom-layout")["value"] = "1"
    document["serialNumber"] = "anything"

    assert refused(document) == [("layout", "arkhai:bom-layout")]


@pytest.mark.parametrize("data, code, where", [
    (b"{", "not-json", "document"),
    (b"\xff\xfe", "not-json", "document"),
    (b"[]", "value", "document"),
    (b'{"version": 1, "version": 1}', "repeated-key", "version"),
])
def test_a_document_that_cannot_be_read_is_refused(data: bytes, code: str, where: str) -> None:
    assert refusals(data) == [(code, where)]


@pytest.mark.parametrize("key, value", [("version", True), ("version", 1.0),
                                        ("specVersion", "1.5"), ("bomFormat", "SPDX")])
def test_the_header_values_are_compared_with_their_json_type(key: str, value: Any) -> None:
    document = loads(inventory())
    document[key] = value

    assert refused(document) == [("value", key)]


def test_an_inventory_naming_an_inventory_and_a_record_naming_none_are_refused() -> None:
    document = loads(inventory())
    document["metadata"]["component"]["properties"].append(
        {"name": "arkhai:inventory", "value": "sha256:" + digest("9")})
    record = loads(record_from_inventory(inventory(), PROFILE, semver="0.6.0"))
    record["metadata"]["component"]["properties"].pop()

    assert refused(document) == [("unknown-field", "arkhai:inventory")]
    assert refused(record) == [("missing-field", "arkhai:inventory")]


@pytest.mark.parametrize("value", ["sha256:" + "A" * 64, "a" * 64, "sha256:" + "a" * 63, 7])
def test_a_malformed_inventory_digest_is_refused(value: Any) -> None:
    record = loads(record_from_inventory(inventory(), PROFILE, semver="0.6.0"))
    subject_property(record, "arkhai:inventory")["value"] = value

    assert refused(record) == [("value", "arkhai:inventory")]


@pytest.mark.parametrize("value", ["yes", True, "TRUE"])
def test_the_uncommitted_property_is_true_or_false(value: Any) -> None:
    document = loads(inventory())
    subject_property(document, "arkhai:uncommitted")["value"] = value

    # With no uncommitted flag the components' names are not judged, so the
    # subject's one fault is refused once.
    assert refused(document) == [("value", "arkhai:uncommitted")]


def test_a_property_stated_twice_or_missing_is_refused() -> None:
    document = loads(inventory())
    properties = document["metadata"]["component"]["properties"]
    properties.append(dict(properties[2]))
    properties.pop(1)

    assert refused(document) == [("missing-field", "arkhai:source-revision"),
                                 ("repeated-property", "arkhai:uncommitted")]


def test_an_image_purl_names_its_own_digest_and_load_name() -> None:
    document = loads(inventory())
    registry = component(document, "image/registry")
    registry["purl"] = registry["purl"].replace("%3A" + digest("a"), "%3A" + digest("7"))
    dev_env = component(document, "dev-image/dev-env")
    dev_env["purl"] = dev_env["purl"].replace("tag=dev-env-97f39de5e", "tag=dev-env-latest")

    assert refused(document) == [("purl", "dev-image/dev-env"), ("purl", "image/registry")]


def test_what_the_writer_names_is_read_back() -> None:
    data = inventory(components=[Wheel("Arkhai.Kit_Site", "1.2.0",
                                       "arkhai_kit_site-1.2.0-1-py2.py3-none-any.whl",
                                       digest("1"))])

    wheel = parse(data, PROFILE).components[0]

    assert (wheel.bom_ref, wheel.file_name) == (
        "wheel/Arkhai.Kit_Site", "arkhai_kit_site-1.2.0-1-py2.py3-none-any.whl")
