# Tasks

Each section bumps the version of every package it changes, once per change, as
[`package-versions.md`, "A version changes when its contents change"](../../../../docs/guidance/repository/package-versions.md#a-version-changes-when-its-contents-change)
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
  Done: the leading pass runs through the same per-step isolation (`_step`), logged as
  `physical end`. Library integration, `test_servicing_order.py`: passed (9), three
  cases new and three recounted for the leading pass; test-before at `acede8734` fails
  the ordering and recounted cases and passes the own-read case, which pins the
  unchanged per-deal order.
- [x] 1.2 In `kit/deal-lifecycle-contracts/src/market_deal_lifecycle_contracts/models.py`,
  add `filing_unanswered` to `EndingCode` and its text, "A filing of the deal's own has
  no answer from the dispute authority.", to `ENDING_TEXT` (D11). Confirm
  `kit/deal-lifecycle-client` interprets no code itself and renders reasons through
  `DealSummary.ending_reasons`. Verify with the contracts' unit tests: every
  `EndingCode` has its text, and a `DealSummary` listing `filing_unanswered` validates
  only while `ending`.
  Done; the client names no code. Unit, contracts: passed (60); client: passed (5).
  Versions: contracts 0.4.0 (the incompatible wire step); `deal-servicing` 0.5.0 and
  client 0.2.1; both storefronts 0.31.0, each package on the new lower bounds.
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
  Done: `_outstanding` reads the deal's `FilingProgress` list (`_filings`: every
  journaled `filing` intent, which the journal admits only as the deal's own
  `delivery_end`), which `_list` reads once for the code and the summary. Library
  integration, `test_watch_and_seller.py`: passed (17), the planned cases; test-before
  at `acede8734` fails the four `filing_unanswered` cases.
- [x] 1.4 Prove both through each storefront's typed lifecycle client, at application
  integration: in the VM storefront (`domains/vms/storefront/tests/integration/test_lifecycle_cycle.py`
  and `test_lifecycle_ends.py`) and the bare-metal storefront
  (`domains/bare_metal/storefront/tests/integration/test_servicing_composition.py` and
  `test_lifecycle_ends.py`), a deal ended before its Agreement's start is listed
  `ending` with `filing_unanswered`, and a deal with a recorded end is torn down by a
  cycle whose authorities do not answer before any read times out.
  Done, application integration, through the typed `SellerLifecycleClient`, the deal
  ended by the composed seller half's `record_operator_end`. Differs from the plan: the
  VM cases are in `test_lifecycle_cycle.py` and the bare-metal ones in
  `test_lifecycle_dispatch.py`, where each harness's helpers live; the bare-metal
  harness fixes the Agreement's start at acceptance, so its case lists a filing whose
  answer never came (`["case_unobserved", "filing_unanswered"]`), the before-start case
  being the kit's and the VM storefront's. The existing physical-failure cases count
  three physical ends. The kit's test-before is the evidence the behaviour is new: a
  storefront's base bound resolves the checkout's newer kit wheel.
