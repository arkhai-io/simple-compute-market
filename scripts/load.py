#!/usr/bin/env python3
"""Load one build into one environment's stores: build it once, push each kind, and
store its inventory.

A load puts a build's artifacts into the stores named for each kind of artifact,
stores the build's inventory beside them, and deploys nothing
(`docs/guidance/engineering/releasing.md`, "A load makes a build deployable and
deploys nothing"). Its steps are this script's, each a root target, and `make load`
runs them in order:

- `build` (`make load-build`) writes nothing remote. It snapshots the tree as Git
  would commit it and builds the wheelhouse once inside the snapshot (`make -C
  <snapshot> dist`), packs the chart through the build-inventory wheel's packing
  contract, runs the version check over the wheelhouse and that package
  (`make check-release-versions PACKAGE=`) whether or not the tree is committed,
  and builds the binary and every declared image and development image inside the
  snapshot from that wheelhouse (`make -C <snapshot> build-declared`). It refuses an
  image labelled with another wheelhouse's digest, then writes the build record,
  `.dist/build-record.json`.
- `wheels`, `images`, `charts` and `cli` (`make load-wheels`, and so on) each push
  only what the record names, to the one store for its kind, and add what they
  pushed to the record's `pushed`.
- `inventory` (`make inventory`) writes the build's layout-2 inventory from the
  record alone, through the wheel's writer, once every artifact the record names
  is pushed, and stores it once in the inventory bucket under the SHA-256 of its
  bytes. It prints that digest on standard output, the one line a load prints
  there.

The record binds every stage to one build and one destination. It holds the source
revision, whether the tree was uncommitted, the destination as the build resolved
it, defaults applied, and each artifact's identity: a wheel's, the chart package's
and the binary's SHA-256, and each image's local image id. A stage uploads nothing
when there is no record, when HEAD or the tree's dirty state is not the record's,
when a local artifact's identity is not the recorded one, or when a destination
parameter is missing or is not the record's, naming the parameter and both values:
loading elsewhere is a new build, since only promotion moves a build between
environments. The inventory step is bound the same way, so an inventory describes
one complete load of one build into one environment.

A tree is uncommitted when `git status --porcelain --untracked-files=all` prints
anything, since `helm package` and Docker's build contexts take an untracked file
Git does not ignore. An uncommitted build's names, from the build-inventory wheel's
`Names`, carry `dirty`, so none is a committed build's: its images are
`<name>-<rev9>-dirty`, its wheels' and binary's store version `<rev9>-dirty`, and its
chart is packed at `<x.y.z>-dirty.g<rev9>`.

The wheels, the images and the binary are built from a snapshot, so a file Git
ignores never reaches one, whatever a package's build backend or an image's own
ignore file admits (`docs/guidance/engineering/packaging.md`, "An artifact is checked
by its own contents"). The snapshot is the tree `git add -A` would stage, written
through a copy of the index, so the real index is never touched: tracked edits and
files Git neither tracks nor ignores enter it, ignored files do not, and a committed
tree's snapshot is the tree of the commit the build is named for, HEAD as the load
first read it. It is extracted with `git archive` into a
directory of its own under `.dist/`, removed when the build ends, and its builds run with that directory's parent as Git's ceiling, so a build step
that asks Git finds no repository rather than the working tree's. The build needs
nothing Git ignores: the snapshot's `.dist/` starts empty, and holds only the
wheelhouse its own `make dist` writes and the binary its own build writes.

The later stages read the tree's `.dist/`, so the build copies there, by name, each
declared wheel and the binary the snapshot's builds wrote, replacing any file of
that name, and records each one's SHA-256 as the snapshot's build wrote it; the
wheelhouse digest of the copies must be the snapshot's. Whatever else `.dist/` holds, such as another version's wheel
from an earlier build, the record does not name, and no stage pushes what the record
does not name.

Every load moves each image's bare `arkhai:<name>` beside its revision name, clean
or not: a bare tag names whatever the environment's latest image stage pushed, is no
build's own name, and no deployment selects one. A generic upload cannot replace a
file its version holds, so the wheel and binary stages delete their own revision's
version of each package they write before uploading, and no other. A later load of
a revision therefore replaces its binary, which does not rebuild to the same bytes,
and an uncommitted build's changed wheels; its images and chart stay in their OCI
stores, retrievable by digest, though their tags move. An inventory is never
amended: it is written only where no object holds its name, and a name already
held is accepted only when the object there hashes to it.

Every command's output goes to standard error, as does each step's report, so a
caller composing the steps owns standard output apart from the inventory step's one
`OK:` line.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from release_bom import (
    PROFILE,
    BomRefused,
    Chart,
    ChartPackage,
    Ignored,
    Names,
    PackageRefused,
    PackingBuild,
    PackingRefused,
    Wheel,
    check_image,
    ignored_under,
    pack,
    read_chart_package,
    write_inventory,
)
from release_bom import Binary as BinaryArtifact
from release_bom import Image as ImageArtifact
from release_components import (
    DECLARATION_PATH,
    REPO_ROOT,
    DeclarationError,
    Image,
    ReleaseComponents,
    chart_field,
    declared_wheels,
    load,
)
from wheelhouse_digest import LABEL, MissingWheels, wheelhouse_digest

Run = Callable[..., subprocess.CompletedProcess]

RECORD = ".dist/build-record.json"
PACKING_BUILD = "helm-build.json"
# The target building the binary and every declared image from the wheelhouse.
BUILDS = "build-declared"
# Where the inventory bucket holds this repository's inventories, each named for the
# SHA-256 of its bytes.
INVENTORIES = "inventories/simple-compute-market"
CONTENT_TYPE = "application/vnd.cyclonedx+json"
# The repository every image is named in, locally and in a store.
REPOSITORY = "arkhai"
# Each destination field, as the record names it and as the Makefile takes it.
PARAMETERS = {"project": "AR_PROJECT", "location": "AR_LOCATION", "prefix": "AR_PREFIX",
              "inventory-bucket": "INVENTORY_BUCKET"}


class LoadRefused(RuntimeError):
    """A step found its inputs inconsistent; a stage refused uploads nothing."""


@dataclass(frozen=True)
class Destination:
    """The environment a load writes to: its Artifact Registry project, location and
    repository prefix, and the bucket its inventory goes to."""

    project: str
    location: str
    prefix: str
    inventory_bucket: str

    def fields(self) -> dict[str, str]:
        """The destination as the record holds it."""
        return {"project": self.project, "location": self.location, "prefix": self.prefix,
                "inventory-bucket": self.inventory_bucket}

    def missing(self) -> list[str]:
        return [f"{PARAMETERS[key]} is required" for key, value in self.fields().items()
                if not value.strip()]

    def repository(self, kind: str) -> str:
        """The store for one kind of artifact, such as `<prefix>-wheels`."""
        return f"{self.prefix}-{kind}"

    def registry(self, kind: str) -> str:
        """The host and path of an OCI store, such as the images' `<prefix>-docker`."""
        return f"{self.location}-docker.pkg.dev/{self.project}/{self.repository(kind)}"

    def flags(self, repository: str) -> list[str]:
        return [f"--project={self.project}", f"--location={self.location}",
                f"--repository={repository}"]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _loud(command: list[str], run: Run, root: Path, env: dict[str, str] | None = None) -> None:
    """Run a command whose progress is for the operator, on standard error."""
    run(command, cwd=root, check=True, stdout=sys.stderr, env=env)


