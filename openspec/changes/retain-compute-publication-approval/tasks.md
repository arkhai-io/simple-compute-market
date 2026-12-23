# Tasks

The decisions (`D<n>`) are `design.md`'s; the requirements are the change's deltas,
`specs/storefront-publication/spec.md` and `specs/market-composition/spec.md`. Every
section bumps each package it changes once, measured against its version on the landing
branch (`docs/guidance/repository/package-versions.md`), and relocks with `make lock`
before its commit, which `change-workflow run pre-commit` checks.

## 1. The publication kit's approval store, gate and routes

Delivers the kit side of publication approval: the terms digest, the durable approval
record and withdrawal epochs with their retention, the gate's decision, the refusal
path's narrowing and close, the awaiting entries, and the approve and list route
service with its contract and typed client (D2, D3, D4, D6, D9, D10, D11; "Publication
approval is kit-owned", "A publication approval binds a candidate's identity and terms
of sale", "Publication approvals are durable and idempotent", "An operator previews and
approves publication"). Touches `kit/capacity-publication` and, for the per-option
classification both domains' hooks share, `kit/settlement-runtime`.

Triage note (sections 1–6): the change returned to design from the first round's triage
(design.md, "Settled at the implementation triage"); the accepted corrections are under
"Corrections carried to the replan" after section 6.

- [x] 1.1 Add the terms document's version and digest to the kit
  (`kit/capacity-publication/src/market_capacity_publication/approvals.py`):
  `TERMS_DOCUMENT_VERSION = 1`, a function adding `"terms_document": 1` to a domain's
  identity-and-terms mapping and digesting its RFC 8785 canonical JSON through
  `market_identity`'s `canonical_json` (`kit/identity/src/market_identity/canonical.py`)
  as `sha256:` and 64 lowercase hexadecimal digits, and the digest-form check the approve
  route applies. The kit reads no field of the document (D2, D6). Add
  `arkhai-kit-identity` to the kit's dependencies. Verify with unit tests in
  `kit/capacity-publication/tests/unit/test_publication_gate.py`: key order and number
  encoding do not change a digest, a changed term does, and a digest of any other form
  fails the check.
  - Done: `TermsDocument.of`, `terms_digest`, `is_terms_digest` and
    `TERMS_DOCUMENT_VERSION` in `approvals.py`; `arkhai-kit-identity` added. Unit
    (`test_publication_gate.py`, the digest tests): passed. `TermsDocument` also
    computes the differing members of two documents generically, which the gate's
    `awaiting_approval` entries report as `fields`, so the kit names no field.
- [x] 1.2 Add the kit's migration (`kit/capacity-publication/src/market_capacity_publication/migrations.py`),
  one `Migration` creating `publication_approvals` and `publication_withdrawals` as D3
  shows them, for the VM and bare-metal chains to append (D3, as planning settled it);
  add `arkhai-kit-schema-migrations` to the kit's dependencies, as `kit/pool-overrides`
  has it. Verify with a library-integration test in
  `kit/capacity-publication/tests/integration/test_approval_store.py` that applies the
  migration to a fresh SQLite database and reads both tables' columns and keys; add
  `tests/integration` to the kit's `testpaths` in `kit/capacity-publication/pyproject.toml`.
  - Done: `PUBLICATION_APPROVALS` (ID `capacity_publication_approvals`) in
    `migrations.py`; `arkhai-kit-schema-migrations` added, with `tests/integration` in
    `testpaths`. Library integration (`test_approval_store.py`, the migration test):
    passed.
- [x] 1.3 Implement the approval store in `approvals.py` over the storefront's SQLite
  database: a key's current epoch (0 with no withdrawal row) and `closed` mark; raising
  the epoch, with or without the mark, committed in its own transaction before the
  caller's listing write (D3, as planning settled it); clearing the mark on reopen;
  recording an approval in the current epoch with its administrator subject, idempotent
  within the epoch and a new row in a later one; whether an approval of the current epoch
  names a digest; and pruning, with a retention limit, only rows of an earlier epoch whose
  key's latest `withdrawn_at` is older than the limit, never a current-epoch row and
  never a withdrawal row (D3; 26 F5, 36 F3). Verify with library-integration tests in
  `test_approval_store.py`: a repeated approval leaves one row; the same digest after a
  raise is a new row and only it authorizes; a raise committed with no listing write
  after it leaves no earlier approval authorizing (26 F1); prune removes an earlier
  epoch's row behind an old withdrawal, keeps one behind a recent withdrawal however old
  its `approved_at`, and keeps every current-epoch row and every withdrawal row; with no
  limit nothing is pruned.
  - Done: `SQLitePublicationApprovalStore`: the raise and the approval each in its
    own `BEGIN IMMEDIATE` transaction, the mark's clear and the prune each a single
    autocommitted statement, with an injected clock (`injected_time` by default, so
    `arkhai-injected-time` is a dependency). Library integration
    (`test_approval_store.py`): passed, every case the task names, the crash case as
    a raise read back through a second store over the same file. The gate takes the
    store through an `ApprovalStore` protocol, so its unit tests use an in-memory
    double (`tests/unit/approval_doubles.py`).
- [x] 1.4 Implement the gate in `approvals.py`: the mode (`automatic`, `operator`), the
  domain hook protocol D6 names — the identity-and-terms document of a candidate and of a
  listing's approved terms less its ruled-out options, with each approved option's
  classification and whether a mechanism is unknown or a registry whose authorities the
  options carry is unread; the narrowed write; the reopen at stored terms — and the
  decision for a new candidate, a reconciled listing and a refused candidate: *apply*
  (automatic mode, or a current-epoch approval of the fresh digest), *hold* at the
  approved terms with an `awaiting_approval` entry or a hold reason
  (`settlement_mechanism_unknown`, `dispute_authorities_unread`), or *narrow* to the
  approved terms less the ruled-out options, raising the epoch first, and closing as
  `no_settlement_option` with the `closed` mark when none remains; a key marked `closed`
  is reopened only on a current-epoch approval; an availability close reopens at
  unchanged terms without one (D2, D3, D4, D6, D8). Automatic mode never raises an epoch.
  Verify with unit tests in `test_publication_gate.py` over a fake hook and an in-memory
  store, one per row of D2's table and per D4 case: the ruled-out option beside an
  unknown one, a returning option needing a fresh approval at a digest approved before,
  the held change reporting no awaiting entry, and the decisions automatic mode makes.
  - Done: `PublicationApprovalMode`, `CandidateTerms`, `ApprovedTerms` (with an
    opaque `payload` the domain's narrowed write reads back), `PublicationApprovalHook`
    (the refusal path's needs: `approved_terms`, `write_narrowed`) and
    `PublicationGate` with `candidate`, `listing`, `reopened` and `prune`. The answers
    are `APPLY`, `KEEP` (the approved terms: an open listing left as it is, a closed
    one reopened at them), `NARROW`, `CLOSE` and `HOLD`; the gate records its
    `awaiting_approval` and `hold` entries into the cycle's report itself. A `closed`
    mark is cleared only by `gate.reopened(key)`, which the domain calls after its
    reopen succeeds, so a failed reopen keeps the key closed. When a withdrawal is due
    and the fresh digest is approved in the current epoch, the gate raises the epoch
    and answers `APPLY`. Unit (`test_publication_gate.py`, 35 tests): passed.
- [x] 1.5 Route refused candidates through the gate in `RefusedCandidates`
  (`kit/capacity-publication/src/market_capacity_publication/cycle.py`): in operator
  mode a refused candidate whose listing's approved terms keep an option is narrowed, one
  with none left closes with the epoch raised and marked, and one with an unknown
  mechanism or an unread registry is held; `core_storefront`'s runner
  (`core/storefront/src/core_storefront/publication_runner.py`) is unchanged (D6, as
  planning found). Extend `SiteDerivationLog` with an `awaiting_approval` list beside
  `holds`, `refusals` and `reports` (D11), recorded only by a cycle that ran, as the
  others are. Verify with unit tests in `kit/capacity-publication/tests/unit/test_cycle.py`:
  each refusal outcome in each mode, a preview recording no write and no epoch, and an
  awaiting entry appearing in and clearing from a site's derivation.
  - Done: `RefusedCandidates` takes `gate` and `approval`; in operator mode a
    `NoSettlementOption` whose candidate has an open listing goes through
    `gate.listing(..., fresh=None)`. `NARROW` writes through the hook and returns the
    refusal as a string, which core's runner records as a failed candidate without
    closing; `CLOSE` returns a configuration-ruled-out `NoSettlementOption`, which the
    runner answers by calling `close_candidate_listing`, as today. A hook or store
    failure holds the listing as `publication_approval_unreadable`, and a failed
    narrowed write is reported after the committed raise. `SiteDerivationLog` and
    `site_derivations` carry `awaiting_approval` beside the other three lists, which
    adds that key to every site's `publication_derivation` in status. Unit
    (`test_cycle.py`): passed; the tests call `refuse` and `close_candidate_listing`
    as the runner would, with no runner, and check what each returns. The existing
    derivation tests' expected shapes, and the two storefronts' status assertions
    (`domains/vms/storefront/tests/integration/test_publication_loop.py`,
    `domains/bare_metal/storefront/tests/test_http_system.py`), are given the new
    list in this section, since its pin moves reach them.
- [x] 1.6 Add the approve and list route service, its contract and its typed client, on
  the pool-override kit's pattern (`kit/pool-overrides/src/market_pool_overrides/`):
  `approval_contract.py` (paths, signed operations, resources),
  `approval_routes.py` (framework-free, over a derivation hook returning, per configured
  site, the derived candidates, the listings, the holds and a failed derivation's reason)
  and `approval_client.py` (async and sync, over a storefront client's
  `authenticated_request`), all under `kit/capacity-publication/src/market_capacity_publication/`.
  The approve route answers each outcome of D10's table with its code — recorded or
  already recorded, `candidate_unknown`, the retryable `candidate_unavailable` for an
  underivable candidate, a held one (naming its hold, no digest named as current) and an
  unmatched key while any site's derivation failed (naming every failed site),
  `terms_digest_malformed`, and `terms_digest_stale` naming the current digest — judges a
  key a listing holds against that listing's site alone, and calls a wake hook once it
  records; the list route reports approvals, awaiting candidates and held ones per site
  and a failed site as failed (D10; 09 F3, 18 F1, 36 F2). Verify with unit tests in
  `kit/capacity-publication/tests/unit/test_approval_routes.py`, one per outcome, each
  refusal recording nothing, and the client's requests checked against the contract.
  - Done: `approval_contract.py` (path `/api/v1/admin/publication-approvals`; `POST`
    `admin_approve_publication`, exact retry `recorded`, resource the percent-encoded
    key; `GET` `admin_list_publication_approvals`, `rerun`, no resource; the pydantic
    wire models, so `pydantic` is a declared dependency), `approval_routes.py`
    (`PublicationApprovalRouteService` over an `ApprovalDerivationHook` returning
    `SiteApprovalDerivation`s of `DerivedKey`s; HTTP 404, 503, 422 and 409 for the four
    codes) and `approval_client.py`. The digest's form is checked before deriving.
    The service takes the record through an `ApprovalRecordStore` protocol. Unit
    (`test_approval_routes.py`): passed; the client's requests are checked against
    the contract's binding over a recording transport, and the client against a
    real route is application integration in sections 3 and 5.
- [x] 1.7 Add the per-option classification both domains' hooks share to
  `kit/settlement-runtime/src/market_settlement_runtime/option_classification.py`: an
  approved option's mechanism is ruled out when not composed, configured or enabled, or
  unready with any blocker but a reachability one; unknown when unready with
  reachability blockers only (`MechanismReadiness.unknown`); kept when ready; an option
  whose mechanism is kept or unknown is ruled out when a per-option check refuses it, the
  rate servicing declaration's `RateServicing.require_option`
  (`kit/settlement-runtime/src/market_settlement_runtime/rate_servicing.py`) among them
  (D4; 18 F4, 26 F3). Verify with unit tests in
  `kit/settlement-runtime/tests/unit/test_option_classification.py`: each mechanism state,
  a configuration blocker beside a reachability one, and a rate option whose treatment
  the declaration no longer services ruled out while its mechanism is ready or unknown.
  - Done: `classify_option`, `classify_options` and `mechanism_standing`; a check is
    any callable raising `ValueError`, as `RateServicing.require_option` does. Unit
    (`test_option_classification.py`): passed.
- [x] 1.8 Verification point: `make -C kit/capacity-publication test` and
  `make -C kit/settlement-runtime test` pass (unit, and library integration for the
  store and migration), and `change-workflow run pre-commit` reports no failure,
  `make check-packaging` and `make check-architecture` among its functional checks.
  End-to-end: none exercises the kit alone; the end-to-end lanes run the default
  `automatic` mode, whose behaviour sections 2 and 4 keep, and none is owed for this
  section.
  - Done: `make -C kit/capacity-publication test` (unit and library integration,
    217 passed) and `make -C kit/settlement-runtime test` (unit, 331 passed).
    `change-workflow run pre-commit --base origin/dev` ran every hook: the relock,
    `check-packaging` and every suite passed but for
    `scripts/tests/test_publish_matrix.py`, whose published-package table
    (`docs/guidance/repository/published-packages.md`) is now given the kit's three
    new internal dependencies; the history-wording check's two findings are
    reworded. Both then pass when run alone (`make test-release-tooling
    TESTS=scripts/tests/test_publish_matrix.py`, `make check-history-wording`), and
    `make check-repository` passes every check but citations. Two failures are
    environmental: `make check-citations` runs `scripts/check_citations.py` under
    `/bin/sh` (run directly, `python3 scripts/check_citations.py
    retain-compute-publication-approval --base origin/dev`, every citation
    resolves), and `scripts/openspec validate --strict` cannot write the read-only
    bun cache in this sandbox. End-to-end scenarios: confirmed, none.
  - Outside the plan: the bumped kits are pinned exactly (`==`) by their dependents,
    so this section moves those pins and patch-bumps each dependent whose shipped
    pins moved (`arkhai-core-buyer`, `arkhai-vms-buyer`, `arkhai-bare-metal-buyer`,
    `arkhai-kit-config`, `arkhai-kit-arkhai-payments`, `arkhai-kit-contact-exchange`,
    `arkhai-apicredits-storefront`), and takes the VM and bare-metal storefronts'
    minor bumps their later sections need (0.34.0, 0.35.0); the provisioning
    service's pin is in its dev group and takes no bump.
  - Handoff to sections 2 and 4: a domain builds `CandidateTerms` and `ApprovedTerms`
    itself and calls `PublicationGate.candidate` before persisting a new candidate
    and `PublicationGate.listing` after its comparison, then acts on the
    `GateAction`: `KEEP` on a closed listing is the reopen at stored terms, `NARROW`
    writes `decision.terms` (its `payload` is the domain's own), and after any reopen
    of a key the domain awaits `gate.reopened(key)`. The refusal path needs only the
    `gate` and an `approval` hook passed to `RefusedCandidates`. The full pre-commit
    run takes about an hour, almost all of it `make test`.

## 2. The VM storefront's configuration, persistence and gated cycle

Delivers operator mode in the VM storefront's publication cycle: the configuration and
its startup refusal, the migration, the terms hook from VM's listing comparison, the
gate at the publish, reconcile and refusal paths, the narrowed write and the reopen at
stored terms, the local refresh of a paused listing no registry holds in either mode, a
seller's reopen at stored terms, and pruning (D1, D2, D3, D4, D6, D7, D8; "A compute
storefront's publication approval is configured", "A publication approval binds a
candidate's identity and terms of sale", "Publication approvals are durable and
idempotent", "An approved listing keeps its approved terms while a change awaits
approval", "A cycle never publishes a paused VM listing no registry holds", and the
operator-mode scenarios of the modified requirements). Touches
`domains/vms/listings` and `domains/vms/storefront`.

- [x] 2.1 Read `[capacity].publication_approval` (absent: `automatic`) and
  `[capacity].publication_approval_retention_seconds` (absent: no limit) beside
  `publication_interval_seconds` in
  `domains/vms/storefront/src/market_storefront/services/publication_loop.py`, and refuse
  startup, naming the key, for a mode other than the two or a retention that is not a
  positive whole number, in `publication_startup_problems`
  (`domains/vms/storefront/src/market_storefront/startup_refusal.py`); report the mode in
  system status (`services/system_service.py`, `models/system_status_models.py`) (D1).
  Verify with integration tests in
  `domains/vms/storefront/tests/integration/test_publishable_startup.py` and
  `test_lifecycle_status.py`: no key reports `automatic`, `"manual"` and a retention of
  zero each refuse startup naming the key.
  - Done: `publication_approval_mode` and `publication_approval_retention_seconds` in
    `utils/config.py` (the refusal names the key, as `site_projection_poll_interval`'s
    does), read per cycle by `run_publication_cycle_once` beside
    `publication_interval_seconds`'s sibling readers, and reported in system status as
    `publication_approval` (`VmSystemStatusResponse`; the typed client's status model
    does not declare it yet, so the test reads it from the response's extra members). The startup refusal
    is `_approval_problems` under the "cannot publish" heading. Application integration
    (`test_publishable_startup.py`: `"manual"`, a retention of zero and of 1.5 each
    refuse startup naming the key; `test_lifecycle_status.py`, through the typed client: no key
    reports `automatic`, `operator` reports `operator`): passed.
- [x] 2.2 Append the kit's migration to the VM chain
  (`domains/vms/storefront/src/market_storefront/utils/migrations.py`) (D3). Verify with
  `domains/vms/storefront/tests/integration/test_migration_chain.py`: a fresh database
  and the floor database `domains/vms/storefront/tests/floor_database.py` builds both
  reach the head with both tables, and a database's published listings are untouched.
  - Done: the kit's `PUBLICATION_APPROVALS` appended after the chain's head. Library
    integration (`test_migration_chain.py`): a fresh database and the floor database
    reach the head with both tables, empty, columns as D3 shows them, nothing
    backfilled; the chain tests' own fresh-versus-adopted comparison passes. The floor
    fixture holds no listing, so "published listings untouched" is shown only by the
    migration creating tables and nothing else.
- [x] 2.3 Build VM's identity-and-terms document in
  `domains/vms/listings/src/arkhai_vms_listings/listing_comparison.py` from its
  `IDENTITY_FIELDS`, `TERM_RESOURCE_FIELDS` and `TERM_LISTING_FIELDS`, so the comparison
  and the document name one set of fields (D2), and the VM hook in
  `domains/vms/storefront/src/market_storefront/services/publication_approval.py`: the
  document and digest of a candidate and of a stored listing's approved terms; each
  approved option classified through the settlement runtime's classification (1.7) with
  the composition's readiness and rate servicing declaration; whether a registry whose
  recommended dispute authorities the options carry is unread while
  `use_registry_dispute_authorities` is on
  (`kit/storefront/src/market_storefront_kit/dispute_configuration.py`;
  `dispute_authorities_unread`, `kit/alkahest/src/market_alkahest/settlement_config.py`)
  (D4; 36 F1); the narrowed write; and the reopen at stored terms (D6). Verify with unit
  tests in `domains/vms/storefront/tests/unit/test_listing_comparison.py` (the document
  holds exactly the comparison's fields, `rate_structure` among them, and a principal
  rotation leaves its digest unchanged) and in
  `domains/vms/storefront/tests/unit/test_publication_approval_hook.py` (classification
  with one unknown and one ruled-out mechanism, a withdrawn rate treatment, an unread
  registry).
  - Done: `terms_fields` in `listing_comparison.py` (so `arkhai-vms-listings` is
    0.12.0 and the storefront's pin is `>=0.12.0`), and `VmPublicationApproval` in
    `services/publication_approval.py`: `candidate_terms` (a fresh derivation, held for
    an unknown mechanism or an unread registry), `approved_terms` (each stored option
    classified, the narrowed terms and the `NarrowedWrite` the kit hands back), and
    `write_narrowed` (write, then republish). The document of a published listing's
    fresh terms is built from `refreshed_listing_resource`, as the handoff said. The
    hook reads the composition through the listing service
    (`ListingService.settlement_composition`) so one provider serves derivation and
    approval. Unit (`test_listing_comparison.py`: the document holds exactly the
    comparison's fields, `rate_structure` among them; a principal rotation leaves the
    digest unchanged; `test_publication_approval_hook.py`, 11 tests: one unknown and
    one ruled-out mechanism, a mechanism not composed, no option left, an Alkahest
    escrow withdrawn with its demands, a rate treatment withdrawn while its mechanism
    is ready and beside an unknown one, an unread registry holding only options that
    carry a dispute authority and only while the setting is on, the narrowed write):
    passed. An option "carries a dispute authority" when its terms hold a `dispute`
    object (`_carries_dispute_authority`); Alkahest's escrows carry none.
  - Outside the plan: the harness's `SettlementCompositionDouble` gained `disputes`
    and reports an Alkahest blocker in `readiness()` as it already did in
    `publication_artifacts`, and the cycle report fixture admits `awaiting_approval`.
- [x] 2.4 Call the gate from VM's cycle (`services/publication_loop.py`):
  `_publish_listing` before `_persist_new` persists a candidate no listing holds;
  `_reconcile_existing` after `compare_listing` and before it writes fresh terms,
  refreshes or reopens; and the refusal path, by giving `RefusedCandidates` the hook
  (1.5). A held change or candidate is reported as awaiting approval or held, a narrowed
  listing is written to its narrowed terms and republished, and a listing marked
  `closed` stays closed until approved (D4, D6, D8). Prune approvals at the end of each
  cycle that is not a preview (D3). Verify with library-integration tests over the cycle
  tests' world (`domains/vms/storefront/tests/integration/test_publication_loop.py`'s
  fixtures) in `domains/vms/storefront/tests/integration/test_publication_approval.py`,
  one per operator-mode scenario of the delta for VM: a new candidate awaits approval and
  publishes once on it; a stale approval and an approval racing a terms change publish
  nothing; a price change keeps the approved price and negotiates at it; an override
  change and a shape change (`A term of sale changes in operator mode`, `An override is
  accepted in operator mode`, `A shape is edited`) behave as the delta says; a backed
  listing reopens at unchanged terms without approval; a withdrawn source and a backing
  change close without approval; a ruled-out option is withdrawn while a rate change
  waits, and returns only on a fresh approval; a listing closed for having no option
  reopens only on one; one unknown mechanism holds the change with no awaiting entry and
  no option withdrawn; an unread registry holds it as `dispute_authorities_unread`; a new
  candidate with an unknown mechanism is held; an unbuildable candidate is held and no
  approval is consumed; automatic mode publishes as before; and prune follows the
  retention rule at a cycle's end.
  - Done: `VmPublicationCycle` builds the gate and the hook from `approval_mode`,
    `approval_store` and `approval_retention_seconds` (read in
    `run_publication_cycle_once`) and passes both to `RefusedCandidates`. The new-
    candidate gate is called from `_reconcile_existing`'s no-listing branch, which the
    runner calls before `_publish_listing`: a held candidate answers
    `REOPEN_UNCHANGED`, so it is skipped rather than failed, and `_publish_listing`
    refuses a key the gate did not clear. A listing's gate (`_gated_listing`) runs
    for every outcome but an open listing's `unchanged`, so a backing disclosure and
    a reconciliation-closed reopen at unchanged terms go through it and pass without
    approval. `KEEP` on a closed listing reopens at stored terms; `NARROW` writes the
    narrowed terms and republishes or reopens; `CLOSE` closes through reconciliation;
    `gate.reopened` is awaited only when a reopen acted, so a listing held locally
    keeps its `closed` mark. The gate's prune runs after convergence in a cycle that is
    not a preview. Library integration (`test_publication_approval.py`, 18 tests over
    the cycle's world through the typed client): a new candidate awaits and publishes
    once, repeated and after a restart; a preview of a new candidate records nothing (a
    preview of a listing's change and a preview's prune are the kit's unit tests'); an
    approval of terms that then changed publishes nothing (the stale and the racing
    approval are one case here, since the cycle's check is the same); a price change
    keeps the approved price until its digest is approved; a withdrawn source closes
    without approval; a listing without disclosed backing is refreshed without
    approval; a closed listing reopens at unchanged terms, and at its approved terms
    though its source's changed; another pool's listing is maintained while a candidate
    awaits; a ruled-out option closes its listing and its return needs a fresh approval
    even of the digest approved before; an unknown mechanism holds a pending change
    with no awaiting entry, and a new candidate with one is refused, offered no
    approval; an unbuildable candidate is refused as `no_settlement_option` and records
    no approval; automatic mode publishes and records nothing; prune follows the
    retention rule in its three cases. An approval is recorded through the store at the
    digest an `awaiting_approval` entry reports, as the approve route will record it.
    Not covered at this level, covered by the hook's unit tests instead: a listing with
    one unknown and one ruled-out mechanism, a withdrawn rate treatment, and an unread
    registry (the harness's single-mechanism double narrows a listing to none); the
    delta's override and shape-edit scenarios, which reach the gate through the same
    comparison outcomes as a rate change (`terms_differ`) or a close (`identity_differs`,
    a new key).
- [x] 2.5 Refresh a paused VM listing no registry holds locally in `_reconcile_existing`,
  in either mode, whether its seller created it paused
  (`services/listing_service.py`) or the carry-over bound it
  (`services/listing_identity_carryover.py`): its refreshed or narrowed terms are written
  and no registry is told; the seller's resume publishes its stored terms (D2, D7; 26 F4,
  36 F4). Verify with library-integration tests in `test_publication_approval.py` and
  `domains/vms/storefront/tests/integration/test_listing_identity_carryover.py`: "A
  listing created paused is refreshed before its resume" and "A paused successor's terms
  are refreshed before its resume" in both modes, and the carried paused and seller-closed
  successors published at their carried terms only on the seller's resume or reopen, a
  changed term of either awaiting approval.
  - Done: `_held_locally` (paused, and no `publications` row `published`) and
    `_publish_stored` in `publication_loop.py`: a refresh, a narrowed write and a
    reopen write the listing and tell no registry while it is held locally, in either
    mode; the seller's resume publishes its stored terms. Library integration
    (`test_publication_approval.py`): in both modes, a listing created paused is
    refreshed before its resume and published at its refreshed terms, and a carried
    paused successor publishes only on its seller's resume, at its carried terms; in
    `operator` mode, a carried successor whose term changed publishes its carried
    terms on the resume and awaits approval of the change, and a carried seller-closed
    successor is left alone by every cycle and reopens on its seller's reopen at its
    stored terms, the change then reported.
    The listings are put in the carried state by direct setup (paused, no publication
    row; closed by the seller through the client): the carry-over's own binding is
    `test_listing_identity_carryover.py`'s and `test_publication_loop.py`'s upgrade
    test, and the creation of a paused listing is `test_listings_api.py`'s. The
    refresh test was shown to fail with `_held_locally` made always false (by hand;
    `test-before` cannot build the round's base here).
- [x] 2.6 Make a seller's reopen of a listing they closed reopen it at its stored,
  approved terms in operator mode (`reopen_order` in `services/publication_service.py`,
  `resume_listing` in `controllers/listings_controller.py`), leaving a pending change to
  the next cycle's report; a seller's create publishes as today in either mode (D8).
  Verify with application-integration tests through the storefront client in
  `domains/vms/storefront/tests/integration/test_listings_api.py`: "A seller reopens a
  listing whose terms changed", and a seller's create in operator mode publishing at once.
  - Done: no code change; `resume_listing` already reopens from the stored row through
    `reopen_order`. Application integration through the typed client
    (`test_publication_approval.py`: "A seller reopens a listing whose terms changed",
    and a seller's create in operator mode publishing at once with no approval
    recorded), run in the cycle's world rather than `test_listings_api.py`'s, whose
    fixtures mock the registries a publish needs.
- [x] 2.7 Verification point: `make -C domains/vms/storefront test` and the VM listings
  package's tests pass (unit, library integration over the cycle, application
  integration for the seller's routes), and `change-workflow run pre-commit` reports no
  failure.
  End-to-end: `e2e_listing_shapes`, `e2e_compute_dynamic_listings`, `multi_registry` and
  `storefront` exercise VM publication in the default `automatic` mode, which this
  section keeps, a paused listing's local refresh aside; no end-to-end scenario runs
  operator mode, and none is owed, since D14 proves it at application integration with
  the in-process registry and site doubles.
  - Done: `make -C domains/vms/storefront test-unit test-integration` (1185 unit and
    801 integration passed; the VM listings package has no tests of its own, its
    comparison is tested in the storefront's unit tests), and `change-workflow run
    pre-commit --base origin/dev` ran every hook on the tree: the relock,
    `check-packaging`, every suite (`make test`) and the repository's checks passed,
    but for citations, which this sandbox runs under `/bin/sh` and which passes run
    as `make check-citations CHANGE_WORKFLOW_PYTHON=<the engine's interpreter>`.
    End-to-end scenarios: confirmed, none runs operator mode, and none is owed;
    `e2e_listing_shapes`, `e2e_compute_dynamic_listings`, `multi_registry` and
    `storefront` run VM publication in `automatic` mode, whose only change is a paused
    listing no registry holds being refreshed locally. No `Owed by validation:` lines.
  - Handoff to section 3: the gate and hook are built per cycle in `VmPublicationCycle`
    (`_gate`, `_approval`); an approval is recorded through
    `SQLitePublicationApprovalStore(db_path)`, and the cycle reads the mode and
    retention in `run_publication_cycle_once`. The approve route's derivation hook
    needs each site's derived candidates, listings and holds: the cycle already
    records an `awaiting_approval` entry (with `terms_digest` or `approved_digest` and
    `pending_digest`) and `hold` entries per site in its report, and the hold reasons
    `settlement_mechanism_unknown` and `dispute_authorities_unread`. A preview of a
    listing's change reports its entry through the gate in `dry_run` with no epoch
    raised. The typed client's status model does not declare `publication_approval`
    (read from `extra`). Bare metal (section 4) can follow `publication_approval.py`'s
    shape: `candidate_terms`, `approved_terms`, `write_narrowed`, a held-locally
    rule only for VM.
  - Outside the plan: the cycle report fixture
    (`tests/fixtures/publication_cycle.py`) admits `awaiting_approval`, which the
    `publish` command's report parsing (section 3) must handle; the harness's
    composition double gained `disputes` and a readiness that reports its Alkahest
    blocker; `ListingService.settlement_composition` is a new public accessor.
    `arkhai-vms-listings` is 0.12.0 and the storefront's pin `>=0.12.0`.
- Handoff, written before 2.1 from the VM code read (kept as the plan's reasoning; the notes above say what was built):
  - A seller's reopen already reopens at stored terms: `resume_listing` calls
    `reopen_order`, which builds the publication from the stored row through
    `_candidate` and derives nothing, so 2.6 may need tests only.
  - Build a published listing's fresh document from `refreshed_listing_resource`
    (stored identity, fresh terms) rather than the fresh resource: the comparison
    ignores an identity field only one side publishes, and a document built from
    the fresh resource would differ from the stored one where the comparison says
    `unchanged`.
  - A VM listing's options take two forms: Alkahest's `accepted_escrows` with their
    `demands` (mechanism `alkahest.v1`) and `settlement_options` (mechanism
    `settlement.schema`); the narrowed write drops ruled-out ones from both, and
    from `publication_clauses`.
  - The hook's inputs: `container.resolved_settlement_composition`'s `readiness()`
    (already merges `disputes.readiness_resources()`), `rate_servicing.require_option`
    as the per-option check, and `disputes.unread_registries()` for the unread
    registry; `composition.disputes.reread()` runs before each non-preview cycle.
  - "No registry holds" a paused listing: `sqlite_client.load_publications` returns no
    row with status `published` for it; `_reconcile_existing` today calls
    `runtime.publish` on a paused listing's refresh, which is the defect 2.5 fixes.
  - The cycle world is `tests.publication_app.publication_app` driven through the
    typed client (`_cycle`, `_listings` in `test_publication_loop.py`);
    `world.composition.alkahest_blocker` sets a mechanism's readiness blocker,
    `world.set_settlement_clauses` and `replaced_setting` change terms.

- Coverage correction: `e2e_listing_shapes` (27 passed), `e2e_compute_dynamic_listings`
  (9) and `multi_registry` (21) ran in the pipeline at `dc6faac1`; `storefront` did
  not run, as no lane selects it and the Helm release does not serve it. No end-to-end
  scenario runs `operator` mode, which application integration proves.

## 3. The VM storefront's operator surface

Delivers what a VM operator uses: the preview's entries, the approve and list routes,
the wake, the status entries, and the `publish approve` and `publish approvals`
commands (D10, D11, D12; "An operator previews and approves publication", "Publication
runs as a controllable storefront lifecycle loop"). Touches `domains/vms/storefront`.

- [x] 3.1 Report each candidate awaiting approval in VM's cycle report with its site, pool,
  derivation key, identity, terms and digest, and each published listing with a pending
  change with its listing ID, approved and pending digests and differing fields, through
  `services/publication_loop.py`; a preview reports them and records nothing (D10, D11).
  Verify with library-integration tests in `test_publication_approval.py`: "An operator
  previews a candidate awaiting approval" and two repeated previews reporting the same
  entries with no approval, epoch or listing changed.
  Done: the cycle and the kit's gate already report both entry forms (section 2);
  an entry's identity is its site, pool, Physical Resource and shape digest and its
  terms document, which holds the identity fields, so the cycle's report changed
  nothing. `tests/integration/test_publication_approval.py`, application integration
  through the typed client (the plan said library integration; the app is what it
  drives): the existing preview case and
  `test_repeated_previews_report_the_same_entries_and_change_nothing`, passing.
- [x] 3.2 Bind the kit's approve and list routes in
  `domains/vms/storefront/src/market_storefront/controllers/admin_controller.py`, as the
  pool-override routes are bound there, with a derivation hook running a preview of the
  publication cycle and a wake hook calling `wake_publication_loop`; system status reports
  `awaiting_approval` in each site's `publication_derivation` (D10, D11). Verify with
  application-integration tests through the kit's typed client in
  `domains/vms/storefront/tests/integration/test_publication_approval_routes.py`: every
  outcome of D10's table, an unmatched key while a site's projection is not held, a held
  candidate refused and listed as held, a failed site listed as failed, an approval while
  the loops run publishing without waiting for the interval, and one while they are held
  publishing nothing until a step or a resume.
  Done: `publication_approvals_router` in `admin_controller.py`, mounted by
  `server.py`; the derivation hook is `derive_publication_approvals`
  (`services/publication_loop.py`), a previewed cycle that collects each derived key
  and reaches no registry. Status already reports `awaiting_approval` through the
  kit's `SiteDerivationLog`. `tests/integration/test_publication_approval_routes.py`,
  application integration through the kit's typed client, passing. The routes are
  also listed in `tests/unit/test_route_declarations.py` (unit) and
  `tests/integration/test_administrator_reach.py` (application integration), which
  refuse an unclassified route. One part of D10's table is not driven through the
  routes: the `dispute_authorities_unread` hold, since the harness's composition
  double builds no option naming a dispute authority. The hook's unit suite
  (`tests/unit/test_publication_approval_hook.py`) shows the hold itself, and the
  routes treat every hold alike.
  Correction: `test_publication_approval_routes.py` drives that hold through the VM
  routes, with a composition double whose options name a dispute authority.
- [x] 3.3 Add `market-storefront publish approve <derivation-key> --terms <digest>` and
  `market-storefront publish approvals` to
  `domains/vms/storefront/src/market_storefront/cli_publish.py`, signed with the
  operator's administrator credential and profile as the other administrator commands
  are, opening no database, and print the preview's awaiting entries in `_print_cycle`
  (D10). Verify with unit tests in
  `domains/vms/storefront/tests/unit/cli/test_publish_command.py`: each refusal code
  printed with its exit status, the stale digest's current digest shown, and the request
  signed by the configured operator.
  Done: `publish` is now a command group whose bare form keeps its options.
  `tests/unit/cli/test_publish_command.py` (unit, a fake client behind the command
  module's factories): each refusal code, its exit status 1, the stale digest's
  current digest, that an approval goes through the administrator client, and the
  preview's awaiting lines. Which key that client signs with is not a unit's to show:
  `tests/integration/test_operator_cli.py` (application integration, the served
  storefront) runs `publish approvals` and a refused `publish approve` under an
  operator's `[Administrator.credential]`. Both pass.
- [x] 3.4 Verification point: `make -C domains/vms/storefront test` passes (unit,
  library integration, and application integration through the typed client), and
  `change-workflow run pre-commit` reports no failure.
  End-to-end: none runs operator mode or the approve command, and none is owed (D14).
  Confirmed: no end-to-end scenario is owed or added, and nothing is owed by
  validation.
  Results: `make -C domains/vms/storefront test` passes, 1192 unit tests (1 skipped)
  and 825 integration tests. `change-workflow run pre-commit --base origin/dev` passes
  its functional checks and fails two in this sandbox only, each passing when run
  another way: the citation check, launched under `/bin/sh`, passes as
  `make check-citations` with `CHANGE_WORKFLOW_PYTHON`; `scripts/openspec validate
  --strict`, which cannot write the read-only bun cache, passes when the same pinned
  1.14.0 binary is run from that cache.

Section 3 handoff (the VM surface section 5's bare-metal counterpart mirrors):

- The routes need a derivation hook of the storefront's own. VM's
  (`VmPublicationCycle(collect_approval_keys=True).derive_approvals`) previews the
  cycle without its registry convergence and keeps, per derived key, the digest and
  hold, a bound listing's from both its sides as the gate combines them; the awaiting entries are taken from the report,
  so only the gate decides what awaits.
- A key with no terms to approve is kept with its hold: a refused payload
  (`payload_unbuildable`, `no_settlement_option`, `settlement_mechanism_unknown`), a
  regionless pool's candidate (`pool_region_missing`), terms that could not be read
  (`publication_approval_unreadable`), and a listing whose held pool or member yields
  no candidate (the hold's reason, matched from the site report). A seller-closed
  listing's candidate keeps its digest and can be approved. Holds are reported in
  either mode, though only `operator` mode's gate acts on the gate's two.
- A configured site fails only as `site_projection_unknown`.
- A new route needs rows in `test_route_declarations.py` (`CONTRACT_ADMITTED` for a
  contract-bound one) and `test_administrator_reach.py`; an application test harness
  mounts the router itself (`tests/publication_app.py`), and
  `RecordingRegistries.published` lets a test wait for a loop's own publish.
- `settlement_publication_defaults()` parses `[pricing].settlements` for the whole
  cycle, so a clause it cannot read fails the cycle and the routes (500), not one
  candidate; a test of an unbuildable candidate states the clause in a pool hint.
- The handbooks, quickstarts and capability documents that describe `publish` do not
  yet describe `approve` or `approvals`: tasks 7.2 onward and closeout own them.

## 4. The bare-metal storefront's configuration, persistence and gated cycle

Delivers operator mode in the bare-metal storefront's publication cycle, as section 2
does for VM (D1, D2, D3, D4, D6, D8; the same requirements, for bare metal, and "A
bare-metal listing's derivation identity includes its shape", "An asking-rate change
refreshes the listing in place" in operator mode). Touches `domains/bare_metal` and
`domains/bare_metal/storefront`.

- [x] 4.1 Add `publication_approval` (`"automatic"` or `"operator"`, default
  `"automatic"`) and `publication_approval_retention_seconds` (a positive whole number,
  or absent) to `CapacitySettings`
  (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/config.py`), refuse an
  invalid value at startup naming the key (`startup_refusal.py`), report the mode in
  system status (`runtime.py`, `models.py`), and regenerate the chart's values schema with
  `make helm-values-schema` (D1). Verify with
  `domains/bare_metal/storefront/tests/test_config_loader.py`,
  `test_values_schema.py` and `test_http_system.py`: no key reports `automatic`, invalid
  values refuse startup naming the key, and the regenerated schema accepts both keys.
  - Done: both keys on `CapacitySettings` (`publication_approval` also stated in the
    packaged `settings.toml`), refused by the settings loader naming the key, which runs
    before `startup_refusal.py`, so that module is unchanged; the runtime carries them and
    status reports `publication_approval`; the chart schema is regenerated. Unit
    (`test_config_loader.py`, `test_values_schema.py`): passed. Application integration
    through the typed client (`test_http_system.py`: both modes reported): passed.
- [x] 4.2 Append the kit's migration to the bare-metal chain
  (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/migrations.py`) (D3).
  Verify with `domains/bare_metal/storefront/tests/integration/test_migration_chain.py`,
  as 2.2 does for VM.
  - Done: `PUBLICATION_APPROVALS` appended after the chain's head. Library integration
    (`test_migration_chain.py`: a floor and a fresh database reach the head with both
    tables, empty, columns as D3 shows them; `test_store_open.py`): passed.
- [x] 4.3 Build bare metal's identity-and-terms document beside
  `compare_bare_metal_listing` in
  `domains/bare_metal/src/arkhai_bare_metal/storefront_publication.py`, from its
  `IDENTITY_FIELDS`, `TERM_RESOURCE_FIELDS` and `TERM_LISTING_FIELDS`, and the bare-metal
  hook in `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/publication_approval.py`,
  as 2.3 builds VM's: classification through 1.7, the unread-registry check, the narrowed
  write and the reopen at stored terms (D2, D4, D6). Verify with unit tests in
  `domains/bare_metal/tests/test_storefront_publication.py` and
  `domains/bare_metal/storefront/tests/test_publication_approval_hook.py`.
  - Done: `terms_fields` and `approval_resource` in `storefront_publication.py`
    (`arkhai-bare-metal` 0.17.0), and `BareMetalPublicationApproval` in
    `publication_approval.py`. Readiness is read for the listing's own clauses, as
    publication reads it. The narrowing of a listing's options, which both storefronts'
    hooks do alike, is one module, `market_settlement_runtime.option_narrowing`, and VM's
    hook now uses it. Unit (`test_storefront_publication.py`,
    `test_publication_approval_hook.py`, `kit/settlement-runtime`'s
    `test_option_narrowing.py`): passed.
- [x] 4.4 Call the gate from bare metal's cycle
  (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/publication.py`):
  `_publish_listing` before `_publish_new`, `_reconcile_existing` after
  `compare_bare_metal_listing` and before it writes, refreshes or reopens, and the refusal
  path through `RefusedCandidates`; prune at the end of each cycle that is not a preview;
  and make the seller's resume reopen at stored terms in operator mode
  (`listing_controls.py`, `bare_metal_publication_candidate` in `publication_service.py`)
  (D3, D4, D6, D8). Verify with library-integration tests over the cycle tests' fixtures
  in `domains/bare_metal/storefront/tests/test_publication_approval.py`, one per
  operator-mode scenario of the delta for bare metal, as 2.4 lists them for VM, with "A
  declared dimension is corrected in operator mode", "A seller changes a declared rate in
  operator mode" and "A seller removes a declared rate in operator mode", and a seller's
  resume in `test_listing_controls.py`.
  - Done: the gate at the new-candidate, reconcile and refusal paths, `_publish_stored`,
    and prune at a non-preview cycle's end. The bare-metal chart is 0.7.0 and the
    umbrella chart 0.10.0 for the schema's two keys. A seller's resume already reopens from the
    stored row, so `listing_controls.py` is unchanged. Library integration over the cycle
    tests' world with real Alkahest and contact-exchange compositions
    (`test_publication_approval.py`): passed. Application integration through the typed
    client (`test_listing_controls.py`: a resume in operator mode reopens the stored
    terms, and the change then awaits approval): passed. Not covered by the cycle suite:
    an unread registry, which these compositions build no dispute-bearing option for,
    and a withdrawn rate treatment, both covered by the hook's unit tests; negotiating
    at the approved price while a change waits, shown only by the stored listing being
    unchanged; and a declaration that cannot be read for a published listing, held by
    the cycle before the gate is asked.
- [x] 4.5 Verification point: `make -C domains/bare_metal/storefront test` and the
  bare-metal domain package's tests pass, and `change-workflow run pre-commit` reports no
  failure.
  End-to-end: `e2e_bare_metal_deal` exercises bare-metal publication in the default
  `automatic` mode, which this section keeps; none runs operator mode, and none is owed
  (D14).

  - Done: `make -C domains/bare_metal/storefront test` (837 passed and 6 failed on its
    first run: three tests of the unregenerated schema, two that configured an origin the
    test's runtime did not, and the backing defect below; the affected files pass after
    the fixes and the tests added since, and the full suite runs in pre-commit),
    `make -C domains/bare_metal
    test` (229 passed), `make -C domains/vms/storefront test` (1194 unit passed, 1
    skipped; 825 integration passed), `make -C kit/capacity-publication test` (218
    passed), `make -C kit/settlement-runtime test` (338 passed) and
    `make -C kit/contact-exchange-storefront test` (134 passed).
    `change-workflow run pre-commit --base origin/feat/improve-seller-quickstarts` on
    the section's final tree passed the relock, `check-packaging`, every suite and the strict
    OpenSpec validation; its citation check fails only as this sandbox launches it, under
    `/bin/sh`, and passes as `make check-citations` with `CHANGE_WORKFLOW_PYTHON` naming
    the engine's interpreter.
    End-to-end scenarios: confirmed, `e2e_bare_metal_deal` runs publication in
    `automatic` mode, which this section keeps; none runs operator mode, and none is
    owed. No `Owed by validation:` lines.
  - Fixed beside the section, in sections 1 to 3's code:
    - In `operator` mode a listing whose source was re-created with the opposite backing
      was held open rather than closed, in both storefronts: the refusal path asked the
      gate, which knows nothing of the source's backing. `RefusedCandidates` now takes
      `source_backing` and leaves a backing change to the close automatic mode makes.
      Kit unit (`test_cycle.py`), bare-metal library integration and VM application
      integration (`test_publication_approval.py`): passed.
    - A stored contact-exchange option whose origin no longer has a seller contact was
      reported awaiting approval, not withdrawn. Each hook now rules it out, through
      `seller_contact_check` (`arkhai-kit-contact-exchange-storefront` 0.2.0). Kit unit,
      VM unit (`test_publication_approval_hook.py`, shown to fail with the check removed
      by hand) and bare-metal library integration: passed. Both hooks read the unread
      registry hold through `unread_authority_detail`.
    - Both storefronts allowed `arkhai-kit-settlement-runtime>=0.9.0` while importing
      0.10.0's modules; the bound is `>=0.10.0`.
  - Open, for the owner: in `operator` mode, a candidate that configuration leaves with no
    option while the gate finds no stored option ruled out (a seller removes every clause
    from its pool, say) keeps its listing open, held as `no_settlement_option`. That
    follows task 1.5 and the delta's "a seller removes an option the storefront still
    admits", but not a literal reading of "a candidate whose configuration admits no
    settlement option" closing without approval.
- Coverage correction: `e2e_bare_metal_deal` did not run: it needs a real whole host,
  so no lane selects it. The bare-metal publication scenario that ran at `dc6faac1` is
  `e2e_bare_metal_publication` (14 passed). Neither runs `operator` mode.

## 5. The bare-metal storefront's operator surface

Delivers the bare-metal operator's preview entries, routes, wake, status entries and
commands, as section 3 does for VM (D10, D11; "An operator previews and approves
publication"). Touches `domains/bare_metal/storefront`.

- [x] 5.1 Report awaiting entries in bare metal's cycle report (`publication.py`) as 3.1
  does for VM. Verify with library-integration tests in `test_publication_approval.py`.
  - Done: the cycle and the kit's gate already report both entry forms (section 4), so
    the report changed nothing. An entry's identity is its site, pool, Physical Resource
    and terms document. Library integration (`test_publication_approval.py`, repeated
    previews of a candidate and of a pending change change nothing): passed.
- [x] 5.2 Bind the kit's approve and list routes in
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/api.py`, as the
  pool-override routes are bound there, with a derivation hook running a preview of the
  cycle and a wake hook renewing `runtime.publication_wake`; system status reports the
  awaiting entries (D10, D11). Verify with application-integration tests through the
  kit's typed client in
  `domains/bare_metal/storefront/tests/integration/test_http_publication_approval.py`, the outcomes
  3.2 lists.
  - Done: the routes in `api.py`; the derivation hook is `derive_publication_approvals`
    (`publication_composition.py`), which composes the loop's own cycle and calls its
    `derive_approvals`, a preview that collects each derived key and reaches no
    registry. Status already reports `awaiting_approval`. Application integration
    through the kit's typed client (`test_http_publication_approval.py`, every outcome
    of D10's table, an unread registry, a failed site, a listing whose site is not held
    and one whose machine cannot be read among them): passed. Corrected from the plan:
    the file sits under `tests/integration/`, as the test layout rule requires. The routes
    are classified in `test_route_declarations.py` (unit) and
    `test_administrator_reach.py` (application integration).
- [x] 5.3 Add `bare-metal-storefront publish approve <derivation-key> --terms <digest>`
  and `bare-metal-storefront publish approvals` (`cli.py`, `publication_cli.py`), signed
  with the operator's administrator credential, and print the preview's awaiting entries
  (D10). Verify with `domains/bare_metal/storefront/tests/test_publication_cli.py`.
  - Done: `publish` is a command group whose bare form keeps its options. The preview's
    awaiting entries are part of the JSON report the command already prints. Application
    integration (`test_publication_cli.py`, the served storefront; and
    `test_operator_cli.py`, both commands under an operator's
    `[Administrator.credential]`): passed.
- [x] 5.4 Verification point: `make -C domains/bare_metal/storefront test` passes, and
  `change-workflow run pre-commit` reports no failure.
  End-to-end: none runs operator mode or the approve command, and none is owed (D14).
  - Done: `change-workflow run pre-commit --base origin/feat/improve-seller-quickstarts`
    passed the relock, `check-packaging`, every suite (`make test`, the bare-metal
    storefront's among them) and the strict OpenSpec validation. Its citation check
    fails only as this sandbox launches it, under `/bin/sh`, and `make check-citations`
    and all eight checks of `make check-repository` pass with
    `CHANGE_WORKFLOW_PYTHON` naming the engine's interpreter.
    End-to-end scenarios: confirmed, none runs operator mode, and none is owed;
    `e2e_bare_metal_deal` runs publication in `automatic` mode, whose behaviour the
    section keeps. No `Owed by validation:` lines.

Section 5 notes:

- Fixed beside the section, in sections 1 to 4's code:
  - Both approve routes recorded the signing principal as `approved_by`; they record the
    administrator subject holding it (VM: the durable subject; bare metal: the
    configured one).
  - The rule for which keys a preview holds, which sites failed, and which listings a
    pool or member hold covers is the kit's (`approval_derivation.py`, `ApprovalKeys`),
    used by both storefronts, as is the printed form of a refused approval
    (`approval_refusal_lines`): the client's error text truncates the current digest.
    Kit unit (`test_approval_derivation.py`): passed.
  - The VM publish command's tests replaced imported names; `cli_publish` defines
    `_admin_client` and `_resolve_url`, and the tests replace those.
  - `dispute_authorities_unread` is shown through each storefront's approve and list
    routes (application integration), for a new candidate.
- Left for section 6 and the independent review:
  - A seller removing every clause while the mechanisms still admit the stored options
    leaves the listing open at its approved terms (task 1.5, D4).
  - A key a listing holds, whose site derives but yields no candidate for it (source
    withdrawn, or capacity taken), answers `candidate_unknown`; D10's table gives that
    code to a key no listing holds.
  - No test negotiates or accepts at the approved price while a change waits.
  - No bare-metal cycle test makes a published listing's machine declaration unreadable
    in `operator` mode (the routes' tests do), or drives an unread registry against a
    pending change or a withdrawn rate treatment; a new candidate under an unread
    registry is driven through the routes.

- Coverage correction: as under section 4, `e2e_bare_metal_deal` did not run.

## 6. Acceptance across both storefronts

Proves the change's acceptance journeys end to end within each storefront, through the
operator's commands and the buyer's client, against the in-process registry and site
doubles (D1, D3, D9, D14; the proposal's Acceptance; "A storefront requiring approval
restarts before approval", "A publication response is lost", "A storefront upgrades with
published listings", "An approval is repeated", "Another pool's approved listing is
unaffected"). Touches only tests.

- [x] 6.1 Add the VM journeys to
  `domains/vms/storefront/tests/integration/test_publication_approval_journeys.py` and the
  bare-metal journeys to
  `domains/bare_metal/storefront/tests/integration/test_publication_approval_journeys.py`, each in
  operator mode through the real application, its database and the `publish` commands,
  reading back with the buyer's client: new inventory previewed, the storefront restarted
  before approval, nothing at any registry; the exact preview approved, one listing
  published, the storefront restarted, the same listing read back; terms changed after
  the preview refusing the stale approval; a second, already approved pool staying
  current while the first awaits approval; a withdrawal and an existing deal's servicing
  continuing while an approval is pending (the restart-recovery and servicing fixtures,
  `domains/bare_metal/storefront/tests/test_restart_recovery.py` and the VM world's deal
  fixtures); the approval repeated before and after publication, and a registry's
  response lost, publishing no duplicate; an interruption between the epoch's raise and
  the narrowed write re-adding no option (26 F1); and the same inventory in automatic
  mode publishing without any command.
  - Done: both files, application integration through the real `publish` commands.
    Corrected from the plan: the bare-metal file sits under `tests/integration/`, as
    the test layout rule requires, and its deal journey takes its servicing fixtures
    from the recurring payments world rather than `test_restart_recovery.py`'s seeded
    Alkahest deal, so the deal is accepted from a listing the gate published. The deal
    journey shows servicing by a buyer's stop at the payment authority, which only a
    servicing pass records. Also covered in both, from the section 4 and 5 handoffs:
    accepting at the approved price while a higher one waits, a withdrawn rate
    treatment, an unreadable declaration or member, and an unread registry, each
    beside a pending change.
  - VM's journeys run in `tests.publication_app`, which mounts the storefront's
    routers and admission without the application's lifespan, so a VM restart runs no
    startup refusal or database compatibility check. Bare metal's run the served
    application with its lifespan. In the deal journeys the site that places the
    deal's capacity is a different double from the projected one, so a delivered deal
    does not make its listing read as unavailable.
- [x] 6.2 Add the upgrade journey to both files: a database at the chain's floor (each
  storefront's `tests/floor_database.py`), brought to the head of the chain this change
  starts from and holding listings published there, its listings' IDs and signed terms
  captured, migrated, and started in operator mode; every
  listing stays published with its captured ID and terms and none awaits approval; an
  approval recorded under a terms document of an earlier version matches nothing and its
  candidate awaits approval at the current digest ("An approval predates a
  terms-document version").
  - Done: in both files, passing. The listings published before the migration are
    published by the current code over the chain cut before the approval migration:
    VM through the publication harness, bare metal through the cycle the loop composes
    from the runtime, since its application refuses a database behind its chain. The
    harnesses take the migration step as a parameter (`migrate_database`). A published
    release's own code is not run.
- [x] 6.3 Verification point: both storefronts' suites pass with the journeys
  (application integration), and `change-workflow run pre-commit` reports no failure.
  End-to-end: no end-to-end scenario runs operator mode; the acceptance is proven here,
  at application integration with the in-process doubles, as D14 settles, and the
  automatic-mode scenarios named in sections 2 and 4 cover the default.
  - Done: `make -C domains/vms/storefront test` (1194 unit passed, 1 skipped; 838
    integration passed) and `make -C domains/bare_metal/storefront test` (882 passed),
    before the last edits to the journey files, which pre-commit's run of every suite
    covers. VM's journeys then: 11 passed and the one expected failure below; bare
    metal's: 11 passed.
    `change-workflow run pre-commit --base origin/feat/improve-seller-quickstarts`
    passed the relock, `check-packaging`, every suite and the strict OpenSpec
    validation. It exited 1 on the citation check alone, which fails as launched under
    `/bin/sh`; all eight checks of `make check-repository` pass with
    `CHANGE_WORKFLOW_PYTHON` naming the engine's interpreter.
    End-to-end scenarios: confirmed, none runs operator mode, and none is owed. No
    `Owed by validation:` lines.

Section 6 notes:

- Open, for review: a defect in section 3's and 5's routes, found by VM's
  unread-registry journey and left unfixed, since this section changes only tests. A
  storefront relying on registry recommendations, whose only clause is a payment
  clause, restarts while no registry can be read: a fresh derivation then has no option
  at all. The cycle and system status hold the listing as
  `dispute_authorities_unread`, and the approval is refused as retryable with nothing
  recorded, but the list and approve routes name the hold `no_settlement_option`,
  where D10 and the delta name the gate's hold. The kit's `ApprovalKeys` keeps the reason the
  storefront noted for a key with no terms over the gate's hold on its listing. A
  strict expected failure in VM's journeys pins it. Bare metal shares the kit and was
  not driven through this case.

Corrections carried to the replan (implementation triage of `dc6faac1`; none is made):

- Capacity reopen (both VM stores' paths: capacity event, capacity-released route,
  failed deal's release): in `operator` mode each skips a key marked `closed` through one
  helper, the mark check and the reopen leaving no gap under a concurrent withdrawal;
  only the gated cycle reopens it. Regressions per path, with positive controls.
- Paused VM listings: one a registry accepted a publication of, evidenced by its stored
  payload and never by `unpublished` rows, is reopened and republished as released; a
  never-published one is reopened locally, its records cleared, and published only on
  resume; an uncertain first publication stays held and out of convergence. Pause still
  refuses negotiations; no seller-closed listing reopens; a reopen is reported only
  when one happened; the delta defines "no registry holds". Every case in both modes.
- VM readiness per listing, by publication's calculation: derived clauses for a
  candidate, stored clauses or the exact stored escrow chains for a listing; an unknown
  or contradictory selection never assumes readiness nor lets an unrelated chain's fault
  withdraw an option; servicing status unchanged. Unused- and used-chain regressions.
- Bare-metal refresh writes the approved resource shape, keeping the backing disclosure
  and identity refusal; in `automatic` mode too, only to meet the permanent requirement
  that a field a listing did not publish is never added (outside this change's scope).
  Assert the stored row and both registries in both modes.
- Previewed epoch and `operator`-mode payload convergence, as design.md settles them.
  Tests: epoch raised during derivation, two writers, a stale request replayed across
  epochs, missing epoch; stop after the narrowed write and after registry acceptance
  before the record; an older send in flight; a lost first response, paused and not; one
  of two registries behind; no accepted payload; old payloads and the signed-request
  policy; matching, closed, held and `automatic` listings send nothing new.
- Every clause removed: close as design.md settles it.
- Approval routes: a gate hold (`dispute_authorities_unread`,
  `settlement_mechanism_unknown`) replaces the noted payload reason, in the kit; the
  strict expected failure becomes a passing test of both routes, with the bare-metal
  case and a real no-option control.
- A held key with no current candidate: retryable `candidate_unavailable`,
  `no_candidate_derived`, nothing recorded; unknown keys and failed sites stay distinct;
  D10 and the delta say so; both domains. It authorizes no automatic approval or retry.
- Both storefronts' publish, restart, lost-response and upgrade journeys use a
  disposable in-process registry (test-only dependency, relocked), read through the
  buyer client: listing ID, count and every published signed term,
  `available_until_utc` included, `rate_structure` on the storefront; with the
  post-acceptance lost response and convergence recovery.
- One combined journey per storefront over one site double: accept, withdraw the
  selected option, refuse a new selection of it independently of availability while the
  other option works, deliver, service and end the accepted deal on its terms; the
  withdrawn option is not re-admitted.
- A VM startup test through real startup: refused naming the missing approval migration,
  database unchanged, the real migration command, then a start in `operator` mode with
  the listing and approved terms retained; the direct check test stays.
- The typed client declares an optional `publication_approval`, absent implying no
  approval, asserted on VM and bare metal in both modes; one version step, pins and
  locks, a collision check against the latest landing base; nothing published.

## 7. The charts' seller examples and the operator handbook

Configures operator mode for new self-service storefronts in the charts' seller
production examples and documents the commands for operators (D1, D10). Touches
`helm/charts` and `docs/operator-handbook.md`.

- [ ] 7.1 Set `publication_approval = "operator"` in the `capacity` section of
  `helm/charts/storefront/examples/production-values.yaml` and
  `helm/charts/bare-metal-storefront/examples/production-values.yaml`, with a comment
  saying a hosted storefront publishing for sellers who hold no credential leaves it
  `automatic` (D1). Verify with assertions in
  `helm/charts/storefront/tests/test_render.py` and
  `helm/charts/bare-metal-storefront/tests/test_render.py` that each example renders the
  key into the storefront's configuration and passes the values schema, and with
  `make -C helm test-render`.
- [ ] 7.2 Document previewing and approving publication in `docs/operator-handbook.md`,
  "Administering a storefront from an operator's machine": the mode and its default, the
  preview's awaiting entries, `publish approve` and `publish approvals` for both
  storefronts, each refusal code and what to do about it, that an approval waits for a
  stepped cycle or a resume while the loops are held, that a held candidate cannot be
  approved until its mechanism or registry answers, and that the lifecycle pause is no
  longer how a new listing is kept private (D10). Verify that every command and flag it
  names matches `--help` of the commands as implemented, and with
  `make check-doc-citations CHANGE=retain-compute-publication-approval`.
- [ ] 7.3 Verification point: the chart render tests pass (`make -C helm test-render`),
  and `change-workflow run pre-commit` reports no failure.
  End-to-end: the `helm` evidence kind renders and deploys the default charts, which keep
  `automatic`; no scenario renders the production examples' operator mode, and none is
  owed.

## 8. The seller quickstarts

Replaces both quickstarts' pause-based recipe with preview and approve, after #427 lands
(D5). Touches `docs/seller-quickstart.md` and `docs/bare-metal-seller-quickstart.md`.

- [ ] 8.1 Before editing, fetch the landing branch and check whether #427 has landed on
  it. If it has, merge the landing branch into this branch. If it has not, stop and ask
  the owner whether to wait for it or to edit the guides as they stand on this branch
  (D5; 09 F5).
- [ ] 8.2 In both quickstarts, set `publication_approval = "operator"` in the storefront
  configuration they write, and replace the recipe that keeps a first or changed listing
  private through the lifecycle pause — pausing every loop, stepping the site-projection
  loop, the dry run, resuming, and pausing again after a restart — with the preview's
  awaiting entries and `publish approve`, including the restart and recovery section,
  which no longer needs the pause; the lifecycle pause stays described only where it
  holds the loops for another reason (D5, D7). Verify that every command and flag the
  guides name matches `--help` of the commands as implemented, and with
  `make check-doc-citations CHANGE=retain-compute-publication-approval`, which resolves
  their relative links and anchors.
- [ ] 8.3 Verification point: `change-workflow run pre-commit` reports no failure.
  End-to-end: none; the guides are documentation.

## 9. Closeout

- [ ] 9.1 Comment hygiene: run `change-workflow check change-names
  retain-compute-publication-approval`, `change-workflow check task-references
  retain-compute-publication-approval` and `make check-comment-hygiene`; any finding, or
  a comment the change added that describes history rather than the current system,
  returns the change to implementation.
- [ ] 9.2 Import placement: confirm the imports the change added in `kit/capacity-publication`,
  `kit/settlement-runtime`, `domains/vms` and `domains/bare_metal` sit at module level; one
  that should move returns the change to implementation.
- [ ] 9.3 Documentation compliance: re-check D1–D14 against `openspec/README.md`,
  "Documentation placement", and `AGENTS.md`, "Documentation placement", and confirm the
  operator handbook, the quickstarts and every document promotion writes describe the
  current state with no wording relative to the change.
- [ ] 9.4 Narrative compression: shorten completed-task notes in this file to final
  behaviour, material validation evidence, deferred work and destinations, moving any
  rationale not yet in `design.md` there first.
- [ ] 9.5 Roadmap currency: no goal or gap row in `docs/development/ROADMAP.md` names
  this change or the approval of compute publication; record that disposition in the
  design-promotion record.
- [ ] 9.6 Campaign index currency: update this change's row in
  `openspec/changes/README.md` ("Changes with no campaign") to its closeout status and
  notes, run `make check-change-index`, and record the update in the design-promotion
  record. Narrow the unowned gap row on what a listing pause means for publication to
  what stays open, whether pausing should withdraw a published listing, since how a
  published paused listing follows its source is settled (81 F6).
- [ ] 9.7 Packaging: run `make check-packaging`, then
  `make check-architecture-change CHANGE=retain-compute-publication-approval`, resolving
  every failure; the change touches no `.agents/`, `.claude/` or `.codex/` path, so
  `make check-agent-skills` is not owed.
- [ ] 9.8 End-to-end pipeline: record the pipeline run the latest passing validation
  gathered, its result, and the scenarios that exercise the change's default-mode
  publication (`e2e_listing_shapes`, `e2e_compute_dynamic_listings`, `multi_registry`,
  `storefront`, `e2e_bare_metal_deal`), noting that operator mode is proven at
  application integration (sections 2–6). Record every named scenario with its real
  result, or as not run and why — `storefront` and `e2e_bare_metal_deal` included, and
  `e2e_bare_metal_publication` as the bare-metal publication scenario that runs — with
  no end-to-end coverage of `operator` mode. No evidence kind required the two unrun
  ones; a scenario a gate does require and that has not run is recorded as owed.
- [ ] 9.9 Promotion: write, and record in a design-promotion record in `design.md`:
  - `openspec/specs/storefront-publication/configuration.md`, a new section
    "Publication approval": both keys, their defaults and refusals, why `automatic` stays
    the default, and the pre-shape successors an operator-mode switch leaves waiting
    (D1, D2, D3);
  - `openspec/specs/storefront-publication/architecture.md`: a new section "Publication
    approval" (D3, D12: the approval record, epochs, the stored listing as its baseline,
    the name); "Autonomous publication" (D1's hosted topology, D7's paused-listing
    refresh, D11's awaiting entries); "Listing identity" (D2's shared definition of a
    term of sale); "Holding or closing a listing the storefront cannot fully derive" (D4);
    "Durable seller close" (D8);
  - `openspec/specs/market-composition/architecture.md`, "Storefront composition kit"
    (D6);
  - `docs/guidance/engineering/configuration.md`, a new section stating that a new key
    defaults to the behaviour the last release shipped (D1's principle);
  - the operator handbook (section 7) and the quickstarts (section 8) as written;
  - `openspec/specs/storefront-publication/spec.md` and
    `openspec/specs/market-composition/spec.md` by the archive's merge of the deltas
    (D1–D4, D6–D8, D10, D11). Neither capability has an `index.md`, and no capability or
    companion is added, so `openspec/specs/README.md` is unchanged; run
    `make check-spec-index CHANGE=retain-compute-publication-approval`.
- [ ] 9.10 Guidance placement: read the section added to
  `docs/guidance/engineering/configuration.md` against the layer test — a rule holding
  without the workflow, with a neutral example — and run `make check-guidance`.
- [ ] 9.11 Documentation citations: run
  `make check-doc-citations CHANGE=retain-compute-publication-approval` and resolve every
  match, then `change-workflow openspec validate retain-compute-publication-approval
  --strict`.
- [ ] 9.12 Archival: run `change-workflow openspec archive
  retain-compute-publication-approval -y`, merging both deltas; correct any link it
  reports; then read `openspec/specs/storefront-publication/spec.md` and
  `openspec/specs/market-composition/spec.md` against the shipped code and fix there any
  text that says less than, or other than, it.
