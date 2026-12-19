"""The bill-of-materials reader in layouts 1 and 2, the dirhash, the checks of a
chart's package, and the pinned Helm.

The layout-1 fixture is an example document, written one key per line at
two-space indent; the layout-2 documents are built by `release_bom_fixtures.py`,
after the example `published-packages.md` gives in "Layout 2". Their digests and
revisions are placeholders.

A package's checks run over tarballs the tests write, with real Git in a scratch
repository and no Helm. The unit cases of the packing stub Helm at the reader's
own wrapper. The real-Helm cases package
the deployment chart, or a copy of its tracked files, with the pinned release;
they skip where it is not on PATH, except under `HELM_REQUIRED=1`, which CI's
packaging job sets, where a skip is a failure.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from release_bom import (
    PUBLIC_VCS_URL,
    BomError,
    archive_digest,
    archive_paths,
    dirhash,
    files_digest,
    git_ignored_members,
    package_chart,
    parse,
    pinned_helm,
    read_chart_package,
    run_helm,
)
from release_bom_fixtures import (
    binary,
    chart_2,
    digest,
    file,
    image,
    inventory,
    normative_inventory,
    record_transform,
    serialize,
    wheel,
)
from release_components import REPO_ROOT

FIXTURE = Path(__file__).parent / "fixtures" / "release-bom-layout1.cdx.json"
REVISION = "0123456789abcdef0123456789abcdef01234567"

# SHA-256 of the empty string and of "abc", the standard's own test vectors.
EMPTY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
ABC_SHA256 = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def _fixture() -> dict:
    return json.loads(FIXTURE.read_bytes())


def _bytes(document: dict) -> bytes:
    return (json.dumps(document, indent=2) + "\n").encode("utf-8")


def _refusal(document: dict) -> str:
    with pytest.raises(BomError) as refused:
        parse(_bytes(document))
    return str(refused.value)


def _component(document: dict, bom_ref: str) -> dict:
    return next(item for item in document["components"] if item["bom-ref"] == bom_ref)


# The reader


def test_the_fixture_parses_into_its_subject_and_components() -> None:
    data = FIXTURE.read_bytes()

    bom = parse(data)

    assert bom.version == "0.4.0"
    assert bom.source_revision == REVISION
    assert bom.digest == hashlib.sha256(data).hexdigest()
    by_ref = bom.by_ref()
    assert sorted(by_ref) == ["binary/market", "chart/arkhai-node-operator",
                              "image/provisioning", "image/registry", "wheel/arkhai-core",
                              "wheel/arkhai-core-buyer"]
    core = by_ref["wheel/arkhai-core"][0]
    assert (core.kind, core.name, core.version, core.identity) == (
        "wheel", "arkhai-core", "0.9.0", "1" * 64)
    chart = by_ref["chart/arkhai-node-operator"][0]
    assert (chart.version, chart.identity) == ("0.5.0", "4" * 64)
    assert by_ref["image/registry"][0].identity == "2" * 64
    assert by_ref["binary/market"][0].version is None


def test_the_digest_is_of_the_bytes_as_committed() -> None:
    document = _fixture()
    compact = json.dumps(document).encode("utf-8")

    assert parse(compact).digest == hashlib.sha256(compact).hexdigest()
    assert parse(compact).digest != parse(_bytes(document)).digest


def test_a_component_named_twice_is_kept_for_the_record_check_to_name() -> None:
    document = _fixture()
    document["components"].append(copy.deepcopy(_component(document, "image/registry")))

    assert len(parse(_bytes(document)).by_ref()["image/registry"]) == 2


@pytest.mark.parametrize("value", ["3", 2, None])
def test_an_unknown_layout_is_refused_and_named(value) -> None:
    document = _fixture()
    properties = document["metadata"]["component"]["properties"]
    if value is None:
        properties.pop(0)
    else:
        properties[0]["value"] = value

    message = _refusal(document)

    assert "arkhai:bom-layout is " + json.dumps(None if value is None else value) in message
    assert "only layouts 1 and 2" in message


def test_an_unknown_field_is_refused_and_named() -> None:
    document = _fixture()
    document["serialNumber"] = "urn:uuid:00000000-0000-0000-0000-000000000000"
    _component(document, "wheel/arkhai-core")["supplier"] = {"name": "anyone"}
    document["metadata"]["component"]["properties"].append({"name": "arkhai:built-by",
                                                            "value": "someone"})

    message = _refusal(document)

    assert "the document has field 'serialNumber'" in message
    assert "wheel/arkhai-core has field 'supplier'" in message
    assert "property \"arkhai:built-by\"" in message


def test_a_repository_url_in_a_purl_is_refused_and_names_the_component() -> None:
    document = _fixture()
    component = _component(document, "image/registry")
    component["purl"] += "&repository_url=registry.example.invalid/project/docker"

    message = _refusal(document)

    assert "image/registry.purl carries a repository_url" in message


@pytest.mark.parametrize("change", ["vcs link", "extra link", "url in a value"])
def test_a_foreign_url_is_refused_and_named(change: str) -> None:
    document = _fixture()
    subject = document["metadata"]["component"]
    if change == "vcs link":
        subject["externalReferences"][0]["url"] = "https://example.invalid/fork"
    elif change == "extra link":
        subject["externalReferences"].append({"type": "distribution",
                                              "url": "https://example.invalid/dist"})
    else:
        _component(document, "binary/market")["properties"][0]["value"] = "https://example.invalid"

    message = _refusal(document)

    if change == "url in a value":
        assert "binary/market.properties[0].value holds a URL" in message
    else:
        assert f"not the one vcs link {PUBLIC_VCS_URL}" in message
    if change == "extra link":
        assert "externalReferences[1].url holds a URL" in message


def test_a_key_stated_twice_is_refused_so_no_copy_can_hide_a_field() -> None:
    clean = '"purl": "pkg:pypi/arkhai-core@0.9.0?file_name=arkhai_core-0.9.0-py3-none-any.whl"'
    hidden = clean[:-1] + '&repository_url=registry.example.invalid/project"'
    data = FIXTURE.read_text(encoding="utf-8").replace(clean, f"{hidden},\n      {clean}")

    with pytest.raises(BomError, match="an object states 'purl' twice"):
        parse(data.encode("utf-8"))


def test_the_header_values_are_compared_with_their_json_type() -> None:
    document = _fixture()
    document["version"] = True

    assert "version is true, not 1" in _refusal(document)


def test_a_wheels_purl_names_its_own_file() -> None:
    document = _fixture()
    _component(document, "wheel/arkhai-core")["purl"] = (
        "pkg:pypi/arkhai-core@0.9.0?file_name=arkhai_kit_other-0.9.0-py3-none-any.whl")

    assert "wheel/arkhai-core.purl is " in _refusal(document)


def test_metadata_lifecycles_and_properties_are_layout_1s() -> None:
    document = _fixture()
    document["metadata"]["lifecycles"] = [{"phase": "build"}]
    _component(document, "binary/market")["properties"].append(
        {"name": "arkhai:platform", "value": "linux/amd64"})

    message = _refusal(document)

    assert "metadata.lifecycles is not" in message
    assert "binary/market has property 'arkhai:platform' twice" in message


def test_each_kind_holds_its_own_identity() -> None:
    document = _fixture()
    _component(document, "wheel/arkhai-core")["hashes"][0]["alg"] = "SHA-512"
    _component(document, "image/registry")["purl"] = (
        "pkg:oci/arkhai@sha256%3A" + "2" * 64 + "?tag=registry-latest")
    _component(document, "binary/market")["properties"][0]["value"] = "darwin/arm64"
    chart = _component(document, "chart/arkhai-node-operator")
    chart["properties"][0]["value"] = "sha256:" + "4" * 64

    message = _refusal(document)

    assert "wheel/arkhai-core.hashes[0].alg is \"SHA-512\", not 'SHA-256'" in message
    assert "image/registry.purl" in message and "tag=registry-012345678" in message
    assert "binary/market arkhai:platform is \"darwin/arm64\"" in message
    assert "chart/arkhai-node-operator arkhai:content-digest" in message


def test_a_bom_ref_must_be_a_known_kind_and_match_its_name() -> None:
    document = _fixture()
    _component(document, "binary/market")["bom-ref"] = "tarball/market"
    _component(document, "wheel/arkhai-core")["name"] = "arkhai-kit-core"

    message = _refusal(document)

    assert "bom-ref \"tarball/market\", not <kind>/<name>" in message
    assert "wheel/arkhai-core.name is \"arkhai-kit-core\", not 'arkhai-core'" in message


def test_an_npm_package_carries_its_group_and_sha512() -> None:
    document = _fixture()
    document["components"].append({
        "type": "library", "bom-ref": "npm/credits-middleware", "group": "@arkhai",
        "name": "credits-middleware", "version": "0.2.0",
        "hashes": [{"alg": "SHA-512", "content": "6" * 128}]})

    npm = parse(_bytes(document)).by_ref()["npm/credits-middleware"][0]

    assert (npm.version, npm.identity) == ("0.2.0", "6" * 128)

    document["components"][-1]["group"] = "@someone"
    document["components"][-1]["hashes"] = [{"alg": "SHA-256", "content": "6" * 64}]
    message = _refusal(document)
    assert "npm/credits-middleware.group is \"@someone\", not '@arkhai'" in message
    assert "npm/credits-middleware.hashes[0].alg is \"SHA-256\", not 'SHA-512'" in message


def test_a_version_begins_with_a_digit_so_it_cannot_carry_a_host() -> None:
    document = _fixture()
    _component(document, "chart/arkhai-node-operator")["version"] = "europe-docker.pkg.dev"

    assert "chart/arkhai-node-operator.version is \"europe-docker.pkg.dev\"" in _refusal(document)


def test_the_header_and_subject_are_layout_1s() -> None:
    document = _fixture()
    document["specVersion"] = "1.5"
    document["metadata"]["component"]["version"] = "next"
    document["metadata"]["component"]["properties"][1]["value"] = REVISION[:9]

    message = _refusal(document)

    assert "specVersion is \"1.5\", not \"1.6\"" in message
    assert "the subject's version is \"next\"" in message
    assert "arkhai:source-revision is \"012345678\"" in message


# Layout 2


def _refusal_of(document: dict) -> str:
    with pytest.raises(BomError) as refused:
        parse(serialize(document))
    return str(refused.value)


def test_the_normative_example_parses_as_an_inventory() -> None:
    data = serialize(normative_inventory())

    bom = parse(data)

    assert (bom.layout, bom.version, bom.is_inventory, bom.uncommitted, bom.inventory) == (
        "2", None, True, False, None)
    assert bom.source_revision == "97f39de5e64198c66766d574eea6088ceea633f6"
    assert bom.digest == hashlib.sha256(data).hexdigest()
    by_ref = bom.by_ref()
    assert sorted(by_ref) == ["binary/market", "chart/arkhai-node-operator", "dev-image/dev-env",
                              "image/registry", "wheel/arkhai-kit-identity"]
    chart = by_ref["chart/arkhai-node-operator"][0]
    assert (chart.kind, chart.version, chart.identity) == ("chart", "0.9.0", "c" * 64)
    assert by_ref["dev-image/dev-env"][0].identity == "b" * 64


def test_the_record_transform_of_the_normative_example_parses_as_a_record() -> None:
    source = serialize(normative_inventory())
    record = record_transform(normative_inventory(), "0.6.0",
                              hashlib.sha256(source).hexdigest())

    bom = parse(serialize(record))

    assert (bom.layout, bom.version, bom.is_inventory) == ("2", "0.6.0", False)
    assert bom.inventory == f"sha256:{hashlib.sha256(source).hexdigest()}"
    assert "dev-image/dev-env" not in bom.by_ref()
    assert {c.bom_ref for c in bom.components} == {
        "binary/market", "chart/arkhai-node-operator", "image/registry",
        "wheel/arkhai-kit-identity"}


def test_an_uncommitted_inventory_carries_dirty_names() -> None:
    revision = "0123456789abcdef0123456789abcdef01234567"
    document = inventory(revision, [
        image("registry", digest("a"), revision, uncommitted=True),
        chart_2("arkhai-node-operator", "0.9.0-dirty.g012345678", digest("c")),
    ], uncommitted=True)

    bom = parse(serialize(document))

    assert bom.uncommitted is True
    assert bom.by_ref()["chart/arkhai-node-operator"][0].version == "0.9.0-dirty.g012345678"


def test_an_uncommitted_build_must_carry_its_dirty_names() -> None:
    revision = "0123456789abcdef0123456789abcdef01234567"
    document = inventory(revision, [
        image("registry", digest("a"), revision),
        chart_2("arkhai-node-operator", "0.9.0", digest("c")),
    ], uncommitted=True)

    message = _refusal_of(document)

    assert "image/registry.purl" in message and "tag=registry-012345678-dirty" in message
    assert ("chart/arkhai-node-operator.version is \"0.9.0\"; an uncommitted build's chart "
            "is versioned <x.y.z>-dirty.g012345678") in message


def test_a_committed_build_carries_no_dirty_chart_version() -> None:
    document = normative_inventory()
    _component(document, "chart/arkhai-node-operator")["version"] = "0.9.0-dirty.g97f39de5e"

    assert ("chart/arkhai-node-operator.version is \"0.9.0-dirty.g97f39de5e\", an uncommitted "
            "build's version, in a committed build's document") in _refusal_of(document)


def test_a_file_component_is_identified_by_its_sha256() -> None:
    document = normative_inventory()
    document["components"].append(file("notes.txt", digest("7")))

    assert parse(serialize(document)).by_ref()["file/notes.txt"][0].identity == "7" * 64


@pytest.mark.parametrize("bom_ref, key", [
    ("image/registry", "version"),
    ("dev-image/dev-env", "properties"),
    ("chart/arkhai-node-operator", "properties"),
    ("chart/arkhai-node-operator", "purl"),
    ("wheel/arkhai-kit-identity", "properties"),
    ("binary/market", "version"),
])
def test_a_key_a_layout_2_kind_does_not_admit_is_refused_and_named(bom_ref: str,
                                                                  key: str) -> None:
    document = normative_inventory()
    _component(document, bom_ref)[key] = "anything"

    assert f"{bom_ref} has field {key!r}, which layout 2 does not admit" in _refusal_of(document)


def test_a_file_carrying_a_purl_is_refused() -> None:
    document = normative_inventory()
    document["components"].append({**file("notes.txt", digest("7")), "purl": "pkg:generic/x"})

    assert "file/notes.txt has field 'purl'" in _refusal_of(document)


def test_a_layout_2_chart_with_a_content_digest_is_refused() -> None:
    document = normative_inventory()
    chart = _component(document, "chart/arkhai-node-operator")
    del chart["hashes"]
    chart["properties"] = [{"name": "arkhai:content-digest", "value": digest("c")}]

    message = _refusal_of(document)

    assert "chart/arkhai-node-operator has field 'properties'" in message
    assert "chart/arkhai-node-operator has no 'hashes'" in message


def test_a_layout_1_document_holding_a_layout_2_kind_is_refused() -> None:
    document = _fixture()
    document["components"].append(file("notes.txt", digest("7")))

    assert "bom-ref \"file/notes.txt\", not <kind>/<name> with a kind layout 1 admits" in (
        _refusal(document))


def test_a_registry_url_in_a_layout_2_document_is_refused_and_named() -> None:
    document = normative_inventory()
    _component(document, "dev-image/dev-env")["purl"] += (
        "&repository_url=registry.example.invalid/project/docker")
    _component(document, "binary/market")["properties"][0]["value"] = "https://example.invalid"

    message = _refusal_of(document)

    assert "dev-image/dev-env.purl carries a repository_url" in message
    assert "binary/market.properties[0].value holds a URL" in message


@pytest.mark.parametrize("bom_ref", ["image/registry", "chart/arkhai-node-operator",
                                     "wheel/arkhai-kit-identity", "binary/market"])
def test_a_malformed_digest_in_layout_2_is_refused_and_named(bom_ref: str) -> None:
    document = normative_inventory()
    _component(document, bom_ref)["hashes"][0]["content"] = "sha256:" + "a" * 64

    assert f"{bom_ref}.hashes[0].content is \"sha256:" in _refusal_of(document)


@pytest.mark.parametrize("value", ["sha256:" + "A" * 64, "a" * 64, "sha256:" + "a" * 63, 7])
def test_a_malformed_inventory_digest_is_refused_and_named(value) -> None:
    record = record_transform(normative_inventory(), "0.6.0", digest("f"))
    record["metadata"]["component"]["properties"][-1]["value"] = value

    assert (f"the subject's arkhai:inventory is {json.dumps(value)}, which layout 2 does not "
            "admit") in _refusal_of(record)


def test_a_record_with_no_inventory_digest_is_refused_and_named() -> None:
    record = record_transform(normative_inventory(), "0.6.0", digest("f"))
    record["metadata"]["component"]["properties"].pop()

    assert "the subject has no property 'arkhai:inventory'" in _refusal_of(record)


def test_an_inventory_naming_an_inventory_is_refused() -> None:
    document = normative_inventory()
    document["metadata"]["component"]["properties"].append(
        {"name": "arkhai:inventory", "value": "sha256:" + digest("f")})

    assert "property \"arkhai:inventory\", which layout 2 does not admit" in (
        _refusal_of(document))


@pytest.mark.parametrize("value", [None, "yes", True])
def test_the_uncommitted_property_is_always_true_or_false(value) -> None:
    document = normative_inventory()
    properties = document["metadata"]["component"]["properties"]
    if value is None:
        properties.pop()
        expected = "the subject has no property 'arkhai:uncommitted'"
    else:
        properties[-1]["value"] = value
        expected = f"the subject's arkhai:uncommitted is {json.dumps(value)}"

    assert expected in _refusal_of(document)


def test_layout_2_keeps_layout_1s_header_and_subject() -> None:
    document = normative_inventory()
    document["serialNumber"] = "urn:uuid:00000000-0000-0000-0000-000000000000"
    document["metadata"]["component"]["name"] = "market"

    message = _refusal_of(document)

    assert "the document has field 'serialNumber', which layout 2 does not admit" in message
    assert "the subject's name is \"market\", not 'marketplace'" in message


# The dirhash


def test_the_dirhash_of_a_known_file_set_equals_its_hand_computed_value() -> None:
    # Lines in bytewise path order: "Chart.yaml" sorts before "templates/…"
    # and "values.yaml" because upper case precedes lower case.
    manifest = (f"{ABC_SHA256}  Chart.yaml\n"
                f"{EMPTY_SHA256}  templates/empty.yaml\n"
                f"{ABC_SHA256}  values.yaml\n")

    digest = dirhash([("values.yaml", b"abc"), ("templates/empty.yaml", b""),
                      ("Chart.yaml", b"abc")])

    assert digest == hashlib.sha256(manifest.encode("ascii")).hexdigest()
    assert re.fullmatch(r"[0-9a-f]{64}", digest)


def test_two_files_at_one_path_cannot_be_digested() -> None:
    with pytest.raises(BomError, match="two files at one path: a"):
        dirhash([("a", b"1"), ("a", b"2")])


def _archive(path: Path, files: list[tuple[str, bytes]], mtime: int, uid: int,
             mode: int) -> Path:
    with tarfile.open(path, "w:gz") as tar:
        directory = tarfile.TarInfo("chart")
        directory.type, directory.mtime = tarfile.DIRTYPE, mtime
        tar.addfile(directory)
        for name, data in files:
            info = tarfile.TarInfo(name)
            info.size, info.mtime, info.uid, info.mode = len(data), mtime, uid, mode
            tar.addfile(info, io.BytesIO(data))
    return path


def test_two_archives_of_one_file_set_with_different_metadata_give_one_digest(tmp_path) -> None:
    files = [("chart/Chart.yaml", b"name: chart\nversion: 0.1.0\n"),
             ("chart/values.yaml", b"image: {}\n")]

    first = _archive(tmp_path / "first.tgz", files, mtime=0, uid=0, mode=0o644)
    second = _archive(tmp_path / "second.tgz", list(reversed(files)), mtime=1_700_000_000,
                      uid=1000, mode=0o600)

    assert first.read_bytes() != second.read_bytes()
    assert archive_digest(first) == archive_digest(second) == dirhash(files)


def test_a_path_an_archive_stores_twice_with_one_content_is_refused(tmp_path) -> None:
    files = [("chart/Chart.yaml", b"name: chart\n"), ("chart/charts/sub/values.yaml", b"a: 1\n")]

    archive = _archive(tmp_path / "chart.tgz", files + files[1:], mtime=0, uid=0, mode=0o644)

    with pytest.raises(BomError, match="stores chart/charts/sub/values.yaml more than once"):
        archive_digest(archive)


def test_a_path_an_archive_stores_twice_with_different_contents_is_refused(tmp_path) -> None:
    files = [("chart/charts/sub/Chart.yaml", b"name: sub\n"),
             ("chart/charts/sub/Chart.yaml", b"name: sub\nversion: 0.1.0\n")]

    archive = _archive(tmp_path / "chart.tgz", files, mtime=0, uid=0, mode=0o644)

    with pytest.raises(BomError, match="stores chart/charts/sub/Chart.yaml more than once"):
        archive_digest(archive)


def test_the_wheelhouse_digest_is_the_dirhash_over_file_names(tmp_path) -> None:
    (tmp_path / "a-1.0-py3-none-any.whl").write_bytes(b"abc")
    (tmp_path / "b-1.0-py3-none-any.whl").write_bytes(b"")

    digest = files_digest(sorted(tmp_path.iterdir()))

    assert digest == dirhash([("a-1.0-py3-none-any.whl", b"abc"),
                              ("b-1.0-py3-none-any.whl", b"")])


# The checks of a chart's package. What Git ignores is asked of real Git in a
# scratch repository; the cases about the archive alone take the `ignored` seam.


@pytest.fixture
def chart_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A scratch repository whose chart directory, `helm/`, ignores what a
    dependency update and a test run leave there."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = tmp_path / "repo"
    (root / "helm" / "charts").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".gitignore").write_text("helm/charts/*.tgz\n*.pyc\nhelm/Chart.lock\n", "utf-8")
    (root / "helm" / "Chart.yaml").write_text("name: chart\nversion: 0.1.0\n", "utf-8")
    return root


def NOTHING_IGNORED(_chart_dir: Path, _paths: list[str]) -> set[str]:
    """The `ignored` seam where what Git ignores is not under test."""
    return set()


CHART_FILES = [("chart/Chart.yaml", b"apiVersion: v2\nname: chart\nversion: 0.1.0\n"),
               ("chart/values.yaml", b"image: {}\n")]


def test_a_package_is_identified_from_its_own_file(tmp_path: Path) -> None:
    package = _archive(tmp_path / "chart-0.1.0.tgz", CHART_FILES, mtime=0, uid=0, mode=0o644)

    read = read_chart_package(package, tmp_path, ignored=NOTHING_IGNORED)

    assert (read.name, read.version) == ("chart", "0.1.0")
    assert read.sha256 == hashlib.sha256(package.read_bytes()).hexdigest()
    assert read.content_digest == dirhash(CHART_FILES)


def test_the_content_digest_of_a_fixed_package_is_stable(tmp_path: Path) -> None:
    first = _archive(tmp_path / "first.tgz", CHART_FILES, mtime=0, uid=0, mode=0o644)
    second = _archive(tmp_path / "second.tgz", list(reversed(CHART_FILES)), mtime=1_700_000_000,
                      uid=1000, mode=0o600)

    one = read_chart_package(first, tmp_path, ignored=NOTHING_IGNORED)
    other = read_chart_package(second, tmp_path, ignored=NOTHING_IGNORED)

    # The digest is a function of the members' paths and contents alone, so it is
    # fixed here by value, and archives differing in order and metadata share it.
    assert one.content_digest == other.content_digest == (
        "ed1afd5075976cdb6b31678c6a564299ebc363a3f5f4b4b74e494d9b51686376")
    assert one.sha256 != other.sha256


def test_a_member_path_git_ignores_is_refused_and_named(chart_repository: Path,
                                                       tmp_path) -> None:
    files = [*CHART_FILES, ("chart/charts/sub-0.1.0.tgz", b"sub"),
             ("chart/tests/__pycache__/test_render.pyc", b"\x00")]
    package = _archive(tmp_path / "chart-0.1.0.tgz", files, mtime=0, uid=0, mode=0o644)

    with pytest.raises(BomError, match=r"stores 2 file\(s\) Git ignores under .*helm; name them "
                                       r"in its \.helmignore: charts/sub-0\.1\.0\.tgz, "
                                       r"tests/__pycache__/test_render\.pyc$"):
        read_chart_package(package, chart_repository / "helm")


def test_an_ignored_file_on_disk_that_the_package_does_not_store_is_not_refused(
        chart_repository: Path, tmp_path) -> None:
    (chart_repository / "helm" / "Chart.lock").write_text("generated: now\n", "utf-8")
    (chart_repository / "helm" / "charts" / "sub-0.1.0.tgz").write_bytes(b"sub")
    package = _archive(tmp_path / "chart-0.1.0.tgz", CHART_FILES, mtime=0, uid=0, mode=0o644)

    assert read_chart_package(package, chart_repository / "helm").name == "chart"


def test_a_tracked_file_an_ignore_rule_matches_is_not_refused(chart_repository: Path,
                                                             tmp_path) -> None:
    (chart_repository / "helm" / "files").mkdir()
    (chart_repository / "helm" / "files" / "fixture.pyc").write_bytes(b"\x00")
    subprocess.run(["git", "add", "-f", "helm/files/fixture.pyc"], cwd=chart_repository,
                   check=True)
    package = _archive(tmp_path / "chart-0.1.0.tgz",
                       [*CHART_FILES, ("chart/files/fixture.pyc", b"\x00")],
                       mtime=0, uid=0, mode=0o644)

    assert git_ignored_members(chart_repository / "helm", ["files/fixture.pyc"]) == set()
    assert read_chart_package(package, chart_repository / "helm").name == "chart"


def test_a_package_storing_a_path_twice_is_refused(tmp_path: Path) -> None:
    package = _archive(tmp_path / "chart-0.1.0.tgz", [*CHART_FILES, CHART_FILES[1]],
                       mtime=0, uid=0, mode=0o644)

    with pytest.raises(BomError, match="stores chart/values.yaml more than once"):
        read_chart_package(package, tmp_path, ignored=NOTHING_IGNORED)


def test_a_package_with_no_chart_yaml_or_two_top_directories_is_refused(tmp_path: Path) -> None:
    unnamed = _archive(tmp_path / "unnamed.tgz", CHART_FILES[1:], mtime=0, uid=0, mode=0o644)
    spread = _archive(tmp_path / "spread.tgz", [*CHART_FILES, ("other/values.yaml", b"")],
                      mtime=0, uid=0, mode=0o644)

    with pytest.raises(BomError, match="chart/Chart.yaml states no name or no version"):
        read_chart_package(unnamed, tmp_path, ignored=NOTHING_IGNORED)
    with pytest.raises(BomError, match="stores files outside one chart directory: chart, other"):
        read_chart_package(spread, tmp_path, ignored=NOTHING_IGNORED)


def test_a_file_that_is_not_a_package_is_refused(tmp_path: Path) -> None:
    (tmp_path / "chart.tgz").write_bytes(b"not a tarball")

    with pytest.raises(BomError, match="cannot read .*chart.tgz as a gzipped tar archive"):
        read_chart_package(tmp_path / "chart.tgz", tmp_path, ignored=NOTHING_IGNORED)


def test_git_ignored_members_are_judged_by_name_relative_to_the_chart(
        chart_repository: Path) -> None:
    assert git_ignored_members(chart_repository / "helm", [
        "Chart.yaml", "charts/sub-0.1.0.tgz", "render.pyc", "Chart.lock"]) == {
        "charts/sub-0.1.0.tgz", "render.pyc", "Chart.lock"}


def test_git_ignored_members_outside_a_repository_is_refused(tmp_path: Path) -> None:
    with pytest.raises(BomError, match="cannot ask Git which of the package's paths it ignores"):
        git_ignored_members(tmp_path, ["Chart.yaml"])


# The pinned Helm


def test_helm_version_equals_the_release_tests_yml_installs() -> None:
    workflow = (REPO_ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    step = re.search(r"uses:\s*azure/setup-helm@\S+\s*\n\s*with:\s*\n\s*version:\s*['\"]?([^'\"\s]+)",
                     workflow)

    assert step, "tests.yml installs no Helm through azure/setup-helm"
    assert step.group(1) == pinned_helm(), (
        "tests.yml's setup-helm version and .helm-version must name the same Helm")


class _StubHelm:
    """Helm at the reader's own wrapper: answers `version` and writes a package."""

    def __init__(self, version: str, files: list[tuple[str, bytes]]):
        self.version, self.files, self.calls = version, files, []

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        if args[0] == "version":
            return self.version + "\n"
        destination = Path(args[args.index("--destination") + 1])
        _archive(destination / "chart-0.1.0.tgz", self.files, mtime=0, uid=0, mode=0o644)
        return ""