# A make run in the snapshot, the directory following `-C`.
MAKE_IN = ["make", "--no-print-directory", "-C"]


def _make(target: str, run: Run, root: Path, *variables: str) -> None:
    _loud(["make", "--no-print-directory", target, *variables], run, root)


def tree_state(root: Path, run: Run) -> Names:
    """HEAD and whether the tree holds anything it does not: a staged or unstaged
    change, a file Git neither tracks nor ignores, or a submodule at another commit."""
    head = run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True,
               check=True).stdout.strip()
    status = run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=root,
                 capture_output=True, text=True, check=True).stdout
    return Names(head, bool(status.strip()))


def _git(root: Path, run: Run, *arguments: str, env: dict[str, str] | None = None) -> str:
    return run(["git", *arguments], cwd=root, capture_output=True, text=True, check=True,
               env=env).stdout.strip()


def snapshot(root: Path, run: Run, scratch: Path) -> tuple[Path, str]:
    """Extract into `scratch / "tree"` the tree `git add -A` would stage from the
    working tree now, returning the directory and the tree's id.

    The staging is done in a copy of the checkout's own index, the one
    `git rev-parse --git-path index` names, a linked worktree's included, so the
    real index is never written. Git decides what enters: `.gitignore`,
    `.git/info/exclude` and the global excludes keep every ignored file out, and a
    tracked file enters as the working tree holds it, deleted if it is deleted.
    `scratch` may be inside the working tree, ignored or not: it is empty while Git
    stages, since the copied index is kept outside the tree."""
    index = root / _git(root, run, "rev-parse", "--git-path", "index")
    with tempfile.TemporaryDirectory() as staging_dir:
        staging = Path(staging_dir) / "index"
        if index.is_file():
            shutil.copyfile(index, staging)
        env = {**os.environ, "GIT_INDEX_FILE": str(staging)}
        _git(root, run, "add", "-A", env=env)
        tree = _git(root, run, "write-tree", env=env)
    archive, directory = scratch / "tree.tar", scratch / "tree"
    _git(root, run, "archive", "--format=tar", "-o", str(archive), tree)
    directory.mkdir()
    run(["tar", "-x", "-f", str(archive), "-C", str(directory)], capture_output=True, text=True,
        check=True)
    archive.unlink()
    return directory, tree


