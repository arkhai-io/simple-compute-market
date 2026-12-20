"""The bill-of-materials dispatch, the frozen layout-1 reader, the dirhash and a
chart package's content digest, and the pinned Helm.

The layout-1 fixture is an example document, written one key per line at
two-space indent; its digests and revisions are placeholders. A layout-2 document
is the build-inventory wheel's to read, and its own suite and vectors cover it;
here a layout-2 document, written by the wheel's writer, shows only that the
dispatch reaches the wheel and keeps its refusals' codes and `where`.

The content digest is taken over tarballs the tests write, through the `ignored`
seam. The real-Helm cases package the deployment chart, or a copy of its tracked
files, with the pinned release; they skip where it is not on PATH, except under
`HELM_REQUIRED=1`, which CI's packaging job sets, where a skip is a failure.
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

from build_inventory import Image, write_inventory
from release_bom import (
    PROFILE,
    PUBLIC_VCS_URL,
    Bom,
    BomError,
    BomRefused,
    PackageRefused,
    content_digest,
    dirhash,
    files_digest,
    package_chart,
    parse,
    pinned_helm,
    read_chart_package,
    run_helm,
)
from release_bom_fixtures import as_document, serialize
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


# The layout-1 reader


def test_the_fixture_parses_into_the_wheels_bom() -> None:
    data = FIXTURE.read_bytes()

    bom = parse(data)

    assert isinstance(bom, Bom)
    assert (bom.layout, bom.uncommitted, bom.inventory, bom.is_inventory) == (
        "1", False, None, False)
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


def test_a_layout_1_document_holding_a_layout_2_kind_is_refused() -> None:
    document = _fixture()
    document["components"].append({"type": "file", "bom-ref": "file/notes.txt",
                                   "name": "notes.txt",
                                   "hashes": [{"alg": "SHA-256", "content": "7" * 64}]})

    assert "bom-ref \"file/notes.txt\", not <kind>/<name> with a kind layout 1 admits" in (
        _refusal(document))


@pytest.mark.parametrize("where", ["source revision", "hash", "content digest", "image purl",
                                   "wheel purl", "version"])
def test_a_layout_1_field_ending_in_a_newline_is_refused(where: str) -> None:
    document = _fixture()
    if where == "source revision":
        document["metadata"]["component"]["properties"][1]["value"] += "\n"
        expected = "the subject's arkhai:source-revision is"
    elif where == "hash":
        _component(document, "binary/market")["hashes"][0]["content"] += "\n"
        expected = "binary/market.hashes[0].content is"
    elif where == "content digest":
        _component(document, "chart/arkhai-node-operator")["properties"][0]["value"] += "\n"
        expected = "chart/arkhai-node-operator arkhai:content-digest is"
    elif where == "image purl":
        _component(document, "image/registry")["purl"] += "\n"
        expected = "image/registry.purl is"
    elif where == "wheel purl":
        _component(document, "wheel/arkhai-core")["purl"] += "\n"
        expected = "wheel/arkhai-core.purl is"
    else:
        document["metadata"]["component"]["version"] += "\n"
        expected = "the subject's version is"

    assert expected in _refusal(document)


# The dispatch


def _layout_2_inventory(tag: str | None = None) -> bytes:
    """A committed build's layout-2 inventory as the wheel writes it, its image's
    purl tag replaced by `tag` where one is given."""
    data = write_inventory(PROFILE, source_revision=REVISION, uncommitted=False,
                           components=[Image("registry", "a" * 64)])
    if tag is None:
        return data
    document = as_document(data)
    document["components"][0]["purl"] = document["components"][0]["purl"].replace(
        "registry-012345678", tag)
    return serialize(document)


def test_a_layout_2_document_is_read_by_the_wheel_under_this_repositorys_profile() -> None:
    data = _layout_2_inventory()

    bom = parse(data)

    assert isinstance(bom, Bom)
    assert (bom.layout, bom.is_inventory, bom.uncommitted, bom.source_revision) == (
        "2", True, False, REVISION)
    assert bom.digest == hashlib.sha256(data).hexdigest()
    (registry,) = bom.components
    assert (registry.bom_ref, registry.identity, registry.tag) == (
        "image/registry", "a" * 64, "registry-012345678")


def test_a_layout_2_document_is_refused_by_the_wheels_code_and_where() -> None:
    with pytest.raises(BomRefused) as refused:
        parse(_layout_2_inventory(tag="registry-012345678-dirty"), "record.cdx.json")

    assert [(refusal.code, refusal.where) for refusal in refused.value.refusals] == [
        ("dirty-name", "image/registry")]
    assert str(refused.value).startswith("record.cdx.json:\n  image/registry: ")


def test_a_layout_2_document_under_another_profile_is_refused() -> None:
    document = as_document(_layout_2_inventory())
    document["metadata"]["component"]["externalReferences"][0]["url"] = (
        "https://example.invalid/fork")

    with pytest.raises(BomRefused) as refused:
        parse(serialize(document))

    assert ("profile", "metadata.component.externalReferences") in [
        (refusal.code, refusal.where) for refusal in refused.value.refusals]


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


def test_a_document_that_is_not_json_is_refused() -> None:
    with pytest.raises(BomError, match="not UTF-8 JSON"):
        parse(b"{")


def test_a_layout_2_document_stating_a_key_twice_is_refused_by_the_wheel() -> None:
    data = _layout_2_inventory().replace(b'"bomFormat": "CycloneDX",',
                                         b'"bomFormat": "CycloneDX", "bomFormat": "CycloneDX",')

    with pytest.raises(BomRefused) as refused:
        parse(data)

    assert [(refusal.code, refusal.where) for refusal in refused.value.refusals] == [
        ("repeated-key", "bomFormat")]


# The dirhash and the content digest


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


def test_the_wheelhouse_digest_is_the_dirhash_over_file_names(tmp_path) -> None:
    (tmp_path / "a-1.0-py3-none-any.whl").write_bytes(b"abc")
    (tmp_path / "b-1.0-py3-none-any.whl").write_bytes(b"")

    digest = files_digest(sorted(tmp_path.iterdir()))

    assert digest == dirhash([("a-1.0-py3-none-any.whl", b"abc"),
                              ("b-1.0-py3-none-any.whl", b"")])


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


def NOTHING_IGNORED(_paths: list[str]) -> set[str]:
    """The `ignored` seam where what Git ignores is not under test."""
    return set()


CHART_FILES = [("chart/Chart.yaml", b"apiVersion: v2\nname: chart\nversion: 0.1.0\n"),
               ("chart/values.yaml", b"image: {}\n")]


def test_the_content_digest_of_a_fixed_package_is_stable(tmp_path: Path) -> None:
    first = _archive(tmp_path / "first.tgz", CHART_FILES, mtime=0, uid=0, mode=0o644)
    second = _archive(tmp_path / "second.tgz", list(reversed(CHART_FILES)), mtime=1_700_000_000,
                      uid=1000, mode=0o600)

    one = read_chart_package(first, ignored=NOTHING_IGNORED)
    other = read_chart_package(second, ignored=NOTHING_IGNORED)

    # The digest is a function of the members' paths and contents alone, so it is
    # fixed here by value, and archives differing in order and metadata share it.
    assert content_digest(one) == content_digest(other) == dirhash(CHART_FILES) == (
        "ed1afd5075976cdb6b31678c6a564299ebc363a3f5f4b4b74e494d9b51686376")
    assert one.sha256 != other.sha256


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

    package = package_chart(_chart(tmp_path), root=tmp_path, helm=helm, ignored=NOTHING_IGNORED)

    assert (package.name, package.version, content_digest(package)) == (
        "chart", "0.1.0", dirhash(files))
    assert helm.calls[1][:2] == ["package", str(tmp_path / "chart")]


def test_a_package_storing_a_file_git_ignores_is_refused(tmp_path) -> None:
    files = [("chart/Chart.yaml", b"name: chart\nversion: 0.1.0\n"),
             ("chart/tests/__pycache__/test_render.pyc", b"\x00"),
             ("chart/values.yaml", b"image: {}\n")]
    helm = _StubHelm("v4.3.0", files)

    with pytest.raises(PackageRefused, match=r"stores 1 file\(s\) the chart's repository "
                                             r"ignores.*: tests/__pycache__/test_render\.pyc$"):
        package_chart(_chart(tmp_path), root=tmp_path, helm=helm,
                      ignored=lambda _paths: {"tests/__pycache__/test_render.pyc", "Chart.lock"})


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

    assert content_digest(first) == content_digest(second)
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
    first = package_chart(local, ignored=lambda _paths: left)
    second = package_chart(clean, ignored=NOTHING_IGNORED)
    assert content_digest(first) == content_digest(second)


@pytest.mark.usefixtures("pinned_helm_on_path")
def test_the_chart_package_stores_the_chart_and_none_of_its_tooling_or_tests(tmp_path) -> None:
    # The files under helm/ that are not the chart — the Makefiles, scripts,
    # release values, render tests and their fixtures — stay out of the package,
    # so editing one takes no chart version; the Helm test pods' templates stay.
    chart = _tracked_chart(tmp_path / "chart")
    run_helm(["package", str(chart), "--destination", str(tmp_path)])
    (archive,) = tmp_path.glob("arkhai-node-operator-*.tgz")
    stored = {path.split("/", 1)[1]
              for path in read_chart_package(archive, ignored=NOTHING_IGNORED).members}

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

    with pytest.raises(PackageRefused, match=r"ignores; keep them out of the package: "
                                             r"notes\.local$"):
        package_chart(chart, ignored=lambda _paths: {"notes.local"})