def _chart(tmp_path: Path) -> Path:
    chart = tmp_path / "chart"
    chart.mkdir()
    (chart / "Chart.yaml").write_text("apiVersion: v2\nname: chart\nversion: 0.1.0\n", "utf-8")
    (tmp_path / ".helm-version").write_text("v4.3.0\n", "utf-8")
    return chart


def test_no_pin_means_no_chart_digest(tmp_path) -> None:
    chart = _chart(tmp_path)
    (tmp_path / ".helm-version").unlink()

    with pytest.raises(BomError, match=r"\.helm-version is missing"):
        package_chart(chart, root=tmp_path, helm=_StubHelm("v4.3.0", []))


def test_another_helm_is_refused_before_anything_is_packaged(tmp_path) -> None:
    helm = _StubHelm("v4.2.1+g0000000", [])

    with pytest.raises(BomError, match=r"needs Helm v4\.3\.0 .*reports v4\.2\.1\+g0000000"):
        package_chart(_chart(tmp_path), root=tmp_path, helm=helm)

    assert helm.calls == [["version", "--short"]]


def test_the_pinned_helm_packages_and_the_archive_is_digested(tmp_path) -> None:
    files = [("chart/Chart.yaml", b"name: chart\nversion: 0.1.0\n")]
    helm = _StubHelm("v4.3.0+gbec5b06", files)

    package = package_chart(_chart(tmp_path), root=tmp_path, helm=helm,
                            ignored=lambda _dir, _paths: set())

    assert (package.name, package.version, package.content_digest) == (
        "chart", "0.1.0", dirhash(files))
    assert helm.calls[1][:2] == ["package", str(tmp_path / "chart")]