def _copy_out(files: list[Path], into: Path) -> None:
    """Copy each file into `into` by its name, replacing a file of that name, with
    its mode."""
    into.mkdir(parents=True, exist_ok=True)
    for path in files:
        shutil.copyfile(path, into / path.name)
        shutil.copymode(path, into / path.name)


def local_tag(image: Image, names: Names) -> str:
    """The tag a load's build writes for `image`: its local name and the build's
    revision name, as `IMAGE_SUFFIX=-<rev9>[-dirty]` has every image target write."""
    return f"{REPOSITORY}:{names.image_tag(image.local)}"


def _inspected(tag: str, run: Run) -> dict[str, Any] | None:
    """`docker image inspect`'s entry for the local image `tag`, or None when there
    is no such image."""
    inspected = run(["docker", "image", "inspect", tag], capture_output=True, text=True)
    if inspected.returncode != 0:
        return None
    entries = json.loads(inspected.stdout or "[]")
    return entries[0] if entries else None


def _untag(tag: str, run: Run) -> None:
    """Remove the local tag `tag`, so that one an earlier build left cannot pass for
    this build's; the image keeps its other tags, and the build cache its layers."""
    removed = run(["docker", "image", "rm", tag], capture_output=True, text=True)
    if removed.returncode != 0 and "No such image" not in removed.stderr:
        raise LoadRefused(f"cannot remove the earlier {tag}, so this build could not tell "
                          f"its own image from it: {removed.stderr.strip()}")


def _images(components: ReleaseComponents) -> dict[str, tuple[Image, ...]]:
    """The declared images by the record's key for each kind."""
    return {"images": components.images, "development-images": components.development_images}


def _pack(packing: PackingBuild, image: str, chart_dir: Path, dist_dir: Path, names: Names,
          run: Run, ignored: Callable[[Path], Ignored]) -> tuple[Path, ChartPackage]:
    """Pack the chart, at its dirty version for an uncommitted build, and hold the
    package to its own members before it reaches `dist_dir`."""
    version = chart_field((chart_dir / "Chart.yaml").read_text(encoding="utf-8"), "version")
    if not version:
        raise LoadRefused(f"{chart_dir / 'Chart.yaml'} declares no version")
    dist_dir.mkdir(parents=True, exist_ok=True)
    # The packing emits into a directory of its own, so the one package there is its.
    with tempfile.TemporaryDirectory(dir=dist_dir) as scratch:
        packed = pack(packing, image=image, chart_dir=chart_dir, out_dir=Path(scratch) / "out",
                      version=names.chart_version(version) if names.uncommitted else None,
                      runner=lambda argv: run(list(argv), capture_output=True, text=True))
        chart = read_chart_package(packed, ignored=ignored(chart_dir))
        package = dist_dir / packed.name
        os.replace(packed, package)
    return package, chart


