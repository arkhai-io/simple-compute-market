# Design: clarify-documentation-placement

## Context

The tree at `97f39de5e` writes the rule for where a statement goes four times, and the
copies disagree on the point this change is about:

- [`AGENTS.md`, "Documentation placement"](../../../../AGENTS.md#documentation-placement)
  gives each document under `docs/development/` what it holds and what is held
  elsewhere.
- [`openspec/README.md`, "Documentation placement"](../../../README.md#documentation-placement)
  gives this repository's permanent homes beside the workflow's table, and names the
  repository's cross-system documents.
- [`ARCHITECTURE.md`, "What this document holds"](../../../../docs/development/ARCHITECTURE.md#what-this-document-holds)
  places a statement by two axes, what it does and how far it reaches, and files a
  `spec.md` requirement in the **Rules** row.
- [`openspec/specs/README.md`](../../../specs/README.md) introduces `spec.md`, the
  companions and the architecture map.

The engineering rule,
[`documentation.md`, "A document holds one kind of material"](../../../../docs/guidance/engineering/documentation.md#a-document-holds-one-kind-of-material),
names three kinds of material — a description, rules for work, procedures — and has
no place for a contract. The installed workflow's guidance, "What the workflow's
guidance holds", files the specification with the description: a statement "that would
be wrong if the engine or a skill behaved otherwise is the specification's; one that
would be wrong if a change's work product were otherwise is guidance", and it names
itself the workflow's instance of the engineering section. `ARCHITECTURE.md`'s table
contradicts it. Nothing in the guidance defines a capability; the workflow's table
calls the same directory a subsystem.

With no test for what a capability is, cross-capability material collects in the two
description documents, which every session loads whole. `TESTING.md` (1,229 lines)
repeats the RFQ lane scenario that
[`buyer-compute-rfqs/testing.md`, "The lane"](../../../specs/buyer-compute-rfqs/testing.md#the-lane)
holds (`TESTING.md:1170–1182`), and carries the whole `e2e_account_login` narrative
(`:1147–1168`), whose requirement is `test-compatibility`'s. `ARCHITECTURE.md`'s
"Marketplace identity" gives three paragraphs to the replay component, the dispatch
lifecycle, the registry's write grant, CLI login and buyer profile resolution, each
already in the companion it links. The registry account-issuers reference restates the
handbook's rotation steps, and the handbook restates the reference's startup refusals.

Found while designing, and bearing on the decisions below:

- **The review-wheelhouse entry points are gone.** `cf4db5b7f` removed the rules of
  `review-wheelhouse`, `review-wheelhouse-scope` and `review-wheelhouse-prepare`,
  which `Makefile:26,39` still list as `.PHONY`; `make -n review-wheelhouse` prints
  "Nothing to be done". `scripts/resolve-review-scope.py` and
  `scripts/package-review-wheelhouse.sh` remain, with their tests. `TESTING.md`
  "Offline Review Validation", [`review-artifacts`'s specification](../../../specs/review-artifacts/spec.md)
  and its "Evidence" still describe the targets as current, and
  `VALIDATION_RUNBOOK.md` has no review-wheelhouse procedure (D4).
- **`test-compatibility` holds product scenario requirements.** About a third of its 54
  requirements state what a product scenario proves: account login in the lane and
  live, the rate-deal, dispute and funds-exhaustion qualifications, the buyer's
  watchdog, VM guest isolation, the real-provisioning delivery and relay scenarios,
  the bare-metal payment purchase (D3).
- **A capability's `testing.md` is guidance by the workflow's definition** — every file
  beside a capability but its specification, companion and index — and all seven are
  tagged `[repository, testing]`, while `buyer-compute-rfqs/testing.md` reads as where
  each proof sits (D2).
- **The second-pass backlog row** of `openspec/changes/README.md` lists "capability
  boundaries" and "`TESTING.md`'s offline review-wheelhouse procedure" as unowned (D8).

## Goals and non-goals

The change lands one reviewable pull request: the portable rule, this repository's
capability test and placement table, the introductions reconciled to link it, and four
moves of description that exercise every boundary the owner agreed. It alters no
product behaviour, no requirement and no deployed form, so no compatibility or
migration path is owed; it carries no delta (`skip_specs: true`). It moves no
requirement between capability folders, restructures nothing beyond the four moves,
and repairs no drift it finds.

## Decisions

### D1 — The first pull request lands the guidance and four description-only moves

The change lands the guidance — the amended `documentation.md` (D2, D6), the capability
test and placement table in `openspec/README.md` (D5), and the introductions linking
it — with four moves that touch description only and no `spec.md`:

| # | Old location | New location |
|---|---|---|
| 1 | `ARCHITECTURE.md` "Marketplace identity", three paragraphs and a see-also | One paragraph there; the detail is the identity companion's ("The admission core", "Account login and the account service", "Local buyer profile boundary") and `registry-discovery`'s "Write admission" |
| 2 | `TESTING.md:1170–1182`, the `e2e_buyer_rfq` narrative | Removed; `buyer-compute-rfqs/testing.md` "The lane" holds it. `TESTING.md` names the scenario and links there |
| 3 | `TESTING.md:1147–1168`, the `e2e_account_login` narrative | A new "The lane" section of `marketplace-identity/testing.md`, citing `test-compatibility`'s requirement; the account double's own description stays in `TESTING.md` |
| 4 | `registry-discovery/configuration.md` "Account issuers"' rotation steps, and the operator handbook's list of startup refusals under "Registry account issuers" | The reference keeps the setting's type, default, refusals and the trust property, linking the handbook for rotation; the handbook keeps the task, its chart values, the descriptor check, the values its steps compute with, and its recovery, linking the reference for what startup refuses |

The identity paragraph keeps the package-map facts `ARCHITECTURE.md` holds —
`kit/identity` as a foundation kit and what it owns, the admission core
`kit/authenticated-requests`, that it authenticates who signed and grants nothing, and
that what a principal or account may do is the policy of the capability owning the
route — and its links to `messaging.md`, "Who signed is authenticated apart from what a
signer may do", to the identity specification and companion, and to `registry-discovery`'s
"Write admission". `TESTING.md` keeps both scenario names, `e2e_account_login` and
`e2e_buyer_rfq`, beside their links. Each removed sentence is matched to the sentence
that holds it in its new home before it is removed, and one with none moves there first.

Move 3 leaves a scenario's description in identity's `testing.md` while its requirement
stays in `test-compatibility`; the description cites the requirement, so the split is
stated where it is read (D3).

Rejected: the guidance alone, which tests the rule on no real material, where a rule
most often fails; the guidance with all five proposed pilots and the broad shortening
of both description documents, a review several times the size, run on a rule not yet
used, over material whose product half may move again under D3 and including one pilot
D4 shows is not placement; everything, requirement moves included, which decides D3 by
doing it across six capabilities' specifications; and deferring, which leaves the RFQ
copy and the identity overview free to drift from their owners. The variant without
move 3 never tests scenario evidence against a requirement that already has a home.
Decided by the owner.

### D2 — The portable rule keeps three kinds; a description is a contract or an explanation

`documentation.md`'s "A document holds one kind of material" keeps three kinds, and
places a statement by what would make it wrong:

- **A description of the system**, wrong if the system were otherwise, in two forms,
  each in documents of its own: **the contract**, what a component promises whoever
  relies on it — a caller, an operator, or a consuming component — as its operations,
  states, identifiers, errors, defaults and refusals, each with a case that shows it
  holds, normative in that the system is wrong where it differs; and **the
  explanation**, what the system is and why — its shape, the authorities over its
  state, its vocabulary, its flows, its topology and the reasons for its boundaries —
  which everyone who works on the system reads, so it is written once, as narrative,
  and links the contract rather than restating it.
- **Rules for work**, wrong if a change's work product — its code, tests or documents
  — were otherwise, each stated once in a document of rules, linking the description
  it rests on.
- **Procedures**, what a person does or types, kept in handbooks, each whole, rather
  than cut into the rules each step touches.

Its example keeps a neutral subject, the billing service: its refusal of another
service's ledger write is its contract; that it owns the ledger so one service orders
every write explains it; that a new service reads the ledger only through its API is a
rule for work; rebuilding the ledger after a restore is a procedure.

A capability's `testing.md` holds rules for work: which evidence each of the
capability's behaviours needs, at which level and by which test or scenario it is
collected, and what that proof must show, citing the requirement it proves. It states
no requirement of its own, and no new product or harness requirement is read into a
scenario's narrative there.

Rejected: a contract as a fourth peer kind, which makes the workflow's guidance —
"the specification and its companion describe the workflow", shipped with the
installed distribution and not editable here — contradict the section it names as its
source, and makes every document stating three kinds wrong at once; leaving the rule
unchanged and correcting only this repository's tables, which leaves a repository
without the workflow, and so without its test, with no notion of a contract; and
treating `testing.md` as explanation, which the workflow's definition of a capability's
guidance keeps mis-kinded, or moving the seven files into companions, broad
restructuring outside D1. Decided by the owner, relayed by the coordinator.

### D3 — Product scenario requirements stay where they are; their allocation is later work

The owner's principle: an end-to-end scenario is documented alongside the product
capability it proves. In this change that holds for description — move 3, and the RFQ
precedent — while every requirement stays in its current file, `test-compatibility`'s
product scenario requirements included. Their allocation is recorded as an unowned row
of `openspec/changes/README.md`: each product scenario requirement in
`test-compatibility` is decided on its own, in a change's design, moving to the
capability it proves where it states that capability's promise, while a contract of
the shared harness — its runner, stages, lane time, doubles and their controls — stays
with `test-compatibility`, its current owner.

Rejected: moving them in a second round of this change, which breaks D1's one pull
request; leaving the gap unrecorded, against the workflow's "Deferred work"; and
holding that they stay in `test-compatibility` for good, against the owner's
principle. Decided by the owner, relayed by the coordinator.

### D4 — The review-wheelhouse drift is recorded, not repaired

The change restores and retires nothing of the review wheelhouse, and moves nothing of
`TESTING.md` "Offline Review Validation". An unowned row of `openspec/changes/README.md`
records the drift: the three targets are declared with no rule, while `review-artifacts`'s
specification, its "Evidence" and `TESTING.md` describe them as current, to be resolved by
restoring the entry points or retiring the requirements.

Rejected: restoring the targets, tooling work outside a change that alters no
behaviour; retiring the requirements, a specification removal D1 excludes; and moving the
procedure to the validation runbook, which would document commands that do not run.
Decided by the owner, relayed by the coordinator.

### D5 — `openspec/README.md` holds the placement table; the other introductions link it

`openspec/README.md`'s "Documentation placement" is the one home of the placement
table and gains "What a capability is": a capability is a cohesive set of promises
this market makes to its identified callers, operators, or consuming components.
Its boundary follows the behavior and invariants a reader must understand together.
One service may implement several capabilities, and one capability may span services.
A shared invariant that several capabilities rely on through a defined interface
can form one capability of its own. Its ownership
rows, each with its pilot as example:

| Statement | Owner |
|---|---|
| How a caller is authenticated and what proves a request | `marketplace-identity` |
| What an authenticated principal or account may do on a product's route | The capability owning the route, as the registry's write rule is `registry-discovery`'s |
| An end-to-end scenario's description and the evidence it collects | The product capability it proves, in its `testing.md`; a scenario serving several is described once, each linking the observations proving its requirements |
| A shared runner, lane, stage, double or control contract | `test-compatibility` |
| Observable configuration behavior, including required defaults and refusals | The capability's `spec.md` owns the requirement and its acceptance scenarios. |
| How accepted settings are represented, with defaults, precedence and refusals applicable to those settings | The capability's `configuration.md` is the configuration reference. It cites the requirement for observable behavior and gives the exact settings a reader needs. |
| An operator's or developer's task using a setting | The operator handbook, or the validation runbook |

The reach axis of `ARCHITECTURE.md`'s two-axis table — one capability, several
capabilities of this market, any repository — moves into that home, its **Describes**
row in D2's two forms, a `spec.md` requirement as one capability's contract, and its
**Rules** row keeping, for one capability, only a guidance file beside it.

What each copy keeps:

- `openspec/README.md` keeps every row of its table with its detail — `AGENTS.md`'s
  row, "a file per subject" and "its tag table: where a change promotes such a rule",
  a capability guidance file's exception to shared guidance applying to it alone, the
  description documents' row linking `AGENTS.md`, "Documentation placement", the
  release handbook's and the runbook's contents, a project's `README.md`, and the
  provenance row's link to `documentation.md`, "Provenance lives in version control" —
  and the paragraph naming the repository's cross-system documents, the workflow's role
  `AGENTS.md` says is named there, with its statement that no description replaces a
  specification's normative requirements.
- `AGENTS.md` keeps its per-document table, each document's "Holds" and "Held
  elsewhere", and its sentence on `ARCHITECTURE.toml` and `diagrams/`; its lead links
  the placement table, and the `ARCHITECTURE.md` row's "Held elsewhere" names one
  capability's contract, explanation, rules and procedures.
- `ARCHITECTURE.md` keeps "What this document holds", the heading `AGENTS.md` and
  `openspec/README.md` cite, stating its own criterion — it describes, and what it
  describes spans capabilities; it says at most a sentence of one capability's material
  and links it. Observable behavior stays in the owning specification. A capability's
  configuration reference explains the settings that instantiate its contract; and
  a rule holding in any repository that decides one of this market's boundaries stays
  in the engineering guidance, the boundary it produces described here — and links the
  placement table for the rest.
- `openspec/specs/README.md`'s introduction links "What a capability is".

The capability's tagged `configuration.md` is a narrow repository exception to
the engineering rule's separation of work rules from descriptions. SCM declares it
in `AGENTS.md`'s cross-capability exceptions table and links it from the placement
table. A reference can state the keys, types, defaults, precedence, and refusals a
reader needs to prepare valid configuration, citing the owning specification for
the observable behavior. Keep the exception to setting reference material. The
specification owns the normative guarantee and acceptance cases, and the handbook
owns the whole procedure. The exception keeps the exact settings together at the
point a reader prepares configuration, using existing document locations.

A detail only one copy holds moves into the placement table rather than being dropped.
The term "capability" is defined in `openspec/README.md`, beside its test, as a term of
documentation placement rather than of the market's vocabulary in `ARCHITECTURE.md`.
This follows from `terms.md`, "One home per term", and `documentation.md`'s one kind of
material per document. Decided by the owner, relayed by the coordinator.

### D6 — Procedures use settings, and configuration references explain the contract

`documentation.md` states, in neutral terms: a procedure may repeat a setting's name, an
example in the form its reader writes, and a value a step computes with, each linking
the reference. The reference gives types, defaults, precedence, and refusals for
the settings, citing the specification that owns the observable requirement. The
handbook owns the procedure and its steps. This repository's
instance is move 4: the handbook keeps the chart values' YAML, "its
`max_lifetime_seconds`, 3600 when unstated" in the rotation step, the check that the
descriptor lists the issuer, and the `Recreate` and `helm rollback` recovery, and links
`registry-discovery`'s "Account issuers" for what startup refuses; the reference keeps
the property that makes rotation procedural — the registry trusts exactly the keys its
configuration lists, so rotating and removing a key are edits to that list — and links
the handbook's "Registry account issuers". This follows from the owner's direction that
a document may repeat an actionable configuration example while the owning reference
gives applicable defaults and validation rules by reference to the specification.
The design review clarified which file owns the contract.

### D7 — Each move carries a fragment map, and its citations resolve

The implementation records each move from its old location to its new one in its task
notes and checks every inbound link to a touched heading: `AGENTS.md`'s and
`openspec/README.md`'s "Documentation placement", `ARCHITECTURE.md`'s "What this
document holds", `documentation.md`'s "A document holds one kind of material",
`TESTING.md`'s "Private Service Dependencies", the handbook's "Registry account issuers"
and `registry-discovery`'s "Account issuers" keep their headings; `openspec/README.md`'s
"What a capability is" and `marketplace-identity/testing.md`'s "The lane" are new, and
the latter cites
[`test-compatibility`'s "The account login runs in the VM lane against the account double"](../../../specs/test-compatibility/spec.md#requirement-the-account-login-runs-in-the-vm-lane-against-the-account-double).
`make check-doc-citations CHANGE=clarify-documentation-placement` and `make
check-guidance` pass. This follows `documentation.md`, "Citations resolve", and the
proposal's acceptance. Decided by the owner, relayed by the coordinator.

### D8 — The backlog is trimmed only for work this change closes

The second-pass row of `openspec/changes/README.md` keeps every item it lists but those
this change closes: "capability boundaries" gives way to the test's remaining
application beyond the four moves — `TESTING.md`'s canonical deal, lane time and live
verification, the kit-area order between `ARCHITECTURE.md` and `package-layers.md`, and
the identity companion's list of unauthenticated routes, which names product routes;
its review-wheelhouse item becomes D4's row; and D3's row is added. This follows the
workflow's "Deferred work". Decided by the owner, relayed by the coordinator.

### D9 — Implementation cadence

One round, one implementation session, one reviewable pull request, then closeout, in
this order: the portable rule (D2, D6); the placement table and capability test, and
the introductions linking it (D5); the four moves (D1); the backlog rows (D3, D4, D8);
then the fragment map and citation checks (D7). The work is one kind of edit with one
review question — does the rule place these four correctly, and does nothing they held
get lost. Decided by the owner, relayed by the coordinator.

### Inputs from the coordinator's drafts

Two drafts are inputs, not applied: `reviews/placement-pilots.patch` for the four moves
and `reviews/placement-rules.patch` for the guidance. The implementation may start from
them where they meet the decisions above, and keeps what they drop: in the pilots, the
identity paragraph's package-map facts and links (D1), the scenario names in
`TESTING.md` (D1), and the reference's trust property (D6); in the rules,
`documentation.md`'s "written once, as narrative", "each whole, rather than cut into the
rules each step touches" and the handbooks (D2), `AGENTS.md`'s per-document table and
`openspec/README.md`'s row details and cross-system paragraph (D5), and
`ARCHITECTURE.md`'s reach and its own criterion (D5).

### Points declined during implementation

The implementation's fresh-context check raised three points, each declined: that the
definition of a capability misfits the process capabilities — `market-change-workflow`
and the like make promises to the owner, an operator of the workflow, which the
definition's "operators" covers, and the wording is D5's; that the configuration
exception cites the wrong shared rule — it overrides the one-kind rule, as D5 states;
and that the identity example in "What a capability is" repeats the ownership row —
D5 asks for both, the example showing the test and the row naming the owner.

## Open Questions

None. The allocation of `test-compatibility`'s product scenario requirements (D3) and
the review-wheelhouse drift (D4) are unowned rows of the change index, not questions of
this change.

## Design promotion record

Kept during implementation and completed at closeout.

| Accepted decision | Permanent location |
|---|---|
| D1 — The first pull request lands the guidance and four description-only moves | `docs/development/ARCHITECTURE.md`, ["Marketplace identity"](../../../../docs/development/ARCHITECTURE.md#marketplace-identity); `docs/development/TESTING.md`, ["Private Service Dependencies"](../../../../docs/development/TESTING.md#private-service-dependencies); `openspec/specs/marketplace-identity/testing.md`, ["The lane"](../../../specs/marketplace-identity/testing.md#the-lane), and its companion's ["Local buyer profile boundary"](../../../specs/marketplace-identity/architecture.md#local-buyer-profile-boundary); `openspec/specs/buyer-compute-rfqs/testing.md`, ["The lane"](../../../specs/buyer-compute-rfqs/testing.md#the-lane); `openspec/specs/registry-discovery/configuration.md`, ["Account issuers"](../../../specs/registry-discovery/configuration.md#account-issuers); `docs/operator-handbook.md`, ["Registry account issuers"](../../../../docs/operator-handbook.md#registry-account-issuers) |
| D2 — The portable rule keeps three kinds; a description is a contract or an explanation | `docs/guidance/engineering/documentation.md`, ["A document holds one kind of material"](../../../../docs/guidance/engineering/documentation.md#a-document-holds-one-kind-of-material); what a capability's `testing.md` holds, `openspec/README.md`, ["Documentation placement"](../../../README.md#documentation-placement) |
| D3 — Product scenario requirements stay where they are; their allocation is later work | the owner's principle, `openspec/README.md`, ["What a capability is"](../../../README.md#what-a-capability-is) and the ownership table of ["Documentation placement"](../../../README.md#documentation-placement); the allocation, a row of `openspec/changes/README.md`, ["Unowned work with no campaign"](../../README.md#unowned-work-with-no-campaign) |
| D4 — The review-wheelhouse drift is recorded, not repaired | a row of `openspec/changes/README.md`, ["Unowned work with no campaign"](../../README.md#unowned-work-with-no-campaign) |
| D5 — `openspec/README.md` holds the placement table; the other introductions link it | `openspec/README.md`, ["Documentation placement"](../../../README.md#documentation-placement) and ["What a capability is"](../../../README.md#what-a-capability-is); `AGENTS.md`, ["Documentation placement"](../../../../AGENTS.md#documentation-placement), ["Exceptions to shared guidance"](../../../../AGENTS.md#exceptions-to-shared-guidance) (the configuration-reference row) and ["Domain docs"](../../../../AGENTS.md#domain-docs); `docs/development/ARCHITECTURE.md`, ["What this document holds"](../../../../docs/development/ARCHITECTURE.md#what-this-document-holds); the introduction of [`openspec/specs/README.md`](../../../specs/README.md) |
| D6 — Procedures use settings, and configuration references explain the contract | `docs/guidance/engineering/documentation.md`, ["A document holds one kind of material"](../../../../docs/guidance/engineering/documentation.md#a-document-holds-one-kind-of-material); its instance, move 4, in D1's last two locations |
| D7 — Each move carries a fragment map, and its citations resolve | none: the fragment map below and `tasks.md`'s notes are this change's record; the citations it keeps resolving are in the documents D1 and D5 edit |
| D8 — The backlog is trimmed only for work this change closes | the second-pass row of `openspec/changes/README.md`, ["Unowned work with no campaign"](../../README.md#unowned-work-with-no-campaign) |
| D9 — Implementation cadence | none: this change's plan |
| Roadmap currency | none: no goal of [`docs/development/ROADMAP.md`](../../../../docs/development/ROADMAP.md) concerns documentation placement, so no goal's state or gap changes |
| Campaign index currency | the change's row of `openspec/changes/README.md`, ["Independent active changes"](../../README.md#independent-active-changes), set to `in closeout`; no campaign or graph line; the three unowned rows of D3, D4 and D8 stay unowned |

### Fragment map

Every touched heading kept its fragment; two are new.

| # | Old location | New location |
|---|---|---|
| 1 | `documentation.md#a-document-holds-one-kind-of-material`, three kinds | the same section: three kinds placed by what would make them wrong, a description's two forms, and what a procedure may repeat |
| 2 | `ARCHITECTURE.md#what-this-document-holds`, its two-axis table, the procedure and endpoint sentence, and the companion's contents | `openspec/README.md#documentation-placement`, the reach table, a requirement filed under Describes as one capability's contract, and the sentence after it; `ARCHITECTURE.md#what-this-document-holds` keeps its criterion, at most a sentence of one capability, and the engineering-rule boundary |
| 3 | — | `openspec/README.md#what-a-capability-is`, new |
| 4 | — | `AGENTS.md#exceptions-to-shared-guidance`, a new row: the configuration-reference exception |
| 5 | `ARCHITECTURE.md#marketplace-identity`, three paragraphs and a see-also | one paragraph there; the rest in the identity companion's "Identity capability layering", "The version 3 request profile", "The admission core", "Exact-retry resolution", "Local buyer profile boundary" (the buyer plugin boundary added, citing `buyer-orchestration`), "Account login and the account service" and "Account certificates", `tools/request-replay/README.md`, and `registry-discovery`'s "Write admission" |
| 6 | `TESTING.md#private-service-dependencies`, the `e2e_buyer_rfq` paragraph | `buyer-compute-rfqs/testing.md#the-lane`, which gained each party as its own principal, programmed in turn and signing with its login's key, the issuer pin and a link to its "Account-granted writes" |
| 7 | `TESTING.md#private-service-dependencies`, the `e2e_account_login` narrative | `marketplace-identity/testing.md#the-lane`, new, citing `test-compatibility`'s requirement; `TESTING.md` names both scenarios and links each "The lane" |
| 8 | `registry-discovery/configuration.md#account-issuers`, the overlap procedure | `operator-handbook.md#registry-account-issuers`, steps 2 and 3; the reference keeps the trust property and cites the requirement |
| 9 | `operator-handbook.md#registry-account-issuers`, step 1's refused entries | `registry-discovery/configuration.md#account-issuers`, its startup refusals, which step 1 links |
| 10 | the second-pass row's "capability boundaries" and wheelhouse items | the same row's remaining application of the capability test, and the review wheelhouse's own row |
