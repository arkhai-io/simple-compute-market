# Tasks

The decisions (`D<n>`) are `design.md`'s; the requirements are the change's deltas,
`specs/storefront-publication/spec.md`, `specs/market-composition/spec.md` and
`specs/negotiation-protocol/spec.md`. Every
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
  - Superseded (6c.1, D3): an approval names the epoch its operator previewed, compared
    as it is inserted; the store no longer reads the epoch for the caller.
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
  - Superseded (6c.1, 6e.1, 6e.2, D3, D4): the entries carry the epoch; a proven removal
    of every settlement choice closes; a cycle completes an interrupted close; and every
    reopen clears the `closed` mark with its write, not after a registry takes it.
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
  - Superseded (6e.1, D4): a refused candidate whose seller is proven to have removed
    every settlement choice closes its listing instead of holding it.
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
  - Superseded (6c.2, 6c.3, D10): the request states the epoch; the gate's hold is the
    reason named; and a held key with no candidate answers `no_candidate_derived`.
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
  - Superseded (6f.3, D4): readiness is judged per listing, not over every configured
    chain.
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
  - Superseded in follow-on corrections; the notes above record what was built, and where
    they differ from this list, this list holds:
    - a listing held locally does not keep its `closed` mark: every reopen clears it with
      its write, a local reopen included (6e.2, 6f.2; D3, 90 F3);
    - "held locally" is not "no `publications` row `published`" but "no registry recorded
      as having accepted it", by a kept payload, a `published` record or a retained legacy
      acceptance (6d.4, 6f.2; D7);
    - `gate.reopened` awaited only once a reopen acted is replaced by a mark cleared with
      the reopen's write, a failed send being convergence's to repair (6e.2; D9);
    - an open listing whose comparison is `unchanged` is not finished with: its key's mark
      closes it, and a registry behind its stored terms is resent them (6d.3, 6e.2);
    - a listing whose seller removed every choice closes, where the refusal path held it
      (6e.1, 6f.4; D4);
    - an approval recorded at a digest alone, as these tests did, names an epoch (6c); and
    - the two cases left to unit tests or not driven here, per-mechanism narrowing and an
      unread registry, are driven through the cycle (6f.3, 6f.4).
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
  - Superseded (6f.2, D7): `_held_locally`'s rule withheld a listing that was published,
    paused and then closed; evidence of an acceptance replaces it.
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
  - Superseded (6g.3, D15): in `operator` mode a resume or reopen first applies a close
    or withdrawal that is due, then publishes what remains.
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
  Superseded (6c.4, D10): the command requires `--epoch`, and the preview prints it.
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
  - Superseded (6h.1, D4, D6): the hook also answers whether every settlement choice was
    removed.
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
  - Superseded (6h.2, 6i.2, D6, D15): a refresh writes the approved shape, not the whole
    fresh resource, and a seller's resume first applies what is due.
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
  - Superseded (6c.4, D10): the command requires `--epoch`, and the preview prints it.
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
  - Superseded (6j.2, D14): the journeys read a real registry's application in process.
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
  Superseded (6c.3): both routes name the gate's hold, and no expected failure remains.

Corrections carried to the replan (implementation triage of `dc6faac1`), each carried to
a section below:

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

Where each correction above went: the capacity reopen, 6f; paused VM listings, 6d and
6f; readiness per listing, 6f; the bare-metal refresh, 6h; the previewed epoch, 6c, and
payload convergence, 6d; every clause removed, 6b, 6e, 6f and 6h; the routes' hold and
the held key with no candidate, 6c; the real registry and the combined journey, 6j; the
VM startup test, 6g; the typed mode, 6a. What the design reviews 81 and 90 added is in
6a, 6b, 6d, 6e, 6g and 6i.

The corrections, sections 6a–6j:

- They correct sections 1 to 6 as the reviewed design now decides. Where a note above
  describes behaviour one of them changes, a "Superseded" line under its task names the
  section that holds; the note stays as the record of what was built.
- Every section keeps every suite green at its own commit. A section that changes a
  signature its callers use therefore moves those callers in the same commit, and says
  which.
- A new test of a defect is shown to fail with the correction undone by hand, and the
  note says so: `change-workflow run test-before` cannot build this change's base here.
- Work is bounded for a shared machine: one project's suite at a time, through its own
  `make -C <project> test`, narrowed by file while a task is worked; no container, port
  or live service, every registry and site in process; and `change-workflow run
  pre-commit`, which runs every suite, once per section on its final tree, waited on with
  `change-workflow wait`.
- No section merges the landing branch. Versions are bumped once per package against the
  landing base; those that collide with what the landing branch has since published are
  settled when it is merged (8.1).

## 6a. The core seams a send, its comparison and the reported mode share

Delivers one public builder of the document a registry is sent, and the reported mode as
a typed client field (D9 "One builder", D11; 81 F4, 59 F13; "Registries converge on each
listing's local status", "The document a send carries and the one convergence compares
MUST come from one core storefront builder"). Touches `core/storefront` and
`core/storefront-client`, with the pins on them. Nothing calls the builder but the
publish function until 6d.

- [x] 6a.1 In `core/storefront/src/core_storefront/registry_publication.py`, extract from
  `publish_listing_to_registries` a public builder that takes the listing and the
  injected request factory and returns the request in the serialized form
  `multi_registry_client.py` records as the accepted payload, sending nothing; the publish
  function sends what it builds, its storefront-URL checks and its results unchanged (D9;
  81 F4). Bump `arkhai-core-storefront` to 0.23.0 and move
  `kit/capacity-publication/pyproject.toml`'s exact pin. Verify with unit tests in
  `core/storefront/tests/unit/test_registry_publication.py`: a published listing's
  recorded payload equals the built one as JSON values, with `publication_terms` and with
  JSON columns held as text; a changed rate, option, demand or bound builds another
  document; the built and the recorded documents carry no signature, request identity or
  time; and building opens no client.
  - Done: `listing_publication_payload` in `registry_publication.py`. It and the publish
    function build the request through one helper: the publish sends the request object,
    and the public builder returns it in the recorded form, so no production code calls
    the public builder yet. `serialized_payload`, the recorded dict form, moved there
    from `multi_registry_client.py`, which imports it. `arkhai-core-storefront` 0.23.0
    and the publication kit's pin. Unit (`test_registry_publication.py`, over the real
    cross-registry client with a registry double behind it): the recorded payload equals
    the built one, with JSON columns as values and as text, and holds only the listing's
    terms; a changed rate, option, demand or bound builds another document. Building
    opens no client because the builder takes no client factory; no test asserts it.
    Passed.
- [x] 6a.2 Declare `publication_approval` as an optional field of the typed system status
  in `core/storefront-client/src/storefront_client/` (the async and the sync client read
  one model), absent for a storefront that reports none and never defaulted to a mode
  (D11; 59 F13). Bump `arkhai-core-storefront-client` to 0.33.0, move
  `provisioning/compute/service/pyproject.toml`'s exact pin with that service's patch
  version, and raise both compute storefronts' lower bounds. Verify with unit tests in
  `core/storefront-client/tests/test_system_status.py` (absent, each mode), and, through
  the typed client over each application, in
  `domains/vms/storefront/tests/integration/test_lifecycle_status.py` and
  `domains/bare_metal/storefront/tests/test_http_system.py`, which read the field in both
  modes in place of the response's extra members.
  - Done: `HealthResponse.publication_approval`, `None` where the storefront reports
    none. `arkhai-core-storefront-client` 0.33.0, the provisioning service 0.31.1 with
    its pin, and both compute storefronts' lower bounds. Unit
    (`test_system_status.py`, the sync client: absent and each mode): passed. Application
    integration through the typed client (`test_lifecycle_status.py` on VM,
    `test_http_system.py` on bare metal, both modes): passed.
