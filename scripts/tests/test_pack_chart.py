"""`make pack-chart`: the chart packed only by the declared packing build.

The script's refusals are unit tests through its seams, a runner standing in for
Docker and the answer of what Git ignores. The targets are read by a Makefile dry
run, and the root Makefile's recipes by their text. The packing's real `docker run` path is external-process integration with
Docker, against a stand-in packing image (`helm_pack_stand_in.Dockerfile`, the
public Helm `.helm-version` pins) pushed to a registry container the test starts,
so it is named by its digest as the deployer's image is. It skips without Docker,
except under `HELM_PACK_REQUIRED=1`, which CI's packaging job sets, where a skip is
a failure. It checks the packing's mounts, user and version; the stand-in is no
packing build, so nothing here checks that packing is deterministic.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import tarfile
import threading
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import pytest

import pack_chart
from release_bom import PackingBuild, PackingRefused, pack, read_chart_package
from release_components import DECLARATION_PATH, REPO_ROOT

IMAGE = "registry.example/helm-pack@sha256:" + "1" * 64
DECLARED = {"version": "v4.3.3-pr32670", "commit": "7dd2eb882911afb029c0145f6c01d257f40f8511",
            "tree": "clean", "go": "go1.27.5"}
REPORT = ('version.BuildInfo{Version:"v4.3.3-pr32670", '
          'GitCommit:"7dd2eb882911afb029c0145f6c01d257f40f8511", GitTreeState:"clean", '
          'GoVersion:"go1.27.5", KubeClientVersion:"v1.37"}\n')
STAND_IN = Path(__file__).with_name("helm_pack_stand_in.Dockerfile")
# The registry the stand-in is pushed to, so that it is named by its digest.
REGISTRY_IMAGE = ("registry@sha256:"
                  "a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373")


def _package_bytes(name: str = "arkhai-node-operator", version: str = "0.10.0",
                   extra: Sequence[str] = ()) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        files = [(f"{name}/Chart.yaml", f"apiVersion: v2\nname: {name}\nversion: {version}\n"),
                 *((f"{name}/{path}", "x\n") for path in extra)]
        for path, text in files:
            data = text.encode("utf-8")
            info = tarfile.TarInfo(path)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


class Docker:
    """Answers `version` with `report`, and `package` by writing a package into the
    directory mounted at `/out`; records every command."""

    def __init__(self, report: str = REPORT, package: bytes = b""):
        self.report, self.package = report, package or _package_bytes()
        self.calls: list[list[str]] = []

    def __call__(self, argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        argv = list(argv)
        self.calls.append(argv)
        if argv[-1] == "version":
            return subprocess.CompletedProcess(argv, 0, self.report, "")
        out = next(mount.split(":")[0] for mount in argv if mount.endswith(":/out"))
        (Path(out) / "arkhai-node-operator-0.10.0.tgz").write_bytes(self.package)
        return subprocess.CompletedProcess(argv, 0, "", "")


def _nothing_ignored(_chart_dir: Path):
    return lambda _paths: set()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A checkout holding the release declaration and the chart's packing build."""
    root = tmp_path / "root"
    (root / DECLARATION_PATH).parent.mkdir(parents=True)
    shutil.copyfile(REPO_ROOT / DECLARATION_PATH, root / DECLARATION_PATH)
    (root / "helm").mkdir()
    (root / "helm" / "helm-build.json").write_text(json.dumps(DECLARED) + "\n", "utf-8")
    return root


def _run(root: Path, dist: Path, *, image: str = IMAGE, docker: Docker | None = None,
         ignored=_nothing_ignored, capsys) -> tuple[int, str, str]:
    code = pack_chart.main(["--image", image, "--dist-dir", str(dist)], root=root,
                           runner=docker or Docker(), ignored=ignored)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


# The script's refusals, through its seams


@pytest.mark.parametrize("image", ["", "registry.example/helm-pack:v4.3.3"])
def test_an_absent_image_or_one_with_no_digest_is_refused_before_anything_else(
        tmp_path: Path, capsys, image: str) -> None:
    docker = Docker()
    # A root holding nothing: the image is refused before the declaration or the
    # packing build is read.
    code, out, err = _run(tmp_path, tmp_path / "dist", image=image, docker=docker,
                          capsys=capsys)

    assert (code, out) == (1, "")
    assert err.startswith("pack-chart: HELM_PACK_IMAGE: ") and err.endswith("(image-digest)\n")
    assert docker.calls == []
    assert not (tmp_path / "dist").exists()


