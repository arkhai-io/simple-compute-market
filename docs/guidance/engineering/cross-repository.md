---
tags: [engineering, cross-repository]
---

# Across repositories

How one repository uses what another produces: what a repository offers the others
that use it, and how a repository takes in another's artifacts. How a repository
consumes its own packages is [Packaging](packaging.md), and what it may say about
another is [Repository content](repository-content.md).

## A repository offers its consumers commands, not internals

What another repository needs to run of this one, such as a check of an artifact or
a record, is offered as a command with a stable interface, never as a script path or
a module of its source tree. A library it publishes as a package is an interface
too, and a consumer imports it as it would any other. A check a consumer runs needs
no credentials, and its verdict depends only on the checkout and the inputs it is
given, so it runs in the consumer's own build and answers the same there as
anywhere. It may fetch what it runs with, such as a published library it imports,
only from a public store and only by a digest its checkout pins, refusing any other
bytes. Its verdict is its exit status: on success it prints one line beginning
`OK:`, and each refusal goes to standard error, naming what it refused. The
command's name, parameters and output are the interface, changed as any published
interface is ([Versioning](versioning.md)). A command that writes somewhere takes
its destination as parameters, such as a project and a location, never as the name
of a consumer's environment, so the producer holds no map of environments it does
not own.

## Another repository's artifacts are vendored by one target

Where a repository consumes artifacts of another that it is developed alongside, one
build target fills one local folder with them, and everything that locks, installs or
builds takes them from that folder. The target takes their source as a parameter: the
store they are published to, a directory of built artifacts, or a checkout of the
other repository, which it builds. No manifest, lock or build script names the
source, so a change spanning both repositories can be developed against a build not
yet published or committed.

A pin file, the one place the published store is named, gives each artifact's version
and digest, and the target refuses bytes that do not match it. Naming a checkout
always builds that checkout, even where the folder already holds the pinned
artifacts, and re-pins to the result. That pin is for local work: a committed pin
names a published version and its store, and a check refuses any other.

A dependency released on its own schedule to a package index is locked from that
index as usual, and needs no such folder.