- [x] 1.5 Verify the section: `make -C kit/deal-servicing test`,
  `make -C kit/deal-lifecycle-contracts test`, `make -C kit/deal-lifecycle-client test`,
  both storefronts' integration suites, and `change-workflow run pre-commit
  converge-ongoing-compute-leases` passing. End-to-end: none of the existing markers
  asserts `filing_unanswered` or the pass order; the rate rows of sections 5 and 6
  exercise both once deployed (`e2e_vm_rate_servicing`, `e2e_vm_rate_dispute`,
  `e2e_bare_metal_rate_servicing`, `e2e_bare_metal_rate_dispute`).
  Done: `kit/deal-servicing` passed (144), contracts (60), client (5), the VM storefront
  (663) and the bare-metal storefront (699); `change-workflow run pre-commit` failed
  only on the citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which section
  7 creates. End-to-end scenarios confirmed as planned.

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
  Done: `MediationAdapter.submit` adopts the latest filed `delivery_end` equal to the
  claim, by either party; otherwise it files the claim alone under a writer reservation
  and idempotency key derived from the claim. The caller's earlier filings of unknown
  outcome are numbered order slots in its operation store, checked first
  (`_earlier_claim_unresolved`). A store marketplace 0.4.0 wrote holds every other claim
  behind its per-Agreement writer until a `delivery_end` is on the record; that path
  retires two marketplace releases after the one first carrying kit 0.4.0, its row added
  to the release handbook's "Compatibility to retire" at closeout (8.9). No schema
  change; no path answers `repair required`. A claim the authority refused outright
  holds the caller's later claims `Pending`, as the delta states: unowned work in
  `openspec/changes/README.md`. Library integration, `make -C kit/arkhai-mediation
  test`: passed (130); test-before at `96433de38` fails the four filing cases and both
  trace replays (`manual-second-mechanical-claim`, `operator-nets-earlier-ruling`).
  Version 0.4.0, both storefronts requiring it; `kit/arkhai-mediation/README.md`
  describes the filing, what SCM relies on the authority for, and `describe()`.
- [x] 2.2 Add `describe()` to `MediationClient`
  (`kit/arkhai-mediation/src/market_arkhai_mediation/client.py`), reading the
  authority's public description route and returning its `Description`, validated
  against the vendored schema (D14). Verify with the kit's tests against the vendored
  vectors' `description`, and a refusal of a body the schema refuses.
  Done: `describe()` reads `GET /`, validates it as the vendored `Description` and
  returns schema data (`schema/SOURCE.md`), refusing a description of another authority
  than the pinned one. Library integration, `tests/integration/test_describe.py`, and
  unit, `tests/unit/test_advertisement.py`: passed; test-before fails. The vendored
  schema admits only the published `automatic_rulings` value, so `describe()` refuses an
  authority advertising R4's value until the schema is re-vendored as
  `kit/arkhai-mediation/schema/SOURCE.md` says.
- [x] 2.3 Prove the revision through each storefront at application integration: in the
  VM storefront (`domains/vms/storefront/tests/integration/test_lifecycle_mediation_trust.py`
  or `test_lifecycle_ends.py`) and the bare-metal storefront
  (`domains/bare_metal/storefront/tests/integration/test_lifecycle_mediation_trust.py`),
  a deal holding the buyer's accepted surrender case whose site report proves an
  earlier seller failure files the payee's `delivery_end` as a new case, is listed with
  that case open, never repair required, and records the delivery end a programmed
  ruling of it applies, classified as a ruling, sending no stop or reverse of its own.
  Done, application integration, in a new `tests/integration/test_lifecycle_revision.py`
  in each storefront (the planned modules hold CA-bundle cases only): the buyer ends and
  files its case; a signed site report of an earlier `force_release` arrives (VM through
  the composed ingress, its harness mounting no lease-report route; bare metal through
  the storefront client's typed `notify_lease_ended`); two cycles file the payee claim
  as a second case, listed `ending` with `case_open` and its filing accepted; a
  programmed ruling's `end_delivery` is recorded classified `ruling` and the case read
  closed, with no payments write after the report. The bare-metal `harness` publishes
  the mediation contract's own authority, so the fake's signed records verify.
- [x] 2.4 Verify the section: `make -C kit/arkhai-mediation test`, both storefronts'
  integration suites, and `change-workflow run pre-commit converge-ongoing-compute-leases`
  passing. End-to-end: none today; `e2e_vm_rate_dispute` and
  `e2e_bare_metal_rate_dispute` exercise it once sections 5 and 6 add row 2 and row 3's
  revision, and `e2e_vm_live_dispute` live, through section 5's scenario.
  Done: `kit/arkhai-mediation` passed (130), `kit/deal-servicing` (144), the VM
  storefront (664) and the bare-metal storefront (700); pre-commit failed only on
  section 7's attachment citation. End-to-end scenarios confirmed as planned.

  Round 1 triage fixes (review 22, at `515c6c9d5`):
  - 22 F1 (the owner's choice D, then (i)): `SellerServicing.dispatch_filings` sends a
    deal's later filing only once every earlier one is accepted or rejected, checked
    filing by filing in the same pass (D6), as the delta's "Filing identities and
    revised requests" requirement states with a scenario. Library integration,
    `kit/deal-servicing/tests/integration/test_filing_order.py`, composed with the real
    adapter and contract fake: failing on `515c6c9d5`.
  - 22 F2: the storefront client gains `notify_lease_ended` (async and sync; client
    0.31.0), which the provisioning service's `LeaseEndReportDestination`, the lease-end
    report tests and the bare-metal example send through. Unit,
    `core/storefront-client/tests/test_lifecycle_auth.py` and
    `provisioning/compute/service/tests/unit/services/test_lease_end_route.py`: failing
    on `515c6c9d5`.
  - Suites: `core/storefront-client` 76, `kit/arkhai-mediation` 131,
    `kit/deal-servicing` 146, provisioning service unit 686 and integration 622,
    bare-metal storefront 700 and VM storefront 1863, all passing; pre-commit failed
    only on section 7's attachment citation.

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
  Done: the hold is in `EventDeliveryWorker.deliver`, the pause read on the event loop
  before any hand-off to a thread, so a delivery asked for after the pause answered is
  held and one already handed off completes; `run_cycle` runs paused or not.
  `lease_lifecycle.py` and `container.py` change only in docstrings; `main.py` passes
  the watchdog to the system routes (3.2). Application integration,
  `provisioning/compute/service/tests/integration/test_paused_site_sends.py`, through
  the typed clients with the storefront peer double: the planned cases, the terminate's
  report sent byte for byte at its original instant after time moved on; test-before at
  `acede8734` fails the four paused cases.
- [x] 3.2 Give the capacity-reservation watchdog a gate its timer holds at while paused,
  and pause, resume and one-cycle routes beside the lease watchdog's, each a route
  contract in `provisioning/compute/contracts` bound by a typed method of
  `provisioning/compute/client`, answering `paused` and `at_gate` as
  `WorkerPauseResponse` does (D8). Verify with application integration through the typed
  client: paused and at its gate, the watchdog records no expiry of a hold past its
  time, and one stepped cycle expires it and records its event (the delta's scenario
  "The capacity-reservation watchdog is held").
  Done: `CapacityReservationWatchdog` gains `pause`, `resume`, `is_paused`, `is_at_gate`
  and `run_cycle`, its timer held as the event delivery worker's is; `POST
  /api/v1/system/capacity-reservation-watchdog/{run-cycle,pause,resume}` each answer
  `WorkerPauseResponse`, their contracts in `PROVISIONING_ROUTE_CONTRACTS` among the
  administrator's operations, bound on the async and sync family clients. Application
  integration, `test_paused_site_sends.py`; unit,
  `test_capacity_reservation_watchdog_gate.py` (the timer) and
  `test_system_controller.py` (503 with no watchdog composed): passed, test-before
  failing. Versions: `arkhai-compute-provisioning-contracts` 0.19.0, client 0.14.0,
  service 0.30.0, `arkhai-compute-provisioning` 0.31.1.
- [x] 3.3 Verify the section: the provisioning service's, contracts' and client's unit and
  integration suites and `change-workflow run pre-commit converge-ongoing-compute-leases`
  passing. End-to-end: every compute-lane marker meets the site's sends; section 4 holds
  them and steps event delivery, after which `e2e_deal`, `e2e_bare_metal_mock_deal`,
  `e2e_bare_metal_payment_deal`, `e2e_vm_recurring_purchase`,
  `e2e_bare_metal_recurring_purchase`, `e2e_vm_rate_servicing` and
  `e2e_bare_metal_rate_servicing` exercise them.
  Done: `provisioning/compute/service` unit (682) and integration (621),
  `provisioning/compute/contracts` (180), `provisioning/compute/client` (88) and
  `provisioning/compute` (624) passed; pre-commit failed only on section 7's attachment
  citation. No end-to-end run here: section 4 puts the named markers on the held path.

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
  Done: `compute_deal.py` gains `event_delivery_held`,
  `capacity_reservation_watchdog_held`, `assert_event_delivery_held` and the step
  `deliver_site_events`; the VM conftest adds `alice_provisioning_client` (moved from
  `test_multi_registry.py`) and `alice_provisioning_held`, holding Alice's convergence,
  lease watchdog, event delivery and capacity-reservation watchdog. Every module either
  lane selects (24 VM, 10 bare metal) takes the holds. Beyond the plan: the provisioning
  service's status reports `event_delivery` and `capacity_reservation_watchdog`
  (`running`, `paused`, the watchdog `disabled` when its setting turns it off), healthy
  either way, which the event-delivery assertion reads; service unit
  `test_system_status.py` and application integration in `test_paused_site_sends.py`:
  passed. e2e unit, `test_scenario_lane_holds.py`, `test_scenario_holds.py`,
  `test_scenario_cleanup_order.py` and `test_hold_helpers.py`: passed; test-before of
  the first at `acede8734` fails in both lanes.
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
  Done: each such stage steps one cycle (`deliver_site_events`) and reads the storefront
  once: Stage12c, Stage12e and `_release` asserting the hold first, and the shared
  `Stage11b` in `compute_deal_stages.py` stepping unasserted, since real-host modules
  reuse it; beyond the plan, the buyer-CLI deal's Stage11b
  (`test_full_deal_buyer_cli.py`) and the forward deal's Stage13c
  (`delivery_timing_deal.py`). `release_reserved_resources` steps one cycle inside the
  hold. Stages reading site reports after a servicing step need none. System level, both
  lanes locally in full against stacks built from this tree: VM lane 516 passed,
  bare-metal lane 251 passed. Unowned work in `openspec/changes/README.md`: a lease-end
  report for a reservation with no deal is answered 404, and the site's report consumer
  parks the destination; deals settle through the storefronts' lease reads.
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
  Done: `system-tests.md` states the rule with an order service notifying a warehouse;
  `test-seams.md`, "Pause the loop, then advance it explicitly", gains its service half
  as a trap, beyond the plan; `deterministic-tests.md` gains the planned row, holds and
  instance, linking `physical-provisioning`'s companion. `make check-guidance`: passed;
  `make check-doc-citations`: only section 7's attachment missing.
- [x] 4.4 Verify the section: the e2e unit suite (`make -C e2e-tests test-unit`) and `change-workflow run pre-commit converge-ongoing-compute-leases`
  passing. End-to-end: every compute-lane marker takes the new holds; the release
  stages run in `e2e_deal`, `e2e_bare_metal_mock_deal`, `e2e_bare_metal_payment_deal`,
  `e2e_vm_recurring_purchase`, `e2e_bare_metal_recurring_purchase`,
  `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`, which validation's
  pipeline run must show passing.
  Done: `make -C e2e-tests test-unit` passed (1340, 1 skipped), the provisioning
  service's unit (685) and integration (622) suites; pre-commit failed only on section
  7's attachment citation. End-to-end scenarios confirmed as planned; both lanes passed
  locally in full, before fixes that change no lane behaviour, and validation's pipeline
  run is the evidence the plan names. Closeout (8.9) owes `ARCHITECTURE.md`'s
  description of the event-delivery pause and the two new status checks.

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
  Committed in progress (`bca2e178b`), verified with section 5a. Done:
  `storefront.bob.lane.toml` declares `setup = true`; the setup amount is the row's:
  `RateTerms.setup_amount` (`recurring_purchase_stages.py`), which `recurring_settlement`
  writes as the clause's `recurring.setup_amount` and `check_recurring_option` holds the
  published option to (absent for every other row), stated on the row's `RateRow`
  (`SETUP_AMOUNT`, USD 0.10, `rate_servicing_stages.py`). The recurring purchase's stages
  read the rate part by `RateTerms.rate_part`, after the setup's once part (`Recurring07`
  printing the setup line and an initial reserve excluding it, `Recurring09` holding the
  setup charge not returned by a stop). System level, the VM lane locally, fresh stack:
  the storefront started with the declaration, `e2e_vm_rate_servicing` passed (217), its
  existing rows' options checked setup-free; `test_domain_stack_configuration.py` passed.
- [x] 5.2 (Its three remaining rows moved to section 5a.) Add the servicing rows to `vms/rate_servicing/` under `e2e_vm_rate_servicing`,
  each on its own deal on lane time with every timer held: the baseline's setup variant;
  the buyer's earlier stop during a spot notice; the on-demand notice refused at
  `market-storefront deals preempt`, naming `delivery_end`; an undelivered rate deal past
  its delivery deadline, filed at the Agreement's start, setup returned with
  `delivered: false`; both orders of an activated deal never available, the setup
  variant among them; a late start and an end inside a period at the maximum term (D9,
  D10; the delta's scenario "A setup charge is returned for a deal never delivered").
  Verify each locally with `make -C e2e-tests test-e2e-vm E2E_MODULE=<marker>`.
  Four rows here, the other three section 5a's; each a module in `vms/rate_servicing/`
  under `e2e_vm_rate_servicing`, its stages in `rate_servicing_stages.py`, its order in
  `tests/unit/test_recurring_purchase_stages.py`, its host and GPU model in
  `host_registry.py`: `test_setup_baseline.py` (`SetupBaseline11`: the once part kept,
  nothing reversed or refunded); `test_notice_buyer_stop.py` (`Preemption07`, then
  `Recurring08` before the notice is due; `NoticeBuyerStop09`: the payer's stop standing
  past the notice's instant); `test_notice_refused.py` (`NoticeRefused07`: the on-demand
  notice refused naming `delivery_end`, no seller payment event beyond the billing start,
  then the buyer's stop); `test_maximum_term_late_start.py` (`LateStart08` moves lane time
  120 s past the Agreement's start before activation; `LateStart09`: the Agreement's end
  inside a period of the late part, returned), one row, since the late start puts the end
  inside a period. System level, the VM lane locally, fresh stack:
  `e2e_vm_rate_servicing` passed (217). Differs from the plan: the refused notice goes
  through the typed seller lifecycle client `market-storefront deals preempt` calls, since
  the command signs with the storefront's configured signer, which the harness does not
  hold; the round's triage (section 6a's note) reworded the delta, D9 and the scenario
  table to "the storefront refuses the notice `deals preempt` sends" and proved the
  command at application integration
  (`domains/vms/storefront/tests/integration/test_spot_notice.py`).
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

  Handoff: the section stopped part-way; on the owner's choice its work was committed in
  progress and planning split the rest into sections 5a to 5f. Its rows run under the
  existing `e2e_vm_rate_servicing` marker, named in its `e2e-tests/pyproject.toml`
  description and `e2e-tests/Makefile` comment.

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
  Done: `vms/rate_servicing/test_undelivered.py` (`kvm-rate-undelivered`, `V100`), its
  stages the non-delivery section of `rate_servicing_stages.py`: `Undelivered05` (lane
  time at the start, the create held: nothing activated, no rate start); `NonDelivery07`
  (a gated ruling: `payee_filed`, the delivery end at the claim's end, the setup reversed
  whole, the rate part stopped at the start returning its period, the penalty);
  `NonDelivery08` (a minute into the second period, past the deadline, one servicing
  step: the end recorded at the deadline, one filing accepted, its case waiting);
  `NonDelivery09` (the ruling resumed, asserted through
  `producer_assertions.assert_non_delivery_ruled`: `ended_at` the start, `delivered:
  false`, the setup reversed, the rate part stopped `returned` and refunded, the penalty
  capped at nothing held); `NonDelivery10` (the recorded end replaced by the ruling's, at
  the start, classified `ruling`; the final stop the authority's; no stop or reverse from
  the storefront); then `Stage08b2`, `Undelivered11` and the teardown, `NonDelivery12`
  (the payer's balance as before the purchase) and `NonDelivery13` (listed `ended`, one
  case). System level, the VM lane locally, fresh stack: passed. Outside the plan: the
  mediation lane double recorded a ruling's delivery end at the ruling's time, where the
  producer's mechanical ruling records the claim's end
  (`payee-filed-undelivered-capped-penalty`); `lane_double_controls.Ruling` gains an
  optional `delivery_end_at` (the ruling's time where unstated), which
  `tools/mediation-lane-double` records, an end after the ruling's included, as its README
  states; 8.9 owes `test-compatibility`'s companion the field. Unit `test_models.py` and
  application integration `test_rulings.py`: passed, `make -C tools/lane-double-controls
  test` (154), `make -C tools/mediation-lane-double test` (112). Versions:
  `lane-double-controls` 0.3.0, `mediation-lane-double` 0.3.0 and `e2e-tests` requiring it
  `>=0.3.0`, the dependents relocked.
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
  Done, each through the existing payments-double rule `drop_response_after_commit`:
  `vms/rate_servicing/test_never_available_unstarted.py` (`kvm-rate-unstarted`, `T4`):
  the answers to the seller's snapshot reads dropped (`Unstarted05`), so the re-drive at
  the start activates the deal and waits at the billing start's authorization
  (`Unstarted06`: no start at the double, the deal not active); `NonDelivery08` removes
  the rule only after the deadline, so the servicing step's read follows it (arranged, not
  observed); `Unstarted09` re-drives with the ruling gated: no start sent, not available.
  `vms/rate_servicing/test_never_available_started.py` (`kvm-rate-unavailable`,
  `RTX A6000`, the setup variant): the answer to the `start` event dropped once taken
  (`Unavailable05`), so billing starts at activation, before the deadline, and the deal is
  never recorded available (`Unavailable06`, `Unavailable09` past the deadline). Both then
  share `NonDelivery07` to `NonDelivery13` and the canonical teardown; in the started row
  the ruling reverses the 250000 earned in the first period. System level, the VM lane
  locally: each passed. Differs from the plan: the lane shows no start sent past the
  deadline, not one refused (end service's library evidence); and the storefront files
  `delivered: false` for the Agreement's start in both orders, as `deal-lifecycle`'s
  "Non-delivery is established at the delivery deadline" requires, so both rows program
  `payee-filed-undelivered-capped-penalty` (the setup returned, everything earned since
  the start reversed); `payee-filed-delivered-keeps-setup` rules a `delivered: true`
  filing, which neither order makes, so no row keeps the setup or returns only the
  earnings since the deadline.
- [x] 5a.3 Verify the section with section 5's committed work: the VM lane's
  `e2e_vm_rate_servicing` passing in full on a fresh stack, the bare-metal lane's
  `e2e_bare_metal_rate_servicing` and `e2e_bare_metal_recurring_purchase` passing (they
  share the stages section 5 edited), the e2e unit suite, the fresh-context check of
  section 5's and this section's diff, and `change-workflow run pre-commit
  converge-ongoing-compute-leases` passing. End-to-end: `e2e_vm_rate_servicing`, which
  validation's pipeline run must show passing.
  System level, locally under `E2E_VMS_PROJECT=coc-converge-vm` and
  `E2E_BARE_METAL_PROJECT=coc-converge-bm`, fresh stacks: `e2e_vm_rate_servicing` with
  `e2e_vm_recurring_purchase`, `e2e_vm_rate_watchdog` and `e2e_vm_rate_dispute`, which
  share the stages edited, passed (437), the ten rate servicing rows among them;
  `e2e_bare_metal_rate_servicing`, `e2e_bare_metal_recurring_purchase` and
  `e2e_bare_metal_rate_watchdog` passed (151); the VM live modules collect and skip as
  blocked (169). e2e unit suite: passed (1382, 1 skipped); then added and passing:
  `test_producer_dispute_assertions.py`'s non-delivery cases,
  `test_lane_doubles_fixtures.py`'s `installed`, `test_live_verification.py`'s setup
  terms. `change-workflow run pre-commit` on the final tree: after-functional-change and
  pre-commit-functional (`test` in 478 s) passed, pre-commit failing only on the expected
  citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`. End-to-end
  scenarios confirmed as planned: `e2e_vm_rate_servicing` runs every row of sections 5
  and 5a. The lanes were not rerun after the second fresh-context check's fixes, which
  changed no stage's behaviour. The checks' fixes that changed a claim or an assertion:
  the bare-metal marker no longer lists the VM-only rows; `NoticeRefused07` holds the
  seller's events at the double to the billing start; the e2e README, the marker and the
  stages' docstrings describe the non-delivery rows and the initial reserve as the code
  does, `Unstarted09`, `Unavailable09` and `NonDelivery08` claiming only what they
  observe. Declined: bumping `e2e-tests`' version, which `make check-version-bumps` does
  not ask.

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
  `vms/rate_dispute/stages.py`, hosts and GPU models (`RTX A5500`, `RTX A4500`,
  `RTX A4000`) in `host_registry.py`, orders in
  `tests/unit/test_recurring_purchase_stages.py`:
  - `test_buyer_end_unreachable.py`: a gated ruling of the buyer's filing as the
    producer's `payee-signed-filing-*` traces rule a payer's concurred claim
    (`Unreachable07`: `payee_signed`, a `stop` at the claim's end); the payments double
    `unavailable` (`Unreachable08`); `market end --end-now-regardless` (`Unreachable09`:
    the stop `unknown`, the storefront's receipt and concurrence kept, the surrender the
    deal's end, the filing `pending` on `protection_incomplete`); the outage removed a
    period on (`Unreachable10`: no stop, one period earned, the second reserved); the
    command again with the stop's answer dropped after commit (`Unreachable11`: the stop
    lands, the buyer holds it `unknown`, the case filed once) and a third time
    (`Unreachable12`: the one payer stop accepted); the ruling resumed (`Unreachable13`:
    the authority's stop answered with the payer's, the period charged past the surrender
    reversed, asserted through `producer_assertions.assert_payer_surrender_ruled`, which
    holds the filing to the seller's concurrence); a servicing step (`Unreachable14`: the
    end stays `buyer_surrender`, the final stop the payer's, no filing, the teardown
    begun). No trace rules a part the payer stopped first, so that stop and its reversal
    are the mediation double's rule over the payments engine, recorded as unowned work in
    `openspec/changes/README.md`. The resend's request identity is not visible in the lane:
    the journaled command resent unchanged is library integration
    `kit/deal-lifecycle-buyer/tests/integration/test_end_recovery.py`, on the surrender's
    path since round 2's triage (44 F2):
    `test_rate_surrender_resends_its_one_journaled_stop_until_payments_answers`; a changed
    or identical retry at payments is `test_payment_adapter.py`'s.
  - `test_lost_filing_answer.py`: the answer to the payee's filing dropped after commit
    (`LostAnswer08`); the administrator's end (`LostAnswer09`: the filing `unknown`, one
    case, listed `ending` with `filing_unanswered`); the rule removed, servicing stepped
    (`LostAnswer10`: the filing accepted naming the one case, listed `case_open`, no
    second filing, the adapter adopting the case on the record); an operator decision in
    the mechanical shape (`LostAnswer11`, `assert_payee_filing_ruled`); `SellerFiling11`.
    Differs from the plan: the adapter resolves the lost answer by reading the record and
    adopting the case for the same claim, sending nothing under any key.
  - `test_held_ruling_resend.py`, as the `mechanical-lost-stop-response` trace: the
    seller's filing row through `SellerFiling09`; the answer to the authority's stop
    dropped and the ruling resumed a period on (`HeldRuling10`: the part stopped, nothing
    reversed, the case `applying`); a servicing step (`HeldRuling11`: listed `case_open`,
    the seller's payment events the billing start alone); the rule removed and the ruling
    resumed (`HeldRuling12`: one authority stop, the reversal and penalty applied, the case
    closed, `assert_payee_filing_ruled`); `SellerFiling11`. The keyed resend is
    application integration `tools/mediation-lane-double/tests/integration/test_rulings.py`,
    `test_a_ruled_stop_stops_a_running_rate_part_as_the_authority_and_resends_the_same_event`.
  Unit, `test_producer_dispute_assertions.py`: `assert_payer_surrender_ruled` on the
  payments engine's output, holding and failing on each contrary: passed.
- [x] 5b.2 Verify the section: `e2e_vm_rate_dispute` passing locally on a fresh stack, the
  e2e unit suite, and `change-workflow run pre-commit converge-ongoing-compute-leases`.
  End-to-end: `e2e_vm_rate_dispute`, which validation's pipeline run must show passing.
  System level, the VM lane locally, fresh stack: `e2e_vm_rate_dispute` passed in full
  (178), after the first fresh-context check's fixes; the second check's fixes changed
  docstrings, log text and a test name and removed from `HeldRuling11` one assertion that
  could pass on no cases, and the lane was not rerun. e2e unit suite: passed (1428, 1
  skipped), the stage-order check holding the new modules and the held ruling's
  reservation before its ruling. `change-workflow run pre-commit` on the final code:
  after-functional-change and pre-commit-functional (`test` in 475 s) passed, pre-commit
  failing only on the expected citation of section 7's attachment. End-to-end scenarios
  confirmed as planned: `e2e_vm_rate_dispute` runs every row of this section. No
  `change-workflow run test-before`: the e2e modules run only against a lane, and the new
  unit tests call an assertion the base does not have.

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
  Done: four modules under `e2e_vm_rate_dispute`, stages in `vms/rate_dispute/stages.py`,
  hosts and GPU models (`A100`, `L40`, `RTX 5090`, `RTX 6000 Ada`) in `host_registry.py`,
  orders in `tests/unit/test_recurring_purchase_stages.py`:
  - `test_spot_seller_filing.py`: the seller-filing stages on the spot option, which
    states no `premature_stop_penalty`; an absent penalty reads as zero, and
    `SellerFiling08` programs no penalty effect under it, as
    `payee-filed-delivered-keeps-setup` (penalty `"0"`) rules. Ruled a period on: the
    stop reverses the second period, the first kept for the seller (`SpotFiling10b`).
  - The cap's ends. `test_seller_filing.py` already binds the cap on the rate part, so the
    binding end runs on the setup-priced option: `test_penalty_above_holdings.py`, a
    minute into the second period, the penalty taking the setup charge and the first
    period (`PenaltyCap10b`: setup 100000 and rate part 500000 reversed, nothing left
    held); `test_setup_alone_held.py`, ruled at once in the first period (`PenaltyCap07`,
    `PenaltyCap10`): the penalty takes the setup charge alone. No published trace rules a
    setup part under a penalty, so what the penalty takes from it is the double's rule
    over the payments engine, recorded as unowned work in `openspec/changes/README.md`.
    `assert_payee_filing_ruled` gains `setup_part`: its reversals the penalty's alone, the
    penalty capped at what both parts held after the stop's reversal.
  - `test_paid_out_case.py`: the buyer's end and teardown; `PaidOut10` moves lane time
    past the stopped part's `releaseAt` (15 days), the part paid out 250000; `PaidOut11`
    files as the buyer (`file_as_buyer`): accepted, part 0 `not_held`, the case closed
    `dismissed`/`nothing_held` with no effect and no money moved, asserted through
    `producer_assertions.assert_paid_out_case_dismissed`; `RateDispute13` (listed
    `ended`). The payments engine refuses to extend a stopped part holding nothing
    (`hold_not_extendable`, reported `not_held`) but extends a running one, so the row
    stops the part first.
  Shared stages take either option: `rate_dispute/conftest.py`'s driver takes
  `RateRow.payee_notice_seconds` and `setup_amount`; the dispute stages and
  `Reservation06` (shared with both lanes' rate servicing rows) read the rate part by
  `RateTerms.rate_part`; `SellerFiling08` records `_ruling_installed`, on which later
  stages gate. Unit, `test_producer_dispute_assertions.py`: the zero-penalty, setup and
  paid-out cases: passed. Differs from the plan: the binding cap runs on the setup-priced
  option, its setup-free form being the existing seller-filing row's; a penalty below
  what is held is the unit suite's (`PENALTIES`).
- [x] 5c.2 Verify the section: `e2e_vm_rate_dispute` passing locally on a fresh stack, the
  e2e unit suite, and `change-workflow run pre-commit converge-ongoing-compute-leases`.
  End-to-end: `e2e_vm_rate_dispute`, which validation's pipeline run must show passing.
  System level, fresh stacks under the change's project names: `e2e_vm_rate_dispute` with
  `e2e_vm_rate_servicing` passed (624), after the fresh-context check's fixes;
  `e2e_bare_metal_rate_servicing`, sharing `Reservation06`, passed (91), before the
  check's one change to it (reading through `_snapshot_of`). e2e unit suite: passed (1464,
  1 skipped), the focused suites again after the check (170). `change-workflow run
  pre-commit` on the final tree: after-functional-change and pre-commit-functional
  (`test` in 471 s) passed, pre-commit failing only on the expected citation of section
  7's attachment. End-to-end scenarios confirmed as planned: `e2e_vm_rate_dispute` runs
  every row of this section. No `test-before`, for 5b.2's reason. The check's fixes that
  changed a claim: "part by part in mandate order" dropped from the penalty rows, whose
  amounts cannot show an order; each trace cited for what it rules; `SpotFiling10b`
  asserting the first period kept.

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
  `helpers/rate_dispute_stages.py` (moved there from `vms/rate_dispute/stages.py` by
  section 6a), their hosts, pools, resources and GPU models (`B100`, `B200`) in
  `host_registry.py`, their orders in `tests/unit/test_recurring_purchase_stages.py`:
  - `test_seller_never_files.py`: from the rate part's start (`Recurring06`'s servicing
    step) no stage steps the storefront until the remedy is shown. The buyer's own
    `market end` stops the part at the payments double (`NeverFiles08`); the held
    storefront still answers its routes and records the payer's end from the stop's
    hint, filing nothing. The buyer's case goes through the harness's adapter
    (`ContestedCase08`); an operator decision rules a delivery end at the claimed end and
    a `reverse` of the period the stop charged (`NeverFiles10`, the new
    `producer_assertions.assert_payer_stopped_case_ruled`, no answer on the record; the
    part keeps the first period). `NeverFiles11`: the payer's balance less what the part
    kept; no payments event from the seller's account but its billing start, no record
    entry by it, one case filed by the payer, no storefront filing, loops still held.
    `NeverFiles12`: one servicing step records the ruling's end at the payer's instant,
    classified `ruling`, and ends the lease at the site; then the teardown and
    `RateDispute13` (listed `ended`).
  - `test_contested_evidence.py`: the buyer runs in the harness's process
    (`purchase_cli` replaced by the in-process buyer, the new `purchase_driver_type`
    fixture by `VmRateWatchdogDriver`, the state adding `RateWatchdogState`'s fields).
    `ContestedEvidence08`: the watchdog's probe fails to the threshold, it exits
    `stopped`, its stop charging the first period, the double's events `start`, `stop`;
    the observation read from the buyer's own evidence store. `ContestedEvidence09`: the
    buyer files at the first failed probe through the harness's adapter, carrying that
    observation. `ContestedEvidence10`: a servicing step contests, one append by the
    seller's account. `ContestedEvidence11`: the record, read as the buyer, held by the
    new `producer_assertions.assert_contested_evidence` — the filed item produced by the
    buyer, equal as JSON to the kept observation, `buyer_observation` of kind
    `watchdog_probe_failures`; the payee's `respondent_contest` produced by the seller,
    `seller_assertion`, naming the case, its `available_at` the rate part's start, no
    later than the claimed end; envelope kinds checked. `ContestedEvidence12`: an
    operator decision rules a delivery end at the first failed probe and a reverse of
    the first period; the part keeps nothing. `ContestedEvidence13`: the ruled end,
    earlier than the payer's, recorded `ruling`, the final stop still the payer's, no
    filing; then the teardown, `RateDispute12` and `RateDispute13`.
  Shared code: `helpers/mediation.py`'s `file_as_buyer` takes `items`, each packaged by
  the new `market_evidence` in the contract's evidence envelope (canonical bytes, hash,
  producer as `scheme:identifier`), sent through the adapter's `delivery_end_request`;
  `file_the_buyers_claim` takes `items`, naming the Agreement's buyer as producer;
  `_payer_paid_what_the_parts_kept` is shared by `RateDispute12` and `NeverFiles11`;
  `rate_dispute/conftest.py`'s cleanup interrupts an in-process command still at its
  gate.
  Unit, `test_mediation_helper.py` and `test_producer_dispute_assertions.py` (both
  assertions holding on the shapes the engine and double write, and failing on each
  wrong answer, effect, class, producer, case, hash, kind or `available_at`): passed.
  System level, the VM lane locally on fresh stacks: both modules passed (69) on the
  final code.
  Differs from the plan, still true of the code:
  - "Never stepped" holds from the rate part's start, and the row steps the storefront
    once after the remedy is shown (`NeverFiles12`); every observation of the remedy is
    made with no loop stepped since the rate part's start.
  - The buyer's stop is the shipped `market end`, whose hint the held storefront
    answers. Round 2's triage (44, 5d-note): the delta's scenario now reads "neither
    double records any event from the storefront after its billing start" and "held
    until the remedy is shown".
  - The contested row's buyer filing is the harness's, carrying the observation the
    buyer's watchdog kept: no buyer command files evidence, and the buyer kit's append
    (`BuyerLifecycle.append` through `build_append`) would name the seller as producer —
    an unowned row in `openspec/changes/README.md`, which also records that
    `market_evidence` copies the envelope's format.
  - Row 12's case carries no evidence.
  Permanent documentation: `test-compatibility`'s companion ("Lane time") and
  `TESTING.md` name the contested-evidence row's in-process buyer beside the watchdog
  cases'.
