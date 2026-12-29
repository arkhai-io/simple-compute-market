---
tags: [repository]
---

# Repository Engineering Guidance

The entry for every agent working in this repository: that it works its changes
through the change workflow, what every session reads, where each layer of its
guidance lives and where its tags are, what each document under `docs/development/`
may contain, the exceptions to shared guidance that span its systems, and the rules
for any agent's actions here, whatever the task. It holds
only what can be nowhere else: a topic's repository rules are in its file under
`docs/guidance/repository/`, its description in `docs/development/`, and a check's
scope sits beside the check.

## The change workflow

This repository works its changes through the change workflow, the installed
distribution `arkhai-change-workflow`, whose `change-workflow` command carries its
skills, its guidance, its specification and companion, and its handbook. What the
workflow does is `change-workflow`'s specification and companion, and how the owner
operates it is its handbook, each named by `change-workflow config --json`'s
`workflow` fields. This repository's committed configuration,
`.agents/workflow.toml`, declares the workflow versions it accepts (`[workflow]
version`), and each checkout's local configuration, `.agents/workflow.local.toml`,
which Git ignores, is written from `.agents/workflow.local.template.toml`. Install the
workflow to drive a change; setting it up is its handbook's. The repository builds,
tests, and releases without it; only the checks the workflow's steps run, `make
check-repository` among them, need it, and the `Makefile` has the workflow's targets
only where it is installed.

## What every session reads

Every session reads these before changing code or specifications, whether or not it
runs a step of the workflow; a step loads the same documents through `change-workflow
config load`, which gives the engineering guidance the checkout's local configuration
points at, the workflow's guidance the installed distribution ships, then
`load.common` in `.agents/workflow.toml`.

| Path | What it holds |
|---|---|
| `AGENTS.md` | This entry |
| [`docs/guidance/engineering/`](docs/guidance/engineering/README.md) | Every Markdown file beneath it: the engineering guidance |
| The installed workflow's guidance, which `change-workflow config load` prints | The change workflow's guidance |
| [`docs/guidance/repository/`](docs/guidance/repository/README.md) | Every Markdown file beneath it: this repository's rules spanning its systems |
| [`openspec/README.md`](openspec/README.md) | This repository's OpenSpec guide: where each document goes, its closeout parts and their checks |
| [`docs/development/ARCHITECTURE.md`](docs/development/ARCHITECTURE.md) | The description of the system: its shape, package layers, authorities, vocabulary, and flows |
| [`docs/development/TESTING.md`](docs/development/TESTING.md) | The description of its tests: where they run, its lanes, its canonical deal, and its doubles |
| [`docs/development/DEPLOYMENT_AND_CONFIG.md`](docs/development/DEPLOYMENT_AND_CONFIG.md) | The description of how its services are configured and deployed: its stacks, charts, releases, and migrations |

A session working on a capability reads, beside its specification and companion,
every other Markdown file in its directory under `openspec/specs/` but its
`index.md`: the capability's own guidance.

## Where the guidance lives

The guidance has three layers — engineering, the change workflow's, and this
repository's — as `arkhai-change-workflow`'s guidance, "The layers of guidance",
defines them. Each layer's directory has a README describing the layer, how its files
are organized, and its tag table — the engineering and repository layers' under
`docs/guidance/`, the workflow's in the installed distribution; its files sit beside
it, each named by its subject and carrying its tags in its frontmatter. This
repository's guidance is this file, `openspec/README.md`, the rules spanning its
systems under `docs/guidance/repository/`, the description documents under
`docs/development/`, and, beside each capability, the guidance files in its directory
under `openspec/specs/` other than its `spec.md`, its companion, and its `index.md`.
What the owner or an operator does is in the handbooks, outside the guidance: the
[operator handbook](docs/operator-handbook.md), the [release
handbook](docs/release-handbook.md), and the installed workflow's handbook.

| Layer | Guidance |
|---|---|
| engineering | [`docs/guidance/engineering/`](docs/guidance/engineering/README.md) |
| workflow | The installed `arkhai-change-workflow`'s guidance, the directory `change-workflow config --json` names as `workflow.guidance` |
| repository | `AGENTS.md` |
| repository | [`docs/guidance/repository/`](docs/guidance/repository/README.md) |
| repository | [`openspec/README.md`](openspec/README.md) |
| repository | [`docs/development/ARCHITECTURE.md`](docs/development/ARCHITECTURE.md) |
| repository | [`docs/development/TESTING.md`](docs/development/TESTING.md) |
| repository | [`docs/development/DEPLOYMENT_AND_CONFIG.md`](docs/development/DEPLOYMENT_AND_CONFIG.md) |

Where each kind of knowledge goes is
[`openspec/README.md`, "Documentation placement"](openspec/README.md#documentation-placement),
and what each document under `docs/development/` may contain is
"[Documentation placement](#documentation-placement)" below.

Three of the roles the workflow's guidance names, found from here; the capability
index and the cross-system documents are named in `openspec/README.md`:

| Role | Here |
|---|---|
| The repository's own closeout parts, run after campaign index currency | [`openspec/README.md`, "This repository's closeout parts"](openspec/README.md#this-repositorys-closeout-parts) |
| The checks the workflow's closeout parts run | [`openspec/README.md`, "The checks the workflow's parts run here"](openspec/README.md#the-checks-the-workflows-parts-run-here) |
| The repository's roadmap | [`docs/development/ROADMAP.md`](docs/development/ROADMAP.md) |

This repository's tags are the table in
[`docs/guidance/repository/README.md`, "Tags"](docs/guidance/repository/README.md#tags),
beside the shared layers' tables.

## Documentation placement

Where each kind of statement goes, and which capability owns it, is
[`openspec/README.md`, "Documentation placement"](openspec/README.md#documentation-placement).
The documents under `docs/development/` describe the system or hold a developer's
procedures, each one kind of material
([`documentation.md`, "A document holds one kind of material"](docs/guidance/engineering/documentation.md#a-document-holds-one-kind-of-material)).
Every session loads the three description documents whole, so each holds only what
this table gives it and links everything else.

| Document | Holds | Held elsewhere |
|---|---|---|
| [`ARCHITECTURE.md`](docs/development/ARCHITECTURE.md) | The description of the system across its capabilities: its shape and who operates it, its package layers and kit areas as a map, its runtime services, which party or component is the authority for each kind of state, the shared vocabulary and identifiers, each major flow as a short sequence across services, and the deployment topology | One capability's contract, explanation, rules, and procedures, as [`ARCHITECTURE.md`, "What this document holds"](docs/development/ARCHITECTURE.md#what-this-document-holds) and [`openspec/README.md`, "Documentation placement"](openspec/README.md#documentation-placement) place them |
| [`TESTING.md`](docs/development/TESTING.md) | The description of the tests: where each level runs, the end-to-end lanes, the canonical deal, and the doubles | A rule for writing or placing a test, in the testing files under `docs/guidance/repository/`; one capability's tests, in its `testing.md`; the commands that run them, in the validation runbook |
| [`DEPLOYMENT_AND_CONFIG.md`](docs/development/DEPLOYMENT_AND_CONFIG.md) | The description of how services resolve their configuration and are deployed: the stacks, the charts, the release topology, persistence, and migrations at startup | A rule for configuration, a stack, a chart or a migration, in its file under `docs/guidance/repository/`; one capability's configuration keys, in its `configuration.md`; what an operator does, in the operator handbook |
| [`ROADMAP.md`](docs/development/ROADMAP.md) | The goals pursued and completed, the value each delivers, what is true of each today, what completes it, and which change owns each open gap | Readiness, sequencing and tasks, in the changes and their index; what the system is, in the description documents |
| [`VALIDATION_RUNBOOK.md`](docs/development/VALIDATION_RUNBOOK.md) | A developer's procedures: running the lanes and the full validation, rendering the charts, qualifying a purchase | Description and rules, which it links |
| [`ISSUE_DISCOVERY.md`](docs/development/ISSUE_DISCOVERY.md) | The issue-discovery harness: its commands, its artifacts, and how it files what it finds | Everything else |

Beside them, `ARCHITECTURE.toml` is the data `make check-architecture` holds the
package rules with
([`package-layers.md`](docs/guidance/repository/package-layers.md)), and `diagrams/`
holds the description documents' diagrams, each source beside its export
([`diagrams.md`](docs/guidance/repository/diagrams.md)).

## Exceptions to shared guidance

Written rules are kept as [`rules.md`](docs/guidance/engineering/rules.md) says. The
exceptions this repository declares to shared guidance across several of its
systems, as
[`rules.md`, "When an exception is expected"](docs/guidance/engineering/rules.md#when-an-exception-is-expected)
admits them, are the rows below; an exception that applies to one capability is a
row of the table in a guidance file beside it. Here, work that does not meet a shared
rule is no exception: it is deferred work, recorded where "Deferred work" below says.

| Shared rule | Kind | Here | Reason |
|---|---|---|---|
| [`repository-content.md`, "In a public repository"](docs/guidance/engineering/repository-content.md#in-a-public-repository) | selects | This repository is public, its local development configuration included, which is public by design | It is published openly, and what enters it stays readable after a later edit removes it |
| [`configuration.md`, "Secrets travel in a secret profile or overlay file"](docs/guidance/engineering/configuration.md#secrets-travel-in-a-secret-profile-or-overlay-file) | overrides | The storefronts, the provisioning service and the registries read their signing credential from a file their configuration names, mounted from a Secret, never as a setting their configuration layers | The [identity specification](openspec/specs/marketplace-identity/spec.md) keeps the credential from the configuration loader |
| [`documentation.md`, "A document holds one kind of material"](docs/guidance/engineering/documentation.md#a-document-holds-one-kind-of-material) | overrides | A capability's tagged `configuration.md`, a guidance file beside its `spec.md` and its configuration reference, may state the keys, types, defaults, precedence and refusals a reader needs to prepare valid configuration, citing the owning specification for the observable behaviour and the handbook for procedures, and holds setting reference material alone ([`openspec/README.md`, "Documentation placement"](openspec/README.md#documentation-placement)) | A reader prepares valid configuration from one reference, kept beside the capability's specification |
| [`documentation.md`, "Citations resolve"](docs/guidance/engineering/documentation.md#citations-resolve) | overrides | Two cited paths need not exist on the branch: the change workflow's local configuration, `.agents/workflow.local.toml`, which Git ignores, and a release's bill of materials, `manifests/release-bom.cdx.json`, which only its release branch holds; `make check-doc-citations` admits the first alone (`LOCAL_ONLY` in `scripts/check_doc_citations.py`), and `make check-citations` the second (`RELEASE_ONLY` in `scripts/check_citations.py`) | The local configuration is each checkout's own by design, written from the committed `.agents/workflow.local.template.toml`, and the bill of materials is committed only at a release's cut, so no development branch holds either, and the documents describing them must still name where they are |
| [`repository-content.md`, "In a public repository"](docs/guidance/engineering/repository-content.md#in-a-public-repository), its run artifacts | overrides | One run artifact is admitted: a marketplace release's bill of materials, committed at the cut as `manifests/release-bom.cdx.json` on its release branch ([`published-packages.md`, "The bill of materials"](docs/guidance/repository/published-packages.md#the-bill-of-materials)). It holds content identities only — versions, digests, the source revision and the public repository link — and names no registry host, project or path, and `make check-release-record` refuses any field or URL its layout does not admit ([`published-packages.md`, "The release record"](docs/guidance/repository/published-packages.md#the-release-record)) | A release is recorded in the repository it was built from, and the record is enforced to hold nothing the public case refuses rather than promised to |
| [`repository-content.md`, "No credentials"](docs/guidance/engineering/repository-content.md#no-credentials) | overrides | The Ansible collections' archives under [`provisioning/compute/service/collections/`](provisioning/compute/service/collections/README.md) hold their projects' own tests, a few sample private keys among them. The public-content check admits those archives alone, each by its path and SHA-256 (`scripts/reviewed-binaries.toml`) | The keys are fixtures their projects publish, and nothing here uses one; an archive without them would fail the collection's own checksums, by which `ansible-galaxy` checks what it installs |

## Rules for every agent here

### Public repository discipline

What enters a repository follows
[`repository-content.md`](docs/guidance/engineering/repository-content.md), whose
public case this repository selects ("Exceptions to shared guidance" above); a
change's documents are as public as its code (`arkhai-change-workflow`'s guidance, "A
change's documents are as public as its code"). Some work here is paired with work in
separate private repositories. That pairing never appears here.

The public-content checks and the secret scan run in the repository's Git hooks, the
guarded push, and CI
([`market-change-workflow`'s "Public repository content checks"](openspec/specs/market-change-workflow/README.md#public-repository-content-checks)):
an agent pushes through `make push-branch`, and no guard test uses a real
identifier.

### Deferred work

Deferred work goes where `arkhai-change-workflow`'s guidance, "Deferred work", says:
here, an unowned gap is a row in `openspec/changes/README.md` or the roadmap.
This repository does not use GitHub Issues for its own work; the issue-discovery
harness files its own issues (`docs/development/ISSUE_DISCOVERY.md`).

### Domain docs

Terms live where `arkhai-change-workflow`'s guidance, "Where terms live",
says, and follow [`docs/guidance/engineering/terms.md`](docs/guidance/engineering/terms.md).
Here the market's cross-subsystem terms live in
[`docs/development/ARCHITECTURE.md`, "Shared vocabulary and identities"](docs/development/ARCHITECTURE.md#shared-vocabulary-and-identities),
whose "One name per concept" names the synonyms ruled out, and "capability", a term of
documentation placement, in
[`openspec/README.md`, "What a capability is"](openspec/README.md#what-a-capability-is).