def test_a_package_storing_a_file_git_ignores_is_refused(tmp_path) -> None:
    files = [("chart/Chart.yaml", b"name: chart\nversion: 0.1.0\n"),
             ("chart/tests/__pycache__/test_render.pyc", b"\x00"),
             ("chart/values.yaml", b"image: {}\n")]
    helm = _StubHelm("v4.3.0", files)

    with pytest.raises(BomError, match=r"stores 1 file\(s\) Git ignores .*: "
                                       r"tests/__pycache__/test_render\.pyc$"):
        package_chart(_chart(tmp_path), root=tmp_path, helm=helm,
                      ignored=lambda _dir, _paths: {"tests/__pycache__/test_render.pyc",
                                                    "Chart.lock"})


@pytest.fixture
def pinned_helm_on_path() -> None:
    """Skip without the pinned Helm on PATH, except under `HELM_REQUIRED=1`, which
    CI's packaging job sets, where a skip is a failure."""
    reason = None
    if shutil.which("helm") is None:
        reason = "no helm on PATH"
    elif run_helm(["version", "--short"]).strip().split("+", 1)[0] != pinned_helm():
        reason = f"the helm on PATH is not the {pinned_helm()} .helm-version pins"
    if reason is not None:
        if os.environ.get("HELM_REQUIRED") == "1":
            pytest.fail(reason)
        pytest.skip(reason)