- [x] 5d.2 Verify the section: `e2e_vm_rate_dispute` passing locally on a fresh stack, the
  e2e unit suite, and `change-workflow run pre-commit converge-ongoing-compute-leases`.
  End-to-end: `e2e_vm_rate_dispute`, which validation's pipeline run must show passing.
  System level, the VM lane locally on a fresh stack: `e2e_vm_rate_dispute` with the six
  `e2e_vm_dispute_*` scenarios, which share the harness's buyer filing, passed (488);
  later changes were docstrings, a stage move and envelope-kind checks, on which both
  rows passed again (5d.1). e2e unit suite: passed (1497, 1 skipped), and in full again
  in the pre-commit. `change-workflow run pre-commit`: passed but for the expected
  citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`. End-to-end
  scenarios confirmed as planned. No test-before: the e2e modules need a lane, and the
  new unit tests call names the base lacks.

  Handoff:
  - With a payer's stop and a ruling's delivery end at the same instant, the storefront
    records the ruling's end, classified `ruling` (`NeverFiles12`); with a buyer's
    surrender at the same instant it keeps the surrender (`Unreachable14`); a ruling's
    end earlier than a payer's replaces it (`ContestedEvidence13`).

## 5e. The VM lane's revision rows

Delivers row 2 and row 3's revision on lane time (D6, D8, D9). Implements
`test-compatibility`'s added "The remaining rate rows are qualified on lane time" and its
scenario "The site's report arrives after the buyer's case". Touches
`kit/arkhai-mediation/src/market_arkhai_mediation/contract_data/`, `kit/arkhai-mediation`'s
contract checks, `e2e-tests/tests/e2e/roles/scenarios/vms/rate_dispute/` and its
`stages.py`. Waits for the dispute authority's publication carrying R4.

The section waited from 2026-11-30, with nothing written, for the publication carrying
R4; the owner ran sections 6 and 6a meanwhile. It resumed on 2026-12-01 on the owner's
word through the coordinator, with the producer's decisions that shape it:
`automatic_rulings` is a structure whose `delivery_end.revisions` advertises mechanical
revisions; `payee-revision-after-payee-ruling` is row 3's trace and 5f's shared
assertion's, `payee-revision-after-payee-signed-ruling` row 2's; only `cause=payee`
claims are revisions; a revision waits behind any earlier case not closed or applied,
with no timer; penalty reversals are not refunds when netting.

- [x] 5e.1 Vendor the dispute authority's mediation publication that carries R4 — its
  `automatic_rulings` value for mechanical revisions and its trace of a payee revision
  ruled against an earlier mechanical ruling — as
  [`kit/arkhai-mediation/schema/SOURCE.md`](../../../../kit/arkhai-mediation/schema/SOURCE.md)
  says, recording its content hashes, and bump `kit/arkhai-mediation` (D6, D14). Verify
  with the kit's suite: the revision trace replays through the adapter, and
  `describe()` returns a description advertising mechanical revisions. While the
  producer has published no such revision, the session stops and reports it: the
  change waits on that capability.
  Done: `mediation.schema.json` (SHA-256 `dc0c5617…503c`) and `mediation.vectors.json`
  (`6e0d5340…8d38`) copied together into
  `kit/arkhai-mediation/src/market_arkhai_mediation/contract_data/`, `publication.json`
  naming both digests. The schema's `automatic_rulings` is `{delivery_end: {endorsement:
  payee, first_claim: mechanical, revisions: {cause: payee, ended_at:
  no_later_than_latest_earlier_claim, ruled_after: earlier_cases_closed_or_applied},
  premature_stop_penalty: once_per_agreement}}`, `revisions` absent for an authority that
  rules none; the single-string value is refused, with no compatibility path. The
  vectors add the two revision traces. Library integration, `make -C
  kit/arkhai-mediation test`: passed (141) — `test_ruling_traces.py` replays both
  revision traces through the client and the adapter, which files each revision as a
  case of its own naming no earlier one; `test_describe.py`: `describe()` advertises
  mechanical revisions and `case_concurrency.rulings` `net_prior_effects`, and returns a
  description without `revisions` as served. Unit, `test_advertisement.py`: the
  single-string form, revisions of cause `payer`, and a `delivery_end` without
  `first_claim` refused. test-before at `3185b9f34`: the new `describe` and
  advertisement cases fail. The kit's README names the advertisement and the sixteen
  traces. Differs from the plan: no version bump, the kit being already 0.4.0 against
  `dev`'s 0.3.2 (section 2.1).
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
  Done: two modules under `e2e_vm_rate_dispute`, their stages a revision section of
  `rate_dispute_stages.py`, their hosts, pools, resources and GPU models (`GB10`, `RTX
  4000 Ada`) in `host_registry.py`, their orders in
  `tests/unit/test_recurring_purchase_stages.py`:
  - `test_earlier_evidence.py`, row 3, on the spot option: with event delivery and the
    storefront's loops held, the site's operator terminates the lease at t1
    (`Revision07`, through `terminate_the_lease_unheard`); a period on, the
    administrator's end at t2 is filed as the payee and ruled (a stop, the period earned
    after t2 reversed, no penalty, closed; `Revision10`, `assert_payee_filing_ruled`); a
    gated rule ruling the next payee filing as `payee-revision-after-payee-ruling` does
    (`Revision11`, the first rule removed); one event-delivery step and one servicing
    step (`Revision12`, through `file_the_revision`): the recorded end the site's, at t1,
    cause `termination`, two cases at the double, the revision `applying`, the last
    filing naming it, one open extension, no payments event from the seller's account but
    its billing start; a second step lists the deal `ending` with `case_open`, no
    `filing_unanswered` (`Revision13`); resumed, the ruling held by the new
    `producer_assertions.assert_payee_revision_ruled` (`Revision14`); one step records
    the ruled end at t1 and begins teardown from the lease the site's end left releasing
    (`Revision15`); then the teardown, `RateDispute12` and `Revision16` (listed `ended`,
    both cases closed). Lane run: 250000 reversed by each ruling, the part keeping the
    first period.
  - `test_site_end_unheard.py`, row 2, on-demand: `Revision07` at t_s; an ungated rule
    ruling the buyer's filing as a payee-signed claim (`Revision08b`); the buyer's
    `market end --end-now-regardless` (`Revision09b`: its stop charging the second
    period, the storefront's receipt `buyer_surrender` with its concurrence, the case
    ruled at once and closed, `assert_payer_surrender_ruled`, the storefront's end
    `buyer_surrender`, no filing of its own); then `Revision11` to `Revision16`, the
    revision taking the Agreement's first penalty as
    `payee-revision-after-payee-signed-ruling` rules. Lane run: 500000 reversed in all,
    the part keeping nothing.
  `assert_payee_revision_ruled` takes one earlier case and reads each case's payment
  events by the case its payload names; it holds the revision's claim (cause `payee`, no
  later than the earlier claim, filed after the earlier case closed, held and lifted by
  its own extension), its ruling (`payee_filed`, a `stop` at the claimed end, a
  `penalty` only where the earlier ruling took none, no stop of its own at payments), the
  stop's reversals (what the part's stop settled, less the earlier case's reversals but
  its penalty's, less what a stop at the claimed end keeps, capped at what the part
  held) and the penalty's cap. It holds only a deal whose only part is the rate part.
  Unit, `test_producer_dispute_assertions.py`: passed (99 in the module).
  Outside the plan, the mediation lane double's stop rule: `stop_reversal_amount`
  subtracts every earlier reversal of the part but a penalty's (told by the double's
  penalty key `…:effect:<n>:part:<i>`, the producer's scheme too), netting by amount;
  before, a revision's stop returned the earlier stop's reversal a second time.
  `test-compatibility`'s delta gains "Lanes run a mediation double that answers from
  programmed rules" as MODIFIED, with a scenario for a later case's stop on a part an
  earlier ruling stopped. Unit `test_stop_reversal.py` (including both vendored revision
  traces' reversals) and application integration `test_rulings.py`
  (`test_a_revisions_stop_on_a_part_an_earlier_case_stopped_reverses_only_the_earnings_between`):
  passed, `make -C tools/mediation-lane-double test` (117); test-before at `3185b9f34`:
  the three new cases fail. The double's README and `test-compatibility`'s companion
  describe the netting. No version bump: the double is already 0.3.0 against `dev`'s
  0.2.1 (5a.1). System level, the VM lane locally: both modules passed (79).
  Differs from the plan, still true of the code:
  - Row 3's earlier seller failure is the site's termination before the seller's own
    end, held unheard: lane time only moves forward, so only the site's report carries
    an instant earlier than a filed end. Row 3 runs on the spot option: the on-demand
    preset's first penalty takes every holding, and the revision would be `not_held`.
  - Row 2's part was stopped by the payer first, which no producer trace covers, so its
    revision's reversal is the double's stop rule, named unqualified in its module
    docstring, README row and marker, and added to the existing unowned row in
    `openspec/changes/README.md`.
  - Each row lists the revision `case_open` from a second servicing step (`Revision13`).
  - Which of the event-delivery push or the servicing step's lease read brought the
    site's end is not observed. Round 3's triage (60 F1): the delta's requirement,
    scenario, D8's Row 2 and the scenario table say "by the pushed report or its lease
    read", and the unowned parked-destination row in `openspec/changes/README.md` names
    both lanes' `test_site_end_unheard.py`.
  - Round 3's triage (60 F2): the delta's scenario "The site's report arrives after the
    buyer's case", D8's Row 2 and the table name `market end --end-now-regardless`, and
    its THEN states the stop's return of what the payer's stop charged beyond the site's
    end and the Agreement's first penalty taking what the part still holds, with no
    second penalty.
- [x] 5e.3 Verify the section: `make -C kit/arkhai-mediation test`, `e2e_vm_rate_dispute`
  passing locally on a fresh stack, the e2e unit suite, and `change-workflow run
  pre-commit converge-ongoing-compute-leases`. End-to-end: `e2e_vm_rate_dispute`, which
  validation's pipeline run must show passing.
  `make -C kit/arkhai-mediation test`: passed (141). `make -C tools/mediation-lane-double
  test`: passed (117). e2e unit suite: passed (1566, 1 skipped), the focused modules
  again after the fresh-context checks, and in full in the pre-commit. System level,
  locally on fresh stacks: `e2e_vm_rate_dispute` in full passed (464), its thirteen rows;
  `e2e_bare_metal_rate_dispute` (`E2E_BARE_METAL_PROJECT=coc-converge-bm`), sharing the
  closing stage this section split and the double, passed (489); after the fresh-context
  checks' assertion changes the two new modules passed again (79), later changes being
  docstrings, notes and a unit test. `change-workflow run pre-commit` on the final code:
  passed but for the expected citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`.
  End-to-end scenarios confirmed as planned.
  Unresolved, left for the owner: `design.md`'s R4 says `automatic_rulings` "takes a new
  value", where the published value is a structure.
  Closeout: D6's R4 now records the published structure beside its original wording;
  the decision is unchanged, the advertisement saying so as R4 asks.

  Handoff:
  - A rule on the mediation double matches every filing on the transaction from its
    filer, so a row filing a second payee claim removes the first rule before
    installing the next (`Revision11`).
  - The storefront records a site's termination it was not asked for with cause
    `termination` until a ruling's end replaces it.
  - `RateDispute13` holds the double to the row's one case, `Revision16` to both.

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
  Done: `e2e-tests/tests/e2e/roles/scenarios/vms/live/test_earlier_evidence.py`, under
  `e2e_vm_live_dispute`, its one observation `REVISION`, on the spot option (its own
  host, pool, resource and GPU model, `RTX 5000 Ada`), holding event delivery beside the
  seller's filing's holds. Its prerequisite `mechanical_revisions`
  (`vms/live/conftest.py`), after `mediation_target` and before every hold, finds the
  authority the buyer's registry recommends for the run's target whole, `params`
  included (`helpers/mediation.recommended_authority`), and reads its advertisement
  through `MediationClient.describe()` (`describe_authority`);
  `revision_requirement_unmet` (`vms/live/stages.py`) names `REVISION_REQUIREMENT` when
  `automatic_rulings.delivery_end` names no `revisions`, or with the schema's refusal
  when the client's `MediationProtocolError` comes from the vendored schema; any other
  failure is raised; a registry recommending no such authority is a blocked skip too.
  Stages in `vms/live/stages.py`: `LiveDispute07`; `LiveRevision07` (the second-period
  end read from the snapshot; fails naming `LIVE.MAXIMUM_TERM_SECONDS` when the term ends
  before that end plus the poll bound, and naming `LIVE.POLL_BOUND_SECONDS` and
  `LIVE.PERIOD_SECONDS` when the harness's clock is past it; then the lease terminated
  unheard); `LiveRevision08` (two periods earned and held, polled within that bound);
  `LiveRevision09` and `LiveRevision10` (the seller's filing and its ruling, through
  `_the_storefront_files_as_payee` and `_the_sellers_filing_ruled`, shared with
  `LiveSellerFiling09`/`10`); `LiveRevision11` (the site's end the storefront recorded
  taken as the claimed end, earlier than the seller's and within the second period);
  `LiveRevision12` (the revision's case polled until closed and held to
  `assert_payee_revision_ruled`). `rate_dispute_stages.terminate_the_lease_unheard` and
  `file_the_revision` serve both this module and the lane twin's `Revision07` and
  `Revision12`. Permanent documentation: `e2e-tests/pyproject.toml`'s marker
  description, `e2e-tests/README.md`'s "Live verification" (the module, its prerequisite,
  the mechanical-revision requirement in the contract's terms, event delivery pausable
  and steppable, the run settings' constraints, cleanup), `TESTING.md`'s "Live
  verification" and `test-compatibility`'s companion; the Makefile already kept the
  marker in no lane. Unit, `make -C e2e-tests test-unit`: `test_live_verification.py`
  (`describe_authority` over a mock transport meeting, missing or schema-refusing the
  requirement, and raising otherwise; the outcome unproven, made or failed from the
  declared stages), `test_mediation_helper.py` (the recommendation found with its
  parameters; the description read once as served), and the module registered in
  `test_recurring_purchase_stages.py` and `test_scenario_cleanup_order.py` (its
  prerequisites, `mechanical_revisions` among them, before its holds). Not exercised by
  any test: the fixture's body against a registry, `LiveRevision07`'s two settings
  checks, and the order of the module's own stages. test-before at `HEAD`: the
  `describe_authority` case fails; `test_live_verification.py` fails at collection.
  System level, the VM lane locally on a fresh stack, `E2E_MODULE="e2e_vm_rate_dispute
  or e2e_vm_live_dispute"` over the two lane revision modules and `vms/live/`: 79 passed
  (the lane twin's `Revision14` holding the shared assertion); 93 skipped, the live
  modules at `payments_config`, the revision module logging its observation unproven
  with that reason. Later fixes touched only the live module's prerequisites and stages,
  none reached in a lane before that skip, and its unit tests.
  Differs from the plan, still true of the code:
  - The site's end is the storefront's record of it, so no clock of the harness's is
    compared with the site's but in the check before the termination.
  - Where the hosted authority rules the seller's filing at once, its stop reverses
    nothing and the revision returns what a stop at the seller's end settled beyond what
    one at the site's end keeps; the assertion holds that as it holds the netted case.
  - Round 4's triage (70 F1): the spec delta and D14 say the run shows no penalty under
    an option stating none, and that the at-most-once penalty across two payee rulings
    rests on the producer's `payee-revision-after-payee-ruling` trace and the shared
    assertion's unit cases.

- [x] 5f.2 Verify the section: the e2e unit suite and `change-workflow run pre-commit
  converge-ongoing-compute-leases`. End-to-end: `e2e_vm_live_dispute`'s revision
  scenario is live evidence the coordinator supplies (section 7); no pipeline lane runs
  it.
  e2e unit suite: passed (1587, 1 skipped); after the fresh-context checks the focused
  modules passed (371), and the whole suite in the pre-commit. `change-workflow run
  pre-commit` on the final code: passed, relocking nothing, but for the expected
  citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`. End-to-end
  scenarios confirmed as planned: the revision module is section 7's live evidence; its
  lane twin, `e2e_vm_rate_dispute`'s `test_earlier_evidence.py`, is what validation's
  pipeline run shows.

  Handoff:
  - For section 7: the coordinator runs `make -C e2e-tests test-module
    MODULE=e2e_vm_live_dispute PYTEST_ARGS=tests/e2e/roles/scenarios/vms/live/test_earlier_evidence.py`
    against a topology meeting `e2e-tests/README.md`'s "Live verification", the
    dispute authority advertising `automatic_rulings.delivery_end.revisions`; the module
    logs the revision's outcome, made, failed or unproven with its reasons. On wall time
    it runs past the part's second period, over half an hour with the default `LIVE`
    settings; a short period needs `LIVE.POLL_BOUND_SECONDS` below it.
  - The bought Agreement's authority pin is checked again in `LiveDispute07`.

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
  shared stages unchanged, each on a whole host its driver seeds, so no host registry
  entry or GPU model is named: `bare_metal/rate_servicing/test_notice_buyer_stop.py` (the
  spot option, `NoticeBuyerStop09`) and `test_notice_refused.py` (the on-demand option,
  `NoticeRefused07`). Their orders join the both-lane entries of
  `tests/unit/test_recurring_purchase_stages.py`; the marker's description in
  `e2e-tests/pyproject.toml` and the e2e README's "Rate servicing rows" name them. System
  level, the bare-metal lane locally on a fresh stack: passed (154), none skipped; the
  storefront refused the on-demand notice with "accepted option has no payee
  entitlement; actual seller non-delivery uses delivery_end". The bare-metal target
  reads `E2E_BARE_METAL_MODULE`, not the plan's `E2E_MODULE`.
  Differs from the plan, as section 5a's VM twin does: the notice goes through the typed
  seller lifecycle client, `SyncSellerLifecycleClient.notice`, the one call
  `bare-metal-storefront deals preempt` makes, since `e2e-tests` does not install
  `arkhai-bare-metal-storefront`; the lane proves the storefront's refusal, and the
  command's own refusal is proven at application integration (section 6a's round 2
  triage note). Outside the plan: `test-compatibility`'s companion, "Ordinary Arkhai
  purchase evidence", names the two rows added here.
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
  System level: 6.1's run (154). e2e unit suite (`make -C e2e-tests test-unit`): passed
  (1508, 1 skipped), the stage-order check and `test_scenario_lane_holds.py` covering
  both new modules. `change-workflow run pre-commit` on the final tree:
  after-functional-change and pre-commit-functional passed; pre-commit's only failure
  was the expected citation of section 7's attachment,
  `docs/attachments/converge-ongoing-compute-leases/live-verification.md`, which that
  section creates. No `change-workflow run test-before`: the new modules run only
  against a lane. No owed lines. `TESTING.md`'s rate rows by lane are left to 8.9.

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
  Done: every body agreed, so the VM rows' stages moved whole from
  `scenarios/vms/rate_dispute/stages.py` to `helpers/rate_dispute_stages.py`, reaching
  the domain only through the row's `RecurringPurchaseDriver` and the shared helpers;
  the doubles' rule ids lost their `vm-` prefix. Every VM rate-dispute module,
  `scenarios/vms/live/stages.py` and `tests/unit/test_live_verification.py` use the new
  path. Five modules under `scenarios/bare_metal/rate_dispute/`, each named as its VM
  twin and declaring the same stages but bare metal's listing stages
  (`BareMetalRateListingPublished`, `BareMetalPublicationClosesListing`):
  `test_seller_filing.py`, `test_buyer_contested_case.py`,
  `test_buyer_end_unreachable.py`, `test_seller_never_files.py` and
  `test_contested_evidence.py` (in-process buyer through `arkhai_bare_metal_buyer.cli`,
  `BareMetalRateWatchdogDriver`). Their `conftest.py` seeds its own machine and pool
  override, and every row buys the on-demand option, so it takes no `rate_row`. The
  marker is in `e2e-tests/pyproject.toml` and the lane's `E2E_BARE_METAL_MODULE`, with a
  comment. `tests/unit/test_recurring_purchase_stages.py` lists the five modules for
  both domains and holds each bare-metal row to its VM twin's stages in run order, the
  domain's listing stages excepted (the twin check). The storefronts differ only on the
  payer's end recorded on a stop's hint, carried out at once by bare metal and at the
  next servicing step in VM; the stages' docstring, the README and the docstrings of
  `Unreachable14` and `NeverFiles12` say so.
  System level, locally on fresh stacks: `e2e_bare_metal_rate_dispute` passed (175),
  none skipped; `e2e_vm_rate_dispute`, whose rows import the moved stages and program
  the renamed rule ids, passed (385). e2e unit: passed (1542, 1 skipped). Later fixes
  changed docstrings, one test method's name, marker and README text and unit tests, no
  stage's behaviour; the lanes were not run again.
  Outside the plan: `test-compatibility`'s companion ("Lane time", "The in-lane
  mediation double") and `TESTING.md` describe the in-process buyer and the rate-deal
  disputes as each compute lane's; the e2e README's "Rate-deal disputes" names the new
  rows. Two unowned rows of `openspec/changes/README.md` are fixed and removed:
  `e2e_vm_rate_dispute`'s description no longer lists a reverse among the seller's
  filing's ruled effects, and `e2e_vm_dispute_lost_filing`'s says the servicing retry
  adopts the case.
- [x] 6a.2 Verify the section: `e2e_bare_metal_rate_dispute` passing locally on a fresh
  stack, the e2e unit suite (`test_scenario_lane_holds.py` among it), and
  `change-workflow run pre-commit converge-ongoing-compute-leases`. End-to-end:
  `e2e_bare_metal_rate_dispute`, which validation's pipeline run must show passing.
  System level: 6a.1's runs, bare metal (175) and VM (385). e2e unit suite: passed
  (1542, 1 skipped) on the final tree. `change-workflow run pre-commit` on the final
  tree: after-functional-change and pre-commit-functional passed; pre-commit's only
  failure was the attachment's citation, then absent. No `change-workflow run
  test-before`: the new modules run only against a lane, and the unit check's new cases
  read files the base does not have. No owed lines.

  Round 2's triage (review 44, the owner's notes 46, and the open items sections 1, 5a,
  5d and 6 left for it, at `32a12b725`):
  - 44 F1: no published trace rules the ruling's stop on a part the payer stopped first
    (`test_buyer_end_unreachable.py`, both lanes) or a penalty on a delivered deal's
    setup charge (`test_penalty_above_holdings.py`, `test_setup_alone_held.py`), so
    their netted amounts are the mediation double's execution over the payments engine.
    The delta's "The remaining rate rows are qualified on lane time", D12, the four
    modules' docstrings, their README rows and the two markers' descriptions name them
    unqualified against the dispute authority; two unowned-work rows in
    `openspec/changes/README.md` own the gaps.
  - 44 F2: library integration,
    `kit/deal-lifecycle-buyer/tests/integration/test_end_recovery.py`,
    `test_rate_surrender_resends_its_one_journaled_stop_until_payments_answers`:
    the surrender with the payment authority unreachable, then its answer lost, then
    accepted, submits one identical journaled stop each run, keeps the receipt and the
    case from the first run, and sends nothing more once accepted.
  - Section 1's open item: the delta's "Filing identities and revised requests are safe
    across callers" states, with the scenario "A changed claim follows an original the
    authority refused", that a later claim behind an original the authority refused
    stays pending, the deal repair required; library integration
    `kit/arkhai-mediation/tests/integration/test_semantic_filing.py`,
    `test_a_changed_claim_behind_an_original_the_authority_refused_stays_pending`. The
    `OperationStore` read that would release the slot is an unowned-work row in
    `openspec/changes/README.md`.
  - Sections 5a and 6's open item: the delta, D9 and the scenario table say the
    storefront refuses the notice `deals preempt` sends; application integration
    `domains/vms/storefront/tests/integration/test_spot_notice.py`,
    `test_preempt_cli_on_demand_refusal_exits_naming_delivery_end`,
    for both domains' CLIs, shows the command exiting 1 with the rejection naming
    `delivery_end` and nothing sent to payments.
  - Section 5d's open item: the delta's scenario "The seller never files" says neither
    double records an event from the storefront after its billing start, and its GIVEN
    holds the loops until the remedy is shown.
  - 46 O1: the rate-dispute markers stay one per lane; nothing changed.
  - Suites: library integration `kit/arkhai-mediation` 132 and `kit/deal-lifecycle-buyer`
    61; application integration VM storefront `test_spot_notice.py` 6; unit `e2e-tests`
    1542 (1 skipped); all passing, the three new tests on `32a12b725` too. No lane run:
    the e2e edits are docstrings, README rows and marker descriptions. `change-workflow
    run pre-commit`: passed but for the attachment's citation.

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
  that name (row 2), on the same shared stages unchanged, with bare metal's listing
  stages and the conftest's whole host; its buyer's end is `market bare-metal end
  --end-now-regardless`. Its order joins the both-domain rate-dispute entries of
  `tests/unit/test_recurring_purchase_stages.py` (`CONTESTED_CASE_ORDER`), and the twin
  check holds it to the VM row. The marker's description in `e2e-tests/pyproject.toml`
  (six rows, the double-derived reversal named unqualified), the lane's Makefile
  comment, the e2e README and the unowned-work row in `openspec/changes/README.md` on a
  stop over the payer's own stop name it. System level, locally on a fresh stack:
  passed (213), the new module 38 stages, none skipped. As in VM: 500000 reversed in
  all, the revision's stop reversing the second period and its penalty taking the
  first, the part keeping nothing; the site's end recorded `termination` at the site's
  instant, then `ruling`.
- [x] 6b.2 Verify the section: `e2e_bare_metal_rate_dispute` passing locally on a fresh
  stack, the e2e unit suite, and `change-workflow run pre-commit
  converge-ongoing-compute-leases`. End-to-end: `e2e_bare_metal_rate_dispute`, which
  validation's pipeline run must show passing.
  System level: 6b.1's run (213). e2e unit suite: passed (1596, 1 skipped), the new
  module's stage order, state handoff and twin check among them, and
  `test_scenario_lane_holds.py` requiring the lane's holds of it. `change-workflow run
  pre-commit` on the final code: after-functional-change and pre-commit-functional
  passed; pre-commit's only failure was the attachment's citation, then absent. No
  `change-workflow run test-before`: the new module runs only against a lane. No owed
  lines. `TESTING.md`'s rate-dispute rows by lane remain 8.9's.

  Round 3's triage (review 60), documents only, no code:
  - 60 F1: the row does not observe whether the event-delivery step's push or the
    servicing step's lease read brought the site's end, so the delta's "The remaining
    rate rows are qualified on lane time", its scenario "The site's report arrives after
    the buyer's case", D8's Row 2 and row 2 of the design's scenario table say the
    storefront records the site's earlier end "by the pushed report or its lease read";
    the unowned parked-destination row in `openspec/changes/README.md` names both lanes'
    `test_site_end_unheard.py`, whose revision stage should assert this deal's report
    delivered once reports no longer park.
  - 60 F2: the same requirement, scenario, D8 row and table row name the buyer's
    `market end --end-now-regardless`, and the scenario's THEN states the revision's
    stop returning what the payer's stop charged beyond the site's end and the
    Agreement's first premature-stop penalty taking what the part still holds, with no
    second penalty, as the assigned trace rules and the rows assert.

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
  [`system-tests.md`](../../../../docs/guidance/engineering/system-tests.md#locally-verifiable-and-external-topology-scenarios)
  asks (D14). This section's session runs no live scenario: it takes the summary in
  good faith, confirms it is present, public-safe and names the observation's outcome,
  and commits it if the coordinator left it uncommitted. Without the summary the
  session stops, the change waiting on it. A failed or unproven observation goes to
  the round's triage.
  Done: the coordinator's summary is committed as written, in the form of
  `switch-on-hosted-per-period-vm`'s summary. It reports `e2e_vm_live_dispute`'s
  `test_earlier_evidence.py` run on 2026-12-01 against `3075b4251` (round 3's triage
  commit) on the dev topology, a fresh ledger and mediation namespace, mock
  provisioning, both authorities from one build named by an opaque label, run settings
  period 72 s, payee notice 120 s, maximum term 720 s and poll bound 120 s; every stage
  passing (33 passed in 214.6 s); the one observation, the payee's revision, **made**.
  Its two limits are the evidence's scope, which 8.8 records: the spot option owes no
  penalty, so "no second penalty" held only because none was owed, and the penalty
  taken at most once across two payee rulings rests on the producer's
  `payee-revision-after-payee-ruling` trace and the shared assertion's unit cases with
  a penalty (`tests/unit/test_producer_dispute_assertions.py`,
  `test_the_revision_assertion_holds_after_a_payee_ruling`); and only the
  earlier-evidence form ran live, not row two's, as D14 scopes it. Confirmed: the file
  is present and names the outcome; it names no host, project, deployment path,
  private repository or account (a target alias and an opaque build label only; the
  commit is this branch's; the paths it names are this repository's); `make
  check-public-content` on it staged found no private content and gitleaks no secret;
  the module, the advertisement
  `automatic_rulings.delivery_end.revisions`, `assert_payee_revision_ruled`
  (`helpers/producer_assertions.py`) and the trace (in `kit/arkhai-mediation`'s vendored
  vectors) exist. Its account agrees with 5f's handoff: the seller's ruled stop
  reversed nothing, and the revision's stop returned the second period. Two claims of
  the coordinator's first text said more than the evidence shows, and the coordinator
  corrected both at round 4's triage (`eec339ff7`): that the lane twin also shows the
  at-most-once penalty (the twin is on the spot option and owes none), and that one
  event-delivery step delivered the site's report (`LiveRevision11` asserts only that
  the end was recorded after both steps, review 60 F1's point).
- [x] 7.2 Verify the section: `make check-doc-citations CHANGE=converge-ongoing-compute-leases`
  and `change-workflow run pre-commit converge-ongoing-compute-leases` passing.
  End-to-end: `e2e_vm_live_dispute`'s revision scenario, run by the coordinator; no
  pipeline lane runs it.
  `make check-doc-citations CHANGE=converge-ongoing-compute-leases`: passed, the
  attachment that sections 5f to 6b's pre-commit runs reported missing now present.
  `make check-public-content` on the staged summary: passed. `change-workflow run
  pre-commit`, the section's paths all inert, ran `pre-commit` alone and passed. No
  suite runs: the section changes no code. End-to-end scenarios confirmed as planned:
  `e2e_vm_live_dispute`'s `test_earlier_evidence.py` is the coordinator's live evidence,
  and no pipeline lane runs it. No owed lines. 8.9's `TESTING.md` "Live verification"
  names the revision's live scenario and its coordinator-supplied evidence.

  Round 4's triage (review 70, validations 67 and 72, owner's notes 73):
  - 70 F1, on the owner's word, narrows the live claim: the live requirement's revision
    bullet and its scenario "A revision is ruled live" in
    `specs/test-compatibility/spec.md`, and D14, say the run observes no penalty under an
    option stating none, and that the penalty taken at most once across two payee
    rulings rests on the producer's `payee-revision-after-payee-ruling` trace and on the
    shared assertion's unit cases with a penalty; 8.8 records that scope. The
    coordinator corrected its summary's two overstatements (`eec339ff7`).
  - 70 F2: the summary's provenance cell names the module from the repository root,
    `e2e-tests/tests/e2e/roles/scenarios/vms/live/test_earlier_evidence.py`, which `make
    check-doc-citations` reads in an attachment's table cell.
  - Outside the plan: the change workflow 0.2's citations check reads neither a pytest
    node id (`path::test`) nor an elided path (`.../`) as a citation that resolves, so
    four earlier notes (task 5.2 and section 6a's round 2 triage note) name the file in
    full and the test beside it.
  - Checks: no code changed, so no suite ran. `change-workflow run pre-commit`, the
    fixes all under inert paths, ran `pre-commit` alone: "pre-commit at 9393608492ac:
    passed, exit 0".

## 8. Closeout

- [x] 8.1 Comment hygiene: run `make check-comment-hygiene`; any finding, or a comment
  this change added that names a change, task, review or migration, returns the change
  to implementation.
  Done: `change-workflow check change-names` and `check task-references`: OK;
  `make check-comment-hygiene`: OK, no change or task reference outside `openspec/` and
  no change name in code. The comments the change added (`git diff a1b0c9003..HEAD`)
  were read for history or a named review or migration: none; those reading "until" or
  "instead" describe a test's state, and the `[dNN]` log tags are stage ids.
- [x] 8.2 Import placement: check the imports this change added in `kit/deal-servicing`,
  `kit/arkhai-mediation`, `kit/deal-lifecycle-contracts`, `provisioning/compute` and
  `e2e-tests`; one that should move returns the change to implementation.
  Done: the change's Python diff adds no import inside a function or block
  (no indented `import` or `from … import` line among its added lines), so none has a
  reason owed or should move.
- [x] 8.3 Documentation compliance: re-check D1–D14 against
  [`openspec/README.md`, "Documentation placement"](../../README.md#documentation-placement)
  and the workflow's placement rules, and confirm each permanent document written
  describes the current state with no wording relative to the change.
  Done: D1–D14 placed as the table and the workflow's rules ask: R1–R4 in
  the capability's companion; D8's rule in engineering guidance (`system-tests.md`,
  `test-seams.md`, a neutral order-and-warehouse example) and its instance here in
  `deterministic-tests.md`; operator procedures in the operator handbook; the 0.4.0
  compatibility row in the release handbook; tests' description in `TESTING.md`; the
  goal's state in the roadmap; D1, D2, D4, D5 and D13 none. The documents implementation
  wrote and those 8.9 wrote describe the current state with no wording relative to the
  change. The live summary's path names the change, so only the roadmap links it;
  `TESTING.md` and the `deal-lifecycle` companion point to the roadmap's Goal 8, after
  `change-workflow check change-names` refused their first, direct links.
- [x] 8.4 Narrative compression: shorten completed-task notes to final behaviour,
  material evidence, deferred work and destinations, moving any rationale into
  `design.md` first.
  Done: sections 1–7 shortened from 2369 to 1314 lines, keeping every planned
  task text, intro, `End-to-end:` line (15), final behaviour, evidence with level and
  result, deviations, deferred and unowned work and destinations; the implementation
  reasoning and producer facts moved first to `design.md`, "Implementation notes", by
  section. The note on R4's wording 5e.3 left for the owner is settled as a fact, not a
  decision: D6 now records the advertisement's published structure.
- [x] 8.5 Roadmap currency: in `docs/development/ROADMAP.md`, Goal 8, remove this
  change's gap row from the open-gap table and its name from "Done when"'s list as the
  goal's text requires, and state in the goal's current state what landed: the
  revision ruled by the dispute authority, netted, and observed live; the list's
  `filing_unanswered`; the leading physical pass; the site's sends held as lane steps;
  the remaining rate rows as lane-double evidence in the lanes D9 names. Name the
  update in the design promotion record.
  Done: Goal 8's gap row and this change's name in "Done when" removed; the
  current state now states the leading physical pass, `filing_unanswered`, the revision
  filed at once and ruled by an authority meeting R1–R4 (and by an operator otherwise),
  the remaining rows by lane as lane-double evidence with the double's unqualified
  amounts, the lanes' holds of the site's sends, both lanes' rate dispute rows, and the
  revision observed live with its scope. Named in the design promotion record.
- [x] 8.6 Campaign index currency: update this change's row in
  `openspec/changes/README.md` and the Goal 8 campaign's dependency graph, and run
  `make check-change-index`; name the update in the design promotion record.
  Done: the row is `in closeout`, its notes rewritten for closeout and pointed
  at the archive at 8.12; the campaign's dependency graph is unchanged, the change's
  placement in it unchanged until archive cleanup; no other row touched.
  `make check-change-index`: OK. Named in the design promotion record.
- [x] 8.7 Packaging: run `make check-packaging` and resolve every failure; run
  `make check-architecture-change CHANGE=converge-ongoing-compute-leases`; the change
  touches `.agents/workflow.toml` (the accepted workflow version range, widened to
  `<0.3`), so run `make check-agent-skills` and record its result (79 F1).
  Done: `make check-packaging`: passed (layers, scope, dependencies, kinds,
  release declaration, no wall-clock read). `make check-architecture-change
  CHANGE=converge-ongoing-compute-leases`: OK, the change owns no architecture row.
  `make check-agent-skills`: OK, every committed skill loaded from its one source.
- [x] 8.8 End-to-end pipeline: record the pipeline run the latest passing validation
  gathered, its result, and the scenarios that exercise this change — the markers named
  in sections 1 to 6b — from that validation's record, and the coordinator's live evidence
  (section 7) with its scope: the revision observed live on a spot option owing no
  penalty, and the penalty taken at most once across two payee rulings resting on the
  producer's `payee-revision-after-payee-ruling` trace and the shared assertion's unit
  cases, not on a system-level run (70 F1); a run that could not be made is recorded as
  unrun with its cause.
  Done: validation 84 at `9d5c7f21a`, the merge of `origin/dev` and this
  closeout's base, passed: pipeline run 46859628771 (`e2e.yml`) succeeded, 1233 passed
  and none failed, the VM lane 1129 passed; the local suites and the Helm deploy with
  its scenarios passed. Closeout changes no code, so the run describes the code this
  commit carries; no waiver. Scenarios exercising the change, from its coverage:
  `e2e_vm_rate_servicing`, `e2e_vm_rate_watchdog` and `e2e_vm_rate_dispute` (e2e-vm),
  `e2e_bare_metal_rate_servicing` and `e2e_bare_metal_rate_dispute` (e2e-bare-metal),
  all passed. `e2e_vm_live_dispute`'s revision module runs in no lane: its live evidence
  is the coordinator's summary (section 7), run on 2026-12-01 against `3075b4251`, the
  observation made, scoped as the revision on a spot option owing no penalty; the
  penalty taken at most once across two payee rulings rests on the producer's
  `payee-revision-after-payee-ruling` trace and the shared assertion's unit cases, not
  on a system-level run (70 F1). No section owes an observation by validation.
- [x] 8.9 Promotion: write the permanent documents and complete the design promotion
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
  Done: written, each claim checked against the branch's code:
  - `deal-lifecycle` companion: "External authorities" (R1–R4, with R4's published
    `automatic_rulings.delivery_end.revisions`, and the live observation and its
    scope); "Buyer surrender and cases" (the adapter's filing at once, adoption, order
    slots, the dispatcher's journal order and the 0.4.0 store); "Package and
    counterpart boundaries" and "One end instant" (the leading pass, five codes,
    `filing_unanswered`); "Current limits" (only the revision after a payee ruling, on
    an option owing no penalty, observed live); the four diagrams cited with a legend.
  - Release handbook, "Compatibility to retire": the adapter's reading of 0.4.0's
    per-Agreement writer, retiring in the second release after the one first carrying
    `arkhai-kit-arkhai-mediation` 0.4.0.
  - `physical-provisioning` companion, "Operator events" and "Lease-end report
    delivery", and its configuration's `delivery_interval_seconds`: the pause holds
    inline delivery; the capacity-reservation watchdog's controls; the two status
    checks. `ARCHITECTURE.md`, "Operator lifecycle controls", the same in a sentence.
    No document lists the provisioning status's checks, so they are named where each
    worker's pause is described.
  - `test-compatibility` companion: rulings from the producer's traces,
    `delivery_end_at`, no row programming a later end, the double's unqualified
    amounts, the lanes' holds of the site's sends.
  - `TESTING.md`: the rows by lane, the lane-only setup option, both lanes' dispute
    modules, and the revision's live scenario with its coordinator-supplied evidence.
  - Operator handbook: "Pausing and stepping the delivery worker", "A deal ending on a
    pending release", drain step 3, and "What each dispute outcome shows"
    (`filing_unanswered`, a changed claim, one a 0.4.0 storefront refused).
  - Diagrams: pairs 00, 02, 03 and 05 redrawn to the design and the code as
    `docs/development/diagrams/rate-deal-{baseline,site-end-unheard,interrupted-effects,delivery-deadline}`,
    each SVG generated from its source by a renderer that reproduces all nine of the
    change's committed pairs byte for byte; the change's `diagrams/README.md` records
    them. Pairs 01, 04, 07 and 08 are not promoted, the plan naming only the four.
  - Section 4's guidance confirmed current (8.10).
  - The three `spec.md` files are the archive's (8.12), named in the record.
  `make check-spec-index CHANGE=converge-ongoing-compute-leases`: OK (no capability
  here has an `index.md`).
- [x] 8.10 Guidance placement: read the guidance sections section 4 wrote and any
  promotion touched against the layer test — the rule in `system-tests.md` holds in any
  repository, its instance here in `deterministic-tests.md` — and run
  `make check-guidance`.
  Done: section 4 wrote a rule in `system-tests.md` and a trap in
  `test-seams.md`, each holding in any repository with a neutral example, and their
  instance in `deterministic-tests.md`'s holds table and lane paragraphs: each in its
  layer, nothing misplaced. Promotion wrote no guidance. `make check-guidance` and
  `change-workflow check guidance`: OK.
- [x] 8.11 Documentation citations: run `make check-doc-citations
  CHANGE=converge-ongoing-compute-leases` and resolve every match, then
  `change-workflow openspec validate converge-ongoing-compute-leases --strict`.
  Done: `make check-doc-citations CHANGE=converge-ongoing-compute-leases`
  and `change-workflow check citations`: OK, every citation resolving; the strict
  validation runs in `change-workflow run pre-commit`, which passed (exit 0): the
  index, tasks, skills, spec-index, decisions, change-names, task-references, guidance
  and citations checks, `openspec validate converge-ongoing-compute-leases --strict`
  ("valid") and `make check-repository`. Its first run refused two promoted lines
  naming the change through the live summary's path (8.3).
- [x] 8.12 Archival: `change-workflow openspec archive converge-ongoing-compute-leases -y`,
  merging the `deal-lifecycle`, `physical-provisioning` and `test-compatibility` deltas.
  Done: the deltas were compared with the permanent specs first — none of their
  requirements or scenarios was there — so the archive merged them:
  `change-workflow openspec archive converge-ongoing-compute-leases -y` modified four
  requirements in `deal-lifecycle`, added one to `physical-provisioning`, and in
  `test-compatibility` added one, modified four and renamed "A dispute on a running
  rate deal is qualified in the VM lane" to "… in both compute lanes". Each merged
  requirement is in its spec once, equal to its delta, and nothing else in the three
  specs changed. The change is at
  `openspec/changes/archive/2026-12-02-converge-ongoing-compute-leases/`, which the
  index row links.
  Closeout review 86's triage corrected two permanent documents (documentation only,
  no code):
  - 86 F1: `physical-provisioning`'s "A storefront hears from its site only through
    steps a pause holds" promised delivery; it now requires a command or watchdog cycle
    to run the storefront consumers' delivery cycles before returning, a failure there
    logged, never failing the command and retried on the worker's timer, and one
    `run-cycle` to run a paused event's delivery attempt, as the companion's "When
    deliveries leave" and `EventDeliveryWorker.deliver` have it. The scenarios asserting
    arrival take a reachable, accepting storefront as given. The archived delta keeps
    the text the archive merged.
  - 86 F2: D12 promotes every pair that draws the product, so pairs 01, 04, 07 and 08
    were promoted too, each checked against the code and the companion; 08's steps 4, 6
    and 8 were relabelled in its source and rendering to the delivery deadline rule. On
    the owner's word that a diagram sits beside the documents citing it, all eight
    rate-deal pairs, the four 8.9 promoted included, moved from `docs/development/diagrams/`
    to `openspec/specs/deal-lifecycle/diagrams/`, whose companion alone cites them; the
    companion cites the four new pairs and its legend moved to its first figure
    (`diagrams/README.md` records each pair's name).
