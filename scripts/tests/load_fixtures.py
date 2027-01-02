"""A synthetic tree and the processes a load runs, for the load's tests.

`scripts/load.py` runs `git`, `tar`, `make`, `docker`, `helm` and `gcloud` through one
`run` seam, the process boundary it wraps. `Processes` stands in for them over a tree
whose declaration, projects, chart and wheelhouse are real files: the snapshot's
extraction copies the tree but its wheelhouse, the packing writes a real chart
package, the image build answers each image's id and labels, a push
gives each image a repo digest from its id, and the store's listings answer what it
holds. What a load ran is read from the commands it records.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

from load import BUILDS
from wheelhouse_digest import LABEL, wheelhouse_digest

SOURCE = "0123456ab" + "c" * 31
REV9 = SOURCE[:9]
IMAGE = "registry.example/helm-pack@sha256:" + "d" * 64
PACKING_BUILD = {"version": "v4.3.3-pr32670", "commit": "7dd2eb882911afb029c0145f6c01d257f40f8511",
                 "tree": "clean", "go": "go1.27.5"}
REPORT = ('version.BuildInfo{Version:"v4.3.3-pr32670", '
          'GitCommit:"7dd2eb882911afb029c0145f6c01d257f40f8511", GitTreeState:"clean", '
          'GoVersion:"go1.27.5", KubeClientVersion:"v1.35"}\n')
DESTINATION = ["--project", "project", "--location", "region", "--prefix", "prefix",
               "--inventory-bucket", "bucket"]
REGISTRY = "region-docker.pkg.dev/project/prefix-docker"
HELM_REGISTRY = "oci://region-docker.pkg.dev/project/prefix-helm"
DECLARATION = {
    "distributions": [
        {"key": "core", "path": "core", "dist": "arkhai-core"},
        {"key": "core-buyer", "path": "core/buyer", "dist": "arkhai-core-buyer"},
    ],
    "images": [
        {"name": "registry", "local": "registry"},
        {"name": "provisioning", "local": "compute-provisioning"},
        {"name": "frp-grant-admission", "local": "frp-grant-admission"},
    ],
    "chart": {"path": "helm"},
    "binaries": [{"name": "market", "target": "build-market-binary",
                  "path": ".dist/bin/market"}],
    "development_images": [{"name": "dev-env", "local": "dev-env"}],
}
WHEELS = {"arkhai-core": "arkhai_core-1.0.0-py3-none-any.whl",
          "arkhai-core-buyer": "arkhai_core_buyer-1.0.0-py3-none-any.whl"}
# What earlier builds left in the tree's wheelhouse, which this build did not make:
# an earlier version's wheel, and a wheel no release carries.
STALE = ("arkhai_core-0.9.0-py3-none-any.whl", "account_lane_double-0.2.0-py3-none-any.whl")
# The tree `git write-tree` answers for the snapshot.
TREE = "7" * 40
CHART_NAME, CHART_VERSION = "arkhai-node-operator", "0.4.1"
# The images whose builds install from the wheelhouse, and so carry its digest.
FROM_WHEELHOUSE = ("registry", "compute-provisioning")
MAKE = ["make", "--no-print-directory"]


def make_tree(root: Path) -> Path:
    """The tree a load reads: its declaration, projects, chart and wheelhouse."""
    (root / "manifests").mkdir(parents=True)
    (root / "manifests" / "release-components.json").write_text(
        json.dumps(DECLARATION), encoding="utf-8")
    for entry in DECLARATION["distributions"]:
        (root / entry["path"]).mkdir(parents=True, exist_ok=True)
        (root / entry["path"] / "pyproject.toml").write_text(
            f'[project]\nname = "{entry["dist"]}"\nversion = "1.0.0"\n', encoding="utf-8")
    (root / "helm").mkdir()
    (root / "helm" / "Chart.yaml").write_text(
        f"apiVersion: v2\nname: {CHART_NAME}\nversion: {CHART_VERSION}\n", encoding="utf-8")
    (root / "helm" / "helm-build.json").write_text(json.dumps(PACKING_BUILD), encoding="utf-8")
    (root / ".dist").mkdir()
    for wheel in (*WHEELS.values(), *STALE):
        (root / ".dist" / wheel).write_bytes(f"an earlier build of {wheel}".encode())
    return root


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def flag(command: list[str], name: str) -> str:
    return next(word.split("=", 1)[1] for word in command if word.startswith(f"--{name}="))


class Processes:
    """The processes a load runs.

    - `status` is what `git status --porcelain` prints, `head` what `git rev-parse`
      does, and `report` what the packing image's `version` prints.
    - The snapshot's `git write-tree` answers `TREE`. `git rev-parse <head>^{tree}`
      answers `head_tree`, `TREE` unless it is set, and `git rev-parse HEAD^{tree}`
      answers `TREE`, as it would once a commit holding the snapshot's tree landed. `tar -x` writes the tree as Git
      would stage it: every file but the wheelhouse, which Git ignores. Each
      directory extracted into is in `snapshots`.
    - The packing writes a package of the chart at the version it is given, with
      `extra_member` stored beside `Chart.yaml` where it is set.
    - `make dist`, run in the directory its `-C` names, writes the wheels into that
      directory's `.dist/`, each to the same bytes on every build, which are not the
      bytes of the tree's own earlier wheels, and writes no `unbuilt` wheel.
    - `make check-release-versions` fails when `version_refused` is set.
    - The build of the binary and the images (`load.BUILDS`), run in the directory
      its `-C` names, writes the binary there, its bytes changing with every build,
      and gives each image a fresh id, labelled with the digest of that directory's
      wheelhouse where it installs from the wheelhouse; `labels` overrides an
      image's labels by its local name, and `on_build` runs after it, given that
      directory. `environments` holds the environment each make run in a directory
      of its own ran with, by its target.
    - `untag_error`, where it is set, answers every removal of a local tag.
    - `stored` maps each (repository, package) the generic store holds to its
      versions; uploads add to it and deletes remove from it.
    - `account` is what `gcloud config get-value account` prints. `objects` is the
      inventory bucket, each object's bytes by its `gs://` name: a conditional copy
      stores the source file's bytes as they are when it runs, and fails where the
      name is held; `copied` lists each copy's bytes. A copy prints a progress line
      on standard error, as gcloud does, unless its caller captures it.
    - `failing` makes every command starting with it fail.
    """

    def __init__(self, root: Path, status: str = "", report: str = REPORT,
                 version_refused: bool = False, extra_member: str | None = None,
                 labels: dict[str, dict[str, str]] | None = None,
                 failing: tuple[str, ...] | None = None, on_build=None,
                 untag_error: str | None = None, head_tree: str = TREE,
                 unbuilt: str | None = None) -> None:
        self.root, self.status, self.report = root, status, report
        self.head, self.head_tree, self.unbuilt = SOURCE, head_tree, unbuilt
        self.snapshots: list[Path] = []
        self.environments: dict[str, dict[str, str] | None] = {}
        self.version_refused, self.extra_member = version_refused, extra_member
        self.labels, self.failing = labels or {}, failing
        self.on_build, self.untag_error = on_build, untag_error
        self.commands: list[list[str]] = []
        self.images: dict[str, dict] = {}
        self.tags: dict[str, str] = {}
        self.stored: dict[tuple[str, str], set[str]] = {}
        self.account = "operator@example.invalid"
        self.objects: dict[str, bytes] = {}
        self.copied: list[bytes] = []
        self.builds = 0

    def __call__(self, command: list[str], **kwargs) -> subprocess.CompletedProcess:
        command = [str(word) for word in command]
        self.commands.append(command)
        if command[:3] == [*MAKE, "-C"]:
            self.environments[command[4]] = kwargs.get("env")
        if command[:3] == ["gcloud", "storage", "cp"]:
            # gcloud reports a copy's progress on its standard error: the caller's,
            # unless the caller captures it.
            output = kwargs.get("stderr")
            output = sys.stderr if output is None else output
            if hasattr(output, "write"):
                output.write(f"Copying file://{command[3]} to {command[4]}\n")
        result = self._answer(command)
        if kwargs.get("check") and result.returncode != 0:
            raise subprocess.CalledProcessError(result.returncode, command, result.stdout,
                                                result.stderr)
        return result

    def _answer(self, command: list[str]) -> subprocess.CompletedProcess:
        def done(stdout: str = "", code: int = 0, stderr: str = ""):
            return subprocess.CompletedProcess(command, code, stdout, stderr)

        if self.failing and tuple(command[:len(self.failing)]) == self.failing:
            return done(code=1, stderr="failed")
        if command[:3] == ["git", "rev-parse", "HEAD"]:
            return done(self.head + "\n")
        if command[:2] == ["git", "status"]:
            return done(self.status)
        if command[:3] == ["git", "rev-parse", "--git-path"]:
            return done(".git/index\n")
        if command[:2] == ["git", "write-tree"]:
            return done(TREE + "\n")
        if command[:3] == ["git", "rev-parse", f"{self.head}^{{tree}}"]:
            return done(self.head_tree + "\n")
        if command[:3] == ["git", "rev-parse", "HEAD^{tree}"]:
            return done(TREE + "\n")
        if command[:2] == ["git", "archive"]:
            Path(command[command.index("-o") + 1]).write_bytes(b"")
            return done()
        if command[:2] == ["tar", "-x"]:
            into = Path(command[command.index("-C") + 1])
            shutil.copytree(self.root, into, dirs_exist_ok=True,
                            ignore=lambda directory, _names: [".dist"]
                            if Path(directory) == self.root else [])
            self.snapshots.append(into)
            return done()
        if command[:3] == ["docker", "run", "--rm"] and command[-1] == "version":
            return done(self.report)
        if command[:3] == ["docker", "run", "--rm"] and "package" in command:
            return self._pack(command, done)
        if command[:3] == [*MAKE, "-C"] and command[4] == "dist":
            # A committed build's wheels rebuild to their bytes.
            wheelhouse = Path(command[3]) / ".dist"
            wheelhouse.mkdir(exist_ok=True)
            for wheel in WHEELS.values():
                if wheel != self.unbuilt:
                    (wheelhouse / wheel).write_bytes(f"the bytes of {wheel}".encode())
            return done()
        if command[:3] == [*MAKE, "check-release-versions"]:
            return done(code=1, stderr="refused") if self.version_refused else done("OK\n")
        if command[:3] == [*MAKE, "-C"] and command[4] == BUILDS:
            return self._build(Path(command[3]), command, done)
        if command[:3] == ["docker", "image", "rm"] and self.untag_error:
            return done(code=1, stderr=self.untag_error)
        if command[:3] == ["docker", "image", "rm"]:
            if self.images.pop(command[-1], None) is None:
                return done(code=1, stderr="Error response from daemon: No such image")
            return done(f"Untagged: {command[-1]}\n")
        if command[:4] == ["docker", "image", "inspect", "--format"]:
            image_id = self.tags.get(command[-1])
            if image_id is None:
                return done(code=1, stderr="No such image")
            registry = command[-1].rsplit(":", 1)[0].rsplit("/", 1)[0]
            return done(json.dumps([f"{registry}/arkhai@sha256:{sha256(image_id.encode())}"]))
        if command[:3] == ["docker", "image", "inspect"]:
            entry = self.images.get(command[-1])
            return done(json.dumps([entry])) if entry else done(code=1, stderr="No such image")
        if command[:2] == ["docker", "tag"]:
            self.tags[command[3]] = command[2]
            return done()
        if command[:4] in (["gcloud", "artifacts", "packages", "list"],
                           ["gcloud", "artifacts", "versions", "list"]):
            return self._listing(command, done)
        if command[:4] == ["gcloud", "artifacts", "versions", "delete"]:
            self.stored.get((flag(command, "repository"), flag(command, "package")),
                            set()).discard(command[4])
            return done()
        if command[:4] == ["gcloud", "config", "get-value", "account"]:
            return done(self.account + "\n")
        if command[:3] == ["gcloud", "storage", "cp"]:
            return self._copy(command, done)
        if command[:3] == ["gcloud", "storage", "cat"]:
            held = self.objects.get(command[3])
            if held is None:
                return subprocess.CompletedProcess(command, 1, b"", b"not found")
            return subprocess.CompletedProcess(command, 0, held, b"")
        if command[:4] == ["gcloud", "artifacts", "generic", "upload"]:
            self.stored.setdefault((flag(command, "repository"), flag(command, "package")),
                                   set()).add(flag(command, "version"))
            return done()
        return done()

    def _copy(self, command: list[str], done) -> subprocess.CompletedProcess:
        data = Path(command[3]).read_bytes()
        self.copied.append(data)
        if command[4] in self.objects and "--if-generation-match=0" in command:
            return done(code=1, stderr="Precondition Failed")
        self.objects[command[4]] = data
        return done()

    def _pack(self, command: list[str], done) -> subprocess.CompletedProcess:
        out = Path(next(word.split(":")[0] for word in command if word.endswith(":/out")))
        version = command[command.index("--version") + 1] if "--version" in command \
            else CHART_VERSION
        members = {f"{CHART_NAME}/Chart.yaml":
                   f"apiVersion: v2\nname: {CHART_NAME}\nversion: {version}\n".encode(),
                   f"{CHART_NAME}/values.yaml": b"podLabels: {}\n"}
        if self.extra_member:
            members[f"{CHART_NAME}/{self.extra_member}"] = b"local state\n"
        # The packing is deterministic, as the packing image's is under its fixed
        # time: no member time, and no time in the gzip header.
        buffer = io.BytesIO()
        with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as compressed, \
                tarfile.open(fileobj=compressed, mode="w") as tar:
            for name, data in members.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        (out / f"{CHART_NAME}-{version}.tgz").write_bytes(buffer.getvalue())
        return done()

    def _build(self, tree: Path, command: list[str], done) -> subprocess.CompletedProcess:
        self.builds += 1
        suffix = next(word.split("=", 1)[1] for word in command
                      if word.startswith("IMAGE_SUFFIX="))
        digest = wheelhouse_digest(tree)
        (tree / ".dist" / "bin").mkdir(exist_ok=True)
        (tree / ".dist" / "bin" / "market").write_bytes(f"binary {self.builds}".encode())
        for image in (*DECLARATION["images"], *DECLARATION["development_images"]):
            local = image["local"]
            labels = {LABEL: digest} if local in FROM_WHEELHOUSE else {}
            self.images[f"arkhai:{local}{suffix}"] = {
                "Id": f"sha256:{sha256(f'{local} {self.builds}'.encode())}",
                "Config": {"Labels": self.labels.get(local, labels)}}
        if self.on_build:
            self.on_build(tree)
        return done()

    def rebuild_image(self, tag: str) -> None:
        """Give the local image `tag` a new id, as a build since the record's does."""
        self.images[tag] = {**self.images[tag], "Id": "sha256:" + "e" * 64}

    def _listing(self, command: list[str], done) -> subprocess.CompletedProcess:
        repository = flag(command, "repository")
        prefix = f"projects/project/locations/region/repositories/{repository}/packages"
        if command[2] == "packages":
            names = [f"{prefix}/{package}" for (repo, package), versions in self.stored.items()
                     if repo == repository and versions]
            return done("\n".join(names) + "\n")
        versions = self.stored.get((repository, flag(command, "package")))
        if not versions:
            return done(code=1, stderr='"code": 404, "message": "Requested package does not exist"')
        return done("\n".join(f"{prefix}/{flag(command, 'package')}/versions/{version}"
                              for version in sorted(versions)) + "\n")

    def matching(self, prefix: list[str]) -> list[list[str]]:
        return [command for command in self.commands if command[:len(prefix)] == prefix]

    def remote_writes(self) -> list[list[str]]:
        """Every command that writes to a store."""
        return [command for command in self.commands
                if command[:2] in (["docker", "push"], ["helm", "push"])
                or command[:1] == ["gcloud"] and "list" not in command
                and command[:2] != ["gcloud", "config"]
                and command[:3] != ["gcloud", "storage", "cat"]]


def no_ignored(_chart_dir: Path):
    """The `ignored` answer of a chart directory whose repository ignores nothing."""
    return lambda paths: set()