def build(destination: Destination, pack_image: str, root: Path = REPO_ROOT,
          run: Run = subprocess.run,
          ignored: Callable[[Path], Ignored] = ignored_under) -> dict[str, Any]:
    """Build everything once and write the build record, returning it. `run` runs
    every command, and `ignored` answers, for the chart's directory, which member
    paths its repository ignores."""
    refusals = destination.missing() + [f"HELM_PACK_IMAGE: {refusal.message}"
                                        for refusal in check_image(pack_image)]
    if refusals:
        raise LoadRefused("built nothing:\n" + "\n".join(f"  {line}" for line in refusals))
    components = load(root / DECLARATION_PATH)
    chart_dir = root / components.chart.path
    build_file = chart_dir / PACKING_BUILD
    if not build_file.is_file():
        raise LoadRefused(f"{build_file} is missing; it declares the build the packing image "
                          "must report")
    packing = PackingBuild.parse(build_file.read_bytes(),
                                 source=str(build_file.relative_to(root)))
    names = tree_state(root, run)
    dist_dir = root / ".dist"
    # A record left by an earlier build would let the stages push that build.
    (root / RECORD).unlink(missing_ok=True)
    dist_dir.mkdir(parents=True, exist_ok=True)
    # The snapshot is taken beside the tree state that names it, before anything
    # builds, and is removed with the build, so no later image build in the tree that
    # copies `.dist/` whole takes it in.
    with tempfile.TemporaryDirectory(dir=dist_dir, prefix="snapshot-") as scratch:
        tree_dir, tree = snapshot(root, run, Path(scratch))
        # Held to the tree of the commit the build is named for, not HEAD's read again:
        # a commit landing after the tree state was read would otherwise be built and
        # named as the commit before it.
        named = names.source_revision
        if not names.uncommitted and tree != (head := _git(root, run, "rev-parse", f"{named}^{{tree}}")):
            raise LoadRefused(f"built nothing: the tree is committed, yet its snapshot is tree "
                              f"{tree}, not {named[:9]}'s {head}, the commit the build is named "
                              "for; it changed while the load read it")
        wheelhouse = tree_dir / ".dist"
        # The ceiling keeps Git from looking above the snapshot, into the working tree.
        in_snapshot = {**os.environ, "GIT_CEILING_DIRECTORIES": scratch}

        _loud([*MAKE_IN, str(tree_dir), "dist", f"DIST_DIR={wheelhouse}"], run, root,
              env=in_snapshot)
        digest = wheelhouse_digest(root, wheelhouse)
        built_wheels = declared_wheels(components, root, wheelhouse)
        wheels = {entry.dist: {"file": wheel.name, "sha256": _sha256(wheel)}
                  for entry, wheel in zip(components.distributions, built_wheels)}
        _copy_out(built_wheels, dist_dir)
        package, chart = _pack(packing, pack_image, chart_dir, dist_dir, names, run, ignored)
        _make("check-release-versions", run, root, f"PACKAGE={package}")

        images = _images(components)
        for declared in images.values():
            for image in declared:
                _untag(local_tag(image, names), run)
        _loud([*MAKE_IN, str(tree_dir), BUILDS, f"IMAGE_SUFFIX=-{names.revision}",
               f"DIST_DIR={wheelhouse}"], run, root, env=in_snapshot)

        problems: list[str] = []
        for held in (wheelhouse, dist_dir):
            now = wheelhouse_digest(root, held)
            if now != digest:
                problems.append(f"the wheelhouse {held} changed while the load built from it: "
                                f"its digest was {digest} and is now {now}")
        image_ids: dict[str, dict[str, str]] = {kind: {} for kind in images}
        for kind, declared in images.items():
            for image in declared:
                tag = local_tag(image, names)
                entry = _inspected(tag, run)
                if entry is None:
                    problems.append(f"{tag} was not built")
                    continue
                labels = (entry.get("Config") or {}).get("Labels") or {}
                # An image whose build installs from the wheelhouse records the label (a
                # test holds every such Dockerfile to it), so one without it installed none.
                if LABEL in labels and labels[LABEL] != digest:
                    problems.append(f"{tag} was built from another wheelhouse: its {LABEL} is "
                                    f"{labels[LABEL] or '(empty)'}, the wheelhouse's is {digest}")
                image_ids[kind][image.name] = entry["Id"]
        binaries: dict[str, str] = {}
        for binary in components.binaries:
            built = tree_dir / binary.path
            if not built.is_file():
                problems.append(f"the binary {binary.name} was not built at {binary.path}")
                continue
            binaries[binary.name] = _sha256(built)
            _copy_out([built], (root / binary.path).parent)
    if problems:
        raise LoadRefused("wrote no build record:\n"
                          + "\n".join(f"  {line}" for line in problems))

    record: dict[str, Any] = {
        "source-revision": names.source_revision,
        "uncommitted": names.uncommitted,
        "destination": destination.fields(),
        "wheelhouse": digest,
        "wheels": wheels,
        "chart": {"name": chart.name, "version": chart.version, "file": package.name,
                  "sha256": chart.sha256},
        **image_ids,
        "binaries": binaries,
        "pushed": {},
    }
    write_record(root, record)
    return record


def write_record(root: Path, record: dict[str, Any]) -> None:
    """Replace the record whole, so a reader never sees half of one."""
    path = root / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(path.name + ".tmp")
    scratch.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    os.replace(scratch, path)