@pytest.mark.usefixtures("pinned_helm_on_path")
def test_the_deployment_chart_packaged_twice_gives_one_content_digest() -> None:
    first = package_chart(REPO_ROOT / "helm")
    second = package_chart(REPO_ROOT / "helm")

    assert first.content_digest == second.content_digest
    assert first.name == "arkhai-node-operator"


def _tracked_chart(destination: Path) -> Path:
    """A copy of the deployment chart's tracked files, and nothing else."""
    listing = subprocess.run(["git", "ls-files", "-z", "helm"], cwd=REPO_ROOT,
                             capture_output=True, check=True).stdout.decode("utf-8")
    for path in filter(None, listing.split("\0")):
        target = destination / Path(path).relative_to("helm")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / path, target)
    return destination


@pytest.mark.usefixtures("pinned_helm_on_path")
def test_local_state_under_the_chart_leaves_its_content_digest_unchanged(tmp_path) -> None:
    # What `helm dependency update` and a test run leave in helm/ is ignored by Git
    # and must not reach the package: a lock with a timestamp, each subchart's
    # archive, which would store its files a second time, and Python's caches.
    clean = _tracked_chart(tmp_path / "clean")
    local = _tracked_chart(tmp_path / "local")
    run_helm(["dependency", "update", "--skip-refresh", str(local)])
    (local / "tests" / "__pycache__").mkdir()
    (local / "tests" / "__pycache__" / "test_render.cpython-312.pyc").write_bytes(b"\x00")
    (local / ".pytest_cache").mkdir()
    (local / ".pytest_cache" / "README.md").write_text("cache\n", "utf-8")
    (local / ".port-forward.pids").write_text("1234\n", "utf-8")
    archives = sorted(path.relative_to(local).as_posix()
                      for path in (local / "charts").glob("*.tgz"))
    assert (local / "Chart.lock").is_file() and archives
    left = {"Chart.lock", *archives, "tests/__pycache__/test_render.cpython-312.pyc",
            ".pytest_cache/README.md", ".port-forward.pids"}

    # package_chart refuses a stored path twice and a stored file in `left`.
    first = package_chart(local, ignored=lambda _dir, _paths: left)
    second = package_chart(clean, ignored=lambda _dir, _paths: set())
    assert first.content_digest == second.content_digest