- [x] 6a.3 Verification point: `make -C core/storefront test`, `make -C
  core/storefront-client test` (unit), both compute storefronts' status tests
  (application integration), and `change-workflow run pre-commit` report no failure.
  End-to-end: every publishing scenario sends through the extracted builder in
  `automatic` mode — `e2e_listing_shapes`, `e2e_compute_dynamic_listings`,
  `multi_registry`, `e2e_bare_metal_publication` and the API-credit lane's deal; none is
  added or owed.
  - Done: `make -C core/storefront test` (313 passed) and `make -C core/storefront-client
    test` (148 passed), the two storefronts' status files, and `change-workflow run
    pre-commit` on this commit's tree, which runs the relock, `check-packaging` and every
    suite. Its citation check fails only as launched under `/bin/sh`; the eight checks
    of `make check-repository` pass with `CHANGE_WORKFLOW_PYTHON` naming the engine's
    interpreter. End-to-end scenarios: confirmed by reading the code, not by running
    them: each named above publishes through `publish_listing_to_registries`, which now
    builds through the extracted helper, in `automatic` mode; none is added or owed. No `Owed by
    validation:` lines.

## 6b. The foundation seams a removal and an acceptance are judged through

Delivers what the gate and the acceptance check ask of lower kits: whether a listing's
settlement choices are stated, absent or unreadable; one public escrow match; and the
negotiation runtime's optional acceptance guard (D4 "Removing every settlement choice
closes the listing", D15; 59 F9, 90 F2; "Acceptance is guarded at the negotiation
runtime's chokepoint"). Touches `kit/resource-pools-contracts`, `kit/policy` and
`kit/negotiation-runtime`, with the pins on them. Released behaviour is unchanged until a
storefront supplies a guard or reads the answer.

- [x] 6b.1 In
  `kit/resource-pools-contracts/src/market_resource_pools_contracts/listing_terms.py`,
  have the one five-tier resolver also answer, for one candidate's model or none, whether
  its clauses and accepted escrows together are *stated*, *absent* (the highest tier
  stating a list states an empty one, or no tier states any) or resting on an
  *unreadable* tier: a settlement field that is not a list, or a `pricing`,
  `pricing.<family>` or `pricing.<family>.<model>` that is not a mapping where it could
  hold this candidate's terms, with no choice left below it. What the resolver returns as
  terms today is unchanged (D4). Bump to 0.8.0. Verify with unit tests in
  `kit/resource-pools-contracts/tests/unit/test_listing_terms.py`, one per tier and shape:
  empty and deleted lists at each tier; each wrong-shaped container over an empty and
  over a stating lower tier; a model path for a candidate that names no model, which is
  no source of it; accepted escrows stated beside empty clauses; and every existing
  resolution case unchanged.
  - Done: `settlement_choices` in `listing_terms.py`, answering `SettlementChoices`.
    It and `resolve_listing_terms`, whose answers for a tag mapping are unchanged, read one list of the
    five tiers.
    `arkhai-kit-resource-pools-contracts` 0.8.0. A settlement field stated as null is
    unreadable to it, as any non-list is. No storefront calls it, so no lower bound on
    the package moved: the section that first calls it raises its consumer's. Unit
    (`test_listing_terms.py`, `TestSettlementChoices`): passed.
- [x] 6b.2 In `kit/policy/src/market_policy/scalar_policies.py`, make the comparison
  `escrow_shape_guard` performs — chain and contract, the entry's literal fields, an
  authorized release condition on that chain — one public function returning the matched
  entry or the guard's own reason, which the guard calls, so a round and an acceptance
  cannot judge a proposal differently; beside it, `selected_settlement_artifact` stays the
  match of a selection by option ID and mechanism (D15 "What a proposal matches"; 90 F2).
  The rate is no part of the match. Bump `arkhai-kit-policy` to 0.8.0. Verify with unit
  tests in `kit/policy/tests/unit/test_escrow_shape_guard.py`: each guard reason is the
  function's; an entry whose rate alone changed matches; a changed token and a changed
  release condition do not; and the guard's existing cases pass unedited.
  - Done: `match_escrow_shape` and `EscrowShapeMatch` in `scalar_policies.py`, which the
    guard calls; a listing advertising a release condition refuses a proposal selecting
    none, as the guard did. Outside the plan: an accepted entry whose literal fields are
    no mapping skipped the release-condition check; it is now held to it. `arkhai-kit-policy` 0.8.0. No storefront calls the match
    yet, so no lower bound on the package moved. Unit
    (`test_escrow_shape_guard.py`, existing cases unedited): passed.
- [x] 6b.3 In `kit/negotiation-runtime/src/market_negotiation_runtime/runtime.py`, add to
  `NegotiationDomainHooks` an optional acceptance guard, a context the runtime enters
  around every acceptance it records — an accepted opening, an accepted counter, a
  buyer's accept and `accept_administratively` — after the existing checks and before the
  acceptance's first durable write, the accepted message included, and leaves once
  `commit_agreed_terms` returns; `place_hold` and `persist_artifacts` run after it is left.
  A refusal is raised as the runtime's final `OfferUnfulfillableError` with the guard's
  reason, records no accepted message, no agreed terms and no terminal success, and
  replaces no earlier refusal. With no guard the path is as released. A counter or opening
  whose buyer message was already recorded can afterwards only be exited (D15). Bump
  `arkhai-kit-negotiation-runtime` to 0.7.0, its exact pin on `arkhai-kit-policy` and the
  three storefronts' exact pins on it moving with it. Verify with unit tests in
  `kit/negotiation-runtime/tests/unit/test_acceptance_guard.py`, over the runtime's
  in-memory repository: each of the four paths refused, recording nothing of the
  acceptance; the guard entered before the accepted message and left before the hold, by
  recorded order; the listing-source refusal kept when both would refuse; a refused thread
  exited; and each path with no guard, and a preview, never entering one.
  - Done: `NegotiationDomainHooks.guard_acceptance` (`AcceptanceGuardHook`):
    `(repository, acceptance)` returning an async context that yields the refusal
    reason or `None`, which the runtime raises as `OfferUnfulfillableError`, so a guard
    raises nothing itself. It is given the `Acceptance`, whose pinned proposal is the
    buyer's; a guard reads the stored listing itself. `arkhai-kit-negotiation-runtime`
    0.7.0, its `arkhai-kit-policy` pin and the three storefronts' pins on it. No
    storefront supplies a guard. Unit (`test_acceptance_guard.py`, the in-memory
    repository): passed. A refused buyer accept or force-accept records nothing, so
    that thread still ends with the seller's counter and stays open; a refused opening
    or counter ends with the buyer's message and can only be exited.
- [x] 6b.4 Verification point: `make -C kit/resource-pools-contracts test`, `make -C
  kit/policy test` and `make -C kit/negotiation-runtime test` (unit) pass, and
  `change-workflow run pre-commit`, whose suites include all three storefronts over the
  changed runtime, reports no failure.
  End-to-end: every lane deal negotiates through the runtime with no guard; none is added
  or owed.
  - Done: `make -C kit/resource-pools-contracts test` (712 passed), `make -C kit/policy
    test` (109 passed) and `make -C kit/negotiation-runtime test` (84 passed), and
    `change-workflow run pre-commit` (the relock, `check-packaging`, every suite and the
    eight checks of `make check-repository`), on this commit's tree but for this note. A
    first attempt failed `make test` in an environment without Cargo on its path.
    End-to-end: by reading the code, not by running a lane, every lane deal negotiates
    through the runtime with no guard; none is added or owed. No `Owed by validation:`
    lines.

## 6c. An approval names the epoch its operator previewed

Delivers the previewed withdrawal epoch bound from every report of a candidate to the
recorded approval, and the routes' corrected reasons (D3 "An approval names the previewed
epoch", D10, D11; 59 F4, F7, F8; "A publication approval binds a candidate's identity and
terms of sale", "Publication approvals are durable and idempotent", "An operator previews
and approves publication"). Touches `kit/capacity-publication` and, because the epoch is
required with no default, both compute storefronts' commands and the tests that approve.
It supersedes tasks 1.3's and 1.6's epoch-free approval and 3.3's and 5.3's command form.

- [x] 6c.1 In `kit/capacity-publication/src/market_capacity_publication/approvals.py`,
  have the store's `record_approval` take the previewed epoch as a required argument,
  compare it with the key's current epoch and insert, in one `BEGIN IMMEDIATE`
  transaction, answering a mismatch distinctly with nothing written; and have the gate's
  `awaiting_approval` entries carry `epoch`, read before the terms beside it are derived,
  or as the reporting cycle's own withdrawal raised it, and its `hold` entries carry none
  (D3, D10). Verify with library-integration tests in
  `kit/capacity-publication/tests/integration/test_approval_store.py`: a withdrawal and an
  approval on independent connections, each order, synchronized at the write boundary with
  bounded waits; a mismatch leaving every table unchanged; the same digest approved in a
  later epoch as a new row; and with unit tests in
  `kit/capacity-publication/tests/unit/test_publication_gate.py` for the entries' epoch,
  a withdrawal in the same cycle included.
  - Done: `record_approval(..., epoch=)` answers `None` on a mismatch, writing nothing.
    The gate reads every key's epoch in `read_epochs`, which each compute storefront
    calls before it derives, takes the raised epoch after its own withdrawal, and
    raises if asked to report a change having read none. A raise that leaves the epoch
    more than one past the one read leaves the read one reported, since another
    withdrawal is in it. Library integration
    (`test_approval_store.py`: both orders of a withdrawal and an approval held at the
    write boundary) and unit (`test_publication_gate.py`): passed. With the store's
    comparison undone by hand, three kit tests failed.
- [x] 6c.2 Carry the epoch through `approval_contract.py`, `approval_routes.py`,
  `approval_client.py` and `approval_derivation.py`: `epoch` required in the signed body, a
  non-negative whole number and nothing coerced to one, HTTP 422 before anything is
  derived; the route reading each key's epoch before it derives the terms; a current digest
  in any other epoch refused as the retryable `candidate_unavailable`, reason
  `withdrawn_during_approval`, the current epoch not named; the list's awaiting entries
  carrying it; and a required argument of the async and sync clients (D10; 59 F4). Verify
  with unit tests in `kit/capacity-publication/tests/unit/test_approval_routes.py`: an
  absent, negative, fractional, boolean, string and null epoch each refused with the
  derivation never run (commented as rejection paths); a withdrawal during the
  derivation; an exact retry answered its recorded outcome across epochs; and the refusal
  naming no epoch.
  - Done. The approve route leaves the comparison to the store's transaction and reads
    no epoch of its own first, since a second read would judge nothing the store does
    not; the list reads the epochs before it derives and states them. An exact retry
    across epochs is answered by the admission core, so it is proven through the VM
    routes (application integration) rather than the kit's unit tests. Unit
    (`test_approval_routes.py`): passed. With the store's comparison undone by hand, the
    delayed-approval tests of both storefronts' routes failed.
- [x] 6c.3 In the kit's `ApprovalKeys` and route service, name the gate's hold
  (`settlement_mechanism_unknown`, `dispute_authorities_unread`) over the reason a key's
  payload could not be built, and answer a key a listing holds, whose site derives but
  yields no candidate, as the retryable `candidate_unavailable`, reason
  `no_candidate_derived`, recording nothing; an unknown key and a failed site answer as
  before (D10; 59 F7, F8). Verify with unit tests in
  `kit/capacity-publication/tests/unit/test_approval_derivation.py` and
  `test_approval_routes.py`. In the same commit resolve the round's one expected failure:
  the strict `xfail` on
  `test_the_approval_routes_name_the_unread_registry_that_holds_a_listing`
  (`domains/vms/storefront/tests/integration/test_publication_approval_journeys.py`) is
  removed and the test extended to the approve route, with the bare-metal case and, in
  both, a real `no_settlement_option` control; and a listing whose source is withdrawn and
  one whose capacity is taken approved through each storefront's routes
  (`test_publication_approval_routes.py`,
  `domains/bare_metal/storefront/tests/integration/test_http_publication_approval.py`).
  - Done: the gate's hold of a listing names its bound key in `ApprovalKeys`
    (`approval_derivation.py`), and a held key with no candidate is
    `no_candidate_derived`. The expected failure is removed. Unit
    (`test_approval_derivation.py`, `test_approval_routes.py`) and application
    integration through each storefront's routes (the unread registry, a real
    `no_settlement_option` control, a withdrawn source and taken capacity): passed. With
    each of the two corrections undone by hand, a kit test failed.
- [x] 6c.4 Require `--epoch` in both `publish approve` commands
  (`domains/vms/storefront/src/market_storefront/cli_publish.py`,
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/publication_cli.py`), print
  the epoch and the whole approve command for each awaiting entry of the preview and of
  `publish approvals`, and never resend a refused approval (D10). Verify with
  `domains/vms/storefront/tests/unit/cli/test_publish_command.py` and
  `domains/bare_metal/storefront/tests/test_publication_cli.py`: a run without `--epoch`
  sends nothing; the printed command, run as printed, records the approval; and
  `withdrawn_during_approval` printed with its exit status. Verify through each
  storefront's routes that an approval signed before a withdrawal and first run after it,
  its option returned and its digest current again, records nothing, and that a fresh
  preview's epoch then approves it.
  - Done: `--epoch` on both commands. Both print the whole command from one kit helper,
    `approve_command`; bare metal's preview, a JSON document, and both `publish
    approvals` carry it as each awaiting entry's `approve_command`. Unit (VM
    `test_publish_command.py`, the kit helper in `test_approval_routes.py`) and
    application integration (bare metal's `test_publication_cli.py`: a missing and a
    withdrawn epoch record nothing, the reported command runs; each storefront's
    journeys running the printed command; an approval delayed past a real withdrawal,
    through each storefront's routes): passed. With the store's comparison undone by
    hand, the delayed-approval tests failed.
- [x] 6c.5 Verification point: `make -C kit/capacity-publication test` (unit, library
  integration), `make -C domains/vms/storefront test` and `make -C
  domains/bare_metal/storefront test` (unit, application integration) pass, no test in the
  change is an expected failure, and `change-workflow run pre-commit` reports no failure.
  End-to-end: none runs operator mode or the approve command, and none is owed (D14).
  - Done: `make -C kit/capacity-publication test` (250 passed), both storefronts'
    suites and `change-workflow run pre-commit` on this commit's tree but for this note.
    No test in the change is an expected failure. No version moved: the publication kit
    and both storefronts already carry this change's minor bump. End-to-end: none runs
    operator mode or the approve command, and none is owed. No `Owed by validation:`
    lines.

## 6d. One listing's sends take turns, and convergence compares accepted terms

Delivers the publication kit's two locks, its recorded sends, `operator` mode's payload
convergence, and the retained evidence of a legacy acceptance (D7, D9; 59 F3, F5, 81 F1,
F2, F3, F5; "Registries converge on each listing's local status", "A cycle never publishes
a paused VM listing no registry holds", "Publication approval is kit-owned"). Touches
`kit/capacity-publication` and the two compute storefronts' migration chains. The runtime
takes the operator behaviour as an option a storefront asks for; none does until 6f and
6h, but status convergence skips a withheld listing in either mode once a domain answers
that one is.

- [x] 6d.1 Add the send turn and the state lock, each per listing, in
  `kit/capacity-publication/src/market_capacity_publication/listing_locks.py`: one instance
  a storefront's composition root builds and passes to every `PublicationRuntime` it
  constructs, as it does the projection state; the state lock taken inside a turn and never
  a turn inside it, refused where attempted; and neither held by a listing nothing is
  working on (D9 "Two locks per listing"). Verify with unit tests in
  `kit/capacity-publication/tests/unit/test_listing_locks.py`, synchronized on events with
  bounds: two runtimes over one instance sharing a turn; different listings independent; a
  cancelled holder releasing; and the inverted order refused rather than deadlocking.
  - Done: `ListingLocks`. No composition root builds one yet: 6f and 6h pass it. Unit
    (`test_listing_locks.py`, with `operator_doubles.py`): passed. With the turn made a
    no-op, or the refusal removed, a test failed.
- [x] 6d.2 In `publication.py`, for a runtime asked for operator behaviour, make each
  publish, close and reopen one turn: build what is sent from the listing as stored once
  the turn is held (its close when closed, nothing when open and withheld, else its terms,
  through the domain's candidate and 6a.1's builder); write each target's record `failed`
  with its last accepted payload kept before the first request, making no send whose record
  cannot be written; record an acceptance with the payload sent; and record a reopen
  `published` only after both its requests. Each local status or terms write and the check
  it rests on happen under the state lock, which is released before any request; a local
  close commits before its turn; and `retire_unheld`'s closes take turns. `automatic` mode
  and API credits take neither lock and write no record before a send (D9). Verify with
  unit tests in `kit/capacity-publication/tests/unit/test_publication.py` over a registry
  double held at an event: a close committing while a publication waits, and reaching the
  registry after it; newer terms stored during a send, the acceptance recorded with the
  older and the newer sent next; a refused, a lost and a half-finished reopen; no state
  lock held at any request; and the released call order in `automatic` mode.
  - Done: `PublicationRuntime` takes `operator_sends` and `withheld`. A record is written
    `failed` before the first request of every send; where the registry also needs the
    open status, it stays `failed`, with the accepted payload, until that is taken too.
    A turn answers a failure as an `error` result, as an unlocked send does (a binding
    mismatch still raises), so a committed close is not counted as a failed one.
    Unit (`test_publication.py`): passed, the automatic-mode call order included. With
    each of these undone by hand, a test failed: the turn; sending the listing as stored
    once the turn is held; the record written first; `published` only after both
    requests; the state lock held for a close's and a reopen's write and a send's read,
    and released before a publish, a close and the open-status request; the sweep sparing
    a listing opened while its close waited; and the error answer.
  - Handoff to 6f and 6h: `ListingLocks.state` is not reentrant and `close()` and
    `reopen()` take it, so a domain that must read a key's mark and write a reopen in one
    step (D3) does its own write under `locks.state` and then calls `publish()`, which
    takes the turn. `publish()` without locks never consults `withheld`: a domain's own
    paths keep a withheld listing local.
- [x] 6d.3 In the same runtime's `publication_divergence` and `converge`, treat an open
  listing in operator mode as behind at each configured registry whose last accepted
  payload differs, as JSON values, from what 6a.1's builder builds for it now, or which has
  no accepted payload or no record; resend to those alone, freshly built and signed, after
  the binding and candidate checks repair makes; and in either mode send a withheld listing
  no republish or reopen, its close still (D7, D9; 81 F3). Verify with unit tests in
  `kit/capacity-publication/tests/unit/test_registry_convergence.py` and
  library-integration tests over core's real database in
  `kit/capacity-publication/tests/integration/test_registry_sends.py`, a stop being the
  runtime abandoned at that point and a new one built over the same file: after the
  narrowed write; after a registry's acceptance and before its record; after a new
  listing's storage and before its first send; one of two registries behind; no accepted
  payload; a payload an earlier release built, resent once and not again; and nothing sent
  for a listing whose payloads match, that is closed or withheld, or in `automatic` mode.
  - Done. A listing whose document cannot be built counts as behind everywhere, so the
    pass reports it unrepaired. Unit (`test_registry_convergence.py`) and library
    integration (`test_registry_sends.py`, core's chain and SQLite client, a registries
    double): passed. With the payload comparison or the withheld filter undone by hand,
    tests failed.
- [x] 6d.4 Add the acceptance record: a second migration in
  `kit/capacity-publication/src/market_capacity_publication/migrations.py`, after
  `PUBLICATION_APPROVALS` and leaving it unedited, creating a table keyed by listing ID and
  registry URL and copying into it exactly the `publications` rows reading `published` with
  no accepted payload; the store's read of whether a listing has an entry; and the one
  rule, for a domain to ask, of whether any registry is recorded as having accepted a
  listing: a kept payload, a `published` record, or an entry (D7; 59 F3, 81 F2). Append it
  to both chains
  (`domains/vms/storefront/src/market_storefront/utils/migrations.py`,
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/migrations.py`), after
  core's payload-column migration. Verify with library-integration tests in
  `kit/capacity-publication/tests/integration/test_registry_acceptances.py`: a row of each
  status, with and without a payload; the migration's own copy run twice; `publications`
  and both approval tables byte-for-byte unchanged; and an entry surviving a failed send
  and a failed close. Extend both storefronts'
  `tests/integration/test_migration_chain.py` with a floor and a fresh database reaching
  one schema, and the upgraded database refused as ahead by the chain without it.
  - Done: `capacity_publication_acceptances` (`migrations.py`) and
    `SQLitePublicationAcceptances` (`acceptances.py`), whose `accepted_by_a_registry` is
    the rule; 6f asks it for VM's withheld listings. Library integration
    (`test_registry_acceptances.py`; both storefronts' `test_migration_chain.py`, 32 VM
    and 24 bare metal): passed. With the copy's payload condition or the entry's sign
    undone by hand, tests failed.
- [x] 6d.5 Verification point: `make -C kit/capacity-publication test` (unit, library
  integration) and both storefronts' migration tests (library integration) pass, and
  `change-workflow run pre-commit` reports no failure.
  End-to-end: `multi_registry` and `e2e_bare_metal_publication` run convergence and the
  sweep in `automatic` mode, which this section keeps; none runs operator mode, and none is
  owed.
  - Done: `make -C kit/capacity-publication test` (286 passed: unit and library
    integration), both storefronts' `test_migration_chain.py` (32 VM, 24 bare metal) and
    `change-workflow run pre-commit` (the relock, `check-packaging`, every suite, strict
    validation and the eight checks of `make check-repository`) passed on this commit's
    tree but for this note. A first attempt failed `make test` and the validation in an
    environment without `helm` and `bunx` on `PATH`. No version moved: the publication
    kit and both storefronts already carry this change's minor bump. End-to-end: by
    reading the plan and the diff, not by running a lane: none runs operator mode, and
    none is owed. No `Owed by validation:` lines.

