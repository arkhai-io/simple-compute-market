"""Tests for the build and Helm targets a change's validation runs under its own names.

The build targets append `IMAGE_SUFFIX` to every image tag they write, and every
`helm/Makefile` target that takes `NAMESPACE=` also takes `CHANGE=`. Each is read
through `make -n`, which prints a target's commands without running them; the
helper scripts behind `forward`, `unforward`, `resume`, and `topology-secrets` run
for real against fake `kubectl`, `helm`, and `cast` executables on `PATH`, the
process boundary they wrap. The local release's committed values are also held to
the lanes' profile where both state the mediation double's recommendation.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import tomllib
from pathlib import Path
from typing import Sequence

import pytest
import yaml

import change_namespace

REPO_ROOT = Path(__file__).resolve().parents[2]
HELM = REPO_ROOT / "helm"
SUFFIX = "-pilot"
NAMESPACE = "validate-pilot"
# A docker build's `-t <tag>` or a `docker tag <source> <tag>`.
_TAGS = re.compile(r"docker build .*?-t (\S+)|docker tag \S+ (\S+)")


def _environment(path: Path | None = None) -> dict[str, str]:
    # A make that ran these tests passes its command-line variables, CHANGE among
    # them, down through MAKEFLAGS; none of them may reach the targets read here.
    env = {key: value for key, value in os.environ.items()
           if key not in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL", "CHANGE",
                          "IMAGE_SUFFIX", "NAMESPACE")}
    if path is not None:
        env["PATH"] = f"{path}:{env['PATH']}"
    return env


def _make_n(*arguments: str, directory: Path = REPO_ROOT) -> str:
    return subprocess.run(["make", "-n", "--no-print-directory", "-C", str(directory),
                           *arguments], capture_output=True, text=True, check=True,
                          env=_environment()).stdout


def _tags(commands: str) -> list[str]:
    joined = re.sub(r"\\\n\s*", " ", commands)
    return [build or tag for build, tag in _TAGS.findall(joined)]


# --- IMAGE_SUFFIX ---------------------------------------------------------------

ROOT_IMAGE_TARGETS = {
    "build-apicredits-service": ["arkhai:apicredits-service"],
    "build-apicredits-storefront": ["arkhai:apicredits-storefront"],
    "build-apicredits-sample-app": ["arkhai:apicredits-sample-app"],
    # The lane doubles, built through tools/Makefile.
    "build-tools": ["arkhai:payments-lane-double", "arkhai:mediation-lane-double",
                    "arkhai:account-lane-double"],
}
# Each subproject's image target, and the root target that delegates to it.
SUBPROJECT_IMAGE_TARGETS = {
    "core/registry": ("build-images", "build-registry", "arkhai:registry"),
    "domains/vms/storefront": ("build-images", "build-storefront", "arkhai:storefront"),
    "provisioning/compute/service": ("build-image", "build-provisioning",
                                     "arkhai:compute-provisioning"),
    "dev-env": ("build-images", "build-dev-env", "arkhai:dev-env"),
    "e2e-tests": ("build-images", "build-test-image", "arkhai:e2e-tests"),
}


@pytest.mark.parametrize("target", sorted(ROOT_IMAGE_TARGETS))
def test_a_root_image_target_appends_the_suffix(target: str) -> None:
    assert _tags(_make_n(target)) == ROOT_IMAGE_TARGETS[target]
    assert _tags(_make_n(target, f"IMAGE_SUFFIX={SUFFIX}")) == [
        tag + SUFFIX for tag in ROOT_IMAGE_TARGETS[target]]


@pytest.mark.parametrize("project", sorted(SUBPROJECT_IMAGE_TARGETS))
def test_a_subproject_image_target_appends_the_suffix_to_every_tag(project: str) -> None:
    target, _, image = SUBPROJECT_IMAGE_TARGETS[project]

    bare = _tags(_make_n(target, directory=REPO_ROOT / project))
    suffixed = _tags(_make_n(target, f"IMAGE_SUFFIX={SUFFIX}", directory=REPO_ROOT / project))

    # A bare build tags the image, then the same image with its commit; a
    # suffixed build tags it per change alone.
    assert len(bare) == 2 and bare[0] == image
    assert re.fullmatch(re.escape(image) + r"-[0-9a-f]+", bare[1])
    assert suffixed == [image + SUFFIX]


def _commit() -> str:
    """The suffix of a bare build's commit tag, as the Makefiles derive it."""
    return subprocess.run(["git", "rev-parse", "--short=9", "HEAD"], cwd=REPO_ROOT,
                          capture_output=True, text=True, check=True).stdout.strip()


