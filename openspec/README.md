---
tags: [repository, openspec]
---

# Arkhai OpenSpec Guide

How this repository uses OpenSpec. OpenSpec's documentation model — specifications,
their companions, changes, the archive, and what the capability index and the roadmap
are for — and the workflow's rules for a change's documents and its closeout are the
guidance of the installed change workflow, `arkhai-change-workflow`: its "OpenSpec
documentation", "A change's documents", and "Closeout". This guide holds what is this
repository's.

Use `bunx @fission-ai/openspec@1.14.0 list` to inspect active changes, `show <name>` to read one, and `validate --all --strict` before review. The validator is pinned to 1.14.0: 1.14.1 adds a strict-mode failure for requirement text over 500 characters, which most permanent specs do not yet meet, and [`shorten-long-requirements`](changes/shorten-long-requirements/) restructures them and moves the pin forward.

## Documentation placement

What kind of material a statement is — a description of the system, as its contract or
its explanation, a rule for work, or a procedure — is
[`documentation.md`, "A document holds one kind of material"](../docs/guidance/engineering/documentation.md#a-document-holds-one-kind-of-material);
its home here follows from its kind, from how far it reaches, and, for one capability's
material, from which capability owns it ("[What a capability is](#what-a-capability-is)"
below). The workflow's placement table (`arkhai-change-workflow`'s guidance, "Documentation
placement") names the homes of a capability's specification, companion, and index, and of a
change's documents. This repository's documents beside them:

| Knowledge | Permanent home |
|---|---|
| That this repository works its changes through the change workflow, what every session reads, where each layer of the guidance lives and where its tags are, what each document under `docs/development/` may contain, its exceptions to shared guidance across several systems, and its rules for any agent's actions here | `AGENTS.md` |
| Guidance that holds in any repository | `docs/guidance/engineering/` |
| This repository's rules spanning its systems — package layers, tests, configuration and deployment, packaging and publication — and its tag table: where a change promotes such a rule | `docs/guidance/repository/`, a file per subject |
| Guidance pertaining to one capability, and an exception to shared guidance that applies to it alone | a guidance file in `openspec/specs/<capability>/`, beside its `spec.md`, carrying `tags` frontmatter |
| The description of the system, of its tests, and of how its services are configured and deployed | `docs/development/ARCHITECTURE.md`, `TESTING.md`, and `DEPLOYMENT_AND_CONFIG.md`; what each may contain is [`AGENTS.md`, "Documentation placement"](../AGENTS.md#documentation-placement) |
| Operating a deployment: document formats, procedures, upgrade and recovery steps | `docs/operator-handbook.md` |
| Releasing this repository's packages and artifacts: loading a release candidate, the deployment's part, running the lanes on its images, cutting a release, the migration floor, and troubleshooting | `docs/release-handbook.md` |
| A developer's procedures: running the lanes and the full validation, rendering the charts, qualifying a purchase; and running one project's own tests | `docs/development/VALIDATION_RUNBOOK.md`; that project's `README.md` |
| The roadmap: directional goals, the value each delivers, current state per goal, and which change owns each open gap | `docs/development/ROADMAP.md` |
| Change provenance and review discussion | Git history and pull requests ([`documentation.md`, "Provenance lives in version control"](../docs/guidance/engineering/documentation.md#provenance-lives-in-version-control)) |

By how far a statement reaches:

| | One capability | Several capabilities of this market | Any repository |
|---|---|---|---|
| **Describes** the system, as its contract or its explanation | Its contract: a requirement in the capability's `spec.md`. Its explanation: the capability's companion, `openspec/specs/<capability>/architecture.md`, or its `README.md` where it has an `index.md` — its conceptual model and the flows inside it, why its authority and dependency boundaries are where they are, what its packages own and what they deliberately do not, the trade-offs still relevant to its design, and its operational consequences and current limits (`arkhai-change-workflow`'s guidance, "Capability documentation pattern") | `docs/development/ARCHITECTURE.md`, `TESTING.md`, and `DEPLOYMENT_AND_CONFIG.md` | Nothing: a description is of this system |
| **Rules** on what a change must produce or satisfy | A guidance file beside the capability's `spec.md` | A file under [`docs/guidance/repository/`](../docs/guidance/repository/README.md) | A file under [`docs/guidance/engineering/`](../docs/guidance/engineering/README.md) |

A procedure, what a person does or types, is a handbook's whatever it reaches, and an
endpoint, a field list, a state table, or a configuration key's meaning is one
capability's contract, a requirement in its `spec.md`, however many capabilities read
it; how the key is written is its configuration reference's, below.

Which capability owns a statement, each row with an instance:

| Statement | Owner |
|---|---|
| How a caller is authenticated and what proves a request | `marketplace-identity`, as its [specification](specs/marketplace-identity/spec.md) states the request profile and its refusals |
| What an authenticated principal or account may do on a route | The capability owning the route, as the registry's write rule is `registry-discovery`'s ([its "Write admission"](specs/registry-discovery/architecture.md#write-admission)) |
| An end-to-end scenario's description and the evidence it collects | The product capability it proves, in its `testing.md`, as [`buyer-compute-rfqs`'s "The lane"](specs/buyer-compute-rfqs/testing.md#the-lane) describes `e2e_buyer_rfq`. That file holds rules for work: which evidence each of the capability's behaviours needs, at which level and by which test or scenario it is collected, and what that proof must show, citing the requirement it proves. It states no requirement of its own, and no product or harness requirement is read into a scenario's narrative there. A scenario serving several capabilities is described once, and each capability links the observations proving its requirements |
| A shared runner, lane, stage, double, or control contract | `test-compatibility`, as its ["Lane double controls are typed deterministic steps"](specs/test-compatibility/spec.md#requirement-lane-double-controls-are-typed-deterministic-steps) is |
| Observable configuration behaviour, required defaults and refusals included | The capability's `spec.md`: the requirement and its scenarios, as `registry-discovery`'s ["A registry pins the keys of the account issuers it trusts"](specs/registry-discovery/spec.md#requirement-a-registry-pins-the-keys-of-the-account-issuers-it-trusts) is |
| How the accepted settings are represented, with the defaults, precedence, and refusals that apply to them | The capability's `configuration.md`, its configuration reference, citing the requirement for the observable behaviour, under [this repository's exception](../AGENTS.md#exceptions-to-shared-guidance), as `registry-discovery`'s ["Account issuers"](specs/registry-discovery/configuration.md#account-issuers) is |
| An operator's or developer's task using a setting | The operator handbook, or the validation runbook, as the operator handbook's ["Registry account issuers"](../docs/operator-handbook.md#registry-account-issuers) is |

The description documents, the repository's rules, and the handbooks each hold one
kind of material
([`documentation.md`, "A document holds one kind of material"](../docs/guidance/engineering/documentation.md#a-document-holds-one-kind-of-material)):
the three documents under `docs/development/` describe the system, the files under
`docs/guidance/repository/` state the rules a change here satisfies, and the handbooks
hold what the owner or an operator does, as the validation runbook and each project's
`README.md` hold what a developer does. The repository's cross-system documents, as
the workflow's guidance names them, are those three description documents and
`docs/guidance/repository/`: a change promotes cross-system knowledge of the system to
the description, and guidance spanning several systems to the rule file for its
subject. `ARCHITECTURE.md` is a current-state cross-system map, which links a capability's documents rather than repeating them; what it holds is its own ["What this document holds"](../docs/development/ARCHITECTURE.md#what-this-document-holds). Neither it, `DEPLOYMENT_AND_CONFIG.md`, nor the operator handbook replaces a specification's normative requirements.

### What a capability is

A capability is a cohesive set of promises this market makes to its identified callers,
operators, or consuming components. Its boundary follows the behaviour and invariants a
reader must understand together, not the services that implement them: one service may
implement several capabilities, and one capability may span services. A shared
invariant that several capabilities rely on through a defined interface can form a
capability of its own. Each capability has its directory under `openspec/specs/`, which
the [capability index](specs/README.md) lists.

[`marketplace-identity`](specs/marketplace-identity/spec.md) owns how a caller is
authenticated, and grants nothing: what a principal or account may do is the policy of
the capability owning the route. [`buyer-compute-rfqs`](specs/buyer-compute-rfqs/spec.md)
owns its flow, and uses identity and
[introduction custody](specs/introduction-custody/spec.md) at their contracts'
boundaries. The lane doubles' typed controls are a shared test capability's
([`test-compatibility`'s "Lane double controls are typed deterministic steps"](specs/test-compatibility/spec.md#requirement-lane-double-controls-are-typed-deterministic-steps)).

An end-to-end scenario is documented alongside the product capability it proves. A
product scenario requirement held in another capability's specification moves only by
a change whose design allocates it, one requirement at a time; while it sits there, the
scenario's description in the product capability's `testing.md` cites it where it is.

## The index check

A capability organized by an index (`arkhai-change-workflow`'s guidance, "A
capability organized by an index") is held to its index by the change workflow's default check `spec-index`, which every step's `run pre-commit` and `make check-change` run with the change named, and `make check-spec-index [CHANGE=<change>]` runs alone (`change-workflow check spec-index`). It fails in a capability with an `index.md`, naming each, on: an `index.md` that declares no prefix, which leaves nothing else in that capability checked; a requirement whose name begins with no id; two requirements sharing an id; an id `index.md` omits or lists twice; a listed id in neither `spec.md` nor the named change's own deltas; a retired id in use; a link in `index.md` that does not resolve; and an entry whose link is not to its own id's heading in `spec.md`. With a change named, its deltas count as the archive will leave them, so closeout can write `index.md` before the archive merges a requirement into `spec.md`. A capability with no `index.md` is not checked.

## This repository's closeout parts

The workflow's closeout parts, and their order, are `arkhai-change-workflow`'s
guidance, "Closeout". This repository adds two, packaging and end-to-end pipeline evidence, run in this order
after campaign index currency and before promotion.

### The checks the workflow's parts run here

The workflow's parts name the checks they run by role. Here they are:

| Part | Check |
|---|---|
| Comment hygiene | `make check-comment-hygiene` |
| Campaign index currency | `make check-change-index`, which runs the workflow's `change-workflow check index` |
| Promotion | the index check, `make check-spec-index CHANGE=<change-name>` ([above](#the-index-check)) |
| Guidance placement | the guidance check, `make check-guidance` |
| Documentation citations | `make check-doc-citations CHANGE=<change-name>` |

### Packaging

This repository's closeout runs `make check-packaging` and resolves every failure it reports; then `make check-architecture-change CHANGE=<change-name>`, which refuses a change that still owns an architecture exception or override row, so each is deleted with its edge or reassigned to the open change that owns the divergence; and `make check-agent-skills` when the change touched `.agents/`, `.claude/`, or `.codex/`. What each packaging check enforces is [`docs/guidance/repository/packaging-checks.md`](../docs/guidance/repository/packaging-checks.md#checks), and why they run though the suites pass is [`packaging.md`, "Packaging checks run before a commit"](../docs/guidance/engineering/packaging.md#packaging-checks-run-before-a-commit).

### End-to-end pipeline

This repository's closeout records the end-to-end pipeline's run that the latest passing validation gathered — a run of the code the closeout commit carries, since closeout changes no code; validation dispatches it by `make run-e2e` and collects it by `make fetch-e2e-logs` — with its result and the scenarios that exercise the change's behaviour, from that validation's record. Closeout dispatches no run of its own. A failed run fails that validation, which returns the change to implementation before closeout; a run that could not be made is recorded as unrun, naming its cause and the change that owns it ([`docs/guidance/engineering/testing.md`, "Work is not complete because its own tests pass"](../docs/guidance/engineering/testing.md#work-is-not-complete-because-its-own-tests-pass); `arkhai-change-workflow`'s guidance, "Implement").

## Current capability documentation

This repository's capability index, whose role is `arkhai-change-workflow`'s
guidance, "The capability index and the roadmap", is [`openspec/specs/README.md`](specs/README.md): every normative contract and architecture companion. `make check-capability-index` holds it complete: every capability with a `spec.md` has a row, and every row links one.
