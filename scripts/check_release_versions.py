#!/usr/bin/env python3
"""Refuse a component version that an earlier marketplace release recorded with
other contents.

A published version is permanent, so a version whose contents changed must be a
new version. Every marketplace release records its components' content
identities in the bill of materials its tag carries
(`manifests/release-bom.cdx.json`, read by `scripts/release_bom.py`), in layout
1 or 2. This check reads the record at every `marketplace-v*` tag that carries
one, except the tag being checked, and refuses a wheel whose distribution and
version a record names with another SHA-256, or a chart whose version a record
names with another identity in that record's own layout: a layout-1 record's
content digest, or a layout-2 record's package SHA-256. A refusal names the
component and the release that recorded it, and means "bump the version"; the
check never chooses one.

Every earlier record is read, not only the newest, so that a version lowered back
to one released two releases ago is refused too, and so that no rule about
version order is needed.

Its subject is one of two, and it never packs:

- `--package`, a chart package, with the declared wheels in the wheelhouse
  (`.dist`, built by `make dist`), as a load checks what it has just built: the
  package is judged by its own members and bytes (the build-inventory wheel's
  `read_chart_package`), so it yields both identities: its SHA-256, and the
  content digest of its members (`release_bom.content_digest`);
- `--tag`, that tag's own committed bill of materials, with no build, as the cut
  checks the record about to be pushed.

A record holds its chart in one identity, so a record subject is compared with
an earlier record of the other layout naming its chart's version by nothing this
check can compute offline. That pair is refused, telling the user to bump the
chart.

It reads git and nothing else: no package registry. It therefore guards the
versions recorded releases name, and not a version a registry received by other
means. Its result names every tag it compared, on a refusal as on a pass, so a
refusal against one record says which others the subject was compared with.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from release_bom import (
    PATH,
    Bom,
    BomError,
    BomRefused,
    PackageRefused,
    content_digest,
    ignored_under,
    parse,
    read_chart_package,
)
from release_components import (
    DECLARATION_PATH,
    REPO_ROOT,
    DeclarationError,
    chart_field,
    declared_wheels,
    load,
    normalise_distribution,
    project_version,
)

TAG_PREFIX = "marketplace-v"


@dataclass(frozen=True)
class Identity:
    """One versioned component of the subject: its bom-ref, its version, and each
    identity the subject knows it by — a wheel's SHA-256; a chart's package
    SHA-256, its content digest, or both when the subject is the package itself."""

    bom_ref: str
    version: str
    sha256: str | None
    content_digest: str | None = None


@dataclass(frozen=True)
class Record:
    tag: str
    bom: Bom


def git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    """Run git in the repository at `root`, returning the completed process."""
    return subprocess.run(["git", *args], cwd=root, capture_output=True)


def _git_out(root: Path, *args: str) -> bytes:
    result = git(root, *args)
    if result.returncode != 0:
        raise BomError(f"git {' '.join(args)} failed: "
                       f"{result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout


def tag_name(tag: str) -> str:
    return tag.removeprefix("refs/tags/")


def committed_bom(root: Path, revision: str) -> bytes | None:
    """The bill of materials committed at `revision`, or None where it has none."""
    if git(root, "cat-file", "-e", f"{revision}:{PATH}").returncode != 0:
        return None
    return _git_out(root, "show", f"{revision}:{PATH}")


def recorded_releases(root: Path, exclude: str | None = None) -> list[Record]:
    """The record of every marketplace release tag carrying one, but `exclude`.

    A record in a layout this reader does not know is refused, not skipped: a
    record skipped would leave its versions unguarded.
    """
    # `lstrip=2` drops exactly `refs/tags/`, where `short` would keep `tags/`
    # for a tag a branch of the same name shadows, and the record be missed.
    listing = _git_out(root, "for-each-ref", "--format=%(refname:lstrip=2)",
                       f"refs/tags/{TAG_PREFIX}*").decode("utf-8")
    excluded = tag_name(exclude) if exclude else None
    records = []
    for tag in listing.split():
        if tag == excluded:
            continue
        data = committed_bom(root, f"refs/tags/{tag}")
        if data is not None:
            records.append(Record(tag=tag, bom=parse(data, f"{tag}:{PATH}")))
    return records


def subject_of(bom: Bom) -> list[Identity]:
    """The versioned components of a bill of materials, its wheels and its chart,
    each in the identity its layout records."""
    subject = []
    for component in bom.components:
        if component.kind not in ("wheel", "chart") or component.version is None:
            continue
        if component.kind == "chart" and bom.layout == "1":
            subject.append(Identity(component.bom_ref, component.version, None,
                                    component.identity))
        else:
            subject.append(Identity(component.bom_ref, component.version, component.identity))
    return subject


def package_subject(root: Path, dist_dir: Path, package: Path) -> list[Identity]:
    """The declared wheels in `dist_dir` and the chart package `package`, judged
    by its members against the declared chart's directory."""
    components = load(root / DECLARATION_PATH)
    wheels = declared_wheels(components, root, dist_dir)
    missing = [wheel.name for wheel in wheels if not wheel.is_file()]
    if missing:
        raise BomError(f"{dist_dir} holds no wheel for {len(missing)} declared "
                       "distribution(s); build the wheelhouse with `make dist`: "
                       + ", ".join(missing))
    subject = []
    for entry, wheel in zip(components.distributions, wheels):
        subject.append(Identity(f"wheel/{entry.dist}", project_version(root, entry),
                                hashlib.sha256(wheel.read_bytes()).hexdigest()))
    chart_dir = root / components.chart.path
    if not package.is_file():
        raise BomError(f"there is no chart package at {package}")
    chart = read_chart_package(package, ignored=ignored_under(chart_dir))
    declared = chart_field((chart_dir / "Chart.yaml").read_text(encoding="utf-8"), "name")
    if chart.name != declared:
        raise BomError(f"{package.name} is a package of the chart {chart.name}, not of the "
                       f"declared chart {declared} ({components.chart.path})")
    subject.append(Identity(f"chart/{chart.name}", chart.version, chart.sha256,
                            content_digest(chart)))
    return subject


