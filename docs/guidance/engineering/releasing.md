---
tags: [engineering, releasing]
---

# Releasing

How built artifacts become a release: where they are stored, how their
qualification is recorded, and how the release is described to its users. How an artifact is built is
[Packaging](packaging.md), what its version number signals is
[Versioning](versioning.md), and how a pinned release is deployed is
[Deployment](deployment.md).

## A store is named for the kind of artifact it holds

A registry or artifact repository is named for the kind of artifact it stores, such
as images, charts, or Python distributions, never for a stage of qualification such
as candidate or released. Whether an artifact is qualified is a fact about one
version, recorded by its tags, the pins that name it, or a release record. It is
never shown by copying the artifact into a differently named store, which gives one
artifact two addresses.

## Release notes are written for the release's users

A release's notes tell the people who use it what they can now do that they could
not before, what they must do or expect on upgrading, and what the release does not
yet do. They are written in those readers' terms:

- Each item opens with what a reader can now do or must now do, and names the
  command, setting or behaviour they will meet, before anything about how it works.
- What an operator must do on upgrading comes before the features.
- Items are grouped by the goal they serve and, within it, by who uses them, such as
  buyers, sellers or operators.
- A limit is stated as what a reader meets, not as the work that will remove it.
- Names a reader never meets stay out of the items: internal change and design
  identifiers, module and package paths, and issue or pull request numbers. Work no
  user sees is left out, or set apart for contributors.

A repository states its own form for its notes, such as their sections and headings,
in the document describing how it releases.
