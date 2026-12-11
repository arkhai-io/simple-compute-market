# Tasks

Each section bumps the version of every package it changes, once per change, as
[`package-versions.md`, "A version changes when its contents change"](../../../../docs/guidance/repository/package-versions.md#a-version-changes-when-its-contents-change)
asks; `make check-version-bumps`, which `change-workflow run pre-commit` runs, holds it.
A package that consumes a changed package raises its lower bound to the new version
where it uses what changed, and the dependents are relocked.

## 1. The pool's unconfirmed-funding tag

Delivers the `unconfirmed_funding_seconds` pool policy tag, its one shared validation and
its typed read from a projected pool (D9, D13). Implements `resource-pool-management`'s
added "A pool states its unconfirmed-funding bound or none". Touches
`kit/resource-pools-contracts` (`hints.py`, `pools.py`, `site_declarations.py`,
`__init__.py`), `kit/resource-pools` (`service.py`) and the provisioning service's
integration tests.

- [x] 1.1 In `kit/resource-pools-contracts/src/market_resource_pools_contracts/hints.py`,
  add `UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG = "unconfirmed_funding_seconds"` and
  `validate_unconfirmed_funding(policy_tags)` beside `validate_delivery_deadline`: absent
  and the string `none` pass, a positive whole number of seconds passes, and zero, a
  negative, `null`, a fraction, a boolean and any other string are refused with a
  problem naming the tag (D13). Join it to `_require_valid_policy_tags` in `pools.py`,
  so `PoolCreate`, `PoolUpdate` and every typed pool write refuse it. Add the projected
  read beside `projected_delivery_deadline` in `site_declarations.py`: a projected pool's
  `pool_metadata.policy_tags` read as a number, as none for `none` or nothing, and an
  unreadable value raised as a typed error the caller reports as unavailable (D13's
  three answers). Export the tag, the check and the read. Verify with unit tests in
  `kit/resource-pools-contracts/tests/unit/test_hints.py` and
  `test_site_declarations.py`: each accepted and refused value, the pool models refusing
  a refused value on create and update, and the projected read's three answers,
  including a pool whose metadata carries no policy tags (the delta's scenarios "A pool
  states a number", "A pool states nothing", "A pool states none", "A malformed value is
  written").
  Done: `UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG`, `NO_UNCONFIRMED_FUNDING_BOUND` and
  `validate_unconfirmed_funding` in `hints.py`, joined to `_require_valid_policy_tags`;
  `projected_unconfirmed_funding` and `UnreadableUnconfirmedFunding` in
  `site_declarations.py`, reading `pool_metadata.policy_tags` as the site projects them;
  all exported. Unit: `test_hints.py`, `test_pool_models.py` and
  `test_site_declarations.py` — every accepted and refused form, and the projected
  read's three answers. `arkhai-kit-resource-pools-contracts` 0.5.0 → 0.6.0.
- [x] 1.2 In `kit/resource-pools/src/market_resource_pools/service.py`, report a refused
  value in `validate_pools` and refuse it in `import_pools` with its own problem code,
  `invalid_unconfirmed_funding`, at
  `pools[N].policy_tags.unconfirmed_funding_seconds`, as `invalid_delivery_deadline` is
  reported (D13: every surface that persists a pool's tags). Verify with library
  integration in `kit/resource-pools/tests/integration/test_resource_pool_service.py`,
  beside the delivery-deadline cases: each refused value through a patch, a replace and
  a document import leaves the stored pool unchanged; `none`, a number and nothing are
  stored as written.
  Done: `validate_pools` and `import_pools` report `invalid_unconfirmed_funding` at
  `pools[N].policy_tags.unconfirmed_funding_seconds`. Library integration,
  `TestUnconfirmedFundingOnEveryWriteSurface` in `test_resource_pool_service.py`;
  `test-before` at the round's base fails the import case. `arkhai-kit-resource-pools`
  0.11.0 → 0.12.0, its contracts floor 0.6.0.
- [x] 1.3 Prove the refused write in the running site: in
  `provisioning/compute/service/tests/integration/test_pools_api.py`, through the typed
  provisioning client, a create, an update and an import carrying a malformed
  `unconfirmed_funding_seconds` are refused with the rejection status and leave the
  stored pool unchanged, and a pool stating 900 or `none` is stored and its projection
  carries the tag verbatim in its policy tags (status and stored state only, as
  `resource-pool-management`'s `testing.md` asks). Application integration.
  Done, application integration through the typed provisioning client:
  `TestUnconfirmedFundingThroughAdminApi` in `test_pools_api.py` — a create and a patch
  refused 422, an import refused 400, the stored pool unchanged; 900 and `none` stored
  as written. The projection's verbatim tag is asserted in `test_capacity_api.py`, which
  owns the capacity fixture a projected pool needs. The provisioning service 0.30.0 →
  0.30.1, its floors raised to contracts 0.6.0 and resource-pools 0.12.0.
- [x] 1.4 Verify the section: `make -C kit/resource-pools-contracts test`,
  `make -C kit/resource-pools test`, the provisioning service's integration suite, and
  `change-workflow run pre-commit end-delivery-when-funding-runs-out` passing.
  End-to-end: no scenario writes the tag until sections 9 and 10 state it on the lanes'
  pools, in `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`; no deployed
  scenario is owed for the refused write, a single-authority transaction
  (`resource-pool-management`'s `testing.md`).
  Done: the three suites pass, and `change-workflow run pre-commit` passed. End-to-end:
  sections 9 and 10's rows state the tag; none is owed for the refused write. No `Owed
  by validation:` line.

## 2. The family's classification of terminal settlement outcomes

Delivers the compute family's rule for which Alkahest terminal outcomes end delivery and
how each is classified (D4, D14, D15). Implements, in part, `deal-lifecycle`'s added
"Terminal settlement reaches end service through one step in both compute domains".
Touches `domains/compute` (`src/arkhai_compute/end_classification.py`).

- [x] 2.1 In `domains/compute/src/arkhai_compute/end_classification.py`, add a classifier
  beside `classify_payment_stop` taking a terminal outcome, the instant the storefront
  observed it and the Agreement's end, and answering either that the outcome ends
  nothing or the classification of the end it ends: `expired`, `reclaimed` and `failed`
  end delivery, classified as `classify_payment_stop` classifies a `terms` stop — at or
  after the Agreement's end the term end, before it exhaustion, both lawful (D14, D15);
  `collected`, `manual_required` and any other string end nothing. It reads no record:
  the record's own collection or reclaim is the kit's step's to read first (section 5).
  Verify with unit tests in `domains/compute/tests/test_end_classification.py`: each of
  the five outcomes before, at and after the Agreement's end, the generic `terminal`,
  `ready` and an unknown string ending nothing, and a `failed` before the end classified
  exhaustion, never the term end.
  Done: `classify_terminal_settlement(outcome, *, at, term_end) -> str | None`,
  classifying `expired`, `reclaimed` and `failed` through `classify_payment_stop` as a
  `terms` stop, so the two cannot diverge, and answering `None` for anything else. Unit,
  `test_end_classification.py`. `arkhai-compute` 0.4.0 → 0.5.0.
- [x] 2.2 Verify the section: `make -C domains/compute test` and `change-workflow run
  pre-commit end-delivery-when-funding-runs-out` passing. End-to-end: none; no lane can
  make an Alkahest escrow fail, so no row is owed (the design's "Verification"), and the
  composed step is proven at application integration in sections 7 and 8.
  Done: both pass. End-to-end: none; no lane makes an Alkahest escrow fail. No `Owed by
  validation:` line.

## 3. The delivery record's bound and the echo's link in the end journal

Delivers the captured or unresolved bound on the kit's delivery record, its freeze, and
the controlling link `resolve_correction` writes for an echo (D10, D13). Implements
`deal-lifecycle`'s modified "Pending correction resolves in the same journal" and the
record half of the added "A funded instant no read confirms ends delivery at its pool's
bound". Touches `kit/deal-servicing` (`src/market_deal_servicing/journal.py`).

- [x] 3.1 In `journal.py`, give `DeliveryRecord` an optional field for the unconfirmed
  bound inside its JSON record, holding a positive number of seconds, none, or
  unresolved with the pool's `site_id` and `pool_id`; a record without it, as a 0.4.0
  storefront wrote it, reads as none (D13's table). `EndSession.register` keeps the
  bound of the deal's first registration: a later registration neither changes it nor
  is refused for differing in it, while the fields it compares today still refuse a
  change. Add a freeze operation that, inside the caller's transaction, replaces an
  unresolved bound with a number or none under the record's revision, refusing a stale
  revision and leaving a resolved bound as it is, so a concurrent answer cannot
  overwrite the first (D13, 14 F1). Verify with library integration in a new
  `test_unconfirmed_funding.py` in `kit/deal-servicing/tests/integration/`: a record written
  without the field reads none; a second registration carrying another bound or another
  pool leaves the first; a freeze resolves an unresolved bound once, a second freeze and
  a stale revision change nothing; a number or none is never replaced (the delta's
  scenarios "A deal registered before the bound existed" and "The pool's bound changes
  after registration", at the record).
  Done: `UnresolvedFundingBound(site_id, pool_id)` and
  `DeliveryRecord.unconfirmed_funding_seconds: PositiveInt | UnresolvedFundingBound |
  None`, `None` being both none and an absent field; `register` keeps the first
  registration's bound by construction; `freeze_unconfirmed_funding(negotiation_id,
  bound, *, expected_revision)`. Library integration, the record half of
  `test_unconfirmed_funding.py`. A new record's JSON carries the key, which a 0.4.0
  reader refuses, so a rollback restores the backup (D13). `arkhai-kit-deal-servicing`
  0.5.0 → 0.6.0.
- [x] 3.2 In `journal.py`, make `resolve_correction` write the verified
  `controlling_source_ref` onto the stored request in the same transaction as the
  classification when it resolves a slot as an echo, changing nothing else of the
  request; admit a repeated resolution naming the same link and classification as a
  no-op, and refuse one naming another link as a changed classification is refused
  (D10, 07 F1). Confirm `selected_end` then leaves the echo out, a stop effective at
  exactly the echo's instant being selected though the echo's source identity sorts
  first. Verify with library integration in
  `kit/deal-servicing/tests/integration/test_correction_adoption.py` and
  `test_echo_selection.py`: the delta's scenarios "Evidence arrives after a pending end"
  and "An echo at the same instant as the stop it echoes"; a repeated equal resolution;
  a resolution naming another link refused with the request unchanged; a controlling
  end still pending refused as today (`_validate_controlling`); and a site-report
  correction through the same operation behaving as before.
  Done: `resolve_correction` writes the link in the classification's update where the
  request names none, admits an equal repeat and refuses another link; `record_end`'s
  retry comparison ignores a link the request gained (design, "Implementation notes").
  Library integration: `test_correction_adoption.py` and `test_echo_selection.py`, which
  `test-before` at the round's base fails.
- [x] 3.3 Verify the section: `make -C kit/deal-servicing test` and `change-workflow run
  pre-commit end-delivery-when-funding-runs-out` passing. End-to-end: the echo's link is
  exercised by sections 9 and 10's first row in `e2e_vm_rate_servicing` and
  `e2e_bare_metal_rate_servicing`.
  Done: both pass. End-to-end: sections 9 and 10's first row. No `Owed by validation:`
  line.

## 4. The rule in the servicing cycle

Delivers the one rule ending a payments deal at its paid-through instant plus its pool's
bound when no verified read confirms that instant, the end's resolution both ways, and
the unresolved bound read again each cycle (D1, D2, D3, D5, D6, D7, D9, D10, D11, D12,
D13). Implements `deal-lifecycle`'s added "A funded instant no read confirms ends delivery
at its pool's bound" and "An end on an unconfirmed funded instant resolves on the
authority's later read", its modified "Each deal's servicing steps run in one kit-owned
order" and "End service keeps the earliest final request", and `settlement-servicing`'s
modified "Rate observations require verified authority state". Touches `kit/deal-servicing`
(`servicing.py`, `watch.py` where the saved view and read instant are read, `journal.py`).

- [x] 4.1 Give `ServicingCycle` a pool-bound reader, `(site_id, pool_id) → number | none |
  unavailable`, its default answering none, so the kit names no domain and reads no
  listing (D13, 14 F1). In local reconciliation (`reconcile`), which runs after the
  authorities are read, for a deal whose bound is unresolved call the reader inside the
  reconciliation's transaction and freeze the first number or none it answers
  (section 3); while it answers unavailable the deal is delivered as any other and the
  rule records nothing for it. Verify with library integration in
  `test_unconfirmed_funding.py`: a deal registered unresolved is delivered; a cycle
  whose reader answers 900 freezes it, and where the paid-through instant plus 900 has
  already passed unconfirmed the same cycle records the end at that instant plus 900
  (the delta's scenarios "The pool cannot be read at registration" and "A bound
  resolved after the instant plus N has passed"); a reader that raises is isolated as
  the step's failure and skips no other deal.
  Done: `ServicingCycle(pool_bound=...)`, a `PoolBoundReader` answering a number, `None`
  or `PoolBound.UNAVAILABLE`, defaulting to unavailable; `reconcile` freezes the first
  number or none it answers, and a reader that raises or answers malformed is logged
  while the rest of reconciliation runs (design, "Implementation notes"). Library
  integration, `test_unconfirmed_funding.py`.
- [x] 4.2 Add the rule to local reconciliation, run for every deal the cycle services
  whatever its class, with no storefront setting (D1, D3, D5). For a deal whose bound is
  a number N, read the latest verified view the watch saved, its `deadline` — the
  earliest of each rate part's end, funded instant, pending stop and final stop — and
  the deal's latest verified read instant (D12). Record a final request, its
  classification pending, once the storefront's clock is at or after the deadline plus
  N and no verified read made at or after the deadline has confirmed it — confirmed
  meaning a later funded instant or the mechanism's own end — at the deadline plus N,
  never the cycle's instant: source identity `funding-unconfirmed:<deadline>`, source
  `pool`, cause `funding_unconfirmed`, the evidence the verified read that last reported
  the deadline (D6, D10, D11). A deadline at or after the Agreement's end, a deal with
  no saved verified view, a once-only commitment and a bound of none are not the rule's.
  It reads no balance, amount or price, and journals none (D7); no adapter or contract
  changes (D2, D12). Verify with library integration in `test_unconfirmed_funding.py`,
  driving the cycle on an injected clock against the payments contract fake: the
  delta's scenarios "The payment authority is out of reach past the funded instant",
  "The bound has not yet passed", "A read showing neither confirms nothing", "A top-up
  is read in time", "A pool stating nothing serves on", "A deal registered before the
  bound existed", "A pending stop comes before the funded instant", "The funded instant
  is the Agreement's end" and `settlement-servicing`'s "The storefront bounds service on
  a verified funded instant"; the end recorded at the deadline plus N though the cycle
  runs later; the physical end following without waiting for the classification; a
  snapshot that cannot be verified confirming nothing.
  Done: `_end_unconfirmed_funding` in local reconciliation reads `WatchSession.view` of
  `payment_record_ref(commitment)`, both added to `watch.py`, and records
  `funding-unconfirmed:<deadline>` at the deadline plus N, source `pool`, cause
  `funding_unconfirmed`, actor the seller, evidence each rate part's snapshot reference,
  pending. It reads no read instant, and records nothing behind an earlier selected end
  or a deadline admission awaiting an observation (design, "Implementation notes"). The
  authority is the rig's adapter double, its views shaped as the Arkhai payments
  adapter's; the real adapter is composed in sections 7 and 8. Library integration,
  `test_unconfirmed_funding.py`: every scenario the task names.
- [x] 4.3 Resolve the rule's pending end on later verified reads, in local
  reconciliation, through `resolve_correction` (D10, 14 F2): a read showing the
  authority's stop effective at or before the recorded end resolves it as that stop's
  echo, linked, with the stop's classification, once the stop is classified — while the
  stop is pending the end stays pending, nothing is filed and the rule records no
  second end; a read showing no such stop and the deal funded past the recorded end, by
  a later funded instant or a stop effective after it, resolves it as the seller's
  failure with its `delivery_end(cause=payee)` filing on the recorded end. Verify with
  library integration in `test_unconfirmed_funding.py` and
  `kit/deal-servicing/tests/integration/test_final_stop.py`: the delta's scenarios
  "Funds had run out", "The deal had in fact been funded", "A stop decides before the
  reserved instant", "The stop the end echoes is itself pending" (pending across a
  cycle, then linked once a later read classifies the stop) and "An authority stop read
  late governs an unconfirmed-funding end"; a stop exactly at the recorded end selected
  once linked, the selected end showing the local end at that instant while it waits.
  Done: `_resolve_unconfirmed_funding`, first in local reconciliation after the freeze.
  The earliest `payment-stop:` request at or before the end decides, the end linked with
  its classification once it is classified and waiting while it is pending; with none, a
  saved deadline past the end resolves it `unentitled_withdrawal` with its filing.
  Library integration, `test_unconfirmed_funding.py`, the late-stop scenario among them
  (`test_final_stop.py` needed no case); the pending-stop wait is exercised counting
  from a pending stop rather than a funded instant.
- [x] 4.4 Hold the rule's place in the order: in
  `kit/deal-servicing/tests/integration/test_servicing_order.py`, the rule runs in the
  deal's local reconciliation after its authorities are read in the same cycle, its end
  torn down by that deal's own steps, and a recorded end still waits behind no authority
  read (the modified requirement's scenarios, re-verified with the rule present).
  Update `servicing.py`'s module and method docstrings to the order. Library
  integration.
  Done: `test_servicing_order.py`'s new case — the end recorded after the failed read
  and driven by the deal's second physical end, before the next deal's authorities are
  read — which `test-before` fails; the existing order cases pass with the rule present;
  the module and `reconcile` docstrings state the order.
- [x] 4.5 Verify the section: `make -C kit/deal-servicing test`, the fresh-context check
  of the section's diff against D6, D10, D11 and D12, and `change-workflow run pre-commit
  end-delivery-when-funding-runs-out` passing. End-to-end: sections 9 and 10's rows in
  `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`; the existing
  `test_funds_exhausted.py` rows there re-verify the readable authority's stop governing.
  Done: `make -C kit/deal-servicing test` and `change-workflow run pre-commit` pass.
  End-to-end: sections 9 and 10's rows, and the existing `test_funds_exhausted.py` rows
  for the readable authority's stop. No `Owed by validation:` line.

## 5. The kit's terminal-settlement step

Delivers the one `kit/deal-servicing` operation both storefronts wire their settlement
worker to, deciding from the record before the reported outcome (D4, D14). Implements
`deal-lifecycle`'s added "Terminal settlement reaches end service through one step in both
compute domains" and, for its source identity, the modified "End service keeps the
earliest final request". Touches `kit/deal-servicing` (a new
`src/market_deal_servicing/terminal_settlement.py`, `__init__.py`).

- [x] 5.1 Add the terminal-settlement step: a callable with the settlement worker's
  terminal callback's shape, `(record, outcome, reason)`, reading the record through a
  structural protocol of the fields it uses — the obligation's identity, the Agreement
  it serves, its collection and reclaim states — so the kit takes no dependency on
  `kit/settlement-runtime`, and composed with a classifier and a physical end, as
  `DealWatch` is composed with `classify_payment_stop`, so it takes no compute
  dependency (D4). It reads the record first: a succeeded collection is `collected`,
  ending nothing and logging nothing; a succeeded reclaim is `reclaimed`; only then the
  reported outcome (14 F3). For an outcome the classifier ends, it resolves the deal
  from the Agreement as both callbacks do today, records a final request — source
  identity `settlement-terminal:<obligation>`, source `settlement`, cause
  `settlement_<outcome>`, at the instant the storefront observes it, classified as the
  classifier answers — and drives the physical end. An outcome the classifier ends
  nothing for ends nothing; one outside the five, or a record naming no obligation or
  no Agreement, ends nothing and logs a diagnosed refusal naming the obligation where it
  has one and the outcome received, never raising for the worker to retry (D14, 07 F3).
  Verify with library integration in a new
  `test_terminal_settlement.py` in `kit/deal-servicing/tests/integration/`, with a test
  classifier holding the family's rule and a recording physical end: the delta's
  scenarios "An escrow fails before the Agreement's end", "An escrow expires
  uncollected", "The worker cannot tell", "The seller is paid", "A collection reported
  as a generic terminal state" (reported as `terminal` and as `ready`), "The worker
  reports a generic terminal state" and "A pending terminal-settlement end from 0.4.0"
  (left as recorded); a succeeded reclaim reported as `terminal`; two obligations of one
  plan each keeping their record, the earliest governing; a repeated report recording
  one request; a record naming no obligation or no Agreement refused with its diagnosis.
  Done: `TerminalSettlement(path, *, classify, drive_physical, clock, prepare=None)` in
  `terminal_settlement.py`, called as `(record, outcome, reason)`, reading
  `TerminalSettlementRecord` (`obligation_ref`, `agreement_ref`, `collection_state`,
  `reclaim_state`) and classifying through `TerminalClassifier`; `prepare` serves VM's
  lazy registration (design, "Implementation notes"). Library integration,
  `test_terminal_settlement.py`: every scenario the task names, the 0.4.0 pending end
  shown left as recorded at the journal, since no cycle runs there and local
  reconciliation touches only its own requests (`test_unconfirmed_funding.py`).
- [x] 5.2 Verify the section: `make -C kit/deal-servicing test` and `change-workflow run
  pre-commit end-delivery-when-funding-runs-out` passing. End-to-end: none; no lane can
  make an Alkahest escrow fail (section 2), and the composed step is proven at
  application integration in sections 7 and 8.
  Done: both pass. End-to-end: none; no lane makes an Alkahest escrow fail. No `Owed by
  validation:` line. Round-1 triage fix (24 F2): a record's identifiers are checked
  before a succeeded collection is taken as `collected`; the `collected-no-agreement`
  and `collected-no-obligation` cases of `test_terminal_settlement.py`, which
  `test-before` at `830df096c` fails.

## 6. The pool-bound read from a site's projection and a deal's trusted binding

Delivers the read both compositions wire as their registration port and their cycle's
pool-bound reader, and the lookup of a deal's pool from its trusted listing binding that
tells a binding naming no pool from a missing one (D13, 07 F2, 14 F1). Implements the
registration half of `deal-lifecycle`'s added "A funded instant no read confirms ends
delivery at its pool's bound". Touches `kit/capacity-publication`
(`src/market_capacity_publication/site_projections.py`) and `core/storefront`
(`src/core_storefront/sqlite_client.py`, which owns `storefront_listing_bindings`).

- [x] 6.1 Beside `pool_delivery_deadline` in `site_projections.py`, add the pool-bound
  read, `(site_id, pool_id) → number | none | unavailable`, of the held generation of
  the site's resource-pool projection, in memory, with no I/O: a number for a pool
  stating one; none for a pool stating `none` or nothing, or one the held generation
  does not carry; unavailable where the site holds no generation or the value cannot be
  read (D13's three answers), through section 1's projected read. Verify with unit
  tests, the read being of memory alone, in
  `kit/capacity-publication/tests/unit/test_site_projection_state.py`:
  each answer, including before the first generation is loaded and after a generation
  that drops the pool.
  Done: `SiteProjectionState.pool_unconfirmed_funding(site_id, pool_id) -> int | None`,
  answering unavailable by raising `PoolBoundUnavailable` (design, "Implementation
  notes"). Unit, `test_site_projection_state.py`. `arkhai-kit-capacity-publication`
  0.13.1 → 0.14.0, its contracts floor and exact core-storefront pin moved; the projects
  pinning it exactly move with it: `arkhai-vms-storefront` and
  `arkhai-bare-metal-storefront` 0.31.1 → 0.32.0, `arkhai-apicredits-storefront` 0.24.1
  → 0.24.2, and the provisioning service at 0.30.1; every dependent relocked.
- [x] 6.2 Give `core/storefront` a synchronous lookup, usable inside a registration
  transaction on the storefront's own database, of a listing's trusted binding that
  answers its site and pool, a binding naming no pool, or no binding, never folding the
  last two together as `pool_id_for_listing`
  (`domains/vms/listings/src/arkhai_vms_listings/reconciler.py`) does; a failing
  lookup raises (D13, 14 F1). Verify with library integration in
  `core/storefront/tests/integration/` beside the existing binding cases: each answer against real
  persistence, and the binding unchanged by a conflicting site or pool.
  Done: `read_listing_binding(conn, listing_id) -> StorefrontListingBinding | None` in
  `core_storefront.sqlite_client`, on the caller's connection, raising on a failed read;
  `SQLiteClient.load_listing_binding` reads through it. Library integration,
  `test_domain_bindings.py`. `arkhai-core-storefront` 0.20.1 → 0.21.0.
- [x] 6.3 Verify the section: `make -C kit/capacity-publication test`,
  `make -C core/storefront test` and `change-workflow run pre-commit
  end-delivery-when-funding-runs-out` passing. End-to-end: sections 9 and 10's rows read
  their pools' bounds through this read in `e2e_vm_rate_servicing` and
  `e2e_bare_metal_rate_servicing`.
  Done: both suites and `change-workflow run pre-commit` pass. End-to-end: sections 9
  and 10's rows. No `Owed by validation:` line. Round-1 triage fix (24 F1):
  `projected_unconfirmed_funding` decides on key presence, a present null map unreadable
  (design, "Implementation notes"); its cases in `test_site_declarations.py` and
  `test_site_projection_state.py`, which `test-before` at `830df096c` fails; no version
  bump. A fresh-context check of both triage fixes found nothing to fix.

## 7. The VM storefront's registration capture, cycle reader and terminal step

Delivers the VM composition capturing the pool's bound at first registration, wiring the
pool-bound reader into its servicing cycle, and wiring its settlement worker to the kit's
step with its callback removed (D1, D4, D13, D14). Implements `deal-lifecycle`'s added
"A funded instant no read confirms ends delivery at its pool's bound" (registration) and
"Terminal settlement reaches end service through one step in both compute domains", and
the modified "Each deal's servicing steps run in one kit-owned order", its scenario
"Both domains end an unconfirmed funded instant", for VM. Touches
`domains/vms/storefront` (`settlement_composition.py`, `delivery_records.py`,
`deal_lifecycle.py`, `delivery_lifecycle.py`, `domain_runtime.py`, `server.py`) and its
integration tests.

- [x] 7.1 Add a port beside `delivery_deadline_for_pool`, wired to the site projections'
  pool-bound read (section 6), and pass it with the binding lookup to `register_delivery`
  (`delivery_records.py`) from the registration in `deal_lifecycle.py`: inside the
  registration transaction resolve the deal's pool from its trusted listing binding and
  record the bound as a number, none (a binding naming no pool, or the read answering
  none), or unresolved with the binding's site and pool (the read answering
  unavailable); refuse a deal with no trusted binding with a diagnosis; let a failing
  lookup fail the registration for its retry (D13). Pass the same read to the
  composition's `ServicingCycle` as its pool-bound reader.
  Done: `pool_bound_reader(site_projections)` in `deal_lifecycle.py` is the one reader,
  built in `server.py` and threaded to `VmDealLifecycle`, its `ServicingCycle` and the
  terminal step. `VmDealLifecycle.register` records the bound through the kit's
  `registration_funding_bound` over `read_listing_binding`; `register_delivery(...,
  pool_bound=None)` serves the lazy paths, which record the pool unresolved; the settle
  route answers a refused registration 409 (design, "Implementation notes"). Unit,
  `kit/deal-servicing/tests/unit/test_registration_funding_bound.py`. Floors raised:
  `arkhai-compute>=0.5.0`, `arkhai-kit-deal-servicing>=0.6.0`,
  `arkhai-core-storefront>=0.21.0`; relocked.
- [x] 7.2 Wire the settlement worker's terminal callback to the kit's step (section 5),
  composed with the family classifier (section 2) and the VM physical end, and remove
  `_terminal_requires_lease_truncation` and `truncate_lease_for_terminal_settlement`
  from `settlement_composition.py` and whatever only they used, so VM ends no deal on
  `manual_required` and leaves no terminal end pending (D4, D14).
  Done: `vm_terminal_settlement(sqlite_client, *, pool_bound=None, physical=None)`
  builds the kit's step over `classify_terminal_settlement`, `VmPhysicalEnd`, the
  injected clock and a `prepare` registering the deal, and is the worker's
  `on_terminal`. Removed `_terminal_requires_lease_truncation`,
  `truncate_lease_for_terminal_settlement`, the `on_terminal` closure and
  `delivery_lifecycle.request_delivery_end`, with the removed predicate's unit test.
- [x] 7.3 Prove both through the VM storefront's typed lifecycle client, at application
  integration: in `domains/vms/storefront/tests/integration/test_lifecycle_cycle.py`
  and `test_servicing_unreachable_authority.py`, a deal from a pool stating 900 seconds
  is listed ending once a stepped cycle past its paid-through instant plus 900 runs with
  the payment authority unreachable, its end recorded at that instant pending and its
  teardown dispatched, then resolved by a readable cycle as the stop's echo; a deal
  from a pool stating none, one registered while the projection held no generation
  (then frozen by a later cycle), one whose binding names no pool, and one with no
  trusted binding (refused with its diagnosis) (the delta's scenarios "Both domains end
  an unconfirmed funded instant", "A listing bound to no pool", "A deal with no trusted
  listing binding", "The pool cannot be read at registration"); in
  `test_lifecycle_ends.py` or `test_abandon_truncation.py`, a worker reporting `failed`
  before the Agreement's end ends the deal classified exhaustion, `manual_required` and
  `collected` end nothing, and a collection reported as `terminal` ends nothing.
  Done, application integration over the in-process app with real SQLite and the kit's
  payments engine behind `FakePaymentsClient`: `test_servicing_unreachable_authority.py`
  — the bounded end, its teardown and its resolution as the stop's echo, and a `none`
  pool serving on — and `test_lifecycle_cycle.py` — 900 and none captured, unresolved
  then frozen, a binding naming no pool, and a deal with no trusted binding refused 409
  and still refunded. Library integration of `vm_terminal_settlement` in
  `test_abandon_truncation.py`, called as the worker calls it; unit,
  `test_settlement_composition.py`. Test seam: `DeliverySite` takes a `clock`. The
  list's state is asserted only by its deadline (design, "Implementation notes").
- [x] 7.4 Verify the section: the VM storefront's unit and integration suites and
  `change-workflow run pre-commit end-delivery-when-funding-runs-out` passing.
  End-to-end: section 9's rows in `e2e_vm_rate_servicing`; the VM lane's Alkahest
  markers (`e2e_deal` among them) re-verify a collected settlement ending nothing.
  Done: `make -C domains/vms/storefront test-unit test-integration` passes;
  `test_servicing_unreachable_authority.py` passed thirty runs in a row;
  `change-workflow run pre-commit` passes. End-to-end: section 9's rows in
  `e2e_vm_rate_servicing`, and the VM lane's Alkahest markers for a collected
  settlement. No `Owed by validation:` line.

## 8. The bare-metal storefront's registration capture, cycle reader and terminal step

Delivers the same for the bare-metal composition (D1, D4, D13, D14). Implements the same
requirements as section 7, for bare metal. Touches `domains/bare_metal/storefront`
(`runtime.py`, `lifecycle.py`, `lifecycle_records.py`) and its integration tests.

- [x] 8.1 Add the port beside the `delivery_deadline_for_pool` wiring in `runtime.py`,
  wired to the site projections' pool-bound read, and pass it with the binding lookup
  to `register_agreement` (`lifecycle_records.py`), recording the bound as section 7.1
  does, a deal with no trusted binding refused with a diagnosis and a failing lookup
  failing the registration (D13); pass the read to the composition's `ServicingCycle`.
  Done: `pool_bound_reader(site_projections)` in `lifecycle_records.py`; the port is the
  bare-metal `SQLiteClient`'s `pool_bound`, wired in `build_runtime_from_configuration`
  (design, "Implementation notes"). `register_agreement(..., pool_bound=None)` records
  through `registration_funding_bound` on the first registration only, and
  `BareMetalLifecycle` hands the reader to its `ServicingCycle`. Floors raised as in
  section 7; relocked.
- [x] 8.2 Wire `on_terminal` in `runtime.py` to the kit's step, composed with the family
  classifier and the bare-metal physical end, keeping its call to the accepted
  servicing's own `terminal`; remove its `local_end` for `expired`, `reclaimed` and
  `failed` and whatever in `lifecycle.py` only it used, so a `failed` before the
  Agreement's end is exhaustion, not the term end (D4, D14).
  Done: the worker's `on_terminal` is the runtime's `settlement_terminal(record, state,
  reason)`, running the kit's step over `classify_terminal_settlement` and then the
  accepted entry's own `terminal`. The Alkahest entry's lease end,
  `FulfillmentService.end_lease` and `_UNCOLLECTED_ENDS` are removed; `local_end` stays
  for the refund (design, "Implementation notes").
- [x] 8.3 Prove both through the bare-metal storefront's typed lifecycle client, at
  application integration, the cases of section 7.3 in
  `domains/bare_metal/storefront/tests/integration/test_servicing_composition.py`,
  `test_lifecycle_ends.py` and `test_lifecycle_database_execution.py`.
  Done, application integration over the running bare-metal app in
  `test_servicing_composition.py`: capture, unresolved then frozen, the bounded end and
  its resolution, and a `none` pool serving on; library integration there of
  `register_agreement` (no pool, no trusted binding), and in `test_lifecycle_ends.py` of
  the runtime's terminal callback, called as the worker calls it; unit,
  `tests/test_app_composition.py`. Nothing in `test_lifecycle_database_execution.py`,
  which has no case these rows fit. Test seam: `WorldSite` takes a `clock`. The list's
  state is asserted only by its deadline.
- [x] 8.4 Verify the section: the bare-metal storefront's unit and integration suites and
  `change-workflow run pre-commit end-delivery-when-funding-runs-out` passing.
  End-to-end: section 10's rows in `e2e_bare_metal_rate_servicing`; the bare-metal
  lane's Alkahest markers (`e2e_bare_metal_payment_deal` among them) re-verify a
  collected settlement ending nothing.
  Done: `make -C domains/bare_metal/storefront test` passes; the two new integration
  files passed fifteen runs in a row; `change-workflow run pre-commit` passes.
  End-to-end: section 10's rows and the bare-metal lane's Alkahest markers. No `Owed by
  validation:` line.

## 9. The VM lane's rows with the payment authority out of reach

Delivers funds running out with the payment authority out of reach, qualified in the VM
lane (D6, D9, D10, D11). Implements `test-compatibility`'s added "Funds running out with
the payment authority out of reach is qualified in both compute lanes", its VM half.
Touches `e2e-tests/tests/e2e/roles/scenarios/vms/rate_servicing/`, the shared stages in
`e2e-tests/tests/e2e/roles/helpers/rate_servicing_stages.py`, the VM lane's pool and host
declarations (`e2e-tests/tests/e2e/roles/scenarios/vms/host_registry.py` and wherever the
rows' pools are written) and `e2e-tests/tests/unit/test_recurring_purchase_stages.py`.

- [x] 9.1 Add three modules under `e2e_vm_rate_servicing`, each on its own delivered
  on-demand deal under the shipped presets with a default buyer, on lane time with every
  timer held, the payment authority put out of reach by the payments double's
  unavailable rule (`match={}`, `unavailable=True`), each instant reached by setting lane
  time, never by waiting, and each labelled lane-double evidence: a deal from a pool
  stating 900 seconds whose balance funds no period beyond the first reservation, ended
  at the funded boundary plus 900 pending and torn down, then, the rule removed, the
  authority's `terms` stop recorded at the boundary, classified exhaustion, governing,
  nothing filed; a deal from such a pool whose further reservation the scenario
  programmed before the outage, its pending end resolved as the seller's failure with
  its `delivery_end(cause=payee)` filing journaled; and a deal from a pool stating
  `none`, still delivered with no end recorded well past the boundary (the delta's
  three scenarios). The bound is stated on the rows' pools before their deals are
  registered. The stages are shared, for section 10, in `rate_servicing_stages.py`, and
  each module's order is held in `test_recurring_purchase_stages.py`. Verify each
  locally with `make -C e2e-tests test-e2e-vm E2E_MODULE=e2e_vm_rate_servicing` on a
  fresh stack, and the e2e unit suite.
  Done, system level, lane-double evidence: `test_funding_unconfirmed_exhausted.py`,
  `test_funding_unconfirmed_funded.py` and `test_funding_unconfirmed_none.py` under
  `vms/rate_servicing/`, each on its own host, pool, resource and GPU model in
  `host_registry.py`, over the shared `Unconfirmed00`–`Unconfirmed09` stages in
  `rate_servicing_stages.py` and the added
  `producer_assertions.assert_seller_failure_filed`. A VM purchase whose pool states a
  bound lists its resource under its pool (`VmPurchaseDriver.listing_resource`), the tag
  written through `register_e2e_pool(unconfirmed_funding=...)`. What the rows show of a
  classification is bounded (design, "Implementation notes"). `e2e-tests` raises its
  contracts floor to 0.6.0; relocked. The modules passed on a fresh stack, and `make -C
  e2e-tests test-unit` passed.
- [x] 9.2 Verify the section: `e2e_vm_rate_servicing` passing in full on a fresh stack,
  `make -C e2e-tests test-unit`, and `change-workflow run pre-commit
  end-delivery-when-funding-runs-out` passing. End-to-end: `e2e_vm_rate_servicing`,
  which validation's pipeline run must show passing.
  Done: `e2e_vm_rate_servicing` 408 passed on a fresh stack under its own Compose
  project; `test-unit` and `change-workflow run pre-commit` pass. End-to-end:
  `e2e_vm_rate_servicing`. No `Owed by validation:` line.

## 10. The bare-metal lane's rows with the payment authority out of reach

Delivers the same three rows in the bare-metal lane (D6, D9, D10, D11). Implements
`test-compatibility`'s added "Funds running out with the payment authority out of reach
is qualified in both compute lanes", its bare-metal half. Touches
`e2e-tests/tests/e2e/roles/scenarios/bare_metal/rate_servicing/`, its `stages.py` and
`conftest.py`, the lane's pool declarations, and
`e2e-tests/tests/unit/test_recurring_purchase_stages.py`.

- [x] 10.1 Add the three rows of section 9.1 under `e2e_bare_metal_rate_servicing`, each
  a module on its own deal from the shared stages, under the bare-metal lane's shipped
  presets, with the same assertions and labelled lane-double evidence. Verify each
  locally with `make -C e2e-tests test-e2e-bare-metal
  E2E_MODULE=e2e_bare_metal_rate_servicing` on a fresh stack.
  Done, system level, lane-double evidence: the same three modules under
  `bare_metal/rate_servicing/`, each the VM twin's order over the shared stages, the tag
  added to the row's own pool at seeding
  (`BareMetalComputeDealDriver.unconfirmed_funding`); a bare-metal listing is derived
  from its pool, so its binding names the pool. The rows' conftest gains
  `mediation_target`, and `test_recurring_purchase_stages.py` holds both lanes' orders.
  The modules passed on a fresh stack.
- [x] 10.2 Verify the section: `e2e_bare_metal_rate_servicing` passing in full on a fresh
  stack, `e2e_vm_rate_servicing` still passing where section 9's shared stages changed
  since it ran, `make -C e2e-tests test-unit`, and `change-workflow run pre-commit
  end-delivery-when-funding-runs-out` passing. End-to-end:
  `e2e_bare_metal_rate_servicing`, which validation's pipeline run must show passing.
  Done: `e2e_bare_metal_rate_servicing` 628 passed on a fresh stack;
  `e2e_vm_rate_servicing` was not rerun, its shared stages unchanged since its full run;
  `test-unit` and `change-workflow run pre-commit` pass. End-to-end:
  `e2e_bare_metal_rate_servicing`. No `Owed by validation:` line.

## 11. The operator handbook and the scenario diagram

Delivers what an operator reads of the bound and the changed terminal settlement, and the
redrawn diagram of D11's timeline (D1, D9, D13, D14). Implements the repository's
obligation to describe operator procedures in the operator handbook, and the design's
"Verification", "The diagram". Touches `docs/operator-handbook.md` and the change's
`diagrams/`.

- [x] 11.1 In `docs/operator-handbook.md`: "Pool definitions", the
  `unconfirmed_funding_seconds` tag with D9's example, a number or `none`, absent
  serving on, captured when a deal is first registered, and how to choose N against the
  storefront's clock (D9, D11, D13); "Serving rate deals", that a deal whose funded
  instant no read confirms ends at the instant plus its pool's bound, recorded pending
  and resolved by the authority's later read, and that the site is untouched, a lease
  of a storefront not running still being ended at the site as "Leases the storefront
  has not delivered" says (D1, D10); "Upgrading a deployment", "What the upgrade from
  v0.3.0 changes", which holds the unreleased upgrade's notes, an entry beside its
  "Delivery deadlines at the site": no
  storefront setting, pools stating nothing keep 0.4.0's behaviour, deals registered
  before the upgrade serve on, VM no longer ends on `manual_required` or leaves the end
  pending, bare metal classifies an early `failed` as exhaustion, 0.4.0's pending VM
  terminal ends stay as recorded, and a rollback restores the backup (D13, D14). Verify
  each claim against the code sections 1 to 8 landed, and with `make check-doc-citations
  CHANGE=end-delivery-when-funding-runs-out`.
  Done: "Pool definitions" states the tag, its refused values and
  `invalid_unconfirmed_funding`, its capture at a deal's first registration from the
  pool its listing's binding names, an unreadable projection read again each cycle, and
  choosing N; "Serving rate deals" gains "A deal whose funding no read confirms"; the
  upgrade entry follows "Delivery deadlines at the site" (design, "Implementation
  notes"). Each claim was checked against the code and `marketplace-v0.4.0`, and the
  compliance check's two corrections reached sections 7.3 and 8.3's tests. The VM
  storefront's missing count of obligations waiting for an operator is tabled as unowned
  in `openspec/changes/README.md`. `make check-doc-citations` passes.
- [x] 11.2 Redraw `converge-ongoing-compute-leases`' archived
  `diagrams/06-funds-exhausted.*` as a `rate-deal-funding-unconfirmed.drawio` source and
  its `.svg` export in this change's `diagrams/`, showing D11's timeline — the saved
  funded instant, the failed or unconfirming reads, the end at the instant plus N
  pending, the physical end, and both resolutions — drawn as the `deal-lifecycle`
  companion's rate-deal diagrams draw their parties, the archived pair left where it
  is. Verify the export is generated from its source, as
  [`diagrams.md`](../../../../docs/guidance/repository/diagrams.md) asks.
  Done: `diagrams/rate-deal-funding-unconfirmed.drawio` and `.svg`, on the five
  lifelines and spacing of `deal-lifecycle`'s rate-deal pairs: the saved read, the
  failing or unconfirming read, the end at 12:15 pending, the teardown, and both
  resolutions. The export embeds its source and was generated by a renderer that
  reproduces every existing rate-deal export byte for byte; with no rasterizer at hand,
  its layout was checked by coordinates. The archived pair is untouched.
- [x] 11.3 Verify the section: `make check-doc-citations
  CHANGE=end-delivery-when-funding-runs-out`, `make check-guidance`, and
  `change-workflow run pre-commit end-delivery-when-funding-runs-out` passing.
  End-to-end: none; documentation only.
  Done: both checks pass, and `change-workflow run pre-commit` passes. End-to-end
  confirmed: none. No `Owed by validation:` line.

## 12. Closeout

- [x] 12.1 Comment hygiene: run `make check-comment-hygiene`; any finding, or a comment
  this change added that names a change, task, review or migration, returns the change
  to implementation.
  Done: `change-workflow check change-names` and `check task-references` pass, and `make
  check-comment-hygiene` passes. The comments and docstrings the change added describe
  the current system and name no change, review or task; none needs rewriting.
- [x] 12.2 Import placement: check the imports this change added in
  `kit/resource-pools-contracts`, `kit/resource-pools`, `domains/compute`,
  `kit/deal-servicing`, `kit/capacity-publication`, `core/storefront`, both compute
  storefronts and `e2e-tests`; one that should move returns the change to
  implementation.
  Done: the change adds no function-local import in any of these packages; nothing to
  move.
- [x] 12.3 Documentation compliance: re-check D1–D15 against
  [`openspec/README.md`, "Documentation placement"](../../../README.md#documentation-placement)
  and the workflow's placement rules, and confirm each permanent document written
  describes the current state with no wording relative to the change.
  Done: every decision's destination in the promotion record is the kind of document
  `openspec/README.md`'s placement table gives it — requirements in the deltas,
  rationale and mechanism in the companions, the pool tag's configuration in
  `resource-pool-management/configuration.md`, the lane rows in `TESTING.md`, operator
  procedure in the handbook, the goal in the roadmap. The handbook's sections, written
  in section 11, and every promoted text describe the current state with no wording
  relative to the change; the handbook's upgrade notes are relative to a release, as
  that section is by design.
- [x] 12.4 Narrative compression: shorten completed-task notes to final behaviour,
  material evidence, deferred work and destinations, moving any rationale into
  `design.md` first.
  Done: sections 1 to 11's notes shortened to final behaviour, evidence, bumps and
  destinations; the departures from the plan, their reasons and the lanes' bounds moved
  first to the design's new "Implementation notes".
- [x] 12.5 Roadmap currency: in `docs/development/ROADMAP.md`, Goal 8 ("Sell compute by
  the period until either party stops"), remove this change's open-gap row from the
  table and its name from "Done when"'s list, and state in the goal's current state
  what landed: a funded instant no read confirms ending at its pool's bound, resolved by
  the authority's later read; the pool tag; one terminal-settlement step in both
  storefronts; the lane rows as lane-double evidence (D8). Name the update in the design
  promotion record.
  Done: Goal 8's open-gap row removed, the change dropped from "Done when", the current
  state's "no funding timer" claim removed, and the current state stating the rule, the
  pool tag captured at first registration, the pending end and its resolution, the
  terminal-settlement step and the lane rows with the payment authority out of reach as
  lane-double evidence. The unowned liability-ledger row's link moves to the archived
  directory after the archive. Named in the promotion record.
- [x] 12.6 Campaign index currency: update this change's row in
  `openspec/changes/README.md` and the Goal 8 campaign's dependency graph, and run
  `make check-change-index`; name the update in the design promotion record.
  Done: the row set `in closeout`, its notes rewritten to what the change is and its
  evidence, and the Goal 8 graph marking it in closeout; no other row's status or
  `Depends on` changed. `make check-change-index` passes. Named in the promotion record.
- [x] 12.7 Packaging: run `make check-packaging` and resolve every failure; run
  `make check-architecture-change CHANGE=end-delivery-when-funding-runs-out`; run
  `make check-agent-skills` only if the change touched `.agents/`, `.claude/` or
  `.codex/`, and say whether it did.
  Done: `change-workflow run pre-archive` ran `make check-packaging`, passing every
  check, and `make check-architecture-change`, which reports the change owns no
  architecture row. The change touched none of `.agents/`, `.claude/` and `.codex/`, so
  `make check-agent-skills` is not owed; it runs among `change-workflow run
  pre-commit`'s checks.
- [x] 12.8 End-to-end pipeline: record the pipeline run the latest passing validation
  gathered, its result, and the scenarios that exercise this change —
  `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`, with sections 9 and 10's
  rows, and the Alkahest markers sections 7 and 8 name — from that validation's record;
  every row is lane-double evidence and no live scenario is owed (D8); a run that could
  not be made is recorded as unrun with its cause.
  Done, from validation 31 at `38880e396`: `e2e.yml` run 47507708309 concluded `success`
  — e2e-vm 1240 passed, e2e-apicredits 4 passed, e2e-bare-metal and the native Ansible
  gate passed. `e2e_vm_rate_servicing`, section 9's rows among it, passed in the VM
  lane; `e2e_bare_metal_rate_servicing`, section 10's rows, passed in the bare-metal
  lane on the job's success. The Alkahest markers sections 7 and 8 name run in those
  lanes. Every row is lane-double evidence and no live scenario is owed (D8). No section
  owed an observation (`Owed by validation:`). The merge since brought only guidance and
  an index row, and closeout changes no code, so the run describes the code the closeout
  commit carries.
- [x] 12.9 Promotion: write the permanent documents and complete the design promotion
  record, each claim checked against the branch's code:
  - `openspec/specs/deal-lifecycle/architecture.md`: "Parts and terms", that the rule
    reads no class (D5); "Package and counterpart boundaries", the terminal-settlement
    step in the kit and the family classifier composed into it, each storefront keeping
    only its worker's wiring (D1, D4, D14); "One end instant, transactional admission",
    the rule in local reconciliation, its pending end and resolution, the echo's link,
    the storefront's clock and the stated instant, the saved view's deadline as its
    input, the bound captured at first registration or held unresolved and read again
    (D1, D10, D11, D12, D13); "External authorities", that nothing is asked of the
    payments contract (D2); "Current limits", which stops saying a storefront runs no
    funding timer and states what remains — a storefront not running ends nothing, the
    seller serving until an operator ends the lease at the site (D3); and the promoted
    diagram cited;
  - the `rate-deal-funding-unconfirmed` source and export in
    `openspec/specs/deal-lifecycle/diagrams/`, promoted from the change's `diagrams/` (section 11.2);
  - `openspec/specs/settlement-servicing/architecture.md`, "Servicing lifecycle", the
    worker's terminal report reaching end service through the kit's one step, and what
    a rate observation is used for, an instant and never a money figure (D4, D7, D14);
  - `openspec/specs/resource-pool-management/configuration.md`, "Pool definitions", the
    `unconfirmed_funding_seconds` tag, its values and validation, and its capture at a
    deal's first registration (D9, D13);
  - `docs/development/TESTING.md`, "The canonical compute deal", the rate rows by lane
    gaining the three rows with the payment authority out of reach, lane-double
    evidence;
  - `docs/operator-handbook.md`, section 11's sections confirmed current (D1, D9, D13,
    D14);
  - `openspec/specs/deal-lifecycle/spec.md`, `openspec/specs/settlement-servicing/spec.md`,
    `openspec/specs/resource-pool-management/spec.md` and
    `openspec/specs/test-compatibility/spec.md` are written by the archive from the
    deltas, and named in the record (D1, D3, D4, D6, D7, D9, D10, D11, D14);
  - D15 has no destination: `deal-lifecycle`'s "Cause classification is owned by end
    service" already states it.
  None of the four capabilities has an `index.md`, so no index entry is owed; run
  `make check-spec-index CHANGE=end-delivery-when-funding-runs-out`.
  Done: `deal-lifecycle`'s companion — "Parts and terms" (the class never enters an
  end), "Package and counterpart boundaries" (the terminal-settlement step, the
  servicing order's local reconciliation and pool-bound reader), "One end instant,
  transactional admission" (`resolve_correction`'s controlling link, the terminal
  outcomes' classification, the rule, its resolution and the capture at first
  registration, with the diagram cited), "External authorities" and "Current limits";
  the diagram pair copied to `openspec/specs/deal-lifecycle/diagrams/`;
  `settlement-servicing`'s companion, the terminal outcome in "Servicing lifecycle" and
  the rate observation's use beside rate authorization in "Charge-first payment
  settlement", where rate observations are described;
  `resource-pool-management/configuration.md`'s "Pool definitions"; `TESTING.md`'s
  canonical compute deal; the handbook's sections confirmed current. The design
  promotion record is complete. None of the four capabilities has an `index.md`; `make
  check-spec-index` passes.
- [x] 12.10 Guidance placement: read any guidance the change or its promotion touched
  against the layer test, and run `make check-guidance`.
  Done: the change's only capability guidance is the promoted paragraph of
  `resource-pool-management/configuration.md`, beside the system it configures; it
  touched no file under `docs/guidance/`. `make check-guidance` and `change-workflow
  check guidance` pass.
- [x] 12.11 Documentation citations: run `make check-doc-citations
  CHANGE=end-delivery-when-funding-runs-out` and resolve every match, then
  `change-workflow check citations` and `change-workflow openspec validate
  end-delivery-when-funding-runs-out --strict`.
  Done: `make check-doc-citations` passes, `change-workflow check citations` passes, and
  `change-workflow run pre-commit` passes, its strict OpenSpec validation of the change
  included.
- [x] 12.12 Archival: `change-workflow openspec archive end-delivery-when-funding-runs-out -y`,
  merging the `deal-lifecycle`, `settlement-servicing`, `resource-pool-management` and
  `test-compatibility` deltas.
  Done: no delta's requirement was in the permanent specifications, so the deltas merge,
  without `--skip-specs`; archived to
  `openspec/changes/archive/2026-12-05-end-delivery-when-funding-runs-out/`, each merged
  `spec.md` read against its delta, the index row and the roadmap's link pointed at the
  archived directory, and `change-workflow run pre-commit` passing on the archived
  change.
