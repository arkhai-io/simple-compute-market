# Tasks

Each section bumps the version of every package it changes, once per change, as
[`package-versions.md`, "A version changes when its contents change"](../../../docs/guidance/repository/package-versions.md#a-version-changes-when-its-contents-change)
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
  `validate_unconfirmed_funding` in `hints.py` (the private positive-seconds check shared
  with the delivery deadline, renamed `_is_positive_whole_seconds`), joined to
  `_require_valid_policy_tags`; `projected_unconfirmed_funding` and
  `UnreadableUnconfirmedFunding` in `site_declarations.py`, reading
  `pool_metadata.policy_tags` (the site projects tags verbatim; the delivery deadline,
  by contrast, is a resolved `pool_metadata` field). All exported. The projected read
  does not make a pool unresolvable in `read_site_declarations`, unlike an unreadable
  delivery deadline: its caller reports it unavailable (section 6). Unit:
  `test_hints.py` (`TestUnconfirmedFunding`), `test_pool_models.py` (create, replace
  and update refusing ten refused forms, accepting 900 and `none`) and
  `test_site_declarations.py` (number, `none`, nothing, no policy tags, no metadata,
  twelve unreadable forms, and metadata or policy tags present but not a mapping read
  as unreadable, never as nothing); `make -C kit/resource-pools-contracts test` 646
  passed.
  `arkhai-kit-resource-pools-contracts` 0.5.0 → 0.6.0.
- [x] 1.2 In `kit/resource-pools/src/market_resource_pools/service.py`, report a refused
  value in `validate_pools` and refuse it in `import_pools` with its own problem code,
  `invalid_unconfirmed_funding`, at
  `pools[N].policy_tags.unconfirmed_funding_seconds`, as `invalid_delivery_deadline` is
  reported (D13: every surface that persists a pool's tags). Verify with library
  integration in `kit/resource-pools/tests/integration/test_resource_pool_service.py`,
  beside the delivery-deadline cases: each refused value through a patch, a replace and
  a document import leaves the stored pool unchanged; `none`, a number and nothing are
  stored as written.
  Done: `validate_pools`/`import_pools` report `invalid_unconfirmed_funding` at
  `pools[N].policy_tags.unconfirmed_funding_seconds`. Library integration,
  `TestUnconfirmedFundingOnEveryWriteSurface` in `test_resource_pool_service.py`: 3600 and
  `none` stored as written through patch, replace and import; nothing stays nothing;
  one representative refused value refused by the patch and replace models before any
  write, and one refused by document import and validation with the code and path, the
  stored pool unchanged (the contracts' unit tests sweep every refused form). `make -C
  kit/resource-pools test` 152 passed; `test-before` at the round's base fails the
  document-import case. `arkhai-kit-resource-pools` 0.11.0 →
  0.12.0, its contracts floor raised to 0.6.0.
- [x] 1.3 Prove the refused write in the running site: in
  `provisioning/compute/service/tests/integration/test_pools_api.py`, through the typed
  provisioning client, a create, an update and an import carrying a malformed
  `unconfirmed_funding_seconds` are refused with the rejection status and leave the
  stored pool unchanged, and a pool stating 900 or `none` is stored and its projection
  carries the tag verbatim in its policy tags (status and stored state only, as
  `resource-pool-management`'s `testing.md` asks). Application integration.
  Done, application integration through the typed provisioning client.
  `TestUnconfirmedFundingThroughAdminApi` in `test_pools_api.py`: a create and a patch
  carrying `0` refused 422, an import carrying `'900'` refused 400, the stored pool and
  the export unchanged; 900 and `none` stored and read back as written. Differs from the
  plan: the projection's verbatim tag is asserted in `test_capacity_api.py`
  (`test_the_projection_carries_each_unconfirmed_funding_bound_verbatim`), beside the
  other verbatim-projection cases, because a pool reaches the projection only with
  registered capacity and that file owns the capacity fixture; it shows 900, `none`, and
  no key for a pool stating nothing. The provisioning integration suite: 718 passed.
  The provisioning service's floors are raised to contracts 0.6.0 and resource-pools
  0.12.0, since its refusal is what the suite proves; the service 0.30.0 → 0.30.1.
- [x] 1.4 Verify the section: `make -C kit/resource-pools-contracts test`,
  `make -C kit/resource-pools test`, the provisioning service's integration suite, and
  `change-workflow run pre-commit end-delivery-when-funding-runs-out` passing.
  End-to-end: no scenario writes the tag until sections 9 and 10 state it on the lanes'
  pools, in `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`; no deployed
  scenario is owed for the refused write, a single-authority transaction
  (`resource-pool-management`'s `testing.md`).
  Done: the three suites above pass. End-to-end confirmed: no scenario covers the
  section until sections 9 and 10 state the tag on the lanes' pools in
  `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`; none is owed for the refused
  write. No `Owed by validation:` line. `change-workflow run pre-commit` passed on the
  worktree holding sections 1 to 3. The dependents' locks, relocked for all three
  sections' bumps at once, are committed with section 3, so this section's commit
  alone fails `check-locks`.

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
  Done: `classify_terminal_settlement(outcome, *, at, term_end) -> str | None` beside
  `classify_payment_stop`, answering `terms`/`exhaustion` for `expired`, `reclaimed` and
  `failed` by classifying them as a `terms` stop through `classify_payment_stop` itself,
  so the two cannot diverge, and `None` for anything else. It reads no record. Unit,
  `test_end_classification.py`: the three uncollected outcomes before, at and after the
  Agreement's end; `collected` and `manual_required` at each; `terminal`, `ready`,
  `Failed`, an empty string and free text ending nothing; an early `failed` exhaustion.
  `make -C domains/compute test` 62 passed. `arkhai-compute` 0.4.0 → 0.5.0; no consumer
  raises its floor until sections 7 and 8 compose it.
- [x] 2.2 Verify the section: `make -C domains/compute test` and `change-workflow run
  pre-commit end-delivery-when-funding-runs-out` passing. End-to-end: none; no lane can
  make an Alkahest escrow fail, so no row is owed (the design's "Verification"), and the
  composed step is proven at application integration in sections 7 and 8.
  Done. End-to-end confirmed: none; no lane makes an Alkahest escrow fail. No
  `Owed by validation:` line. As for section 1, the relocked dependents are committed
  with section 3, so this commit alone fails `check-locks`.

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
  None`, `None` being both none and a record without the field. `register` already
  compared only its listed fields on a repeat and wrote nothing, so a later bound is
  kept out by construction; its docstring now says so. `freeze_unconfirmed_funding(
  negotiation_id, bound, *, expected_revision) -> Admission`: `retry` on a stale
  revision, `admitted` with nothing written for a resolved bound, otherwise the bound
  written under the revision through the record's own validation. Library integration, the record half of
  `test_unconfirmed_funding.py`: a record inserted without the key reads none; nine
  first/later combinations keep the first; changed timing still refused; freeze once,
  a second freeze and a stale revision changing nothing, two answers under one
  revision keeping the first, a number or none never replaced. A new record's JSON
  carries the key (`null` for none), so a 0.4.0 reader refuses it: the rollback the
  design names restores the backup. `arkhai-kit-deal-servicing` 0.5.0 → 0.6.0.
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
  Done: `resolve_correction` writes the controlling link onto the stored request in
  the classification's `UPDATE`, only where the request names none; it refuses a call
  naming another link than the one stored, both before and after classification, and
  admits an equal repeat. Outside the plan, needed by the link: `record_end`'s retry
  comparison ignores a link the stored request gained when a pending request is
  recorded again with none, so a pending request recorded again as first recorded (a
  site report replayed after its correction) stays idempotent rather than refused; a
  request first recorded with its link and retried without it is still refused. Library integration:
  `test_correction_adoption.py` — the existing adoption test (the site-report
  correction path: lawful and seller-failure, delivered or not, resolved twice) now
  asserts the link written, the attribution unchanged and the controlling end selected,
  with its filings as before; seller-failure resolution of a pending local end recorded
  at 110 and observed at 120 journals its `delivery_end(cause=payee)` filing on 110 with
  no physical intent added; another link refused, for a linked request and for one
  resolved without a link, with request, classification and revision unchanged; a
  still-pending controlling end refused (`_validate_controlling`); a linked request
  recorded again as first recorded admitted, a changed one refused, and one first
  recorded with its link refused when retried without it.
  `test_echo_selection.py`: a stop at exactly the local end's instant selected once
  linked, though `funding-unconfirmed:…` sorts first, nothing filed. `test-before` at
  the round's base fails the adoption tests and the echo test.
- [x] 3.3 Verify the section: `make -C kit/deal-servicing test` and `change-workflow run
  pre-commit end-delivery-when-funding-runs-out` passing. End-to-end: the echo's link is
  exercised by sections 9 and 10's first row in `e2e_vm_rate_servicing` and
  `e2e_bare_metal_rate_servicing`.
  Done: `make -C kit/deal-servicing test` 188 passed. End-to-end confirmed: sections
  9 and 10's first row in `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`. No
  `Owed by validation:` line.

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
  Done: `ServicingCycle(pool_bound=...)`, a `PoolBoundReader` answering a number,
  `None` or `PoolBound.UNAVAILABLE`. Differs from the plan: the default answers
  unavailable, not none, so a composition that wires no reader keeps a deal's bound
  unresolved rather than freezing none for its life, as D13 refuses. `reconcile` first
  calls it for an unresolved bound and freezes the answer under the read revision
  (section 3); while it answers unavailable nothing is recorded. Differs from the plan:
  a raising reader is caught and logged naming the deal, site and pool, and the rest of
  that deal's reconciliation (the term end included) still runs, the bound staying
  unresolved; letting it fail the whole step would have held the term end on a
  projection read. An answer that is no positive whole number, none or unavailable is
  refused and logged the same way. Library integration in `test_unconfirmed_funding.py`: unavailable
  twice, delivered with nothing recorded and the record still unresolved; unavailable,
  then 60 answered at 500 freezing 60 and recording the end at 360 that cycle, then
  3600 changing nothing; a raising reader logged, its deal unresolved and unended, the
  other deal on the page still ending at 360, and the deal's term end still recorded
  at 1000; a cycle with no reader leaving the bound unresolved and nothing recorded;
  answers 0, -60, 60.0 and `True` each refused, logged, the bound unresolved.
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
  Done: `_end_unconfirmed_funding` in local reconciliation, after admission and the term
  end. It reads `WatchSession.view` of `payment_record_ref(commitment)` (both added to
  `watch.py`, which now uses them itself) and records `funding-unconfirmed:<deadline>`
  at deadline plus N, source `pool`, cause `funding_unconfirmed`, actor the seller,
  evidence each rate part's snapshot reference, pending. Not the rule's: no bound, no
  saved view or no deadline, a deadline at or after the Agreement's end, a view showing a
  final stop, and — outside the plan — a deal whose selected end is already at or before
  the instant, which governs anyway and would otherwise gain a later request no read
  resolves; and, also outside the plan, a deal whose missed delivery deadline admission
  holds for a payment observation, which holds the rule as it holds the term end, since
  the later end would be selected in the deadline's place and filed beside it. Differs from the plan: the rule reads no read instant. Every verified read
  that confirms the deadline replaces the saved view or records the stop, and every
  other read leaves the same deadline, so the instant decides nothing; the evidence is
  the saved view's snapshot reference, which carries the snapshot's own sequence and
  observed instant. Differs too in the double: the payment authority is the rig's
  adapter double answering verified views shaped as the Arkhai payments adapter shapes
  a rate commitment's (per-part funded instant, stops, snapshot reference, the view's
  deadline), a refused view for an unverifiable snapshot, and a raised error out of
  reach; the real adapter over the payments contract fake is composed by the
  storefronts' application integration in sections 7 and 8. Library integration in
  `test_unconfirmed_funding.py`: out of reach past 300 with N 60 — nothing at 359, the end
  at 360 pending by a cycle at 361, nothing filed, the terminate intent at 360 and the
  physical port driven; recorded at 360 though the cycle runs at 700; a verified read
  at 305 showing 300 and no stop, and an unverified one, confirming nothing; a top-up to
  400 read at 301 moving the end to 460; a pool stating nothing, and a record written
  without the field, serving on to 900; a pending stop at 250 on a deal reserved
  through 400 counted from (end at 310) and never recorded; a deadline at the
  Agreement's end left to the term end; a view with no deadline and a deal with no
  saved view not the rule's; a view carrying a collection with an amount leaving no
  amount in the journal; a buyer surrender at 330 leaving no later end; an undelivered
  deal past its deadline at 200, its authority out of reach after a view funded through
  300, recording nothing at 361, then, once a read at 400 observes it, only the
  deadline's end at 200 and its one filing.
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
  Done: `_resolve_unconfirmed_funding`, run first in local reconciliation after the
  freeze. The earliest recorded `payment-stop:` request at or before the pending end
  decides: classified, the end resolves as its echo, linked, with its kind; pending, the
  end waits. With none, a saved view whose deadline is past the end resolves it as
  `unentitled_withdrawal` with `failure_filing(delivered=available)`. Library
  integration in `test_unconfirmed_funding.py`: funds had run out (the `terms` stop at
  300 recorded as exhaustion and selected, the 360 end linked and classified
  exhaustion, nothing filed, the terminate intent not restarted — the scenario "An
  authority stop read late governs"); in fact funded through 600 (seller failure, its
  filing on 360, delivered); a read showing 340, short of the end, deciding nothing; a
  final stop at 250 deciding the 310 end though reserved through 400; a buyer's stop
  nobody is entitled to, recorded pending, leaving the end pending across two cycles
  with nothing filed and no other end, then linked with `entitled_stop` once the
  classifier classifies it (differs from the scenario "The stop the end echoes is
  itself pending", which counts from a funded instant: the test counts from that
  pending stop at 250, the earliest instant of a deal reserved through 400, which
  exercises the same wait); a stop at exactly 360 leaving the local end selected at 360
  while pending, then selected itself once linked. Differs from the plan: the late-stop
  scenario is in `test_unconfirmed_funding.py`, not `test_final_stop.py`, which needed
  no case of its own.
- [x] 4.4 Hold the rule's place in the order: in
  `kit/deal-servicing/tests/integration/test_servicing_order.py`, the rule runs in the
  deal's local reconciliation after its authorities are read in the same cycle, its end
  torn down by that deal's own steps, and a recorded end still waits behind no authority
  read (the modified requirement's scenarios, re-verified with the rule present).
  Update `servicing.py`'s module and method docstrings to the order. Library
  integration.
  Done: `test_servicing_order.py`'s new case — a rate deal with a saved view funded
  through 300 and N 60, its payment authority out of reach at 361: the end recorded by
  reconciliation after the failed read and driven by the deal's second physical end,
  before the later deal's authorities are read. The existing order cases, the leading
  pass's "A recorded end waits behind no authority read" among them, pass with the rule
  present. The module docstring and `reconcile`'s state the order. Library integration;
  `test-before` at the round's base fails the new case on the order (no end recorded).
- [x] 4.5 Verify the section: `make -C kit/deal-servicing test`, the fresh-context check
  of the section's diff against D6, D10, D11 and D12, and `change-workflow run pre-commit
  end-delivery-when-funding-runs-out` passing. End-to-end: sections 9 and 10's rows in
  `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`; the existing
  `test_funds_exhausted.py` rows there re-verify the readable authority's stop governing.
  Done: `make -C kit/deal-servicing test` 233 passed (with section 5). End-to-end
  confirmed: sections 9 and 10's rows in `e2e_vm_rate_servicing` and
  `e2e_bare_metal_rate_servicing`, and the existing `test_funds_exhausted.py` rows there for
  the readable authority's stop. No `Owed by validation:` line. The fresh-context check
  and `change-workflow run pre-commit` are recorded with the commit.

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
  `terminal_settlement.py`, called as `(record, outcome, reason)`; the record read
  through `TerminalSettlementRecord`, a protocol of `obligation_ref`, `agreement_ref`,
  `collection_state` and `reclaim_state`; the classifier through `TerminalClassifier`,
  `(outcome, *, at, term_end) -> kind | None`, the signature of
  `classify_terminal_settlement`. A succeeded collection returns at once, silently; a
  succeeded reclaim is `reclaimed`; an outcome outside `TERMINAL_OUTCOMES` or a record
  with no obligation or Agreement is logged as a warning naming both and the outcome
  and ends nothing, as is an Agreement with no delivery record here, refused rather
  than raised into the worker's cleanup retries. The deal is `agreement_ref`, as both callbacks key it. Outside the
  plan: `prepare(conn, negotiation_id)` runs in the recording transaction before the
  delivery record is read, because the VM storefront registers delivery lazily
  (`record_delivery_end` calls `register_delivery`) and section 7 needs that hook. The
  request is recorded once per obligation, evidence the obligation, then
  `drive_physical(agreement)`. Library integration in `test_terminal_settlement.py`:
  `failed` at 400 (exhaustion, nothing filed, physical driven); `expired` at 1050 (the
  term end, the recorded term end still selected); `manual_required` and `collected`
  ending nothing, with no log at all; `terminal` and `ready` with a succeeded collection ending
  nothing with no log at all; `terminal` with a succeeded reclaim classified; a generic
  `terminal`, free text, no Agreement and no obligation each refused with the
  diagnosis; an unknown Agreement refused with its diagnosis; a pending
  `terminal:deal` end as a 0.4.0 VM storefront recorded it left as recorded and still
  selected by the step (differs from the scenario, whose WHEN is an upgraded storefront
  servicing the deal: no servicing cycle runs here; local reconciliation touches only
  its own `pool` and term-end requests, which `test_unconfirmed_funding.py` shows, and
  the VM storefront's site-report correction is composed and proven in section 7); two obligations each keeping their request, the
  earlier selected; a repeated report one request; `prepare` registering an
  unregistered deal before the end is recorded. Its tests import what only the change
  adds, so `test-before` would fail at collection and shows nothing more.
- [x] 5.2 Verify the section: `make -C kit/deal-servicing test` and `change-workflow run
  pre-commit end-delivery-when-funding-runs-out` passing. End-to-end: none; no lane can
  make an Alkahest escrow fail (section 2), and the composed step is proven at
  application integration in sections 7 and 8.
  Done: `make -C kit/deal-servicing test` 233 passed. End-to-end confirmed: none; no
  lane makes an Alkahest escrow fail. No `Owed by validation:` line.
  Round-1 triage fix (24 F2): a terminal report whose record names no obligation or no
  Agreement logs the diagnosed refusal even when its collection succeeded; the step
  checks the identifiers before it takes a succeeded collection as `collected`, which
  still wins over the reported outcome for a well-formed record and ends nothing
  silently. The refusal for such a record names no unnamed outcome, the decided
  outcome being `collected`. Library integration, `test_terminal_settlement.py`:
  `collected-no-agreement` and `collected-no-obligation` cases of
  `test_anything_else_ends_nothing_with_a_diagnosed_refusal`; `test-before` at
  `830df096c` fails exactly those two (no log line). `kit/deal-servicing` 242 passed.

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
  Done: `SiteProjectionState.pool_unconfirmed_funding(site_id, pool_id) -> int | None`
  through `projected_unconfirmed_funding`, unavailable raised as `PoolBoundUnavailable`, a
  `CapacityBindingError`, for a site holding no generation, a site the state does not
  hold, and an unreadable value (chained from `UnreadableUnconfirmedFunding`). Differs
  from the plan: unavailable is a raise, not a returned answer, as
  `pool_delivery_deadline` answers a site holding no generation, because
  `kit/capacity-publication` does not depend on `kit/deal-servicing` and so cannot answer
  its `PoolBound.UNAVAILABLE`; each composition maps the raise to it in the one reader it
  wires to both registration and its cycle (sections 7 and 8). Unit,
  `test_site_projection_state.py`: 900, `none`, no tag, no policy tags and a pool the
  generation does not carry; `'900'` and `0` unavailable; unavailable before the first
  generation, while the site fails, and for an unconfigured site; 900 once loaded with
  no call sent to the site; none after a generation dropping the pool. `make -C
  kit/capacity-publication test` 141 passed. `arkhai-kit-capacity-publication` 0.13.1 →
  0.14.0, its contracts floor raised to 0.6.0 and its exact core-storefront pin moved
  to 0.21.0 with core's bump, as each earlier core bump moved it. The four projects
  pinning capacity-publication exactly move their pins to 0.14.0, so each is bumped
  here, once for the change: `arkhai-vms-storefront` and `arkhai-bare-metal-storefront`
  0.31.1 → 0.32.0 (the minor bump sections 7 and 8 need; the VM storefront's exact
  bare-metal storefront pin moves with it), `arkhai-apicredits-storefront` 0.24.1 →
  0.24.2 (the pin alone), and the provisioning service, already 0.30.1. Every dependent
  is relocked with this section.
- [x] 6.2 Give `core/storefront` a synchronous lookup, usable inside a registration
  transaction on the storefront's own database, of a listing's trusted binding that
  answers its site and pool, a binding naming no pool, or no binding, never folding the
  last two together as `pool_id_for_listing`
  (`domains/vms/listings/src/arkhai_vms_listings/reconciler.py`) does; a failing
  lookup raises (D13, 14 F1). Verify with library integration in
  `core/storefront/tests/integration/` beside the existing binding cases: each answer against real
  persistence, and the binding unchanged by a conflicting site or pool.
  Done: `read_listing_binding(conn, listing_id) -> StorefrontListingBinding | None` in
  `core_storefront.sqlite_client`, on the caller's connection: a binding (its `site_id`
  and `pool_id`), a binding whose `pool_id` is `None` (bound to a resource, no pool), or
  `None` for no binding; a failing read raises. `SQLiteClient.load_listing_binding` now
  reads through it. Library integration, `test_domain_bindings.py`
  (`test_a_listing_s_binding_reads_inside_its_caller_s_transaction`): the three answers
  inside a `BEGIN IMMEDIATE` on the storefront's database after a conflicting site and a
  conflicting pool were refused, the binding read unchanged; a lookup on a database
  without the table raising. `make -C core/storefront test` 257 passed.
  `arkhai-core-storefront` 0.20.1 → 0.21.0; the storefronts raise their floors where
  they use it (sections 7 and 8).
- [x] 6.3 Verify the section: `make -C kit/capacity-publication test`,
  `make -C core/storefront test` and `change-workflow run pre-commit
  end-delivery-when-funding-runs-out` passing. End-to-end: sections 9 and 10's rows read
  their pools' bounds through this read in `e2e_vm_rate_servicing` and
  `e2e_bare_metal_rate_servicing`.
  Done: both suites pass (141 and 257) and `change-workflow run pre-commit` passes. The
  new tests import what only this section adds, so `test-before` would fail at
  collection and shows nothing more. End-to-end confirmed: sections 9 and 10's rows in
  `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`, once sections 7 and 8
  compose the read. No `Owed by validation:` line.
  Round-1 triage fix (24 F1), in section 1's projected read: `projected_unconfirmed_funding`
  decides on key presence, so a `pool_metadata` or `policy_tags` key present with null
  is unreadable, as any present value that is not a mapping is, and this read answers
  unavailable, keeping the deal's bound unresolved and read again; an absent key still
  answers none. The site omits a field it has no value for, so only malformed input
  carries the null, and reading it as none would freeze a configured bound as none for
  the deal's life. The other readers in `site_declarations.py` freeze nothing and keep
  reading null as empty. Unit, `test_site_declarations.py`: `null-metadata` and
  `null-policy-tags` cases of `test_metadata_that_cannot_be_read_is_unreadable_not_absent`;
  unit, `test_site_projection_state.py`: a null tag map answers `PoolBoundUnavailable`.
  `test-before` at `830df096c` fails exactly those cases (no raise), the capacity
  reader's with `TEST_BEFORE_DIST=dist-ci-kits`. `kit/resource-pools-contracts` 648
  passed, `kit/capacity-publication` 141 passed. No version bump: each package was
  bumped once for this change in sections 1 and 6.
  Fresh-context check of both triage fixes: nothing to fix; no producer, fixture or
  lane projects a null, and the reader has one production caller. Taken: its advisory
  that a collected record missing an identifier logged "not a named terminal outcome"
  for a generic `terminal` (24 F2's note under section 5). Declined: a null
  `pool_metadata` case at the capacity reader, the contract test covering that path.
  `change-workflow run pre-commit` for both fixes: `after-functional-change` passed
  (no lock changed), `pre-commit-functional` passed (`test` 624.7 s, the tree held),
  `pre-commit` passed.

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
  mapping section 6's `PoolBoundUnavailable` to `PoolBound.UNAVAILABLE`; `server.py`
  builds it over the app's `SiteProjectionState` and threads it through
  `build_settlement_runtime` and `build_vm_settlement_composition` (`pool_bound=`) to
  `VmDealLifecycle` and its `ServicingCycle`, and to the terminal step (7.2). Differs
  from the plan: `VmDealLifecycle.register`, the payments deal's registration at
  settle, builds its own `DeliveryRecord` as it already did, so it resolves the bound
  itself (`registration_funding_bound` over `read_listing_binding`, section 6, on its
  own connection) rather than through `register_delivery`; it reads the stored record
  first and reads the pool only for a new one, so a repeat keeps the first answer.
  `register_delivery(conn, negotiation_id, *, pool_bound=None)` records the bound the
  same way for the paths that register lazily; only the terminal step passes it a
  reader. Differs from the spec's "read … when it first registers the deal": the
  readerless callers — `admit_delivery` (delivery admission), `record_delivery_end`
  (refund completion) and `failure_actions._end_failed_delivery` — record the pool
  unresolved, which the next cycle freezes. A payments deal always registers through
  the lifecycle, with the reader, before its delivery is admitted, so only an Alkahest
  deal is first registered readerless, and the rule never ends one: it has no payment
  view. Threading the reader into the repository's admission was not worth that.
  Outside the plan: the capture rule both storefronts share is one kit function,
  `registration_funding_bound(listing_id, binding, read)` in
  `market_deal_servicing.servicing`, with `UntrustedListing` (a `ValueError`) for no
  trusted binding and a `ListingPoolBinding` protocol, so sections 7 and 8 record the
  bound by one rule rather than two copies; unit, `kit/deal-servicing/tests/unit/
  test_registration_funding_bound.py`, six cases, `make -C kit/deal-servicing test` 240
  passed (the kit is already 0.6.0 in this change). The settle route answers a refused
  registration as 409 with the diagnosis (`payment_settlement.py`, `_register`), both
  when first verified and when a stored receipt is revalidated. A refund still lands
  for such a deal: the refund path records the payment without the registration
  (`_record_verified(..., refunding=True)`), and `record_delivery_end` journals no end
  for a deal it cannot register, which was never delivered or serviced. Floors
  raised: `arkhai-compute>=0.5.0`, `arkhai-kit-deal-servicing>=0.6.0`,
  `arkhai-core-storefront>=0.21.0`; relocked.
- [x] 7.2 Wire the settlement worker's terminal callback to the kit's step (section 5),
  composed with the family classifier (section 2) and the VM physical end, and remove
  `_terminal_requires_lease_truncation` and `truncate_lease_for_terminal_settlement`
  from `settlement_composition.py` and whatever only they used, so VM ends no deal on
  `manual_required` and leaves no terminal end pending (D4, D14).
  Done: `vm_terminal_settlement(sqlite_client, *, pool_bound=None, physical=None)`
  builds the kit's `TerminalSettlement` over `classify_terminal_settlement`, the
  `EndService` over `VmPhysicalEnd`'s `drive_physical` (`physical`, by default over the
  storefront's own clients), the injected clock, and a `prepare` registering the deal
  through `register_delivery` with the reader, so a deal the worker settles before its
  delivery registered is registered inside the step's transaction; the worker's
  `on_terminal` is that step. A deal whose listing has no trusted binding stays
  unregistered: `prepare` logs it, and the step's own "no delivery record" refusal ends
  nothing, never raising for the worker to retry (D14). Removed
  `_terminal_requires_lease_truncation`, `truncate_lease_for_terminal_settlement`, the
  `on_terminal` closure, and `delivery_lifecycle.request_delivery_end`, which only the
  truncation used, with its now-unused imports; the unit test of the removed predicate
  in `tests/unit/test_settlement_composition.py` went with it.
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
  Done, application integration over the in-process app with real SQLite and the
  kit's payments engine behind `FakePaymentsClient`:
  `test_servicing_unreachable_authority.py`, over the recurring world wired with
  `pool_bound_reader` as `server.py` wires it: a deal from a pool stating the bound has
  no end at funded + bound − 1 with the authority unavailable; at funded + bound + 1 its
  end is recorded at funded + bound (`funding-unconfirmed:<funded>`, cause
  `funding_unconfirmed`), classification pending, its terminate intent at that instant
  dispatched to provisioning, nothing filed; readable again, the authority's `terms`
  stop at the funded instant governs, classified exhaustion, and the local end is its
  echo (`controlling_source_ref`), classified exhaustion, nothing filed. A deal from a
  pool stating `none` at term end − 1 has no end, no selected end and no termination.
  `test_lifecycle_cycle.py`: registration records 900 or none and a repeat neither
  reads again nor changes it; a registration while the read answers unavailable records
  the pool unresolved and a later cycle freezes 900, neither a changed pool (3600) nor a
  re-settle moving it; a binding naming no pool records none without a read; a deal
  with no trusted binding is refused by the settle route with 409 and the diagnosis
  "listing 'vm-payment-listing' has no trusted binding", with no delivery and no
  record; and such a deal is still refunded through the seller's typed client, whether
  the refused settle or the refund recorded its payment, reversed once, evidence
  `refunded`, no end journaled. `test_abandon_truncation.py`, library integration of
  `vm_terminal_settlement` against real SQLite and the VM physical end over the fake
  site's capacity runtime, passed as `physical` (it calls the step as the worker does,
  not through the typed client): `failed` before the Agreement's end records
  `settlement-terminal:obligation:…` cause `settlement_failed`, classified exhaustion,
  and drives the delivered lease's termination; with no reservation it is released;
  `manual_required`, `collected`, and `terminal` with a succeeded collection end
  nothing; a deal settled before its registration whose listing has no trusted binding
  is logged, nothing raised, recorded or asked of the site. Unit,
  `tests/unit/test_settlement_composition.py`: the composition's lifecycle and its
  servicing cycle hold the reader passed to `build_vm_settlement_composition`. The
  world's pool states 900 seconds and the payer's balance funds two of the hour's four
  periods, so funded + 900 falls before the term end. Differs from the plan: the
  seller's list shows the deal `repair_required` with its deadline at funded + bound,
  not `ending`, while the authority's reads go unanswered: the list's state reports the
  unanswered reads, and its deadline the end. Test seam added: the site double,
  `DeliverySite`, takes a `clock` stamping its activations, and the recurring world's
  `settlement` passes it the lifecycle's; the unreachable-authority tests hold that
  clock and the payments engine's at the Agreement's start, rounded up to the second,
  and move them only by setting them (an activation stamped at the wall clock ahead of
  a held clock left the delivery polling to the provisioning timeout).
  Correction (section 11's compliance check): the list's `repair_required` is not the
  unanswered reads'. The recurring world's deal names a dispute authority the
  storefront holds no credential for, so it lists `repair_required` before any outage;
  with a credential, a deal with the recorded end lists it as its `deadline` with
  `payment_running` among its `ending` codes, as the plan said. The test asserts only
  the deadline, and the `none` test's list probe, which asserted nothing the rule
  decides, is removed.
- [x] 7.4 Verify the section: the VM storefront's unit and integration suites and
  `change-workflow run pre-commit end-delivery-when-funding-runs-out` passing.
  End-to-end: section 9's rows in `e2e_vm_rate_servicing`; the VM lane's Alkahest
  markers (`e2e_deal` among them) re-verify a collected settlement ending nothing.
  Done: `make -C domains/vms/storefront test-unit test-integration` 1170 passed (1
  skipped) and 744 passed; `test_servicing_unreachable_authority.py` passed thirty runs in a row
  with the held clock; `change-workflow run pre-commit` passing. The new tests import what only this
  section adds, so `test-before` would fail at collection and shows nothing more.
  `test_negotiate_controller.py::TestNegotiateNew::
  test_an_exact_retry_is_answered_from_the_recorded_round` failed once in an earlier
  full run and passed alone three times; it touches nothing this change does. End-to-end
  confirmed as planned: section 9's rows in `e2e_vm_rate_servicing`, and the VM lane's
  Alkahest markers for a collected settlement. No `Owed by validation:` line.

## 8. The bare-metal storefront's registration capture, cycle reader and terminal step

Delivers the same for the bare-metal composition (D1, D4, D13, D14). Implements the same
requirements as section 7, for bare metal. Touches `domains/bare_metal/storefront`
(`runtime.py`, `lifecycle.py`, `lifecycle_records.py`) and its integration tests.

- [x] 8.1 Add the port beside the `delivery_deadline_for_pool` wiring in `runtime.py`,
  wired to the site projections' pool-bound read, and pass it with the binding lookup
  to `register_agreement` (`lifecycle_records.py`), recording the bound as section 7.1
  does, a deal with no trusted binding refused with a diagnosis and a failing lookup
  failing the registration (D13); pass the read to the composition's `ServicingCycle`.
  Done: `pool_bound_reader(site_projections)` in `lifecycle_records.py` maps section
  6's `PoolBoundUnavailable` to `PoolBound.UNAVAILABLE`, as VM's does. Differs from the
  plan: the port is the bare-metal `SQLiteClient`'s `pool_bound` (a constructor
  argument), not the settlement composition's, because a bare-metal deal is first
  registered at acceptance, inside `record_bare_metal_settlement_acceptance`'s
  transaction, which the database client owns; `build_runtime_from_configuration`
  wires it beside `delivery_deadline_for_pool`, over the same projection state.
  `register_agreement(..., pool_bound=None)` records the bound through the kit's
  `registration_funding_bound` over `read_listing_binding` on the registration's own
  connection, on the first registration only: a later one reads the stored bound and
  reads nothing, so a binding removed after acceptance never refuses a later
  registration. `BareMetalLifecycle.binding` passes the same reader, and
  `servicing()` hands it to its `ServicingCycle`. A deal with no trusted binding
  raises `UntrustedListing` from the first registration, which rolls back the
  servicing records and the settlement record acceptance writes in that transaction
  (the agreed terms are committed before it). It is unreachable in practice: opening
  a negotiation copies the listing's binding, and nothing deletes a binding. Floors
  raised: `arkhai-compute>=0.5.0`,
  `arkhai-kit-deal-servicing>=0.6.0`, `arkhai-core-storefront>=0.21.0`; relocked
  (the package is already 0.32.0 in this change, section 6).
- [x] 8.2 Wire `on_terminal` in `runtime.py` to the kit's step, composed with the family
  classifier and the bare-metal physical end, keeping its call to the accepted
  servicing's own `terminal`; remove its `local_end` for `expired`, `reclaimed` and
  `failed` and whatever in `lifecycle.py` only it used, so a `failed` before the
  Agreement's end is exhaustion, not the term end (D4, D14).
  Done: the worker's `on_terminal` is the runtime's `settlement_terminal(record,
  state, reason)`, which runs the kit's `TerminalSettlement` over
  `classify_terminal_settlement`, the lifecycle's `end.drive_physical` and the
  lifecycle clock, then the accepted entry's own `terminal`. No `prepare`: bare metal
  registers at acceptance. The `local_end` call is gone from it. Outside the plan's
  wording but within its decision: the Alkahest entry's own `terminal` also ended the
  lease, through `FulfillmentService.end_lease` and `local_end`, recording a second
  end classified `terms`, which the spec's "by no other route" refuses; that entry's
  `terminal` now ends nothing, and `end_lease`, which only it called, is removed with
  the now-unused `_UNCOLLECTED_ENDS`. `local_end` stays: the refund's `end_delivery`
  (`settlement_stages.py`, through `runtime.py`) still uses it. The callback is a
  runtime method rather than a closure so tests reach it as the worker does; the
  Alkahest lease tests in `tests/test_alkahest_lifecycle.py` call it rather than the
  entry's `terminal`.
- [x] 8.3 Prove both through the bare-metal storefront's typed lifecycle client, at
  application integration, the cases of section 7.3 in
  `domains/bare_metal/storefront/tests/integration/test_servicing_composition.py`,
  `test_lifecycle_ends.py` and `test_lifecycle_database_execution.py`.
  Done, application integration over the running bare-metal app (`recurring_world`),
  real SQLite and the kit's payments engine behind `FakePaymentsClient`, in
  `test_servicing_composition.py`: acceptance records 900, none for `none`, and none
  for a pool stating nothing, and a later registration, which the buyer's lifecycle
  read through the typed client makes, neither reads nor changes it; a pool unreadable at acceptance is recorded unresolved with the binding's
  site and pool, the next cycle freezes 900, and a changed read (3600) moves nothing;
  a deal from a pool stating 900, funded through two of its hour's four periods, has
  no end at funded + 900 − 1 with the authority unavailable, its end at funded + 900
  (`funding-unconfirmed:<funded>`, cause `funding_unconfirmed`) pending at funded +
  900 + 1 with its terminate intent dispatched to provisioning, the seller's list
  showing `repair_required` with deadline funded + 900, nothing filed; readable
  again, the `terms` stop at the funded instant governs, classified exhaustion, the
  local end its echo; a deal from a pool stating `none` at term end − 1 has no end
  and no termination. Library integration of `register_agreement` on the world's
  database: a binding naming no pool records none without a read, and no trusted
  binding refuses the registration with its diagnosis, recording nothing.
  `test_lifecycle_ends.py`, library integration of the runtime's terminal callback
  over an Alkahest deal settled through the routes (`test_alkahest_lifecycle`'s
  `_settled`, whose helpers it imports), called as the worker calls it, not through
  the typed client: `failed` before the Agreement's end records its one end,
  `settlement-terminal:<obligation>` cause `settlement_failed`, classified exhaustion,
  and tears the lease down once; `manual_required`, `collected`, and `terminal` with
  a succeeded collection record no end and terminate nothing. The registration tests
  stand a reader in for the database's (`world.db.pool_bound`) to count reads or answer
  unavailable. Unit,
  `tests/test_app_composition.py`: the configured runtime's database and its servicing
  cycle read the pool's bound through its projection state, unavailable mapped.
  Differs from the plan: nothing in `test_lifecycle_database_execution.py`, whose
  tests hold the executor with a busy writer and have no case these rows fit; and the
  list shows `repair_required`, not `ending`, as in section 7. Test seam added: the
  world's site, `WorldSite`, takes a `clock` stamping its activations, and
  `recurring_world` passes it the lifecycle's; the world wires its database's reader
  to its projection state and states `unconfirmed_funding_seconds` on its pools. The
  test of a binding naming no pool binds the listing again, since a binding is
  immutable.
  Correction (section 11's compliance check): as for section 7.3, the world's deal
  lists `repair_required` for its dispute authority's missing credential, not for the
  unanswered reads; `test_servicing_composition.py` asserts only the deadline, and its
  `none` test's list probe is removed.
- [x] 8.4 Verify the section: the bare-metal storefront's unit and integration suites and
  `change-workflow run pre-commit end-delivery-when-funding-runs-out` passing.
  End-to-end: section 10's rows in `e2e_bare_metal_rate_servicing`; the bare-metal
  lane's Alkahest markers (`e2e_bare_metal_payment_deal` among them) re-verify a
  collected settlement ending nothing.
  Done: `make -C domains/bare_metal/storefront test` (its one entry point, unit and
  integration together) 786 passed; the two new integration files passed fifteen runs in
  a row; `change-workflow run pre-commit` passing. The new tests import what only this
  section adds, so `test-before` would fail at collection. End-to-end confirmed as
  planned. No `Owed by validation:` line.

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
  `vms/rate_servicing/`, each with its own host, pool, resource and GPU model
  (`A30`, `B300`, `RTX 4500 Ada`, the filter spec's last unused VM models) in
  `host_registry.py`. The shared stages in `rate_servicing_stages.py`:
  `Unconfirmed06_StorefrontReadsTheFundedInstant` steps servicing inside the first
  period and checks the storefront's lifecycle read (itself a live verified read)
  shows the part, and the view's deadline, funded through the first reservation (two
  periods from its start), as the snapshot reports it; that the step saved it is shown
  only by the end falling at it plus 900; `Unconfirmed07_PaymentAuthorityOutOfReach` installs the unavailable rule;
  `Unconfirmed08_EndedAtTheBound` sets lane time to that instant plus 900 − 1 and
  steps (no end), then to the instant plus 900 and steps, the rule's match count rising
  across that step: the end recorded there,
  cause `funding_unconfirmed`, source `pool`, nothing filed, and the teardown
  dispatched (`begin_teardown`); `Unconfirmed09_FundsHadRunOut` removes the rule and
  steps: the snapshot's `terms` stop at the instant settling two periods
  (`assert_funds_exhausted`) and the storefront's recorded end that stop, nothing
  filed; `Unconfirmed09_SellerFailureFiled` removes the rule and steps: the part
  running with no stop, reserved as far as `Reservation06` answered and past the
  recorded end, the recorded end still the local one,
  one filing accepted, the mediation double's one case filed by the payee, and its
  record's claim `delivery_end`, cause `payee`, `delivered` true, at the recorded end
  (`producer_assertions.assert_seller_failure_filed`, added);
  `Unconfirmed08_NoneServesOn` sets lane time to the instant plus 900 + 300 and steps:
  no end, nothing filed, the lease still `active`; `Unconfirmed09_ReadableAgain`
  removes the rule and steps: still delivered. The exhausted row funds the second payer
  with the first reservation's price alone (`Unconfirmed00`, sharing a funding helper
  with `Exhaustion00`), and reserves (`Reservation06`, which adds nothing) before the
  read; the funded and `none` rows reserve through the Agreement's end after the read,
  so the storefront does not see it before the outage; the `none` row then ends at the
  maximum term (`MaximumTerm07`/`08`). No route reads a classification, so what the
  rows show of it is bounded: the exhausted row's "nothing filed" would hold for an end
  classified lawful at once too, and its stop governs on time either way, so only the
  funded row's filing shows the end was pending, not lawful; "classified exhaustion"
  rests on the buyer's read (`Exhaustion08`) and the storefronts' application tests.
  The `none` row cannot tell `none` from a bound never captured (both serve on); the
  two 900-second rows show the bound is captured. Differs from the plan: the rows' pools
  alone do not carry the bound to the deal, since the rate rows' seller-created
  listings were bound to their resource with no pool, and a binding naming no pool
  reads none (the first run recorded `unconfirmed_funding_seconds: null`); a purchase
  whose pool states a bound now lists its resource under its pool too
  (`VmPurchaseDriver.listing_resource`); an operator meets the same rule, which section
  11's "Pool definitions" states. The pool tag is written through
  `register_e2e_pool(unconfirmed_funding=...)` from the driver's `unconfirmed_funding`,
  which `RateRow` sets. `e2e-tests` raises its `arkhai-kit-resource-pools-contracts`
  floor to 0.6.0 for the tag's constant; relocked. `e2e-tests` takes no version bump,
  being unpublished, as earlier changes left it. The three modules passed on a fresh
  stack (100 passed); `make -C e2e-tests test-unit` 1623 passed (1 skipped).
- [x] 9.2 Verify the section: `e2e_vm_rate_servicing` passing in full on a fresh stack,
  `make -C e2e-tests test-unit`, and `change-workflow run pre-commit
  end-delivery-when-funding-runs-out` passing. End-to-end: `e2e_vm_rate_servicing`,
  which validation's pipeline run must show passing.
  Done: `make -C e2e-tests test-e2e-vm E2E_MODULE=e2e_vm_rate_servicing` on a fresh
  stack, run under this change's own Compose project (`E2E_VMS_PROJECT=edwfro-vm`) and
  taken down after, 408 passed; `make -C e2e-tests test-unit` 1623 passed;
  `change-workflow run pre-commit` passing. End-to-end confirmed:
  `e2e_vm_rate_servicing`, its three new modules among the rest. No `Owed by
  validation:` line.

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
  Done, system level, lane-double evidence: `test_funding_unconfirmed_exhausted.py`,
  `test_funding_unconfirmed_funded.py` and `test_funding_unconfirmed_none.py` under
  `bare_metal/rate_servicing/`, each the VM twin's order over section 9's shared stages,
  unchanged, with the bare-metal lane's holds, publication stages
  (`BareMetalRateListingPublished`, `BareMetalPublicationClosesListing`) and marker. The
  pool's tag is written at seeding: `BareMetalComputeDealDriver.unconfirmed_funding`
  adds it to the row's own pool's policy tags, which `RateRow.unconfirmed_funding`
  sets. Unlike the VM rows, nothing else is needed: a bare-metal listing is derived from
  its pool, so its binding names the pool, and the exhausted row's end falling at the
  bound shows the pool's bound reached the deal through that binding (at acceptance, or
  on a later cycle's retry: the row cannot tell which). The rows' conftest gains the
  lane's `mediation_target`, which `Unconfirmed09_SellerFailureFiled` reads. The order
  block in `test_recurring_purchase_stages.py` now holds the three orders for both
  lanes' modules. Docstrings only, outside the section's files: the VM twins' and the VM
  conftest's `mediation_target` wording corrected with their bare-metal copies.
  The three modules passed on a fresh stack, under this change's own Compose project
  (`E2E_BARE_METAL_PROJECT=edwfro-bm`), 100 passed.
- [x] 10.2 Verify the section: `e2e_bare_metal_rate_servicing` passing in full on a fresh
  stack, `e2e_vm_rate_servicing` still passing where section 9's shared stages changed
  since it ran, `make -C e2e-tests test-unit`, and `change-workflow run pre-commit
  end-delivery-when-funding-runs-out` passing. End-to-end:
  `e2e_bare_metal_rate_servicing`, which validation's pipeline run must show passing.
  Done: `make -C e2e-tests test-e2e-bare-metal E2E_MODULE=e2e_bare_metal_rate_servicing`
  on a fresh stack, 628 passed, the stack taken down after; `e2e_vm_rate_servicing` not
  run again, since section 9's shared stages are unchanged since its full run (408
  passed); `make -C e2e-tests test-unit` 1638 passed (1 skipped); `change-workflow run
  pre-commit` passing. End-to-end confirmed: `e2e_bare_metal_rate_servicing`, its three
  new modules among the rest. No `Owed by validation:` line.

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
  Done. "Pool definitions" gains a bullet for the tag: D9's 900 as a worked instant,
  the refused values and `invalid_unconfirmed_funding`, its capture at a deal's first
  registration (a VM payments deal at settlement, a bare-metal deal at acceptance) from
  the pool its listing's binding names (a pool-derived listing bound to its pool, a
  listing created through the route to the pool its `capacity_source` names, and one
  naming only a resource reading none, section 9's finding), a later tag change moving
  nothing, an unreadable projection read again each cycle, and choosing N. Differs from
  the plan: "Serving rate deals" gains a subsection of its own, "A deal whose funding no
  read confirms", beside "Leases the storefront has not delivered", rather than lines
  in its introduction: the end, its pending classification, the site holding no
  deadline, the seller's list showing the recorded end as the deal's `deadline` with
  `payment_running`, both resolutions and a read resolving neither, and a storefront
  not running ending nothing. The upgrade entry follows "Delivery deadlines at the
  site"; an obligation left `manual_required` is ended, where it must be, at the site,
  since the storefront's interrupt route ends only a payments deal. The compliance
  check found two claims of the first draft the code contradicts — a list state of
  `repair_required` taken from sections 7.3 and 8.3's test worlds, and that interrupt
  route — both corrected, with the two storefronts' tests (7.3, 8.3) and five
  advisories (an unresolved bound taking an edited value, an invalid value an earlier
  site stored, the teardown's time beside N, a read resolving neither, bare metal's
  0.4.0 `failed` ends). Outside the plan: the VM storefront's missing count of
  obligations waiting for an operator is recorded as unowned work in
  `openspec/changes/README.md`. Each claim checked against the code: the record's field and 0.4.0's
  `DeliveryRecord` at `marketplace-v0.4.0`; both capture points
  (`VmDealLifecycle.register`, `register_agreement`); the seller list's state
  (`seller.py`); 0.4.0's VM callback ending every uncollected outcome pending with the
  worker's reason as its cause, and bare metal's `local_end` for `expired`,
  `reclaimed` and `failed` classified the term end, both at `marketplace-v0.4.0`; the
  bare-metal system status's `settlement_manual_required`, which the VM storefront has
  no counterpart for; the interrupt route's refusal of a deal not on Arkhai payments
  (`api.py`, `admin_controller.py`); the seller list's `ending` codes (`seller.py`);
  and the listing route's `capacity_source.pool_id` reaching the binding
  (`publication_binding.py`). `make check-doc-citations
  CHANGE=end-delivery-when-funding-runs-out` passes. The VM storefront's
  `test_servicing_unreachable_authority.py` (4 passed) and the bare-metal storefront's
  `test_servicing_composition.py` (15 passed) pass with the corrected assertions.
- [x] 11.2 Redraw `converge-ongoing-compute-leases`' archived
  `diagrams/06-funds-exhausted.*` as a `rate-deal-funding-unconfirmed.drawio` source and
  its `.svg` export in this change's `diagrams/`, showing D11's timeline — the saved
  funded instant, the failed or unconfirming reads, the end at the instant plus N
  pending, the physical end, and both resolutions — drawn as the `deal-lifecycle`
  companion's rate-deal diagrams draw their parties, the archived pair left where it
  is. Verify the export is generated from its source, as
  [`diagrams.md`](../../../docs/guidance/repository/diagrams.md) asks.
  Done: `diagrams/rate-deal-funding-unconfirmed.drawio` and `.svg`, on the same five
  lifelines, page and step spacing as `deal-lifecycle`'s rate-deal pairs: the 11:58 read
  saved, the 12:05 read failing or confirming nothing, the end recorded at 12:15
  pending by the 12:16 cycle, the lease terminated, then either the `terms` stop at
  12:00 governing with the end its echo and nothing filed, or a read funded through
  13:00 resolving the end as the seller's failure with its `delivery_end(cause=payee)`
  filing. The archived pair is untouched. The export embeds its source and was
  rendered from it by a generator that reproduces every existing rate-deal export, and
  every archived one, byte for byte from its source; no renderer is committed, as none
  was for the pairs before it, and no rasterizer was at hand, so the layout was checked
  by its coordinates rather than by eye.
- [x] 11.3 Verify the section: `make check-doc-citations
  CHANGE=end-delivery-when-funding-runs-out`, `make check-guidance`, and
  `change-workflow run pre-commit end-delivery-when-funding-runs-out` passing.
  End-to-end: none; documentation only.
  Done: both checks pass, and `change-workflow run pre-commit` passes. End-to-end
  confirmed: none. No `Owed by validation:` line.

## 12. Closeout

- [ ] 12.1 Comment hygiene: run `make check-comment-hygiene`; any finding, or a comment
  this change added that names a change, task, review or migration, returns the change
  to implementation.
- [ ] 12.2 Import placement: check the imports this change added in
  `kit/resource-pools-contracts`, `kit/resource-pools`, `domains/compute`,
  `kit/deal-servicing`, `kit/capacity-publication`, `core/storefront`, both compute
  storefronts and `e2e-tests`; one that should move returns the change to
  implementation.
- [ ] 12.3 Documentation compliance: re-check D1–D15 against
  [`openspec/README.md`, "Documentation placement"](../../README.md#documentation-placement)
  and the workflow's placement rules, and confirm each permanent document written
  describes the current state with no wording relative to the change.
- [ ] 12.4 Narrative compression: shorten completed-task notes to final behaviour,
  material evidence, deferred work and destinations, moving any rationale into
  `design.md` first.
- [ ] 12.5 Roadmap currency: in `docs/development/ROADMAP.md`, Goal 8 ("Sell compute by
  the period until either party stops"), remove this change's open-gap row from the
  table and its name from "Done when"'s list, and state in the goal's current state
  what landed: a funded instant no read confirms ending at its pool's bound, resolved by
  the authority's later read; the pool tag; one terminal-settlement step in both
  storefronts; the lane rows as lane-double evidence (D8). Name the update in the design
  promotion record.
- [ ] 12.6 Campaign index currency: update this change's row in
  `openspec/changes/README.md` and the Goal 8 campaign's dependency graph, and run
  `make check-change-index`; name the update in the design promotion record.
- [ ] 12.7 Packaging: run `make check-packaging` and resolve every failure; run
  `make check-architecture-change CHANGE=end-delivery-when-funding-runs-out`; run
  `make check-agent-skills` only if the change touched `.agents/`, `.claude/` or
  `.codex/`, and say whether it did.
- [ ] 12.8 End-to-end pipeline: record the pipeline run the latest passing validation
  gathered, its result, and the scenarios that exercise this change —
  `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`, with sections 9 and 10's
  rows, and the Alkahest markers sections 7 and 8 name — from that validation's record;
  every row is lane-double evidence and no live scenario is owed (D8); a run that could
  not be made is recorded as unrun with its cause.
- [ ] 12.9 Promotion: write the permanent documents and complete the design promotion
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
- [ ] 12.10 Guidance placement: read any guidance the change or its promotion touched
  against the layer test, and run `make check-guidance`.
- [ ] 12.11 Documentation citations: run `make check-doc-citations
  CHANGE=end-delivery-when-funding-runs-out` and resolve every match, then
  `change-workflow check citations` and `change-workflow openspec validate
  end-delivery-when-funding-runs-out --strict`.
- [ ] 12.12 Archival: `change-workflow openspec archive end-delivery-when-funding-runs-out -y`,
  merging the `deal-lifecycle`, `settlement-servicing`, `resource-pool-management` and
  `test-compatibility` deltas.
