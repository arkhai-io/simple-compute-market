# Tasks

The change edits prose only: no code, no `spec.md`, no delta (`skip_specs: true`). Two
drafts sit in the change's ignored `reviews/` directory, `reviews/placement-rules.patch`
for sections 1 and 2 and `reviews/placement-pilots.patch` for section 3; each applies
at the design's `HEAD`. A section may start by applying its draft (`git apply`), then
holds the result to the tasks below, which carry what `design.md`, "Inputs from the
coordinator's drafts", says the drafts drop. Every edited permanent passage describes
the current state, with no wording relative to this change
([`documentation.md`, "Permanent documents describe the current state"](../../../../docs/guidance/engineering/documentation.md#permanent-documents-describe-the-current-state)).

## 1. The portable rule of material kinds and repeated settings

Delivers the engineering rule's three kinds placed by what would make a statement
wrong, a description's two forms, and what a procedure may repeat from a
configuration reference (D2, D6). Touches `docs/guidance/engineering/documentation.md`
alone.

- [x] 1.1 Rewrite `documentation.md`, "A document holds one kind of material" (D2): three
  kinds, placed by what would make a statement wrong — a description of the system,
  wrong if the system were otherwise, as its contract (what a component promises a
  caller, operator or consuming component: operations, states, identifiers, errors,
  defaults and refusals, each with a case that shows it holds; normative) or its
  explanation (shape, authorities, vocabulary, flows, topology, reasons for its
  boundaries; read by everyone who works on the system, so written once, as narrative,
  linking the contract), each in documents of its own; rules for work, wrong if a
  change's code, tests or documents were otherwise, each stated once in a document of
  rules linking the description it rests on; procedures, what a person does or types,
  kept in handbooks, each whole, rather than cut into the rules each step touches. The
  example keeps the neutral billing service, one statement of each: its refusal of
  another service's ledger write (contract), its ownership of the ledger so one service
  orders every write (explanation), a new service reading the ledger only through its
  API (rule), rebuilding the ledger after a restore (procedure, in the operator's
  handbook). The heading is unchanged, since `AGENTS.md` and `openspec/README.md` link
  its fragment. Verify: the section names no repository, tool or path of this one
  ([`README.md`, "The layers of guidance"](../../../../docs/guidance/engineering/README.md));
  `grep -n "written once, as narrative" docs/guidance/engineering/documentation.md`
  and `grep -n "each whole, rather than cut into the rules each step touches"
  docs/guidance/engineering/documentation.md` each find the line.
  Done: written to the plan (the draft's omissions are `design.md`, "Inputs from the
  coordinator's drafts"); both greps found their lines; the section names no repository,
  tool or path; heading unchanged. Correction at closeout: the section's wording was
  tightened since, and reads "Write it once, as narrative" (line 35) and "Keep the whole
  procedure together in the handbook" (line 40).
- [x] 1.2 Add to the same section, in neutral terms, what a procedure may repeat (D6): a
  setting's name, an example in the form its reader writes, and a value a step computes
  with, each linking the reference; the reference gives the settings' types, defaults,
  precedence and refusals, citing the contract that owns the observable requirement; the
  handbook owns the procedure and its steps. Verify: the paragraph names no setting,
  file or tool of this repository.
  Done: the section's last paragraph; it names no setting, file or tool. Correction at
  closeout: the landing-branch merge joined it with the landing branch's rule that a
  guide or handbook carries the configuration context its procedure needs, so the
  section's last two paragraphs now hold both — the fields a procedure uses, what each
  does in the task, and examples with the values a step uses, linking the reference for
  types, defaults, precedence and refusals.
- [x] 1.3 Verification point. No suite proves prose: `make check-guidance` passes (the
  file's tags stay `[engineering, documentation]`, and it links only engineering
  guidance), and `make check-doc-citations CHANGE=clarify-documentation-placement`
  passes. `change-workflow run pre-commit clarify-documentation-placement` reports no
  failure.
  End-to-end: none — no scenario exercises documentation, and none is owed.
  Done: `make check-guidance` OK (tags unchanged, no higher-layer link); `make
  check-doc-citations CHANGE=…` OK; `change-workflow run pre-commit` passed, exit 0
  (strict validation with no deltas, `make check-repository` included). Fresh-context
  check: no breach. End-to-end confirmed: none.

## 2. The placement table, the capability test, and the bounded exception

Delivers the one home of the placement table in `openspec/README.md` with "What a
capability is" and its ownership rows, the bounded configuration-reference exception in
`AGENTS.md`, and the introductions that link the table (D5; the `testing.md` row of
D2; the ownership of scenario requirements of D3). Touches `openspec/README.md`,
`AGENTS.md`, `docs/development/ARCHITECTURE.md` ("What this document holds" only) and
`openspec/specs/README.md`.

- [x] 2.1 In `openspec/README.md`, "Documentation placement" (D5): keep every row of the
  table with its detail — `AGENTS.md`'s row; "a file per subject" and "its tag table:
  where a change promotes such a rule"; a capability guidance file's exception to
  shared guidance applying to it alone; the description documents' row linking
  `AGENTS.md`, "Documentation placement"; the release handbook's and the runbook's
  contents; a project's `README.md`; the provenance row's link to
  [`documentation.md`, "Provenance lives in version control"](../../../../docs/guidance/engineering/documentation.md#provenance-lives-in-version-control)
  — and the paragraph naming the repository's cross-system documents, with its statement
  that no description replaces a specification's normative requirements. Add: a lead
  linking `documentation.md`, "A document holds one kind of material", for the kinds;
  the reach axis moved from `ARCHITECTURE.md` (one capability, several capabilities of
  this market, any repository), its Describes row in D2's two forms — a `spec.md`
  requirement as one capability's contract, its companion as the explanation — and its
  Rules row keeping, for one capability, only a guidance file beside its `spec.md`; and
  the rows of D5's ownership table, each with its pilot as example: authentication
  (`marketplace-identity`); what an authenticated principal or account may do on a route
  (the capability owning the route, as the registry's write rule is
  `registry-discovery`'s); an end-to-end scenario's description and the evidence it
  collects (the product capability it proves, in its `testing.md`, which says which
  evidence each behaviour needs, where it is collected, and cites the requirement it
  proves, adding none; a scenario serving several is described once, each linking the
  observations proving its requirements); a shared runner, lane, stage, double or
  control contract (`test-compatibility`); observable configuration behaviour (the
  capability's `spec.md`); how accepted settings are represented, with their defaults,
  precedence and refusals (the capability's `configuration.md`, citing the requirement,
  under the exception of 2.3); an operator's or developer's task using a setting (the
  operator handbook, or the validation runbook). Verify: every row and detail the
  table held before the edit is present after it
  (`git diff -U0 openspec/README.md` shows no removed row without its detail kept), and
  the `#documentation-placement` heading is unchanged.
  Done: a lead linking the engineering section; the table unchanged; the reach table
  (the Describes row's contract and companion, with the companion's contents kept from
  `ARCHITECTURE.md`); the procedure and endpoint sentence, filing those as contract; and
  the ownership table, each row with its instance. `git diff -U0` removes one line,
  re-wrapped into the lead; heading kept.
- [x] 2.2 Add `openspec/README.md`, "What a capability is" (D5): a capability is a
  cohesive set of promises this market makes to its identified callers, operators, or
  consuming components; its boundary follows the behaviour and invariants a reader must
  understand together; one service may implement several capabilities, and one
  capability may span services; a shared invariant several capabilities rely on through
  a defined interface can form a capability of its own. Its instances: identity owns
  how a caller is authenticated and grants nothing; the RFQ capability owns its flow and
  uses identity and introduction custody at their contracts' boundaries; the lane
  doubles' typed controls are a shared test capability
  ([`test-compatibility`'s "Lane double controls are typed deterministic steps"](../../../specs/test-compatibility/spec.md#requirement-lane-double-controls-are-typed-deterministic-steps)).
  State the owner's principle that an end-to-end scenario is documented alongside the
  product capability it proves, and that a product scenario requirement stays in its
  current specification until its own change allocates it (D3). Verify: the heading's
  fragment is `#what-a-capability-is`; "capability" is defined here alone (`git grep -n
  "A capability is a" -- '*.md' ':!openspec/changes'` finds only this line).
  Done: `### What a capability is` closes "Documentation placement"; the grep finds
  `openspec/README.md:78` alone. The D3 sentence is timeless: a requirement moves only
  by a change whose design allocates it, and until then the scenario cites it there.
  `AGENTS.md`, "Domain docs", names this heading as the term's home (`terms.md`, "One
  home per term"), outside the plan's wording but within D5.
- [x] 2.3 In `AGENTS.md` (D5): add one row to "Exceptions to shared guidance" — shared
  rule [`documentation.md`, "A document holds one kind of material"](../../../../docs/guidance/engineering/documentation.md#a-document-holds-one-kind-of-material),
  kind `overrides`, here: a capability's tagged `configuration.md` may state the keys,
  types, defaults, precedence and refusals a reader needs to prepare valid
  configuration, citing the owning specification for the observable behaviour and the
  handbook for procedures, and holds setting reference material alone; reason: a reader
  prepares valid configuration from one reference in the existing document locations.
  The `openspec/README.md` row of 2.1 links this row
  (`../AGENTS.md#exceptions-to-shared-guidance`). In "Documentation placement", keep the
  per-document table — each document's "Holds" and "Held elsewhere" — and the sentence
  on `ARCHITECTURE.toml` and `diagrams/`; its lead links
  [`openspec/README.md`, "Documentation placement"](../../../README.md#documentation-placement),
  and the `ARCHITECTURE.md` row's "Held elsewhere" names one capability's contract,
  explanation, rules and procedures. Verify: `make check-guidance` holds the exception
  table; the table still has a row for each of `ARCHITECTURE.md`, `TESTING.md`,
  `DEPLOYMENT_AND_CONFIG.md`, `ROADMAP.md`, `VALIDATION_RUNBOOK.md` and
  `ISSUE_DISCOVERY.md`.
  Done: the row's "Here" also says the file is a guidance file beside `spec.md`, which
  is what makes it an exception, and links the placement table; the `ARCHITECTURE.md`
  row's "Held elsewhere" links both "What this document holds" and the placement table.
  `make check-guidance` reads 7 exception rows; all six document rows remain.
- [x] 2.4 In `docs/development/ARCHITECTURE.md`, "What this document holds" (D5): keep the
  heading, which `AGENTS.md` and `openspec/README.md` cite, and state its own criterion
  — it describes, and what it describes spans capabilities; it says at most a sentence of
  one capability's material and links it; observable behaviour stays in the owning
  specification, and a capability's configuration reference gives the settings that
  instantiate its contract; a rule holding in any repository that decides one of this
  market's boundaries stays in the engineering guidance, the boundary it produces
  described here — and link `openspec/README.md`, "Documentation placement", for the
  rest. The two-axis table leaves (2.1 holds its reach). The purpose note's link to
  "What this document holds" keeps resolving. Verify: no line of `ARCHITECTURE.md`
  files a `spec.md` requirement under rules.
  Done: four paragraphs (its criterion; at most a sentence of one capability's
  material; the engineering-rule boundary, kept; the link for the rest), and the
  document map's row reworded to match. No line files a requirement under rules.
- [x] 2.5 In `openspec/specs/README.md`, the introduction links
  `openspec/README.md`, "What a capability is" (`../README.md#what-a-capability-is`,
  the heading 2.2 writes) (D5); its capability table is unchanged. Verify: `make check-capability-index`
  passes.
  Done: one clause on the first line; the table is untouched; the check passes.
- [x] 2.6 Verification point. No suite proves prose: `make check-guidance`, `make
  check-capability-index` and `make check-doc-citations
  CHANGE=clarify-documentation-placement` pass, and every inbound link to
  `AGENTS.md#documentation-placement`, `AGENTS.md#exceptions-to-shared-guidance`,
  `openspec/README.md#documentation-placement` and
  `ARCHITECTURE.md#what-this-document-holds` resolves (`git grep -n` each fragment,
  then the citation check). `change-workflow run pre-commit
  clarify-documentation-placement` reports no failure.
  End-to-end: none — no scenario exercises documentation, and none is owed.
  Done: the three checks pass; every inbound link to the four fragments resolves (`git
  grep -n` of each, `make check-guidance`'s anchor check, and a local script resolving
  every relative link and anchor in the edited and linking files). Pre-commit passed,
  exit 0. End-to-end confirmed: none.
  Deferred: "capability" also names a kit's capability in `ARCHITECTURE.md`'s package
  layers, `family-kits.md` and `package-layers.md`, a second sense of the term; recorded
  in the second-pass row (4.3). The fresh-context check's declined points are in
  `design.md`, "Points declined during implementation".

## 3. The four pilot moves

Delivers the four description-only moves, each removed sentence matched to the
sentence holding it in its new home before removal (D1, D6; D3's citation of the
requirement it leaves in place). Touches `docs/development/ARCHITECTURE.md`
("Marketplace identity"), `docs/development/TESTING.md` ("Private Service
Dependencies"), `openspec/specs/marketplace-identity/testing.md`,
`openspec/specs/registry-discovery/configuration.md` ("Account issuers") and
`docs/operator-handbook.md` ("Registry account issuers").

- [x] 3.1 Move 1 (D1): `ARCHITECTURE.md`, "Marketplace identity" becomes one paragraph
  keeping the package-map facts — `kit/identity` a foundation kit below every role and
  domain, owning scheme-tagged principals, Ed25519 and EIP-191 signer and verifier
  dispatch, the version 3 request and response profile and the verifiers of signed
  evidence, composition roots injecting the signers; every authority admitting through
  the admission core `kit/authenticated-requests`, which authenticates who signed, the
  principal and the account a `Market-Account` certificate binds it to where the
  authority pins its issuer, and grants nothing; what a principal or account may do is
  the policy of the capability owning the route — and its links to
  [`messaging.md`, "Who signed is authenticated apart from what a signer may do"](../../../../docs/guidance/engineering/messaging.md#who-signed-is-authenticated-apart-from-what-a-signer-may-do),
  the [identity specification](../../../specs/marketplace-identity/spec.md) and
  [companion](../../../specs/marketplace-identity/architecture.md), and
  [`registry-discovery`'s "Write admission"](../../../specs/registry-discovery/architecture.md#write-admission).
  Before removing each other sentence, match it to the identity companion's "The
  admission core", "Account login and the account service" or "Local buyer profile
  boundary", `tools/request-replay/README.md`, or "Write admission"; one with no match
  moves to the companion first. Verify: the match list is in the task note, and the
  heading `#marketplace-identity` is unchanged.
  Done. Map: `ARCHITECTURE.md#marketplace-identity`, three paragraphs and a see-also →
  one paragraph there (heading kept). Matches, removed sentence → where it is held, in
  the identity companion unless named otherwise; beside the sections 3.1 lists, its
  "Identity capability layering", "The version 3 request profile", "Exact-retry
  resolution" and "Account certificates" hold some:
  - "core, domain, settlement and service-peer code handles only the signer interface…"
    → companion, "Identity capability layering" ("core roles and adapters see only a
    public principal and a signing operation"), which holds the idea without listing the
    four kinds of code.
  - "over the standalone replay component `tools/request-replay`" → "The admission
    core", first paragraph, and `tools/request-replay/README.md`.
  - "verified, dispatched, run again as an exact retry, answered with its recorded
    outcome, or refused; every answer … signed" → "Identity capability layering" (the
    core admits, reserves, resolves the exact retry, signs every answer), "Exact-retry
    resolution", and "The version 3 request profile" ("Every answer to a request
    carrying a request identity is signed").
  - `Market-Account` covered on any request; verified against pinned issuers before any
    route; an authority pinning none refuses every certificate → "The version 3 request
    profile" and "The admission core" ("An authority trusting no issuer refuses every
    certificate … the storefronts, the provisioning service and the API-credits service
    pass none").
  - "Grants stay in each route … no listing or publisher route does" →
    `registry-discovery`'s "Write admission" ("The five listing and publisher write
    routes … never do").
  - The buyer CLI's sign-in, written-back key and best-effort certificate → "Account
    login and the account service" (sign-in), "Local buyer profile boundary" (the
    profile's ordinary primary key) and "Account certificates" (the source given only
    where the descriptor lists the issuer; best effort).
  - "Buyer core resolves one buyer identity at the command boundary … every buyer
    plugin receives only the signer and safe profile context" → no match: added first to
    "Local buyer profile boundary", citing `buyer-orchestration`'s "Core owns profile
    selection and signer injection".
  - The see-also's coverage, refusals, replay bounds and exact-retry rules → the kept
    specification and companion links ("The version 3 request profile", "The bounds of
    replay state", "Exact-retry resolution").
- [x] 3.2 Move 2 (D1): remove `TESTING.md`'s `e2e_buyer_rfq` paragraph in "Private Service
  Dependencies", first matching each sentence to
  [`buyer-compute-rfqs/testing.md`, "The lane"](../../../specs/buyer-compute-rfqs/testing.md#the-lane)
  or its "Account-granted writes"; what has no match is added there first. Verify: the
  match list is in the task note.
  Done. Map: `TESTING.md#private-service-dependencies`, the `e2e_buyer_rfq` paragraph
  → `buyer-compute-rfqs/testing.md#the-lane`. Matches: the RFQ flow, the write-scoped
  key and the read-scoped refusal, and the Helm release → "The lane" as it stood. No
  match, added there first: each party its own principal, programmed in turn, signing
  in by the code grant with the key its login wrote; `registry-b` pinning the double's
  issuer; "an account-granted write is proven in the registry's integration suite" →
  a link from "The lane" to its "Account-granted writes".
  Review follow-up: the RFQ lane now cites the product requirements exercised by
  its signed creation, filtered search, partial response, and private introductions.
- [x] 3.3 Move 3 (D1, D3): add `## The lane` to
  `openspec/specs/marketplace-identity/testing.md`, holding `TESTING.md`'s
  `e2e_account_login` narrative with its links re-expressed for the file's depth, opening
  with which observations the scenario collects and citing
  [`test-compatibility`'s "The account login runs in the VM lane against the account double"](../../../specs/test-compatibility/spec.md#requirement-the-account-login-runs-in-the-vm-lane-against-the-account-double),
  which stays there; it states no requirement of its own (D2). Remove the narrative
  from `TESTING.md`, which keeps the account double's description (what it mirrors, its
  controls, the lane's configuration) and ends it naming both scenarios,
  `e2e_account_login` and `e2e_buyer_rfq`, each linking its owner's "The lane", and that
  the Helm release runs no account double, so both run in the pipeline's VM lane alone.
  Verify: `git grep -n "e2e_account_login\|e2e_buyer_rfq" docs/development/TESTING.md`
  finds both names; `TESTING.md#private-service-dependencies` keeps its heading, which
  `e2e-tests/README.md`, `lane-doubles.md` and the identity companion link; `git diff
  --name-only $(git merge-base HEAD origin/dev) -- 'openspec/specs/*/spec.md'` prints
  nothing.
  Done. Map: `TESTING.md#private-service-dependencies`, the `e2e_account_login`
  narrative → `marketplace-identity/testing.md#the-lane`, verbatim (it carries no link,
  so none needed re-expressing), opened by the observations the cited requirement
  states and the driver's path, and closed by the Helm sentence. `TESTING.md` keeps the
  double's description and ends with both names, each linking its "The lane", and the
  Helm sentence for both. The grep finds both names (`TESTING.md:1148,1150`); the heading
  and its inbound links (`e2e-tests/README.md:157`, `lane-doubles.md:12`, the identity
  companion `:657`, `TESTING.md:238,513,518`) resolve; no `spec.md` differs. Its mention
  of the live verification links `TESTING.md`, "Live verification", which it sat beside.
- [x] 3.4 Move 4 (D6): in `registry-discovery/configuration.md`, "Account issuers", replace
  the overlap procedure with the trust property — the registry trusts exactly the keys
  its configuration lists, so rotating and removing a key are edits to that list —
  linking [the operator handbook, "Registry account issuers"](../../../../docs/operator-handbook.md#registry-account-issuers),
  and cite its requirement,
  [`registry-discovery`'s "A registry pins the keys of the account issuers it trusts"](../../../specs/registry-discovery/spec.md#requirement-a-registry-pins-the-keys-of-the-account-issuers-it-trusts),
  for the observable behaviour; the type, default and refusals stay. In the handbook's
  step 1, replace the list of refused entries with a link to
  [the reference's "Account issuers"](../../../specs/registry-discovery/configuration.md#account-issuers),
  add that the descriptor then lists the issuer, and keep the chart values' YAML, the
  `Recreate` strategy, and the `helm rollback` recovery; step 2 keeps "its
  `max_lifetime_seconds`, 3600 when unstated". Verify: `grep -n "3600 when unstated\|helm
  rollback\|accountIssuers:" docs/operator-handbook.md` finds each; the reference names
  no handbook step.
  Done. Map: `registry-discovery/configuration.md#account-issuers`, the overlap
  procedure → `operator-handbook.md#registry-account-issuers`, steps 2 and 3 (announce,
  list beside, sign, remove after the longest lifetime; a compromised key removed by
  the operator's edit), the reference keeping the trust property, the requirement's
  citation and the handbook link. The handbook's step-1 refusals (plain-HTTP issuer, a
  non-Ed25519 key, a repeated `kid`, a bound below 2100) → the reference's startup
  refusals, which list each; step 1 links them and says the descriptor lists the issuer.
  The grep finds `accountIssuers:` (1496), `helm rollback` (1507) and "3600 when
  unstated" (1512); the reference names no step.
- [x] 3.5 Verification point. No suite proves prose: the task notes of 3.1–3.4 hold each
  move's fragment map (old location, new location) and each removed sentence's match
  (D7); `make check-doc-citations CHANGE=clarify-documentation-placement`, `make
  check-citations CHANGE=clarify-documentation-placement` and `make check-guidance`
  pass, the new `testing.md` section included; `git diff --name-only $(git merge-base
  HEAD origin/dev) -- 'openspec/specs/*/spec.md'` prints nothing.
  `change-workflow run pre-commit clarify-documentation-placement` reports no failure.
  End-to-end: `e2e_account_login` and `e2e_buyer_rfq` run in the VM lane, whose
  descriptions move; the change alters neither scenario, so their result shows only that
  nothing else changed, and none is owed.
  Done: fragment maps and matches are in 3.1–3.4; `make check-doc-citations`, `make
  check-citations` and `make check-guidance` pass, and every relative link and anchor in
  the seven edited files resolves (a local script); no `spec.md` differs from
  `origin/dev`'s merge base. Pre-commit passed, exit 0. End-to-end confirmed as planned:
  the two VM scenarios, unaltered, none owed. The identity companion's "Local buyer
  profile boundary" clause and the RFQ lane's additions are the only material a
  destination lacked.

## 4. The backlog rows

Delivers the unowned rows D3, D4 and D8 name, separately, in `openspec/changes/README.md`,
"Unowned work with no campaign" (D3, D4, D8).

- [x] 4.1 Add D3's row: the allocation of `test-compatibility`'s product scenario
  requirements — account login in the lane and live, the rate-deal, dispute and
  funds-exhaustion qualifications, the buyer's watchdog, VM guest isolation, the
  real-provisioning delivery and relay scenarios, the bare-metal payment purchase — each
  decided on its own in a change's design, moving to the capability it proves where it
  states that capability's promise, a contract of the shared harness (its runner,
  stages, lane time, doubles and controls) staying with `test-compatibility`. Its origin
  names this change. Verify: the row is its own, apart from 4.2's.
  Done: its own row after the second-pass row, linking "What a capability is".
- [x] 4.2 Add D4's row: the review-wheelhouse drift — `review-wheelhouse`,
  `review-wheelhouse-scope` and `review-wheelhouse-prepare` are declared `.PHONY` in the
  `Makefile` with no rule, while [`review-artifacts`'s specification](../../../specs/review-artifacts/spec.md)
  and its "Evidence", and `TESTING.md`, "Offline Review Validation", describe them as
  current; restore the entry points or retire the requirements. Its origin names this
  change. Verify: `make -n review-wheelhouse` still prints "Nothing to be done", so the
  row states the tree as it is.
  Done: the row after 4.1's; `make -n` prints "Nothing to be done" for each target, and
  both scripts and their tests under `scripts/tests/` exist. The row names which
  document describes which target (none names `review-wheelhouse-prepare`, unlike
  D4's wording) and keeps the old item's placement point.
- [x] 4.3 Trim the second-pass row (D8) only for what this change closes: "capability
  boundaries" gives way to the test's remaining application — `TESTING.md`'s canonical
  deal, lane time and live verification, the kit-area order between `ARCHITECTURE.md`
  and `package-layers.md`, and the identity companion's list of unauthenticated routes,
  which names product routes; its "`docs/development/TESTING.md`'s offline
  review-wheelhouse procedure" item points to 4.2's row; every other item stays as
  listed. Verify: `git diff -U0 openspec/changes/README.md` removes no item but those
  two.
  Done: the "capability boundaries" item gives way to the test's remaining application,
  and the wheelhouse item points to 4.2's row; `git diff -U0` changes that one row
  and adds two. Outside the plan's wording: the same item records the kit sense of
  "capability" (section 2's handoff), found while defining the term. The row's lead,
  "document placement, capability boundaries, and a review…", is left as the audit's
  scope.

- [x] 4.4 Verification point. `change-workflow check index` and `make check-change-index`
  pass; `make check-doc-citations CHANGE=clarify-documentation-placement` passes.
  `change-workflow run pre-commit clarify-documentation-placement` reports no failure.
  End-to-end: none — no scenario exercises the change index, and none is owed.
  Done: `change-workflow check index`, `make check-change-index` and `make
  check-doc-citations CHANGE=…` pass, the last reading only the change's documents, so
  the rows' links were resolved by hand; pre-commit passed, exit 0. End-to-end
  confirmed: none.

## 5. The fragment map and the whole change's citations

Delivers the change's record of every move and the check that every touched heading's
inbound links resolve (D7).

- [x] 5.1 Add `## Design promotion record` to `design.md`: one row per decision, D1–D9,
  naming the file and heading each landed in, or none with its reason, as the proposal's
  "Knowledge to promote" gives them, with roadmap and index currency rows for closeout to
  complete; and the fragment map of sections 1–4, old location to new. Verify: `make
  check-doc-citations CHANGE=clarify-documentation-placement` resolves every link the
  record makes.
  Done: D1–D9 each with its location or none and why, D1, D3 and D5 naming every place
  they landed, beyond the proposal's shorter list; roadmap and index currency rows
  left to 6.5 and 6.6; a ten-row fragment map. The citation check passes, and a local
  script resolves every link and anchor in `design.md`.
- [x] 5.2 Run `git grep -n` for every touched heading's fragment — `AGENTS.md`'s
  `#documentation-placement` and `#exceptions-to-shared-guidance`,
  `openspec/README.md`'s `#documentation-placement` and `#what-a-capability-is`,
  `ARCHITECTURE.md`'s `#what-this-document-holds` and `#marketplace-identity`,
  `documentation.md`'s `#a-document-holds-one-kind-of-material`, `TESTING.md`'s
  `#private-service-dependencies` and `#offline-review-validation`, the handbook's
  `#registry-account-issuers`, `registry-discovery/configuration.md`'s
  `#account-issuers`, and the two `testing.md` files' `#the-lane` — and confirm each
  target heading exists. Verify: every hit resolves; the citation checks below pass.
  Done: each fragment's `git grep` (outside the archive) finds its inbound links; every
  relative link and anchor in the 21 Markdown files holding one of these fragments
  resolves (a local script), which shows each hit's target heading exists.
- [x] 5.3 Verification point. `make check-repository CHANGE=clarify-documentation-placement
  CHANGE_BASE=dev` passes (comment hygiene, documentation citations, citations, history
  wording, capability index, guidance), and `change-workflow openspec validate
  clarify-documentation-placement --strict` accepts the change with no deltas.
  `change-workflow run pre-commit clarify-documentation-placement` reports no failure.
  End-to-end: none — the change alters no behaviour; validation's pipeline run shows
  only that nothing else changed, and none is owed.
  Done: `make check-repository CHANGE=… CHANGE_BASE=dev` passes every check it names;
  strict validation accepts the change with no deltas (`skip_specs`); pre-commit
  passed, exit 0. End-to-end confirmed: none.

## 6. Closeout

- [x] 6.1 Comment hygiene: run `change-workflow check change-names
  clarify-documentation-placement`, `change-workflow check task-references
  clarify-documentation-placement`, `make check-comment-hygiene` and `make
  check-history-wording`; the change adds no code comment, and any report returns the
  change to implementation.
  Done: the four checks pass (`check-history-wording` with `CHANGE_BASE=dev`). The
  change's diff from `dev` is Markdown and its own `.openspec.yaml` alone: no code
  comment added.
- [x] 6.2 Import placement: confirm the change added or moved no import; one it did returns
  the change to implementation.
  Done: no file outside Markdown and the change's own records differs from `dev`; no
  import added or moved.
- [x] 6.3 Documentation compliance: re-check D1–D9 against the workflow's placement rules
  and `openspec/README.md`, "Documentation placement", as the change leaves it, and
  confirm each permanent passage sections 1–4 wrote describes the current state with no
  wording relative to the change.
  Done: each decision sits where the placement table puts it — the portable rule in
  engineering guidance, the table and capability test in `openspec/README.md`, the
  exception spanning every capability's `configuration.md` in `AGENTS.md`, each moved
  passage in its owner's guidance file, companion or handbook. The added permanent lines
  carry no "now", "no longer", "moved", "will be" or the change's name (a grep of the
  diff from `dev`), and read as the current state.
- [x] 6.4 Narrative compression: shorten the completed task notes to what landed, the
  fragment maps and sentence matches, the rows deferred, and the destinations, moving any
  alternative or review rationale into `design.md` first.
  Done: notes of 1.1, 1.2, 2.1, 2.6, 3.5 and 5.3 shortened; 1.1 and 1.2 carry
  correction notes for the wording since tightened and merged; 2.6's declined
  fresh-context points moved to `design.md`, "Points declined during implementation",
  and its transient handoffs dropped, the kit sense of "capability" kept as deferred.
  Fragment maps and sentence matches kept whole.
- [x] 6.5 Roadmap currency: `docs/development/ROADMAP.md` names no goal or gap this change
  serves; record that disposition in the design-promotion record.
  Done: no goal of `ROADMAP.md` concerns documentation placement; none affected,
  recorded in the design-promotion record.
- [x] 6.6 Campaign index currency: in `openspec/changes/README.md`, the change's row in
  "Independent active changes" set to its closeout status; it has no campaign and no
  graph line; the rows section 4 added stay unowned. `make check-change-index` passes;
  record the update in the design-promotion record.
  Done: the row is `in closeout`, its notes rewritten; no other row's status or
  `Depends on` touched; `change-workflow check index` and `make check-change-index`
  pass; recorded in the design-promotion record.
- [x] 6.7 Packaging (this repository's part, `openspec/README.md`, "Packaging"): `make
  check-packaging` and `make check-architecture-change
  CHANGE=clarify-documentation-placement` pass; the change touches none of `.agents/`,
  `.claude/` or `.codex/`, so `make check-agent-skills` is not owed.
  Done: `change-workflow run pre-archive clarify-documentation-placement` ran both
  checks at `7140af735`, passed, exit 0; the change owns no architecture row.
- [x] 6.8 End-to-end pipeline (this repository's part, `openspec/README.md`, "End-to-end
  pipeline"): record the pipeline run the latest passing validation gathered and its
  result; `e2e_account_login` and `e2e_buyer_rfq`, whose descriptions moved, exercise no
  behaviour the change altered, since it alters none.
  Done: from `reviews/16-validation.md`, the latest passing validation, of `11e729662`:
  run 50522773416 (`e2e.yml`), success — the VM lane 1258 passed, the API-credit lane 4
  passed, the bare-metal job succeeded; local and Helm evidence passed, nothing waived.
  `e2e_account_login` and `e2e_buyer_rfq` passed in the VM lane; neither runs against
  Helm, whose charts do not serve them. No section owed an observation to validation.
  The run describes `11e729662`, the commit the pre-closeout review read; closeout
  starts from `7140af735`, the landing-branch merge, which differs from it in Markdown
  alone (`documentation.md`, `comments.md` and the change index), so the evidence
  describes the code the closeout commit carries, as the owner directed this run.
- [x] 6.9 Promotion: the permanent documents are written by sections 1–4 —
  `docs/guidance/engineering/documentation.md`, "A document holds one kind of material";
  `openspec/README.md`, "Documentation placement" and "What a capability is";
  `AGENTS.md`, "Documentation placement" and "Exceptions to shared guidance";
  `docs/development/ARCHITECTURE.md`, "What this document holds" and "Marketplace
  identity"; `docs/development/TESTING.md`, "Private Service Dependencies";
  `openspec/specs/marketplace-identity/testing.md`, "The lane";
  `openspec/specs/registry-discovery/configuration.md`, "Account issuers";
  `docs/operator-handbook.md`, "Registry account issuers"; `openspec/specs/README.md`'s
  introduction; and `openspec/changes/README.md`'s unowned rows. Complete the
  design-promotion record. No capability gains a companion, so the capability index's
  table is unchanged.
  Done: each document listed holds what sections 1–4 wrote, merged with the landing
  branch; the design-promotion record names every decision's location, with roadmap and
  index currency. No `spec.md` is written: the change has no delta, and every permanent
  `spec.md` is left as it is. No capability has a new id, so no `index.md` changes;
  `make check-spec-index CHANGE=…` and `make check-capability-index` pass.
- [x] 6.10 Guidance placement: the change rewrote `documentation.md` (engineering),
  `openspec/README.md`, `AGENTS.md` and its exception table, and a capability guidance
  file (`marketplace-identity/testing.md`); read each against the layer test — the
  engineering rule with a neutral example, the exception beside the systems it spans in
  the root guidance — and run `change-workflow check guidance
  clarify-documentation-placement` and `make check-guidance`.
  Done: the engineering section names no repository, tool or path and keeps its
  neutral billing example, the merged handbook paragraph included; the placement table
  and capability test are repository guidance spanning capabilities; the exception
  spans every capability's `configuration.md`, so it sits in the root guidance's table;
  identity's "The lane" is guidance beside its capability. Nothing moved. Both checks
  pass (108 files, 7 exception rows).
- [x] 6.11 Documentation citations: `change-workflow check citations
  clarify-documentation-placement`, `make check-citations
  CHANGE=clarify-documentation-placement` and `make check-doc-citations
  CHANGE=clarify-documentation-placement` pass, every unresolved citation corrected; the
  change has no spec deltas (`skip_specs: true`), which `change-workflow openspec
  validate clarify-documentation-placement --strict` accepts.
  Done: the three checks pass with no unresolved citation; strict validation accepts the
  change with zero deltas under `skip_specs`.
- [x] 6.12 Archival: `change-workflow openspec archive clarify-documentation-placement -y
  --skip-specs`, last; correct in place any link it reports, and confirm no permanent
  `spec.md` changed.
  Done: archived to `openspec/changes/archive/2026-12-19-clarify-documentation-placement/`,
  exit 0, no link reported; `--skip-specs`, the change having no delta. No permanent
  `spec.md` differs (`git diff --name-only`), and none needs a fix against the code,
  which the change does not touch. The index row links the archived directory.
