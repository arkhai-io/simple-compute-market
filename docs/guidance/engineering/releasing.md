---
tags: [engineering, releasing]
---

# Releasing

How built artifacts become a release: where they are stored, how a build is described,
loaded and promoted, where what runs is recorded, how their qualification is recorded,
and how the release is described to its users. How an artifact is built is
[Packaging](packaging.md), what its version number signals is
[Versioning](versioning.md), and how a pinned release is deployed is
[Deployment](deployment.md).

A *build* is the set of artifacts one run produces from one source revision. An
*environment* is a set of artifact stores and the deployments that run from them, such
as a development or a production environment. A *load* puts a build's artifacts into
an environment's stores; *promotion* copies a build from one environment's stores into
another's.

## A store is named for the kind of artifact it holds

A registry or artifact repository is named for the kind of artifact it stores, such
as images, charts, or Python distributions, never for a stage of qualification such
as candidate or released. Whether an artifact is qualified is a fact about one
version, recorded by its tags, the pins that name it, or a release record. It is
never shown by copying the artifact into a differently named store, which gives one
artifact two addresses.

## A build is described by its inventory

A build's *inventory* is a document, written by the repository's own tooling, that
lists every artifact of the build by digest, with the source revision the build came
from and whether the working tree held changes that revision does not. A build is
identified by its inventory's digest, never by its revision: one revision may yield
many builds, clean or not, and each has its own inventory, so a later build of the
same revision is a new build and never the earlier one corrected. An inventory is
never amended: a correction is a new inventory. A release's record is derived from the
inventory that ran where the release was qualified, never assembled separately, so
the record names the bytes that were qualified.

## An uncommitted build is never promoted or released

A build whose inventory records uncommitted changes names its artifacts distinctly
from any committed build's, so it never takes a name a committed build holds or will
hold. It may be loaded into any environment, but it is never promoted or released: no
revision reproduces its source, so nothing can check it against one.

## A repository's artifacts are built, deployed and validated together

A deployment draws every artifact it runs of one repository from one build, named by
its inventory, never from several, and a validation names the inventory of the build
it validated: a combination of artifacts no build produced is one no test ran
against. A deployment may run only some of a build's artifacts, and the builds of
different repositories it runs are independent of one another.

## A load makes a build deployable and deploys nothing

A load puts a build's artifacts into the environment's stores and stores its inventory
there, which makes the build one the environment's deployments may run. It deploys
nothing: what an environment runs changes only by a deployment, which names the
inventory it runs. A load writes into the stores named for each kind of artifact,
never into a store of its own for builds not yet deployed
([A store is named for the kind of artifact it holds](#a-store-is-named-for-the-kind-of-artifact-it-holds)).

## Only a load overwrites

A load may write a build over what an environment's stores hold, in any environment:
it is the operator's explicit act of putting a build where it is wanted, a fix urgent
enough to go straight to production included. Promotion copies by digest the
artifacts of a build a deployment in the source environment runs, whether or not a
tag there still names them; it never rebuilds them and never overwrites. Builds are
promoted rather than rebuilt, so the bytes a later environment runs are the bytes an
earlier one validated; a rebuild, even of the same revision, is a new build
([A build is described by its inventory](#a-build-is-described-by-its-inventory)).
Where the target already holds an artifact's name, promotion proceeds only if it holds
the same bytes, and otherwise refuses, so a repeated promotion changes nothing and
succeeds. Loading into one environment and promoting onward is the usual practice,
not a requirement.

## What runs is recorded apart from what is built and how it is deployed

What a build consists of, how builds are deployed, and what each environment has run
and runs now are three records with three owners. The repository that builds an
artifact records its builds' inventories and its releases. Whatever defines the
deployments, such as a repository of deployment definitions, records how builds are
deployed. What an environment runs is recorded by whoever deploys, in a record whose
one purpose is deployed state, such as a repository a GitOps controller reads, a
deployment tool's state, or a store of deployment records
([Repository content, "A repository serves the one purpose it states"](repository-content.md#a-repository-serves-the-one-purpose-it-states)).
A record of what runs kept beside either of the others changes with no change to what
they describe, so it is wrong from the first deployment that does not update it, and
it ties them to environments they do not own.

## An artifact is identified by its digest

An artifact's identity is its digest, as its build's inventory records it. Consumers
compare digests, and never rebuild an artifact to compare it. A tag is a pointer a
load may move, so a deployment selects an image by its digest, never by a tag, and
checks every other artifact against its digest before deploying
([Deployment, "A deployment checks before it deploys, through the same command"](deployment.md#a-deployment-checks-before-it-deploys-through-the-same-command)).
A changed artifact whose name a target already holds is promoted there only under a
new name, since promotion refuses other bytes under a name the target holds
([Only a load overwrites](#only-a-load-overwrites)).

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