def bound_record(destination: Destination, root: Path, run: Run) -> tuple[dict[str, Any], Names]:
    """The build record and its names, refused unless the tree and the destination
    are the ones it was built for."""
    problems = destination.missing()
    path = root / RECORD
    if not path.is_file():
        problems.append(f"there is no build record at {RECORD}; build first, with "
                        "make load-build")
        raise LoadRefused("uploaded nothing:\n" + "\n".join(f"  {line}" for line in problems))
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise LoadRefused(f"uploaded nothing: {RECORD} is not JSON: {error}") from error
    names = tree_state(root, run)
    if names.source_revision != record["source-revision"]:
        problems.append(f"HEAD is {names.source_revision}, and the build record's source "
                        f"revision is {record['source-revision']}; build again, with "
                        "make load-build")
    if names.uncommitted != record["uncommitted"]:
        state = {True: "uncommitted", False: "committed"}
        problems.append(f"the tree is {state[names.uncommitted]}, and the build record's was "
                        f"{state[record['uncommitted']]}; build again, with make load-build")
    for key, given in destination.fields().items():
        recorded = record["destination"][key]
        if given.strip() and given != recorded:
            problems.append(f"{PARAMETERS[key]} is {given!r}, and the build record's is "
                            f"{recorded!r}; a load writes to the destination it was built for")
    if problems:
        raise LoadRefused("uploaded nothing:\n" + "\n".join(f"  {line}" for line in problems))
    return record, Names(record["source-revision"], record["uncommitted"])


def _refuse_changed(files: list[tuple[str, Path, str]]) -> None:
    """Refuse, uploading nothing, unless each (label, path, SHA-256) still holds."""
    problems = []
    for label, path, sha256 in files:
        if not path.is_file():
            problems.append(f"{label} is no longer at {path}")
        elif (now := _sha256(path)) != sha256:
            problems.append(f"{label} at {path} is no longer the build's: its SHA-256 is {now}, "
                            f"the build record's is {sha256}")
    if problems:
        raise LoadRefused("uploaded nothing:\n" + "\n".join(f"  {line}" for line in problems))


def _forget(root: Path, record: dict[str, Any], *keys: str) -> None:
    """Drop what a stage pushed before from the record, before it writes, so that a
    stage failing part-way leaves nothing recorded as pushed that the store may not
    hold."""
    for key in keys:
        record["pushed"].pop(key, None)
    write_record(root, record)


def _listed(kind: str, flags: list[str], repository: str, run: Run) -> set[str]:
    """The last path segment of each name `gcloud artifacts <kind> list` prints."""
    listed = run(["gcloud", "artifacts", kind, "list", *flags, "--format=value(name)"],
                 capture_output=True, text=True)
    if listed.returncode != 0:
        raise LoadRefused(f"cannot list {kind} in {repository}: {listed.stderr.strip()}")
    return {line.strip().rsplit("/", 1)[-1] for line in listed.stdout.splitlines()
            if line.strip()}


def delete_version(destination: Destination, repository: str, package: str, version: str,
                   run: Run) -> None:
    """Delete a generic package version with every file it holds, if it is stored.

    Whether it is stored is read from the repository's listings, not from a failed
    delete's wording: gcloud has reported a missing version as `NOT_FOUND` and as
    a status code with no such word, and a missing package makes even a listing of
    its versions fail."""
    flags = destination.flags(repository)
    if package not in _listed("packages", flags, repository, run):
        return
    if version not in _listed("versions", [*flags, f"--package={package}"], repository, run):
        return
    deleted = run(["gcloud", "artifacts", "versions", "delete", version,
                   *flags, f"--package={package}", "--quiet"],
                  capture_output=True, text=True)
    if deleted.returncode != 0:
        raise LoadRefused(f"cannot delete {package} {version} from {repository}: "
                          f"{deleted.stderr.strip()}")


def _upload(destination: Destination, repository: str, package: str, version: str,
            source: Path, run: Run, root: Path) -> None:
    _loud(["gcloud", "artifacts", "generic", "upload", *destination.flags(repository),
           f"--package={package}", f"--version={version}", f"--source={source}"], run, root)


def _generic(destination: Destination, repository: str, version: str,
             files: dict[str, Path], run: Run, root: Path) -> None:
    """Replace the version `version` of each package in `files` with its one file:
    every delete before any upload, so a stage failing part-way leaves a package
    missing, never one holding another build's file beside this one's."""
    for package in files:
        delete_version(destination, repository, package, version, run)
    for package, source in files.items():
        _upload(destination, repository, package, version, source, run, root)