def _key(component: Identity) -> tuple[str, str]:
    """What a published version is keyed by. A wheel's distribution is compared as
    PyPI compares project names, so a respelling of it is still the same project."""
    kind, _, name = component.bom_ref.partition("/")
    if kind == "wheel":
        name = normalise_distribution(name)
    return f"{kind}/{name}", component.version


def _compared(subject: Identity, recorded: Identity) -> tuple[str, str | None, str]:
    """The identity a record holds a component in, the subject's of that kind
    (None where the subject does not know it), and its name."""
    if recorded.content_digest is not None:
        return recorded.content_digest, subject.content_digest, "content digest"
    if subject.bom_ref.startswith("wheel/"):
        return recorded.sha256 or "", subject.sha256, "SHA-256"
    return recorded.sha256 or "", subject.sha256, "package SHA-256"


def violations(subject: list[Identity], records: list[Record]) -> list[str]:
    """Each subject component whose version a record names with other contents,
    or in an identity the subject cannot be compared in."""
    recorded: dict[tuple[str, str], list[tuple[Identity, Record]]] = {}
    for record in records:
        for component in subject_of(record.bom):
            recorded.setdefault(_key(component), []).append((component, record))
    problems = []
    for component in subject:
        for earlier, record in recorded.get(_key(component), []):
            theirs, ours, kind = _compared(component, earlier)
            if ours is None:
                problems.append(
                    f"{component.bom_ref} {component.version}: {record.tag} records that "
                    f"version in layout {record.bom.layout}, by its {kind}, which cannot be "
                    "computed offline from a record in the other layout; bump the chart's "
                    "version")
            elif ours != theirs:
                problems.append(f"{component.bom_ref} {component.version}: its {kind} is "
                                f"{ours}, but {record.tag} recorded that version as "
                                f"{theirs}; bump its version")
    return problems


def check(root: Path = REPO_ROOT, tag: str | None = None, package: Path | None = None,
          dist_dir: Path | None = None) -> tuple[list[str], str]:
    """The refusals for the subject `tag` or `package` names, and a summary naming
    every tag compared."""
    if tag and package:
        raise BomError("name one subject, a chart package or a tag, not both")
    if tag:
        data = committed_bom(root, f"refs/tags/{tag_name(tag)}")
        if data is None:
            raise BomError(f"{tag_name(tag)} carries no {PATH}")
        subject = subject_of(parse(data, f"{tag_name(tag)}:{PATH}"))
        described = f"{tag_name(tag)}'s record"
    elif package:
        subject = package_subject(root, dist_dir or root / ".dist", package)
        described = f"the wheelhouse and {package.name}"
    else:
        raise BomError("name the subject: PACKAGE=<the chart package>, with the wheelhouse "
                       "in .dist, or TAG=marketplace-v<semver>")
    records = recorded_releases(root, exclude=tag)
    if not records:
        return [], (f"no earlier marketplace release carries a bill of materials, so there "
                    f"is nothing to compare {described} with")
    tags = ", ".join(record.tag for record in records)
    problems = violations(subject, records)
    if problems:
        return problems, f"compared {described} with every earlier record ({tags})"
    return [], (f"{len(subject)} versioned components of {described} match every earlier "
                f"record ({tags})")


def main(argv: list[str] | None = None, root: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--package", type=Path,
                        help="check this chart package, with the wheelhouse in .dist")
    parser.add_argument("--tag", help="check this marketplace-v<semver> tag's own record, "
                                      "with no build")
    arguments = parser.parse_args(argv)
    try:
        problems, summary = check(root, tag=arguments.tag, package=arguments.package)
    except (BomError, BomRefused, PackageRefused, DeclarationError) as error:
        print(f"check-release-versions: {error}", file=sys.stderr)
        return 1
    if problems:
        print("check-release-versions:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        print(f"check-release-versions: {summary}.", file=sys.stderr)
        return 1
    print(f"OK: {summary}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