@pytest.mark.parametrize("target, image", [
    ("build-frp-grant-admission", "arkhai:frp-grant-admission"),
    ("build-bare-metal-storefront", "arkhai:bare-metal-storefront"),
])
def test_a_release_image_the_root_builds_is_tagged_with_its_commit_unless_suffixed(
        target: str, image: str) -> None:
    # The root builds these release images itself, and an unsuffixed build tags
    # each with its commit beside its bare tag.
    assert _tags(_make_n(target)) == [image, f"{image}-{_commit()}"]
    assert _tags(_make_n(target, f"IMAGE_SUFFIX={SUFFIX}")) == [image + SUFFIX]


@pytest.mark.parametrize("project", sorted(SUBPROJECT_IMAGE_TARGETS))
def test_the_root_target_passes_the_suffix_to_its_subproject(project: str) -> None:
    _, root_target, _ = SUBPROJECT_IMAGE_TARGETS[project]

    assert f"cd {project} && make build IMAGE_SUFFIX={SUFFIX}" in _make_n(
        root_target, f"IMAGE_SUFFIX={SUFFIX}")
    assert f"cd {project} && make build IMAGE_SUFFIX=" in _make_n(root_target)


# The aggregate targets and the subprojects each delegates an image to.
AGGREGATE_TARGETS = {
    "build": ("core/registry", "domains/vms/storefront", "provisioning/compute/service"),
    "build-dev": tuple(SUBPROJECT_IMAGE_TARGETS),
    "build-seller": ("domains/vms/storefront", "provisioning/compute/service"),
}


@pytest.mark.parametrize("target", sorted(AGGREGATE_TARGETS))
def test_an_aggregate_target_suffixes_its_own_images_and_passes_the_suffix_down(
        target: str) -> None:
    # `make -n` prints the subprojects' `cd <project> && make build` without running
    # it, so the tags read here are the root targets' own; the subprojects' are
    # the tests above.
    bare = _make_n(target)
    suffixed = _make_n(target, f"IMAGE_SUFFIX={SUFFIX}")
    # A bare build may also tag an image with its commit; a suffixed build tags
    # each image per change alone.
    images = [tag for tag in _tags(bare) if not tag.endswith(f"-{_commit()}")]

    assert images and not any(tag.endswith(SUFFIX) for tag in _tags(bare))
    assert _tags(suffixed) == [tag + SUFFIX for tag in images]
    for project in AGGREGATE_TARGETS[target]:
        assert f"cd {project} && make build IMAGE_SUFFIX={SUFFIX}" in suffixed
        assert f"cd {project} && make build IMAGE_SUFFIX=\n" in bare + "\n"


def test_teardowns_image_list_is_every_image_a_changes_validation_build_tags() -> None:
    # Validation builds with `make build-dev`: its own images, and each subproject's
    # it delegates to, whose recipes `make -n` prints rather than runs.
    commands = _make_n("build-dev", f"IMAGE_SUFFIX={SUFFIX}")
    built = _tags(commands)
    for project in re.findall(rf"cd (\S+) && make build IMAGE_SUFFIX={SUFFIX}", commands):
        built += _tags(_make_n("build", f"IMAGE_SUFFIX={SUFFIX}", directory=REPO_ROOT / project))

    assert sorted(set(built)) == change_namespace.change_images(SUFFIX[1:])


def test_the_storefronts_uncached_build_appends_the_suffix() -> None:
    project = REPO_ROOT / "domains/vms/storefront"

    assert _tags(_make_n("build-no-cache", f"IMAGE_SUFFIX={SUFFIX}", directory=project)) == [
        "arkhai:storefront" + SUFFIX]


# --- CHANGE= in helm/Makefile ---------------------------------------------------

def _helm_setting(name: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["make", "-s", "--no-print-directory", "-C", str(HELM), "--eval",
                           "print-%: ; @echo $($*)", f"print-{name}", *arguments],
                          capture_output=True, text=True, env=_environment())


def test_change_derives_the_namespace_and_none_means_default() -> None:
    assert _helm_setting("NAMESPACE", "CHANGE=pilot").stdout == f"{NAMESPACE}\n"
    assert _helm_setting("NAMESPACE").stdout == "default\n"


def test_a_change_and_a_namespace_together_are_refused() -> None:
    refused = _helm_setting("NAMESPACE", "CHANGE=pilot", "NAMESPACE=other")

    assert refused.returncode != 0 and "not both" in refused.stderr


def test_a_change_with_no_namespace_is_refused() -> None:
    refused = _helm_setting("NAMESPACE", "CHANGE=Not_A_Change")

    assert refused.returncode != 0 and "names no validation namespace" in refused.stderr