## 6e. The gate closes on a proven removal and judges what is permitted now

Delivers the kit's half of removal and of current permissions: a proven removal closing
through the no-option close, an interrupted close completed, the closed mark honoured
outside the cycle, and the judgement acceptance and resume ask for (D3, D4, D6, D8, D15;
59 F1, F9, 81 F1, 90 F1, F3; "An approved listing keeps its approved terms while a change
awaits approval", "Source publication and capacity availability reconcile separately",
"Acceptance and resume respect current permissions"). Touches `kit/capacity-publication`.
It supersedes task 1.5's hold of a listing whose clauses are all gone.

- [x] 6e.1 In `approvals.py` and `cycle.py`, give the domain hook two answers about a
  listing's settlement choices, for a refused candidate and for one stored listing, each
  *removed*, *stated* or *unreadable*; and in `RefusedCandidates` and the gate, on
  *removed*, raise the epoch with the mark and close as `no_settlement_option` whatever the
  stored options' mechanisms report and ahead of either hold; on *unreadable*, hold as
  `settlement_clauses_unreadable`; on *stated*, judge the stored options as before,
  withdrawing the ruled-out ones and holding as `no_settlement_option` while one is
  admitted (D4's table; 59 F9). Until a domain answers, in 6f and 6h, a missing answer
  proves nothing; 6h.1 makes both required. `automatic` mode closes on an empty resolution
  as released. Verify with unit tests in
  `kit/capacity-publication/tests/unit/test_cycle.py` and `test_publication_gate.py`, one
  per row of D4's table, with an unknown mechanism and an unread registry beside a removal,
  a preview writing nothing, and a source's backing change still closing first.
- [x] 6e.2 In the gate, have a cycle that finds an open listing whose key is marked
  `closed` complete the close, whatever its source then states; clear the mark with the
  write of every reopen, a local reopen of a withheld listing included, under the state
  lock; and offer one check-and-write, under that lock, for a reopen outside the cycle that
  leaves a marked key alone (D3; 59 F1, 90 F3). This replaces 1.4's and 2.4's rule that a
  mark clears only after a reopen a registry took. Verify with unit tests in
  `test_publication_gate.py` and library-integration tests in `test_approval_store.py`: a
  stop after the mark and before the close, completed by the next cycle though the source
  restored its choices; a withdrawal and a reopen in each order; and a reopen whose send
  fails leaving the mark clear, the send owed to convergence.
- [x] 6e.3 Add the judgement of current permissions in
  `kit/capacity-publication/src/market_capacity_publication/permissions.py`: for one stored
  listing, from its row, mark, held state, configuration and last known readiness and with
  no network call, whether it is open and unmarked, and whether no option is left, a
  removal is proven or an option is ruled out — those three grounds and no other; as a
  context held under the state lock for an acceptance, given what the acceptance would
  commit; and as the close or narrowing a resume or reopen applies first, epoch and mark
  included, answering what may then be sent (D15). A hold, an unreadable source and a
  pending change refuse nothing. Verify with unit tests in
  `kit/capacity-publication/tests/unit/test_permissions.py`, over a hook double that fails
  on any awaited service: each ground; each hold and unreadable source refusing nothing;
  a withdrawal waiting until the context ends; and a resume that narrows, closes, or
  changes nothing.
- [x] 6e.4 Verification point: `make -C kit/capacity-publication test` (unit, library
  integration) passes, and `change-workflow run pre-commit` reports no failure.
  End-to-end: none exercises the kit alone, and none is owed.

Handoff notes (6e):

- The kit answers live on `SettlementChoiceHook` (`candidate_choices`,
  `listing_choices`). `RefusedCandidates` asks a hook that has `candidate_choices` only
  for a `NoSettlementOption` refusal. Neither domain answers yet, so no removal or
  unreadable hold arises until 6f.4 and 6h.
- *Unreadable* is applied as the other holds are: a ruled-out option is still withdrawn
  beside it.
- The two compute domains' publish-stored paths now clear the mark through
  `PublicationRuntime.reopen(written=)`, because a mark left set until a registry answered
  would have the next cycle close the listing just reopened. Each domain's existing
  approval tests fail without that clear.
- For 6f and 6h: give `PublicationGate` the storefront's `ListingLocks`; without them a
  raise takes no state lock. VM's reconciliation returns early for an open listing whose
  terms are unchanged, before the gate, so an interrupted close there completes only once
  the path asks `PublicationGate.closing`; check bare metal for the same shortcut, and
  for listings whose site or source cannot be derived, which the refusal path never
  visits.
- For 6f.2, a withheld listing's local reopen goes through `PublicationGate.write_reopen`.
  For 6f.5, the reopens outside the cycle go through `reopen_unless_marked`.
- For 6g and 6i: `PublicationPermissions.apply_due`'s `close` and `narrow` run under the
  state lock, so they write locally and send nothing; `write_narrowed` publishes and
  cannot be passed as it is. `commits` must name what the hook's `ruled_out` names.
- D4's first row, a projection not held, has no kit path: the domain never reaches the
  refusal, so its test belongs to 6f.4 and 6h.
- The kit's suite (335) passed, and each of the single-edit mutations tried on the new
  source was detected. Both storefronts' suites passed on rebuilt wheels before the
  fresh-context check's source fixes.
- Found by the fresh-context check and left open:
  - In `automatic` mode `PublicationGate.reopened` clears nothing, and without a retention
    limit the gate has no record at all. A key marked in `operator` mode, reopened under
    `automatic` and switched back is then an open marked listing, which the next cycle
    that reaches the gate closes until a fresh approval. 6f or a design answer settles
    whether an `automatic` reopen clears the mark.
  - A removal judges open listings only. A listing closed for another reason whose seller
    removes every choice and later restores the same ones reopens without a fresh
    approval; D4 does not say whether it should.
  - A cycle decides a reopen before it takes the state lock and `write_reopen` and
    `reopen(written=)` clear the mark without re-reading it, so once 6g and 6i add
    `apply_due` as a second raiser, its mark can be cleared by a reopen decided before it.
    6g and 6i settle it.

    `change-workflow run pre-commit` passed on this commit's tree but for this note. No
    version moved: the publication kit and both storefronts already carry this change's
    minor bump. End-to-end: by reading the plan and the diff, not by running a lane: none
    exercises the kit alone or runs operator mode, and none is owed. No
    `Owed by validation:` lines.

## 6f. VM's cycle and its other writers follow the corrected gate

Delivers operator mode's corrected publication in the VM storefront: withheld listings by
evidence of acceptance, readiness per listing, removal, reopens behind the mark, and
serialized sends (D2, D3, D4, D7, D9; 59 F1, F2, F3, F5, F9; the same requirements as 6d
and 6e, for VM). Touches `domains/vms/storefront` and, where the resolver's answer is
carried, `domains/vms/listings`. It supersedes the stale behaviour of tasks 2.3 to 2.5:
`_held_locally`'s reading of `published` rows, readiness judged over every chain, and the
`closed` mark a locally held listing kept.

- [x] 6f.1 Build the two locks in VM's composition root (`server.py`, `container.py`) and
  give them to every `PublicationRuntime`, asked for operator behaviour in `operator` mode:
  the cycle's (`services/publication_loop.py`) and those of a seller's create, resume,
  reopen and close and of a capacity event (`services/publication_service.py`,
  `services/listing_service.py`). Put each remaining local write of a listing's status or
  terms under the state lock in that mode: the narrowed write
  (`services/publication_approval.py`), the capacity closes and reopens
  (`controllers/admin_controller.py`) and the failure path's (`failure_actions.py`) (D9).
  Verify with library-integration tests in
  `domains/vms/storefront/tests/integration/test_publication_approval.py`: a seller's
  resume and a cycle publishing one listing at once make one send after the other, the
  later carrying the stored terms; a seller's close and a removal each commit while a send
  is held open; and `automatic` mode's sends are the released ones.
- [x] 6f.2 Replace `_held_locally` with the kit's evidence of acceptance (6d.4), in both
  modes, for the cycle, its convergence and every sender but the seller's own request: a
  paused listing some registry accepted is refreshed, closed, reopened through the gate and
  republished with its source, its pause still refusing negotiations; a withheld one is
  refreshed, narrowed, closed and reopened locally with nothing sent, leaving no record that
  reads as a registry behind it, its mark cleared by that reopen; one with an unknown first
  outcome is withheld, its close still sent; no seller-closed listing reopens; and a cycle
  reports a reopen only when one happened (D7; 59 F3, 81 F2, F5, 90 F3). Verify in
  `test_publication_approval.py`, each case in both modes: published then paused, created
  paused, carried and first-send-unknown listings through close and return and then the
  seller's resume; a legacy listing whose resend gets no answer sent to again at the next
  pass; a legacy record already `failed` withheld until resume; and the close of a withheld
  listing sent to each registry.
- [x] 6f.3 In `services/publication_approval.py`, judge readiness as publication judges it
  for the same listing: over the clauses a candidate derived, or a stored listing's own, or,
  for one storing none, the exact chains its stored escrows name; a selection that cannot
  be determined, or that contradicts the stored options, is unknown; and the readiness deal
  servicing and status read is unchanged (D4; 59 F2). Verify in
  `domains/vms/storefront/tests/unit/test_publication_approval_hook.py` and
  `test_publication_approval.py`: with two chains configured, an unused one unreachable and
  misconfigured holding and withdrawing nothing, a used one holding and withdrawing; and a
  contradictory selection never read as ready.
- [x] 6f.4 Answer both removal questions from the shared resolver (6b.1): for a refused
  candidate, from the derivation that refused it; for one stored listing, from its binding's
  site and pool over the held projection, stored override and configuration, reading no
  availability and no registry, and *unreadable* wherever the projection is not held or the
  pool or override cannot be read (D4, D6, D15; 90 F1). Verify in
  `test_publication_approval_hook.py` that both answers agree over the same held state on
  an emptied, a deleted, a wrong-shaped (`pricing`, `pricing.gpu`, `pricing.gpu.<model>` and
  each clause list) and an unreadable source, the second calling no site; and in
  `test_publication_approval.py` that an emptied and a deleted list each close the listing
  at the next cycle, with an unknown mechanism too, and it returns only on an approval of
  the current epoch, a digest approved before included; that a partial removal waits; and
  that a projection not held, an unreadable override, a wrong-shaped container or list, a
  clause that cannot be compiled and clauses naming a disabled mechanism close nothing,
  each held under D4's reason.
- [x] 6f.5 Route VM's three reopens outside the cycle — a capacity event
  (`services/publication_service.py`), the capacity-released route
  (`controllers/admin_controller.py`) and a failed deal's release (`failure_actions.py`) —
  through one storefront helper over 6e.2's check-and-write (D3; 59 F1). Verify, per path,
  in `test_publication_approval.py`: a key marked `closed` left closed, unreported and
  unsent; a concurrent withdrawal in each order, synchronized on events; and, as the
  control, an availability close reopened at its unchanged terms, in both modes.
- [x] 6f.6 Verification point: `make -C domains/vms/storefront test` passes (unit, library
  integration, application integration for the seller's routes), and `change-workflow run
  pre-commit` reports no failure.
  End-to-end: `e2e_listing_shapes`, `e2e_compute_dynamic_listings`, `multi_registry` and
  `e2e_vm_payment_purchase` run VM publication and its capacity reopens in `automatic`
  mode, whose one change is which paused listings are withheld; no scenario runs operator
  mode, and none is owed (D14).

Handoff notes (6f):

- The process's locks are `container.resolved_listing_locks`, built in VM's composition.
  `services/publication_service.py` holds the storefront's side: `operator_listing_locks`
  (`None` in `automatic` mode), `listing_state` around a local write, `listing_withheld`
  and `reopen_outside_cycle`.
- A path that sends without taking a lock asks `listing_withheld` itself.
- A withheld listing is closed and reopened locally, so a registry that took its close
  reads it closed. Its seller's resume therefore sends the open status too, through
  `PublicationRuntime.publish(open_status=True)` in the publication kit. 6h's bare-metal
  resume needs the same.
- A close interrupted after its key was marked is completed by a sweep at the start of
  each cycle (`_complete_interrupted_closes`), which reaches a listing whose pool is held
  and so derives no candidate.
- The resolver's answer reaches the hook through `arkhai_vms_listings`: a candidate carries
  `settlement_choices`, and `stored_listing_settlement_choices` answers for one stored
  listing from held state. A listing with no binding or pool answers unreadable.
- For 6g: `VmPublicationApproval` needs `held_projection`, `hint_resolution` and
  `shape_feasible` wherever it is built outside a cycle.
- `ListingService.reconcile_settlement_options` has no production caller.
- The three questions 6e's notes leave open are unchanged: this section leaves an
  `automatic` reopen's mark and the removal of a listing already closed as they were.
- The clause-to-chain reading is `settlement_stages.clause_chain`, used by publication and
  the gate. The database-backed tests of the two settlement-choice answers are in
  `tests/integration/test_publication_choices.py`, not the unit file 6f.4 names.
- Tests: the VM storefront's unit tests of the hook over a fake composition (chains a
  listing settles on, per-listing readiness) and of readiness over named chains through the
  composition root's composition and chain probe; its library-integration tests over a
  migrated database (the two settlement-choice answers); its application-integration tests
  of the composed storefront with a fake site and fake registries, with some direct calls
  into its services (send turns, withheld listings, removal, reopens outside
  the cycle); and the publication kit's unit test of an open status sent only where the
  publication was accepted. The registry double records what it is sent and keeps no
  listing status. An override nobody can read is compared through the cycle and through the
  stored answer alone, since it derives no candidate. Carried and never-sent withheld
  listings are stored as a created-paused one (paused, no publication row), and are set up
  directly.
- Open for triage:
  - A selected chain's fault is judged per chain by the probe, but an address-book file that
    cannot be loaded blocks Alkahest whichever chain it names, for publication and the gate
    alike. The delta spec says a fault on a chain nothing selects holds and withdraws
    nothing, "judged as publication judges it". Changing it changes what `automatic` mode
    publishes.
  - The start-of-cycle sweep makes 6e's first open question bite sooner: a key marked in
    `operator` mode and reopened under `automatic` is closed by the first `operator` cycle,
    terms unchanged or not.
  - A preview of an interrupted close can list the close twice.
  - In `automatic` mode `publish(open_status=True)` records the publication before it sends
    the open status, as `reopen` does, so a stop between the two leaves a registry closed
    that convergence reads as `published`.
- What the tests show less of than 6f's text: the removal that commits during a held send
  and the withdrawal a reopen waits for are driven by the test through the gate, the
  runtime and the state lock, not by a cycle; `automatic` mode's sends are asserted for a
  first publish, a seller's close and a resume; a paused listing's refusal of negotiations
  and a marked key's unreported capacity event are not asserted.
- `make -C domains/vms/storefront test` and `make -C kit/capacity-publication test`
  passed. `change-workflow run pre-commit` passed its test, packaging and repository checks
  on this commit's tree but for this note; its `scripts/openspec validate` step could not
  write the package runner's cache in the sandbox, and the same pinned OpenSpec 1.14.0,
  run from that cache, validated the change strictly.
- End-to-end: by reading the plan and the diff, not by running a lane: the scenarios named
  in 6f.6 run `automatic` mode, none runs operator mode, and none is owed. No
  `Owed by validation:` lines.

## 6g. VM accepts and resumes only what it permits now, and starts only migrated

Delivers the acceptance guard and the resume in the VM storefront, and its startup over a
stale database (D15, D3; 90 F1, F2, 59 F12; "Acceptance and resume respect current
permissions"). Touches `domains/vms/storefront`.

- [x] 6g.1 In `domains/vms/storefront/src/market_storefront/services/publication_permissions.py`,
  wire 6e.3's judgement as the negotiation runtime's guard (`negotiation_runtime.py`), in
  `operator` mode only: read the listing as now stored, never the thread's recorded copy;
  match a settlement selection by its option ID and mechanism and an escrow proposal by
  6b.2's function; and refuse a closed or marked listing, a mismatch, and a proven removal
  or ruled-out option no cycle has applied, each by the reason the existing check of it
  gives, `pinned_option_withdrawn` for a repriced or withdrawn option (D15). It replaces no
  existing check: the listing-source check, plan materialization, settlement's recheck,
  payment readiness and payout run as before. Verify with application-integration tests
  through the typed client in
  `domains/vms/storefront/tests/integration/test_publication_permissions.py`, on threads
  opened before the change, over each of the four acceptance paths where it can arise: a
  close; a narrowing; a removal and a ruling-out no cycle has applied; a repriced option; a
  changed token and a changed release condition; each order of a concurrent withdrawal;
  every refusal final with no agreement recorded, the thread then exited.
  Done: the guard is `vm_acceptance_guard` in `services/publication_permissions.py`, passed to
  the negotiation runtime in `operator` mode. Application integration in
  `test_publication_permissions.py` covers the three paths of an open thread (a buyer's
  counter, the seller's accept, the seller's force) and, for a listing to be removed, ruled
  out or marked, and for a concurrent withdrawal in both orders, an opening the seller would
  accept. VM's existing round and accepted-terms checks run ahead of the guard, so a change
  already stored is refused by their reasons, `pinned_option_withdrawn` showing mainly for a
  ruling-out no cycle has applied; a round that rejects the buyer's counter answers with a
  signed reply, not a 409. The guard's own comparison is proven by changes committed after
  those checks read the listing and before the agreement is recorded (withdrawn option,
  token, release condition, contract).
- [x] 6g.2 Verify, in the same file, what the guard must leave alone: an escrow entry's
  rate change alone accepted at the seller's countered amount and the pinned rate, and a
  later round priced from the new entry, beside a repriced option refused; a pending
  change, an unknown mechanism, an unread registry and an unreadable declaration refusing
  nothing at the approved terms, while the source check, payment readiness and settlement
  still refuse on their own grounds and reasons; an accepted rental delivered, serviced and
  ended after its option's withdrawal and its listing's close; and `automatic` mode
  accepting as released.
  Done, application integration, same file: rate change alone, pending change, unknown
  mechanism, unreadable settlement declaration, unreadable capacity declaration (refused by
  the source check), an accepted rental delivered and ended after its option's withdrawal
  and its listing's close, and `automatic` mode.
  Not as planned: no later round priced from a new escrow entry is tested. VM accepts only
  proposals naming a settlement selection, and an option ID digests the escrow's rate, so
  publication cannot change an entry's rate without replacing the option; the test restates
  the stored rate alone and takes the countered amount. An unread registry is shown refusing
  nothing only within the accepted-rental test, through a stub dispute composition. Payment
  readiness's and settlement's own refusals are not re-asserted here; their code is unchanged
  and their existing suites passed.
- [x] 6g.3 Have a seller's resume and reopen (`controllers/listings_controller.py`,
  `services/publication_service.py`) first apply, under the state lock, the close or
  narrowing 6e.3 finds due, then send only what remains; a listing so closed is refused with
  the conflict a reconciliation close gives (D15). A resume of a withheld listing publishes
  it, and is the one path that does. Verify in the same file: an option ruled out before any
  cycle withdrawn, its epoch raised, before anything is sent; a removal refusing the resume;
  a paused listing with an unknown first outcome resumed at its permitted terms, beside one
  with a known acceptance and one explicitly closed; and `automatic` mode as released.
  Done in `controllers/listings_controller.py` and `apply_due_before_resume`;
  `services/publication_service.py` needed no change. Application integration, same file.
  Interpretation to confirm at triage: a seller-closed listing that is also marked has no
  route back in D15 or D3, so a seller's reopen whose judgement closes it lifts the seller
  close and records reconciliation's close, and a fresh approval can then reopen it.
- [x] 6g.4 Prove the stale-database startup through VM's real startup, in
  `domains/vms/storefront/tests/integration/test_publication_approval_startup.py`: a
  database at the chain's floor brought to the head before each of the two kit migrations,
  holding a published listing, refuses the application's start naming the missing
  migration and the command, its bytes unchanged; `market-storefront-migrate --check` lists
  it and changes nothing; the real command migrates it; and the application starts in
  `operator` mode with the listing published under its captured ID and terms and nothing
  awaiting approval (D3, D7; 59 F12). The direct check's tests stay.
  Done: `test_publication_approval_startup.py`, application integration through VM's real
  startup and the real migration command. The old database is seeded with rows copied from
  ones the current code published. In the real startup the site, registry and chain refuse
  connections, so "nothing awaiting approval" is weak there; a second cycle in the in-process
  publication app over the same database shows the listing judged unchanged. These tests
  pass without this section's change, as expected: they prove the existing migrations.
- [x] 6g.5 Verification point: `make -C domains/vms/storefront test` passes (unit, library
  integration, application integration through the typed client), and `change-workflow run
  pre-commit` reports no failure.
  End-to-end: every VM lane deal is accepted with no guard, in `automatic` mode; none runs
  operator mode, and none is owed (D14).
  - Done: `make -C domains/vms/storefront test`: 1212 unit passed, 1 skipped; 974
    integration passed (application integration and the project's other integration tests).
    `make -C kit/capacity-publication test`: 340 passed (unit and library integration).
    `change-workflow run pre-commit --base feat/improve-seller-quickstarts`: the relock,
    packaging check, every suite and strict OpenSpec validation passed; history wording
    failed on one test comment, which was reworded, and `make check-repository` then passed
    all its checks (the suites were not rerun for that comment).
    Against the section's start (`test-before --at b6a277a90`):
    `test_publication_permissions.py` 40 failed, 21 passed; the kit's gate test 1 failed
    (the method it calls is new) and its permissions test 2 failed (behaviour).
    End-to-end scenarios: confirmed as above; no `Owed by validation:` lines.
  - Outside the plan: the publication kit's `apply_due` also closes a seller-closed listing
    it judges to close; `PublicationGate.unwithdrawn` and `reopen(..., admitted=)` let a
    cycle give up a reopen decided before a resume's withdrawal, and the cycle's report then
    drops that reopen and records a hold; the composition unit test's fake gained the guard.
  - Handoff to 6i: judge through `apply_due` before a resume sends, and reuse `unwithdrawn`
    and `reopen(admitted=)` for the cycle's reopen (6e's open item c).
  - Open for triage, from the fresh-context check: a seller's reopen passes no `admitted`,
    so a cycle marking the key between the reopen's two holds of the state lock could be
    followed by that reopen; the guard refuses a marked listing meanwhile and the next cycle
    closes it. 6e's open items (a) and (b) and 6f's open findings stay open. The check ran
    before the last test additions and was not rerun on them.

## 6h. Bare metal's cycle writes only what was approved, and follows the corrected gate

Delivers operator mode's corrected publication in the bare-metal storefront (D3, D4, D6,
D8, D9; 59 F5, F6, F9, 90 F1; "A listing's identity is the physical resource it offers",
and 6d's and 6e's requirements for bare metal). Touches `domains/bare_metal` and
`domains/bare_metal/storefront`. It supersedes task 4.4's refresh of the whole fresh
resource.

- [x] 6h.1 Build the two locks in the runtime (`runtime.py`) and give them to every
  `PublicationRuntime`, asked for operator behaviour in `operator` mode — the cycle's
  (`publication.py`) and a seller's pause, resume and close (`listing_controls.py`) — with
  each local write of status or terms, the narrowed write's
  (`publication_approval.py`) included, under the state lock; answer never withheld; answer
  both removal questions as 6f.4 does, from the shared resolver, for a machine that may name
  no GPU model; and make both answers required members of the kit's hook, both storefronts
  now supplying them (D4, D6, D9). Verify in
  `domains/bare_metal/storefront/tests/test_publication_approval.py` and
  `test_publication_approval_hook.py`: the agreement cases and the closing and non-closing
  sources of 6f.4; the one-send-after-another and close-during-a-send cases of 6f.1; a
  paused bare-metal listing published as before; and a marked, open listing closed by the
  next cycle.
  Done: locks on `BareMetalStorefrontRuntime` (`listing_locks`, `operator_listing_locks`),
  given to the cycle and to the seller's close and resume; the two answers in
  `publication_approval.py`, both reading held state through the new
  `publication_terms.py`, which the cycle reads through too; both answers required on the
  kit's `PublicationApprovalHook`; and a sweep at each cycle's start completing an
  interrupted close (marked, open). Pause writes no status or term, so takes no lock.
  Library integration (`test_publication_approval.py`): emptied and deleted lists beside
  ready and unknown mechanisms; return only on a current-epoch approval; unreadable
  `pricing`, family, model, pool-clause and model-clause shapes, an unreadable override and
  a site not held, each closing nothing; an uncompilable clause; a disabled mechanism; a
  partial removal; a marked open listing; a resume and a close and a removal beside a held
  send; a paused listing refreshed. Unit (`test_publication_approval_hook.py`) still
  passes; the agreement of the two answers is asserted in the integration file instead,
  where a real database and held projection exist.
- [x] 6h.2 Have a refresh and a reopen write and publish the approved document's shape —
  the stored identity with the approved terms — keeping the disclosure of the binding's
  backing and the refusal of a changed identity, in `automatic` mode too, which corrects a
  released defect outside the change's stated scope and only as far as the permanent
  requirement asks (D6; 59 F6). Verify with
  `domains/bare_metal/tests/test_storefront_publication.py` (unit) and, in both modes, in
  `domains/bare_metal/storefront/tests/test_publication_cycle.py`: a rate change meeting a
  newly stated identity field leaves that field out of the stored row and of the document
  each of two registries is sent, and a backing disclosure still reaches both.
  Done: the refresh and reopen write `approval_resource`, which now also carries the
  fresh disclosure of the backing, so a listing stored without one gains it (unit,
  `test_storefront_publication.py`). Library integration, both modes: automatic in
  `test_publication_cycle.py`, operator in `test_publication_approval.py`. The older
  listing is made by removing the fields from the stored row.
- [x] 6h.3 Verification point: `make -C domains/bare_metal test` and `make -C
  domains/bare_metal/storefront test` pass (unit, library integration), and
  `change-workflow run pre-commit` reports no failure.
  End-to-end: `e2e_bare_metal_publication` runs bare-metal publication in `automatic` mode,
  the corrected refresh among it; none runs operator mode, and none is owed (D14).
  Done: `make -C domains/bare_metal test` 230 passed (unit);
  `make -C domains/bare_metal/storefront test` 910 passed (unit, library and application
  integration) before the fresh-context check's fixes, and the two publication files
  129 passed after them; `make -C kit/capacity-publication test` 339 passed.
  `test-before --at 79e1a23f3` on `test_publication_approval.py` fails at collection (it
  imports the new module), so shows no behaviour. No `Owed by validation:` lines.
  `change-workflow run pre-commit --base feat/improve-seller-quickstarts` then passed
  (relock, packaging, every suite, strict validation and `make check-repository`) on
  this tree but for this line.

Handoff notes (6h):

- `BareMetalPublicationApproval` needs `listing_state`, `site_view` and `configured`
  wherever it is built; `republish=None` makes a judge-only hook for 6i, which writes
  through `write_narrowed_locally`. `configured` must carry the clauses the payload
  builder reads, or an empty tier reads as a removal.
- 6i: the cycle's `reopen` passes no `admitted`; add `gate.unwithdrawn` with 6i's
  `apply_due`.
- The test registry double now returns the sent payload, as the real client does;
  without it operator mode reads every registry as behind.
- Bare metal's storefront now requires `arkhai-kit-resource-pools-contracts>=0.8.0`.
- Fixed from the fresh-context check: the sweep reports `close` only for a close made.
  Left for triage: VM's sweep records `close` before closing, so a failed close reports
  both; a preview of an interrupted close can list it twice, in both domains.


## 6i. Bare metal accepts and resumes only what it permits now

Delivers the acceptance guard and the resume in the bare-metal storefront (D15; 90 F1, F2;
"Acceptance and resume respect current permissions"). Touches
`domains/bare_metal/storefront`.

- [x] 6i.1 In
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/publication_permissions.py`,
  wire the judgement as the runtime's guard (`negotiation_runtime.py`), in `operator` mode
  only, as 6g.1 does. A bare-metal continuation resolves against the listing record its
  opening was authorized on, so the guard reads the listing as now stored: an option
  repriced since refuses in operator mode, where the released storefront kept the opening's
  terms (D15). Verify with application-integration tests through the typed client in
  `domains/bare_metal/storefront/tests/integration/test_publication_permissions.py`: the
  cases of 6g.1 and 6g.2, a force-accept among them, and `automatic` mode accepting on the
  opening's record as released.
  Done: `bare_metal_acceptance_guard` in `publication_permissions.py`, passed by the
  runtime to the negotiation runtime in `operator` mode. Application integration,
  `test_publication_permissions.py`: the three paths of an open escrow thread; an opening
  the seller would accept, by escrow and by introduction selection, for a removal, a
  ruling-out and a mark, beside the same openings accepted on an unchanged listing; both
  orders of a concurrent close; the guard's own comparison (token, release condition,
  contract) against changes committed after the continuation resolved; the rate-only
  change, pending change, unknown mechanism and unreadable settlement declaration refusing
  nothing; the source check still refusing an unreadable capacity declaration (asserted
  only as a refusal that is not the guard's); a payments rental delivered and ended after
  its option's withdrawal and its listing's close (its settlement and recorded end are
  asserted, not the delivery's success); and `automatic` mode accepting on the
  opening's record. With the guard removed, the refusal cases fail. Also: an approved
  escrow rate change accepted over an open thread; an option repriced while its opening
  waits for the state lock, refused by the guard's own option match; and a reopen decided
  before a withdrawal given up.
  Not as planned: a bare-metal thread carried across a change is an escrow negotiation,
  which names no option ID, and an option is selected only at an opening, so a repriced
  option is met only by an opening. D15's "a later round is priced from the
  current entry" does not hold here: bare metal's continuation prices from the record the
  negotiation opened on, as released, and the guard changes no price, so no such round is
  tested. An unread registry is not re-tested at acceptance. Payment readiness's and
  settlement's own refusals are not re-asserted.
- [x] 6i.2 Have `resume_listing` (`listing_controls.py`) apply what is due before it sends,
  as 6g.3 does, for a paused and for a seller-closed listing. Verify in the same file with
  6g.3's cases that apply, bare metal having no withheld listing.
  Done in `listing_controls.py` through `apply_due_before_resume`. Application integration,
  same file: a ruled-out option narrowed, epoch raised, and only what remains published,
  paused and seller-closed; a removal refusing the resume as reconciliation's close and
  staying closed until approved, closed at the registry, and reopened once approved; a seller-closed listing reopened; `automatic` mode
  sending the stored terms. The epoch is read after the resume, so its order before the
  send rests on the kit's `apply_due` (6e.3), not on this test.
- [x] 6i.3 Prove the stale-database startup as 6g.4 does, through the served application's
  own startup, extending
  `domains/bare_metal/storefront/tests/integration/test_migrate_command.py` for each of the
  two kit migrations (D3, D7).
  Done, application integration, `test_migrate_command.py`, both migrations: a floor
  database brought just short of each, holding one listing published in `automatic` mode,
  is refused by the served application built from configuration files, `--check` lists and
  changes nothing, the command migrates, and the app starts in `operator` mode serving the
  same row with nothing awaiting. Its site and registry are unreachable, so no cycle there
  judges the listing against a source; `test_publication_approval_journeys.py`'s upgrade
  journey covers that for the approvals migration.
- [x] 6i.4 Verification point: `make -C domains/bare_metal/storefront test` passes (unit,
  library integration, application integration through the typed client), and
  `change-workflow run pre-commit` reports no failure.
  End-to-end: the bare-metal lane's deals are accepted with no guard, in `automatic` mode;
  `e2e_bare_metal_deal` needs a real whole host and no lane selects it; none runs operator
  mode, and none is owed (D14).
  Done: `make -C domains/bare_metal/storefront test` 971 passed (unit, library and
  application integration) before the fresh-context check's additions, after which
  `test_publication_permissions.py` passed, 60; `change-workflow run pre-commit --base
  feat/improve-seller-quickstarts` then reran every suite on the committed tree but for
  this line. No `Owed by validation:` lines.

Handoff notes (6i):

- Fixed here, from 6h: judging a stored listing whose site is no longer configured raised;
  `held_pool_view` now reads it as nothing held, so it proves no removal.
- `ConfiguredTerms.of` is the one constructor for the cycle's and the permissions' tiers.
- `BareMetalPublicationApproval` is given a no-op `listing_state` when built to judge: the
  permissions already hold the state lock.
- The cycle's reopen now passes `admitted`; the seller's own reopen still does not (6g's
  open item).
- The storefront's `arkhai-kit-policy` floor is 0.8.0, which has `match_escrow_shape`.
- For triage: D15's later-round sentence against bare metal's continuation (above); the
  guard names a changed contract `pinned_option_withdrawn`, as 6g.1 does, where bare
  metal's opening says `escrow_not_in_accepted_set`; and the two storefronts'
  `publication_permissions` modules repeat the proposal matching, which has no shared
  home yet.

## 6j. Acceptance over a real registry

Proves the corrected behaviour journey by journey, reading what buyers read from the
registry's own application (D1, D3, D4, D7, D9, D14, D15; 59 F10, F11; the proposal's
Acceptance; "A publication response is lost", "A storefront stops after storing narrowed
terms", "A storefront upgrades with published listings", "A seller removes every
settlement choice"). Touches tests, and both storefronts' `dev` groups and locks. It
supersedes tasks 6.1's and 6.2's recording doubles where a journey reads a registry back.

- [x] 6j.1 Add `arkhai-core-registry` to both compute storefronts' `dev` dependency groups,
  never their runtime dependencies, and relock; and in each a `tests/registry_app.py`
  running the registry's served application in process over a disposable SQLite database its
  own migration chain built, through the storefront's real multi-registry client and an
  in-process transport, two registries at once, each able to refuse, to drop an answer
  after applying it and to be held at an event (D14; 59 F10). The harness is each
  storefront's own, since shipping one from `core/registry` would release a test's needs.
  Verify that a published listing is read back through the buyer's registry client with its
  signature verified, and with `make check-architecture`.
- [x] 6j.2 Move both files' publish, restart, repeated-approval, lost-response, interrupted
  and upgrade journeys
  (`domains/vms/storefront/tests/integration/test_publication_approval_journeys.py`,
  `domains/bare_metal/storefront/tests/integration/test_publication_approval_journeys.py`)
  onto it, reading back through the buyer's client the listing ID, the count and every
  published signed term, `available_until_utc` included, with `rate_structure` read at the
  storefront. Add, in both: a response lost after the registry applied it, repaired to one
  listing at the stored terms; a stop after the narrowed write, after a registry's
  acceptance and before a new listing's first send, each repaired after a restart with no
  approval; one of two registries down through a change and repaired alone; a close racing a
  publication leaving neither registry open; and an approval previewed before a withdrawal
  refused after it through the real commands (D3, D9; 59 F4, F5).
- [x] 6j.3 Add one combined journey to each file over one site double serving the
  projection and the deal's placement alike: a buyer accepts under one option; the
  configuration rules that option out; both registries stop offering it; a new selection of
  it is refused for the withdrawal, independently of availability, while the other option is
  negotiated; the mechanism returns and is not re-admitted without a fresh approval; the
  seller then empties every clause and the listing closes at the next cycle; and the
  accepted rental is delivered, serviced and ended on its terms throughout (D4, D8, D15;
  59 F9, F11).
- [x] 6j.4 (Moved to section 6m.) The round's verification point, which D16's work now
  precedes: task 6m.4 carries it, over the proofs D14 lists as the reviewed design states
  them.

### 6j notes

- 6j.1: `arkhai-core-registry>=0.10.1` in both compute storefronts' `dev` groups, both relocked.
  `tests/registry_app.py`, the same file in each, serves `core_registry.main.app` for two
  registries, each with its own database from the registry's migration chain and its own replay
  store; the request's registry is named to the application's session and replay store by the
  transport. The registry's lifespan is not run: the harness binds what startup binds and
  restores it. Importing `core_registry.main` installs the registry's time source, so the harness
  puts the process's back. `signed_terms` verifies a listing's publication and each later
  update against the seller the test names. `make check-architecture`: passes.
- 6j.2: the named journeys and the added ones run on the two registries (application
  integration). The registries serve `available_until_utc` and `pricing` as signed; bare metal's
  asking rate is signed as `pricing.asking_rate`, not on the resource. Harness changes beside the
  plan: `publication_app(registries=)`, the VM site double's `rows`, `return_capacity` and
  `activate-lease` (refusing a lease with no end, as `kit/site` does), and bare metal's
  `WorldSite.projections`. The close-race journeys assert the close has not been granted the
  send turn while the publication holds it.
- 6j.3: `test_a_deal_is_delivered_serviced_and_ended_through_its_options_withdrawal` in both
  journey files. VM repeats the refusal with nothing free at the site; bare metal shows it on the
  machine still free, whose other option is then negotiated.
- 6j.4 is not checked: D14 lists a proof neither storefront's behaviour can show, below. The
  change returns to design for it.

#### D14's round 2 proofs and their tests

Test names omit `test_`. VJ and BJ are the VM and bare-metal
`tests/integration/test_publication_approval_journeys.py`; VP and BP the
`test_publication_permissions.py` beside them; VA and VR the VM
`test_publication_approval.py` and `..._routes.py`; VC the VM
`test_publication_choices.py`; BA the bare-metal `tests/test_publication_approval.py`; BH the
bare-metal `test_http_publication_approval.py`; KS, KSend and KAcc the kit's
`test_approval_store.py`, `test_registry_sends.py` and `test_registry_acceptances.py`
(library integration); KR, KG, KC and KL the kit's unit `test_approval_routes.py`,
`test_publication_gate.py`, `test_registry_convergence.py` and `test_listing_locks.py`.

| Proof | VM | Bare metal |
|---|---|---|
| Publish, restart, lost response and upgrade over a real registry (59 F10) | VJ `previewed_inventory…`, `repeated_approvals_and_a_lost…`, `an_upgraded_storefront…` | BJ, same names |
| A withdrawal during the route's derivation | KR `a_withdrawal_during_the_derivation_records_nothing` | the same kit test |
| Two writers on independent connections, each order | KS `an_approval_holding_the_write…`, `a_withdrawal_holding_the_write…` | the same kit tests |
| Signed before a withdrawal, first run after it | VR `a_request_signed_before_a_withdrawal…` (the option never leaves); VR `an_approval_of_an_epoch_before_a_withdrawal…` (option returned, digest current) | BJ `a_request_signed_before_a_withdrawal…`; BJ `an_approval_of_an_epoch_before_a_withdrawal…` |
| An exact retry across epochs | VR `an_exact_retry_is_answered_its_recorded_outcome…` | BJ, same name |
| A missing and a malformed epoch | KR `a_request_naming_no_usable_epoch…` | the same kit test |
| The epoch printed by the preview and required by approve | VM `tests/unit/cli/test_publish_command.py`, `an_approval_without_an_epoch_sends_nothing`; VJ's preview helper | BJ `the_command_requires_the_epoch_and_runs_as_reported` |
| Stops after the narrowed write, after a registry accepted, and before a new listing's first send | VJ `a_stop_after_the_narrowed_write…`, `a_stop_around_a_new_listings_first_send…` | BJ, same names |
| An older send in flight while newer terms are stored | VA `a_sellers_resume_waits_its_turn_and_sends_the_stored_terms` | BA `a_resume_waiting_its_turn_sends_terms_stored_while_it_waited` |
| A lost first response, paused and not | VJ `repeated_approvals_and_a_lost…`; VA `a_withheld_listing_is_maintained_locally…[unknown-outcome]` | BJ, same name; BA `a_paused_listing_whose_registry_outcome_is_unknown…` |
| One of two registries behind | VJ `a_registry_down_through_a_change…` | BJ, same name |
| No accepted payload, and an earlier release's | KSend `a_record_without_the_current_payload_is_resent_once` | the same kit test |
| A close racing a publication | VJ `a_close_racing_a_publication…` | BJ, same name |
| Nothing sent: matching, closed, withheld, automatic | KSend `nothing_is_sent…`, `no_terms_are_resent…` | the same kit tests |
| Nothing sent: held | VA's hold tests, run through the cycle | BA `an_unknown_mechanism_holds_a_pending_change…` |
| An emptied and a deleted list close at once, an unknown mechanism beside; reopen on a fresh approval (59 F9) | VA `removing_every_choice_closes_until_a_fresh_approval` | BA `a_removal_closes_without_approval`, `a_listing_closed_for_a_removal_returns_only…` |
| A partial removal waits | VA `a_partial_removal_awaits_approval` | BA `a_partial_removal_waits_for_approval` |
| Closing nothing: projection not held, unreadable override, malformed hint, uncompilable clause, disabled mechanism | VA `a_projection_not_held…`, `an_override_nobody_can_read…`, `what_cannot_be_read…`, `a_clause_naming_a_disabled_mechanism…` | BA `a_stored_listing_whose_site_is_not_held…`, `an_override_nobody_can_read…`, `a_source_nobody_can_read…`, `a_clause_that_cannot_be_compiled…`, `clauses_naming_only_a_disabled_mechanism…` |
| An accepted rental serviced and ended after the close | VJ `a_deal_is_delivered_serviced_and_ended…` | BJ, same name |
| Each VM reopen path after a no-option close, beside a withdrawal, with the control (59 F1) | VA `a_marked_key_is_left_closed_outside_the_cycle`, `a_withdrawal_waits_for_a_reopen…`, `a_reopen_waits_for_a_withdrawal…`, `capacity_coming_back_reopens…`; the no-option close is its mark, written through the store | none: bare metal reopens nothing outside the cycle and the seller's resume |
| An unused and a used chain failing (59 F2) | VA `a_chain_no_option_settles_on…`; VM `test_publication_approval_hook.py`, `readiness_is_judged_per_listing` | none: its hook already judged the listing's clauses |
| Published-then-paused, never-published and uncertain listings through close and return (59 F3) | VA `a_paused_listing_a_registry_accepted_follows_its_source`, `a_withheld_listing_is_maintained_locally…` | none: bare metal withholds nothing |
| Stored row and both registries after a refresh meeting a new identity field (59 F6) | not this side | `test_publication_cycle.py` `a_rate_change_adds_no_identity_field…` (automatic); BA `an_approved_rate_change_adds_no_identity_field` |
| Both routes under an unread registry, with a real no-option control (59 F7) | VJ `the_approval_routes_name_the_unread_registry…`; VR `a_listing_with_no_option_left_is_refused…` | BJ `the_routes_name_the_unread_registry…`; BH `a_listing_with_no_option_to_derive…` |
| A held key with no candidate, an unknown key, a failed site (59 F8) | VR `a_listing_with_no_candidate_is_refused…`, `a_key_nothing_derives…`, `a_failed_site_is_listed…` | BH, the same cases |
| The combined journey (59 F11) | VJ `a_deal_is_delivered_serviced_and_ended…` | BJ, same name |
| Start refused unmigrated, then started (59 F12) | VM `test_publication_approval_startup.py` `a_database_from_before_approval…` | `test_migrate_command.py` `the_application_refuses_a_database_from_before_approval…` |
| The typed mode in both modes (59 F13) | VM `test_lifecycle_status.py` | `test_http_system.py` |
| A close and a removal commit while a send is held (81 F1) | VA `a_close_and_a_removal_commit_while_a_send_is_held` | BA `a_sellers_close_commits…`, `a_removal_closes_while_a_send_is_held` |
| No lock held across a request or a wait for a turn | the held-send tests; KL `a_turn_under_a_state_lock_is_refused…` | the same |
| Recovery from a stop after the mark (81 F1, 90 F3) | VA `an_interrupted_close_completes…`; KS `a_stop_after_the_mark…` | BA `a_marked_open_listing_closes_at_the_next_cycle` |
| The migration over each legacy state, run twice; the earlier image refusing (81 F2) | KAcc `only_published_records_without_a_payload_are_copied`; `test_migration_chain.py` `the_publication_acceptance_record_joins_the_chain` | the same |
| A paused legacy listing whose resend gets no answer (81 F2) | VA `a_legacy_acceptance_outlives_a_resend_with_no_answer` | BA `a_paused_listing_whose_registry_outcome_is_unknown…[legacy-*]` |
| A failed record stays withheld; convergence sends a withheld listing no republish (81 F3) | VA `…maintained_locally…[legacy-failed]`; KC `a_withheld_listing_is_sent_its_close_and_nothing_else` | none: bare metal withholds nothing |
| A real publish's payload compares equal; a changed rate or option differs (81 F4) | VJ `a_registry_down…`; KSend `a_changed_rate_or_option_differs…` | BJ, same name; the same kit test |
| A paused unknown-outcome listing's resume sends the permitted terms only (81 F5) | VP `a_resume_withdraws_a_ruled_out_option…`, `a_resume_meeting_a_removal…` | BP `a_resume_narrows…`, `a_removal_refuses_the_resume…`; BA `a_paused_listing_whose_registry_outcome_is_unknown…[*-resume]` |
| Acceptance refused after a close, narrowing and removal, each order of a withdrawal | VP `a_closed_listing_refuses…`, `a_ruling_out_no_cycle_has_applied_refuses`, `a_proven_removal_no_cycle_has_applied_refuses`, `a_withdrawal_waits_until…`, `an_acceptance_waits_for_a_withdrawal…` | BP, same names |
| Held and pending accept, another gate refusing, a rental unaffected (D15) | VP `a_hold_or_pending_change_refuses_nothing`, `an_unreadable_declaration_is_left_to_the_source_check`, `an_accepted_rental_outlives…` | BP, same names |
| Resume and reopen send no withdrawn terms | VP's resume tests, `a_reopen_decided_before_a_withdrawal…` | BP, same names |
| Wrong-shaped `pricing`, `.gpu`, `.gpu.<model>` close nothing (D4) | VA `what_cannot_be_read_closes_nothing`; VC `a_candidate_and_its_stored_listing_answer_alike` | BA `a_source_nobody_can_read_closes_nothing` |
| The proof and a cycle agreeing, with no site or registry call (90 F1) | VC `a_candidate_and_its_stored_listing_answer_alike`; the unreadable source is shown by each alone: VC `an_unreadable_override_of_a_disabled_pool…`, VA `an_override_nobody_can_read…` | BA's removal and unreadable-source tests |
| A repriced option refused on each path (90 F2) | VP `a_repriced_option_refuses`; at the opening, VP `an_opening_on_terms_since_changed…[repriced]` | at the opening only: BP `a_selection_repriced_while_its_opening_waits…`. A bare-metal thread is over an escrow entry and names no option |
| A changed token or release condition refused; each refusal final (90 F2) | VP `a_changed_escrow_entry_refuses`, `an_opening_on_terms_since_changed…` | BP, same names |
| A rate change alone accepts at the countered amount and pinned rate (90 F2) | VP `an_escrow_entrys_rate_alone_refuses_nothing` | BP, same name, which asserts the amount; a further counter's amount is the one it names |
| **A later round priced from the new escrow entry (90 F2)** | **none: behaviour is otherwise** | **none: behaviour is otherwise** |
| A reopen clears the mark, a local reopen of a withheld listing included (90 F3) | VP `a_seller_closed_listing_marked_closed…`; VA `a_withheld_listing_returns_from_a_removal…` | BA `a_listing_closed_for_a_removal_returns_only…` |

D14 asks for a later round priced from the new escrow entry, and D15 says one is. No thread
that can reach an agreement is priced so in either storefront. One VM thread is: opened with an
escrow proposal and no settlement selection, it is countered from the listing's entry as stored
at each round, so a changed rate moves it, and every acceptance of it, force-accept included, is
refused `settlement_mechanism_required`. That is released behaviour, seen by probe and pinned by
no test.

#### The owner's decision on the price basis

The owner keeps the existing negotiation price basis: a new listing rate is not applied to an
open negotiation and is applied to a new one; a deliberate counteroffer may name a different
amount through the existing controls, and acceptance honours it; VM's refusal of a thread whose
selected option was repriced stays. No behaviour changes and no negotiation feature is added.
D14's proof and D15's sentence are design text, so the change returns to design to reword them.

What each storefront does, shown in the `test_publication_permissions.py` files (application
integration):

| Behaviour | VM | Bare metal |
|---|---|---|
| A later round after the listing's rate changed keeps the opening's basis (a VM thread over a selection) | `an_open_negotiation_keeps_its_price_basis_and_an_explicit_amount`: the escrow entry's rate alone, the selected option unchanged | the same name, for the entry's rate alone and for an approved rate change |
| An amount above the basis that the buyer counters with and the seller takes, or that an administrator force-accepts, is the one agreed; a lower counter is countered | the same test | the same test |
| An approved rate change that reprices the selected option refuses the open thread, finally | `a_repriced_option_refuses` | does not arise: a thread is over an escrow entry and names no option. A selection repriced before its opening records is refused, `a_selection_repriced_while_its_opening_waits…` |
| A new negotiation is priced at the newly approved rate | `a_new_negotiation_is_priced_at_the_newly_approved_rate` | the same name |

For design, the wording these support:

- D15: a negotiation that can reach an agreement keeps the price basis it opened on. A
  listing's new rate applies to negotiations opened after it. An escrow entry's rate change
  alone refuses nothing; an amount the seller takes from a counter, or an administrator
  force-accepts, is the amount agreed. A VM thread whose selected option was repriced is
  refused. Design says how it treats the VM thread with no selection, described above.
- D14 (90 F2): in place of "with a later round priced from the new entry", a later round priced
  on the basis the negotiation opened on, and a new negotiation priced at the newly approved rate.

- Evidence with the price-basis tests: `change-workflow run pre-commit` passed `make test` (VM
  unit 1212 passed and 1 skipped, VM integration 998, bare-metal storefront 1005) and
  `make check-repository`. It did not report success: the strict OpenSpec validation could not
  run, the run's sandbox mounting the validator's package cache read-only. It passed on the
  previous commit, and no spec delta has changed since. A validation of this change is owed.
- End-to-end: no scenario runs operator mode; none is owed, as D14 settles.
- Evidence: `change-workflow run pre-commit` passes, `make validate-local` included. In it, the
  VM storefront's unit suite 1212 passed and 1 skipped, its integration suite 995 passed, and the
  bare-metal storefront's suite 1000 passed. The journeys are application integration;
  no test of this change is marked skip or an expected failure.
- Fresh-context check: found a vacuous last assertion in bare metal's earlier-epoch journey,
  close-race journeys that passed with send turns disabled, an upgrade journey comparing no
  registry terms from before it, signatures verified against the publisher the registry named,
  loose combined-journey assertions, a site double activating a lease with no end, and a harness
  leaving the registry's binding behind. Each is fixed. Declined: VM's harness patching
  `MultiRegistryClient` on `core_storefront`, the seam `publication_app` already uses.

## 6k. The seams a rate-only change is judged through

Delivers what both storefronts ask of the kits: one comparison of settlement options that
looks past a rate's number, one entry-level escrow match, an acceptance that says whether it
is its thread's opening, and a judgement of what the stored listing now offers (D15, D16;
112 F2, 120 F4; "Acceptance and resume respect current permissions"; "Acceptance is guarded at the negotiation
runtime's chokepoint"). Touches
`kit/policy`, `kit/negotiation-runtime` and `kit/capacity-publication`, and the one argument
each storefront's guard passes. No storefront's behaviour changes in this section. The three
kits already carry this change's one version bump, which `make check-version-bumps` confirms.

- [x] 6k.1 In `kit/policy/src/market_policy/scalar_policies.py`, beside the escrow-shape
  match, add one public function that, given the opening listing, the listing as it now
  stands and the opening's selection, returns the current option that is the opening
  option's counterpart, or none (D16 "Which option is the counterpart"). The current option
  of the same ID and mechanism is the counterpart. Otherwise options are compared with their
  `option_id`, each `price.rates[].value` and the same rates' `value` in
  `settlement.accepted_escrow` set aside, and a current option is the counterpart only where
  exactly one option of each listing has those terms; terms that cannot be read give none.
  It changes neither listing. Verify with unit tests in
  `kit/policy/tests/unit/test_settlement_option_counterpart.py`, exhaustively over the
  fields: each rate number alone, several rates at once and the mirrored escrow rate; each
  other field refused, among them mechanism, asset, a rate's field or unit, a rate added or
  removed, release condition, payee, setup amount, period and lifecycle terms; the exact ID
  kept beside a rate-only sibling; the selected one removed beside such a sibling; two such
  options both repriced, and one repriced with its sibling withdrawn; and unreadable options
  (112 F2, 120 F3).
- [x] 6k.2 In the same file, extract the entry-level escrow match as a public function: a
  named escrow contract, the first entry on the proposal's chain at that address, and that
  entry's literal fields. `match_escrow_shape` calls it, then applies its release-condition
  checks, every refusal reason kept (D15; 120 F4). An entry whose stated literal fields are
  no mapping is no match, refused `escrow_not_in_accepted_set`, where 6b.2 compared none.
  Verify in `kit/policy/tests/unit/test_escrow_shape_guard.py`: a repriced entry and a
  release-condition-only change match at the entry level; a changed token, an absent entry
  and a malformed one do not; the guard still answers as the full match does; and the
  existing cases pass unedited but for the malformed entry's reason.
- [x] 6k.3 In `kit/negotiation-runtime/src/market_negotiation_runtime/runtime.py`, have
  `Acceptance` state whether it is of its thread's opening, set where each of the four
  acceptances is built: true for an accepted opening alone (D16 "At acceptance"). Verify in
  `kit/negotiation-runtime/tests/unit/test_acceptance_guard.py` that the guard reads true on
  an opening and false on an accepted counter, a buyer's accept and a force-accept.
- [x] 6k.4 In `kit/capacity-publication/src/market_capacity_publication/permissions.py`, have
  `PublicationPermissions.accepting` take what the acceptance commits as a function of the
  stored listing, called once under the state lock on the listing it read, in place of a
  name fixed before it (D16 "At acceptance"); a listing that is absent, not open or marked is refused without
  calling it. Move both storefronts' guards to the new form with the answer they give today.
  Verify in `kit/capacity-publication/tests/unit/test_permissions.py`: the function is given
  the listing as stored under the lock, a change committed before the lock included; what it
  names is what is judged ruled out; and a function naming nothing refuses nothing on that
  ground.
- [x] 6k.5 Verification point: `make -C kit/policy test` and `make -C
  kit/negotiation-runtime test` (unit) and `make -C kit/capacity-publication test` (unit,
  library integration) pass; both storefronts' `test_publication_permissions.py`
  (application integration) pass unedited; and `change-workflow run pre-commit` reports no
  failure.
  End-to-end: every lane deal negotiates through the changed runtime with no guard; none is
  added or owed.

### 6k notes

- The seams: `settlement_option_counterpart(opening_listing, current_listing, selection)` and
  `match_accepted_escrow_entry(listing, proposal)` in `market_policy.scalar_policies`, the
  latter returning an `EscrowShapeMatch` with `match_escrow_shape`'s entry-level reasons;
  `Acceptance.is_opening`, a required field; `PublicationPermissions.accepting(...,
  commits=<function of the stored listing>)`.
- Where an ID is not kept, any option of either listing that cannot be read leaves no
  counterpart, since it could be one of the options of the same terms.
- Evidence (unit): `make -C kit/policy test` 153 passed, among them
  `test_settlement_option_counterpart.py` and `test_escrow_shape_guard.py`, whose malformed
  literal fields case now expects `escrow_not_in_accepted_set`; `make -C
  kit/negotiation-runtime test` 88 passed. `make -C kit/capacity-publication test` (unit,
  library integration) 346 passed. Both storefronts' `test_publication_permissions.py`
  (application integration) passed unedited, 75 each. `make check-version-bumps` passes.
- `change-workflow run pre-commit --base feat/improve-seller-quickstarts` passed the relock,
  the packaging check, every suite (`make test`) and every other check but history wording,
  on one phrase of `permissions.py`'s docstring; reworded, and `make check-repository`
  then passed. The suites were not run again after that docstring edit.
- Fresh-context check: nothing found.
- End-to-end: every lane deal negotiates through the changed runtime with no guard; none is
  added or owed.

## 6l. VM continues a negotiation at its opening's rates

Delivers D16 in the VM storefront, flat and family-priced, in both modes (112 F2–F4,
120 F2, F3; "Acceptance and resume respect current permissions", "The seller's reference amount is the selected option's rate",
"Rate-multiplier negotiation"). Touches `domains/vms/negotiation` and
`domains/vms/storefront`. `arkhai-vms-negotiation` takes its first bump of this change,
0.8.0, and the VM storefront's lower bound moves to it.

- [x] 6l.1 In `domains/vms/storefront/src/market_storefront/utils/migrations.py`, append a VM
  migration creating the opening-listing table empty: the negotiation's ID as its key, the
  listing record as JSON, and when it was written, as `bare_metal_opening_listings` has.
  In `utils/sqlite_client.py` add its write, which keeps the first record of a negotiation,
  and its read, returning the record or none. Write it in `persist_opening`
  (`negotiation_runtime.py`) with the opening's other records, from the record the opening
  was priced against, its registry-accepted rate structure included (D16 "How VM does it").
  Verify in `domains/vms/storefront/tests/integration/test_migration_chain.py`, from a floor
  database and from one at the chain's head before it: the table is created empty, no other
  row changes, and a rerun changes nothing; and with the store-open and chain tests passing.
- [x] 6l.2 In `domains/vms/negotiation/src/arkhai_vms_negotiation/amounts.py`, add the
  comparison of two rate structures with each entry's `rate` set aside: the same families,
  and each entry's asset and unit (D16 "What is rate-only"). Correct the docstring of
  `rate_structure_digest`, which says any change of a rate refuses a pinned negotiation.
  Verify with unit tests in
  `domains/vms/storefront/tests/unit/test_vm_multiplier.py`: one and several numbers changed;
  a family or an entry added or removed; an asset or unit changed; structure to flat and flat
  to structure; and an unreadable structure.
- [x] 6l.3 In `negotiation_runtime.py`, have `resolve_continuation` return one listing that
  every reader takes: the current listing with the opening's rates put back. The opening
  option stands in place of its counterpart (6k.1); for an escrow proposal naming no
  selection, the entry 6k.2 matches takes the opening entry's rates; and the opening's rate
  structure replaces the published one where they differ in numbers alone. Everything else
  stays the current listing's. `validate_continuation` must judge that listing and not put
  the published rates back over it, as its second call of `_as_last_published` would: it
  refuses `pinned_option_withdrawn` with no counterpart or no recorded opening,
  `rate_structure_changed_reopen` for a family-priced listing with no recorded opening or a
  structure changed beyond its numbers, and a divergence unless every configured registry's
  accepted structure is known and differs from the opening's in numbers alone. An opening is
  refused on divergence as today, and an exit is refused on none of these. Replies and the
  agreement carry the opening's option and rate-structure digest (D16 "How VM does it").
  In `domains/vms/storefront/tests/integration/test_sync_negotiation_seller_round_hook.py`, replace
  the tests asserting that a repricing and a converged divergence refuse an open thread, and
  prove there, over its real store: rates differing between registries in number alone; a
  structural divergence; an unknown accepted payload; a family added and removed; no
  recorded opening, flat and family-priced, refused at unchanged rates too; and exit in each.
  Replace `test_negotiate_controller.py`'s repriced-option refusal likewise.
- [x] 6l.4 In `services/publication_permissions.py`, have the guard match an opening's
  acceptance by option ID and mechanism, and any other by the counterpart, in the stored
  listing, of the recorded opening's option; name that counterpart's current ID to the
  judgement; and refuse `pinned_option_withdrawn` where there is none (D16 "At acceptance").
  The escrow match is unchanged. Verify in
  `domains/vms/storefront/tests/integration/test_publication_permissions.py` (application
  integration through the typed client), on the three paths of an open thread: a repriced
  option accepted; repriced and then ruled out before a cycle, refused; repriced after the
  continuation resolved and before the record, accepted; and, in `operator` mode, an option
  repriced while its opening is decided, refused. Replace `test_a_repriced_option_refuses`.
- [x] 6l.5 Prove the outcomes both storefronts share in the same file, in both modes, each
  change of rate made by the listing's ordinary publication, under the names 6m.3 uses (D14
  "It proves D16 last"):
  - an open negotiation's later round at its opening rate, after one change, after two, and
    after a change and a restart; a new negotiation at the new rate once it has taken
    effect, and, in `operator` mode, still at the old rate while the loops are held after
    its approval;
  - the new rate's amount named by the buyer and taken by the seller, another amount
    force-accepted, each recorded as named; and the buyer's accept of the seller's last
    counter, at that counter;
  - the selected option removed, refused at the next round, the accept and the force-accept,
    in both modes; the listing closed and an option ruled out but not republished, refused in
    `operator` mode; another option of other terms withdrawn beside a repriced one, refusing
    nothing; and a repriced option's rate-only sibling withdrawn, refused;
  - an accepted rental unchanged, delivered and ended after a later rate change.
- [x] 6l.6 Prove what VM has alone. In the same file: the selected option's payee, setup
  amount, asset, unit or lifecycle terms changed, each refused in both modes; the selected
  option removed beside one differing in rate alone, and two such options both repriced, each
  refused. Over a family-priced listing, in
  `domains/vms/storefront/tests/integration/test_buyer_selection_negotiation.py`: after a
  change of family rates, a counter and a force-accept naming a multiplier, asserting the
  recorded multiplier and the payment derived at the opening's rates; a shape revised after
  the change priced at the opening's rates; a family added or removed refused; and the
  accepted reply verified by the buyer's own check against the publication it opened on.
- [x] 6l.7 Verification point: `make -C domains/vms/storefront test` (unit, library
  integration, application integration through the typed client) and `make -C
  domains/vms/buyer test` pass, no test asserting the refusal of a rate-only change remains,
  and `change-workflow run pre-commit` reports no failure. Show with `change-workflow run
  test-before` that the shared cases of a repriced option fail without this section.
  End-to-end: the VM lane's deals negotiate over listings whose rates do not change, so they
  show the recorded opening changes no ordinary deal; none changes a rate during a
  negotiation, and none is owed (D14).

### 6l notes

- The opening record is `vm_opening_listings` (migration `20261202_001_vm_opening_listings`).
  `resolve_continuation` returns the listing at the opening's rates (`_at_opening_rates`);
  `validate_continuation` reads the stored listing and the registries' structures again to
  judge it. A thread with no recorded opening is refused by validation, not resolution, so
  it can be exited.
- `market_negotiation_runtime` calls validation before every round and acceptance, so a
  removed or otherwise changed option is now refused `pinned_option_withdrawn` on a buyer's
  accept and a force-accept too, where released code answered
  `settlement_selection_not_exact`.
- A VM opening may carry both a settlement selection and escrow fields; the guard then
  matches the counterpart and still holds the escrow entry, as before.
- `arkhai-vms-negotiation` is 0.8.0; the relock moved the VM buyer's, the e2e tests' and the
  buyer binary's locks with the storefront's.
- Evidence: `test_migration_chain.py` (library integration) from a floor database and from the
  previous head; the two comparisons exhaustively in `test_vm_multiplier.py` (unit) and 6k's
  counterpart tests; `test_sync_negotiation_seller_round_hook.py` (the runtime over its real
  store, no application) for divergence, structure changes and missing openings;
  `test_publication_permissions.py` and `test_buyer_selection_negotiation.py` (application
  integration through the typed client) for 6l.4 to 6l.6, in both modes where the case
  exists in both. Changes a publication cannot make (payee, setup amount, asset, unit,
  lifecycle) are written to the stored listing. The restart case restarts the storefront
  over its database.
- `change-workflow run test-before … test_publication_permissions.py --at` 6k's commit:
  64 failed, 94 passed, the shared repriced-option cases among the failures.
- `change-workflow run pre-commit --base feat/improve-seller-quickstarts` passed the relock,
  the packaging check and `make test` (VM storefront unit 1245 passed and 1 skipped,
  integration 1093 passed; VM buyer among the rest) and every check but history wording, on
  two phrases in comments; reworded, and `make check-repository` then passed. The suites
  were not run again after those comment edits.
- Fresh-context check: found no migration test, no escrow-thread-without-selection case,
  divergence proven for a counter alone, publication tests that never saw the listing
  change, and stale comments; each fixed. Declined: moving the sync hook's SQLite tests
  out of `tests/unit/`, which this section extends where 6l.3 names them. Its two stale
  locks were settled by the relock.
- Left for closeout: `negotiation-protocol`'s companion, the roadmap's repriced-continuation
  gap and the operator handbook's upgrade condition still describe the released behaviour
  (D16's destinations).
- End-to-end: the VM lane's deals negotiate over listings whose rates do not change, so
  they show the recorded opening changes no ordinary deal; none changes a rate during a
  negotiation, and none is owed (D14).

Round fixes after implementation review 130:

- 130 F2: VM `validate_continuation` also refuses `rate_structure_changed_reopen` where the
  registries agree on a structure differing from the opening's beyond rate numbers, so a
  change published between resolution and validation does not pass on the earlier read.
  Where they differ in rate numbers alone, the comparison is not made on the stored listing.
- 130 F3: `test_sync_negotiation_seller_round_hook.py` is now under the VM storefront's
  `tests/integration/` (library integration: the runtime over its real store, no
  application); 6l.2 named it under `tests/unit/` and now cites where it is. `test_selected_rate_servicing.py`,
  which takes its database fixture, moved with it. `unit/test_vm_multiplier.py` imports
  pure helpers from the moved module.
- Evidence: library integration, the moved suite, `test_vm_multiplier.py` and the
  selected-rate suite passed. Against `b788152e5` (`test-before`), the three
  changed-after-resolution refusals failed and their numbers-only controls passed.

## 6m. Bare metal refuses a removed escrow, and both storefronts end alike

Delivers bare metal's one check in either mode, the same named outcomes as 6l.5, and the
round's proof (D15 "Bare metal's removed entry, in either mode", D16, D14; 112 F1, 120 F2,
F4). Touches `domains/bare_metal/storefront`.

- [x] 6m.1 In
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/negotiation_runtime.py`,
  have `validate_continuation` hold the thread's pinned escrow proposal to the stored
  listing's accepted escrows by 6k.2's entry-level match, reading the listing as now stored
  and not the opening's record it prices from. Where none matches, the round, the buyer's
  accept or the force-accept is refused `pinned_option_withdrawn`, in either mode; an exit is
  not. It reads no rate, release condition or status, and rechecks no recorded agreement
  (D15). Verify in
  `domains/bare_metal/storefront/tests/integration/test_publication_permissions.py`
  (application integration through the typed client), in both modes and on the three paths:
  the entry removed, and its token replaced, refused; in `automatic` mode a changed release
  condition and a closed listing accepted as released; an exit taken; and a thread with no
  recorded opening priced from the current listing as released.
- [x] 6m.2 In `publication_permissions.py`, take the runtime's word for whether an acceptance
  is its opening, and match a selection as 6l.4 does: an opening by ID, and any other by the
  counterpart, though no bare-metal continuation carries a selection today (D16 "Callers").
  Verify that the existing repriced-while-it-waits case refuses, and with a unit case in
  `domains/bare_metal/storefront/tests/unit/test_publication_permissions_match.py` of the
  counterpart match.
- [x] 6m.3 Add 6l.5's cases to bare metal's `test_publication_permissions.py` under the same
  test names, in both modes, each rate changed by the listing's ordinary publication, the
  accepted escrow standing where VM has the selected option; a changed release condition is
  refused in `operator` mode. Keep the existing price-basis test only where it shows something
  these do not. Any outcome that differs from VM's is either a difference D15 or D16 states,
  named in the notes, or a defect fixed here.
- [x] 6m.4 Verification point, for the round (taking over 6j.4): `make -C
  domains/bare_metal/storefront test` and `make -C domains/vms/storefront test` pass (unit,
  library integration, application integration), no test of this change skipped or an
  expected failure; `change-workflow run pre-commit` reports no failure, the strict OpenSpec
  validation included; and every proof D14 lists for round 2, its additions from design
  reviews 81, 90, 112 and 120 included, is named in the notes with the test that shows it in
  each storefront, or why it does not arise there. Section 6j's table stands for what it
  names; this one replaces its rows on a repriced option, a rate change alone and a later
  round, and adds D16's.
  End-to-end: no scenario runs operator mode or changes a rate during a negotiation; both are
  proven here at application integration, as D14 settles, and none is owed. The
  `automatic`-mode scenarios sections 6a to 6l name cover the default, `e2e_bare_metal_deal`
  needing a real whole host no lane selects.

### 6m notes

- Bare metal's `validate_continuation` holds the thread's pinned escrow proposal to the stored
  listing by `match_accepted_escrow_entry`. The kit validates no exit, so an exit is not
  refused. `PINNED_OPTION_WITHDRAWN` is defined in `negotiation_runtime.py`, which
  `publication_permissions.py` imports, as in VM.
- Where bare metal's outcomes differ from VM's, each is one D15 or D16 states:
  - a repriced entry's rate-only sibling withdrawn refuses nothing: an accepted escrow entry
    has no identity a proposal names (D15), so the entry left on the same contract and token
    is the one held to. VM refuses it as its option's removal. The case is named
    `test_withdrawing_a_repriced_options_rate_only_sibling_refuses_nothing` for what it
    shows, unlike 6m.3's "same names";
  - a thread with no recorded opening is priced from the current listing (D16), where VM
    refuses it;
  - two entries differing in rate alone, both repriced, refuse nothing, for the same reason
    as the sibling; no case of its own;
  - a changed rate unit continues on the opening's rate and unit (D16 "The limit"), where
    VM refuses it; no case of its own;
  - a changed release condition is refused in `operator` mode alone (D15).
- `test_an_open_negotiation_keeps_its_price_basis_and_an_explicit_amount`,
  `test_a_new_negotiation_is_priced_at_the_newly_approved_rate` and
  `test_an_approved_escrow_rate_change_refuses_nothing` are replaced by the shared cases,
  which show that the opening's basis is kept and a named amount agreed; the buyer now
  names the new rate, and the administrator an amount between the two.
  `test_an_escrow_entrys_rate_alone_refuses_nothing` stays.
- Evidence: `test_publication_permissions.py` (application integration through the typed
  client) and `test_publication_permissions_match.py` (unit), 128 passed together.
  `change-workflow run test-before … test_publication_permissions.py --at` 6l's commit: a
  removed entry in `automatic` mode and a replaced token in both modes failed on all three
  paths. The other new cases pass there, bare metal having continued on its opening's
  record already.
- The application case of an option repriced while its opening is decided reprices a payment
  option's rate; the case beside it changes a contact option's other terms.

- `change-workflow run pre-commit --base feat/improve-seller-quickstarts` passed at this
  section's tree, `make test` and the strict OpenSpec validation included: bare-metal
  storefront 1058 passed; VM storefront unit 1245 passed and 1 skipped, integration 1093
  passed. The skip is no test of this change.
- Fresh-context check: found a comment claiming more than the continuation check does, a
  garbled test docstring, and rows of the table below that overstated their tests or left a
  difference unnamed; each fixed.
- End-to-end: no scenario runs operator mode or changes a rate during a negotiation; none is
  owed (D14). `automatic`-mode scenarios named by sections 6a to 6l cover the default;
  `e2e_bare_metal_deal` needs a real whole host no lane selects.

#### D14's round 2 proofs of a rate change, and their tests

Replaces the rows of section 6j's table on a repriced option, a rate change alone and a later
round. Names omit `test_`. VP and BP are the storefronts' integration
`test_publication_permissions.py`; VS the VM `test_buyer_selection_negotiation.py`; VH the VM
`unit/test_sync_negotiation_seller_round_hook.py`; VM the VM `unit/test_vm_multiplier.py`;
BU the bare-metal `unit/test_publication_permissions_match.py`; PC and PE `kit/policy`'s
`test_settlement_option_counterpart.py` and `test_escrow_shape_guard.py`.

| Proof | VM | Bare metal |
|---|---|---|
| A later round at the opening's rate, changed once, twice, and across a restart | VP `an_open_negotiation_keeps_its_opening_rate` | BP, same name |
| A new negotiation at the new rate once in effect; the old one while the loops are held after approval | VP `a_new_negotiation_is_priced_at_the_new_rate_once_it_takes_effect` | BP, same name |
| The new rate's amount named, a force-accepted amount, and the accept of the last counter | VP `the_amount_named_across_a_rate_change_is_the_one_agreed` | BP, same name |
| The selected option, or accepted entry, removed or its token replaced, in both modes | VP `a_removed_option_refuses_a_thread_opened_on_it`; `a_changed_escrow_entry_refuses[token]` (`operator`) | BP `a_removed_option_refuses…`, `a_replaced_token_refuses_a_thread_opened_on_the_entry` |
| Closed, ruled out and not republished, and (bare metal) a changed release condition, in `operator` mode | VP `a_repriced_thread_is_refused_what_no_cycle_has_applied` | BP, same name |
| An option of other terms withdrawn refuses nothing | VP `withdrawing_an_option_of_other_terms_refuses_nothing` | BP, same name |
| The rate-only sibling of a repriced selection withdrawn (120 F3) | VP `withdrawing_a_repriced_options_rate_only_sibling_refuses`; PC | accepted, above: BP `…_sibling_refuses_nothing` |
| The entry-level escrow match (120 F4) | PE | PE; BP's removal and token cases reach it |
| An accepted rental unchanged by a later rate change | VP `an_accepted_rental_is_unchanged_by_a_later_rate_change` | BP, same name |
| An option repriced while its opening is decided refused, in `operator` mode | VP `an_option_repriced_while_its_opening_is_decided_is_refused` | BP, same name; BU |
| A family-priced counter and force-accept by multiplier, a revised shape, a family added or removed, the accepted reply verified by the buyer | VS `a_family_rate_change_prices_an_open_negotiation_at_its_opening`, `a_family_added_or_removed_refuses…` | none: bare metal prices no family |
| The selected option removed beside a rate-only sibling, and two both repriced | VP `options_differing_in_rate_alone_cannot_be_told_apart` | differs, above: entries differing in rate alone are not told apart, and refuse nothing |
| Setup amount, payee, asset, unit or lifecycle changed | VP `an_option_changed_beyond_its_rate_refuses` | differs: a changed token is refused (BP `a_replaced_token…`); a unit continues (D16 "The limit"); the rest are terms of an option, which a bare-metal thread does not name |
| A repriced option then ruled out | VP `a_repriced_thread_is_refused…[ruled-out]` | BP, same name |
| Registries differing in numbers alone, and in structure | VH `a_published_repricing_continues…`, `registries_holding_different_rates…`, `…different_structures_refuse` | none: bare metal pins no rate structure |
| No recorded opening | VH `a_thread_with_no_recorded_opening_refuses_at_unchanged_rates` | BP `a_thread_with_no_recorded_opening_is_priced_from_the_current_listing` (D16) |
| The opening-record migration | `test_migration_chain.py` | none: bare metal's record predates this change |
| Which changes are rate-only, exhaustively | PC; VM `a_rate_structure_differs_in_numbers_alone` | PC |

Round fix after implementation review 130:

- 130 F1: in `operator` mode both storefronts' seller reopen reads the key's closed mark
  in the state-lock hold that reopens, and clears the pause in it (the kit reopen's
  `admitted` and `written`). A refused reopen applies the close then due and is refused as
  closed by reconciliation.
- Evidence: application integration through the typed client, one ordered case in each
  storefront's `test_publication_permissions.py`. Against `b788152e5` (`test-before`) that
  case failed in each, and the files' other cases passed.
- Checks on the round fixes (130 F1 to F3): `change-workflow run pre-commit` on the fix tree
  passed `dist-clean`, `check-packaging` and `test` (`make validate-local`, every suite) and
  the strict OpenSpec validation, and failed `check-repository` on one citation of the moved
  suite's old path, in 6l.2; with the citation corrected, `make check-repository` passed. A
  fresh-context check found no correctness defect. Fixed from it: the selected-rate suite,
  database-backed and touched, moved to `tests/integration/`. Declined: a shared kit
  predicate for the two storefronts' mark reading, three lines each over the kit's own
  store; and moving `unit/test_vm_multiplier.py`'s pure helpers out of the module it now
  imports from `tests/integration/`.

## 7. The charts' seller examples and the operator handbook

Configures operator mode for new self-service storefronts in the charts' seller
production examples and documents the commands for operators (D1, D10). Touches
`helm/charts`, `helm/Chart.yaml` and `docs/operator-handbook.md`.

Replanned against the reviewed design: the previewed epoch, removal, what acceptance and
resume recheck, what a rate-only change does to an open negotiation, and the check before a
VM storefront is upgraded are part of what an operator is told.

- [x] 7.1 Set `publication_approval = "operator"` in the `capacity` section of
  `helm/charts/storefront/examples/production-values.yaml` and
  `helm/charts/bare-metal-storefront/examples/production-values.yaml`, with a comment
  saying a hosted storefront publishing for sellers who hold no credential leaves it
  `automatic` (D1). Verify with assertions in
  `helm/charts/storefront/tests/test_render.py` and
  `helm/charts/bare-metal-storefront/tests/test_render.py` that each example renders the
  key into the storefront's configuration and passes the values schema, and with
  `make -C helm test-render`. The examples are packaged with their charts, so
  `helm/charts/storefront/Chart.yaml` takes its version step and the umbrella's dependency
  entry with it; the bare-metal chart and the umbrella already have theirs from 4.4.
- [x] 7.2 Document previewing and approving publication in `docs/operator-handbook.md`,
  "Administering a storefront from an operator's machine": the mode and its default, the
  preview's awaiting entries, `publish approve` and `publish approvals` for both
  storefronts, `--epoch` and why the preview's command is run as printed, each refusal
  code and reason and what to do about it, `withdrawn_during_approval` and
  `no_candidate_derived` among them, that an approval waits for a
  stepped cycle or a resume while the loops are held, that a held candidate cannot be
  approved until its mechanism or registry answers, and that a new listing is kept private
  by the mode and not by the lifecycle pause (D10). Document beside it what an operator
  meets in `operator` mode: a seller who removes every settlement choice closes the listing,
  which returns only on a fresh approval, while input that cannot be read holds it (D4,
  D8); an open negotiation on a closed listing or a withdrawn option is refused, and accepted
  rentals continue (D15); switching the mode on resends each listing
  whose recorded payload is missing or differs, once (D9); a paused listing whose first
  publication got no answer may show older terms at a registry until its resume (D7); and
  an upgrade is rolled back by restoring the backup taken before it. Document, in either
  mode, that a changed rate applies to negotiations opened after it and an open one keeps the
  rates it opened on, so a seller who raises a rate can be held to the old one until that
  negotiation ends; that repricing options differing in rate alone ends the VM negotiations
  open on them; and that removing a bare-metal accepted escrow refuses the negotiations
  open on it (D15, D16). Document in "Upgrading from marketplace 0.5.0" the fail-closed check
  of D16, for every VM storefront database being
  upgraded (120 F1): pause, let open negotiations end, stop the storefront, take a
  consistent backup, query it for negotiations with no terminal state, and upgrade only
  on a successful result of zero, else start the old image again and hold that rollout;
  run the stated query against a migrated-from database to confirm it reads it. Verify that every
  command and flag it names matches `--help` of the commands as implemented, and with
  `make check-doc-citations CHANGE=retain-compute-publication-approval`.
- [x] 7.3 Verification point: the chart render tests pass (`make -C helm test-render`),
  and `change-workflow run pre-commit` reports no failure.
  End-to-end: the `helm` evidence kind renders and deploys the default charts, which keep
  `automatic`; no scenario renders the production examples' operator mode, and none is
  owed.

### 7 notes

- 7.1: both production examples set `operator`. The VM chart is 0.7.0 with the umbrella's
  entry; the merge of the landing branch reconciles it (8.1). `make -C helm test-render`
  (static configuration) passed with both storefront interpreters, so each example also
  passed its storefront's own startup check. The two new assertions failed against the
  examples as they stood (`KeyError: publication_approval`, run over an archive of `HEAD`).
- 7.2: operator handbook, "Approving what a storefront publishes" and, under "Upgrading
  from marketplace 0.5.0", "No negotiation open on a VM storefront". Command names and
  flags checked against both CLIs' `--help`; `make check-doc-citations` passed. The count
  query ran against an in-memory database built by `marketplace-v0.5.0`'s core baseline
  and later core migrations: 0 empty, 1 with one open and one ended thread.
- The upgrade check states more than D16 names, as the code requires: the trading pause is
  process-local, so it is applied again after a restart and nothing is resumed after the
  upgrade; the watchdog abandons idle threads; and the pause, list and exit requests have
  no CLI command. D16's order and its pass condition are unchanged.
- 7.3: `change-workflow run pre-commit --base feat/improve-seller-quickstarts` passed:
  `make lock` (no change), `make validate-local` (every suite) and the repository and
  OpenSpec checks. End-to-end line confirmed: the `helm` kind deploys the default charts,
  no scenario renders the production examples' operator mode, and none is owed.
- A fresh-context check found the pause, withheld-listing and VM values-path errors in the
  first handbook draft, all fixed. Declined: a patch step for the VM chart, since 8.1
  states this change's VM chart at 0.7.0.
- For section 8: `docs/seller-quickstart.md` says the global pause is durably persisted,
  which is false (`market-composition`, "The trading pause is one process-local kit
  mechanism"). Not edited, since the quickstarts wait on 8.1.

## 8. The seller quickstarts

Replaces both quickstarts' pause-based recipe with preview and approve, after #427 lands
(D5). Touches `docs/seller-quickstart.md` and `docs/bare-metal-seller-quickstart.md`.

- [ ] 8.1 Before editing, fetch the landing branch and check whether #427 has landed on
  it. If it has, merge the landing branch into this branch. If it has not, stop and ask
  the owner whether to wait for it or to edit the guides as they stand on this branch
  (D5; 09 F5). No earlier section merges it. Whichever merge comes first, this one or the
  change's own merge step, reconciles versions with what the landing branch has published
  since, though Git reports no conflict: read each package and chart this change bumped at
  the merge base, on the landing branch and here (`make check-version-bumps`,
  `make check-release-versions`), and where both moved from one version, bump this change's
  above the landing branch's, once, with every exact pin, lower bound and subchart entry on
  it, then `make lock` and `make helm-values-schema`. Known at `813a6d17`: the umbrella
  chart is 0.10.0, and the bare-metal and VM storefront charts 0.7.0, on both sides with
  other contents, so each is bumped again; `core/registry` is 0.11.0 there, which only this
  change's test locks follow; and `arkhai-core-storefront`, `arkhai-core-storefront-client`,
  `arkhai-kit-resource-pools-contracts`, `arkhai-kit-policy`,
  `arkhai-kit-negotiation-runtime`, `arkhai-vms-negotiation`, the publication and settlement
  kits and the storefronts
  had not moved. The packaging checks and every suite pass on the merged tree.
- [ ] 8.2 In both quickstarts, set `publication_approval = "operator"` in the storefront
  configuration they write, and replace the recipe that keeps a first or changed listing
  private through the lifecycle pause — pausing every loop, stepping the site-projection
  loop, the dry run, resuming, and pausing again after a restart — with the preview's
  awaiting entries and the `publish approve` command it prints, `--epoch` included,
  among them in the restart and recovery section,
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
  `kit/settlement-runtime`, `kit/resource-pools-contracts`, `kit/policy`,
  `kit/negotiation-runtime`, `core/storefront`, `core/storefront-client`, `domains/vms` and
  `domains/bare_metal` sit at module level; one that should move returns the change to
  implementation.
- [ ] 9.3 Documentation compliance: re-check D1–D16 against `openspec/README.md`,
  "Documentation placement", and `AGENTS.md`, "Documentation placement", and confirm the
  operator handbook, the quickstarts and every document promotion writes describe the
  current state with no wording relative to the change.
- [ ] 9.4 Narrative compression: shorten completed-task notes in this file to final
  behaviour, material validation evidence, deferred work and destinations, moving any
  rationale not yet in `design.md` there first.
- [ ] 9.5 Roadmap currency: remove from `docs/development/ROADMAP.md` the unowned gap row
  saying a repriced option ends a VM negotiation that bare metal would continue, which D16
  closes. Its remaining difference, that VM resolves a continuation against the current
  listing and bare metal against its opening's for terms other than the rate, is stated in
  the negotiation-protocol companion (9.9). No goal names this change; record both
  dispositions in the design-promotion record.
- [ ] 9.6 Campaign index currency: update this change's row in
  `openspec/changes/README.md` ("Changes with no campaign") to its closeout status and
  notes, run `make check-change-index`, and record the update in the design-promotion
  record. Narrow the unowned gap row on what a listing pause means for publication to
  what stays open, whether pausing should withdraw a published listing, since how a
  published paused listing follows its source is settled (81 F6). Narrow the row on
  `automatic` mode's acceptance of a negotiation opened before its listing closed: bare metal
  refuses one whose accepted escrow entry was removed (D15).
- [ ] 9.7 Packaging: run `make check-packaging`, then
  `make check-architecture-change CHANGE=retain-compute-publication-approval`, resolving
  every failure; the change touches no `.agents/`, `.claude/` or `.codex/` path, so
  `make check-agent-skills` is not owed.
- [ ] 9.8 End-to-end pipeline: record the pipeline run the latest passing validation
  gathered, its result, and the scenarios that exercise the change's default-mode
  publication (`e2e_listing_shapes`, `e2e_compute_dynamic_listings`, `multi_registry`,
  `storefront`, `e2e_bare_metal_deal`), noting that operator mode is proven at
  application integration (sections 2–6 and 6c–6m). Record every named scenario with its real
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
    the name; the previewed epoch an approval names and why it is no part of the digest;
    and D15: what acceptance and resume recheck, what a proposal matches, and that
    `automatic` mode rechecks neither); "Autonomous publication" (D1's hosted topology,
    D7's paused-listing refresh and which paused listings are withheld, D11's awaiting
    entries); "Registry convergence" (D9: accepted payloads compared through the send's own
    builder, the send turn and the state lock and their order, records written before a
    send, and the limit that a registry orders no publications); "Listing identity" (D2's
    shared definition of a term of sale); "Holding or closing a listing the storefront
    cannot fully derive" (D4, with what proves a seller removed every settlement choice); "Durable seller close" (D8);
  - `openspec/specs/market-composition/architecture.md`, "Storefront composition kit"
    (D6, and D9's locks and judgement as the publication kit's), and "Negotiation runtime
    composition" (D15: the optional acceptance guard and what it is held around; D16: that it
    is told whether an acceptance is its thread's opening);
  - `openspec/specs/negotiation-protocol/architecture.md` (D16): "The rates a negotiation is
    held to", rewritten for the opening's rates kept through a rate-only change, which option
    is the counterpart, why the seller is held to them, and registries differing in numbers
    alone; "Current limits", its rows on the stored listing and on divergent registries
    corrected, with a rate's changed unit and options differing in rate alone added; and
    "Persistence, continuation, and recovery", the recorded opening listing and what each
    storefront reads from it;
  - `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup": the two kit
    migrations both compute chains append, and the VM opening-listing table, in that
    section's list of the migrations after the v0.3.0 baseline (D3, D7, D16);
  - `docs/release-handbook.md`, "Compatibility to retire": a row for the retained legacy
    acceptances and the reading of a `published` record with no payload as an acceptance, at
    that table's usual term, as `docs/guidance/engineering/retiring-compatibility.md`,
    "Every path is added with its retirement", requires; a deployment still holding such a
    record then finds its paused listing withheld until its seller resumes it (D7);
  - `docs/guidance/engineering/configuration.md`, a new section stating that a new key
    defaults to the behaviour the last release shipped (D1's principle);
  - the operator handbook (section 7) and the quickstarts (section 8) as written;
  - `openspec/specs/storefront-publication/spec.md`,
    `openspec/specs/market-composition/spec.md` and
    `openspec/specs/negotiation-protocol/spec.md` by the archive's merge of the deltas
    (D1–D4, D6–D11, D15, D16), with each specification's "Evidence" naming the suites that
    prove what they add. None of the three capabilities has an `index.md`, and no capability or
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
  retain-compute-publication-approval -y`, merging the three deltas; correct any link it
  reports; then read `openspec/specs/storefront-publication/spec.md`,
  `openspec/specs/market-composition/spec.md` and
  `openspec/specs/negotiation-protocol/spec.md` against the shipped code and fix there any
  text that says less than, or other than, it.