def load_wheels(destination: Destination, root: Path = REPO_ROOT,
                run: Run = subprocess.run) -> dict[str, Any]:
    """Each wheel as the generic package `<distribution>`, version `<rev9>[-dirty]`,
    in `<prefix>-wheels`."""
    record, names = bound_record(destination, root, run)
    dist_dir = root / ".dist"
    files = {dist: dist_dir / wheel["file"] for dist, wheel in record["wheels"].items()}
    _refuse_changed([(f"the wheel {path.name}", path, record["wheels"][dist]["sha256"])
                     for dist, path in files.items()])
    _forget(root, record, "wheels")
    _generic(destination, destination.repository("wheels"), names.revision, files, run, root)
    record["pushed"]["wheels"] = {dist: wheel["sha256"] for dist, wheel in record["wheels"].items()}
    write_record(root, record)
    return record


def _repo_digest(reference: str, registry: str, run: Run) -> str:
    """The manifest digest's hex the store gave `reference`, read from the image's
    repo digests in `registry`'s `arkhai` repository."""
    inspected = run(["docker", "image", "inspect", "--format", "{{json .RepoDigests}}",
                     reference], capture_output=True, text=True)
    if inspected.returncode != 0:
        raise LoadRefused(f"cannot read {reference}'s repo digests: {inspected.stderr.strip()}")
    prefix = f"{registry}/{REPOSITORY}@sha256:"
    digests = sorted({entry.removeprefix(prefix) for entry in json.loads(inspected.stdout or "[]")
                      if entry.startswith(prefix)})
    if len(digests) != 1:
        raise LoadRefused(f"{reference} has {len(digests)} repo digests in {registry}/"
                          f"{REPOSITORY}, not one, so its manifest digest is unknown: "
                          + (", ".join(digests) or "none"))
    return digests[0]


def load_images(destination: Destination, root: Path = REPO_ROOT,
                run: Run = subprocess.run) -> dict[str, Any]:
    """Each image and development image as `arkhai:<name>-<rev9>[-dirty]` and its bare
    `arkhai:<name>`, in `<prefix>-docker`, each pushed from the image the build
    recorded."""
    record, names = bound_record(destination, root, run)
    declared = {kind: {image.name: image for image in images}
                for kind, images in _images(load(root / DECLARATION_PATH)).items()}
    problems: list[str] = []
    for kind, images in declared.items():
        for name, image_id in record[kind].items():
            if name not in images:
                problems.append(f"the build record's {name} is no longer a declared {kind[:-1]}")
                continue
            tag = local_tag(images[name], names)
            entry = _inspected(tag, run)
            if entry is None or entry["Id"] != image_id:
                problems.append(f"{tag} is no longer the image the build recorded: it is "
                                f"{entry['Id'] if entry else 'absent'}, the record's is "
                                f"{image_id}; build again, with make load-build")
    if problems:
        raise LoadRefused("uploaded nothing:\n" + "\n".join(f"  {line}" for line in problems))
    _forget(root, record, *declared)
    registry = destination.registry("docker")
    pushed: dict[str, dict[str, str]] = {}
    for kind in declared:
        pushed[kind] = {}
        for name, image_id in record[kind].items():
            revision = f"{registry}/{REPOSITORY}:{names.image_tag(name)}"
            bare = f"{registry}/{REPOSITORY}:{name}"
            for tag in (revision, bare):
                _loud(["docker", "tag", image_id, tag], run, root)
            for tag in (revision, bare):
                _loud(["docker", "push", tag], run, root)
            pushed[kind][name] = _repo_digest(revision, registry, run)
    record["pushed"].update(pushed)
    write_record(root, record)
    return record


def load_charts(destination: Destination, root: Path = REPO_ROOT,
                run: Run = subprocess.run) -> dict[str, Any]:
    """The chart's package, at the version it was packed at, in `<prefix>-helm`. Its
    SHA-256 is its identity, and its layer digest in the store."""
    record, _ = bound_record(destination, root, run)
    chart = record["chart"]
    package = root / ".dist" / chart["file"]
    _refuse_changed([(f"the chart's package {chart['file']}", package, chart["sha256"])])
    _forget(root, record, "chart")
    _loud(["helm", "push", str(package), f"oci://{destination.registry('helm')}"], run, root)
    record["pushed"]["chart"] = chart["sha256"]
    write_record(root, record)
    return record


