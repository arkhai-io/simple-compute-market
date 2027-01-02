"""The packing contract's pure half: the declared build, the build check over an
image's `helm version` report, and the exact `docker run`."""

from __future__ import annotations

import json
from pathlib import PurePosixPath

import pytest

from build_inventory import (
    PackingBuild,
    PackingRefused,
    check_image,
    check_report,
    pack_arguments,
)

DECLARED = {"version": "v4.3.3-pr32670", "commit": "7dd2eb882911afb029c0145f6c01d257f40f8511",
            "tree": "clean", "go": "go1.27.5"}
BUILD = PackingBuild(**DECLARED)
IMAGE = "registry.example/helm-pack@sha256:" + "1" * 64
CHART, OUT = PurePosixPath("/work/helm"), PurePosixPath("/work/out")


def _report(**changed: str) -> str:
    fields = {"Version": "v4.3.3-pr32670", "GitCommit": "7dd2eb882911afb029c0145f6c01d257f40f8511",
              "GitTreeState": "clean", "GoVersion": "go1.27.5", "KubeClientVersion": "v1.37",
              **changed}
    return "version.BuildInfo{" + ", ".join(f'{k}:"{v}"' for k, v in fields.items()) + "}\n"


def _refused(data: bytes) -> list[tuple[str, str]]:
    with pytest.raises(PackingRefused) as refused:
        PackingBuild.parse(data, source="helm-build.json")
    assert str(refused.value).startswith("helm-build.json:\n")
    return [(r.code, r.where) for r in refused.value.refusals]


# The declared build


def test_the_declared_build_is_read() -> None:
    assert PackingBuild.parse(json.dumps(DECLARED).encode()) == BUILD


def test_a_build_with_another_key_or_one_missing_is_refused_naming_each() -> None:
    document = {**DECLARED, "image": IMAGE}
    del document["go"]

    assert sorted(_refused(json.dumps(document).encode())) == [
        ("missing-field", "go"), ("unknown-field", "image")]


@pytest.mark.parametrize(("key", "value"), [
    ("version", "4.3.3"), ("version", 4), ("commit", "7dd2eb88"), ("commit", DECLARED["commit"] + "\n"),
    ("tree", "modified"), ("go", "1.27.5"), ("go", ""),
])
def test_a_value_no_build_reports_is_refused(key: str, value: object) -> None:
    assert _refused(json.dumps({**DECLARED, key: value}).encode()) == [("value", key)]


@pytest.mark.parametrize(("data", "refusal"), [
    (b"\xff", ("not-json", "document")),
    (b"{", ("not-json", "document")),
    (b"[]", ("value", "document")),
    (b'{"version": "v1.0.0", "version": "v1.0.1"}', ("repeated-key", "version")),
])
def test_a_document_that_is_no_build_is_refused_alone(data: bytes, refusal: tuple[str, str]) -> None:
    assert _refused(data) == [refusal]


# The build check


def test_the_declared_build_passes_and_the_kube_client_is_ignored() -> None:
    assert check_report(_report(), BUILD) == []
    assert check_report(_report(KubeClientVersion="v1.30"), BUILD) == []
    assert check_report(_report().rstrip("\n"), BUILD) == []


def test_an_image_reports_another_commit() -> None:
    (refusal,) = check_report(_report(GitCommit="bec5b06ed841fe5269972d864d5177944fd5970f"), BUILD)

    assert (refusal.code, refusal.where) == ("build-differs", "GitCommit")
    assert "bec5b06ed841fe5269972d864d5177944fd5970f" in refusal.message


def test_each_differing_field_is_refused_naming_it() -> None:
    report = _report(Version="v4.3.0", GitTreeState="dirty", GoVersion="go1.27.1")

    assert [(r.code, r.where) for r in check_report(report, BUILD)] == [
        ("build-differs", "Version"), ("build-differs", "GitTreeState"),
        ("build-differs", "GoVersion")]


def test_a_field_the_report_does_not_state_is_refused_naming_it() -> None:
    report = 'version.BuildInfo{Version:"v4.3.3-pr32670", GitTreeState:"clean", GoVersion:"go1.27.5"}'

    assert [(r.code, r.where) for r in check_report(report, BUILD)] == [
        ("build-differs", "GitCommit")]


@pytest.mark.parametrize("report", [
    "",
    "v4.3.3-pr32670+g7dd2eb8\n",
    "version.BuildInfo{}\n",
    _report() + "\n",
    "WARNING: something\n" + _report(),
    _report().replace(", ", ","),
    _report().replace('GoVersion:"go1.27.5"', 'GoVersion:"go1.27.5", GoVersion:"go1.27.5"'),
])
def test_a_report_that_cannot_be_read_is_refused(report: str) -> None:
    assert [(r.code, r.where) for r in check_report(report, BUILD)] == [("report", "report")]


# The image and the exact `docker run`


@pytest.mark.parametrize("image", [
    "registry.example/helm-pack:v4.3.3",
    "registry.example/helm-pack@sha256:" + "1" * 63,
    "registry.example/helm-pack@sha256:" + "A" * 64,
    "registry.example/helm-pack@sha256:" + "1" * 64 + "\n",
    "-v@sha256:" + "1" * 64,
    "",
])
def test_an_image_not_named_by_its_digest_is_refused(image: str) -> None:
    assert [(r.code, r.where) for r in check_image(image)] == [("image-digest", "image")]


def test_an_image_named_by_its_digest_passes() -> None:
    assert check_image(IMAGE) == []
    assert check_image("registry.example:5000/a/helm-pack:v4@sha256:" + "1" * 64) == []


def test_a_committed_build_is_packed_by_the_exact_docker_run() -> None:
    assert pack_arguments(image=IMAGE, chart_dir=CHART, out_dir=OUT, uid=1000, gid=1001) == [
        "docker", "run", "--rm", "--user", "1000:1001", "-e", "HOME=/tmp",
        "-e", "SOURCE_DATE_EPOCH=0", "-v", "/work/helm:/chart:ro", "-v", "/work/out:/out",
        IMAGE, "package", "/chart", "-d", "/out"]


def test_an_uncommitted_build_is_packed_under_its_version() -> None:
    argv = pack_arguments(image=IMAGE, chart_dir=CHART, out_dir=OUT, uid=0, gid=0,
                          version="0.9.0-dirty.g97f39de5e")

    assert argv[-2:] == ["--version", "0.9.0-dirty.g97f39de5e"]


def test_the_image_reference_is_followed_by_no_helm() -> None:
    argv = pack_arguments(image=IMAGE, chart_dir=CHART, out_dir=OUT, uid=0, gid=0)

    # The image's entrypoint is helm, so the image is followed by Helm's own command.
    assert argv[argv.index(IMAGE) + 1] == "package"
    assert "helm" not in argv


def test_an_image_is_named_by_a_tag() -> None:
    with pytest.raises(PackingRefused) as refused:
        pack_arguments(image="registry.example/helm-pack:v4.3.3", chart_dir=CHART, out_dir=OUT,
                       uid=0, gid=0)

    assert [(r.code, r.where) for r in refused.value.refusals] == [("image-digest", "image")]


def test_every_problem_of_a_packing_is_refused_at_once() -> None:
    with pytest.raises(PackingRefused) as refused:
        pack_arguments(image="helm-pack", chart_dir=PurePosixPath("helm"),
                       out_dir=PurePosixPath("/work/a:b"), uid=0, gid=0, version="0.9.0")

    assert [(r.code, r.where) for r in refused.value.refusals] == [
        ("image-digest", "image"), ("path", "chart_dir"), ("path", "out_dir"),
        ("version", "version")]