@pytest.mark.parametrize("arguments", [
    ["template"], ["template-module", "MODULE=dev-env"], ["deploy"], ["deploy-local"],
    ["undeploy"], ["check-local-secrets"], ["test"], ["test-module", "MODULE=registry"],
    ["topology-up"], ["topology-down"], ["topology-check"], ["forward"], ["resume"],
])
def test_every_namespaced_target_takes_a_change(arguments: list[str]) -> None:
    commands = _make_n(*arguments, "CHANGE=pilot", directory=HELM)

    assert f"--namespace {NAMESPACE}" in commands or f'NAMESPACE="{NAMESPACE}"' in commands
    assert not re.search(r"""(--namespace |NAMESPACE=["']?)default\b""", commands)


def test_topology_secrets_runs_for_the_changes_namespace() -> None:
    commands = _make_n("topology-secrets", "CHANGE=pilot", directory=HELM)

    assert f'NAMESPACE="{NAMESPACE}"' in commands
    assert not re.search(r"""(--namespace |NAMESPACE=["']?)default\b""", commands)


# --- the scripts behind the targets ---------------------------------------------

def _executable(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text("#!/bin/sh\n" + body, "utf-8")
    path.chmod(0o755)


def _fake_kubectl(bin_dir: Path, log: Path, *, refuse_ports: Sequence[int] = (),
                  namespaces: str = "", secrets: Path | None = None) -> None:
    refusals = "".join(
        f'case "$*" in *" {port}:{port}"*) '
        f'echo "Unable to listen on port {port}: bind: address already in use" >&2; '
        "exit 1;; esac\n" for port in refuse_ports)
    # With `secrets`, each `create secret generic <name> --from-file=<key>=<file>`
    # copies its file to <secrets>/<name>/<key>, so a test reads what the Secret
    # would hold after the caller's own files are gone.
    copies = "" if secrets is None else f"""if [ "$1 $2" = "create secret" ]; then
  mkdir -p "{secrets}/$4"
  for argument in "$@"; do
    case "$argument" in --from-file=*) source="${{argument#--from-file=}}"
      cp "${{source#*=}}" "{secrets}/$4/${{source%%=*}}";; esac
  done
fi
"""
    # A forward that listens takes a second to exit once signalled, as a real one
    # closing its connections may, so a stop that did not wait would find it alive.
    _executable(bin_dir, "kubectl", f"""echo "$*" >> {log}
{refusals}{copies}case "$1" in
  port-forward) echo $$ >> {log}.pids; echo "Forwarding from 127.0.0.1:$5"
    trap 'sleep 1; kill $!; exit 0' TERM; sleep 60 & wait;;
  get) case " {namespaces} " in *" $3 "*) exit 0;; esac; exit 1;;
  apply) cat > /dev/null; exit 0;;
  create) [ "$2" = secret ] && echo "kind: Secret"; exit 0;;
esac
exit 0
""")


def _make(*arguments: str, path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["make", "--no-print-directory", "-C", str(HELM), *arguments],
                          capture_output=True, text=True, env=_environment(path))


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _stop(pids: Sequence[int]) -> None:
    for pid in pids:
        if _alive(pid):
            os.kill(pid, signal.SIGKILL)


def test_forward_forwards_the_changes_namespace_and_unforward_waits_for_it(
        tmp_path: Path) -> None:
    log, pid_file = tmp_path / "kubectl.log", tmp_path / "forwards.pids"
    _fake_kubectl(tmp_path, log)

    started = _make("forward", "CHANGE=pilot", f"FORWARD_PID_FILE={pid_file}", path=tmp_path)
    pids = [int(pid) for pid in pid_file.read_text().split()]
    try:
        assert started.returncode == 0, started.stderr
        assert len(pids) == 4 and all(_alive(pid) for pid in pids)
        forwarded = log.read_text().splitlines()
        assert all(f"--namespace {NAMESPACE}" in line for line in forwarded)
        assert {line.split()[-1] for line in forwarded} == {
            "8545:8545", "8080:8080", "8001:8001", "8081:8081"}

        stopped = _make("unforward", f"FORWARD_PID_FILE={pid_file}", path=tmp_path)

        assert stopped.returncode == 0, stopped.stderr
        assert not pid_file.exists()
        assert not any(_alive(pid) for pid in pids)
    finally:
        _stop(pids)


def test_forwards_whose_ports_are_held_are_named_and_the_others_stopped(
        tmp_path: Path) -> None:
    log, pid_file = tmp_path / "kubectl.log", tmp_path / "forwards.pids"
    _fake_kubectl(tmp_path, log, refuse_ports=(8080, 8001))

    started = _make("forward", "CHANGE=pilot", f"FORWARD_PID_FILE={pid_file}", path=tmp_path)

    # The two forwards that listened, which the failure stops.
    listened = [int(pid) for pid in Path(f"{log}.pids").read_text().split()]
    try:
        assert started.returncode != 0
        for port in (8080, 8001):
            assert (f"port {port}: Unable to listen on port {port}: bind: address already "
                    "in use") in started.stderr
        assert not pid_file.exists()
        assert len(listened) == 2
        assert not any(_alive(pid) for pid in listened)
    finally:
        _stop(listened)


def test_unforward_fails_over_a_forward_that_outlives_it_and_keeps_its_process(
        tmp_path: Path) -> None:
    pid_file = tmp_path / "forwards.pids"
    stubborn = subprocess.Popen(["sh", "-c", "trap '' TERM; while :; do sleep 0.1; done"])
    pid_file.write_text(f"{stubborn.pid}\n", "utf-8")
    try:
        stopped = subprocess.run(
            ["make", "--no-print-directory", "-C", str(HELM), "unforward",
             f"FORWARD_PID_FILE={pid_file}"],
            capture_output=True, text=True, env={**_environment(), "WAIT_SECONDS": "1"})

        assert stopped.returncode != 0
        assert f"process(es) {stubborn.pid} still running 1s after being stopped" in (
            stopped.stderr)
        assert pid_file.read_text().split() == [str(stubborn.pid)]
    finally:
        stubborn.kill()
        stubborn.wait()


RELEASE_ONE = """\
---
# Source: arkhai-node-operator/charts/registry/templates/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: arkhai-node-operator-registry
  labels:
    app.kubernetes.io/name: registry
spec:
  replicas: 1
  template:
    spec:
      containers:
        - name: registry
---
# Source: arkhai-node-operator/charts/storefront/templates/service.yaml
apiVersion: v1
kind: Service
metadata:
  name: arkhai-node-operator-storefront-bob
spec:
  ports:
    - port: 8001
"""
RELEASE_TWO = """\
---
# Source: arkhai-node-operator/charts/example/templates/statefulset.yaml
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: "arkhai-bare-metal-seller-example"
spec:
  replicas: 2
"""


def _fake_helm(bin_dir: Path, manifests: dict[str, str]) -> Path:
    log = bin_dir / "helm.log"
    for release, manifest in manifests.items():
        (bin_dir / f"{release}.yaml").write_text(manifest, "utf-8")
    _executable(bin_dir, "helm", f"""echo "$*" >> {log}
case "$1" in
  list) printf '%s\\n' {' '.join(manifests)};;
  get) cat {bin_dir}/"$3".yaml;;
esac
""")
    return log


def test_resume_restores_the_replica_counts_every_release_states(tmp_path: Path) -> None:
    log = tmp_path / "kubectl.log"
    _fake_kubectl(tmp_path, log)
    helm_log = _fake_helm(tmp_path, {"arkhai-node-operator": RELEASE_ONE,
                                     "arkhai-bare-metal-seller": RELEASE_TWO})

    resumed = _make("resume", "CHANGE=pilot", path=tmp_path)

    assert resumed.returncode == 0, resumed.stderr
    assert helm_log.read_text().splitlines() == [
        f"list --namespace {NAMESPACE} --short",
        f"get manifest arkhai-node-operator --namespace {NAMESPACE}",
        f"get manifest arkhai-bare-metal-seller --namespace {NAMESPACE}",
    ]
    assert log.read_text().splitlines() == [
        f"scale --namespace {NAMESPACE} deployment/arkhai-node-operator-registry --replicas=1",
        f"scale --namespace {NAMESPACE} statefulset/arkhai-bare-metal-seller-example --replicas=2",
    ]


def test_resume_of_named_releases_leaves_the_others(tmp_path: Path) -> None:
    log = tmp_path / "kubectl.log"
    _fake_kubectl(tmp_path, log)
    helm_log = _fake_helm(tmp_path, {"arkhai-node-operator": RELEASE_ONE,
                                     "arkhai-bare-metal-seller": RELEASE_TWO})

    resumed = _make("resume", "CHANGE=pilot", "RESUME_RELEASES=arkhai-node-operator",
                    path=tmp_path)

    assert resumed.returncode == 0, resumed.stderr
    assert helm_log.read_text().splitlines() == [
        f"get manifest arkhai-node-operator --namespace {NAMESPACE}"]
    assert log.read_text().splitlines() == [
        f"scale --namespace {NAMESPACE} deployment/arkhai-node-operator-registry --replicas=1"]


@pytest.mark.parametrize("manifests", [{}, {"arkhai-node-operator": "---\nkind: Service\n"}])
def test_resume_of_a_namespace_stating_no_workloads_fails(tmp_path: Path,
                                                          manifests: dict[str, str]) -> None:
    _fake_kubectl(tmp_path, tmp_path / "kubectl.log")
    _fake_helm(tmp_path, manifests)

    resumed = _make("resume", "CHANGE=pilot", path=tmp_path)

    assert resumed.returncode != 0 and "states Deployment or StatefulSet" in resumed.stderr
    assert not (tmp_path / "kubectl.log").exists()


def _fake_docker(bin_dir: Path, present: Sequence[str], *, refuse: str = "",
                 containers: Sequence[str] = ()) -> Path:
    log = bin_dir / "docker.log"
    _executable(bin_dir, "docker", f"""echo "$*" >> {log}
case "$1 $2" in
  "image inspect") case " {' '.join(present)} " in *" $3 "*) exit 0;; esac; exit 1;;
  "image rm") [ "$3" = "{refuse}" ] && {{ echo "image is in use" >&2; exit 1; }}; exit 0;;
  "ps -aq") [ "$4" = "label=io.kubernetes.pod.namespace={NAMESPACE}" ] && \
    printf '%s\\n' {' '.join(containers)}; exit 0;;
  "rm -f") exit 0;;
esac
exit 1
""")
    return log


def test_teardown_deletes_the_changes_namespace_and_the_images_it_built(
        tmp_path: Path) -> None:
    log = tmp_path / "kubectl.log"
    _fake_kubectl(tmp_path, log)
    present = ["arkhai:storefront-pilot", "arkhai:e2e-tests-pilot"]
    docker_log = _fake_docker(tmp_path, present)

    torn_down = _make("teardown", "CHANGE=pilot", path=tmp_path)

    assert torn_down.returncode == 0, torn_down.stderr
    assert log.read_text().splitlines() == [
        f"delete namespace {NAMESPACE} --context docker-desktop --ignore-not-found --wait"]
    calls = docker_log.read_text().splitlines()
    assert [call for call in calls if call.startswith("image inspect")] == [
        f"image inspect {image}" for image in change_namespace.change_images("pilot")]
    assert [call for call in calls if call.startswith("image rm")] == [
        "image rm arkhai:e2e-tests-pilot", "image rm arkhai:storefront-pilot"]
    assert "arkhai:registry-pilot is not here" in torn_down.stdout


def test_teardown_removes_the_namespaces_exited_containers_before_its_images(
        tmp_path: Path) -> None:
    _fake_kubectl(tmp_path, tmp_path / "kubectl.log")
    docker_log = _fake_docker(tmp_path, ["arkhai:e2e-tests-pilot"],
                              containers=["2883e4628c2f", "5f750490339e"])

    torn_down = _make("teardown", "CHANGE=pilot", path=tmp_path)

    assert torn_down.returncode == 0, torn_down.stderr
    calls = docker_log.read_text().splitlines()
    removed = [call for call in calls if call.startswith(("rm -f", "image rm"))]
    assert removed == ["rm -f 2883e4628c2f", "rm -f 5f750490339e",
                       "image rm arkhai:e2e-tests-pilot"]


def test_teardown_deletes_only_in_the_context_it_is_given(tmp_path: Path) -> None:
    log = tmp_path / "kubectl.log"
    _fake_kubectl(tmp_path, log)
    _fake_docker(tmp_path, [])

    torn_down = _make("teardown", "CHANGE=pilot", "HELM_CONTEXT=elsewhere", path=tmp_path)

    assert torn_down.returncode == 0, torn_down.stderr
    assert log.read_text().splitlines() == [
        f"delete namespace {NAMESPACE} --context elsewhere --ignore-not-found --wait"]


def test_teardown_fails_over_an_image_it_could_not_remove_after_trying_the_rest(
        tmp_path: Path) -> None:
    _fake_kubectl(tmp_path, tmp_path / "kubectl.log")
    present = ["arkhai:dev-env-pilot", "arkhai:storefront-pilot"]
    docker_log = _fake_docker(tmp_path, present, refuse="arkhai:dev-env-pilot")

    torn_down = _make("teardown", "CHANGE=pilot", path=tmp_path)

    assert torn_down.returncode != 0
    assert "image is in use" in torn_down.stderr
    assert "image rm arkhai:storefront-pilot" in docker_log.read_text().splitlines()


def test_teardown_without_a_change_is_refused_and_touches_nothing(tmp_path: Path) -> None:
    _fake_kubectl(tmp_path, tmp_path / "kubectl.log")
    docker_log = _fake_docker(tmp_path, [])

    refused = _make("teardown", path=tmp_path)

    assert refused.returncode != 0 and "teardown needs CHANGE=<change>" in refused.stderr
    assert not (tmp_path / "kubectl.log").exists() and not docker_log.exists()


@pytest.mark.parametrize("exists", [False, True])
def test_topology_secrets_creates_the_namespace_only_when_absent(tmp_path: Path,
                                                                 exists: bool) -> None:
    log = tmp_path / "kubectl.log"
    _fake_kubectl(tmp_path, log, namespaces=NAMESPACE if exists else "")
    # Development values only: cast answers every derivation with Anvil account 0's
    # published key and address, never for a public network.
    _executable(tmp_path, "cast", 'case "$2" in\n'
                "  private-key) echo 0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80;;\n"
                "  address) echo 0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266;;\n"
                "esac\n")

    created = _make("topology-secrets", "CHANGE=pilot", path=tmp_path)

    assert created.returncode == 0, created.stderr
    calls = log.read_text().splitlines()
    assert calls[0] == f"get namespace {NAMESPACE}"
    namespace_created = [call for call in calls if call == f"create namespace {NAMESPACE}"]
    assert namespace_created == ([] if exists else [calls[1]])
    # Each Secret and ConfigMap is rendered and applied in the namespace, and so is
    # the deal test's buyer-profile volume, created when absent.
    secrets = [call for call in calls if call.startswith("create secret")]
    configmaps = [call for call in calls if call.startswith("create configmap")]
    applied = [call for call in calls if call.startswith("apply")]
    assert secrets and len(applied) == len(secrets) + len(configmaps) + 1
    assert [call.split()[2] for call in configmaps] == ["payments-ca-bundle"]
    assert all(f"--namespace {NAMESPACE}" in call for call in secrets + configmaps + applied)
    assert f"get pvc arkhai-buyer-profiles --namespace {NAMESPACE}" in calls


def test_topology_secrets_writes_the_payments_key_into_each_storefronts_overlay(tmp_path: Path) -> None:
    """Each storefront's runtime Secret's overlay states the payments lane
    double's seller token as `[Settlement.arkhai_payments].api_key`, beside its
    wallet key, and no Secret carries the token on its own."""
    stored = tmp_path / "secrets"
    _fake_kubectl(tmp_path, tmp_path / "kubectl.log", namespaces=NAMESPACE, secrets=stored)
    # Development values only: cast answers every derivation with Anvil account 0's
    # published key and address, never for a public network.
    _executable(tmp_path, "cast", 'case "$2" in\n'
                "  private-key) echo 0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80;;\n"
                "  address) echo 0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266;;\n"
                "esac\n")

    created = _make("topology-secrets", "CHANGE=pilot", path=tmp_path)

    assert created.returncode == 0, created.stderr
    with (REPO_ROOT / "tools/payments-lane-double/fixtures/accounts.toml").open("rb") as handle:
        token = tomllib.load(handle)["accounts"]["seller"]["token"]
    for secret in ("arkhai-bob-runtime", "arkhai-bare-metal-storefront-runtime"):
        overlay = tomllib.loads((stored / secret / "storefront.secrets.toml").read_text())
        assert overlay["Settlement"] == {"arkhai_payments": {"api_key": token}}, secret
        assert overlay["Wallet"]["private_key"].startswith("0x"), secret
    holding = {path.parent.name for path in stored.glob("*/*") if token in path.read_text()}
    assert holding == {"arkhai-bob-runtime", "arkhai-bare-metal-storefront-runtime"}


def _cast_answering_account_zero(tmp_path: Path) -> None:
    # Development values only: cast answers every derivation with Anvil account 0's
    # published key and address, never for a public network.
    _executable(tmp_path, "cast", 'case "$2" in\n'
                "  private-key) echo 0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80;;\n"
                "  address) echo 0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266;;\n"
                "esac\n")


def test_topology_secrets_gives_each_storefront_its_compose_custody_keyset(
        tmp_path: Path) -> None:
    """Each storefront's runtime Secret's overlay states the introduction custody
    keyset its committed Compose overlay states, so the local cluster's
    storefronts hold what their Compose stacks do."""
    stored = tmp_path / "secrets"
    _fake_kubectl(tmp_path, tmp_path / "kubectl.log", namespaces=NAMESPACE, secrets=stored)
    _cast_answering_account_zero(tmp_path)

    created = _make("topology-secrets", "CHANGE=pilot", path=tmp_path)

    assert created.returncode == 0, created.stderr
    for secret, committed in (
        ("arkhai-bob-runtime", "bob.storefront.secrets.toml"),
        ("arkhai-bare-metal-storefront-runtime", "bare-metal.storefront.secrets.toml"),
    ):
        with (REPO_ROOT / "dev-env/identities" / committed).open("rb") as handle:
            keyset = tomllib.load(handle)["introduction_custody"]["keyset"]
        overlay = tomllib.loads((stored / secret / "storefront.secrets.toml").read_text())
        assert overlay["introduction_custody"] == {"keyset": keyset}, secret


def test_topology_secrets_refuses_an_overlay_stating_no_custody_keyset(
        tmp_path: Path) -> None:
    """A storefront composing contact exchange refuses to start without a keyset,
    so an overlay stating none is refused before any Secret is written."""
    stored = tmp_path / "secrets"
    _fake_kubectl(tmp_path, tmp_path / "kubectl.log", namespaces=NAMESPACE, secrets=stored)
    _cast_answering_account_zero(tmp_path)
    overlay = tmp_path / "bare-metal.storefront.secrets.toml"
    overlay.write_text("[Wallet]\nprivate_key = \"0x00\"\n")

    refused = _make("topology-secrets", "CHANGE=pilot",
                    f"BARE_METAL_COMPOSE_SECRETS_FILE={overlay}", path=tmp_path)

    assert refused.returncode != 0
    assert "states no [introduction_custody] keyset" in refused.stderr
    assert not list(stored.glob("*/*"))


def test_topology_secrets_gives_the_registry_its_compose_custody_keyset(
        tmp_path: Path) -> None:
    """Release 1's registry's secret profile states, beside its administrator
    key, the introduction custody keyset line the Compose stacks' registries
    layer, and no Secret of its own holds the keyset."""
    stored = tmp_path / "secrets"
    _fake_kubectl(tmp_path, tmp_path / "kubectl.log", namespaces=NAMESPACE, secrets=stored)
    _cast_answering_account_zero(tmp_path)

    created = _make("topology-secrets", "CHANGE=pilot", path=tmp_path)

    assert created.returncode == 0, created.stderr
    (committed,) = [
        line for line in (REPO_ROOT / "dev-env/registry/config-introduction-custody.env").read_text().splitlines()
        if line.startswith("REGISTRY_INTRODUCTION_CUSTODY_KEYSET=")
    ]
    profile = (stored / "arkhai-registry-runtime" / "config-admin.env").read_text().splitlines()
    assert committed in profile
    assert any(line.startswith("REGISTRY_ADMIN_API_KEY=") for line in profile)
    holding = {path.parent.name for path in stored.glob("*/*") if committed in path.read_text()}
    assert holding == {"arkhai-registry-runtime"}


@pytest.mark.parametrize("profile", [
    "# no keyset stated\n",
    "REGISTRY_INTRODUCTION_CUSTODY_KEYSET='not a keyset'\n",
    "REGISTRY_INTRODUCTION_CUSTODY_KEYSET={\"primaryKeyId\":1,\"key\":[{}]}\n",
])
def test_topology_secrets_refuses_a_registry_profile_stating_no_usable_keyset(
        tmp_path: Path, profile: str) -> None:
    """A registry offering RFQs refuses to start without a usable keyset, so a
    profile stating none, one that is not a Tink JSON keyset, or one its dotenv
    reader would not take literally, is refused before any Secret is written."""
    stored = tmp_path / "secrets"
    _fake_kubectl(tmp_path, tmp_path / "kubectl.log", namespaces=NAMESPACE, secrets=stored)
    _cast_answering_account_zero(tmp_path)
    path = tmp_path / "config-introduction-custody.env"
    path.write_text(profile)

    refused = _make("topology-secrets", "CHANGE=pilot",
                    f"REGISTRY_CUSTODY_PROFILE_FILE={path}", path=tmp_path)

    assert refused.returncode != 0
    assert "REGISTRY_INTRODUCTION_CUSTODY_KEYSET" in refused.stderr
    assert not list(stored.glob("*/*"))


def test_topology_secrets_gives_bob_his_compose_dispute_credential(tmp_path: Path) -> None:
    """Bob's runtime overlay states the Compose overlay's dispute credential,
    bound to the mediation double release 1's registry recommends, its
    ca_bundle_path the file the storefront chart mounts his CA bundle as rather
    than the Compose lane's mount; the bare-metal storefront, whose lane carries
    none, gets none."""
    stored = tmp_path / "secrets"
    _fake_kubectl(tmp_path, tmp_path / "kubectl.log", namespaces=NAMESPACE, secrets=stored)
    # Development values only: cast answers every derivation with Anvil account 0's
    # published key and address, never for a public network.
    _executable(tmp_path, "cast", 'case "$2" in\n'
                "  private-key) echo 0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80;;\n"
                "  address) echo 0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266;;\n"
                "esac\n")

    created = _make("topology-secrets", "CHANGE=pilot", path=tmp_path)

    assert created.returncode == 0, created.stderr
    with (REPO_ROOT / "dev-env/identities/bob.storefront.secrets.toml").open("rb") as handle:
        compose = tomllib.load(handle)["DisputeCredential"]
    with (REPO_ROOT / "tools/mediation-lane-double/fixtures/authority.toml").open("rb") as handle:
        authority = tomllib.load(handle)
    bob = tomllib.loads((stored / "arkhai-bob-runtime" / "storefront.secrets.toml").read_text())
    chart_ca_file = re.search(
        r'define "storefront\.caBundleFile" -}}(\S+?){{',
        (HELM / "charts/storefront/templates/_helpers.tpl").read_text(),
    ).group(1)
    (compose_credential,) = compose
    assert compose_credential["ca_bundle_path"] != chart_ca_file
    assert bob["DisputeCredential"] == [compose_credential | {"ca_bundle_path": chart_ca_file}]
    (credential,) = bob["DisputeCredential"]
    assert credential["api_key"]
    assert {key: credential[key] for key in ("interface", "origin", "account", "record_key")} == {
        key: authority[key] for key in ("interface", "origin", "account", "record_key")
    }
    bare_metal = tomllib.loads(
        (stored / "arkhai-bare-metal-storefront-runtime" / "storefront.secrets.toml").read_text()
    )
    assert "DisputeCredential" not in bare_metal


def test_the_local_release_recommends_the_mediation_double_as_every_lane_does() -> None:
    """One recommendation, in the two forms a registry takes it: the Helm values'
    and the lanes' registry profile's, which test_committed_stack_values.py holds
    to the double's fixture."""
    local = yaml.safe_load((HELM / "local-values.yaml").read_text())
    name = "REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES="
    profile = (REPO_ROOT / "dev-env/registry/config-payments-lane.env").read_text()
    (line,) = [line for line in profile.splitlines() if line.startswith(name)]

    recommended = local["registry"]["descriptor"]["recommendedDisputeAuthorities"]

    assert recommended == json.loads(line.removeprefix(name).strip("'"))


def _dotted(document: dict, path: str) -> object:
    value: object = document
    for part in path.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return value


def test_topology_secrets_holds_every_credential_the_helm_lane_time_parties_name(
        tmp_path: Path) -> None:
    """The local release's lane_time parties, passed through the e2e-tests
    chart's config, name their credentials by e2e-secret key; topology-secrets
    writes every key they name, and the registry's administrator key it writes
    there is the one the registry's secret profile gives it."""
    stored = tmp_path / "secrets"
    _fake_kubectl(tmp_path, tmp_path / "kubectl.log", namespaces=NAMESPACE, secrets=stored)
    # Development values only: cast answers every derivation with Anvil account 0's
    # published key and address, never for a public network.
    _executable(tmp_path, "cast", 'case "$2" in\n'
                "  private-key) echo 0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80;;\n"
                "  address) echo 0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266;;\n"
                "esac\n")

    created = _make("topology-secrets", "CHANGE=pilot", path=tmp_path)

    assert created.returncode == 0, created.stderr
    local = yaml.safe_load((HELM / "local-values.yaml").read_text())
    lane_time = local["e2e-tests"]["config"]["lane_time"]
    secret = yaml.safe_load((stored / "arkhai-e2e-credentials" / "config-e2e-secret.yml").read_text())
    # The URLs and pins are named in the shared helm profile, which a render
    # test holds; the credentials are named here.
    named = {path for party in lane_time["parties"].values()
             for key, path in party.items()
             if key.endswith(("_credential_setting", "_key_setting"))}
    assert lane_time["mode"] == "wall"
    assert named == {"seller.admin_credential", "provisioning.admin_credential",
                     "buyer.marketplace_credential", "registry.admin_key"}
    assert all(_dotted(secret, path) for path in named), named
    profile = local["registry"]["secretProfile"]
    admin_env = (stored / profile["secretName"] / f"config-{profile['profile']}.env").read_text()
    assert admin_env.splitlines()[0] == f"REGISTRY_ADMIN_API_KEY={secret['registry']['admin_key']}"


def test_topology_secrets_leaves_a_credential_stating_no_ca_bundle_without_one(
        tmp_path: Path) -> None:
    """Only a ca_bundle_path the Compose overlay states is rewritten: an entry
    trusting the default store keeps doing so."""
    stored = tmp_path / "secrets"
    _fake_kubectl(tmp_path, tmp_path / "kubectl.log", namespaces=NAMESPACE, secrets=stored)
    # Development values only: cast answers every derivation with Anvil account 0's
    # published key and address, never for a public network.
    _executable(tmp_path, "cast", 'case "$2" in\n'
                "  private-key) echo 0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80;;\n"
                "  address) echo 0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266;;\n"
                "esac\n")
    with (REPO_ROOT / "dev-env/identities/bob.storefront.secrets.toml").open("rb") as handle:
        committed = tomllib.load(handle)
    (credential,) = committed["DisputeCredential"]
    without_bundle = {key: value for key, value in credential.items() if key != "ca_bundle_path"}
    overlay = tmp_path / "bob.storefront.secrets.toml"
    # The committed keyset, which the topology refuses an overlay without.
    keyset = committed["introduction_custody"]["keyset"]
    overlay.write_text(
        f"[introduction_custody]\nkeyset = '''{keyset}'''\n\n[[DisputeCredential]]\n"
        + "".join(f'{key} = "{value}"\n' for key, value in without_bundle.items())
    )

    created = _make("topology-secrets", "CHANGE=pilot", f"BOB_COMPOSE_SECRETS_FILE={overlay}",
                    path=tmp_path)

    assert created.returncode == 0, created.stderr
    bob = tomllib.loads((stored / "arkhai-bob-runtime" / "storefront.secrets.toml").read_text())
    assert bob["DisputeCredential"] == [without_bundle]