def load_cli(destination: Destination, root: Path = REPO_ROOT,
             run: Run = subprocess.run) -> dict[str, Any]:
    """Each binary as the generic package of its name, version `<rev9>[-dirty]`, in
    `<prefix>-cli`."""
    record, names = bound_record(destination, root, run)
    paths = {binary.name: root / binary.path
             for binary in load(root / DECLARATION_PATH).binaries}
    missing = sorted(set(record["binaries"]) - set(paths))
    if missing:
        raise LoadRefused("uploaded nothing: the build record's binaries "
                          f"{', '.join(missing)} are no longer declared")
    files = {name: paths[name] for name in record["binaries"]}
    _refuse_changed([(f"the binary {name}", path, record["binaries"][name])
                     for name, path in files.items()])
    _forget(root, record, "binaries")
    _generic(destination, destination.repository("cli"), names.revision, files, run, root)
    record["pushed"]["binaries"] = dict(record["binaries"])
    write_record(root, record)
    return record


def _wheel_version(dist: str, file_name: str) -> str:
    """A wheel's version, the second field of its file name, which the binary
    distribution format separates by `-` and no field of which holds one."""
    fields = file_name.removesuffix(".whl").split("-")
    if len(fields) < 5:
        raise LoadRefused(f"the build record's wheel {dist}, {file_name}, is not named as "
                          "a wheel is")
    return fields[1]


def _chart_version(chart: dict[str, Any], names: Names) -> str:
    """The version the chart's `Chart.yaml` states, from the version it was packed
    at, which for an uncommitted build carries the dirty suffix the writer adds."""
    packed = chart["version"]
    stated = packed.removesuffix(names.chart_version("")) if names.uncommitted else packed
    if not stated or names.chart_version(stated) != packed:
        raise LoadRefused(f"the build record's chart {chart['name']} is packed at {packed}, "
                          "which is not the version this build names it")
    return stated


def inventory_components(record: dict[str, Any], names: Names) -> list[Any]:
    """The artifacts the inventory lists, from the record alone: each wheel, the
    chart and each binary by the SHA-256 its stage pushed, and each image and
    development image by the manifest digest its push gave it. Every artifact the
    record names must be pushed, so that an inventory describes a complete load;
    each one not pushed is named."""
    pushed = record["pushed"]
    problems: list[str] = []

    def held(key: str, name: str, recorded: str | None, stage: str) -> str | None:
        digest = (pushed.get(key) or {}).get(name)
        if digest is None:
            problems.append(f"{name} has no pushed digest in the build record; run make {stage}")
            return None
        if recorded is not None and digest != recorded:
            problems.append(f"{name} was pushed as {digest}, and the build record's is "
                            f"{recorded}; run make {stage}")
            return None
        return str(digest)

    components: list[Any] = []
    for dist, wheel in record["wheels"].items():
        if (sha256 := held("wheels", dist, wheel["sha256"], "load-wheels")) is not None:
            components.append(Wheel(dist, version=_wheel_version(dist, wheel["file"]),
                                    file_name=wheel["file"], sha256=sha256))
    for key, development in (("images", False), ("development-images", True)):
        for name in record[key]:
            if (digest := held(key, name, None, "load-images")) is not None:
                components.append(ImageArtifact(name, digest=digest, development=development))
    chart = record["chart"]
    if pushed.get("chart") is None:
        problems.append(f"the chart {chart['name']} has no pushed digest in the build "
                        "record; run make load-charts")
    elif pushed["chart"] != chart["sha256"]:
        problems.append(f"the chart {chart['name']} was pushed as {pushed['chart']}, and the "
                        f"build record's is {chart['sha256']}; run make load-charts")
    else:
        components.append(Chart(chart["name"], version=_chart_version(chart, names),
                                sha256=chart["sha256"]))
    # The binary is built for the profile's one platform (`make build-market-binary`).
    (platform,) = PROFILE.platforms
    for name, sha256 in record["binaries"].items():
        if (digest := held("binaries", name, sha256, "load-cli")) is not None:
            components.append(BinaryArtifact(name, sha256=digest, platform=platform))
    if problems:
        raise LoadRefused("wrote no inventory:\n"
                          + "\n".join(f"  {line}" for line in problems))
    return components


def _gcloud_account(run: Run) -> str:
    """The account gcloud writes as, read at run time and written nowhere but the
    object's metadata."""
    reported = run(["gcloud", "config", "get-value", "account"], capture_output=True,
                   text=True)
    account = reported.stdout.strip() if reported.returncode == 0 else ""
    if not account:
        raise LoadRefused("wrote no inventory: gcloud reports no account to write as"
                          + (f": {reported.stderr.strip()}" if reported.stderr.strip() else ""))
    return account