def test_a_missing_packing_build_is_refused_naming_it(root: Path, tmp_path: Path, capsys) -> None:
    (root / "helm" / "helm-build.json").unlink()
    docker = Docker()

    code, _out, err = _run(root, tmp_path / "dist", docker=docker, capsys=capsys)

    assert code == 1 and "helm/helm-build.json is missing" in err
    assert docker.calls == []


def test_a_packing_build_with_another_key_is_refused_naming_it(
        root: Path, tmp_path: Path, capsys) -> None:
    (root / "helm" / "helm-build.json").write_text(
        json.dumps({**DECLARED, "image": IMAGE}), "utf-8")
    docker = Docker()

    code, _out, err = _run(root, tmp_path / "dist", docker=docker, capsys=capsys)

    assert code == 1
    assert err == ("pack-chart: helm/helm-build.json:\n"
                   "  image: is no field of a packing build (unknown-field)\n")
    assert docker.calls == []


def test_an_image_reporting_another_commit_packs_nothing(
        root: Path, tmp_path: Path, capsys) -> None:
    docker = Docker(report=REPORT.replace("7dd2eb88", "bec5b06e"))
    dist = tmp_path / "dist"

    code, out, err = _run(root, dist, docker=docker, capsys=capsys)

    assert (code, out) == (1, "")
    assert "  GitCommit: is bec5b06e" in err and err.endswith("(build-differs)\n")
    assert [call[-1] for call in docker.calls] == ["version"]
    assert list(dist.iterdir()) == []


def test_a_package_storing_a_path_git_ignores_never_reaches_the_directory(
        root: Path, tmp_path: Path, capsys) -> None:
    docker = Docker(package=_package_bytes(extra=["Chart.lock"]))
    dist = tmp_path / "dist"

    code, _out, err = _run(root, dist, docker=docker,
                           ignored=lambda _chart_dir: lambda paths: set(paths) & {"Chart.lock"},
                           capsys=capsys)

    assert code == 1 and err.rstrip().endswith("keep them out of the package: Chart.lock")
    assert list(dist.iterdir()) == []


def test_the_package_replaces_its_name_in_the_directory_and_is_printed_with_its_sha256(
        root: Path, tmp_path: Path, capsys) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "arkhai-node-operator-0.10.0.tgz").write_bytes(b"an earlier package")
    docker = Docker()

    code, out, err = _run(root, dist, docker=docker, capsys=capsys)

    package = dist.resolve() / "arkhai-node-operator-0.10.0.tgz"
    assert (code, err) == (0, "")
    assert out == (f"OK: packed arkhai-node-operator 0.10.0 to {package}, SHA-256 "
                   f"{hashlib.sha256(docker.package).hexdigest()}\n")
    assert package.read_bytes() == docker.package
    assert list(dist.iterdir()) == [package]
    assert docker.calls[1][docker.calls[1].index("-v") + 1] == f"{root / 'helm'}:/chart:ro"


# The targets, read by a Makefile dry run


def _make_n(*arguments: str) -> list[str]:
    environment = {key: value for key, value in os.environ.items()
                   if key not in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL",
                                  "HELM_PACK_IMAGE")}
    return subprocess.run(["make", "-n", "--no-print-directory", "-C", str(REPO_ROOT),
                           *arguments], capture_output=True, text=True, check=True,
                          env=environment).stdout.splitlines()


def test_the_chart_target_packs_through_the_script() -> None:
    assert _make_n("pack-chart", f"HELM_PACK_IMAGE={IMAGE}") == [
        f'python3 scripts/pack_chart.py --image "{IMAGE}" --dist-dir "{REPO_ROOT}/.dist"']


_HELM_PACKAGE = re.compile(r"\bhelm\s+package\b")


