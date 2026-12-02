# Tasks

Each section bumps the version of every package it changes, once per change, as
[`package-versions.md`, "A version changes when its contents change"](../../../docs/guidance/repository/package-versions.md#a-version-changes-when-its-contents-change)
asks; `make check-version-bumps`, which `change-workflow run pre-commit` runs, holds it.

## 1. The servicing pass and the unanswered-filing code

Delivers D7's leading physical pass and D11's fifth ending code, in the kit and both
storefronts. Implements `deal-lifecycle`'s modified "Each deal's servicing steps run in
one kit-owned order" and "The seller half lists deals". Touches `kit/deal-servicing`,
`kit/deal-lifecycle-contracts`, `kit/deal-lifecycle-client`, and the two compute
storefronts' integration tests.

- [x] 1.1 In `kit/deal-servicing/src/market_deal_servicing/servicing.py`, make
  `ServicingCycle.cycle` drive `EndService.drive_physical` for every deal on the page,
  each in its own error isolation, before `discover` and the per-deal steps, which keep
  today's order; update the module and method docstrings to the new order (D7). Verify
  with library integration in `kit/deal-servicing/tests/integration/test_servicing_order.py`:
  a later deal with an end recorded before the cycle has its `terminate` dispatched
  before any authority read or respondent listing while every authority hangs; a deal
  whose own payment read records a stop is torn down in its own steps, before later
  deals' steps; a failing physical end in the leading pass skips no other deal's (the
  delta's scenarios "A recorded end waits behind no authority read" and "An end a deal's
  own read discovers is torn down after its steps").
  Done: `ServicingCycle.cycle` drives every page deal's `drive_physical` first, through
  the same per-step isolation (`_step`), logged as `physical end`. Library integration,
  `test_servicing_order.py`: passed (9). New: `test_a_recorded_end_waits_behind_no_authority_read`
  (every payment, dispute and respondent read hangs; the later deal's end is dispatched,
  then discovery's listing starts), `test_an_end_a_deal_s_own_read_discovers_is_torn_down_after_its_steps`,
  `test_a_failed_physical_end_in_the_leading_pass_skips_no_other_deal_s`. Three existing
  cases now count the leading pass (three physical ends per deal with a pending end, not
  two). `change-workflow run test-before` at `acede8734`: the ordering cases and the three
  recounted ones fail; the own-read case passes there, as it should — it pins the
  unchanged per-deal order.
- [x] 1.2 In `kit/deal-lifecycle-contracts/src/market_deal_lifecycle_contracts/models.py`,
  add `filing_unanswered` to `EndingCode` and its text, "A filing of the deal's own has
  no answer from the dispute authority.", to `ENDING_TEXT` (D11). Confirm
  `kit/deal-lifecycle-client` interprets no code itself and renders reasons through
  `DealSummary.ending_reasons`. Verify with the contracts' unit tests: every
  `EndingCode` has its text, and a `DealSummary` listing `filing_unanswered` validates
  only while `ending`.
  Done; `kit/deal-lifecycle-client` names no code in its source and renders through
  `DealSummary.ending_reasons`. Unit, contracts: passed (60). New:
  `test_an_unanswered_filing_is_listed_only_while_ending` and a served page listing
  `filing_unanswered` read back exactly (`test_shipped_reads.py`); the existing
  `test_every_ending_code_has_text` holds the new code to its text. Client unit suite: passed (5). Versions: contracts 0.4.0
  (the incompatible wire step); `deal-servicing` 0.5.0 and client 0.2.1 requiring
  contracts `>=0.4.0`; both storefronts 0.31.0 requiring `deal-servicing>=0.5.0`, the
  contracts `>=0.4.0` and the client `>=0.2.1`, the VM storefront's pin on the
  bare-metal storefront moved to 0.31.0.
- [x] 1.3 In `kit/deal-servicing/src/market_deal_servicing/seller.py`, have
  `_outstanding` name `filing_unanswered` for any `delivery_end` filing intent whose
  outcome is neither accepted nor rejected — unsent, waiting for the Agreement's start,
  pending or unknown — reading the journal's filing intents, in `_list` and in
  `_ended`, which the unserviceable report uses (D11). Verify with library integration
  in `kit/deal-servicing/tests/integration/test_watch_and_seller.py`: the delta's
  scenarios "A filing waits for the Agreement's start" and "A filing's answer was
  lost", a filing of unknown outcome, an accepted filing whose case is closed listed
  `ended`, a rejected filing still repair required, and an unserviceable deal with an
  unanswered filing still reported.
  Done: `_outstanding` takes the deal's `FilingProgress` list (`_filings`, every journaled
  `filing` intent, which the journal admits only as the deal's own `delivery_end`) and
  names `filing_unanswered` for any outcome neither accepted nor rejected; `_list`
  reads the filings once for both the code and the summary. Library integration,
  `test_watch_and_seller.py`: passed (17). New: the filing waiting for the Agreement's
  start (the dispatcher's unjournaled wait; ended once accepted and its case closed),
  the lost answer resolved under its key (then `case_open`, then `ended`), a filing the
  authority holds `pending`, a rejected filing still repair required, and an
  unserviceable deal kept in the report until its filing is answered. test-before at
  `acede8734`: the four `filing_unanswered` cases fail; the rejected case passes there.
- [x] 1.4 Prove both through each storefront's typed lifecycle client, at application
  integration: in the VM storefront (`domains/vms/storefront/tests/integration/test_lifecycle_cycle.py`
  and `test_lifecycle_ends.py`) and the bare-metal storefront
  (`domains/bare_metal/storefront/tests/integration/test_servicing_composition.py` and
  `test_lifecycle_ends.py`), a deal ended before its Agreement's start is listed
  `ending` with `filing_unanswered`, and a deal with a recorded end is torn down by a
  cycle whose authorities do not answer before any read times out.
  Done, application integration: each outcome is read through the seller's typed
  `SellerLifecycleClient` over the storefront's routes. The deal is ended through the
  composed seller half's `record_operator_end`, as the storefronts' existing cycle cases
  do. VM, in `test_lifecycle_cycle.py` (not `test_lifecycle_ends.py`, whose harness has
  no dispute credential); its harness mounts no administrator cycle route, so the cycle
  is stepped on the composed `VmDealLifecycle`, as the module's other cases step it:
  `test_a_recorded_end_is_torn_down_before_any_authority_read` (payments double
  `unavailable`, a mediation transport answering nothing; the termination is dispatched
  before any payments read or mediation request, both attempted after, and the typed read
  shows `tearing_down`) and
  `test_a_deal_ended_before_its_agreement_s_start_is_ending_with_its_filing_unanswered`,
  for which `_harness` in `test_payment_settlement.py` gained `start`, passed to `_seed`.
  Bare metal, in `test_lifecycle_dispatch.py` (not `test_servicing_composition.py` or
  `test_lifecycle_ends.py`, since its `harness`, `_mediation` and `step` helpers live
  there), each cycle stepped through the typed admin client: the same teardown case, and
  `test_a_deal_whose_filing_is_unanswered_is_listed_ending` — differs from the plan: the
  bare-metal harness fixes the Agreement's start at acceptance, so its storefront shows a
  filing whose answer never came (`["case_unobserved", "filing_unanswered"]`, outcome
  `unknown`), and the before-start case is the kit's and the VM storefront's. The
  existing physical-failure cases in both storefronts count three physical ends.
  test-before is no evidence here: run against `acede8734` with
  `TEST_BEFORE_DIST=dist-ci-kits`, the VM storefront resolved the checkout's
  `deal-servicing` 0.5.0 wheel under the base's `>=0.4.0`, so only the `start` seam's
  absence failed; the kit's test-before shows the behaviour is new.
- [x] 1.5 Verify the section: `make -C kit/deal-servicing test`,
  `make -C kit/deal-lifecycle-contracts test`, `make -C kit/deal-lifecycle-client test`,
  both storefronts' integration suites, and `change-workflow run pre-commit
  converge-ongoing-compute-leases` passing. End-to-end: none of the existing markers
  asserts `filing_unanswered` or the pass order; the rate rows of sections 5 and 6
  exercise both once deployed (`e2e_vm_rate_servicing`, `e2e_vm_rate_dispute`,
  `e2e_bare_metal_rate_servicing`, `e2e_bare_metal_rate_dispute`).
  Done: `kit/deal-servicing` passed (144), contracts (60), client (5), the VM storefront
  (663) and the bare-metal storefront (699), and `change-workflow run pre-commit`, whose
  only failure is the expected citation of
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which section 7
  creates. End-to-end scenarios confirmed as planned: none today; the rate rows of
  sections 5 and 6 exercise both once deployed.

  Handoff:
  - The relock after the contracts' bump touched every lockfile resolving
    `arkhai-kit-deal-lifecycle-contracts`; `make dist-ci-kits` then `make dist-domains`
    rebuild the wheels the storefronts' suites install (the VM storefront pins the
    bare-metal storefront exactly).
  - `change-workflow run test-before` cannot show a storefront test failing before a kit
    change while the checkout's `.dist` holds the newer kit wheel: the base's lower bound
    resolves it. Show it at the kit, as here.
  - The bare-metal `harness` fixes the Agreement's start at acceptance; a case needing a
    later start goes through `recurring_world(clock=...)` or the VM harness's `start`.
  - Pre-commit validates a fixed tree: an edit during its run, `tasks.md` included,
    aborts the evidence run.

## 2. A revised `delivery_end` filed at once

Delivers D6's adapter path and D14's `describe` client method. Implements
`deal-lifecycle`'s modified "Filing identities and revised requests are safe across
callers" and "Revised cases carry their prior rulings". Touches `kit/arkhai-mediation`
and the two compute storefronts' integration tests.

- [x] 2.1 In `kit/arkhai-mediation/src/market_arkhai_mediation/adapter.py`, replace the
  `repair required: delivery-end revision requires resolved prior rulings and effects`
  answer in `MediationAdapter.submit`: adopt a filed `delivery_end` equal to the claim,
  whoever filed it; otherwise file the claim at once as a new case, its single-writer
  reservation and idempotency key bound to its own fixed request, staying `Pending`
  only while the caller's own earlier `delivery_end` filing is of unknown outcome; keep
  `repair required` only for a mapping the adapter cannot prove safe (D6). The filing
  carries no reference to an earlier case. Verify with library integration in
  `kit/arkhai-mediation/tests/integration`, replaying the vendored traces: a payee
  claim after the buyer's `delivery_end(cause=payer)` case and after the seller's own
  earlier filing is filed as a second case, never refused; an equal claim adopts the
  filed case; a revision behind an unknown earlier filing of the same caller stays
  pending; a buyer's claim after a seller's case is filed too (the delta's scenario "A
  changed claim follows a filed one").
  Done: `MediationAdapter.submit` adopts the latest filed `delivery_end` equal to the claim,
  by either party; otherwise it takes a writer reservation keyed by the claim
  (`mediation-delivery-end:<sha256([identity, claim])>`, owner the operation key and
  filing, as before but per claim) and files under the same digest as its idempotency
  key. "The caller's own earlier filing of unknown outcome" is kept as numbered order
  slots in the caller's operation store (`_earlier_claim_unresolved`), checked before the
  claim's writer reservation is taken: a claim walks them until it finds its own or a
  free one, and a slot holding a claim the record does not show answers `Pending`. A
  store marketplace 0.4.0 (kit 0.3.1) wrote holds one writer per Agreement, an owner
  digest under `mediation-delivery-end:<identity>`, and no slots; any other store holds
  `slotted` there. That writer's own operation goes on to the slots; every other claim
  waits until a `delivery_end` is on the record. This path retires once no store
  marketplace 0.4.0 wrote can hold an unresolved original: two marketplace releases
  after the one first carrying kit 0.4.0, its row added to the release handbook's
  "Compatibility to retire" at closeout (8.9). After that, such a store's original is
  not waited for. New durable keys go into the caller's operation store, the claim's
  writer and the `mediation-delivery-end-order:*` slots, with no schema change; D12's
  "Persistence: none" names no store table. No path answers `repair required`
  now: a filed entry is a verified signed record whose claim the schema requires, and
  the adapter's own refusals stay those of an invalid request. Library integration,
  `make -C kit/arkhai-mediation test`: passed (130). `test_semantic_filing.py`: a
  changed claim after a filed original is a second case whose filed request is the claim
  alone; a changed claim behind an unsent earlier filing stays pending, then is filed
  after it; a store holding only the released adapter's reservation holds a changed
  claim back until its original is filed, while that original, retried, files; a payee claim after the buyer's
  `delivery_end(cause=payer)` case and a buyer's claim after the seller's are each filed;
  an equal claim adopts the other party's case with no write. `test_ruling_traces.py`:
  the adapter surface now files the second claim of `manual-second-mechanical-claim` and
  `operator-nets-earlier-ruling` itself, the producer's later checkpoints then matching.
  test-before at `96433de38`: those four filing cases and both trace replays fail; the
  adoption case passes there, as it pins unchanged behaviour. Version: 0.4.0; both
  storefronts require `arkhai-kit-arkhai-mediation>=0.4.0`. The buyers' bounds stay
  `>=0.3.1`, no buyer code having changed; the pre-commit relock moves their locks to
  0.4.0. `kit/arkhai-mediation/README.md` describes the filing as it now is, what SCM
  relies on the authority for, and `describe()`.
- [x] 2.2 Add `describe()` to `MediationClient`
  (`kit/arkhai-mediation/src/market_arkhai_mediation/client.py`), reading the
  authority's public description route and returning its `Description`, validated
  against the vendored schema (D14). Verify with the kit's tests against the vendored
  vectors' `description`, and a refusal of a body the schema refuses.
  Done: `describe()` reads `GET /`, where the authority serves its description (as
  `docs/attachments/vm-end-classification/readiness.py` reads it), validates it as the
  vendored `Description` and returns it as schema data, not a generated model — the kit
  keeps advertisements as validated data (`schema/SOURCE.md`); a description naming
  another authority than the pinned one is refused. `_request` now validates through a
  shared `_document`. Library integration, `tests/integration/test_describe.py` (the
  client over an in-process transport, as `test_case_read.py`): the vectors' description
  returned as served from `GET /`; a body missing a field refused; another authority
  refused. test-before: all fail. Unit, `tests/unit/test_advertisement.py`: an unpublished
  `automatic_rulings` value and an extra field refused by the schema.
  The vendored schema holds `automatic_rulings` to its one published value, so an
  authority advertising R4's value fails `describe()` until the schema is re-vendored;
  section 5's scenario reads the advertisement through it.
- [x] 2.3 Prove the revision through each storefront at application integration: in the
  VM storefront (`domains/vms/storefront/tests/integration/test_lifecycle_mediation_trust.py`
  or `test_lifecycle_ends.py`) and the bare-metal storefront
  (`domains/bare_metal/storefront/tests/integration/test_lifecycle_mediation_trust.py`),
  a deal holding the buyer's accepted surrender case whose site report proves an
  earlier seller failure files the payee's `delivery_end` as a new case, is listed with
  that case open, never repair required, and records the delivery end a programmed
  ruling of it applies, classified as a ruling, sending no stop or reverse of its own.
  Done, application integration, in a new module in each storefront,
  `tests/integration/test_lifecycle_revision.py` (the `test_lifecycle_mediation_trust.py`
  modules hold CA-bundle cases and no deal flow): the buyer ends delivery through its typed
  `LifecycleClient` and files its `delivery_end(cause=payer)` case through its own adapter;
  a signed site report of a `force_release` before that end arrives (VM through the
  composed ingress, bare metal through the site's signed callback route); two servicing
  cycles (VM on the composed lifecycle, bare metal stepped through the typed admin client)
  file the payee claim at the failure's instant as a second case and read it back; the
  seller's typed list shows `ending` with `case_open`, `open_cases` naming that case, and
  its filing accepted; a programmed operator ruling's `end_delivery` is then recorded as a final
  request classified `ruling` (read from the journal) and the case read closed through the
  typed read, with no payments write after the report. Both run on `injected_source`, the
  VM Agreement starting at its instant (`start=`); each records the deal's availability,
  which neither harness's delivery double records. The bare-metal `harness` now publishes
  the mediation contract's own authority (`_option()` in
  `test_payment_settlement_client.py`), so the fake's signed records verify there, and the
  buy-command case there renders that authority's `params`.
- [x] 2.4 Verify the section: `make -C kit/arkhai-mediation test`, both storefronts'
  integration suites, and `change-workflow run pre-commit converge-ongoing-compute-leases`
  passing. End-to-end: none today; `e2e_vm_rate_dispute` and
  `e2e_bare_metal_rate_dispute` exercise it once sections 5 and 6 add row 2 and row 3's
  revision, and `e2e_vm_live_dispute` live, through section 5's scenario.
  Done, under one known exception: `kit/arkhai-mediation` passed (130),
  `kit/deal-servicing` (144), the VM storefront (664) and the bare-metal storefront
  (700), and `change-workflow run pre-commit`, whose one failure is the expected
  citation of section 7's attachment, which that section creates. End-to-end scenarios
  confirmed as planned.

  Handoff:
  - A claim's writer reservation is now keyed by the claim. Marketplace 0.4.0's
    per-Agreement reservation is still honoured as an original, the adapter alone
    holding a changed claim back only until any `delivery_end` is on the record. The
    store names no claim for that writer, and the record's actors are accounts the
    adapter cannot tell apart, so after the other party's case the order rests on the
    storefront's dispatcher retrying the unanswered original first (22 F1; see the
    round 1 triage note below).
  - An earlier claim of the caller's that the authority refused outright holds every
    later claim `Pending`, since the operation store answers only whether a key holds
    a digest, and reading a key writes it when absent. In the storefront the refusal
    is terminal and the deal repair required; the buyer kit files one claim.
    Releasing the slot needs a store read, which the `OperationStore` port lacks. This
    departs from the delta's "pending … while … of unknown outcome" for a refused claim;
    declined from the fresh-context check for the round's triage, the fix being a read
    on the port in `kit/deal-lifecycle` and each store.
  - The bare-metal revision test sends the site report through the storefront client's
    typed `notify_lease_ended`, added in round 1's triage (22 F2; see the note below).
  - Declined from the fresh-context check: the VM revision test hands the site report to
    the composed ingress, since the `make` harness mounts no lease-report route;
    `test_lifecycle_ends.py` proves that route.
  - For section 5: the vendored schema holds `automatic_rulings` to its one published
    value, so `describe()` refuses an authority advertising R4's value. 5.4's scenario
    must either run against a re-vendored publication carrying that value, or read
    that refusal as the requirement unproven; re-vendoring follows
    `kit/arkhai-mediation/schema/SOURCE.md`.
  - The mediation fake signs with the vectors' key only: a harness whose Agreement
    names another `record_key` reads none of its records (the bare-metal harness did,
    which is why its filings once answered "signed record unavailable").
  - The storefront's list reflects the authority view the cycle's read saved, and the
    read precedes filing dispatch, so a case the cycle filed is listed after the next
    cycle.

  Round 1 triage fixes (review 22, at `515c6c9d5`):
  - 22 F1, the owner's choice D, then (i): a writer reservation marketplace 0.4.0's
    adapter recorded names no claim, so once the buyer's case is on the record the
    adapter alone cannot hold a changed claim behind its unanswered original. The
    order is the storefront's: `SellerServicing.dispatch_filings` sends a deal's later
    filing only once every earlier one is accepted or rejected, reporting it pending,
    unsent, until then. Sending in journal order alone did not suffice, since an
    original whose attempt fails at the adapter's authority read never takes its order
    slot (found by the fix's fresh-context check). The adapter's rule is unchanged; its
    docstring states the reliance, the delta's "Filing identities and revised requests"
    requirement gains the storefront's obligation and a scenario, and `design.md`
    records the decision under D6. Tests: library integration,
    `kit/deal-servicing/tests/integration/test_filing_order.py` (a later filing held
    while an earlier one is unknown; and composed with the real mediation adapter and
    contract fake, a 0.4.0 reservation, the buyer's case and the original's read
    failing once, filed buyer, original, changed claim), both failing on `515c6c9d5`;
    library integration, a `test_semantic_filing.py` case for the adapter's half (the
    original's retry takes slot 0 after the buyer's case and holds the changed claim
    while unknown), which passes on `515c6c9d5` too, as it pins unchanged adapter
    behaviour.
  - 22 F2: the storefront client gains `notify_lease_ended` (async and sync; client
    0.31.0), which the provisioning service's `LeaseEndReportDestination` and the
    storefronts' lease-end report tests now send through, the bare-metal example too;
    only the rejection-path route sweeps in `test_administrator_reach.py` still build
    the request. Tests: unit, a client byte-equivalence case in
    `core/storefront-client/tests/test_lifecycle_auth.py`; unit,
    `provisioning/compute/service/tests/unit/services/test_lease_end_route.py`, holding
    the client's route and operation equal to `LEASE_ENDED_CALLBACK`; both fail on
    `515c6c9d5`.
  - Suites: `core/storefront-client` 76, `kit/arkhai-mediation` 131, `kit/deal-servicing`
    146, provisioning service unit 686 and integration 622 (under
    `ACTIVE_PROFILES=mock`), bare-metal storefront 700 and VM storefront 1863, all
    passing. `change-workflow run pre-commit`: after-functional-change passed;
    pre-commit-functional passed (check-packaging, and `test` in 485s); pre-commit's
    only failure is the expected citation of section 7's attachment,
    `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which that
    section creates.
  - Fresh-context checks: the first found the dispatcher hole above, which the owner
    chose (i) for; a stale client README version; the bare-metal example's raw call;
    a dispatcher test whose expected keys came from the order it tested; and this note
    missing. The second found the delta's obligation scoped to 0.4.0 reservations
    where the code holds every filing, a design sentence saying a held filing waits a
    cycle where it goes out in the same pass, and the kit README silent on the hold.
    All fixed.

## 3. The site's sends to a storefront held by a pause

Delivers D8's provisioning half. Implements `physical-provisioning`'s added "A storefront
hears from its site only through steps a pause holds". Touches
`provisioning/compute/src/compute_provisioning/lease_lifecycle.py`,
`provisioning/compute/service/src/compute_provisioning_service/services/operator_events.py`,
`provisioning/compute/service/src/compute_provisioning_service/services/capacity_reservation_watchdog.py`,
the service's composition (`container.py`, `app_runtime.py`) and system routes
(`controllers/system_controller.py`), `provisioning/compute/contracts` (`routes.py`,
`system.py`) and `provisioning/compute/client`.

- [x] 3.1 Make the lease lifecycle's inline delivery (`_deliver_events`, through the
  composed `EventDeliveryWorker.deliver`) send nothing while event delivery is paused,
  leaving the recorded events for `POST /api/v1/system/event-delivery/run-cycle`; a pause
  holds the inline sends that start after it is acknowledged, an inline delivery already
  under way may complete, and the worker's gate keeps counting its timer cycles only
  (D8, 13 F2). Unpaused, delivery stays inline. Verify with application integration in
  `provisioning/compute/service/tests/integration`: with event delivery paused, a
  terminate, a retry-release and a force-release each record their events and send
  nothing to a stub storefront peer, and one `run-cycle` delivers each with its original
  identity and instant; a stepped lease-watchdog cycle the same; unpaused, a terminate's
  report is delivered before it returns (the delta's first three scenarios).
  Done: the hold is in `EventDeliveryWorker.deliver`, which the lease lifecycle's
  `deliver_events` reaches through the composition: while paused it runs no consumer
  and reports none, the pause read on the event loop before any hand-off to a thread, so
  a `deliver` asked for after the pause answered is held and one already handed off
  completes; `run_cycle` runs paused or not; the gate still counts timer cycles only.
  `lease_lifecycle.py` and `container.py` change only in docstrings; `app_runtime.py`
  is untouched, and `main.py`, which the plan did not list, passes the new watchdog
  accessor to the system routes (3.2). Application integration, through the typed
  clients against the composed service with the storefront peer double at its client's
  transport, new module
  `provisioning/compute/service/tests/integration/test_paused_site_sends.py`: with event
  delivery paused, a terminate, a retry-release and a force-release each record and send
  nothing, then one `run-cycle` sends what they recorded — the terminate's report byte
  for byte as kept, at its original instant after time moved on, and its callback; the
  force-release's report, checked for its cause, and its callback; the retry's callback
  (a `release_failed` transition sends a lease-end report too, before the pause, so the
  retry case reads only what reaches the peer after it). A `check-leases` cycle stepped
  with event delivery and the lease watchdog paused records the release and sends
  nothing; the cycle then sends the report, its `effective_at` the lease's end, and the
  callback. Unpaused, a terminate's report and callback have reached the peer when it
  returns. `change-workflow run test-before` at `acede8734`: the four paused cases fail;
  the unpaused case passes there, as it pins unchanged behaviour.
- [x] 3.2 Give the capacity-reservation watchdog a gate its timer holds at while paused,
  and pause, resume and one-cycle routes beside the lease watchdog's, each a route
  contract in `provisioning/compute/contracts` bound by a typed method of
  `provisioning/compute/client`, answering `paused` and `at_gate` as
  `WorkerPauseResponse` does (D8). Verify with application integration through the typed
  client: paused and at its gate, the watchdog records no expiry of a hold past its
  time, and one stepped cycle expires it and records its event (the delta's scenario
  "The capacity-reservation watchdog is held").
  Done: `CapacityReservationWatchdog` gains `pause`, `resume`, `is_paused`, `is_at_gate`
  and `run_cycle` (its production cycle, `expire_due_holds`); its timer waits out its
  interval through an event a pause sets, as the event delivery worker's does, and holds
  at a gate read again after each wake. Routes
  `POST /api/v1/system/capacity-reservation-watchdog/{run-cycle,pause,resume}`, each
  answering `WorkerPauseResponse` (the cycle too: `expire_due_holds` reports nothing, so
  `contracts/system.py` is unchanged), their contracts in `PROVISIONING_ROUTE_CONTRACTS`
  among the administrator's operations, and `run_capacity_reservation_watchdog_cycle`,
  `pause_capacity_reservation_watchdog` and `resume_capacity_reservation_watchdog` on
  both the async and sync family clients. Application integration, same module,
  `test_the_capacity_reservation_watchdog_is_held`, on the harness's composed watchdog,
  which runs no timer task: paused and at its gate, with time past a hold's expiry and
  no cycle stepped, the hold stays `reserved` with no `site.lease_ended` event; one
  stepped cycle answers held, and before the resume the hold is lapsed
  (`hold_expired`) with its `site.lease_ended` event recorded. test-before: fails (the
  routes answer 404). Unit, new `service/tests/unit/services/test_capacity_reservation_watchdog_gate.py`,
  the timer loop with its cycle held on an event as the convergence gate's unit tests
  run it: a paused timer runs no cycle until resumed, a cycle in flight keeps a paused
  watchdog off its gate, a pause straight after a resume holds the cycle it woke, and
  an explicit cycle never counts; test-before fails there on the missing `pause`.
  Unit, `test_system_controller.py`: the three routes answer 503 with no watchdog
  composed. Versions: `arkhai-compute-provisioning-contracts` 0.19.0; client 0.14.0 and
  service 0.30.0, each requiring contracts `>=0.19.0`, the service the client
  `>=0.14.0`; `arkhai-compute-provisioning` 0.31.1 for its docstring.
- [x] 3.3 Verify the section: the provisioning service's, contracts' and client's unit and
  integration suites and `change-workflow run pre-commit converge-ongoing-compute-leases`
  passing. End-to-end: every compute-lane marker meets the site's sends; section 4 holds
  them and steps event delivery, after which `e2e_deal`, `e2e_bare_metal_mock_deal`,
  `e2e_bare_metal_payment_deal`, `e2e_vm_recurring_purchase`,
  `e2e_bare_metal_recurring_purchase`, `e2e_vm_rate_servicing` and
  `e2e_bare_metal_rate_servicing` exercise them.
  Done: `provisioning/compute/service` unit passed (682) and integration (621),
  `provisioning/compute/contracts` (180), `provisioning/compute/client` (88) and
  `provisioning/compute` (624), and `change-workflow run pre-commit`, whose one failure
  is the expected citation of section 7's attachment. No end-to-end run in this
  section: until section 4 holds event delivery in the lanes, every compute-lane marker
  runs the unpaused path, and the markers named above take the held one once it does.

  Handoff:
  - A `release_failed` transition records a lease-end report as well as its
    `provisioning.lease_release_failed` event, so a lane stage that fails a release
    with event delivery held has a report waiting for its next event-delivery step.
  - The client and the contracts change together: `make dist-compute-provisioning-client
    dist-compute-provisioning-service`, then `make lock`, rebuilds what the service and
    e2e suites install; the e2e project's bound on the client is section 4's to raise.
  - The harness composes the capacity-reservation watchdog but runs no timer task, so
    any timer behaviour is proven at unit level, the cycle replaced as the convergence
    watchdog's gate tests replace it.

## 4. The lanes hold the site's sends

Delivers D8's lane half and the rule it writes. Implements `test-compatibility`'s modified
"Scenarios hold shared services for the whole module". Touches
`e2e-tests/tests/e2e/roles/helpers/compute_deal.py`, the compute lanes' `conftest.py`
files (`e2e-tests/tests/e2e/roles/scenarios/vms/`, `.../bare_metal/` and the rate and
dispute subdirectories), `e2e-tests/tests/unit/test_scenario_lane_holds.py`, the stages
that wait for a release or a report, `docs/guidance/engineering/system-tests.md` and
`docs/guidance/repository/deterministic-tests.md`.

- [x] 4.1 Add `event_delivery_held` and `capacity_reservation_watchdog_held` hold helpers
  beside `lease_watchdog_held` in `compute_deal.py`, with their assertions, and the lanes'
  fixtures of the same names, the VM lane's also holding Alice's provisioning timers; take
  them in every compute-lane module, listed with the other holds (D8). Verify with
  `e2e-tests/tests/unit/test_scenario_lane_holds.py`, extended to require both of every
  compute-lane module and Alice's provisioning holds of every VM-lane module, failing on
  a module that omits one (the delta's scenario "A compute-lane module omits a hold"),
  and `e2e-tests/tests/unit/test_scenario_holds.py` and
  `test_scenario_cleanup_order.py` passing.
  Done: `event_delivery_held`, `capacity_reservation_watchdog_held`,
  `assert_event_delivery_held` and the step `deliver_site_events` in `compute_deal.py`
  (no stage depends on the capacity-reservation watchdog being held beyond the module
  rule, so it has no read-back helper); each lane's conftest builds
  `event_delivery_held` and `capacity_reservation_watchdog_held` on them, and the VM
  conftest adds `alice_provisioning_client` (moved there from `test_multi_registry.py`)
  and `alice_provisioning_held`, which holds Alice's convergence, lease watchdog, event
  delivery and capacity-reservation watchdog through the four helpers in one
  `ExitStack`. Every module either lane's marker expression selects (24 VM, 10 bare
  metal) lists the new holds beside `lease_watchdog_held`. Outside the plan: the
  assertions read the holds back through the provisioning service's status, which now
  reports `event_delivery` and `capacity_reservation_watchdog` (`running`, `paused`, the
  watchdog `disabled` when its setting turns it off), healthy either way —
  `system_status.py`, the container's and the harness's composition; service unit
  `test_system_status.py` (the new parametrized case) and application integration
  `test_paused_site_sends.py::test_status_reads_back_the_event_delivery_and_reservation_watchdog_holds`,
  through the typed client: passed. e2e unit (source and setup-plan checks, no services):
  `test_scenario_lane_holds.py`, requiring both new holds of every compute-lane module and
  Alice's two of every VM-lane module (a planted VM plan lacking
  `alice_provisioning_held` names it), `test_scenario_holds.py` (the new pause operations
  and routes refused outside the helpers and hold fixtures; each lane conftest's new
  fixtures built on helpers), `test_scenario_cleanup_order.py` and
  `test_hold_helpers.py` (each new hold resumes after a failing module, its wait for the
  gate being `_until_held`'s, already proven; the event-delivery read-back refuses
  `running`): passed.
  `change-workflow run test-before` of `test_scenario_lane_holds.py` at `acede8734`: both
  lanes' checks fail there, naming every module and each hold it lacks.
- [x] 4.2 Make every stage that waits today for a site's report or release step event
  delivery once instead: the VM lifecycle deal's Stage12c
  (`e2e-tests/tests/e2e/roles/scenarios/vms/lifecycle_deal.py`), the bare-metal mock
  deal's Stage12e (`test_bare_metal_mock_deal.py`), the bare-metal payment deal's
  `_release` (`test_bare_metal_payment_deal.py`), the recurring-purchase and rate stages
  that prove a release (`e2e-tests/tests/e2e/roles/helpers/recurring_purchase_stages.py`
  and the rate stages), and the VM cleanup that releases reservations through the site's
  release route (`e2e-tests/tests/e2e/roles/scenarios/vms/conftest.py`,
  `release_reserved_resources`) (D8; the delta's scenario "A release reaches the
  storefront by a step"). Correct the comment in `e2e-tests/tests/e2e/roles/helpers/buy.py`
  that says the settle request dispatches the fulfillment before it answers, which is
  not so for VM Alkahest. Verify by running each touched marker against its lane locally
  (`make -C e2e-tests test-e2e-vm` and `test-e2e-bare-metal`, `E2E_MODULE` naming the
  markers) and by validation's pipeline run.
  Done: each stage that waited for the capacity-released stage event now steps one
  event-delivery cycle (`deliver_site_events`) and reads the storefront once: the VM
  lifecycle deal's Stage12c, the bare-metal mock deal's Stage12e and the payment deal's
  `_release`, each asserting the hold first, and the shared `Stage11b` in
  `compute_deal_stages.py`, through which the recurring-purchase, rate, dispute and
  canonical deal modules release, and which steps without asserting the hold because the
  real-host modules no lane selects reuse it with no event-delivery hold (a manual cycle
  waits for a timer cycle of the same consumer, so the read after it is current either
  way). Beyond the plan's list, two stages that waited the same way: the buyer-CLI
  deal's own Stage11b (`test_full_deal_buyer_cli.py`) and the forward deal's Stage13c
  (`delivery_timing_deal.py`). `release_reserved_resources` takes `provisioning_client`
  and steps one cycle after its fleet-wide release, inside the hold, so what it records
  is sent within the module; no test shows a storefront recording those reports (see
  the unowned row below). Stages reading a
  deal's site reports after a servicing step (Stage12b, Stage12d) need no step: the
  storefront's recovery reads the report back from the lease in that cycle. `buy.py`'s
  comment now says a storefront may answer the settle request before dispatch, as the VM
  storefront does for Alkahest. System level, both lanes run locally in full against
  stacks built from this tree, under project names of the change's own
  (`E2E_VMS_PROJECT=coc-converge-vm`, `E2E_BARE_METAL_PROJECT=coc-converge-bm`), each
  taken down after: VM lane 516 passed, bare-metal lane 251 passed, the holds logged as
  taken and 20 and 8 delivery steps logged. Found on the way and recorded as unowned
  work in `openspec/changes/README.md`: after a lane's first step, the lease-end report
  consumer selected reports and delivered none, which the code explains — both
  storefronts answer a report for a reservation they hold no deal on with 404, which
  that consumer reads as an older receiver and parks the destination; deals settle
  through the storefronts' lease reads, as the lanes show.
- [x] 4.3 Write the rule into the guidance (D8): in
  `docs/guidance/engineering/system-tests.md`, "A scenario is a sequence of state
  changes", that a request a test makes may carry its own effect into the service it
  addresses and any further delivery from that service to another is a pausable step
  the test takes, with a neutral example; in
  `docs/guidance/repository/deterministic-tests.md`, "Pause the loop, then advance it
  explicitly", the capacity-reservation watchdog's row in the control table, event
  delivery and that watchdog among the holds every compute-lane module takes, and the
  rule's instance here. Verify with `make check-guidance` and `make check-doc-citations
  CHANGE=converge-ongoing-compute-leases`.
  Done: `system-tests.md`, "A scenario is a sequence of state changes", states the rule
  with an order service notifying a warehouse, linking its service half, which
  `test-seams.md`, "Pause the loop, then advance it explicitly", gains as a trap (a
  pause holding the timer alone lets requests send) — beyond the plan, placed by the
  fresh-context check; `deterministic-tests.md`, "Pause the loop, then advance it
  explicitly", gains the capacity-reservation watchdog's row, the event-delivery row's
  inline hold, both holds and Alice's provisioning in the module rule, the instance
  here (`deliver_site_events`, the VM cleanup's step, reports read through a servicing
  step's lease read, the parked destination stated as a fact), linking
  `physical-provisioning`'s companion for what the service records and sends, and the
  helpers, fixtures and read-backs, with the shared stage's unasserted step. `make check-guidance`: passed; `make check-doc-citations
  CHANGE=converge-ongoing-compute-leases`: only section 7's attachment missing.
- [x] 4.4 Verify the section: the e2e unit suite (`make -C e2e-tests test-unit`) and `change-workflow run pre-commit converge-ongoing-compute-leases`
  passing. End-to-end: every compute-lane marker takes the new holds; the release
  stages run in `e2e_deal`, `e2e_bare_metal_mock_deal`, `e2e_bare_metal_payment_deal`,
  `e2e_vm_recurring_purchase`, `e2e_bare_metal_recurring_purchase`,
  `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`, which validation's
  pipeline run must show passing.
  Done: `make -C e2e-tests test-unit` passed (1340, 1 skipped), the provisioning
  service's unit (685) and integration (622) suites, and `change-workflow run
  pre-commit`, whose one failure is the expected citation of section 7's attachment.
  End-to-end scenarios confirmed as planned, and every other compute-lane marker takes
  the new holds too; both lanes passed locally in full, and validation's pipeline run
  is the evidence the plan names. The fixes after the lane runs — an unused import,
  comments, the cleanup's step through `deliver_site_events`, status taking both
  workers as required, the capacity-reservation read-back removed — change no lane
  behaviour, and the lanes were not run again.

  Closeout (8.9) also owes `ARCHITECTURE.md`'s description of the event-delivery pause
  and the two new status checks, added to its list.

  Handoff:
  - The lane stacks' project names can be overridden on the `make` command line, as
    above; the host ports (8545, 8080, 8081) and the bare-metal stack's `anvil`
    container name stay fixed, so no other lane may run on the host meanwhile.
  - A stage shared with real-host modules cannot assert the event-delivery hold; it
    steps unconditionally. A stage that runs only in lane modules asserts it.
  - The parked lease-end destination (unowned row in `openspec/changes/README.md`) means
    a lane stage cannot rely on a pushed report reaching the storefront; it reads reports
    through a servicing step's lease read, as every stage here does.

## 5. The VM lane's rows and the revision's live verification

Amended after its session stopped part-way (the handoff below): what it left moved to
sections 5a to 5f, each sized for one session.

Delivers D9's VM rows, D10's lane-only setup option, row 3's revision (D6) and D14's live
verification scenario. Implements `test-compatibility`'s added "The remaining rate rows are
qualified on lane time" (its VM rows and the both-lane rows' VM half) and modified "Rate
deals and dispute filings are verified live against a prepared topology". Touches
`domains/vms/storefront/storefront.bob.lane.toml`,
`e2e-tests/tests/e2e/roles/scenarios/vms/rate_servicing/`, `.../vms/rate_dispute/`,
`.../vms/live/`, the shared stage helpers, `e2e-tests/pyproject.toml` and
`e2e-tests/Makefile`.

- [x] 5.1 Add the lane's setup-priced option: the VM lane storefront declares
  `setup = true` beside `[charged, returned]` in `storefront.bob.lane.toml` only, with a
  recurring clause pricing a setup amount, every existing row keeping today's setup-free
  option (D10). Verify that the existing rate rows' fixtures select the setup-free
  option and that the storefront starts with the declaration (its startup refusal
  passes).
  Its evidence passed and its work is committed in progress (`bca2e178b`); the
  pre-commit and fresh-context check it still owes are section 5a's. Done: `storefront.bob.lane.toml` declares `setup = true`; the clause's setup amount is
  the row's, not the storefront's: `RateTerms` (`recurring_purchase_stages.py`) gains
  `setup_amount`, which `recurring_settlement` writes as the clause's
  `recurring.setup_amount` and `check_recurring_option` holds the published option to
  (absent for every other row), and a rate row states it on its `RateRow`
  (`SETUP_AMOUNT`, USD 0.10, in `rate_servicing_stages.py`). The recurring purchase's
  stages read the rate part by `RateTerms.rate_part`, after the setup's once part:
  `Recurring04` (mandate, receipt, payer's drop including the setup), `Recurring06`,
  `Recurring07` (the setup line, and an initial reserve that excludes it, as the buyer
  prints it), `Recurring08` and `Recurring09` (the setup charge not returned by a stop).
  System level, the VM lane locally under `E2E_VMS_PROJECT=coc-converge-vm`: the
  storefront started with the declaration, and `e2e_vm_rate_servicing` passed in full on
  a fresh stack (217), its existing rows' options checked setup-free.
  `test_domain_stack_configuration.py` already drops the lane's `rate_servicing` table
  from its comparison with `storefront.bob.toml`, and passed.
- [x] 5.2 (Its three remaining rows moved to section 5a.) Add the servicing rows to `vms/rate_servicing/` under `e2e_vm_rate_servicing`,
  each on its own deal on lane time with every timer held: the baseline's setup variant;
  the buyer's earlier stop during a spot notice; the on-demand notice refused at
  `market-storefront deals preempt`, naming `delivery_end`; an undelivered rate deal past
  its delivery deadline, filed at the Agreement's start, setup returned with
  `delivered: false`; both orders of an activated deal never available, the setup
  variant among them; a late start and an end inside a period at the maximum term (D9,
  D10; the delta's scenario "A setup charge is returned for a deal never delivered").
  Verify each locally with `make -C e2e-tests test-e2e-vm E2E_MODULE=<marker>`.
  In progress, four rows of seven written and passing; the rest not started:
  - Written, each a module in `vms/rate_servicing/` under `e2e_vm_rate_servicing`, its
    stages in `rate_servicing_stages.py`, its order in
    `tests/unit/test_recurring_purchase_stages.py`, its host, pool, resource and GPU
    model in `host_registry.py`: `test_setup_baseline.py` (the recurring purchase on the
    setup-priced option, ended by the buyer's stop; `SetupBaseline11` holds the once
    part kept, nothing reversed or refunded); `test_notice_buyer_stop.py`
    (`Preemption07`, then `Recurring08` before the notice is due; `NoticeBuyerStop09`
    holds the payer's stop standing once lane time passes the notice's instant);
    `test_notice_refused.py` (`NoticeRefused07`: the storefront refuses the on-demand
    notice naming `delivery_end`, nothing reaches the payments double, then the buyer's
    stop); `test_maximum_term_late_start.py` (`LateStart08` moves lane time 120s past
    the Agreement's start before convergence activates the deal; `LateStart09` holds the
    Agreement's end inside a period of the late part, returned) — one row for "a late
    start and an end inside a period", since the late start is what puts the end inside
    a period. System level, the VM lane locally, on a fresh stack: `e2e_vm_rate_servicing`
    passed (217). Differs from the plan: the refused notice is sent through the typed
    seller lifecycle client, the call `market-storefront deals preempt` makes, as the
    preemption row sends its notice; the command itself signs with the storefront's own
    configured signer and settings, which the harness container does not hold.
  - Not started: the undelivered rate deal past its delivery deadline (setup returned,
    `delivered: false`), and both orders of an activated deal never available (the setup
    variant among them). Each needs a ruling programmed from the producer's traces
    (`payee-filed-undelivered-capped-penalty`, `payee-filed-delivered-keeps-setup` in
    `kit/arkhai-mediation/src/market_arkhai_mediation/contract_data/mediation.vectors.json`), and the never-available orders a
    lane mechanism holding `available` back after activation, which no stage has yet:
    the create gate (`Stage07a`) held past the deadline gives the undelivered row, not an
    activated one.
- [x] 5.3 (Moved to sections 5b to 5e.) Add the dispute rows to `vms/rate_dispute/` under `e2e_vm_rate_dispute`, each
  ruling programmed at the mediation double from the producer's published traces and
  gated with `pause_before_effects` where servicing is stepped while it waits: the
  buyer's end with the payment authority unreachable; the site's end of a lease the
  storefront has not heard of — event delivery held, the buyer's `market end` case, the
  report delivered by a step, the payee's revision ruled mechanically and netted (D6,
  D8); a lost filing answer and a held ruling's resend on a rate deal, and earlier
  evidence after a filed end revised (row 3); a spot seller's emergency filing and the
  ends of the penalty's cap, the setup charge alone held among them; a seller that never
  files, the storefront's loops held throughout and the buyer filing through the
  harness's dispute adapter; the contested case asserting the `seller_assertion` and
  `buyer_observation` evidence classes; a case over a rate part already paid out (D9;
  the delta's scenarios "The site's report arrives after the buyer's case" and "The
  seller never files"). Verify each locally with `make -C e2e-tests test-e2e-vm E2E_MODULE=<marker>`.
- [x] 5.4 (Moved to section 5f.) Add the revision's live verification scenario to `vms/live/` under
  `e2e_vm_live_dispute`, extending the live seller-filing scenario on a deal of its own in
  the live verification form: after the seller's filing is ruled and closed, the
  storefront records an earlier seller failure and files the payee's revision, and the
  scenario reads the ruled entry and the payment snapshot through the public clients
  and holds them to one assertion shared with row 3's lane twin — basis `payee_filed`,
  the earlier delivery end, a stop whose reversal covers only the earnings between the
  two ends, no second penalty, the case closed. It reads the authority's advertisement
  through `MediationClient.describe()` and leaves the observation unproven, naming the
  requirement, against an authority that does not advertise mechanical revisions; it
  states its topology requirements as `system-tests.md` asks (D14; the delta's scenarios
  "A revision is ruled live" and "The authority does not rule revisions"). Verify it
  collects and skips with its blocked reason with no external target, and that its
  shared assertion passes in the lane twin.
- [x] 5.5 (Moved to sections 5a to 5f, each registering its own.) Register any marker these rows add in `e2e-tests/pyproject.toml` and the VM
  lane's marker expression in `e2e-tests/Makefile`, keeping `e2e_vm_live_dispute` in no
  lane, and update the Makefile's comments on the VM rows. Verify with
  `e2e-tests/tests/unit/test_scenario_lane_holds.py` and the lane's collection.
- [x] 5.6 (Moved to section 5a, which verifies this section's committed work with its own.) Verify the section: the VM lane's rate markers pass locally and
  `change-workflow run pre-commit converge-ongoing-compute-leases` passes. End-to-end:
  `e2e_vm_rate_servicing` and `e2e_vm_rate_dispute`, which validation's pipeline run must
  show passing; `e2e_vm_live_dispute`'s revision scenario is live evidence the
  coordinator supplies (section 7).

  Handoff (the section stopped part-way, sized for one session and needing several; the
  owner chose to commit its work in progress and return the change to planning, to split
  what remains into sections of one session each, and lets the plan split a round's
  sessions wherever it asks):
  - Done and passing locally: 5.1, and four of 5.2's rows. Not started: 5.2's
    undelivered and never-available rows, every row of 5.3, 5.4's live scenario. 5.5:
    the four rows run under the existing `e2e_vm_rate_servicing` marker, whose
    description in `e2e-tests/pyproject.toml` and comment in `e2e-tests/Makefile` name
    them; any marker 5.3 or 5.4 adds is still owed.
  - The stack stays up between runs: `make -C e2e-tests test-buyer-machine
    NETWORK=coc-converge-vm_default BUYER_MODULE=<marker> RUNNER_PROFILES=docker,payments-lane,vms-lane
    PYTEST_ARGS=<module paths>` runs rows against it in about a minute, the test tree
    mounted read-only, so no rebuild is needed for a test edit. A module that already
    ran on a stack cannot run there again, since a listing's binding to its resource
    outlives the listing: rerun on a fresh stack (`test-e2e-vm`, which takes it down
    first). Take it down after: `make -C e2e-tests e2e-vm-down
    E2E_VMS_PROJECT=coc-converge-vm`.
  - A setup row reads the rate part at `RateTerms.rate_part` (1) and the setup's once
    part at 0. The VM buyer's "Initial reserve" excludes the setup charge, which it
    prints as "Setup once charge"; the payer's drop at approval includes both.
  - Each row needs a GPU model of the registry's filter spec no other module declares;
    still unused: `V100`, `T4`, `RTX A6000`, `RTX A5500`, `RTX A4500`, `RTX A4000`,
    the workstation Ada models and the datacenter Hopper and Blackwell models but those
    `grep` finds. (Correction, section 5a: `V100`, `T4` and `RTX A6000` are now its
    rows'.)

## 5a. The VM lane's remaining servicing rows

Delivers the three servicing rows section 5 left, and the verification its committed
work still owes (D9, D10). Implements `test-compatibility`'s added "The remaining rate
rows are qualified on lane time", its VM servicing rows and the scenario "A setup charge
is returned for a deal never delivered". Touches
`e2e-tests/tests/e2e/roles/scenarios/vms/rate_servicing/`, its stages
(`rate_servicing_stages.py`), `host_registry.py` and
`e2e-tests/tests/unit/test_recurring_purchase_stages.py`.

- [x] 5a.1 Add, each a module under `e2e_vm_rate_servicing` on its own deal on lane time
  with every timer held, an undelivered rate deal on the setup-priced option past its
  delivery deadline: the storefront records non-delivery after a payment read past the
  deadline, files `delivery_end(cause=payee, delivered: false)` at the Agreement's
  start, and the ruling programmed from the producer's `payee-filed-undelivered-capped-penalty`
  trace returns the setup charge with the rate's earnings (D9, D10; the delta's scenario
  "A setup charge is returned for a deal never delivered"). The create gate held past
  the deadline (`Stage07a`) gives this row. Verify it locally against the VM lane.
  Done: `vms/rate_servicing/test_undelivered.py` (host `kvm-rate-undelivered`, GPU model
  `V100`), its stages the new non-delivery section of `rate_servicing_stages.py`:
  `Undelivered05` (lane time at the start, a delivery re-drive, the create still held,
  nothing activated, no rate start), `NonDelivery07` (a ruling held at its gate:
  `payee_filed`, the delivery end at the claim's end, the setup reversed whole, a
  `stop` of the rate part at the start returning its period, the penalty),
  `NonDelivery08` (lane time a minute into the second period, past the deadline, one
  servicing step: the end recorded at the deadline, one filing accepted, its case
  waiting), `NonDelivery09` (the ruling resumed and asserted through the new
  `producer_assertions.assert_non_delivery_ruled`: claim `ended_at` the start,
  `delivered: false`, every part held by the filing, the setup reversed, the rate part
  stopped `returned` with its reservation refunded, the penalty capped at nothing
  held), `NonDelivery10` (the storefront's recorded end now the ruling's, at the start,
  classified `ruling`; the rate part's final stop the authority's; the storefront sent no
  stop or reverse), then `Stage08b2` releasing the create, `Undelivered11` (one advance
  completes the create, a lease cycle queues the released lease's teardown, one more
  dispatches it), the teardown, `NonDelivery12` (the payer's balance as before the
  purchase) and `NonDelivery13` (listed `ended`, the one case). System level, the VM
  lane locally, fresh stack: passed. Outside the plan: the mediation lane double recorded
  a ruling's delivery end at the ruling's time, where the producer's mechanical ruling
  records the claim's end (`payee-filed-undelivered-capped-penalty`: end at
  1800000010, ruled at 1800000025), so the storefront's handling of a ruled end earlier
  than its own could not be shown. `lane_double_controls.Ruling` gains an optional
  `delivery_end_at` (the ruling's time where unstated, so every existing rule keeps its
  meaning), which `tools/mediation-lane-double` records; unit `test_models.py` (stated,
  refused without a delivery end, refused unless whole Unix seconds) and application
  integration `test_rulings.py` (the double's app in process, through the typed
  control client: recorded where stated, else at the ruling): passed,
  `make -C tools/lane-double-controls test` (154) and `make -C
  tools/mediation-lane-double test` (112). Versions: `lane-double-controls` 0.3.0,
  `mediation-lane-double` 0.3.0 requiring it `>=0.3.0`, `e2e-tests` requiring it
  `>=0.3.0`; the dependents relocked.
- [x] 5a.2 Add both orders of "Non-delivery is established at the delivery deadline" for
  a deal activated and never available, each its own module, the setup variant among
  them: no billing start sent before the deadline, the start refused after it; and a
  start accepted before the deadline standing as history, the ruling, programmed from
  the producer's traces (`payee-filed-delivered-keeps-setup` where the setup is kept),
  returning what the rate earned since the deadline (D9). The lane holds `available`
  back after activation through an existing control — a payments-double fault on the
  billing start, or on the authority read the disclosure phase makes — with no new
  control; if neither can hold it, the session stops and reports it, a new control
  being a design question. Verify each locally against the VM lane.
  Done, each through an existing payments-double rule, `drop_response_after_commit`:
  `vms/rate_servicing/test_never_available_unstarted.py` (`kvm-rate-unstarted`, `T4`):
  `Unstarted05` drops the answers to the seller's snapshot reads of the transaction, on
  which every delivery phase is authorized, so the re-drive at the start activates the
  deal and waits at the billing start's authorization, pending (`Unstarted06`: lease
  activated, no start at the double, the deal not active); `NonDelivery08` removes the
  rule only after lane time passes the deadline, so any read the servicing step makes
  is answered and made after it (arranged, not observed: no route says when the
  storefront read); `Unstarted09` then steps the re-drive with the ruling still at its
  gate, so the rate part is neither started nor stopped, and the double records no
  start. The lane shows no start sent past the deadline; that admission refuses one
  there is end service's library evidence, the plan's "refused" not observed here.
  `vms/rate_servicing/test_never_available_started.py` (`kvm-rate-unavailable`,
  `RTX A6000`, the setup variant): `Unavailable05` drops the answer to the `start` event
  once the double has taken it, so billing starts at the activation, before the deadline,
  and the storefront never records the deal available (`Unavailable06`); `Unavailable09`
  steps the re-drive past the deadline with the answer readable again: still not
  available, the one start standing. Both then share `NonDelivery07` to `NonDelivery13`
  with `NonDelivery11` (`begin_teardown`) and the canonical teardown; in the started row
  the ruling reverses the 250000 the part earned in its first period. System level, the
  VM lane locally: each passed. Differs from the plan: the storefront files `delivered:
  false` for the Agreement's start in both orders, as `deal-lifecycle`'s "Non-delivery
  is established at the delivery deadline" requires, so the ruling both rows program is
  the producer's ruling of that filing, `payee-filed-undelivered-capped-penalty`: the
  setup charge returned and everything the rate earned since the start reversed.
  `payee-filed-delivered-keeps-setup` rules a `delivered: true` filing, which neither
  order makes, so no row keeps the setup or returns only the earnings since the
  deadline.
- [x] 5a.3 Verify the section with section 5's committed work: the VM lane's
  `e2e_vm_rate_servicing` passing in full on a fresh stack, the bare-metal lane's
  `e2e_bare_metal_rate_servicing` and `e2e_bare_metal_recurring_purchase` passing (they
  share the stages section 5 edited), the e2e unit suite, the fresh-context check of
  section 5's and this section's diff, and `change-workflow run pre-commit
  converge-ongoing-compute-leases` passing. End-to-end: `e2e_vm_rate_servicing`, which
  validation's pipeline run must show passing.
  System level, locally under the change's own project names
  (`E2E_VMS_PROJECT=coc-converge-vm`, `E2E_BARE_METAL_PROJECT=coc-converge-bm`), each
  stack taken down after: on a fresh VM stack, `e2e_vm_rate_servicing` in full with
  `e2e_vm_recurring_purchase`, `e2e_vm_rate_watchdog` and `e2e_vm_rate_dispute`, which
  share the stages and state sections 5 and 5a edited, passed (437), the ten rate
  servicing rows among them; on a fresh bare-metal stack,
  `e2e_bare_metal_rate_servicing`, `e2e_bare_metal_recurring_purchase` and
  `e2e_bare_metal_rate_watchdog` passed (151). The VM live modules collect and skip as
  blocked with no external target (169). e2e unit suite (`make -C e2e-tests
  test-unit`): passed (1382, 1 skipped) before the second check's fixes, the stage-order
  check holding the three new modules to their orders; those fixes add unit
  `test_producer_dispute_assertions.py`'s non-delivery cases (the assertion holding on
  the engine's output with and without a setup charge and a started part, failing
  naming a filing claiming delivery or another end, a setup not returned whole, a stop
  reversal other than the part earned, one on a part never started, money left held
  past the penalty, a part not held, and ignoring references, payloads, signatures and
  `observedAt`), `test_lane_doubles_fixtures.py`'s `installed`, and
  `test_live_verification.py`'s setup terms: passed. `change-workflow run pre-commit`, on
  the final tree: after-functional-change passed; pre-commit-functional passed
  (check-packaging, and `test`, every suite, in 478s); pre-commit's only failure is the
  expected citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which that
  section creates. End-to-end scenarios confirmed as planned: `e2e_vm_rate_servicing`
  runs every row of sections 5 and 5a. The lanes were not run again after the second
  check's fixes, which change docstrings, a log line, marker and README text and unit
  tests, and no stage's behaviour.

  Fresh-context check of sections 5's and 5a's diff, and what came of it:
  - The bare-metal marker's description in `e2e-tests/pyproject.toml` listed the VM-only
    rows, section 5's edit applying to both markers: restored.
  - `NoticeRefused07` held only the part's stops to show nothing reached the payments
    double: it now also holds the seller's events at the double to the billing start
    alone.
  - The e2e README's "Rate servicing rows" and `rate_servicing_stages.py`'s module
    docstring described only delivered deals and three modules per lane: rewritten.
  - The double's new `delivery_end_at` admits an instant after the ruling's, which
    `test-compatibility`'s companion says the double does not reproduce: no row programs
    one, and 8.9 now owes the companion that, with the field.
  - The verification named too few markers for the shared stages edited: the VM run
    above adds the recurring purchase, watchdog and rate-dispute markers, and the
    bare-metal run the watchdog's.
  - Nits fixed: one lane-double guard instead of two, the snapshot helpers beside
    the others, the orders' comments, the stale GPU-model list, the VM marker's blocked
    clause naming the mediation double.
  - Not fixed, for the round's triage: the refused-notice row sends the notice through
    the typed seller lifecycle client that `market-storefront deals preempt` calls,
    since the command signs with the storefront's own configured signer, which the
    harness container does not hold (5.2's note). D9 runs that row in both lanes to
    exercise each storefront's `deals preempt`, and the delta says the notice is
    "refused at `deals preempt`": the lane proves the storefront's refusal, not the
    command's path to it. The command's own path is application integration in
    `domains/vms/storefront/tests/integration/test_spot_notice.py` for a spot notice
    only. Either the delta and D9 say "the storefront refuses the notice `deals preempt`
    sends", or the row runs the command, which needs the storefront's signer in the
    harness. Section 6.1's bare-metal twin meets the same question.
  - Declined: bumping `e2e-tests`' own version, which no change bumps for a scenario and
    `make check-version-bumps` does not ask.

  The second fresh-context check, after those fixes:
  - `Recurring07`'s docstring called the initial reserve the receipt's gross beside the
    setup charge, where the code prints it less the setup: fixed, and `[r04]` logs the
    setup.
  - The marker description and README said every non-delivery row returns a setup
    charge and earnings, which the unstarted row has neither of: reworded.
  - `assert_non_delivery_ruled` had no unit test, nor `RateTerms`' setup branches nor
    `LaneDoubleRules.installed`: added (above).
  - The mediation double's README did not state that it records a stated delivery end
    after the ruling's time: it does now.
  - 5a.1's double test was named library integration; it is application integration.
  - Overstated: section 5.2's note says nothing reaches the payments double on the
    refused notice; `NoticeRefused07` shows no payment event from the seller beyond the
    billing start and no notice or stop, which the docstrings now say. `Unstarted09` and
    `Unavailable09` said the re-drive refuses the start or the disclosure; they show
    none sent and the deal not available, which they now say (the re-drive's report
    counts no delivery driven). `NonDelivery08`'s read past the deadline is arranged,
    not observed, which its docstring and the modules' now say.
  - It sharpened the triage item above: `NoticeRefused07` re-proves
    `test_spot_notice.py::test_on_demand_refuses_notice_before_payment_effect` at system
    level unless it runs the command.

  Handoff:
  - `lane_double_controls.Ruling.delivery_end_at` states a ruling's delivery end; a
    mechanical ruling of a claim names the claim's end there, as
    `NonDelivery07` does. The seller-filing row's ruling states none, which records the
    end at the ruling's time, its claim's end only because the ruling is recorded when
    the filing arrives. Sections 5b to 5e's rulings of claims with an earlier end
    (row 2's revision, row 3's earlier evidence) should state theirs.
  - A non-delivery row's `market buy` never sees its settlement ready and keeps
    polling; the purchase's cleanup stops it. No stage reads what it would end with.
  - The storefront records a ruling's delivery end earlier than its own recorded end
    as the deal's end (`NonDelivery10`): the ruled end at the Agreement's start replaces
    the non-delivery recorded at the deadline, classified `ruling`.
  - A payments-double `drop_response_after_commit` rule scoped to the seller's snapshot
    reads holds delivery at the billing start's authorization; scoped to the `start`
    event, past it. A rule holding delivery back is removed only once lane time has
    passed the deadline, so no unheld drive can deliver before it, and so the
    servicing step's read is made after the deadline.
  - The first period's earnings are what a never-available row's ruling returns, so
    `PAST_THE_DEADLINE_SECONDS` puts lane time a minute into the second period: the
    deadline (300 s) falls inside the first.

## 5b. The VM lane's buyer-end and lost-answer rows

Delivers rows 1 and 3's lost answer and held ruling on a rate deal (D9). Implements
`test-compatibility`'s added "The remaining rate rows are qualified on lane time", those
rows' VM half. Touches `e2e-tests/tests/e2e/roles/scenarios/vms/rate_dispute/` and its
`stages.py`.

- [x] 5b.1 Add under `e2e_vm_rate_dispute`, each on its own rate deal with every timer
  held, rulings programmed at the mediation double from the producer's traces and gated
  with `pause_before_effects` where servicing is stepped while they wait: the buyer's end
  with the payment authority unreachable — the buyer journals its stop and retries it
  under one key through the payments double's transport fault, keeps its `end_delivery`
  receipt and files `delivery_end(cause=payer)` with it, billing running until the stop
  lands; a lost filing answer on a rate deal, resolved under the filing's operation key;
  and a held ruling's resend on a rate deal (D9). Verify each locally against the VM
  lane.
  Done: three modules under `e2e_vm_rate_dispute`, their stages in
  `vms/rate_dispute/stages.py`, their hosts, pools, resources and GPU models (`RTX
  A5500`, `RTX A4500`, `RTX A4000`) in `host_registry.py`, their orders in
  `tests/unit/test_recurring_purchase_stages.py`:
  - `test_buyer_end_unreachable.py`: `Unreachable07` installs, a minute into the first
    period, a gated ruling of the buyer's filing with the effects the producer's
    `payee-signed-filing-*` traces give a payer's concurred claim (basis `payee_signed`,
    the delivery end at the claim's end, a `stop` there under the payer's own `charged`
    treatment; the lane's payer notice is none); `Unreachable08` makes the payments
    double `unavailable`; `Unreachable09` runs the buyer's `market end
    --end-now-regardless`: its stop `unknown`, the storefront's receipt kept at the lane
    instant with its concurrence and the surrender recorded as the deal's end, the
    filing `pending` on `protection_incomplete`, no case at the double;
    `Unreachable10` removes the outage and moves a period on: no stop, the first period
    earned and the second reserved; `Unreachable11` drops payments' answer to the
    payer's stop after it commits and runs the same command: the stop lands
    (`assert_payer_stop`, the second period charged) and the buyer holds it `unknown`,
    the case filed once, its ruling at the gate; `Unreachable12` removes the rule and
    runs it a third time: the stop is accepted, payments holding the one payer stop at
    the instant it landed; `Unreachable13` resumes the ruling: the authority's stop is answered with the
    payer's, so payments records none of the authority's, and the period charged past
    the surrender is reversed, asserted through the new
    `producer_assertions.assert_payer_surrender_ruled`, which also holds the filing to
    the seller's concurrence in the filed claim; `Unreachable14` steps servicing: the
    end stays `buyer_surrender` at the surrender, the final stop the payer's, no
    filing, the teardown begun. The traces give the ruling's effects only: neither
    rules a part the payer stopped first, so the stop answered with the payer's and its
    reversal are the mediation double's stop rule over the payments engine, which the
    assertion's docstring says it holds the lane to; recorded as unowned work in
    `openspec/changes/README.md`. The buyer's
    end is the immediate surrender, since the row's receipt and
    `delivery_end(cause=payer)` filing are that path's (`kit/deal-lifecycle-buyer`'s
    `end_delivery`); a normal rate stop files nothing. What the lane does not show:
    the request identity each resend goes under. `unavailable` is a whole-double
    outage, the only one the controls admit, and runs no request, and a stopped part
    answers any later stop with the stop it holds, so a resend under a fresh identity
    would look the same at payments; and a retried filing looks like a first one at
    the double, which holds one case either way. The journaled command resent
    unchanged is the buyer kit's library integration
    (`kit/deal-lifecycle-buyer/tests/integration/test_end_recovery.py`) on the normal
    stop's path, and, since round 2's triage (44 F2), on the surrender's path too:
    `test_rate_surrender_resends_its_one_journaled_stop_until_payments_answers`. A
    changed retry's refusal, and an identical retry's one request id, are the payments
    kit's
    (`test_payment_adapter.py`). The lane shows the stop landing only once the buyer
    retried, after billing ran, and its lost answer recovered with no second stop.
  - `test_lost_filing_answer.py`: `LostAnswer08` drops the mediation double's answer to
    the payee's filing after it commits; `LostAnswer09`, the administrator's end: the
    filing `unknown`, one case open at the double, the seller's list `ending` with
    `filing_unanswered`; `LostAnswer10` removes the rule and steps servicing: the filing
    accepted naming the one case, the end unchanged, the list `case_open` and without
    `filing_unanswered`; a refusal rule for any filing on the transaction, installed
    for the step, matches none, so the adapter adopted the case it read on the
    authority's record for the same claim rather than filing; `LostAnswer11` rules the
    case by an
    operator decision in the mechanical shape (`payee_filed`, the stop at the end, the
    penalty), asserted through `assert_payee_filing_ruled`; then `SellerFiling11`. The
    ruling is a decision, not a rule, since a rule rules the case a matching filing
    reaches, and the adopting retry files nothing. Differs from the plan: the plan says
    the answer is "resolved under the filing's operation key"; the adapter resolves it
    by reading the record and adopting the case filed for the same claim, sending
    nothing under any key, which the row shows.
  - `test_held_ruling_resend.py`, as the producer's `mechanical-lost-stop-response`
    trace: the seller's filing row through `SellerFiling09`, then `HeldRuling10` drops
    payments' answer to the authority's stop after it commits and resumes the ruling a
    period on: the part stopped by the authority, nothing reversed, the case `applying`
    and waiting again; `HeldRuling11` steps servicing: the final stop the authority's,
    the case open, listed `case_open`; `HeldRuling12` removes the rule and resumes: one
    authority stop at payments, the reversal and penalty applied, the case closed,
    asserted through `assert_payee_filing_ruled`; then `SellerFiling11`. `HeldRuling11`
    also holds the seller's payment events to its billing start alone. What the lane
    does not show: the request identity of the stop's resend, since a stopped part
    answers any later stop with the stop it holds, so one authority stop would show
    with no resend at all; the double's keyed resend is its application integration
    (`tools/mediation-lane-double/tests/integration/test_rulings.py`,
    `test_a_ruled_stop_stops_a_running_rate_part_as_the_authority_and_resends_the_same_event`).
    The lane shows the ruling stopped after a committed stop, the case open meanwhile,
    and the ruling completing with no second stop.
  System level, the VM lane locally on fresh stacks (`E2E_VMS_PROJECT=coc-converge-vm`):
  the first run passed the lost-answer and held-ruling rows whole and failed
  `Unreachable10` alone, which expected two periods earned where payments counts only
  completed ones; the second, with that fixed, passed `e2e_vm_rate_dispute` whole
  (177); the rows as they now stand, after the fresh-context check, are 5b.2's run.
  Unit, `test_producer_dispute_assertions.py`: the new assertion holding on the
  payments engine's output — a payer's stop a period after the surrender, the
  authority's later stop answered with it, one period reversed — and on a stop
  landing in the surrender's own period (nothing reversed), failing naming another
  basis, a payee's claim, a filing without the seller's concurrence, a concurrence
  in another claim, a stop returning its period, a part stopped by the authority and
  a reversal other than the periods beyond, and ignoring references, payloads,
  signatures and `observedAt`: passed.
- [x] 5b.2 Verify the section: `e2e_vm_rate_dispute` passing locally on a fresh stack, the
  e2e unit suite, and `change-workflow run pre-commit converge-ongoing-compute-leases`.
  End-to-end: `e2e_vm_rate_dispute`, which validation's pipeline run must show passing.
  System level, the VM lane locally on a fresh stack under
  `E2E_VMS_PROJECT=coc-converge-vm`, taken down after: `e2e_vm_rate_dispute` passed
  in full (178), its five rows, after the first fresh-context check's fixes. After
  that run, the second check's fixes changed docstrings, log text and a test
  method's name, and removed one assertion from `HeldRuling11` that could pass on
  no cases; no stage sends or reads anything new, and the lane was not run again.

  Handoff:
  - A lane module can show a stop landing once, never the request identity a resend
    went under: payments answers any stop on a stopped part with the stop it holds.
    Where a row needs exactly-once delivery shown at payments, a reverse shows it (a
    second one moves money); a stop does not.
  - The payments double's `unavailable` rule is whole-double, `match: {}`, and runs no
    request: while it stands the mediation double cannot protect a filing either, so
    a filing made then answers `protection_incomplete` and waits. A transport fault
    scoped to one caller's events is `drop_response_after_commit`, which commits.
  - The buyer's `end --end-now-regardless` is the path with a receipt and a
    `delivery_end(cause=payer)` filing; its exit status follows the surrender alone,
    so it succeeds with the stop and the filing still unknown or pending. Re-running
    the same command resumes both.
  - A ruling rule acts only on the case a matching filing reaches; a case the
    storefront's adapter adopted after a lost answer gets no further filing, so it is
    ruled by an operator decision (`decide`) in the rule's shape.
  - With a stop and a ruling's end at the same instant, the storefront keeps the
    buyer's surrender as the recorded end (`Unreachable14`), where an operator's end
    gives way to the ruling (`SellerFiling11`).
  - Payments counts a period earned only once it completes: a minute into the second
    period a running part has earned one period and holds the second reserved.
  - The GPU models of the registry's filter spec no e2e module names yet, for 5c to
    6b: `A100`, `B100`, `B200`, `GB10`, `L40`, `RTX 4000 Ada`, `RTX 4500 Ada`,
    `RTX 5000 Ada`, `RTX 5090`, `RTX 6000 Ada`. Section 5's list is superseded.
  e2e unit suite (`make -C e2e-tests test-unit`): passed (1428, 1 skipped), the
  stage-order check holding the three new modules to their orders and the held
  ruling's reservation before its ruling. `change-workflow run pre-commit`, on the
  final code: after-functional-change passed; pre-commit-functional passed
  (check-packaging, and `test`, every suite, in 475s); pre-commit's only failure is
  the expected citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which that
  section creates. End-to-end scenarios confirmed as planned: `e2e_vm_rate_dispute`
  runs every row of this section. No `change-workflow run test-before`: the e2e
  modules run only against a lane, and the new unit tests call an assertion the base
  does not have, so they fail there as they are collected.

## 5c. The VM lane's seller-emergency and paid-out rows

Delivers rows 10 and 13 on rate deals (D9, D10). Implements `test-compatibility`'s added
"The remaining rate rows are qualified on lane time", those rows. Touches
`e2e-tests/tests/e2e/roles/scenarios/vms/rate_dispute/` and its `stages.py`.

- [x] 5c.1 Add under `e2e_vm_rate_dispute`, each on its own deal: a spot seller's
  emergency filing through the storefront's administrator end, ruled as the producer's
  trace rules a payee's filing; the ends of the premature-stop penalty's cap — the cap
  binding where the penalty exceeds what is held, and on the setup-priced option the
  setup charge alone held before any period is earned; and a case over a rate part
  already paid out, the filing accepted with the part `not_held` and no money moved
  (D9, D10). Verify each locally against the VM lane.
  Done: four modules under `e2e_vm_rate_dispute`, their stages in
  `vms/rate_dispute/stages.py`, their hosts, pools, resources and GPU models (`A100`,
  `L40`, `RTX 5090`, `RTX 6000 Ada`) in `host_registry.py`, their orders in
  `tests/unit/test_recurring_purchase_stages.py`:
  - `test_spot_seller_filing.py`: the seller-filing row's stages on a spot option. The
    lane's spot option states no `premature_stop_penalty` (the preset sets one only
    where no seller stop is entitled), so `premature_stop_penalty` now reads an absent
    term as zero, and `SellerFiling08` programs no penalty effect under a zero penalty,
    as the producer's `payee-filed-delivered-keeps-setup` trace (penalty `"0"`) rules
    with none. `assert_payee_filing_ruled` expects the effects `end_delivery, stop`
    when the penalty is zero. Ruled a period on: the stop's reversal of the second
    period alone, the first period left held for the seller (`SpotFiling10b`; `[d12]`
    kept 250000).
  - The cap's ends. The on-demand preset's penalty is 24 periods' price (6,000,000),
    so the existing `test_seller_filing.py` row already binds the cap on the rate part:
    its penalty takes the one period held after the stop's reversal (`[d12]` kept 0,
    reversed 500000 in both runs below). Rather than a second deal re-proving that, the
    binding end runs on the setup-priced option, where a capped penalty takes from a
    once part as well as the rate part, as the producer's
    `payee-filed-undelivered-capped-penalty` trace's penalty takes a once part's
    remaining hold: `test_penalty_above_holdings.py`, the seller-filing stages on the
    setup-priced option a minute into the second period, the penalty exceeding the
    setup charge and the first period and taking both (`PenaltyCap10b`: setup reversed
    100000, rate part reversed 500000, nothing held or released; the amounts show what
    it took, not the order). The ruling programs no reverse of the setup charge, as the
    producer's `payee-filed-delivered-keeps-setup` ruling of a delivered filing keeps
    it, under a zero penalty: no published trace rules a setup part under a penalty, so
    what the penalty takes from the setup part is the double's penalty rule over the
    payments engine, not a producer ruling. And
    `test_setup_alone_held.py`: the setup-priced option a minute into the first period,
    the rate part having earned nothing (`PenaltyCap07`), the ruling resumed at once
    (`PenaltyCap10`): the stop at the end is a stop now returning its period, and the
    penalty takes the setup charge alone (setup reversed 100000, rate part reversed 0).
    `assert_payee_filing_ruled` gains `setup_part`: the setup part's protection and
    lift, its reversals the penalty's alone, the penalty summed over both parts and
    capped at what both held after the stop's reversal; its failure for the cap now
    names "the authority's penalty reversals over every held part".
  - `test_paid_out_case.py`: the recurring purchase's buyer's end (`Recurring08`, the
    teardown, `Recurring09`), then `PaidOut10` sets lane time past the stopped part's
    `releaseAt` (its hold runs `afterStop` the dispute window, 15 days), the part
    paid out 250000 and holding nothing; `PaidOut11` files as the buyer through
    `file_as_buyer` at the stop's instant: accepted, part 0 `not_held`, `paid_out`, the
    case closed at the double, asserted through the new
    `producer_assertions.assert_paid_out_case_dismissed` (filed once by the payer, the
    part's protection, no ruled entry, closed `dismissed`/`nothing_held` with no
    effect, no payment event from the authority's account, the part's amounts and stop
    as the snapshot before the filing read them), and the payer's available balance
    unchanged by the filing; then `RateDispute13` (listed `ended`, no open case). The
    payments engine refuses an extend of a stopped part holding nothing
    (`hold_not_extendable`), which the double reports `not_held`; a running rate part
    holding nothing is still extended, so the row stops the part first.
  Shared stages generalized for the setup-priced option and the spot option:
  `rate_dispute/conftest.py`'s driver takes the row's notice and setup terms;
  `_the_part` reads the rate part by `RateTerms.rate_part`; `RateDispute07`,
  `SellerFiling08` to `10` and `_ruling_recorded` read it so; `SellerFiling09` holds
  every part extended; `RateDispute12` sums what every part kept; `SellerFiling08` no
  longer requires `reserved_through`, which only `SellerFiling10` reads, and records
  `_ruling_installed`, which `SellerFiling09`/`10` and `PenaltyCap10` require in place
  of `penalty`, since `require_state` reads a zero penalty as unset (the first lane run
  skipped the spot row from `SellerFiling09` on for it). `Reservation06`
  (`rate_servicing_stages.py`, shared with the rate servicing rows of both lanes) reads
  the rate part by its index too.
  Unit, `test_producer_dispute_assertions.py`: the seller's filing under no penalty
  (holds with no penalty effect, the first period held; a penalty effect under none
  fails naming the effects), on the setup-priced option ruled a period on (the penalty
  taking both holdings) and at once in the first period (the setup charge alone),
  failing naming a setup charge left held, a setup reversal for another effect, a
  setup part not held; the paid-out dismissal holding on the engine's output (a payer
  stop, eight days on the engine's seven-day hold, an extend refused
  `hold_not_extendable`), failing naming a part held, money moved, a ruled entry, and
  ignoring references, payloads, signatures and `observedAt`: passed.
  System level, the VM lane locally under `E2E_VMS_PROJECT=coc-converge-vm`: the first
  fresh-stack run of `e2e_vm_rate_dispute` passed the penalty's two rows and the
  paid-out row whole and skipped the spot row from `SellerFiling09` (the zero-penalty
  gate above); the second, fresh stack, `e2e_vm_rate_dispute` with
  `e2e_vm_rate_servicing`, which shares `Reservation06`, passed in full (623); the
  rows as they now stand are 5c.2's run.
  Differs from the plan: the cap binding where the penalty exceeds what is held runs on
  the setup-priced option, its setup-free form being the existing seller-filing row's
  (above); no row shows a penalty smaller than what is held, which the plan does not
  ask and the unit suite holds (`PENALTIES`' second, below the holding).
- [x] 5c.2 Verify the section: `e2e_vm_rate_dispute` passing locally on a fresh stack, the
  e2e unit suite, and `change-workflow run pre-commit converge-ongoing-compute-leases`.
  End-to-end: `e2e_vm_rate_dispute`, which validation's pipeline run must show passing.
  System level, locally under the change's own project names, each stack taken down
  after: on a fresh VM stack, after the fresh-context check's fixes,
  `e2e_vm_rate_dispute` with `e2e_vm_rate_servicing` passed in full (624), the nine
  rate-dispute rows among them; on a fresh bare-metal stack
  (`E2E_BARE_METAL_PROJECT=coc-converge-bm`), `e2e_bare_metal_rate_servicing`, whose
  funds-exhausted and maximum-term rows share `Reservation06`, passed (91), run before
  the check's fixes, which change `Reservation06` only to read the snapshot through
  `_snapshot_of`. e2e unit suite (`make -C e2e-tests test-unit`): passed (1464, 1
  skipped) before the check; the focused unit suites
  (`test_recurring_purchase_stages.py`, `test_producer_dispute_assertions.py`,
  `test_scenario_lane_holds.py`) passed (170) after it, and the whole suite runs again
  in the pre-commit below. `change-workflow run pre-commit`, on the final tree:
  after-functional-change passed; pre-commit-functional passed (check-packaging, and
  `test`, every suite, in 471s); pre-commit's only failure is the expected citation of
  section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which that
  section creates. End-to-end scenarios confirmed as planned: `e2e_vm_rate_dispute` runs every
  row of this section. No `change-workflow run test-before`: the e2e modules run only
  against a lane, and the new unit tests call an assertion or a parameter the base does
  not have, so they fail there as they are collected.

  Fresh-context check of the section's diff, and what came of it:
  - "Part by part in mandate order" was claimed of the penalty above every holding,
    which takes everything held, so no amount shows the order: dropped from the stages,
    the module, the README and the marker.
  - `payee-filed-delivered-keeps-setup` was cited as ruling the setup charge "left to
    the penalty"; it rules under a zero penalty, keeping the setup. The stages, the
    assertion's docstring and the README now say what each trace shows, and that the
    penalty's taking the setup charge is the double's rule over the payments engine;
    recorded as unowned work in `openspec/changes/README.md`.
  - `Reservation06` changed without the bare-metal lane run: run (above).
  - The spot row's first period kept for the seller was not asserted in the lane:
    `SpotFiling10b` asserts it.
  - The README's shared paragraph, the marker and the Makefile comment did not fit the
    paid-out row (teardown before the filing, no rules installed): reworded. Long lines
    and an unreflowed paragraph and docstring: fixed. `Reservation06` reads through
    `_snapshot_of`.
  - Declined: `rate_servicing_stages._the_part` still reads the one part, since no
    setup row uses the stages calling it; the setup part's index stays `0` where
    `_assert_sellers_filing_ruled` names it, as `RateTerms` defines it; the setup part's
    refund is not compared, since a once part owed from approval refunds nothing. The
    check observed that the penalty rows' distinctive arithmetic is the double's, which
    the delta requires anyway; recorded as the unowned row above. No second check: the
    fixes were wording, one stage asserting what the row already reaches, and a helper
    call.

  Handoff:
  - `premature_stop_penalty` reads an absent penalty as zero; `require_state` reads a
    zero as unset, so a stage gating on the penalty skips under a spot option. The
    seller filing's stages gate on `_ruling_installed` instead.
  - A stage on the setup-priced option reads the rate part by `RateTerms.rate_part`,
    the setup's once part at 0; `rate_dispute/conftest.py`'s driver now takes
    `RateRow.payee_notice_seconds` and `setup_amount`, so 5d and 5e can list either
    option.
  - The payments engine extends a running rate part holding nothing but refuses a
    stopped one (`hold_not_extendable`), which the mediation double reports
    `not_held` with the reason read from the part's amounts; a paid-out case needs the
    part stopped first.
  - The paid-out row moves lane time 15 days on; modules after it on a stack start
    there, as after the hold-passed module.
  - The GPU models no e2e module names yet, for 5d to 6b: `B100`, `B200`, `GB10`,
    `RTX 4000 Ada`, `RTX 4500 Ada`, `RTX 5000 Ada`. 5b's list is superseded.

## 5d. The VM lane's absent-seller and contested-evidence rows

Delivers rows 12 and 12b (D8, D9). Implements `test-compatibility`'s added "The remaining
rate rows are qualified on lane time" and its scenario "The seller never files". Touches
`e2e-tests/tests/e2e/roles/scenarios/vms/rate_dispute/` and its `stages.py`.

- [x] 5d.1 Add under `e2e_vm_rate_dispute`, each on its own rate deal: a seller that never
  files — the storefront's loops held throughout and never stepped, the buyer's stop at
  the payments double and its case filed through the harness's dispute adapter, an
  operator ruling programmed, and neither double recording any event from the
  storefront; and the contested case in which the storefront contests with its
  `available` record and the buyer's case carries its watchdog's observation, both
  evidence classes, `seller_assertion` and `buyer_observation`, read in the case record
  (D8, D9; the delta's scenario "The seller never files"). Verify each locally against
  the VM lane.
  Done: two modules under `e2e_vm_rate_dispute`, their stages in
  `vms/rate_dispute/stages.py`, their hosts, pools, resources and GPU models (`B100`,
  `B200`) in `host_registry.py`, their orders in
  `tests/unit/test_recurring_purchase_stages.py`:
  - `test_seller_never_files.py`: the recurring purchase through its accepted money and
    the teardown gate, then `RateDispute07` (a minute into the second period, the first
    period held); from the rate part's start (`Recurring06`'s servicing step) no stage
    steps the storefront until the remedy is shown.
    `NeverFiles08`: the buyer's own `market end` stops the part at the payments double,
    charging the second period (`assert_payer_stop`); the held storefront still answers
    its routes, so the stop's courtesy hint reaches it and it records the payer's end
    with no filing. `ContestedCase08` (shared) files the buyer's case through the
    harness's adapter; nobody answers it. `NeverFiles10`: an operator decision rules a
    delivery end at the claimed end and a `reverse` of the period the stop charged,
    asserted through the new `producer_assertions.assert_payer_stopped_case_ruled` with
    no answer on the record; the part keeps the first period. `NeverFiles11`: the
    payer's balance less what the part kept; the payments double's events from the
    seller's account only its billing start, no record entry by the seller's account,
    one case filed by the payer, no filing on the storefront's read, its loops still
    held. `NeverFiles12`: the storefront returns — one servicing step records the
    ruling's end, at the payer's instant, classified `ruling`, the part's final stop the
    payer's, no filing — and carries the end out at the site; then the teardown and
    `RateDispute13` (listed `ended`).
  - `test_contested_evidence.py`: the buyer runs in the harness's process (the module
    replaces `purchase_cli` with the in-process buyer and the new
    `purchase_driver_type` fixture with `VmRateWatchdogDriver`; its state adds
    `RateWatchdogState`'s fields), sharing the recurring purchase through the rate
    start, then `Watchdog01` and `Watchdog02` (monitored, a minute into the first
    period). `ContestedEvidence08`: the probe answers unreachable, one failure at that
    instant, lane time a minute on, the threshold's failure; the watchdog exits
    `stopped`, its stop charging the first period, the double's events `start` then
    `stop`; the observation read from the buyer's own evidence store
    (`buyer_observation`, probes at both failures); the storefront records the payer's
    end at the stop on the hint. `ContestedEvidence09`: the buyer files at the first
    failed probe through the harness's adapter carrying that observation.
    `ContestedEvidence10`: a servicing step contests the claim (its end earlier than the
    storefront's recorded payer end), one append by the seller's account.
    `ContestedEvidence11`: the case's record, read as the buyer, asserted through the
    new `producer_assertions.assert_contested_evidence`: the filed item, produced by the
    buyer, equal as JSON to the observation the buyer kept, `buyer_observation` of kind
    `watchdog_probe_failures`; the payee's `respondent_contest`, produced by the seller,
    `seller_assertion`, its body naming the case and its `available_at` the rate part's
    start — the instant lane time held through activation, availability and the rate
    start — no later than the claimed end. `ContestedEvidence12`: an operator decision
    rules a delivery end at the first failed probe and a reverse of the first period
    (`assert_payer_stopped_case_ruled`, the seller's contest the one answer); the part
    keeps nothing. `ContestedEvidence13`: a servicing step records the ruled end, earlier
    than the payer's, classified `ruling`, the part's final stop still the payer's, no
    filing; then the teardown, `RateDispute12` and `RateDispute13`.
  Shared code: `helpers/mediation.py`'s `file_as_buyer` takes `items`, each packaged by
  the new `market_evidence` in the contract's evidence envelope (exact canonical bytes,
  their hash, the producer as `scheme:identifier`), and sends them through the adapter's
  `delivery_end_request`, which `build_request` called with no concurrence and no items;
  `file_the_buyers_claim` takes `items`, naming the Agreement's buyer as producer;
  `RateDispute12`'s balance check is the helper `_payer_paid_what_the_parts_kept`, which
  `NeverFiles11` shares; `rate_dispute/conftest.py`'s cleanup interrupts an in-process
  command still at its gate.
  Unit: `test_mediation_helper.py` (the filing's items in their envelopes, the bytes the
  item's canonical JSON, accepted by the contract fake);
  `test_producer_dispute_assertions.py`: the payer-stopped assertion holding on the
  payments engine's output, unanswered and contested, failing naming an answer where
  none is expected, a part stopped by the authority, a reverse of another amount, a stop
  effect in the ruling, and ignoring references, payloads, signatures and `observedAt`;
  the evidence assertion holding on a record shaped as the double writes it, failing
  naming a filing without the observation, another item filed, a filed item of another
  kind or class, bytes failing their hash, the observation produced by the seller, a
  contest produced by the buyer, of another class, naming another case, with no
  available record, or available after the claimed end, and no contest: passed.
  System level, the VM lane locally under `E2E_VMS_PROJECT=coc-converge-vm`, each run on
  a fresh stack: the first passed the seller that never files whole and failed
  `ContestedEvidence08` reading the kept observation's body, which the model holds
  decoded; the second passed both modules (65). After the fresh-context check's fixes
  the third passed the contested-evidence module and failed the new `NeverFiles12`,
  which expected the payer's end kept where the storefront records the ruling's end at
  the same instant; the fourth, with that fixed, passed the never-files module (34);
  the fifth, after the second check's fixes, passed both modules (69).
  Differs from the plan:
  - "Never stepped" holds from the rate part's start: the deal's delivery needs the
    delivery re-drive and `Recurring06`'s servicing step, as every row's does. The row
    then steps the storefront once more, after the remedy is shown (`NeverFiles12`):
    left unserviced, the deal's ruling and site end would run on the storefront's
    resumed timers or in a later module's servicing step, outside the module that made
    them. Every observation of the remedy is made with no loop stepped since the rate
    part's start.
  - The buyer's stop there is the shipped buyer's `market end`, whose courtesy hint the
    held storefront answers, recording the payer's end: a lane cannot make the
    storefront unreachable (D8). The row asserts neither double holds an event from the
    storefront after its billing start, which the deal's delivery needed; the delta's
    scenario "The seller never files" says "neither double records any event from the
    storefront", true of the row once delivered and not of the billing start before it.
    The delta is left as written, for the round's triage.
  - No buyer command files a case carrying evidence, so the contested row's buyer
    filing is the harness's, carrying the observation the buyer's own watchdog kept in
    its store; the buyer kit's own append (`BuyerLifecycle.append`, through
    `build_append`) would name the seller as the producer, recorded as unowned work in
    `openspec/changes/README.md`. The filed item's producer and bytes are what the
    harness packaged, so the record's filed side shows the double kept them; the
    independent evidence on the record is the storefront's contest.
  - Row 12's case carries no evidence: the design's table says the buyer's remedy is
    its case "from the accepted Agreement and kept evidence", and the task asks only
    the case filed through the harness's adapter.
  Outside the plan: `test-compatibility`'s companion ("Lane time") and `TESTING.md`
  said the watchdog cases' buyer was the one run in the harness's process; both now
  name the contested-evidence row's too.
- [x] 5d.2 Verify the section: `e2e_vm_rate_dispute` passing locally on a fresh stack, the
  e2e unit suite, and `change-workflow run pre-commit converge-ongoing-compute-leases`.
  End-to-end: `e2e_vm_rate_dispute`, which validation's pipeline run must show passing.
  System level, the VM lane locally on a fresh stack under
  `E2E_VMS_PROJECT=coc-converge-vm`, taken down after, on the final tree:
  `e2e_vm_rate_dispute` with the six `e2e_vm_dispute_*` scenarios, which share the
  harness's buyer filing, passed (488), the eleven rate-dispute rows among them; the
  second check's fixes after it change docstrings, move `NeverFiles12` in its module
  and add the envelope-kind checks to `assert_contested_evidence`, which only
  `ContestedEvidence11` calls, and 5d.1's fifth run passed both rows on them. e2e unit
  suite (`make -C e2e-tests test-unit`): passed (1497, 1 skipped) before the second
  check; the whole suite runs again in the pre-commit below.
  `change-workflow run pre-commit`, on the final code: after-functional-change passed;
  pre-commit-functional passed (check-packaging, and `test`, every suite, in 477s);
  pre-commit's only failure is the expected citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which that
  section creates.
  End-to-end scenarios confirmed as planned: `e2e_vm_rate_dispute` runs both rows of
  this section. No `change-workflow run test-before`: the e2e modules run only against
  a lane, and the new unit tests call an assertion, a helper or a parameter the base
  does not have, so they fail there as they are collected.

  Fresh-context check of the section's diff, and what came of it:
  - The never-files row left its deal's ruling and site end to the storefront's
    resumed timers or a later module: `NeverFiles12` now steps it once the remedy is
    shown, and the row tears down and lists the deal `ended` as every row does.
  - What each part kept was inferred from the balance: `NeverFiles10` and
    `ContestedEvidence12` now hold the part's kept amount (the first period; nothing).
  - `ContestedEvidence08` claimed the command ended `stopped` and one payer stop: it now
    holds the watchdog's exit reason and the double's events `start`, `stop`.
  - The contest's `available_at` was held only to precede the claimed end: it is now
    held to the instant the deal was delivered, the rate part's start; the unit tests
    add a filed item of another kind or class, a contest of another producer, class or
    case, and one available after the claimed end. "Byte for byte" became "as JSON
    equal to the item it kept".
  - Declined, for the round's triage: amending the delta's scenario "The seller never
    files" (above); 5d.2 had been checked before its pre-commit ran, now recorded.

  The second fresh-context check, after those fixes:
  - "No loop stepped since delivery" was false: `Recurring06` steps servicing after
    delivery. The notes, docstrings, README row and marker now say "since the rate
    part's start".
  - Docstrings still said the storefront is never stepped or read: reworded;
    `ContestedEvidence10` no longer claims what `ContestedEvidence11` and `13` show;
    `NeverFiles12` moved under its own section; the README's and the marker's
    summaries name both rows' differences; a long docstring line reflowed.
  - The evidence assertion did not hold the envelopes' kind: it does, with a unit test.
  - The unowned row named the wrong package and missed that `market_evidence` copies the
    envelope's format: corrected.
  - Two permanent descriptions of the in-process buyer (above): corrected.
  - Declined: building the envelope through the mediation kit, which packages only the
    seller's evidence (`build_append`); the copy is recorded in the unowned row.

  Handoff:
  - A rate-dispute row can run its buyer in the harness's process: the module replaces
    `purchase_cli` with `in_process_buyer`, `purchase_driver_type` with the watchdog's
    driver, and `deal_state` with a state adding `RateWatchdogState`'s fields
    (`test_contested_evidence.py`); `rate_dispute/conftest.py`'s cleanup interrupts its
    command. Section 6a's bare-metal twin needs the bare-metal buyer's equivalents.
  - The buyer's own evidence store is readable in the harness's process while the
    in-process buyer's profile is set (`arkhai_vms_buyer.evidence.evidence_store()`).
    An `EvidenceItem`'s `body` is held decoded on the model and base64 in its JSON.
  - A harness filing carries evidence through `file_the_buyers_claim(items=...)`,
    each item packaged by `market_evidence` naming the Agreement's buyer.
  - With a payer's stop and a ruling's delivery end at the same instant, the storefront
    records the ruling's end, classified `ruling` (`NeverFiles12`); with a buyer's
    surrender and a ruling at the same instant it kept the surrender (`Unreachable14`).
    A ruling's end earlier than a payer's end replaces it (`ContestedEvidence13`).
  - A row that leaves the storefront unstepped steps it before the module ends, or its
    deal is serviced by the resumed timers or a later module's step.
  - The GPU models no e2e module names yet, for 5e to 6b: `GB10`, `RTX 4000 Ada`,
    `RTX 4500 Ada`, `RTX 5000 Ada`. 5c's list is superseded.

## 5e. The VM lane's revision rows

Delivers row 2 and row 3's revision on lane time (D6, D8, D9). Implements
`test-compatibility`'s added "The remaining rate rows are qualified on lane time" and its
scenario "The site's report arrives after the buyer's case". Touches
`kit/arkhai-mediation/src/market_arkhai_mediation/contract_data/`, `kit/arkhai-mediation`'s
contract checks, `e2e-tests/tests/e2e/roles/scenarios/vms/rate_dispute/` and its
`stages.py`. Waits for the dispute authority's publication carrying R4.

Waiting, 2026-11-30: its session stopped at 5e.1 with nothing written. The publication
carrying R4 does not exist yet. The vendored copy advertises only
`payee_endorsed_delivery_end_once_per_agreement`, which is the only value the vendored
schema accepts. The producer's newest publication the session could read is the same:
its vectors digest matches the vendored one (`c18fa908…`) and it carries no revision
trace. Both rows in 5e.2 program their rulings from that trace. Section 5f's shared
assertion depends on 5e, and so does 6b's revision row. The owner chose to go on with the
round's sessions 6 and 6a, which do not use the trace, and to leave 5e, 5f and 6b until
the publication arrives. Whoever resumes 5e starts at 5e.1 with the publication's schema
and vectors files and their content hashes.

Resumed, 2026-12-01: the publication carrying R4 exists, identified here by its content
digests alone (below). The owner's word through the change's coordinator directed 5e to
proceed as planned, with the producer's decisions that shape it: `automatic_rulings` is a
structure, not a string, and its `delivery_end.revisions` is what advertises mechanical
revisions; `payee-revision-after-payee-ruling` is row 3's trace and the one section 5f's
shared assertion follows, and `payee-revision-after-payee-signed-ruling` row 2's; only
`cause=payee` claims count as revisions; a revision waits behind any earlier case not
closed or applied, with no timer; penalty reversals do not count as refunds when netting.

- [x] 5e.1 Vendor the dispute authority's mediation publication that carries R4 — its
  `automatic_rulings` value for mechanical revisions and its trace of a payee revision
  ruled against an earlier mechanical ruling — as
  [`kit/arkhai-mediation/schema/SOURCE.md`](../../../kit/arkhai-mediation/schema/SOURCE.md)
  says, recording its content hashes, and bump `kit/arkhai-mediation` (D6, D14). Verify
  with the kit's suite: the revision trace replays through the adapter, and
  `describe()` returns a description advertising mechanical revisions. While the
  producer has published no such revision, the session stops and reports it: the
  change waits on that capability.
  Done: both files copied together from one publication into
  `kit/arkhai-mediation/src/market_arkhai_mediation/contract_data/` —
  `mediation.schema.json`, SHA-256 `dc0c5617…503c`, and `mediation.vectors.json`,
  `6e0d5340…8d38` — with `publication.json` naming both digests; `make generate-models`
  changed nothing, `Description` not being a transport model. The schema's
  `automatic_rulings` is now `{delivery_end: {endorsement: payee, first_claim: mechanical,
  revisions: {cause: payee, ended_at: no_later_than_latest_earlier_claim, ruled_after:
  earlier_cases_closed_or_applied}, premature_stop_penalty: once_per_agreement}}`, with
  `revisions` absent for an authority that rules none; the single-string value is refused,
  with no compatibility path, the producer having changed its v1 interface in place before
  its 1.0.0. The vectors add the two revision traces; every earlier trace keeps its
  records, effects and snapshots, its first filing making one payments call fewer. Library
  integration, `make -C kit/arkhai-mediation test`: passed (141). `test_ruling_traces.py`,
  parametrized over the vectors, replays both revision traces through the client and
  through the adapter, which files each revision as a case of its own naming no earlier
  one (four new cases). `test_describe.py`: `describe()` returns the published
  description, its `automatic_rulings.delivery_end` advertising mechanical revisions and
  `case_concurrency.rulings` `net_prior_effects`; a description without `revisions` is
  returned without them. Unit, `test_advertisement.py`: the single-string form, revisions
  of cause `payer`, and a `delivery_end` entry without `first_claim` are refused.
  test-before at `3185b9f34`: the two new `describe` cases and three advertisement cases
  fail. The kit's README names the advertisement and the sixteen traces. Differs from the
  plan: no version bump, the kit being already a minor version past `dev`'s 0.3.2 for this
  change (0.4.0, section 2.1), and one bump per change being what `make
  check-version-bumps` holds. The publication matches what 5e.2 and 5f need; what 5f
  must arrange for its deal is in the handoff below.
- [x] 5e.2 Add under `e2e_vm_rate_dispute`, each on its own rate deal, rulings programmed
  from the vendored revision trace: the site's end of a lease the storefront has not
  heard of — event delivery and the storefront's loops held, the site terminating the
  lease, the buyer's `market end` filing its case with the storefront's concurrence, one
  event-delivery step delivering the site's report, then `deal-servicing` filing the
  payee's `delivery_end` for the earlier end as a new case, its programmed revision
  ruling returning only the earnings between the two ends with no second penalty, and
  the release proven apart; and earlier evidence after a filed end — the seller's filing
  ruled and closed, then an earlier seller failure recorded and revised — whose
  assertion is the one section 5f's live scenario shares (D6, D8, D9; the delta's
  scenario "The site's report arrives after the buyer's case"). Verify each locally
  against the VM lane.
  Done: two modules under `e2e_vm_rate_dispute`, their stages a new revision section of
  `rate_dispute_stages.py`, their hosts, pools, resources and GPU models (`GB10`, `RTX
  4000 Ada`) in `host_registry.py`, their orders in
  `tests/unit/test_recurring_purchase_stages.py`:
  - `test_earlier_evidence.py`, row 3, on the spot option: `Reservation06`,
    `RateDispute07` (a minute into the second period, t1), `Revision07` (with event
    delivery and the storefront's loops held, the site's operator terminates the lease
    through the provisioning client's `terminate_lease`; the lease `releasing`, the
    storefront's delivery still active with no end), `Revision08` (a period on, t2, two
    periods held), `SellerFiling08` and `SellerFiling09` (the administrator's end at t2,
    filed as the payee), `Revision10` (a period on, the first ruling resumed: a stop now
    and the period earned after t2 reversed, no penalty under spot, closed, asserted
    through `assert_payee_filing_ruled`), `Revision11` (the first rule removed, a gated
    rule ruling the next payee filing as `payee-revision-after-payee-ruling` rules a
    revision: `payee_filed`, `delivery_end_at` t1, a `stop` there returning its period, no
    penalty), `Revision12` (one event-delivery step, one servicing step: the recorded end
    the site's, at t1, its cause `termination`; two cases at the double, the first closed
    and the revision `applying`, waiting; every storefront filing accepted, the last
    naming the revision; the rate part holding one open extension; payments holding no
    event from the seller's account but its billing start), `Revision13` (one more step
    while the ruling waits: listed `ending` with `case_open`, `open_cases` the revision,
    no `filing_unanswered`, nothing more filed), `Revision14` (resumed: asserted through
    the new `producer_assertions.assert_payee_revision_ruled`), `Revision15` (one step:
    the recorded end `ruling` at t1, nothing more filed, `begin_teardown` from the lease
    the site's own end left releasing), the teardown, `RateDispute12` and the new
    `Revision16` (listed `ended`, the double holding both cases, closed). The lane run
    logged the first ruling reversing 250000 and the revision another 250000, the part
    keeping the first period.
  - `test_site_end_unheard.py`, row 2, on-demand: `RateDispute07` and `Revision07` as
    above at t_s, `Revision08b` (a minute on, an ungated rule ruling the buyer's filing as
    a payee-signed claim: a stop at the claimed end under the payer's `charged`
    treatment), `Revision09b` (the buyer's `market end --end-now-regardless`: its stop
    accepted, charging the second period, `assert_payer_stop`; the storefront's receipt at
    the lane instant, `buyer_surrender`, carrying its concurrence; the case ruled at once
    and closed, `assert_payer_surrender_ruled`, nothing reversed; the storefront's end
    `buyer_surrender`, no filing of its own), then `Revision11` to `Revision16` as above,
    the revision's rule taking the Agreement's penalty, the first on the Agreement, as
    `payee-revision-after-payee-signed-ruling` rules. The assertion held the revision's
    stop reversal to the second period, and the lane logged 500000 reversed in all, the
    part keeping nothing, its penalty taking the first period.
    `assert_payee_revision_ruled` takes one earlier case and reads each case's own payment
    events by the case its payload names: the revision filed once by the payee, its claim
    exactly the plain `delivery_end` of a delivered deal at the claimed end with cause
    `payee`, no later than the earlier claim, filed after the earlier case closed, held
    and lifted by its own extension; ruled `payee_filed` with a delivery end and a `stop`
    returning its period at the claimed end, and a `penalty` only where the earlier case's
    ruling took none; no stop of its own at payments; the stop's reversals what the part's
    stop settled, less the earlier case's reversals but its penalty's, less what a stop at
    the claimed end keeps, capped at what the part held; the penalty capped at what the
    part held after that. It holds a deal whose only part is the rate part: both traces
    also reverse once parts' unserved shares, which it would refuse as a `reverse` effect.
    Unit, `test_producer_dispute_assertions.py`, on the payments engine's output: holding
    after a payee's ruling applied a period late with no penalty and with one below the
    holdings, after one applied at once, and after a payee-signed ruling taking the first
    penalty; failing, naming the field and both values, on a reversal counting the earlier
    stop's reversal again, one counting the earlier penalty as a refund, a second penalty,
    a missing first penalty, an end later than the earlier claim, a revision filed before
    the earlier case closed, a payer's claim, a claim naming the earlier case, a stop of
    the revision's own, its extension left open, another basis, a ruled end off the claim;
    ignoring references, payloads but for their effect ids and case references, signatures
    and `observedAt`: passed (99 in the module). The other assertions' ignore-cases keep
    only the effect ids, as before. Outside the plan, the mediation lane double's stop
    rule: a stop whose time had passed reversed what the part earned beyond a stop at the
    ruling's time, capped at what it held, without netting earlier reversals, so a
    revision's stop on a part an earlier ruling stopped returned the earlier stop's
    reversal a second time (the producer's trace: 200 reversed where the double's rule
    gives 300). `stop_reversal_amount` now subtracts every earlier reversal of the part
    but a penalty's, which it tells by the double's own penalty key
    (`…:effect:<n>:part:<i>`, the producer's traces' scheme too), netting by amount, not
    by which earnings each returned. `test-compatibility`'s requirement "Lanes run a
    mediation double that answers from programmed rules" states the stop's reversal, so
    the change's delta gains it as MODIFIED, the netting in its text and a scenario for a
    later case's stop on a part an earlier ruling stopped. Unit `test_stop_reversal.py`
    (an earlier stop reversal and a reverse netted, a penalty's not, another part's not;
    and, over both vendored revision traces, the reversal each trace's revision stop
    brings, derived from the trace's snapshot after that stop) and application integration
    `test_rulings.py`
    (`test_a_revisions_stop_on_a_part_an_earlier_case_stopped_reverses_only_the_earnings_between`,
    through the typed control client and the kit's client): passed, `make -C
    tools/mediation-lane-double test` (117); test-before at `3185b9f34`: the three written
    before the fresh-context check fail; the trace cases collect nothing there, the base's
    vectors carrying no revision trace. The double's README and `test-compatibility`'s
    companion describe the netting. No version bump: the double is already 0.3.0 against
    `dev`'s 0.2.1 (5a.1). System level, the VM lane locally on fresh stacks under
    `E2E_VMS_PROJECT=coc-converge-vm`: both modules passed on the first run (79); 5e.3
    records the runs after the fresh-context check's fixes. Differs from the plan:
  - Row 3's earlier seller failure is the site's termination before the seller's own
    end, held unheard: a storefront records a failure at the lane's instant, which only
    moves forward, so only the site's report can carry an instant earlier than a filed
    end. Row 3 runs on the spot option: under the on-demand preset the first ruling's
    penalty (24 periods) takes every holding, and payments then refuses to extend the
    stopped part (`hold_not_extendable`), so the revision would be `not_held` and
    dismissed, with no reversal to show; spot states no penalty, so "no second penalty"
    is shown as the revision carrying no penalty effect.
  - Row 2's revision takes the Agreement's penalty, the first on the Agreement, as the
    trace the owner assigned it rules, and so returns the first period by the penalty
    beside the earnings between the two ends. The delta's scenario "The site's report
    arrives after the buyer's case" says the revision ruling "returns only the earnings
    between the two ends with no second penalty": the stop's reversal is those earnings
    and no second penalty is taken, but the payer gets back more; the delta is left as
    written, for the round's triage.
  - Row 2's part was stopped by the payer first, which no producer trace covers (the
    signed trace's part was stopped by the first ruling's stop), so its revision's
    reversal is the double's stop rule, named unqualified in its module docstring, README
    row and the marker, and added to the existing unowned row in
    `openspec/changes/README.md`.
  - Each row lists the revision `case_open` from a second servicing step
    (`Revision13`): the cycle's saved read of the authority precedes its filing
    dispatch, so the step that files the revision lists it next time.
  - Whether the event-delivery step's push or the servicing step's lease read brought
    the site's end to the storefront is not observed: the step reads the lease in any
    case, and a pushed report may park its destination (section 4's unowned row).
- [x] 5e.3 Verify the section: `make -C kit/arkhai-mediation test`, `e2e_vm_rate_dispute`
  passing locally on a fresh stack, the e2e unit suite, and `change-workflow run
  pre-commit converge-ongoing-compute-leases`. End-to-end: `e2e_vm_rate_dispute`, which
  validation's pipeline run must show passing.
  `make -C kit/arkhai-mediation test`: passed (141). `make -C tools/mediation-lane-double
  test`: passed (117). e2e unit suite (`make -C e2e-tests test-unit`): passed (1566, 1
  skipped) before the fresh-context checks; the focused modules after them,
  `test_producer_dispute_assertions.py` (99) and `test_recurring_purchase_stages.py`, and
  the whole suite again in the pre-commit below. System level, locally under the change's
  own project names, each stack taken down after: on a fresh VM stack,
  `e2e_vm_rate_dispute` in full passed (464), its thirteen rows; on a fresh bare-metal
  stack (`E2E_BARE_METAL_PROJECT=coc-converge-bm`), `e2e_bare_metal_rate_dispute`, whose
  rows share the closing stage this section split and the mediation double, passed (489);
  both before the fresh-context checks, which added assertions to `Revision12` and the
  rule's part to `Revision08b`; on a fresh VM stack after them, the two new modules
  passed again (79). The changes after that run are docstrings, notes, the double's
  docstring and a unit test of it. `change-workflow run pre-commit` on the final code:
  after-functional-change passed; pre-commit-functional passed (check-packaging, which
  `schema/SOURCE.md` asks after a refresh, and `test`, every suite, in 545s);
  pre-commit's only failure is the expected citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which that
  section creates. End-to-end scenarios confirmed as planned: `e2e_vm_rate_dispute` runs
  both rows of this section.

  Fresh-context check of the section's diff, and what came of it:
  - `Revision12` did not assert the site's end's cause, which the notes stated: it now
    holds `termination`, the last filing naming the revision and one open extension.
  - The double's stop rule changed with no delta for the requirement that states it:
    the change's `test-compatibility` delta gains "Lanes run a mediation double that
    answers from programmed rules" as MODIFIED, with a scenario.
  - The assertion's docstring claimed every earlier ruling where the code reads one
    earlier case, and a hosted authority's at-once ruling was claimed without a test:
    narrowed, and a unit case added; the filed claim's `delivered` now compared exactly;
    failure cases name both values, with more of them; the other assertions'
    ignore-cases keep payloads' effect ids alone again.
  - Wording for row 2 said "the earnings between the two ends" where its reversal is
    the period the payer's `charged` stop took: the stages, marker and docstrings now
    say what the stop settled beyond what a stop at the site's end keeps.
  - `Revision08b` hard-coded the rate part's index; blank lines and long lines; the
    double's README restored that it nets by amount.
  - Declined, for the round's triage: the delta scenario "The site's report arrives after
    the buyer's case" says `market end`, where the row's buyer, as row 1's, runs `market
    end --end-now-regardless`, the path with a receipt and a `delivery_end(cause=payer)`
    filing (5b.1), and says the ruling "returns only the earnings between the two ends",
    where the trace the owner assigned row 2 also takes the first penalty (5e.2); and
    `design.md`'s R4, which says `automatic_rulings` "takes a new value", where it is now
    a structure — both the design's and the owner's to word.

  The second fresh-context check, after those fixes:
  - Three places said the revision's live verification scenario shares the assertion,
    which section 5f has not written: dropped from the README, `Revision14` and the
    module docstring; 5f adds it.
  - `Revision12` and `Revision07` docstrings claimed what the stages do not check (the
    open extension's owner, the teardown held): trimmed. Row 2's docstring said the payer
    pays nothing, which no stage asserts directly: it now says the payer pays only what
    the part kept, which `RateDispute12` holds.
  - The claim that the double nets as the producer's traces do had no test: the double's
    unit suite now runs its rule on both vendored revision traces.
  - The 5f handoff's "a hosted authority rules at once, so its stop reverses nothing"
    was wrong as a general statement: qualified.
  - Declined: a promotion-record row and a proposal clause for the double's netting,
    which is a fix under D12's "effects executed", not a decision, and `design.md` and
    `proposal.md` are planning's; editing the permanent companion before closeout, as
    sections 5d, 6 and 6a did, the companion matching the code.

  Handoff:
  - For 5f: `assert_payee_revision_ruled` is the shared assertion; it takes the one
    earlier case and reads each case's events by the case their payload names, which the
    producer's traces carry too, and holds a deal whose only part is the rate part. Its
    deal must leave the part holding money after the first ruling: once an earlier penalty
    has taken every holding, payments refuses to extend the stopped part and the revision
    is `not_held` and dismissed. The on-demand preset's penalty takes every holding; the
    lane twin runs on the spot option. Where the first filing is ruled before the part
    earns past its claimed end, its stop reverses nothing and the revision's reversal is
    what the stop settled less what a stop at the revised end keeps; where it earns past
    it first, as in the producer's `payee-revision-after-payee-ruling`, the earlier stop's
    reversal is netted; the assertion holds both, as its unit cases show.
  - For 5f: the earlier seller failure is the site's termination before the seller's
    end, with the report unheard (`Revision07`): in a live topology the scenario needs
    the site's event delivery and the storefront's servicing held, or the storefront
    hears of the termination before its own end. `describe()`'s
    `automatic_rulings.delivery_end.revisions` is what an authority ruling revisions
    advertises; a description the vendored schema refuses raises
    `MediationProtocolError`.
  - For 6b: `Revision07`, `Revision08b`, `Revision09b` and `Revision11` to `Revision16`
    reach the domain only through the purchase driver and the shared helpers;
    `Revision07` terminates the lease `deal_state.deal_lease` resolved, through the
    provisioning client. A twin lists them in
    `test_site_end_unheard.py`'s order with bare metal's listing stages.
  - A rule on the mediation double matches every filing on the transaction from its
    filer, so a row filing a second payee claim removes the first rule before
    installing the next (`Revision11`).
  - The storefront records a site's termination it was not asked for with cause
    `termination` until a ruling's end replaces it.
  - `RateDispute13` holds the double to the row's one case, `Revision16` to both; both
    are `_deal_listed_ended`.
  - The GPU models no e2e module names yet, for 6b: `RTX 4500 Ada`, `RTX 5000 Ada`.
    5d's list is superseded.

## 5f. The revision's live verification scenario

Delivers D14's scenario. Implements `test-compatibility`'s modified "Rate deals and
dispute filings are verified live against a prepared topology", its revision and the
scenarios "A revision is ruled live" and "The authority does not rule revisions".
Touches `e2e-tests/tests/e2e/roles/scenarios/vms/live/`, its `stages.py`,
`e2e-tests/pyproject.toml` and `e2e-tests/Makefile`. Follows section 5e.

- [x] 5f.1 Add the revision's live verification scenario under `e2e_vm_live_dispute`,
  extending the live seller-filing scenario on a deal of its own in the live
  verification form: after the seller's filing is ruled and closed, the storefront
  records an earlier seller failure and files the payee's revision, and the scenario
  reads the ruled entry and the payment snapshot through the public clients and holds
  them to the assertion it shares with section 5e's earlier-evidence row — basis
  `payee_filed`, the earlier delivery end, a stop whose reversal covers only the
  earnings between the two ends, no second penalty, the case closed. It reads the
  authority's advertisement through `MediationClient.describe()` and leaves the
  observation unproven, naming the requirement, when the authority does not advertise
  mechanical revisions or its description is one the vendored schema refuses; it
  states its topology requirements as `system-tests.md` asks (D14). Keep
  `e2e_vm_live_dispute` in no lane, and update `e2e-tests/pyproject.toml`'s description
  of it. Verify it collects and skips with its blocked reason with no external target,
  and the shared assertion passes in the lane twin.
  Done: `e2e-tests/tests/e2e/roles/scenarios/vms/live/test_earlier_evidence.py`, named
  after its lane twin as every live module is, under `e2e_vm_live_dispute`, its one
  observation `REVISION`, on the spot option (its own host, pool, resource and GPU model,
  `RTX 5000 Ada`, in `host_registry.py`), holding event delivery beside the seller's
  filing's holds. Its prerequisites gain `mechanical_revisions` (`vms/live/conftest.py`),
  after `mediation_target` and before every hold: the dispute authority the buyer's
  registry recommends with the run's target's identity, found whole, `params` included,
  in the registry's descriptor (`helpers/mediation.recommended_authority`), its
  advertisement read through `MediationClient.describe()` (`describe_authority`);
  `revision_requirement_unmet` (`vms/live/stages.py`) names `REVISION_REQUIREMENT` when
  `automatic_rulings.delivery_end` names no `revisions`, and with the schema's refusal
  when the client's `MediationProtocolError` comes from the vendored schema's own error;
  any other failure of the read is raised. A registry recommending no such authority is
  a blocked skip too. Its stages, new in `vms/live/stages.py`: `LiveDispute07`,
  `LiveRevision07` (the part's second-period end read from the snapshot's `started`; a
  term ending before the seller can file, the second period's end plus the poll bound,
  fails naming `LIVE.MAXIMUM_TERM_SECONDS`, and the harness's clock past the second
  period's end fails naming `LIVE.POLL_BOUND_SECONDS` and `LIVE.PERIOD_SECONDS`; then the
  lease terminated unheard), `LiveRevision08` (the snapshot polled until two periods are
  earned and held, bounded by the second period's end plus the poll bound),
  `LiveRevision09` and `LiveRevision10` (the seller's filing and its ruling, through the
  bodies `LiveSellerFiling09`/`10` now share as `_the_storefront_files_as_payee` and
  `_the_sellers_filing_ruled`), `LiveRevision11` (the site's end the storefront recorded
  taken as the revision's claimed end, held earlier than the seller's and between the
  second period's start and end) and `LiveRevision12` (the revision's case polled until
  closed and held to `assert_payee_revision_ruled`). The lane twin's inputs became
  functions both use: `rate_dispute_stages.terminate_the_lease_unheard` and
  `file_the_revision`, which `Revision07` and `Revision12` now call.
  `e2e-tests/pyproject.toml`'s marker description, `e2e-tests/README.md`'s "Live
  verification" (the module's row, its one observation and its prerequisite, the
  second wait and two record polls, the requirement of an authority advertising
  mechanical revisions in the contract's terms, event delivery pausable and steppable,
  two cases filed, the run settings' constraints, the cases the caller closes and the
  module's cleanup), `TESTING.md`'s "Live verification" and `test-compatibility`'s
  companion name the module; the Makefile's comment already keeps the marker in no lane
  and needed no change. Unit (`make -C e2e-tests test-unit`):
  `test_live_verification.py`, through `describe_authority` and the kit's client over a
  mock transport (the vendored description meets the requirement; one with no
  `revisions` or no `delivery_end` names it; the single-string advertisement names it
  with the schema's refusal; a description naming another authority, a body that is no
  JSON and an error status raise), and over the module's declared stages (every stage
  skipped with the requirement leaves the revision unproven, naming it; made only when
  every stage passed, failed when its last stage failed); `test_mediation_helper.py`
  (the recommendation naming the run's identity found with its parameters among
  others, none found otherwise; the description read once as the buyer at the root and
  returned as served; the kit's own suite covers its refusals); the module registered in
  `test_recurring_purchase_stages.py`'s orders (its shared stages' set and order, and
  every stage's state handoff; the order of its own stages is checked by no test) and in
  `test_scenario_cleanup_order.py`'s live gates (from pytest's setup plan, its
  prerequisites, `mechanical_revisions` among them, before its holds). Not exercised by
  any test: the fixture's own body against a registry, and `LiveRevision07`'s two
  settings checks. test-before at `HEAD`: the `describe_authority` case fails and the
  rest of `test_mediation_helper.py` passes; `test_live_verification.py` imports names
  only this section adds, so it fails at collection there. System level, the VM lane
  locally on a fresh stack under `E2E_VMS_PROJECT=coc-converge-vm`, taken down after,
  `E2E_MODULE="e2e_vm_rate_dispute or e2e_vm_live_dispute"` over the two lane revision
  modules and `vms/live/`: 79 passed, the lane twin's rows (`test_earlier_evidence.py`,
  whose `Revision14` holds the shared assertion, and `test_site_end_unheard.py`, both
  now through the extracted functions); 93 skipped, the three live dispute modules'
  stages skipping at `payments_config` naming the lane-owned payments target (the
  marker expression collects no `e2e_vm_live_rate_servicing` module), and the revision
  module logging its observation unproven with that reason. That run preceded the
  fresh-context checks' fixes, which changed only the live module's prerequisites and
  stages, none reached in a lane before `payments_config` skips, and its unit tests.
  Differs from the plan:
  - The site's end is the storefront's record of it, read after the event-delivery
    step, not an instant the harness reads, so no clock of the harness's is compared
    with the site's; only the check before the termination reads the harness's.
  - Where the hosted authority rules the seller's filing at once, its stop reverses
    nothing and the revision returns the second period, what a stop at the seller's end
    settled beyond what one at the site's end keeps; the assertion holds that as it
    holds the lane twin's netted case (5e's handoff).

  Fresh-context check of the section's diff, and what came of it:
  - The run settings the revision needs were unstated and its failures named none: the
    README states them, and `LiveRevision07` names `LIVE.PERIOD_SECONDS`,
    `LIVE.POLL_BOUND_SECONDS` and `LIVE.MAXIMUM_TERM_SECONDS`.
  - Every `MediationProtocolError` was taken for an unmet requirement, a description
    naming another authority and a body that is no JSON among them: only the schema's
    refusal is now, the rest raised, with unit cases through the real client.
  - `test-compatibility`'s companion and the README's introduction to the dispute
    modules still named two modules and one wait: both updated.
  - The notes overstated the site's end's bounds, the unit evidence for the outcome, the
    stage-order check and which live modules skipped: the lower bound is asserted, and
    the notes say what each test covers. The helper's refusal test repeated the kit's,
    and is dropped; `TESTING.md`'s paragraph reflowed.

  The second fresh-context check, after those fixes:
  - The advertisement was read after the purchase on the premise that only the
    Agreement states the authority whole; the registry's descriptor recommends it whole,
    so it is now the `mechanical_revisions` prerequisite, before the holds and anything
    bought, and the stage that read it after the purchase is gone.
  - The term check ignored the poll bound before the seller files: it now requires the
    term to outlast the second period's end plus `LIVE.POLL_BOUND_SECONDS`.
  - The README's mechanical-revision requirement now states the contract's terms (cause
    `payee`, the latest earlier case, every earlier case closed or applied, netted
    against the Agreement's rulings); it names the revision's filing beside the seller's
    as revealing a missing credential, the token's third use, and the module's cleanup.
  - Docstrings said the seller's end falls a period after the site's; it falls after
    the second period's end.
  - The unit outcome test fabricated a stage's skip; with the check a fixture, it
    states what the setup skip gives every stage, and the untested fixture body and
    settings checks are named above.

- [x] 5f.2 Verify the section: the e2e unit suite and `change-workflow run pre-commit
  converge-ongoing-compute-leases`. End-to-end: `e2e_vm_live_dispute`'s revision
  scenario is live evidence the coordinator supplies (section 7); no pipeline lane runs
  it.
  e2e unit suite (`make -C e2e-tests test-unit`): passed (1587, 1 skipped) before the
  fresh-context checks; after them the focused modules, `test_live_verification.py`,
  `test_mediation_helper.py`, `test_recurring_purchase_stages.py` and
  `test_scenario_cleanup_order.py`, passed (371), and the whole suite again in the
  pre-commit below. `change-workflow run pre-commit` on the final code:
  after-functional-change passed, relocking nothing; pre-commit-functional passed
  (check-packaging, and `test`, every suite, in 492s); pre-commit's only failure is the
  expected citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which that
  section creates. End-to-end scenarios confirmed as planned: no pipeline lane runs
  `e2e_vm_live_dispute`; its revision module is the live evidence section 7's
  coordinator supplies, and its lane twin, `e2e_vm_rate_dispute`'s
  `test_earlier_evidence.py`, is what validation's pipeline run shows.

  Handoff:
  - For section 7: the coordinator runs `make -C e2e-tests test-module
    MODULE=e2e_vm_live_dispute PYTEST_ARGS=tests/e2e/roles/scenarios/vms/live/test_earlier_evidence.py`
    against a topology meeting `e2e-tests/README.md`'s "Live verification", the
    dispute authority advertising `automatic_rulings.delivery_end.revisions`; the module
    logs the revision's outcome at its end, made, failed or unproven with its reasons,
    which the summary reports. On wall time it runs past the part's second period,
    over half an hour with the lanes' default `LIVE` settings; a short period needs
    `LIVE.POLL_BOUND_SECONDS` below it.
  - The live module needs the provisioning service's event delivery held and stepped,
    which only this repository's provisioning service offers, as the README states.
  - The advertisement is read for the authority the registry recommends; the bought
    Agreement's pin is checked again in `LiveDispute07`, as in the other dispute modules.
  - `rate_dispute_stages.terminate_the_lease_unheard` and `file_the_revision` take the
    deal through the purchase driver alone, so 6b's bare-metal twin can call them as the
    VM rows do. The GPU model no e2e module names yet is `RTX 4500 Ada`; the bare-metal
    rate rows select no GPU model.

## 6. The bare-metal lane's rows and twins

Amended before its session started, sized as section 5 was: its dispute rows moved to
sections 6a and 6b, each sized for one session.

Delivers D9's bare-metal servicing rows. Implements `test-compatibility`'s added "The remaining rate
rows are qualified on lane time" (the both-lane rows' bare-metal half) and the renamed and
modified "A dispute on a running rate deal is qualified in both compute lanes". Touches
`e2e-tests/tests/e2e/roles/scenarios/bare_metal/rate_servicing/`, a new
`e2e-tests/tests/e2e/roles/scenarios/bare_metal/rate_dispute/`, `e2e-tests/pyproject.toml`
and `e2e-tests/Makefile`.

- [x] 6.1 Add to `bare_metal/rate_servicing/` under `e2e_bare_metal_rate_servicing`: the
  buyer's earlier stop during a spot notice and the on-demand notice refused at the
  bare-metal storefront's `deals preempt` (D9). Verify each locally with
  `make -C e2e-tests test-e2e-bare-metal E2E_MODULE=<marker>`.
  Done: two modules under `e2e_bare_metal_rate_servicing`, the VM rows' twins on the
  shared stages unchanged, each on a whole host its driver seeds (the bare-metal rows
  name no host registry entry or GPU model):
  `bare_metal/rate_servicing/test_notice_buyer_stop.py` (the spot option,
  `SPOT_NOTICE_SECONDS`: `Preemption07`, `Recurring08` before the notice is due,
  `NoticeBuyerStop09`, the teardown, `Recurring09`, `Recurring10`) and
  `test_notice_refused.py` (the on-demand option: `NoticeRefused07`, then the recurring
  purchase's buyer end). Their orders join the both-lane entries of
  `tests/unit/test_recurring_purchase_stages.py`; the bare-metal marker's description in
  `e2e-tests/pyproject.toml` and the e2e README's "Rate servicing rows" (five rows in both
  lanes, five more in the VM lane) name them. System level, the bare-metal lane locally
  on a fresh stack (`E2E_BARE_METAL_MODULE=e2e_bare_metal_rate_servicing`,
  `E2E_BARE_METAL_PROJECT=coc-converge-bm`, taken down after): passed (154), every
  stage of the five rows, the new modules 32 and 31 stages, none skipped; the bare-metal
  storefront refused the on-demand notice with "accepted option has no payee
  entitlement; actual seller non-delivery uses delivery_end". The plan's
  `E2E_MODULE` is the VM lane's variable; the bare-metal target reads
  `E2E_BARE_METAL_MODULE`.
  Differs from the plan, as section 5a's VM twin does: the notice goes through the typed
  seller lifecycle client, `SyncSellerLifecycleClient.notice`, the one call
  `bare-metal-storefront deals preempt` makes, signed as the lane's storefront
  administrator. The command builds its client from the storefront's configuration
  files and `ARKHAI_IDENTITY_CREDENTIAL`, and `e2e-tests` does not install
  `arkhai-bare-metal-storefront`. So the lane proves the bare-metal storefront's refusal
  and its servicing of a held notice, not the command's path to them. The command's own
  path is application integration for an accepted spot notice only: the VM storefront's
  `tests/integration/test_spot_notice.py::test_preempt_cli_recovers_pending_stop_and_an_earlier_payer_end`
  runs `deals preempt` through each domain's CLI, `bare_metal` among its parameters, its
  client factory replaced. The bare-metal storefront's own `test_spot_notice.py` sends an
  accepted spot notice through the typed client. No test refuses an on-demand notice
  through the bare-metal storefront or its command but `NoticeRefused07`, whose refusal
  is the kit's shared `SellerServicing` rule, so the bare-metal row shows the storefront
  routing the notice to it. This joins section 5a's open item for the round's triage
  ("refused at `deals preempt`" in the delta and D9). The fresh-context check named the
  cheapest way to prove the command's refusal: a case in that parametrized test where an
  on-demand notice through each domain's `deals preempt` exits 1 naming `delivery_end`.
  Running the command in the bare-metal lane would instead need the storefront package
  as an `e2e-tests` dependency and its settings pointed at the lane.
  Outside the plan: `test-compatibility`'s companion, "Ordinary Arkhai purchase
  evidence", listed three rate rows in both lanes; it now names the two added here.
- [x] 6.2 (Moved to sections 6a and 6b.) Add `bare_metal/rate_dispute/` under a new marker `e2e_bare_metal_rate_dispute`,
  sharing the VM rows' stages where their bodies agree: the twins of the VM lane's
  seller's filing ruled mechanically and buyer's contested case ruled by an operator;
  the buyer's end with the payment authority unreachable; the site's end of a lease the
  storefront has not heard of with the payee's revision; a seller that never files; the
  contested case asserting both evidence classes — each through the bare-metal
  storefront's administrator end, the bare-metal buyer's commands and its teardown (D9;
  the delta's scenario "The bare-metal lane rules both"). Register the marker in
  `e2e-tests/pyproject.toml` and the bare-metal lane's marker expression in
  `e2e-tests/Makefile`. Verify each locally with `make -C e2e-tests test-e2e-bare-metal
  E2E_MODULE=e2e_bare_metal_rate_dispute`, and the hold check accepting the new module.
- [x] 6.3 Verify the section: `e2e_bare_metal_rate_servicing` passing locally on a fresh
  stack, the e2e unit suite, and `change-workflow run pre-commit
  converge-ongoing-compute-leases`. End-to-end: `e2e_bare_metal_rate_servicing`, which
  validation's pipeline run must show passing.
  System level: 6.1's run, `e2e_bare_metal_rate_servicing` passed in full on a fresh
  stack (154). e2e unit suite (`make -C e2e-tests test-unit`): passed (1508, 1 skipped),
  the stage-order check holding both new modules to their orders, and
  `test_scenario_lane_holds.py` requiring every hold of them. `change-workflow run
  pre-commit`, on the final tree: after-functional-change passed; pre-commit-functional
  passed (check-packaging, and `test`, every suite, in 488s); pre-commit's only failure
  is the expected citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which that
  section creates. The fresh-context check's fixes after the lane run change the task
  note and a sentence of `test-compatibility`'s companion, nothing the lane runs. End-to-end
  scenarios confirmed as planned: `e2e_bare_metal_rate_servicing` runs both rows. No
  `change-workflow run test-before`: the new modules run only against a lane, and the
  unit check's change only lists them. No owed lines: nothing here needs a push to show.

  Fresh-context check of the section's diff, and what came of it:
  - 6.1's note said no bare-metal test runs `deals preempt`; the VM storefront's
    `test_spot_notice.py` runs it through both domains' CLIs for an accepted spot
    notice. Corrected, with the check's suggestion for the open item.
  - `test-compatibility`'s companion, "Ordinary Arkhai purchase evidence", listed three
    rate rows in both lanes, and no closeout task touched that paragraph: fixed.
  - `TESTING.md`'s "The canonical compute deal" still says three rate modules each; it was
    already stale for the VM lane, and 8.9 owes "the rows by lane" there. Left to 8.9.
  - The open item on "refused at `deals preempt`" stays for the round's triage, as 6.1's
    note says.

  Handoff:
  - A bare-metal rate row needs no host registry entry or GPU model: its driver seeds a
    machine and a pool override of its own. A new row is a module beside
    `test_preemption.py`, its `RateRow` stating the notice, and an entry in the both-lane
    or a domain's own map of `ORDERS` in `tests/unit/test_recurring_purchase_stages.py`.
  - The bare-metal lane target reads `E2E_BARE_METAL_MODULE`, not `E2E_MODULE`. Sections
    6a and 6b's verification lines say "against the bare-metal lane"; use that variable
    with `E2E_BARE_METAL_PROJECT=coc-converge-bm`. The five rate-servicing rows take about
    a minute on a stack built in a few more.
  - The shared rate stages ran unchanged in bare metal, its hint carrying the payer's end
    out at the site before `Recurring08`'s servicing step, as `Recurring08`'s docstring
    says.

## 6a. The bare-metal lane's dispute twins and buyer rows

Delivers the twins of the VM lane's two rate dispute rows and the bare-metal half of rows
1, 12 and 12b (D9). Implements `test-compatibility`'s renamed and modified "A dispute on a
running rate deal is qualified in both compute lanes" and its scenario "The bare-metal
lane rules both", and the added "The remaining rate rows are qualified on lane time".
Touches a new `e2e-tests/tests/e2e/roles/scenarios/bare_metal/rate_dispute/`,
`e2e-tests/pyproject.toml` and `e2e-tests/Makefile`. Follows sections 5b and 5d, whose
stages it shares.

- [x] 6a.1 Add `bare_metal/rate_dispute/` under a new marker `e2e_bare_metal_rate_dispute`,
  sharing the VM rows' stages where their bodies agree, each on its own whole-host rate
  deal through the bare-metal storefront's administrator end, the bare-metal buyer's
  commands and its teardown: the seller's filing ruled mechanically and the buyer's
  contested case ruled by an operator; the buyer's end with the payment authority
  unreachable; a seller that never files; the contested case asserting both evidence
  classes (D9; the delta's scenario "The bare-metal lane rules both"). Register the
  marker in `e2e-tests/pyproject.toml` and the bare-metal lane's marker expression in
  `e2e-tests/Makefile`, with its comment. Verify each locally against the bare-metal
  lane, and the hold check accepting the new module.
  Done: every body agreed, so the VM rows' stages moved whole, `git mv`, from
  `scenarios/vms/rate_dispute/stages.py` to `helpers/rate_dispute_stages.py`, beside
  the other shared stages; they reach the domain only through the row's
  `RecurringPurchaseDriver` and the shared helpers. The module docstring now names both
  lanes, the doubles' rule ids lost their `vm-` prefix, and the docstrings of
  `Unreachable14` (its method renamed `..._and_files_nothing`) and `NeverFiles12`
  say where each lane carries the end out at the site. Both storefronts carry out
  the administrator's end and the buyer's surrender as they record them (each
  storefront's `interrupt` and the kit's `end_delivery` route call `drive_physical`);
  only the payer's end recorded on a stop's hint differs, carried out at once by the
  bare-metal storefront (`lifecycle.py`'s peer handler, as `Recurring08` says) and
  by the next servicing step in VM. `begin_teardown` reads the same state after a
  servicing step in both lanes. Every VM rate-dispute module,
  `scenarios/vms/live/stages.py` (its imports and its four citations of the stages'
  functions) and `tests/unit/test_live_verification.py` use the new path, and their
  first-party imports are re-sorted. Five modules under
  `scenarios/bare_metal/rate_dispute/`, each named as its VM twin and declaring the
  same stages, with bare metal's listing stages (`BareMetalRateListingPublished`,
  `BareMetalPublicationClosesListing`) in place of VM's:
  `test_seller_filing.py`, `test_buyer_contested_case.py`,
  `test_buyer_end_unreachable.py`, `test_seller_never_files.py` and
  `test_contested_evidence.py` (in-process buyer through `arkhai_bare_metal_buyer.cli`,
  `BareMetalRateWatchdogDriver`, and the bare-metal buyer's `evidence_store()`). Their
  `conftest.py` follows the bare-metal rate servicing rows' (the driver seeds a machine
  and pool override of its own, so a row names no host or GPU model), adding
  `mediation_target`, `buyer_evidence`, `purchase_driver_type`, and the in-process
  command's interruption in the cleanup. Every row buys the on-demand option, so the
  conftest takes no `rate_row`. The marker is in `e2e-tests/pyproject.toml` and in the
  bare-metal lane's `E2E_BARE_METAL_MODULE`, with a comment.
  `tests/unit/test_recurring_purchase_stages.py` reads the dispute stages from their new
  path and lists the five modules for both domains, with the VM rows' orders; no order
  names the dispute stages, as before the move, so a new check holds each bare-metal
  row to its VM twin's stages in run order, the dispute stages among them, but for
  the domain's listing stages, and refuses a constructed row whose dispute stages
  are out of its twin's order.
  System level, the bare-metal lane locally on a fresh stack
  (`E2E_BARE_METAL_MODULE=e2e_bare_metal_rate_dispute`,
  `E2E_BARE_METAL_PROJECT=coc-converge-bm`, taken down after): passed (175), on the
  first run, every stage of the five modules (34 to 37 each), none skipped. e2e unit
  (source checks, no services): `make -C e2e-tests test-unit` passed (1535, 1
  skipped), among them the stage order and handoff of the five modules, and
  `test_scenario_lane_holds.py` requiring every hold of each, the lane's marker
  expression selecting them; after the fresh-context check's fixes, with the twin
  check, 1542 passed, 1 skipped. Both lanes' rate-dispute modules and the VM live modules
  collect (729). Outside the plan, the permanent descriptions of the in-process buyer named the
  VM rate-dispute row alone: `test-compatibility`'s companion ("Lane time") and
  `TESTING.md` now say each lane's, and the companion's "The in-lane mediation double"
  says each compute lane's rate-deal disputes, not the VM lane's. The e2e README's
  "Rate-deal disputes" names the new rows, each row's path to its end or filing and
  the stages' path, and its payment-scenario list names the marker. Also outside the
  plan, two one-line marker corrections `openspec/changes/README.md` held as unowned
  rows "for the next change touching the e2e markers": `e2e_vm_rate_dispute`'s
  description listed a reverse among the seller's filing's ruled effects, which the
  new marker had copied, and `e2e_vm_dispute_lost_filing`'s said the repeated
  operator end adopts the case, where the servicing retry does. Both fixed in
  `e2e-tests/pyproject.toml`, the new marker too, and both rows removed.
  System level after those changes, the VM lane locally on a fresh stack
  (`E2E_MODULE=e2e_vm_rate_dispute`, `E2E_VMS_PROJECT=coc-converge-vm`, taken down
  after), since its eleven rows now import the moved stages and program the renamed
  rule ids: passed (385), none skipped. Both lane runs preceded the fresh-context
  check's fixes, which change docstrings, one test method's name, marker and README
  text and unit tests, no stage's behaviour; the lanes were not run again.
- [x] 6a.2 Verify the section: `e2e_bare_metal_rate_dispute` passing locally on a fresh
  stack, the e2e unit suite (`test_scenario_lane_holds.py` among it), and
  `change-workflow run pre-commit converge-ongoing-compute-leases`. End-to-end:
  `e2e_bare_metal_rate_dispute`, which validation's pipeline run must show passing.
  System level: 6a.1's runs, `e2e_bare_metal_rate_dispute` passed in full on a fresh
  bare-metal stack (175) and `e2e_vm_rate_dispute` on a fresh VM stack (385). e2e unit
  suite (`make -C e2e-tests test-unit`): passed (1542, 1 skipped) on the final tree.
  `change-workflow run pre-commit`: run before the fresh-context check's fixes,
  after-functional-change passed, pre-commit-functional passed (check-packaging, and
  `test`, every suite), and pre-commit's only failure was the expected citation of
  section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which that
  section creates; run again on the final tree, the same: after-functional-change
  passed, pre-commit-functional passed (check-packaging, and `test`, every suite, in
  497s), and pre-commit's only failure that citation. End-to-end scenarios confirmed
  as planned: `e2e_bare_metal_rate_dispute` runs every row of this section, and
  `e2e_vm_rate_dispute` its VM twins on the moved stages. No `change-workflow run
  test-before`: the new modules run only against a lane, and the unit check's new
  cases read files the base does not have. No owed lines: nothing here needs a push
  to show.

  Fresh-context check of the section's diff, and what came of it:
  - The storefronts' difference was claimed of every end recorded on a request; only
    the payer's hint differs (above). Narrowed in the stages' docstring, the README
    and 6a.1's note; `Unreachable14` no longer implies a step carries the surrender
    out.
  - `scenarios/vms/live/stages.py` still cited the stages' functions at their old
    module: fixed.
  - The new marker copied the VM marker's "reverse of the earnings since the end",
    an unowned row's: both fixed (above), with the lost-filing marker's row beside it.
  - `test-compatibility`'s companion, "The in-lane mediation double", said the VM
    lane's rate-deal disputes: fixed (above).
  - The README said every row ends through the administrator's end and the buyer's
    `end`, and that the rows declare the same stages: each row's path is named, and
    bare metal's listing stages excepted.
  - The shared stages' docstring listed the bare-metal lane's rows, an inventory that
    goes stale: dropped. Nits fixed: "Its driver" read as the VM twin's, a third blank
    line, a broken README wrap.
  - Its suggestion, a source check holding each bare-metal twin to its VM twin's
    stages, is added (above).
  - Declined: moving the README's sentence on the storefronts' difference to
    `TESTING.md`; the e2e README's scenario sections already describe their rows'
    behaviour, and `TESTING.md`'s rate-dispute paragraph, still the VM lane's two
    rows, is 8.9's "the rows by lane", as section 6.3 recorded. No second check: the
    fixes are wording, one method name and a unit check.

  Handoff:
  - The rate-dispute stages are `helpers/rate_dispute_stages.py`, shared by both
    lanes; section 6b's bare-metal revision row and 5e's VM rows add theirs there. A
    bare-metal row named as a VM row must declare its twin's stages: the twin check
    in `test_recurring_purchase_stages.py` compares every module in
    `bare_metal/rate_dispute/` with `vms/rate_dispute/` of the same name, so 6b's
    revision row either has a VM twin of its name or the check must exempt it.
  - A bare-metal rate-dispute row needs no host, pool or GPU model: the conftest's
    driver seeds its own machine and pool override, and every row buys the on-demand
    option, so there is no `rate_row`. A row on another option adds one, as
    `bare_metal/rate_servicing/conftest.py` does.
  - The in-process bare-metal buyer is `in_process_buyer(cli,
    command_module=arkhai_bare_metal_buyer.cli)`; its evidence store is
    `arkhai_bare_metal_buyer.evidence.evidence_store()`.
  - The bare-metal storefront carries out the payer's end recorded on a stop's hint
    at once, held loops notwithstanding, so a stage reading the site between the hint
    and a servicing step would find the end carried out in bare metal and not yet in
    VM; no shared stage reads it there.

  Round 2 triage fixes (review 44, the owner's notes 46, and the open items sections 1,
  5a, 5d and 6 left for the triage, at `32a12b725`):
  - 44 F1, the owner choosing to narrow the claim: no published trace rules the
    ruling's stop on a part the payer stopped first (`test_buyer_end_unreachable.py`,
    both lanes) or a penalty on a delivered deal's setup charge
    (`test_penalty_above_holdings.py`, `test_setup_alone_held.py`), so their netted
    amounts are the mediation double's execution over the payments engine. The delta's
    "The remaining rate rows are qualified on lane time" now says so and requires the
    rows to name those amounts unqualified against the dispute authority, which their
    docstrings, README rows and marker descriptions now do (below); D12's "Rulings are
    programmed, effects executed" no longer says the double "computes nothing". The
    two unowned-work rows stay the gaps' owner; the surrender's row now names its
    bare-metal twin too. The fresh-context check found the rows did not yet say
    "unqualified": the four modules' docstrings (VM `test_buyer_end_unreachable.py`,
    `test_penalty_above_holdings.py`, `test_setup_alone_held.py`, and the bare-metal
    `test_buyer_end_unreachable.py`), their README rows and the two markers'
    descriptions now do, and the delta names those three places.
  - 44 F2: library integration,
    `kit/deal-lifecycle-buyer/tests/integration/test_end_recovery.py`,
    `test_rate_surrender_resends_its_one_journaled_stop_until_payments_answers`:
    the immediate surrender with the payment authority unreachable, then its answer
    lost, then accepted, submits one identical journaled stop each run, keeps the
    receipt and the case from the first run, and sends nothing more once accepted.
    5b.1's note no longer calls the surrender's identity inferred. It passes on
    `32a12b725` too, pinning unchanged behaviour, so no `test-before`.
  - Section 1's open item (1-note), the owner choosing to state the behaviour in the
    delta rather than add a store read: the adapter cannot tell a claim the authority refused
    outright from one of unknown outcome, so a later claim waits behind it, the deal
    repair required. The delta's "Filing identities and revised requests are safe
    across callers" now states it, with the scenario "A changed claim follows an
    original the authority refused", proven by library integration
    `kit/arkhai-mediation/tests/integration/test_semantic_filing.py`,
    `test_a_changed_claim_behind_an_original_the_authority_refused_stays_pending`
    (passing on `32a12b725` too). The `OperationStore` read that would release the slot
    is an unowned-work row in `openspec/changes/README.md`.
  - Sections 5a and 6's open item (5a-note), the owner choosing to reword the claim and
    prove the command at application integration rather than run it in the lanes: the lanes' refused-notice rows send the notice through
    the typed client `deals preempt` calls, since the harness holds no storefront
    signer. The delta, D9 and the scenario table now say the storefront refuses the
    notice `deals preempt` sends; application integration
    `domains/vms/storefront/tests/integration/test_spot_notice.py`,
    `test_preempt_cli_on_demand_refusal_exits_naming_delivery_end`,
    for both domains' CLIs, shows the command exiting 1 with the rejection naming
    `delivery_end` and nothing sent to payments (passing on `32a12b725` too).
  - Section 5d's open item (5d-note): the delta's scenario "The seller never files" now says neither double
    records an event from the storefront after its billing start, as the row asserts,
    and its GIVEN holds the loops until the remedy is shown, not for the whole row.
  - 46 O1 (unify the lanes' rate-dispute markers): kept per lane, the owner agreeing;
    each lane selects its scenarios by marker over the whole tree, and every family
    in both lanes pairs a marker per lane. Nothing changed.
  - Suites: library integration `kit/arkhai-mediation` 132 and `kit/deal-lifecycle-buyer`
    61; application integration VM storefront `test_spot_notice.py` 6; unit `e2e-tests`
    1542 (1 skipped); all passing. No lane run: the e2e edits are docstrings, README
    rows and marker descriptions. `change-workflow run pre-commit`: after-functional-change
    passed; pre-commit-functional passed (check-packaging, and `test` in 487s); pre-commit's
    only failure is the expected citation of section 7's attachment,
    `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which that
    section creates.
  - Fresh-context check: it found the rows not yet naming the double-derived amounts
    unqualified, the refused-claim scenario implying a repair releases the held claim,
    and D9's rejected alternative still saying the lanes exercise `deals preempt`; and
    nits (the new unowned-work row's wording and the surrender row's bare-metal twin,
    the design's citation form, wrapping, this note citing the owner's options by
    letter, the never-files GIVEN). All fixed. Declined: a shared helper for the CLI
    tests' duplicated setup in `test_spot_notice.py`, optional and in the existing test's
    form; rewording the checked texts of 5.2 and 6.1, which this note supersedes.

## 6b. The bare-metal lane's revision row

Delivers row 2's bare-metal half (D6, D8, D9). Implements `test-compatibility`'s added
"The remaining rate rows are qualified on lane time" and its scenario "The site's report
arrives after the buyer's case". Touches
`e2e-tests/tests/e2e/roles/scenarios/bare_metal/rate_dispute/`. Follows section 5e, whose
vendored trace and stages it uses.

- [x] 6b.1 Add under `e2e_bare_metal_rate_dispute` the site's end of a lease the bare-metal
  storefront has not heard of: event delivery and the storefront's loops held, the site
  terminating the lease, the bare-metal buyer's end filing its case with the
  storefront's concurrence, one event-delivery step delivering the report, then
  `deal-servicing` filing the payee's revision as a new case, its ruling programmed from
  the vendored revision trace, and the release proven apart (D6, D8, D9). Verify it
  locally against the bare-metal lane.
  Done: `bare_metal/rate_dispute/test_site_end_unheard.py`, the twin of the VM row of
  that name (row 2), on the same shared stages unchanged — `RateDispute07`,
  `Revision07`, `Revision08b`, `Revision09b`, `Revision11` to `Revision15`, the
  teardown, `RateDispute12`, `Revision16` — with bare metal's listing stages and the
  rate-dispute conftest's whole host and pool override, so no host, pool or GPU model
  is named; its buyer's end is `market bare-metal end --end-now-regardless`. Its
  stage order joins the both-domain rate-dispute entries of
  `tests/unit/test_recurring_purchase_stages.py` (`CONTESTED_CASE_ORDER`, as its twin),
  and the twin check holds it to the VM row's stages. The marker's description in
  `e2e-tests/pyproject.toml` (six rows, the new row's path and its double-derived
  reversal named unqualified), the lane's Makefile comment and the e2e README's
  bare-metal rate-dispute paragraph name it; the unowned-work row in
  `openspec/changes/README.md` on a stop over the payer's own stop now names this twin
  too. System level, the bare-metal lane locally on a fresh stack
  (`E2E_BARE_METAL_MODULE=e2e_bare_metal_rate_dispute`,
  `E2E_BARE_METAL_PROJECT=coc-converge-bm`, taken down after): passed (213), on the
  first run, every stage of the six modules, the new one 38, none skipped. The lane
  logged what the VM twin logged: 500000 reversed in all, the part keeping nothing,
  the revision's penalty taking the first period; the site's end recorded
  `termination` at the site's instant, then `ruling`. The bare-metal storefront's
  carrying out the payer's end on a stop's hint at once changed nothing the stages
  read: `Revision07` found delivery still active with no end after the termination,
  `Revision09b` the surrender recorded with no filing after the buyer's end, and
  `Revision12` the site's end recorded as `termination` after the event-delivery and
  servicing steps, as in VM.
- [x] 6b.2 Verify the section: `e2e_bare_metal_rate_dispute` passing locally on a fresh
  stack, the e2e unit suite, and `change-workflow run pre-commit
  converge-ongoing-compute-leases`. End-to-end: `e2e_bare_metal_rate_dispute`, which
  validation's pipeline run must show passing.
  System level: 6b.1's run, `e2e_bare_metal_rate_dispute` passed in full on a fresh
  bare-metal stack (213). e2e unit suite (`make -C e2e-tests test-unit`): passed
  (1596, 1 skipped), among them the new module's stage order, state handoff and twin
  check, `test_scenario_holds.py` and `test_scenario_cleanup_order.py` on it, and
  `test_scenario_lane_holds.py` requiring the lane's holds of the marker's modules.
  `change-workflow run pre-commit`, on the final code: after-functional-change passed;
  pre-commit-functional passed (check-packaging, and `test`, every suite, in 503s);
  pre-commit's only failure is the expected citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which that
  section creates. A first run was refused its evidence because the notes changed
  while it ran, its suites passing; the second ran on a still worktree, and only these
  notes changed after it. End-to-end scenarios confirmed as planned:
  `e2e_bare_metal_rate_dispute` runs this section's row. No `change-workflow run
  test-before`: the new module runs only against a lane, and the unit check's change
  only lists it. No owed lines: nothing here needs a push to show.

  Fresh-context check of the section's diff, and what came of it:
  - 6b.2 was checked with no pre-commit result recorded, the run still going: recorded
    above.
  - 6b.1 credited the whole 500000 to the revision, where its stop reversed the second
    period and its penalty took the first, and credited `Revision12` with showing the
    site's end unheard before the steps, which `Revision07` and `Revision09b` show:
    both reworded.
  - No breach of layering, comments, test level, documentation placement or
    packaging found.

  Handoff:
  - The shared revision stages ran unchanged in bare metal; a bare-metal twin of
    `test_earlier_evidence.py` (row 3, spot) would need a `rate_row` in the
    rate-dispute conftest, as `bare_metal/rate_servicing/conftest.py` has, and none is
    planned.
  - Pre-commit refuses its local evidence if the worktree changes while it runs, the
    task notes included: write them after it ends.
  - `TESTING.md`'s rate-dispute rows by lane remain 8.9's.

  Round 3's triage (review 60), documents only, no code:
  - 60 F1: the row does not observe whether the event-delivery step's push or the
    servicing step's lease read brought the site's end (5e.2's notes), so the delta's
    requirement "The remaining rate rows are qualified on lane time", its scenario "The
    site's report arrives after the buyer's case", D8's Row 2 and row 2 of the design's
    scenario table now say the storefront records the site's earlier end "by the pushed
    report or its lease read"; the unowned parked-destination row in
    `openspec/changes/README.md` names both lanes' `test_site_end_unheard.py`, whose
    revision stage should assert this deal's report delivered once reports no longer
    park. The owner chose this over keeping the delivery claim and returning to design.
  - 60 F2: the same requirement, scenario, D8 row and table row name the buyer's
    `market end --end-now-regardless`, and the scenario's THEN states the revision's
    stop returning what the payer's stop charged beyond the site's end and the
    Agreement's premature-stop penalty, the first on the Agreement, taking what the part
    still holds, with no second penalty, as the assigned trace rules and the rows assert.

## 7. The revision's live verification evidence

Records D14's evidence. Implements the live half of `test-compatibility`'s modified "Rate
deals and dispute filings are verified live against a prepared topology". Touches
`docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which the
coordinator writes.

- [x] 7.1 The coordinator deploys the change's branch and a dispute authority meeting
  R1–R4 to a prepared topology, runs section 5f's revision scenario, and writes
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`: a sanitized,
  free-form summary naming no host, project or path, the commit it ran, and the
  revision observation made, failed or unproven, as
  [`system-tests.md`](../../../docs/guidance/engineering/system-tests.md#locally-verifiable-and-external-topology-scenarios)
  asks (D14). This section's session runs no live scenario: it takes the summary in
  good faith, confirms it is present, public-safe and names the observation's outcome,
  and commits it if the coordinator left it uncommitted. Without the summary the
  session stops, the change waiting on it. A failed or unproven observation goes to
  the round's triage.
  Done: the coordinator left the summary uncommitted, and this section commits it as
  written, in the form of `switch-on-hosted-per-period-vm`'s summary. It reports
  `e2e_vm_live_dispute`'s `test_earlier_evidence.py` run on 2026-12-01 against
  `3075b4251` (the round's triage commit) on the dev topology, a fresh ledger and
  mediation namespace, mock provisioning, both authorities from one build named by an
  opaque label, run settings period 72 s, payee notice 120 s, maximum term 720 s and
  poll bound 120 s; every stage passing in under four minutes (the coordinator reports
  33 passed in 214.6 s); the one observation, the payee's revision, **made**. It
  states two limits: the spot option owes no penalty, so "no second penalty" held only
  because none was owed; and only the earlier-evidence form ran live, not row two's, as
  D14 scopes it. Confirmed here: the file is present; it names the observation's
  outcome; it names no host, project, deployment path, private repository or account (a
  target alias and an opaque build label only; the commit is this branch's; the paths
  it names are this repository's); `make check-public-content`, run on it staged, found
  no private content and gitleaks no secret; the names it cites, the module, the
  advertisement `automatic_rulings.delivery_end.revisions`,
  `assert_payee_revision_ruled` (`helpers/producer_assertions.py`) and the trace (in
  `kit/arkhai-mediation`'s vendored vectors), exist. Its account agrees with 5f's
  handoff: the seller's ruled stop reversed nothing, and the revision's stop returned
  the second period. No observation failed or went unproven; its two limits are the
  evidence's scope, which 8.8 records with it.
  For the round's triage, two places the coordinator's text says more than the evidence
  shows. This section commits the summary as written and edits none of it:
  - Its first limit says the at-most-once penalty "is shown by the producer's
    `payee-revision-after-payee-ruling` trace and by the lane twin". The lane twin,
    `vms/rate_dispute/test_earlier_evidence.py`, is also on the spot option and owes no
    penalty. That rule rests on the trace and on the shared assertion's unit cases,
    `tests/unit/test_producer_dispute_assertions.py::test_the_revision_assertion_holds_after_a_payee_ruling`,
    parametrized on a penalty.
  - "One event-delivery step and one servicing step delivered the site's report"
    claims more than `LiveRevision11` observes. The stage asserts that the end was
    recorded after both steps, not which path brought it. That is review 60 F1's
    point, which the design now words "by the pushed report or its lease read".
- [x] 7.2 Verify the section: `make check-doc-citations CHANGE=converge-ongoing-compute-leases`
  and `change-workflow run pre-commit converge-ongoing-compute-leases` passing.
  End-to-end: `e2e_vm_live_dispute`'s revision scenario, run by the coordinator; no
  pipeline lane runs it.
  `make check-doc-citations CHANGE=converge-ongoing-compute-leases`: passed. The
  attachment that sections 5f to 6b's pre-commit runs reported missing is now present.
  `make check-public-content` on the staged summary: passed. `change-workflow run
  pre-commit`, with the section's paths all inert, ran `pre-commit` alone and passed:
  the index, tasks, skills, spec-index and decisions checks, the strict validation,
  and `check-repository`. It was run again after the final note, with the same result.
  No suite runs, since the section changes no code. End-to-end scenarios confirmed as
  planned: `e2e_vm_live_dispute`'s `test_earlier_evidence.py` is the coordinator's live
  evidence, and no pipeline lane runs it. No owed lines, since nothing here needs a
  push to show.

  Fresh-context check of the section's diff, and what came of it:
  - The note said the summary names no path. It names this repository's paths, which
    is allowed, so the note now says "no deployment path".
  - The note credited the lane twin with the at-most-once penalty, and called the
    seller's ruling immediate where the summary says only that it reversed nothing.
    Both are corrected.
  - The two places the coordinator's text overstates are recorded above for the
    triage. The text was left as written because the section takes the summary in good
    faith.
  - No breach of the public-repository rule, the live verification form, placement or
    the precedent's form was found.

  Handoff:
  - Closeout's 8.8 records this evidence and its two limits. 8.9's `TESTING.md` "Live
    verification" names the revision's live scenario and its coordinator-supplied
    evidence.
  - The coordinator reports that the dev stack is torn down.

  Round 4's triage (review 70, validations 67 and 72, owner's notes 73):
  - 70 F1, on the owner's word, narrows the live claim: the live requirement's
    revision bullet and its scenario "A revision is ruled live" in
    `specs/test-compatibility/spec.md`, and D14, now say the run observes no penalty
    under an option stating none, and that the penalty taken at most once across two
    payee rulings rests on the producer's `payee-revision-after-payee-ruling` trace and
    on the shared assertion's unit cases with a penalty; 8.8 records that
    scope. The two overstatements recorded above for the triage were corrected by the
    coordinator in its own summary at the owner's direction (`eec339ff7`), so this
    triage edits neither.
  - 70 F2: the summary's provenance cell names the module from the repository root,
    `e2e-tests/tests/e2e/roles/scenarios/vms/live/test_earlier_evidence.py`; it named
    it from inside `e2e-tests`, which `make check-doc-citations` does not read in an
    attachment's table cell.
  - Outside the plan: the change workflow 0.2's citations check, which `pre-commit`
    runs since `.agents/workflow.toml` accepted 0.2, reads neither a pytest node id
    (`path::test`) nor an elided path (`.../`) as a citation that resolves. Four earlier
    notes (task 5.2 and section 6a's round-2 triage note) are rewritten to name the file in full and the test
    beside it; every target exists, and no claim changes.
  - Checks: no code changed, so no suite ran. `change-workflow run pre-commit`, with
    the fixes all under inert paths, ran `pre-commit` alone: its first run failed only
    on the four citations above; after their rewrite it closed "pre-commit at
    9393608492ac: passed, exit 0", and again after the fresh-context check's
    corrections. The fresh-context check of the diff against `939360849` found the
    spec's sentence crediting the replay to the assertion rather than its unit cases,
    D14's lane-double reason attached to the live run, and this note's section range
    loose; all three are corrected. It found every rewritten citation's target, the
    attachment's path, and no remaining live "no second penalty" claim.

## 8. Closeout

- [ ] 8.1 Comment hygiene: run `make check-comment-hygiene`; any finding, or a comment
  this change added that names a change, task, review or migration, returns the change
  to implementation.
- [ ] 8.2 Import placement: check the imports this change added in `kit/deal-servicing`,
  `kit/arkhai-mediation`, `kit/deal-lifecycle-contracts`, `provisioning/compute` and
  `e2e-tests`; one that should move returns the change to implementation.
- [ ] 8.3 Documentation compliance: re-check D1–D14 against
  [`openspec/README.md`, "Documentation placement"](../../README.md#documentation-placement)
  and the workflow's placement rules, and confirm each permanent document written
  describes the current state with no wording relative to the change.
- [ ] 8.4 Narrative compression: shorten completed-task notes to final behaviour,
  material evidence, deferred work and destinations, moving any rationale into
  `design.md` first.
- [ ] 8.5 Roadmap currency: in `docs/development/ROADMAP.md`, Goal 8, remove this
  change's gap row from the open-gap table and its name from "Done when"'s list as the
  goal's text requires, and state in the goal's current state what landed: the
  revision ruled by the dispute authority, netted, and observed live; the list's
  `filing_unanswered`; the leading physical pass; the site's sends held as lane steps;
  the remaining rate rows as lane-double evidence in the lanes D9 names. Name the
  update in the design promotion record.
- [ ] 8.6 Campaign index currency: update this change's row in
  `openspec/changes/README.md` and the Goal 8 campaign's dependency graph, and run
  `make check-change-index`; name the update in the design promotion record.
- [ ] 8.7 Packaging: run `make check-packaging` and resolve every failure; run
  `make check-architecture-change CHANGE=converge-ongoing-compute-leases`; the change
  touches `.agents/workflow.toml` (the accepted workflow version range, widened to
  `<0.3`), so run `make check-agent-skills` and record its result (79 F1).
- [ ] 8.8 End-to-end pipeline: record the pipeline run the latest passing validation
  gathered, its result, and the scenarios that exercise this change — the markers named
  in sections 1 to 6b — from that validation's record, and the coordinator's live evidence
  (section 7) with its scope: the revision observed live on a spot option owing no
  penalty, and the penalty taken at most once across two payee rulings resting on the
  producer's `payee-revision-after-payee-ruling` trace and the shared assertion's unit
  cases, not on a system-level run (70 F1); a run that could not be made is recorded as
  unrun with its cause.
- [ ] 8.9 Promotion: write the permanent documents and complete the design promotion
  record:
  - `openspec/specs/deal-lifecycle/architecture.md`, "External authorities": what SCM
    relies on the dispute authority for, R1–R4, without naming where they are built;
    the paragraph on case payloads and semantic filings, which still says changed
    requests and linked revisions require repair; "One end instant, transactional
    admission": the leading physical pass and `filing_unanswered`; and the promoted
    diagrams cited (D6, D7, D11, D12);
  - `docs/release-handbook.md`, "Compatibility to retire": the mediation adapter's reading
    of marketplace 0.4.0's per-Agreement delivery-end writer, retiring two marketplace
    releases after the one first carrying `arkhai-kit-arkhai-mediation` 0.4.0;
  - `openspec/specs/physical-provisioning/architecture.md`, "Lease-end report delivery"
    and "Operator events": the pause holding inline delivery, and the
    capacity-reservation watchdog's controls (D8); `docs/development/ARCHITECTURE.md`,
    wherever it says a pause of event delivery holds the timer and not a lease
    command's delivery, the same; and the status checks `event_delivery` and
    `capacity_reservation_watchdog` wherever the provisioning status's checks are
    described;
  - `openspec/specs/test-compatibility/architecture.md`, "The in-lane mediation
    double" and "Lane time and the doubles' controls": rulings programmed from the
    producer's traces, a ruling's delivery end at the instant it states
    (`delivery_end_at`, as a mechanical ruling states its claim's end) or at the
    ruling's time, with the paragraph's "a future-dated ruled delivery end … is not
    reproduced" reworded to say no row programs one, and the lanes' holds of the
    site's sends (D8, D12);
  - `docs/development/TESTING.md`, "The canonical compute deal" and "Live
    verification": the rows by lane, the lane-only setup option, and the revision's
    live scenario with its coordinator-supplied evidence (D9, D10, D14);
  - `docs/operator-handbook.md`: "A deal ending on a pending release" and "Draining
    payment deals before a receipt key change", step 3, with `filing_unanswered`;
    "What each dispute outcome shows", a deal a 0.4.0 storefront left repair required
    on a revision and how to raise it with the dispute authority by hand; "Operator
    events", that pausing event delivery holds inline delivery too (D3, D6, D8, D11);
  - `docs/development/diagrams/`: pairs 00, 02, 03 and 05, redrawn to the design and
    regenerated from their sources, promoted from the change's `diagrams/` (D12);
  - the guidance written in section 4 confirmed as current (D8);
  - `openspec/specs/deal-lifecycle/spec.md`, `openspec/specs/physical-provisioning/spec.md`
    and `openspec/specs/test-compatibility/spec.md` are written by the archive from
    the deltas, and named in the record.
  None of the three capabilities has an `index.md`, so no index entry is owed; run
  `make check-spec-index CHANGE=converge-ongoing-compute-leases`.
- [ ] 8.10 Guidance placement: read the guidance sections section 4 wrote and any
  promotion touched against the layer test — the rule in `system-tests.md` holds in any
  repository, its instance here in `deterministic-tests.md` — and run
  `make check-guidance`.
- [ ] 8.11 Documentation citations: run `make check-doc-citations
  CHANGE=converge-ongoing-compute-leases` and resolve every match, then
  `change-workflow openspec validate converge-ongoing-compute-leases --strict`.
- [ ] 8.12 Archival: `change-workflow openspec archive converge-ongoing-compute-leases -y`,
  merging the `deal-lifecycle`, `physical-provisioning` and `test-compatibility` deltas.
