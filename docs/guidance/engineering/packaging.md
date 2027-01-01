---
tags: [engineering, packaging]
---

# Packaging

How a repository's packages get their environments, locks, and images without a list
anyone maintains by hand, which tool version writes a lock, and how what an artifact
holds is checked and published. Each tool's form of these rules is a file of its own:
[Packaging Python](packaging-python.md), [Packaging with uv](packaging-uv.md),
[Packaging with Hatchling](packaging-hatchling.md), and [Packaging with
Docker](packaging-docker.md).

## Nothing is maintained by hand

Every packaging rule replaces a list someone would otherwise maintain by hand. A
project's manifest declares its own dependencies ([Dependencies](dependencies.md),
"Declare what you import"), and nothing that builds, locks, or installs copies what
the manifests and locks already say: no build script, image definition, or CI
workflow names the set of internal packages or repeats a version a project declares.
Whatever needs that set derives it from the project's lock when it runs, so no caller
lists it ([Packaging with uv](packaging-uv.md), "Refreshing a same-version wheel"). A
list that chooses some packages for a purpose of its own, such as those a release
publishes, is a choice rather than a copy, and is kept where the choice is made; a
document that repeats the manifests for its reader is checked against them.

## One declaration of the runtime version

Nothing chooses the runtime version independently. One declaration states it, every
environment and image reads that declaration, and the one copy that cannot read it is
checked against it ([Packaging with uv](packaging-uv.md), "The runtime version reaches
every consumer"; [Packaging with Docker](packaging-docker.md), "One runtime version").

## A lock is written by a stated version of its tool

Releases of a tool may write the same lock differently, so two contributors on
different releases rewrite each other's locks. A repository states the version of the
tool that writes each committed lock, exact or a minimum as the tool's own file says,
and a command that writes the lock refuses a version outside it. Where the lock
records its format's revision, a check fails on a lock carrying any other than the one
the stated version writes.

Only a command meant to change a lock writes it. Every other install, in an image or
outside one, installs what the committed lock records and fails where the lock does
not satisfy its project's manifest.

## An artifact whose name outlives a build is packed deterministically

Where an artifact's name outlives the build that made it, such as a chart's or a
distribution's version, it is packed deterministically under a toolchain the
repository declares, the tool's version and every setting that reaches the bytes,
such as a fixed timestamp, so an unchanged artifact rebuilt keeps its digest and a
store already holding its name finds the same bytes. An artifact named per build, such
as an image tagged with its revision, need not be: it is promoted, never rebuilt
([Releasing, "An artifact is identified by its digest"](releasing.md#an-artifact-is-identified-by-its-digest)).

## An artifact is checked by its own contents

A check of what an artifact holds, such as that it holds no ignored file or no secret,
reads the artifact's own members, never the working tree it was packed from: a file
packed and since deleted, or one a build step wrote into the package, is in the
artifact and absent from the tree. An ignored-file check asks the version control
system about each of the package's member paths, such as with `git check-ignore` over
them, never lists the tree's ignored files.

What is published is the artifact that was checked. It is packed once, and the step
that publishes it takes that artifact and refuses one changed since its checks. A
publish command that packs again, as some do when given a directory, publishes an
artifact no check read.

An image's members do not keep the paths they were copied from, so its ignored-file
check asks about the paths its build copies from the tree, before building, and
refuses an ignored one, since a status report that omits ignored files calls that
tree clean. A build from a snapshot of the version control system's own file list,
such as the tree `git add -A` would stage, extracted with `git archive`, copies no
ignored path from the tree, and so meets the check. Built packages the build installs
by a locked digest are outside it.

A package whose members its build generates, such as compiled output, holds paths the
version control system ignores by design. Its ignored-file check admits an ignored
member only where the build reports having written it. The build makes that report as
it writes, never by listing its output directory, which would admit a file an earlier
build left there. The check also asks about the paths the build reads from the tree,
as an image's does, since an ignored file the build reads can reach the artifact
inside a generated one. Dependencies installed from the lock are outside it.

## Internal packages are consumed as built artifacts

Internal distributions are built as artifacts into one store of built packages, and
every project consumes them from there; a project never resolves a sibling through the
sibling's source path. A distribution is *internal* to a project when the project's
lock resolves it from that store. A lock that resolves anything from another local
directory is an error, except from a folder that holds
[another repository's vendored artifacts](cross-repository.md#another-repositorys-artifacts-are-vendored-by-one-target).

## Packaging checks run before a commit

Passing tests prove nothing about the next rebuild: they may have run against an
environment a missing or hand-maintained refresh left stale, and the next environment
built from the locks fails instead. So once the tests covering a piece of work pass,
the packaging checks run, and every failure they report is resolved before the work is
committed.