def test_no_root_recipe_names_a_host_helm_package() -> None:
    recipes = [line for line in (REPO_ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
               if line.startswith("\t")]

    assert [line for line in recipes if _HELM_PACKAGE.search(line)] == []


# The real `docker run` path, against the stand-in packing image


class _DockerFailed(Exception):
    """A Docker command that exited non-zero, with what Docker said."""


def _docker(*args: str) -> str:
    ran = subprocess.run(["docker", *args], capture_output=True, text=True)
    if ran.returncode != 0:
        raise _DockerFailed(f"docker {' '.join(args)} exited {ran.returncode}: "
                            f"{ran.stderr.strip()}")
    return ran.stdout.strip()


def _docker_runs() -> bool:
    return shutil.which("docker") is not None and subprocess.run(
        ["docker", "info"], capture_output=True).returncode == 0


def _registry_listening(container: str) -> None:
    """Return once the registry container logs that it listens, or fail at a bound."""
    logs = subprocess.Popen(["docker", "logs", "-f", container], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    bound = threading.Timer(120, logs.kill)
    bound.start()
    try:
        assert logs.stdout is not None
        for line in logs.stdout:
            if "listening on" in line:
                return
        pytest.fail(f"the registry container {container} never listened")
    finally:
        bound.cancel()
        logs.kill()
        logs.wait()


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


#: How many ports the registry's start draws before Docker's refusal is the failure.
_PORT_DRAWS = 5


def _start_registry(docker: Callable[..., str] = _docker,
                    free_port: Callable[[], int] = _free_port) -> tuple[str, str]:
    """A registry container started on a free port of this host: its address and
    its container.

    The daemon pushes from where it runs, which under Docker Desktop is not the
    host: the registry listens on the port it is published on, so the address is
    one wherever the daemon runs. That daemon's host may reserve a port that is
    free here, which Docker refuses to publish, so another is drawn."""
    for left in reversed(range(_PORT_DRAWS)):
        port = free_port()
        address = f"127.0.0.1:{port}"
        try:
            return address, docker("run", "-d", "--rm", "-e",
                                   f"REGISTRY_HTTP_ADDR=0.0.0.0:{port}",
                                   "-p", f"{address}:{port}", REGISTRY_IMAGE)
        except _DockerFailed as failed:
            if left == 0 or "ports are not available" not in str(failed):
                raise
    raise AssertionError("unreachable: the last draw returns or raises")


def _refusing(message: str, times: int) -> Callable[..., str]:
    """A Docker that refuses its first ``times`` commands with ``message``."""
    left = [times]

    def docker(*args: str) -> str:
        if left[0]:
            left[0] -= 1
            raise _DockerFailed(f"docker {' '.join(args)} exited 125: {message}")
        return f"container for {args[args.index('-p') + 1]}"
    return docker


_UNAVAILABLE = ("ports are not available: exposing port TCP 127.0.0.1:50001 -> 127.0.0.1:0: "
                "listen tcp 127.0.0.1:50001: bind: access forbidden")


def test_the_registry_draws_another_port_when_docker_cannot_publish_one() -> None:
    ports = iter([50001, 50002])

    assert _start_registry(_refusing(_UNAVAILABLE, 1), lambda: next(ports)) == (
        "127.0.0.1:50002", "container for 127.0.0.1:50002:50002")


@pytest.mark.parametrize(("message", "draws"), [
    (_UNAVAILABLE, _PORT_DRAWS), ("no space left on device", 1),
], ids=["every port refused", "another failure"])
def test_the_registrys_start_fails_with_dockers_message(message: str, draws: int) -> None:
    drawn: list[int] = []

    def free_port() -> int:
        drawn.append(50000 + len(drawn))
        return drawn[-1]

    with pytest.raises(_DockerFailed, match=re.escape(message)):
        _start_registry(_refusing(message, _PORT_DRAWS), free_port)
    assert len(drawn) == draws


@pytest.fixture(scope="module")
def stand_in(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """The stand-in packing image, named `<ref>@sha256:<digest>` by a registry
    container this starts and stops."""
    if not _docker_runs():
        if os.environ.get("HELM_PACK_REQUIRED") == "1":
            pytest.fail("Docker is not running")
        pytest.skip("Docker is not running")
    pin = (REPO_ROOT / ".helm-version").read_text(encoding="utf-8").strip()
    address, registry = _start_registry()
    tag = None
    try:
        _registry_listening(registry)
        tag = f"{address}/helm-pack-stand-in:test"
        context = tmp_path_factory.mktemp("stand-in-context")
        _docker("build", "-q", "-f", str(STAND_IN), "--build-arg", f"HELM_VERSION={pin}",
                "-t", tag, str(context))
        # The registry takes any push, so this one reads no stored credential: with the
        # developer's own configuration Docker asks its credential helper, which on
        # Docker Desktop under WSL is a Windows program that at times never answers.
        # An empty configuration names no context either, so the daemon is given.
        daemon = _docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
        _docker("--config", str(tmp_path_factory.mktemp("docker-config")), "--host", daemon,
                "push", "-q", tag)
        digests = json.loads(_docker("image", "inspect", "--format", "{{json .RepoDigests}}",
                                     tag))
        (named,) = [digest for digest in digests if digest.startswith(f"{address}/")]
        yield named
    finally:
        if tag is not None:
            subprocess.run(["docker", "image", "rm", "-f", tag], capture_output=True)
        subprocess.run(["docker", "stop", registry], capture_output=True)


def _stand_in_build(image: str, **changed: str) -> PackingBuild:
    """The build the stand-in reports, read from its report here rather than by the
    build check under test, and changed where asked."""
    report = _docker("run", "--rm", image, "version")
    fields = dict(re.findall(r'(\w+):"([^"]*)"', report))
    assert fields["Version"] == (REPO_ROOT / ".helm-version").read_text("utf-8").strip()
    return PackingBuild(**{"version": fields["Version"], "commit": fields["GitCommit"],
                           "tree": fields["GitTreeState"], "go": fields["GoVersion"],
                           **changed})


# The stand-in's tests share one process, so a parallel run starts its registry and
# builds its image once rather than once in each process.
STAND_IN_PROCESS = pytest.mark.xdist_group("pack-chart-stand-in")


def _chart(tmp_path: Path) -> Path:
    chart = tmp_path / "chart"
    (chart / "templates").mkdir(parents=True)
    (chart / "Chart.yaml").write_text("apiVersion: v2\nname: stand-in-chart\nversion: 0.1.0\n",
                                      "utf-8")
    (chart / "templates" / "configmap.yaml").write_text(
        "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: stand-in\n", "utf-8")
    return chart


@STAND_IN_PROCESS
def test_the_stand_in_packs_through_the_mount_as_the_caller(stand_in: str, tmp_path: Path) -> None:
    package = pack(_stand_in_build(stand_in), image=stand_in, chart_dir=_chart(tmp_path),
                   out_dir=tmp_path / "out")

    assert package == (tmp_path / "out").resolve() / "stand-in-chart-0.1.0.tgz"
    assert (package.stat().st_uid, package.stat().st_gid) == (os.getuid(), os.getgid())
    chart = read_chart_package(package, ignored=lambda _paths: set())
    assert (chart.name, chart.version) == ("stand-in-chart", "0.1.0")
    assert "stand-in-chart/templates/configmap.yaml" in chart.members


@STAND_IN_PROCESS
def test_the_stand_in_packs_a_dirty_build_under_its_version(stand_in: str, tmp_path: Path) -> None:
    package = pack(_stand_in_build(stand_in), image=stand_in, chart_dir=_chart(tmp_path),
                   out_dir=tmp_path / "out", version="0.1.0-dirty.g97f39de5e")

    assert package.name == "stand-in-chart-0.1.0-dirty.g97f39de5e.tgz"
    chart = read_chart_package(package, ignored=lambda _paths: set())
    assert chart.version == "0.1.0-dirty.g97f39de5e"


@STAND_IN_PROCESS
def test_the_stand_in_is_refused_against_a_build_it_does_not_report(
        stand_in: str, tmp_path: Path) -> None:
    build = _stand_in_build(stand_in, commit="7dd2eb882911afb029c0145f6c01d257f40f8511")

    with pytest.raises(PackingRefused) as refused:
        pack(build, image=stand_in, chart_dir=_chart(tmp_path), out_dir=tmp_path / "out")

    assert [(r.code, r.where) for r in refused.value.refusals] == [("build-differs", "GitCommit")]
    assert not (tmp_path / "out").exists()