@pytest.mark.usefixtures("pinned_helm_on_path")
def test_the_chart_package_stores_the_chart_and_none_of_its_tooling_or_tests(tmp_path) -> None:
    # The files under helm/ that are not the chart — the Makefiles, scripts,
    # release values, render tests and their fixtures — stay out of the package,
    # so editing one takes no chart version; the Helm test pods' templates stay.
    chart = _tracked_chart(tmp_path / "chart")
    run_helm(["package", str(chart), "--destination", str(tmp_path)])
    (archive,) = tmp_path.glob("arkhai-node-operator-*.tgz")
    stored = {path.split("/", 1)[1] for path in archive_paths(archive)}

    outside = {"Makefile", "local-values.yaml", "bare-metal-release-values.yaml",
               "validation-capacity.toml", "charts/bare-metal-storefront/Makefile"}
    assert not stored & outside, sorted(stored & outside)
    assert not [path for path in stored
                if path.split("/")[0] in {"scripts", "tests", "fixtures"}
                or re.fullmatch(r"charts/[^/]+/tests/.*", path)]
    assert {"Chart.yaml", "values.yaml", "templates/tests/helm-profile.yaml",
            "charts/e2e-tests/templates/tests/e2e-scenarios-test.yaml",
            "charts/dev-env/files/alkahest_anvil_addresses.json"} <= stored


@pytest.mark.usefixtures("pinned_helm_on_path")
def test_an_ignored_file_the_helmignore_does_not_name_is_refused(tmp_path) -> None:
    chart = _tracked_chart(tmp_path / "chart")
    (chart / "notes.local").write_text("scratch\n", "utf-8")

    with pytest.raises(BomError, match=r"Git ignores .*: notes\.local$"):
        package_chart(chart, ignored=lambda _dir, _paths: {"notes.local"})