def inventory(destination: Destination, root: Path = REPO_ROOT,
              run: Run = subprocess.run) -> tuple[str, bool]:
    """Store the build's inventory in the inventory bucket, returning its SHA-256 and
    whether this run stored it, rather than finding it stored by an earlier one.

    The bytes hashed are the bytes uploaded: the writer's output is written once to
    a file and that file is the upload's source. The upload is conditional on no
    object holding the name, so an inventory is never amended. Any failed upload is
    judged by reading the object back, never by gcloud's wording, which goes to
    standard error as gcloud writes it: a name already held by the same bytes is the
    same inventory, stored by an earlier run."""
    record, names = bound_record(destination, root, run)
    data = write_inventory(PROFILE, source_revision=names.source_revision,
                           uncommitted=names.uncommitted,
                           components=inventory_components(record, names))
    digest = hashlib.sha256(data).hexdigest()
    metadata = {"arrived-by": "load", "principal": _gcloud_account(run),
                "tool-revision": names.source_revision}
    # gcloud reads the metadata as one comma-separated list of key=value pairs.
    commas = [f"the metadata {key}={value!r} holds a comma" for key, value in metadata.items()
              if "," in value]
    if commas:
        raise LoadRefused("wrote no inventory:\n" + "\n".join(f"  {line}" for line in commas))
    target = f"gs://{destination.inventory_bucket}/{INVENTORIES}/sha256-{digest}.cdx.json"
    dist_dir = root / ".dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dist_dir) as scratch:
        source = Path(scratch) / f"sha256-{digest}.cdx.json"
        source.write_bytes(data)
        copied = run(["gcloud", "storage", "cp", str(source), target, "--if-generation-match=0",
                      f"--content-type={CONTENT_TYPE}",
                      "--custom-metadata=" + ",".join(f"{key}={value}"
                                                      for key, value in metadata.items())],
                     stdout=sys.stderr)
    if copied.returncode != 0:
        held = run(["gcloud", "storage", "cat", target], capture_output=True)
        if held.returncode != 0 or hashlib.sha256(held.stdout).hexdigest() != digest:
            reason = (f"the object there hashes to {hashlib.sha256(held.stdout).hexdigest()}"
                      if held.returncode == 0 else "no object there could be read back")
            raise LoadRefused(f"could not store the inventory as {target}, and {reason}; "
                              "gcloud's own report is above")
    return digest, copied.returncode == 0


STAGES = {"wheels": load_wheels, "images": load_images, "charts": load_charts,
          "cli": load_cli}


def main(argv: list[str] | None = None, run: Run = subprocess.run, root: Path = REPO_ROOT,
         ignored: Callable[[Path], Ignored] = ignored_under) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name, variable in PARAMETERS.items():
        parser.add_argument(f"--{name}", default="", help=f"the destination's {variable}")
    steps = parser.add_subparsers(dest="step", required=True)
    built = steps.add_parser("build", help="build everything once and write the build record")
    built.add_argument("--pack-image", default="",
                       help="the packing image, <ref>@sha256:<digest> (HELM_PACK_IMAGE)")
    for stage in STAGES:
        steps.add_parser(stage, help=f"push the build's {stage} to their store")
    steps.add_parser("inventory", help="store the build's inventory once every artifact is "
                                       "pushed, and print its digest")
    arguments = parser.parse_args(argv)
    destination = Destination(arguments.project, arguments.location, arguments.prefix,
                              arguments.inventory_bucket)
    step = "inventory" if arguments.step == "inventory" else f"load-{arguments.step}"
    try:
        if arguments.step == "inventory":
            digest, stored = inventory(destination, root, run)
            print(f"{step}: " + ("stored the build's inventory in" if stored else
                                 "found the build's inventory, these bytes, already in")
                  + f" {destination.inventory_bucket}", file=sys.stderr)
            print(f"OK: simple-compute-market inventory sha256:{digest}")
            return 0
        if arguments.step == "build":
            record = build(destination, arguments.pack_image, root, run, ignored)
            report = (f"built {Names(record['source-revision'], record['uncommitted']).revision}"
                      f" and wrote its record, {RECORD}")
        else:
            STAGES[arguments.step](destination, root, run)
            report = f"pushed the build's {arguments.step} and recorded them in {RECORD}"
    except subprocess.CalledProcessError as error:
        command = " ".join(map(str, error.cmd))
        print(f"{step}: `{command}` failed with exit status {error.returncode}",
              file=sys.stderr)
        return 1
    except (LoadRefused, DeclarationError, MissingWheels, PackingRefused, PackageRefused,
            BomRefused, OSError) as error:
        for line in str(error).splitlines():
            print(f"{step}: {line}", file=sys.stderr)
        return 1
    print(f"{step}: {report}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
