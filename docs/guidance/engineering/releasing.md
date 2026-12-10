---
tags: [engineering, releasing]
---

# Releasing

How built artifacts become a release: where they are stored and how their
qualification is recorded. How an artifact is built is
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
