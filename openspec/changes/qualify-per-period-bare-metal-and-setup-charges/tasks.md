# Tasks

Each section bumps the version of every package it changes, once per change, as
[`package-versions.md`, "A version changes when its contents change"](../../../docs/guidance/repository/package-versions.md#a-version-changes-when-its-contents-change)
asks; `make check-version-bumps`, which `change-workflow run pre-commit` runs, holds it.
A chart's version changes when a file its package stores changes, and the umbrella's
dependency entry names its subchart's version
([`package-versions.md`](../../../docs/guidance/repository/package-versions.md)).

Sections 1 to 8 are the per-period and setup-charge work. Sections 8a to 8j take up the
dispute authority's rule systems, 8a to 8f in the product and 8g to 8j in the doubles, the
lanes and the live modules; they start from a tree holding `dev`'s merge. Sections 9 and 10
follow the coordinator's live run, which runs the modules of sections 3 to 7 and 8i at the
minimum commits section 8j records (D2, D16).

## 1. The bare-metal chart's payments example

Delivers `helm/charts/bare-metal-storefront/examples/payments-values.yaml`, beside the
Alkahest `production-values.yaml`. Implements D13 and D11's setup-priced example;
requirement "The bare-metal storefront chart ships a payments example offering on-demand
and spot" (`deployment-state`, added) and its three scenarios. Touches the example,
`helm/charts/bare-metal-storefront/tests/test_render.py`,
`helm/charts/bare-metal-storefront/Chart.yaml`, `helm/Chart.yaml` and
`scripts/tests/test_committed_time_sources.py`.

- [x] 1.1 Write the example: the VM example's configuration block
  (`helm/charts/storefront/examples/production-values.yaml`) in the bare-metal chart's
  values shape — `arkhai.payments.v1` alone in live mode with its `service_identity`,
  `rate_servicing.arkhai_payments` with `[charged, returned]` and `setup: true`, a
  finite `default_max_duration_seconds`, and an on-demand and a spot clause in
  `[pricing].settlements`, each with a `setup_amount`, `delivery_deadline_seconds` and a
  dispute window covering that deadline plus the authority's fourteen-day minimum
  filing window, the spot clause with `payee_notice_seconds` — every value a public
  placeholder, no secret (the payments key and the `[[DisputeCredential]]` named as the
  runtime Secret's entries in its header comment), and no `[Time]` (D13;
  [`repository-content.md`](../../../docs/guidance/engineering/repository-content.md)).
  Bump the bare-metal storefront chart's version and the umbrella's version and its
  dependency entry for it, since examples ship with the chart. Verify (unit):
  `scripts/tests/test_committed_time_sources.py` lists the example among the chart
  examples and passes (`make test-release-tooling
  TESTS=scripts/tests/test_committed_time_sources.py`).
  Done: `helm/charts/bare-metal-storefront/examples/payments-values.yaml`, D13's
  values (USD 4.00 an hour, a USD 50.00 setup charge, a one-hour delivery deadline, a
  fifteen-day dispute window), with `tests.paymentsAccount` so the payments check pod
  renders. Chart 0.5.0 → 0.5.1, umbrella 0.7.0 → 0.7.1 and its dependency entry, patch
  steps as the VM example's addition took. Unit: `test_committed_time_sources.py`, 5
  passed, the example listed among the chart examples.
- [x] 1.2 Render it and run the bare-metal storefront's own loader and startup check over
  the rendered configuration under `BARE_METAL_STOREFRONT_PYTHON`, as the test does for
  the Alkahest example (scenario "The payments example is rendered"). Verify (unit, the
  chart render tests): the render succeeds and the startup check reports no problem.
  Done: `test_the_payments_example_offers_on_demand_and_spot_with_a_setup_charge`
  (the rendered document, no `[Time]`, no secret, no Alkahest) and
  `test_the_payments_example_passes_the_storefront_startup_check` (loader, startup
  refusal, both clauses compiled, the site bound), chart render tests — static
  configuration tests (`docs/guidance/repository/static-configuration-tests.md`) — run
  with `BARE_METAL_STOREFRONT_PYTHON` set to the bare-metal storefront's environment,
  passed.
- [x] 1.3 The publication check: from the rendered example's loaded configuration,
  derive its recurring clauses through the bare-metal storefront's publication path
  against a representative dispute authority advertising a fourteen-day minimum filing
  window, under the example's own listing horizon, as the VM chart's publication probe
  does (`helm/charts/storefront/tests/test_render.py`), and assert
  an on-demand and a spot option published, each with the clause's setup amount,
  delivery deadline, a dispute window covering it plus the minimum filing window, and
  `charged` and `returned`, no clause refused (scenario "The payments example publishes
  both recurring options with a setup charge"). Verify (unit, the chart render tests).
  Done: `test_the_payments_example_publishes_both_recurring_options_with_a_setup_charge`
  publishes through `ClausePublication` wired as `BareMetalStorefrontSettlementComposition`
  wires it (its registry, the resolved declaration, the payments kit's helpers, the
  configured default penalty), not through the composition's async
  `publication_payload`, which needs a listing candidate and readiness resources, so
  the probe holds that wiring by copying the composition's construction, as the VM
  chart's probe does; chart render test with the interpreter set, passed: two options,
  each with its clause's `setup_amount`, deadline and window. The scenario "The Alkahest
  example is unchanged" rests on the Alkahest example's existing render, loader and
  startup tests, which pass unchanged; the payments example is a separate file, so no
  test of its own could show it altering the Alkahest one. Outside the plan:
  `docs/guidance/repository/chart-render-tests.md`'s paragraph on the bare-metal render
  test now names the payments example's checks.
- [x] 1.4 Verify the section: `make -C helm test-render` with
  `BARE_METAL_STOREFRONT_PYTHON` set (`make init-bare-metal-storefront`), the Alkahest
  example's existing render checks passing unchanged (scenario "The Alkahest example is
  unchanged"), and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end: none; no
  pipeline lane or Helm scenario deploys a chart example, and none is owed: the render
  test's startup and publication checks are the example's evidence.
  Done: `make -C helm test-render`, exit 0, every bare-metal and VM render test `ok`
  with both storefront interpreters set, the Alkahest example's tests unchanged and
  passing; `change-workflow run pre-commit`, passed (every suite, the packaging check,
  the change's strict validation and the repository's checks). End-to-end: none, as
  planned.
  Handoff: the fresh-context check's findings were taken — the duplicating Alkahest test
  dropped, `chart-render-tests.md` updated, the notes' test level corrected to the chart
  render tests. `chart-render-tests.md` is repository guidance, so closeout's guidance
  placement (11.10) reads that edit too.
  Triage of round 1 (23 O1, the owner's choice (b)): 1.1's reason for the bump, "since
  examples ship with the chart", was the packaging as it stood, not a requirement.
  Sellers read a chart's examples from the repository, and no deployment reads them
  from a package, so `helm/.helmignore` leaves `charts/*/examples/` out of every
  package beside the render tests, and `package-versions.md`'s list of the files the
  ignore file keeps out names them; an example's edit takes no chart version. Leaving
  the examples out changes the packaged files of both storefront charts and of the
  umbrella, so the bumps stand, 0.5.1 for the bare-metal storefront chart and 0.7.1 for
  the umbrella, and the VM storefront chart, whose `production-values.yaml` its
  package held at 0.5.1 in `marketplace-v0.5.0`, takes 0.5.2, with the umbrella's
  dependency entry. `scripts/tests/test_release_bom.py`'s
  `test_the_chart_package_stores_the_chart_and_none_of_its_tooling_or_tests` (unit)
  holds no `charts/*/examples/` file in the package: 36 passed (`make
  test-release-tooling TESTS=scripts/tests/test_release_bom.py`), and it fails at the
  round's head (`change-workflow run test-before … --at b8364920f`, 1 failed, 35
  passed). `make check-version-bumps CHANGE_BASE=dev`: every version moved one step. The `deployment-state` delta's ADDED
  requirement says the example is in the chart directory's `examples/`, which the
  repository publishes and the package leaves out, and a MODIFIED copy of the VM
  chart's requirement, "The VM storefront chart ships a production example offering
  on-demand and spot", says the same of the VM example.

## 2. The bare-metal setup baseline lane row

Delivers D10's lane twin for the bare-metal on-demand live twin: a whole-host deal on a
setup-priced option, ended by the buyer's own stop, the setup charge kept for the seller
and the started period charged, the buyer shown the setup charge it approves. Implements
D10. Touches `domains/bare_metal/storefront/storefront.dev.toml`,
`e2e-tests/tests/e2e/roles/scenarios/bare_metal/rate_servicing/` (a new
`test_setup_baseline.py`, its conftest and the purchase driver it uses),
`e2e-tests/tests/e2e/roles/scenarios/bare_metal/purchase_driver.py`,
`e2e-tests/pyproject.toml` and `e2e-tests/README.md`, "Rate servicing rows".

- [x] 2.1 Declare `setup = true` in the bare-metal lane's
  `[Settlement.rate_servicing.arkhai_payments]`
  (`domains/bare_metal/storefront/storefront.dev.toml`), its comment saying it is a lane
  fixture, as the VM lane's declaration states it
  (`domains/vms/storefront/storefront.bob.lane.toml`). The setup-free rows publish
  nothing more for it (D10). Verify: the bare-metal storefront's configuration tests that
  read the lane file pass, and every existing `e2e_bare_metal_*` row's module still
  collects (`pytest --collect-only -m "e2e_bare_metal_rate_servicing or
  e2e_bare_metal_recurring_purchase or e2e_bare_metal_rate_dispute or
  e2e_bare_metal_rate_watchdog"`).
  Done: `setup = true` with its comment rewritten to say what the lane fixture admits;
  the VM lane's comment loses the same stale claim that no shipped configuration
  declares rate servicing (outside the plan: both chart examples declare it). The tests
  reading the lane file — `scripts/tests/test_settlement_deployment_surfaces.py`,
  `test_bare_metal_compose.py`, `test_lane_compose.py` and
  `test_committed_time_sources.py` (unit, 57 passed) and the bare-metal chart render
  test `test_the_development_configuration_passes_the_schema` (passed) — pass; the four
  markers collect 558 tests.
- [x] 2.2 Add `bare_metal/rate_servicing/test_setup_baseline.py` under
  `e2e_bare_metal_rate_servicing`: the recurring purchase's stages through the accepted
  money with setup-priced `RateTerms`, as VM's `vms/rate_servicing/test_setup_baseline.py`
  declares them, over a pool override whose one settlement prices a `setup_amount`
  (the purchase driver gains that settlement beside its setup-free one); the buyer's
  displayed money naming the setup charge, the two-part mandate approved, the buyer's
  own `market bare-metal end` a minute into the first period, the rate part's payer
  stop `charged` (`assert_payer_stop` on the rate part) and the setup part kept for
  the seller, as the VM row asserts it; teardown; the seller's list showing the deal
  ended. `test_bare_metal_recurring_purchase.py` stays setup-free (D10). Update
  `e2e_bare_metal_rate_servicing`'s description in `e2e-tests/pyproject.toml` and the
  README's "Rate servicing rows". Bump `e2e-tests`. Verify: the module collects, and
  off a Compose lane it is a blocked skip naming lane time; `make
  test-e2e-unit` passes.
  Done: the module declares the VM twin's stages with bare metal's 03 and 09a2, over
  `RateRow(setup_amount=SETUP_AMOUNT)`; the rate servicing conftest's `RateRow` gains
  `setup_amount` and its driver `RateTerms(PERIOD_SECONDS, setup_amount=...)`, and
  `BareMetalRecurringPurchaseDriver` passes its `rate_terms` to `recurring_settlement`
  and `check_recurring_option`, as the VM driver does. The marker description, the
  README's "Rate servicing rows" and `docs/development/TESTING.md`'s servicing rows (the
  last outside the plan, found stale by the fresh-context check) name the row in both
  lanes. `e2e-tests` 0.3.3 → 0.3.4. Evidence: the module collects 31 tests; with no
  lane profile its first stage errors naming the missing
  `BARE_METAL_LANE.registry_url`, as every bare-metal rate row does — the blocked skip
  on lane time needs a profile naming the lane, which this checkout has not running;
  `make test-e2e-unit` (unit), 1640 passed, 1 skipped.
- [x] 2.3 Verify the section: `make test-e2e-unit` (unit) and
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges`
  passing. End-to-end: `e2e_bare_metal_rate_servicing`, its new setup baseline among
  its rows, and `e2e_bare_metal_recurring_purchase`, `e2e_bare_metal_rate_dispute` and
  `e2e_bare_metal_rate_watchdog` under the lane's new declaration, which validation's
  pipeline run must show passing.
  End-to-end scenarios confirmed: `e2e_bare_metal_rate_servicing` (its
  `test_setup_baseline.py` the section's own row), `e2e_bare_metal_recurring_purchase`,
  `e2e_bare_metal_rate_dispute` and `e2e_bare_metal_rate_watchdog`, which the
  pipeline's bare-metal lane runs; and, for the VM lane's comment-only edit, nothing.
  Done: `make test-e2e-unit` (unit), 1640 passed, 1 skipped; `change-workflow run
  pre-commit` passed, every suite of `validate-local` among it.
  Handoff: a bare-metal rate row needs a lane profile naming `BARE_METAL_LANE` to reach
  its blocked skip; without one its first stage errors on the missing registry URL, as
  `test_preemption.py` already does, which only the pipeline's lane run settles.

## 3. The live stages shared across the compute domains

Delivers D14: the live stages in `e2e-tests/tests/e2e/roles/helpers/`, identifying a
deal's parts by its terms, and the live requirements stated per domain. Implements D14
and `test-compatibility`'s modified "Rate deals and dispute filings are verified live
against a prepared topology", its scenario "The live stages serve both domains". Touches
`e2e-tests/tests/e2e/roles/scenarios/vms/live/` (its `stages.py` moved out, its
modules and conftest), `live_stages.py` in `e2e-tests/tests/e2e/roles/helpers/`,
`e2e-tests/tests/unit/test_live_verification.py` and `e2e-tests/README.md`, "Live
verification".

- [x] 3.1 Move `scenarios/vms/live/stages.py` to `helpers/live_stages.py`, leaving in
  `scenarios/vms/live/` only what is VM's — its conftest's purchase driver and listing
  wiring — and point every VM live module at the moved stages (D14). Make the stages
  part-aware as the lanes' shared stages are (`helpers/rate_servicing_stages.py`,
  `RateTerms.rate_part`): the rate part at the deal's `RateTerms.rate_part`, after a
  setup `once` part where the option prices one; a snapshot holding exactly
  `rate_part + 1` parts, the rate part carrying `rate` and a setup part grossing the
  option's `setup_amount`; a missing, extra or wrong-kind part failing the stage's
  assertion (13 F2, D14). Verify (unit): `tests/unit/test_live_verification.py` holds the
  part identification over the payments kit's engine outputs for a one-part and a
  two-part snapshot and its failure on a missing, an extra and a wrong-kind part; every
  VM live module still collects and, with no external target, is a blocked skip naming
  what is missing.
  Done: `helpers/live_stages.py` holds the stages and the prerequisite fixtures
  (`payments_config`, `mediation_target`, `mechanical_revisions`, `buyer_evidence`,
  `mock_provisioning`, `live_settings`, `live_provenance`, `funded_buyer`,
  `funded_rate_payer`); `vms/live/conftest.py` keeps `VmLiveRateState`, `purchase_cli`,
  `deal_state`, `deal_driver` and `purchase_cleanup` and re-exports the prerequisites
  (`# noqa: F401`, as `roles/conftest.py` does). Every stage reads the rate part at
  `deal_driver.rate_terms.rate_part` through `live_rate_part`, which asserts
  `parts_differ` is None; `_the_snapshot` checks its one read, and `_poll_snapshot`'s
  condition (`until_or_other_parts`) ends the poll at once on any read whose parts
  differ, so the check fails it rather than the poll running to its bound;
  `LivePreemption07` and `LiveRevision08` gained
  the `deal_driver` they need for it, and the seller's filing passes `setup_part`. The
  structural unit tests followed the move: `test_recurring_purchase_stages.py` reads
  the stages from `HELPERS / "live_stages.py"`, and `test_scenario_cleanup_order.py`'s
  `finalisers` reads the helpers' fixture definitions too, since a conftest re-exports
  them (outside the plan: without it every live module failed the hold-order check,
  each re-exported fixture taken to have a finaliser). `rate_dispute_stages.py`'s
  docstring names the moved module. Evidence: `tests/unit/test_live_verification.py`
  (unit) gains six tests over the payments kit's engine (`tests/unit/payments_engine.py`,
  `approve_on_demand`): a setup-free deal's one part and a setup-priced deal's rate part
  after its setup part identified; a missing part, an extra part, a setup part where the
  rate part belongs, a rate part where the setup part belongs (its kind alone differing)
  and a setup part grossing another charge each failing; and the poll's condition holding
  at once of a read whose parts differ, and of the deal's own only once the stage's
  condition holds; 53 passed. The stages' polls themselves, which read the live target,
  are not unit-tested. The two markers collect 202 tests. Differs from the plan: with no
  external target all 202 skip naming the missing setting, `PROVISIONING.API_URL not
  configured`, a plain skip from the VM lane's autouse host registration
  (`scenarios/vms/conftest.py`'s `_require_setting`), which runs before the live
  prerequisites as it did before the move — so no moved prerequisite runs with no target,
  and their `blocked:` skips are shown only where a topology reaches them; `pytest
  --fixtures-per-test` resolves them to `helpers/live_stages.py`.
- [x] 3.2 State the live topology requirements in `e2e-tests/README.md`, "Live
  verification", per compute domain — "a storefront serving the VM domain", "a
  storefront serving the bare-metal domain", each on mock provisioning — never per
  storefront program, and name the shared stages' new home (D14).
  Done: "Live verification" names `tests/e2e/roles/helpers/live_stages.py` and the part
  identification, states the requirements per compute domain a module buys in, and
  renames both "Provisioning: mock" bullets "A storefront serving the VM domain, on mock
  provisioning". The bare-metal domain's bullet is section 7's, written with its
  modules (7.4), since no bare-metal live module exists before it.
- [x] 3.3 Check whether the live cleanup's release of a module's reserved resources,
  which `scenarios/vms/live/conftest.py`'s `purchase_cleanup` leaves to the lane's
  cleanup, sends a lease-end report for a reservation the storefront does not hold and
  so parks the storefront's lease-end destination (design, Open Questions). Record what
  the check found in the task. Where it does, add resuming the storefront's lease-end
  destination to the README's "What the caller owes between runs", or release through
  a route the storefront answers, whichever the check shows the cleanup can reach;
  where it does not, record that and close the open question in `design.md`.
  Done: it does not. The release is the storefront's `admin_release_reservations`,
  whose site-route releases send lease-end reports, and both storefronts acknowledge a
  report for a reservation outside any of their deals with `200 {"status": "no_deal"}`
  (`lease_reports.py`'s `lease_ended`, and the bare-metal storefront's in `api.py`,
  since `faa0c1b3d`), never the 404 that parks the destination; a reservation a module's
  deal committed is recorded as the deal's report. The README gains nothing, and the
  design's open question is closed. The two rows of `openspec/changes/README.md` that
  describe the 404 (converge's, and `report-provisioning-failures-to-operators`'s) are
  older than that answer. Both are unowned rows whose evidence is the lanes' runs (a
  destination parked in both lanes' local runs), and one names a follow-up — the revision
  stage asserting the deal's report delivered — that the answer does not settle; whether
  a lane still parks the destination is a lane run's observation, which this session did
  not make, so the rows are left as they stand for the round's triage to settle.
  Triage of round 1 (32 O1, the owner agreeing): `report-provisioning-failures-to-operators`'s
  row, describing the 404 that parks the whole destination, is removed from
  `openspec/changes/README.md`, since both storefronts answer `no_deal` since
  `faa0c1b3d`; converge's row keeps only its follow-up, the revision stages of
  `test_site_end_unheard.py` asserting the deal's own lease-end report delivered, and
  names this triage as its origin. `change-workflow check index` passed.
- [x] 3.4 Verify the section: `make test-e2e-unit` (unit), every module under
  `e2e_vm_live_rate_servicing` and `e2e_vm_live_dispute` collecting and skipping blocked
  with no external target, and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end:
  `e2e_vm_live_rate_servicing` and `e2e_vm_live_dispute`, run only by the coordinator;
  no pipeline lane runs them, and every lane marker is untouched.
  End-to-end scenarios confirmed: `e2e_vm_live_rate_servicing` and `e2e_vm_live_dispute`,
  the coordinator's; no lane marker changed.
  Done: `make test-e2e-unit` (unit), 1648 passed, 1 skipped; both markers collect 202
  tests and skip with no external target as 3.1 records; `change-workflow run
  pre-commit` passed, every suite of `validate-local` among it.
  Handoff: a new live module must be added to `tests/unit/test_scenario_cleanup_order.py`'s
  `LIVE_GATES` (which `test_every_live_module_is_held_to_the_gate_check` holds to the
  directory's modules) and `tests/unit/test_recurring_purchase_stages.py`'s live module
  orders, or the unit suite fails.

## 4. The VM live payment twins

Delivers D5's two live twins that file nothing: the buyer's stop during a spot notice,
and the term end inside a period after a late start. Implements D5 and the modified live
requirement's two bullets for them. Touches `e2e-tests/tests/e2e/roles/scenarios/vms/live/`
(`test_notice_buyer_stop.py`, `test_maximum_term_late_start.py`),
`live_stages.py` in `e2e-tests/tests/e2e/roles/helpers/`, `e2e-tests/pyproject.toml` and
`e2e-tests/README.md`, "Live verification".

- [x] 4.1 Add `vms/live/test_notice_buyer_stop.py` under `e2e_vm_live_rate_servicing`,
  the twin of `vms/rate_servicing/test_notice_buyer_stop.py` in the live verification
  form: on a spot deal, the seller's notice through the typed seller lifecycle client,
  the buyer's own `market end` before the notice is due, then the snapshot polled past
  the notice's instant and held to `assert_payer_stop`, with no payee stop (D5). Verify:
  it collects, and with no external target it is a blocked skip naming what is missing.
  Done: the live preemption's stages through `LivePreemption07`, then two new stages in
  `helpers/live_stages.py`: `LiveNoticeBuyerStop08` sends the buyer's stop a minute into
  the term, as the buyer's stop module does, polls until the part carries the payer's
  stop and asserts it took effect before the notice's recorded instant, failing naming
  `LIVE.PAYEE_NOTICE_SECONDS` otherwise; `LiveNoticeBuyerStop09` waits past that instant,
  polls the snapshot until the authority observed it past it (`observedAt`), and holds
  it to `assert_payer_stop`, the stop's instant unchanged, so no seller's stop replaced
  it. The pending stop's absence is not asserted: no shared assertion compares it and
  the vendored contract allows a `pendingStop` beside a final `stop`.
  The module's supply is its own host, pool and resource, and its GPU model the lane
  twin's: only `RTX PRO 6000 Blackwell` of the filter spec's models is undeclared, too
  few for this change's seven new VM live modules, so `host_registry.py` states the rule
  that a live module declares its lane twin's model, the two never registering it on one
  stack since a live module registers its supply only in its stages, after the
  prerequisites a lane's own payments double fails. Evidence: it collects 29 tests;
  with no external target every test skips naming `PROVISIONING.API_URL not
  configured`, the VM lane's plain skip before the prerequisites, as 3.1 records for
  every live module.
- [x] 4.2 Add `vms/live/test_maximum_term_late_start.py` under
  `e2e_vm_live_rate_servicing`, the twin of `vms/rate_servicing/test_maximum_term_late_start.py`:
  the mock create gate held past the Agreement's start inside the delivery deadline,
  released, and the authority's own `terms` stop at the Agreement's end, inside a
  period, polled and held to the term end's assertion with `returned` (D5). It fails
  naming the run's settings where the period, the deadline and the term leave no late
  start inside a period. Verify: as 4.1.
  Done, differing from the plan: the activation is held by the fulfillment's convergence,
  which every live module holds, as the lane twin holds it, not by the create gate:
  `LiveLateStart08`, after `Recurring04`, waits past the Agreement's start and
  `Stage09a`'s convergence then lets the activation through. The lateness is
  `late_start_offset`'s: the least, no earlier than now, after which a part starting up
  to `LATE_START_LATENCY_SECONDS` (30) later still ends the term inside one of its
  periods and starts inside the Agreement's delivery deadline (read from the Agreement
  through `rate_servicing_stages.delivery_allowance`, made public for it); none fails
  naming `LIVE.PERIOD_SECONDS`, `LIVE.MAXIMUM_TERM_SECONDS` and how far past the start
  the earlier stages left it. `LiveTermEnd07` then holds the term end to
  `assert_term_end` and records it (`_term_ended`), and `LiveLateStart09` asserts the
  part started after the late instant, within the latency of it and inside the deadline,
  and the end inside one of its periods. Evidence:
  `tests/unit/test_live_verification.py` (unit) holds `late_start_offset` — the least
  lateness past one leaving the end too near a boundary, the earliest instant kept where
  it already suffices, and none for a deadline too short or a period no longer than the
  latency; the module collects 29 tests and skips with no external target as 4.1's does.
- [x] 4.3 Update `e2e_vm_live_rate_servicing`'s description in `e2e-tests/pyproject.toml`
  and the README's table and requirements for the two modules, the run's balance
  covering each. Bump `e2e-tests` if no earlier section of the change has.
  Done: the marker's description names both; the README's table gains both rows and its
  requirements the buyer's balance covering each, the two settings failures and the
  late start's ending left to the authority, and the topology runs no lane module.
  `e2e-tests` was bumped in section 2. The
  unit suite's live lists gain both modules (`LIVE_GATES`, the live orders).
  `docs/development/TESTING.md`'s "Live verification" still names VM's four rate
  servicing twins: 11.9 rewrites it with every new module at promotion.
- [x] 4.4 Verify the section: `make test-e2e-unit` (unit), the two modules
  collecting and skipping blocked with no external target, and `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end:
  `e2e_vm_live_rate_servicing`'s two new modules, run only by the coordinator; no
  pipeline lane runs them.
  End-to-end scenarios confirmed: `e2e_vm_live_rate_servicing`'s
  `test_notice_buyer_stop.py` and `test_maximum_term_late_start.py`, the coordinator's.
  Done: `make test-e2e-unit` (unit), 1666 passed, 1 skipped; the two modules collect 29
  tests each and skip with no external target as 4.1 records; `change-workflow run
  pre-commit` passed, every suite of `validate-local` among it, once a comment its
  history-wording check read as history ("no longer than the latency") was reworded.
  Handoff: the shared stages' own logic (polls, waits) is exercised only on a live
  topology; what the unit suite holds of it is the pure helpers (`parts_differ`,
  `until_or_other_parts`, `late_start_offset`) and the stage-order and hand-off checks.

## 5. The VM live setup twins

Delivers D5's two twins on the setup-priced option: a never-delivered deal's setup
charge returned, and the premature-stop penalty taking the setup charge alone held.
Implements D5, D9 and D11's evidence; the modified live requirement's two bullets and
its scenario "A never-delivered deal's setup charge is returned live". Touches
`e2e-tests/tests/e2e/roles/scenarios/vms/live/` (`test_undelivered.py`,
`test_setup_alone_held.py`, the conftest's setup-priced option),
`live_stages.py` in `e2e-tests/tests/e2e/roles/helpers/`, `e2e-tests/pyproject.toml` and
`e2e-tests/README.md`, "Live verification".

- [x] 5.1 Give the VM live conftest a setup-priced on-demand option for the two modules,
  bought from the topology's VM storefront, and state in the README's requirements that
  the storefront declares `setup = true` and publishes a setup-priced on-demand option
  beside its setup-free ones, and that the buyer's balance covers its setup charge
  (D5). Verify: a module asking for it collects.
  Done: a shared `live_rate_terms` fixture in `helpers/live_stages.py` gives the option's
  terms at the run's period with the setup charge the module's `RateRow` prices
  (`SETUP_AMOUNT`, 100 000 USD/6 base units, as the lane twins'); the VM conftest's
  `deal_driver` takes it, so the driver's terms carry the setup charge into the row's
  pool settlement and the option check, and `funded_buyer` requires a term's price
  plus the setup charge; no test builds these fixtures, since with no external target
  each module skips at the VM lane's autouse host registration (3.1) before any live
  prerequisite runs, so only a coordinator's run
  exercises the setup-priced purchase. The
  README's requirements state `setup = true`, the setup-priced option beside the
  setup-free ones, the buyer's balance covering the setup charge, and, for the setup
  charge alone, a premature-stop penalty above the setup charge, which
  `LiveSetupAlone08` reads on the Agreement and skips blocked naming otherwise. Both
  setup modules collect (5.2, 5.3); collection resolves no fixture.
- [x] 5.2 Add `vms/live/test_undelivered.py` under `e2e_vm_live_dispute`, the twin of
  `vms/rate_servicing/test_undelivered.py`: on the setup-priced option, the mock create
  job held at its gate past the delivery deadline, the storefront's own `delivery_end`
  filing as the payee with `delivered: false` for the Agreement's start, the
  authority's ruling polled until the case is closed and held, with the payment
  snapshot, to `assert_non_delivery_ruled` — the setup charge returned whole and the
  payer returned everything it paid (D5, D11). Verify: it collects, and with no
  external target it is a blocked skip naming what is missing.
  Done: the purchase through its mandate, the create gate never released, then
  `LiveUndelivered05` (the run's authority pinned, `_require_the_runs_authority`, shared
  with `LiveDispute07`; the Agreement's start waited for, one delivery re-drive, the
  fulfillment dispatching, the lease unactivated and the deal undelivered through
  `rate_servicing_stages.lease_unavailable`, made public for it, and no rate start),
  `Stage09c2`, `LiveUndelivered08` (the deadline the storefront counts —
  `live_delivery_deadline`, the allowance after the later of the start and the
  receipt's `approvedAt`, since on wall time the buyer approves after it accepts —
  waited out by `DEADLINE_MARGIN_SECONDS` for the storefront's clock, one servicing
  step, the end recorded at that deadline and one accepted filing, its case read from
  the storefront's filing; a missing credential a blocked skip; `_deal_ending` set
  only after the wait, so a failed wait leaves the cleanup's buyer stop) and `LiveUndelivered09` (the
  record polled until closed and held with the snapshot to `assert_non_delivery_ruled`).
  That the payer has back everything it paid is what that assertion holds of the
  snapshot — the setup charge reversed whole and the rate part's reservation returned,
  the penalty taking nothing — not a balance read, since the run's buyer is shared.
  Evidence: it collects 20 tests and skips with no external target as 3.1 records —
  a plain skip naming `PROVISIONING.API_URL`, not the blocked skip the plan names, as
  3.1 notes;
  `tests/unit/test_live_verification.py` (unit) holds `live_delivery_deadline` counting
  from the approval when it is later and from the start otherwise.
- [x] 5.3 Add `vms/live/test_setup_alone_held.py` under `e2e_vm_live_dispute`, the twin
  of `vms/rate_dispute/test_setup_alone_held.py`: on the setup-priced option, the
  storefront's administrator end a minute into the first period, before the rate part
  has earned a period, the storefront's filing as the payee, and the authority's ruling
  held to `assert_payee_filing_ruled`, the penalty taking the setup charge alone (D5,
  D9). Verify: as 5.2.
  Done: the seller's filing's stages with `LiveSetupAlone08` in place of
  `LiveDispute07` — the run's authority pinned, the penalty above the setup charge, a
  minute into the first period reached by waiting, the setup part holding the charge
  whole and the rate part nothing earned or held, that read failing naming
  `LIVE.PERIOD_SECONDS` when reached past the first period — and `LiveSetupAlone10` in
  place of `LiveSellerFiling10`, holding the ruling to `assert_payee_filing_ruled` with
  the setup part, then failing naming `LIVE.PERIOD_SECONDS` and
  `LIVE.POLL_BOUND_SECONDS` when the authority's stop fell past the first period, and
  then, as the lane twin's `PenaltyCap10`, the setup charge reversed whole and the rate
  part holding, releasing and reversing nothing; the README's run settings state that
  condition. The penalty check stays after the purchase, reading the Agreement: a check
  before it would need a stage of its own in the purchase order every live module
  shares, and the README says the skip comes after the buy. `LiveSellerFiling09`
  requires `_ready_to_file`, which `LiveDispute07` and `LiveSetupAlone08` each set.
  Evidence: it collects 29 tests and skips with no external target as 3.1 records — a plain skip naming
  `PROVISIONING.API_URL`, not the blocked skip the plan names, as 3.1 notes.
- [x] 5.4 Update `e2e_vm_live_dispute`'s description in `e2e-tests/pyproject.toml` and
  the README's table for the two modules.
  Done: the description names both and when each files; the README's table gains both
  rows and its intro when each module files. The unit suite's live lists gain both
  (`LIVE_GATES`; the setup module under the live order, the undelivered under its own,
  the purchase through its mandate and the teardown gate). "What the caller owes
  between runs" names the two modules' cases the authority leaves unruled.
- [x] 5.5 Verify the section: `make test-e2e-unit` (unit), the two modules
  collecting and skipping blocked with no external target, and `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end:
  `e2e_vm_live_dispute`'s two new modules, run only by the coordinator; no pipeline
  lane runs them.
  End-to-end scenarios confirmed: `e2e_vm_live_dispute`'s `test_undelivered.py` and
  `test_setup_alone_held.py`, the coordinator's.
  Done: `make test-e2e-unit` (unit), 1682 passed, 1 skipped (`live_delivery_deadline`'s
  two cases added after the fresh-context check); `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passed, every check and suite. The
  plain skip with no external target is the deviation 3.1 records. Handoff: nothing in
  section 5 runs `LiveUndelivered05/08/09` or `LiveSetupAlone08/10` but a coordinator's
  run; the two live readings that differ from the lane twins on wall time are the
  delivery deadline counted from the receipt's `approvedAt` and the setup charge
  alone's stop inside the first period, each failing naming what to change.
  Triage of round 1 (21 F1, the owner's choice (a)): a topology whose VM storefront does
  not declare rate servicing for the module's option left 5.1's requirement a failure
  at stage 03, not the blocked skip `test-compatibility` asks of an unmet requirement.
  A VM module's option comes with its `create_listing` call, so the storefront refuses
  the creation itself, with a 400 that named no cause. Two fixes, outside the plan's
  file list. The VM storefront's `derive_listing` (`listing_service.py`) now names the
  publication diagnostics in the `NoSettlementOption` it raises when any were recorded,
  `…; publication refused: rate_servicing_undeclared: <detail>`, so a seller learns
  why; `arkhai-vms-storefront` 0.32.0 → 0.33.0, the one step from the change's start
  that no release holds (0.32.1 is released in `marketplace-v0.5.0` with other
  content). And `VmRateListingCreated.test_03`
  (`vms/rate_servicing/stages.py`) creates the listing through the deal driver's new
  `create_listing`: the lane driver calls the seller's client as the stage did, and
  `VmLiveRatePurchaseDriver`'s turns a 400 whose detail names
  `rate_servicing_undeclared` into a blocked skip naming the README's requirement and
  the storefront's detail (read from the signed body, since the client's message cuts
  the body at 200 characters), any other refusal still failing the stage. The README's
  "Live verification" states the skip. The evidence table's rows keep their minimum
  commits: no module file changed, and the stage behaves differently only on a
  topology that leaves the requirement unmet.
  Evidence: `domains/vms/storefront/tests/integration/test_publication_loop.py`
  (integration), `test_a_listing_refused_for_its_undeclared_setup_charge_names_the_refusal`,
  publishing a setup-priced clause the lane's declaration does not admit and holding the
  refusal's error to the cause and the diagnostic; with the module's other refusal
  tests, 9 passed, and it fails at the round's head (`change-workflow run test-before
  … --at b8364920f`, 1 failed, 91 passed). `e2e-tests/tests/unit/test_live_verification.py`
  (unit) holds the live driver returning the created listing, skipping blocked on the
  refusal read from the signed detail or from the message alone, and failing on another
  400 or a 500; at the round's head the five cases fail, the driver having no
  `create_listing` (`AttributeError`), so they show the method missing rather than its
  behaviour.

## 6. The VM live dispute twins

Delivers D5's three dispute twins and D6's second policy behaviour: the site's end before
the buyer's case, the contested case carrying both parties' evidence, and a case over a
paid-out part. Implements D5, D6 and D9; the modified live requirement's three bullets,
its ruling-policy and short-filing-window paragraphs, and its scenarios "A contested
case carries both parties' evidence live" and "A paid-out case is unproven on a
production-shaped window". Touches `e2e-tests/tests/e2e/roles/scenarios/vms/live/`
(`test_site_end_unheard.py`, `test_contested_evidence.py`, `test_paid_out_case.py`, the
conftest), `live_stages.py` in `e2e-tests/tests/e2e/roles/helpers/`,
`e2e-tests/tests/unit/test_live_verification.py`, `e2e-tests/pyproject.toml` and
`e2e-tests/README.md`, "Live verification".

- [x] 6.1 Add `vms/live/test_site_end_unheard.py` under `e2e_vm_live_dispute`, the twin of
  `vms/rate_dispute/test_site_end_unheard.py`: with event delivery and the storefront's
  loops held, the site's operator terminates the lease through the provisioning
  service's administrator API once the first period's earnings are held; the buyer's
  `market end --end-now-regardless` a minute later; the payee-signed claim's ruling
  polled and held to `assert_payer_surrender_ruled`; one event-delivery step and one
  servicing step filing the payee's revision; its ruling held to
  `assert_payee_revision_ruled` (D5). It needs the advertisement's mechanical
  `revisions`, read as the revision module reads it, unproven naming the requirement
  without it. Verify: it collects, and with no external target it is a blocked skip
  naming what is missing.
  Done: the module on an on-demand deal of its own host (`host_registry.py`), with
  `mechanical_revisions` and the event-delivery hold, running the seller's filing's
  stages through `LiveDispute07`, then `LiveSiteEnd08` (before the termination, the
  surrender's earliest instant, the runner's clock plus a minute, checked inside the
  second period and before the Agreement's end, failing naming `LIVE.PERIOD_SECONDS` and
  `LIVE.POLL_BOUND_SECONDS`, or `LIVE.MAXIMUM_TERM_SECONDS`; the lease terminated unheard
  through `terminate_the_lease_unheard`; the site's end the `effective_at` of the lease's
  one `termination` report, its signature and its reservation and site verified through
  the contracts' `verify_lease_end` by the VM live conftest's `verify_site_report`
  fixture, against `PROVISIONING.AUTHORITY_IDENTIFIER` and the capacity site),
  `LiveSiteEnd09` (that instant, which the site, the provisioning service, recorded in
  its report, plus a minute, waited for on the runner's clock;
  `surrender_by_the_buyers_end`; the receipt between the site's end and the second
  period's end, and before the Agreement's end, failing naming
  `LIVE.MAXIMUM_TERM_SECONDS`; the storefront's end recorded as the buyer's surrender at
  the receipt with no filing), `LiveSiteEnd10` (polled ruling held
  to `assert_payer_stop` and `assert_payer_surrender_ruled`), `LiveSiteEnd11` (the event
  step and servicing step through the revision helper the revision module shares,
  `_the_storefront_files_the_revision`, and the storefront's recorded end equal to the
  site's report) and `LiveSiteEnd12` (`assert_payee_revision_ruled` with the
  Agreement's premature-stop penalty, through `_the_revision_ruled`). The revision's
  two stages call the same two helpers. One observation, unproven with the revision's
  requirement as the revision's is. Evidence: it collects 32 tests and skips with no
  external target as 3.1 records — a plain skip naming `PROVISIONING.API_URL`, not the
  blocked skip the plan names.
- [x] 6.2 Add `vms/live/test_contested_evidence.py` under `e2e_vm_live_dispute`, the twin
  of `vms/rate_dispute/test_contested_evidence.py`: the buyer's watchdog in the
  harness's process, its probe programmed, stopping the part; the buyer's filing
  carrying the watchdog's observation in the `market_evidence` envelope; the
  storefront's contest; the record held to `assert_contested_evidence` and the policy's
  ruling to `assert_payer_stopped_case_ruled` — a delivery end and a reverse, no stop
  (D5, D6). State the ruling policy's two behaviours in the README's "Ruling policy"
  requirement: on a running part, a delivery end, a `stop` returning its period and a
  `reverse`; on a part its payer stopped, a delivery end and a `reverse` with no `stop`
  (D6). With no ruling at the bound, the ruling is unproven naming the policy
  requirement, as the contested case's is. Verify: as 6.1.
  Done: the module buys through `market buy --watchdog` in the harness's process
  (`vm_purchase_cli` and `in_process_buyer`, as the lane twin), on a
  `VmLiveRateWatchdogDriver` (`purchase_driver.py`; the conftest's new
  `purchase_driver_type` fixture selects it) and its own host; its order is the live
  order without `Purchase09`/`Recurring07`, the watchdog's own stages
  `LiveWatchdog01` (entry through `enter_the_watchdog_from_available`, factored from the
  lane's `Watchdog01`) and `LiveWatchdog02` before `Stage09c2_ArmTeardownGate`, the
  teardown gate, then
  `LiveContestedEvidence08` (two failed probes: the first as the stage releases the
  watchdog, at or after the Agreement's start plus a minute, the second once the
  Agreement's start plus two minutes is reached, at most a minute after the first; that
  instant checked inside the first period, failing naming `LIVE.PERIOD_SECONDS`, and
  before the Agreement's end, failing naming `LIVE.MAXIMUM_TERM_SECONDS`, and the
  runner's clock checked at least `FIRST_PROBE_LEAD_SECONDS` before it when the first
  probe is released, failing naming `LIVE.POLL_BOUND_SECONDS` and how long after the
  Agreement's start the stage must be reached (`first_probe_too_late`), so the buyer's
  claimed end precedes the payer's end respondent discovery contests; the watchdog's
  exit; its kept observation, the first probe stamped while the stage released it and the
  second no earlier than the instant reached; the snapshot's events exactly `start` and
  `stop`, as the lane twin's, which holds live since the vendored payments contract's
  event kinds are `start`, `stop`, `reverse`, `extend` and `lift` and no case is filed
  yet; its one stop, the payments authority's instant, no earlier than the second failed
  probe, the runner's, less `STOP_CLOCK_ALLOWANCE_SECONDS`, later than the first (both
  comparisons of two parties' clocks removed by the triage of review 67, noted under 8i) and
  inside the first period; the storefront's recorded payer end), `09` (the buyer's filing
  carrying the observation),
  `10` (the storefront's contest through
  `contest_over_the_payers_end`, factored from the lane's `ContestedEvidence10`; no
  credential a blocked skip), `11` (the record polled until it holds the storefront's
  contest, `contest_count`; its available instant read, `contested_available_at`, a
  contest stating none failing naming `available_at`; then `assert_contested_evidence`) and
  `12` (the policy's ruling, unruled at the bound a blocked skip naming
  `PAYER_STOPPED_POLICY_REQUIREMENT`, held to `assert_payer_stopped_case_ruled`). The
  README's "Ruling policy" states both behaviours. Differences from the plan: the
  module logs two observations, `CONTESTED_EVIDENCE` (both parties' evidence) and
  `PAYER_STOPPED_RULING` (the policy's ruling), so a topology with no policy leaves only
  the ruling unproven, where design.md's "Evidence requirements" table has one row for
  the module, a difference the change's triage or closeout reconciles; `assert_payer_stopped_case_ruled` takes the ruled end and the reverse
  amount as optional, compared only when given, since the policy chooses them live, the
  reverse effect exact on its kind and part, and its amount where given, with no other
  field, and checks the reverse effect's own amount reversed; on wall time the probe
  instants and the stop are held to bounds, not the lane's equalities, and the contest's
  available instant, the storefront's clock, is read from the record and bounded below
  by the Agreement's start, so its equality in `assert_contested_evidence` holds by
  construction live. Evidence: it collects 31 tests and skips as 6.1;
  `tests/unit/test_producer_dispute_assertions.py` (unit) holds the optional ruled
  values, the reverse amount's check, a reverse effect with an extra field failing with
  and without its amount given, `contested_available_at`, and `contest_count` counting a
  contest stating no available instant;
  `tests/unit/test_live_verification.py` (unit) holds `first_probe_too_late` passing at
  and before the lead and failing inside it with its message, `LiveContestedEvidence10`'s
  blocked skip on a missing credential, and the module's observation outcomes computed by
  `observation_outcomes` from constructed stage results — no policy's ruling, a failed
  evidence stage, the credential's skip; no unit test runs `LiveContestedEvidence08`,
  `11` or `12`, which run only in a live run.
- [x] 6.3 Add `vms/live/test_paid_out_case.py` under `e2e_vm_live_dispute`, the twin of
  `vms/rate_dispute/test_paid_out_case.py`: the buyer's own stop a minute into the first
  period, the snapshot polled until the stopped part pays out at its `releaseAt`, then
  the buyer's filing held to `assert_paid_out_case_dismissed` (D5). Before its holds and
  anything it buys, it reads the advertisement of the authority the buyer's registry
  recommends and is a blocked skip naming the short-filing-window requirement when the
  advertised minimum filing window, beside the delivery deadline, puts the release past
  what the run's term and poll bound allow (D9; scenario "A paid-out case is unproven on
  a production-shaped window"). State the requirement in the README. Verify (unit):
  `tests/unit/test_live_verification.py` holds the window check unmet and met; the module
  collects and skips blocked with no external target.
  Done: the buyer's stop's stages on a host of its own, then `LivePaidOut08` (the stopped
  part's `releaseAt`, which the payments authority recorded, waited for on the runner's
  clock, the snapshot polled until it
  released the started period, nothing held) and `LivePaidOut09` (the buyer's filing at
  the stop, accepted `not_held`/`paid_out`, held to `assert_paid_out_case_dismissed`).
  The fixture `short_filing_window`, before the holds, reads the recommended authority's
  advertisement through the helper `mechanical_revisions` shares and is a blocked skip
  naming `FILING_WINDOW_REQUIREMENT` when `filing_window_requirement_unmet` finds the
  advertised minimum plus the delivery deadline longer than the term, or the
  description refused; a run whose `PAYMENTS.DISPUTE_WINDOW_SECONDS` exceeds
  `LIVE.MAXIMUM_TERM_SECONDS` fails naming both (`dispute_window_past_the_term`).
  Difference from the plan: the bound is
  the term, the wait for an instant of the deal; the poll bound is the payout poll's,
  after it. Evidence: it collects 29 tests and skips as 6.1;
  `tests/unit/test_live_verification.py` (unit) holds the window met, unmet with its
  message, unmet on the production default and on a refused description, an error
  answer to the description's read (HTTP 503) raising, the message
  `dispute_window_past_the_term` returns, none for a run's dispute window within the term
  and one naming both settings past it, and the module's observation unproven when every
  declared stage is given the requirement's skip; the fixture itself, its `pytest.fail`
  on that message and its ordering of the skip before the holds, runs only in a live
  run.
- [x] 6.4 Update `e2e_vm_live_dispute`'s description in `e2e-tests/pyproject.toml` and the
  README's table for the three modules, and what the caller owes between runs: a case
  a module left open closed, the paid-out module's part left to pay out.
  Done: the description names the three and when each files; the README's table gains
  the three rows, its intro when each files, each module's observations, the
  short-filing-window requirement, the run settings each needs and what the caller owes
  between runs. The unit suite's live lists gain the three (`LIVE_GATES`; the site's end
  and the paid-out case under the live order, the contested evidence under its own).
- [x] 6.5 Verify the section: `make test-e2e-unit` (unit), the three modules
  collecting and skipping blocked with no external target, and `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end:
  `e2e_vm_live_dispute`'s three new modules, run only by the coordinator; no pipeline
  lane runs them.
  End-to-end scenarios confirmed: `e2e_vm_live_dispute`'s `test_site_end_unheard.py`,
  `test_contested_evidence.py` and `test_paid_out_case.py`, the coordinator's.
  Unit: `make test-e2e-unit`, 1725 passed, 1 skipped. The three modules collect 32, 31
  and 29 tests and each skips with no external target as 3.1 records, a plain skip
  naming `PROVISIONING.API_URL`. `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passed, every check and suite.
  Outside the plan's file list: `producer_assertions.py` (`assert_payer_stopped_case_ruled`
  takes the ruled end and reverse amount as optional, exact when given; `contest_count`),
  `rate_watchdog_stages.py` and `rate_dispute_stages.py` (helpers factored from lane
  stages, behaviour kept) and `vms/purchase_driver.py` (`VmLiveRateWatchdogDriver`).
  Handoff: the section was implemented and its two fix rounds made by fresh-context
  subagents, each checked by another; the two observations of the contested evidence
  against design.md's one row are for triage or closeout to reconcile; the contest's
  `available_at` is read from the record live, so only the lane proves its value.
  Triage of round 1 (32 O2 / 32 O6, the owner agreeing): design.md's "Evidence
  requirements" table has a row for each observation a module logs, headed
  "Observation, as logged", so `test_contested_evidence.py` has two rows (both parties'
  evidence; the policy's ruling on a payer-stopped part) and `test_buyer_contested_case.py`
  three (the buyer's filing, the storefront's contest, the operator's ruling of D6), each
  with its module's minimum commit unchanged; 9.2 records an outcome for every row.
  Correction: both modules' rulings are the adjudicator's, and their rows are named so (8i.3,
  8j.1).

## 7. The bare-metal live twins

Delivers D10's two bare-metal live scenarios, each bought by a default buyer through
`market bare-metal buy`. Implements D10 and the modified live requirement's bare-metal
bullets and its scenario "A bare-metal deal is bought and stopped live". Touches
`e2e-tests/tests/e2e/roles/scenarios/bare_metal/live/` (new: `__init__.py`,
`conftest.py`, `test_buyer_stop.py`, `test_preemption.py`), `e2e-tests/pyproject.toml`
(a new marker, `e2e_bare_metal_live_rate_servicing`), `e2e-tests/Makefile`'s comment on
the live modules, and `e2e-tests/README.md`, "Live verification".

- [x] 7.1 Add the bare-metal live conftest: the bare-metal purchase driver on wall time
  against the run's external payments target, its listing published by the topology's
  bare-metal storefront from the payments example's declaration (D13), buying through
  `market bare-metal buy`, the prerequisites the VM live conftest checks, and the
  cleanup that reclaims the host's access (D10, D14). Verify: a module using it collects.
  Done: `scenarios/bare_metal/live/conftest.py` re-exports the shared prerequisites a
  rate servicing module takes (`payments_config`, `live_provenance`,
  `mock_provisioning`, `funded_buyer`, `live_settings`, `live_rate_terms`) and adds
  `BareMetalLiveRateState`, `purchase_cli` (`bare_metal_purchase_cli`), `deal_driver`
  and `purchase_cleanup`. `purchase_fulfillment`, `purchase_registry`, the buyer's SSH
  key (`buyer_ssh_config`) and the rate servicing cleanup's steps
  (`purchase_cleanup_steps`) are a new `scenarios/bare_metal/purchase_fixtures.py`.
  The bare-metal purchases take its two fixtures and its SSH key — the live conftest,
  `bare_metal/rate_servicing/conftest.py`, and, in place of their own copies,
  `rate_watchdog/conftest.py`, `rate_dispute/conftest.py`,
  `test_bare_metal_recurring_purchase.py` and `test_bare_metal_payment_deal.py`, each
  copy having been the same module-scoped fixture yielding the same object
  (`test_bare_metal_qualification.py` keeps its own `purchase_registry`, transport and
  real key); only the
  rate servicing rows and the live modules build their cleanup from
  `purchase_cleanup_steps`, the others' cleanups keeping steps of their own (an
  in-process command's stop, their own gate names). Each module re-exports the two
  fixtures in an import of their own, so its `# noqa: F401` covers only them, the names
  it uses (`buyer_ssh_config`, `purchase_cleanup_steps`, `LiveRateState`) imported
  apart; an `isort` run would merge the two imports, and no check here runs one. The
  collection is unchanged: under each of `-m e2e_bare_metal_rate_servicing` (285),
  `e2e_bare_metal_rate_watchdog` (30), `e2e_bare_metal_rate_dispute` (213),
  `e2e_bare_metal_recurring_purchase` (30) and `e2e_bare_metal_payment_deal` (29) over
  `scenarios/bare_metal/`, the same node ids as at the section's base commit, and each
  of the last four's `--setup-plan` the same before and after the copies' removal.
  `test_scenario_cleanup_order.py` reads fixtures from every module under `scenarios/`,
  so a fixture defined beside the conftests is judged by its own finaliser. That
  widening changes no verdict: it adds five fixtures of the apicredits modules, which
  no module of the lanes it judges takes, and `purchase_fulfillment`, now defined in
  `purchase_fixtures.py` alone, which has no finaliser, as each copy had none.
  The driver is `BareMetalLiveRatePurchaseDriver` (`bare_metal/purchase_driver.py`):
  the lane's recurring purchase under `live_rate_terms`, the run's notice, and its
  `market bare-metal buy --duration-seconds` the run's term.
  Reading taken, flagged for the change's triage to confirm or reject: D10's "buys the
  offer the payments example ships" is read as the kind of offer the example ships — a
  setup-priced on-demand option, a two-part mandate a default buyer approves through
  the bare-metal buyer's own composition, under the example's rate servicing
  declaration (`charged`, `returned`, `setup: true`) — not the example's exact clause
  (USD 4/h, USD 50 setup, PT1H, a 15-day dispute window). The option bought is the
  module's own pool override (USD 1.00/h, a USD 0.10 setup charge) at the run's `LIVE`
  period, since the live settings (period, term, balance) are shared with the VM
  modules, and the example's 15-day dispute window and USD 50 setup are not a run's.
  The storefront's declaration is checked once the supply is seeded: the live driver's
  `seed_supply` previews one publication cycle (`require_servicing_declared`), and a
  preview reporting `rate_servicing_undeclared` under the module's machine — the
  diagnostic the bare-metal storefront's publication records when a declaration omits
  a treatment or the setup charge an option names — is a blocked skip naming the
  README's requirement, so the observation is left unproven rather than failed at
  Stage 03, whose lane form is unchanged. That the preview carries that diagnostic rests
  on reading the storefront's publication cycle (`publication_composition.py`, its
  `run(dry_run=True)` building each candidate's payload), not on a run.
  Triage of round 1 (32 O3, the owner agreeing): the reading is confirmed, and D10 now
  says it — the kind of offer the payments example ships, priced at the run's period
  and amounts, the example's own clause not run live.
  The cleanup is the bare-metal lane row's steps — the deal's closed gates opened, a
  purchase command still running stopped, an unended approved deal ended by the buyer's
  stop, the grant and reclaim rules removed, provisioning drained, the pool override
  removed — with one more after the drain and before the override's removal: the
  driver's `withdraw_machine` disables the host of the machine the module declared
  (`provisioning_client.disable_host`, the call the publication lane's 05f makes; a host
  never registered is skipped), so the site projects the machine not enabled and the
  topology's storefront does not list it again under its own pricing once its loops run
  after the module. That place in the order carries no invariant: a disabled host
  refuses only a new delivery's submission (`require_enabled_host` is false for teardown
  jobs), so a job already dispatched, which the drain waits for, and the later reclaim
  run on it either way; the override's removal runs no publication, the loops being held
  through the cleanup; and `run_cleanup` runs each step whether or not an earlier one
  failed. The pool, the disabled host and the machine stay declared; neither the site's
  provisioning client nor its capacity client deletes a host or a machine declaration,
  so the README names them the caller's to remove. Like VM's live cleanup it does not
  tear the deal down itself, and it does not reclaim the host's access: the site
  dispatches a reclaim only on a fulfillment convergence cycle, which the module holds,
  so for the buyer's stop, whose end hint has already carried the end to the site (lease
  `releasing`, fulfillment `teardown_dispatch_pending`), the reclaim waits for that
  cycle, and for the preemption the storefront carries the end to the site only once its
  loops run again; either way the reclaim runs, ungated (its rule removed), once the
  holds are released, after the drain, and nothing in the run observes it. The holds are
  VM live's three (loops, convergence, lease watchdog), not the lane twin's five; the
  bare-metal lane has no fleet-wide release fixture, so none is taken. No host
  constants: the bare-metal driver names its pool and machine per run.
  Unit: `test_live_verification.py` holds, on the live driver built through its
  constructor with its collaborators `MagicMock`s (the site's provisioning client
  specced as `SyncComputeProvisioningClient`, its test client as
  `ProvisioningTestClient`), the live purchase asking for the run's term,
  `withdraw_machine` disabling the run's host, passing over a missing one and failing on
  any other refusal, and `require_servicing_declared` leaving a preview that refuses
  only another machine's option to publication and skipping blocked, naming the
  requirement and the storefront's detail, on one refusing the module's; besides, the
  buyer's SSH key a fresh `ssh-ed25519` public key, and the step names
  `purchase_cleanup_steps` returns, none of them run: with `withdraw_machine`, the
  withdrawal after the drain and before the override's removal; by default, as the rate
  servicing rows' conftest takes them, no withdrawal. Neither conftest's
  `purchase_cleanup` runs in a unit test.
- [x] 7.2 Add `bare_metal/live/test_buyer_stop.py` under
  `e2e_bare_metal_live_rate_servicing`, the twin of section 2's
  `bare_metal/rate_servicing/test_setup_baseline.py`: the setup-priced on-demand option,
  the buyer's own `market bare-metal end`, and the snapshot held to `assert_payer_stop`
  on the rate part and the setup part kept for the seller, as the lane twin holds it,
  through the shared stages' part identification (D10, D14). Verify: it collects, and
  with no external target it is a blocked skip naming what is missing.
  Done: `RateRow(setup_amount=SETUP_AMOUNT)`, the live order with bare metal's 03 and
  09a2, then `LiveBuyerStop_PayerStopCharged` and a new shared stage,
  `LiveSetupBaseline_SetupChargeKept` (`helpers/live_stages.py`: one read through
  `_the_snapshot`, so the parts are identified, then the setup part held kept). That
  stage is a shared live stage the VM module of its name, `vms/live/test_buyer_stop.py`
  on a setup-free option, does not declare: the module declares its namesake's shared
  stages, bare metal's listing stages in their place, and this one more for its
  setup-priced option. The spec scenario "The live stages serve both domains" says each
  module adds only its domain's listing and purchase stages, wording that does not admit
  it: flagged for the change's triage. Triage of round 1 (32 O4, the owner agreeing):
  the scenario's THEN in the `test-compatibility` delta now admits it — a module whose
  option prices a setup charge the seller keeps adds the shared stage holding it kept,
  which VM's setup modules, whose charge is returned or taken by the penalty, do not.
  The lane twin's check is a shared producer
  assertion, `producer_assertions.assert_setup_charge_kept`, which `SetupBaseline11`
  and the live stage call (`SetupBaseline11` keeping its two-part count beside it). It
  compares the setup part's gross exactly with the setup charge, its `reversed` and
  `refunded` exactly with zero, and what it holds and has released together by relation
  with its gross, ignoring everything else, and fails naming each differing field with
  both values. The payments schema does not require a part's `refunded`, so an absent
  one is read as nothing refunded; an absent required amount is reported `<absent>`.
  The lane row's behaviour differs from its inline check in those two cases only: an
  absent `refunded`, which raised `KeyError`, passes, and the failure message names
  fields rather than printing the part. Unit: `test_producer_assertions.py` holds it
  passing on the payments engine's snapshot of a setup-priced deal whose payer stopped
  the rate part, failing on a setup part grossing another charge, reversed, refunded or
  unheld with the field and both values named, reading an absent `refunded` as nothing
  refunded, and reporting an absent `reversed` absent. Evidence: it collects 28 tests;
  with no external target each skips `blocked: PAYMENTS.SERVICE_URL not configured` from
  the `payments_config` prerequisite — a blocked skip as planned, unlike VM's live
  modules, since the bare-metal tree has no autouse fixture before the prerequisites —
  and the observation is logged unproven naming it.
- [x] 7.3 Add `bare_metal/live/test_preemption.py` under
  `e2e_bare_metal_live_rate_servicing`, the twin of
  `bare_metal/rate_servicing/test_preemption.py`: a setup-free spot option, the
  bare-metal storefront's notice through the typed seller lifecycle client, and the
  snapshot held to `assert_payee_stop_pending` then `assert_payee_stop` (D10). Verify:
  as 7.2.
  Done: `RateRow(payee_notice_seconds=SPOT_NOTICE_SECONDS)` (the notice the run's),
  the live order with bare metal's 03 and 09a2, then `LivePreemption07` and `08`,
  unchanged. Evidence: it collects 28 tests and skips as 7.2's does. Unit:
  `test_recurring_purchase_stages.py` gains both modules under `LIVE_ORDER` and holds
  each to the VM live module of its name's stages, bare metal's listing stages in place
  of VM's, and then the shared live stages its option adds that its namesake does not:
  the buyer's stop, setup-priced where its namesake is setup-free, adds
  `LiveSetupBaseline_SetupChargeKept` (`BARE_METAL_LIVE_ADDED`), which the spec
  scenario "The live stages serve both domains" does not admit as worded (7.2);
  `test_scenario_cleanup_order.py`'s `LIVE_GATES` covers both live directories, its
  directory check reading both.
- [x] 7.4 Register `e2e_bare_metal_live_rate_servicing` in `e2e-tests/pyproject.toml`,
  in no lane; add the two modules and the bare-metal storefront's requirements to the
  README's "Live verification", its balance covering a term's price and the setup
  charge (D10).
  Done: the marker registered and named in `e2e-tests/Makefile`'s comment on the live
  markers; no lane expression selects it (`E2E_MODULE` and `E2E_BARE_METAL_MODULE`
  collect no live module). The README gains the module table and the bare-metal
  requirements — a storefront serving the bare-metal domain on mock provisioning,
  declaring rate servicing as the payments example does (`setup: true`, the example's
  YAML form), a preview refusing a module's option as undeclared being a blocked skip
  naming it, its site's administrator disabling the module's host at its end, the
  balance covering a term and the setup charge, the `BARE_METAL_LANE` settings a run
  owes, and what the caller owes: topping up the buyer and removing the pool, the
  disabled host and the machine each module declares, the cleanup having withdrawn the
  machine from publication and each reclaim running once the holds are released,
  observed by nothing in the run — and names the marker among the `PAYMENTS` readers. Its
  sentence on the shared stages says the buyer's stop also declares
  `LiveSetupBaseline_SetupChargeKept`, which its VM namesake does not, and its sentence
  on what a domain's live conftest adds names its state and, for bare metal, the
  purchase profile's fixtures it re-exports. The docstrings of `qualification.py`,
  `recurring_purchase_stages.py` and `bare_metal/rate_servicing/stages.py` (its
  publication stage also subclassed by the rate dispute rows and the live modules,
  under the lane's or the topology's servicing declaration) name both live directories
  or their users. `e2e-tests` was bumped in section 2.
- [x] 7.5 Verify the section: `make test-e2e-unit` (unit), both modules
  collecting and skipping blocked with no external target, and `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end:
  `e2e_bare_metal_live_rate_servicing`, run only by the coordinator; no pipeline lane
  runs it.
  End-to-end scenarios confirmed: `e2e_bare_metal_live_rate_servicing`'s
  `test_buyer_stop.py` and `test_preemption.py`, the coordinator's; no lane marker
  changed. That the setup baseline lane rows of both lanes run `SetupBaseline11`
  through the shared assertion as 7.2 states rests on reading the code, not on a run:
  the assertion's unit cases use the payments engine's snapshot, and no lane row ran in
  this section; the pipeline's lanes run them. So does the live driver's preview check
  (7.1).
  Unit: `make test-e2e-unit`, 1758 passed, 1 skipped (1726 tests collected at the
  section's base commit, 1759 now: `test_live_verification.py` +8, the cases 7.1
  names; `test_producer_assertions.py` +7, the setup charge's cases of 7.2;
  `test_recurring_purchase_stages.py` +9, both live modules under its order and twin
  checks; `test_scenario_cleanup_order.py` +4, both modules' gate and hold-release
  checks; `test_scenario_holds.py` +5, its per-file scan of the five new files). The one
  skip is `test_vm_deal_dispatch.py`'s
  `test_08b_waits_for_the_deals_own_dispatch_from_a_mark_taken_before_settling`,
  skipped by its stage's own prerequisite (`ComputeDealState.agreement_start is None`),
  as at the base commit. The touched unit files (`test_live_verification.py`,
  `test_producer_assertions.py`, `test_recurring_purchase_stages.py`,
  `test_scenario_cleanup_order.py`) with `test_scenario_lane_holds.py`, 504 passed, and
  `test_scenario_holds.py`, 179 passed. The marker collects 56 tests, 28 per module, and
  run with `-rs` every one skips `blocked: PAYMENTS.SERVICE_URL not configured` with no
  external target (56 skipped). The lane markers' collection is 7.1's. Collection
  resolves no fixture: nothing runs the bare-metal live stages but a coordinator's run.
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges`
  passed, every check and suite, on its second run. Its first failed one VM storefront
  integration test, `tests/integration/test_negotiate_controller.py`'s
  `test_an_exact_retry_is_answered_from_the_recorded_round`, in code no commit of this
  change touches; run alone it failed once in eleven runs, so it is intermittent, a
  defect outside the plan recorded here for triage to place as deferred work, not
  diagnosed. Handoff: the section was implemented, and its two fix rounds made, by
  fresh-context subagents, each checked by another; for triage, 7.1's reading of D10's
  offer, 7.2's added shared stage against the spec scenario's wording, and the
  topology's leftovers the README gives the caller.
  Triage of round 1 (32 O5; the owner asked for the cause to be found before deciding,
  then chose (b), fixing it here): the intermittent test is understood. The storefront
  client's `negotiate_new` defaults an escrow opening's expiry to the injected clock's
  now plus an hour, so two calls a second apart send different content under one
  `request_id`, which the storefront's exact-retry check refuses (`request_id was
  reused with changed request content`). The test relied on both calls falling in the
  same second: run alone it failed 0 times in 40, under CPU load 4 in 40, each with that
  error. The client could therefore never make an exact retry of an escrow opening under
  its default. Fixed outside the plan: `negotiate_new`, both clients, refuses an escrow
  opening that names a `request_id` and states no `escrow_expiration_unix` (or `0`,
  which the default replaces), before sending anything, its docstrings saying why; `arkhai-core-storefront-client` 0.31.1 →
  0.32.0, a minor step for the narrowed call; the compute provisioning service, the one
  project pinning it exactly, takes the pin and 0.30.1 → 0.30.2, and no production code
  outside the client calls `negotiate_new`. The VM storefront's test states its expiry. Under load, the fix in a scratch copy of
  the test failed 0 times in 40. Evidence: `core/storefront-client/tests/test_negotiate_new_payload.py`
  (unit), the refusal on both clients with no request sent, for an absent and a zero
  expiry, and an exact retry stating its expiry, a clock moved between the calls,
  carrying the same content; the client's suite, 123 passed; the refusal's case fails at
  the round's head (`change-workflow run
  test-before … --at b8364920f`, 1 failed, 17 passed); the retry's case passes there,
  holding behaviour the client already had.

## 8. The evidence requirements recorded

Records D2's evidence requirements for the coordinator. Implements D2. Touches
`openspec/changes/qualify-per-period-bare-metal-and-setup-charges/design.md`, "Evidence
requirements".

- [x] 8.1 Fill each row's minimum commit in `design.md`'s evidence requirements table
  with the commit that gave its module its final form — the commit of the section that
  wrote it, or of section 3 for `test_buyer_contested_case.py` — and correct a module's
  path where a section named it otherwise (D2). A later commit that changes a module,
  a triage fix among them, moves its row's minimum commit, and that commit records it.
  Verify: every row but D7's names a commit on this branch that holds its module.
  Done: the ten rows name the commit that last changed each module, the section that
  wrote it — `3a5ce580a` (section 4) for the notice and late-start modules,
  `ab2ad3e3e` (5) for the two setup twins, `8139d6f90` (6) for the three dispute twins,
  `1415501c7` (7) for both bare-metal modules — and `977ac2f20` (section 3) for
  `test_buyer_contested_case.py`; every module path in the table is the one its section
  wrote, so none was corrected. Checked: each commit is an ancestor of `HEAD` and holds
  its module (`git merge-base --is-ancestor`, `git cat-file -e`), and each module is
  byte-identical between its commit and `HEAD`. Shared code an earlier-committed
  module runs changed after its commit, none of it moving a row: the VM live
  conftest's `deal_driver` takes `live_rate_terms` (section 5), equal to the run's terms
  for a setup-free row, and its driver class from `purchase_driver_type` (section 6),
  whose default is the same driver; `funded_buyer` adds the setup charge (section 5),
  zero for a setup-free row; `LiveDispute07`'s authority check is factored out and it
  sets `_ready_to_file` (section 5), and `LiveRateState` gains fields (sections 4 and 5),
  neither read by the earlier modules; `RateTerms` changes only its docstring. Section 7
  changes nothing an earlier VM module runs. A coordinator's run from `HEAD` runs every
  module in a form at least its row's. A row is a module's: the contested evidence logs
  two observations and `test_buyer_contested_case.py` three, each under its one row, the
  intro paragraph saying so; whether a row's closeout outcome must name each is for
  triage, before the coordinator's run (9.2). The earlier change's modules
  (`test_term_end.py`, `test_seller_filing.py`, `test_earlier_evidence.py`) run stages
  sections 4–6 changed; D2 owes them no row.
  Correction: the commits recorded here are superseded by section 8j, and D5 now gives
  `test_seller_filing.py` and `test_earlier_evidence.py` rows of their own.
- [x] 8.2 Verify the section: `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end: none; the
  section records the requirements the coordinator's run reads.
  Done: `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges`
  passed (the inert paths' checks alone). End-to-end scenarios confirmed: none.
  Triage of round 1, outside the plan (26 V1, the owner's choice (a)): validation 26's
  reinit of `e2e-tests` drifted internal packages to PyPI's newer
  `marketplace-v0.5.0` releases, `scripts/uv_project.py` naming each internal package
  to `--upgrade-package` bare, so the highest version of any index won over the
  checkout's wheelhouse. This change touches neither that script nor
  `provisioning/compute`, so the drift was the index's, not the round's. `reinit` and
  `lock` now hold each internal package the repository declares to its declared
  version (`--upgrade-package <name>==<version>`, `held_upgrade`), and
  `wheelhouse.md` says so. Evidence: `scripts/tests/test_uv_project.py` (unit), both
  commands holding each declared package to its version, 24 passed; the two new cases
  and the updated one fail at the round's head (`change-workflow run test-before …
  --at b8364920f`, 3 failed, 21 passed). A scratch reproduction gave the drift with the
  bare flag (`arkhai-core` 0.7.0 → 0.8.0) and a byte-identical lock with the held one.
  `make lock`, run twice, exit 0: 13 locks changed, each only for the storefront
  client's and the VM storefront's versions (`provisioning/compute/service`'s for its
  own version and its pin too), none drifting to the index.
  Triage of round 1 (23 O2, the owner's choice (1), widened to every scenario section
  whatever change wrote it): `e2e-tests/README.md`'s scenario sections are cut to what
  each module's stages and the requirements say, 1,380 lines to 1,082, every heading
  and anchor kept; the "Live verification" bullets name each VM module's own option,
  not pools; "Rate servicing rows" gains its funding-unconfirmed row; and the
  "Resolution order" table's priority-2 row gains its missing example cell.
  `make check-doc-citations` and `change-workflow check citations` passed.
  Triage of round 1, the fresh-context check of the fixes' diff against `b8364920f`
  (a subagent, read-only): eleven findings, ten taken — the trim had dropped
  "unqualified against the dispute authority" from four "Rate-deal disputes" rows,
  which `test-compatibility` asks of each row, restored; the chart package test made
  to hold the examples out (section 1's note); the VM storefront chart's bump (section
  1); 11.10 reading the triage's guidance edits; the `test-compatibility` scenario's
  setup stage named for a setup charge the seller keeps (7.2); this note's lock
  sentence; the change index row's history wording; the evidence table's cell for
  `test_buyer_contested_case.py`'s ruling given its logged name, the operator's ruling
  moved to its closeout cell; the client's guard treating a zero expiry as unstated,
  as the default does (7.5); the unit case for a refusal read from the message alone
  built as the client cuts its body text, holding the code named and the cut detail
  absent. Declined: sharing `RATE_SERVICING_UNDECLARED` between the VM and bare-metal
  drivers, each naming the diagnostic its own storefront records, since sharing it
  would change the bare-metal driver for no behaviour. It ran the four touched suites
  (24, 18, 128 and 87 passed) and found no other caller of `negotiate_new` naming a
  `request_id` without an expiry.
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges`,
  after those fixes: "[change-workflow] pre-commit at b8364920f…: passed, exit 0", its
  local evidence for the tree passed (`check-packaging`, and `make test`, every
  project's suite, the e2e unit suite among them), the change's strict validation and
  `make check-repository`'s checks, the version bumps among them. Its first run had
  failed `check-version-bumps` on the VM storefront's 0.32.2, two steps from the
  change's start, now 0.33.0. End-to-end: none ran; the fix commit's validation
  gathers the lanes and Helm, which validation 26 left missing.

## 8a. The republished dispute contract

Delivers the authority's republished `arkhai.mediation.v1` in the mediation kit, and the
exception its in-place republication needs, declared where the capability's guidance is.
Implements D22 and the adjudicator basis of "Mechanical claims require payee agreement and
guards" (`deal-lifecycle`, modified). Starts from a tree that holds `dev`'s merge (D16):
without it the section does not start. Touches `kit/arkhai-mediation` (its
`contract_data/`, generated `models.py`, `schema/SOURCE.md`, `README.md`, fixtures and
tests), a new `contracts.md` in `openspec/specs/deal-lifecycle/`, and the two readers of the retired
description field in `e2e-tests` (`tests/e2e/roles/helpers/live_stages.py` and its unit
tests).

- [x] 8a.1 Vendor the republished schema and vectors, the owner or the orchestrator supplying
  the two files, at the digests D22 gives; record those digests in `publication.json`, and
  regenerate `models.py` with `make -C kit/arkhai-mediation generate-models` (D22). The
  files are the authority's published bytes, unedited: without them, or where a digest
  differs, the section stops, and no schema is written by hand. `schema/SOURCE.md` loses its
  line on setup-bearing presets, which D11 retires. Verify: `make -C kit/arkhai-mediation
  check-contract check-generated`; every vector passes through the kit's models and client.
  Done: both files supplied and vendored unedited, at D22's digests before and after the
  copy; `publication.json` records them and `models.py` is regenerated. `make -C
  kit/arkhai-mediation check-contract check-generated` passes. The republication adds
  `invalid_delivery_end_claims` to the vectors, which `tests/unit/test_invalid_claims.py`
  (unit) takes through the kit's model and `verify_claim`: every one is refused by its form
  or its proof. One was not at first, an EIP-191 proof whose last byte is outside 0, 1, 27
  and 28, so `verify_claim` now holds that rule. The market's shared verifier in
  `kit/identity` is laxer for every envelope: some 25 packages pin that kit exactly, so its
  own fix is a row of deferred work in `openspec/changes/README.md`. Differs from the
  plan: no test of the kit reads the vectors' `mappings` or `webhook`, as before this
  section, so those two are vendored and not passed through anything.
- [x] 8a.2 Move the kit's own code, fixtures, tests and README off `automatic_rulings`: the
  description is read through `default_rule_system` and `rule_systems`, a `mechanical`
  link's `rules` holding what the field stated, and a ruled entry of basis `adjudicator`
  reads with its adjudicator's id and key (D22, D17). Add the one reader the later sections
  use: given a description and a name or none, the rule system a case takes, and its chain's
  links. Verify, library integration: `tests/integration/test_describe.py`,
  `test_ruling_traces.py` and `test_case_read.py`, a ruled entry by an adjudicator among
  them; unit: `tests/unit/test_advertisement.py`, a name held, a name not held and no name.
  Done: `rule_systems.py`'s `rule_system_taken(description, name)` is the one reader, giving
  a `RuleSystem` (`id`, `accepted_dispute_types`, `chain`, and `mechanical_rules`, None
  where the chain has no mechanical link). `describe()` also refuses a description whose
  default is not among the rule systems it lists, which the schema cannot state. The kit's
  fake authority's `decide` takes an `adjudicator`. Library integration: `test_describe.py`;
  `test_case_read.py`, a ruling by an adjudicator read with its id and key and projected as
  an operator's is; `test_ruling_traces.py`, unedited, its traces' form being unchanged.
  Unit: `test_advertisement.py`, a name held, one not held, and none. `arkhai-kit-arkhai-mediation`
  0.4.0 → 0.5.0. No published vector carries an adjudicator's ruled entry, so its case rests
  on the kit's fake, whose every entry is held to the published schema.
- [x] 8a.3 Write `contracts.md` in `openspec/specs/deal-lifecycle/`: a guidance file, with `tags`
  frontmatter from the declared vocabularies and an exceptions table whose one row overrides
  [`versioning.md`, "A versioned contract is never changed in place"](../../../docs/guidance/engineering/versioning.md)
  for `arkhai.mediation.v1`, with D22's reason and what ends it, a version 2 once a party
  outside this release runs against the interface. It describes the current state and names
  no change. Verify: `make check-guidance`, and `make check-doc-citations
  CHANGE=qualify-per-period-bare-metal-and-setup-charges`.
  Done: `openspec/specs/deal-lifecycle/contracts.md`, tagged `repository` and `versioning`,
  its one row overriding the rule for `arkhai.mediation.v1`. `make check-guidance` and `make
  check-doc-citations CHANGE=qualify-per-period-bare-metal-and-setup-charges` pass.
- [x] 8a.4 Keep the harness reading the new description: `revision_requirement_unmet` in
  `live_stages.py`, and the description in `tests/unit/test_live_verification.py` and
  `test_mediation_helper.py`, take the mechanical rules' `revisions` from the authority's
  default rule system through 8a.2's reader (D22). Section 8i moves it to the rule system
  the buyer's registry recommends. Verify, unit: revisions held, a chain without them, and a
  description the contract refuses.
  Done: `revision_requirement_unmet` reads the default rule system's mechanical rules through
  the reader, and `e2e-tests/README.md`'s "Live verification" says so. Unit:
  `test_live_verification.py`, revisions held; mechanical rules without them, without a
  `delivery_end`, and a chain with no mechanical link, each the unmet requirement; and a
  description the contract refuses; `test_mediation_helper.py`, the description read whole.
  `e2e-tests` requires `arkhai-kit-arkhai-mediation>=0.5.0` for the reader; its own version
  was already moved.
- [x] 8a.5 Verify the section: `make -C kit/arkhai-mediation test` (unit and library
  integration), `make test-mediation-lane-double` and `make test-lane-double-controls`,
  whose models are the kit's, `make test-e2e-unit` (unit), and `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: `e2e_vm_rate_dispute`, `e2e_bare_metal_rate_dispute`, `e2e_vm_payment_deal`
  and the `e2e_vm_dispute_*` scenarios file and read under the contract.
  Done: `make -C kit/arkhai-mediation test` (unit and library integration), 173 passed;
  `make test-mediation-lane-double`, 117; `make test-lane-double-controls`, 180; `make
  test-e2e-unit`, its unit suite 1905 passed and 1 skipped, one description case more since;
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges` passed,
  every suite among it. Before the section (`change-workflow run test-before … --at
  ffd3f5953`) `test_invalid_claims.py` and `test_describe.py` fail as they are collected, on
  vectors and a reader only the section adds, so they show both missing and no behaviour.
  End-to-end scenarios confirmed: `e2e_vm_rate_dispute`, `e2e_bare_metal_rate_dispute`,
  `e2e_vm_payment_deal` and the `e2e_vm_dispute_*` scenarios, which file and read through the
  kit against the mediation double.
  Fresh-context check: a statement in `contracts.md`, repeated from D22, that every form of
  the contract is closed was wrong, the Agreement a filing carries being open, and both now
  say so; the comments in `claims.py`, the live stages' docstring, both READMEs and 8a.1's
  note were corrected, and a case added for a description whose default it does not list.
  Declined: moving the EIP-191 rule into `kit/identity` here, for the reason in 8a.1.
  Handoff: `openspec/specs/deal-lifecycle/architecture.md` still names `automatic_rulings`
  (R4) and three signed bases, which 11.9 rewrites. `tools/lane-double-controls` holds a
  programmed ruling's basis to the contract, so it now admits `adjudicator`, while the
  mediation double can build no such entry until 8g.

## 8b. The rule system term and the dispute entry's keys

Delivers the option's optional `rule_system`, the `[[Dispute]]` entry's three optional keys,
and a registry's recommendation carrying them. Implements D17's term, D18's entry and
recommendation, and D19's check of form; "An option may name its authority's rule system"
(`deal-lifecycle`, added), "Dispute authorities are configured as preferences"
(`settlement-configuration`, modified) and "A registry may recommend dispute authorities"
(`registry-discovery`, modified). Touches `kit/deal-lifecycle` (`terms.py`,
`configuration.py`, `examples/dispute_configuration.py`), `core/registry`
(`registry_descriptor.py`, `README.md`), and `helm/charts/registry/tests`. Precedes every
section below, whose code composes these models.

- [x] 8b.1 Give `Adjudication` an optional `rule_system` held to the contract's pattern, an
  explicit null refused, and have `encode_terms` omit the key where none is named while
  `case_hold_max_seconds` keeps its null (D17). Verify, unit, in
  `kit/deal-lifecycle/tests/unit/test_terms.py`: a named term round-trips; terms naming none
  encode to the bytes they encode to before this section, held as a literal; null and a
  malformed name are refused.
  Done: `RuleSystemName` in `terms.py` holds the pattern, which a unit test of the mediation
  kit, now requiring `arkhai-kit-deal-lifecycle>=0.7.0`, holds equal to the vendored
  contract's; `encode_terms` leaves the key out where none is named. Unit, `test_terms.py`: a named term round-trips and moves the option
  id; terms naming none keep their encoding, held as a literal; null and malformed names
  refused.
- [x] 8b.2 Give `DisputeEntry` optional `rule_system`, `dispute_window_seconds` and
  `case_hold_max_seconds`: the name held to the same pattern in every role's configuration,
  and a case hold with no window refused (D18, D19). A local entry still wins whole over a
  recommendation of its authority. Verify, unit, beside the entry's present tests: each key
  read, a malformed name refused naming the entry and the key, a case hold alone refused, and
  a local entry stating no rule system leaving none though the recommendation names one.
  Done: the three keys on `DisputeEntry`, a null `case_hold_max_seconds` read as an
  absent one: unbounded beside a window, stating nothing alone. Unit, a new `tests/unit/test_dispute_entry.py`, the kit having no
  module for the entry itself: each key read in both roles, a malformed name refused naming
  `entries.1` and `rule_system`, a case hold alone refused, and a local entry standing whole
  over a recommendation. `arkhai-kit-deal-lifecycle` 0.6.0 → 0.7.0.
- [x] 8b.3 Have the registry's descriptor serve only the optional keys its entry states, no
  key as null, so a recommendation stating none keeps its present signed bytes (D18). Verify,
  unit: `core/registry/tests/unit/test_registry_descriptor.py`; application integration
  through the typed registry client: `tests/integration/test_registry_descriptor.py`, a
  recommendation stating the three keys and one stating none; static configuration:
  `helm/charts/registry/tests/test_render.py`, the keys passing from values to the rendered
  environment.
  Done: the descriptor serves the keys an entry states, a stated null case hold left out as
  an unstated one is. Unit: `test_registry_descriptor.py`, an entry stating none served as it
  was before. Application integration: the registry's own startup over two recommendations,
  one stating the three keys and one none, read through the typed client's bootstrap; and
  startup refusing a malformed name. Static configuration: the registry chart's render test,
  the keys passing from the umbrella's values, whose schema leaves an entry's optional keys
  unconstrained, to the rendered profile. `arkhai-core-registry`
  0.11.0 → 0.12.0, requiring `arkhai-kit-deal-lifecycle>=0.7.0`; no chart file changes but a
  test, so no chart version moves. `core/registry/README.md` and
  `docs/guidance/repository/chart-render-tests.md` name it, the second outside the plan.
- [x] 8b.4 Verify the section: `make -C kit/deal-lifecycle test` (unit), `make test-registry`
  (unit and application integration), `make test-deployment-packaging` (chart renders), and
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: none names a rule system until section 8g; every payment scenario reads the
  registries' recommendation unchanged.
  Done: `make -C kit/deal-lifecycle test` (unit), 119 passed; `make test-registry` (unit),
  445 passed, and (application integration) 479 passed, its PostgreSQL variants skipped with
  no server named; `make -C kit/arkhai-mediation test`, 174 passed; `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passed, `make
  test-deployment-packaging` among its suites. Before the section (`change-workflow run
  test-before … --at bd21e6afc`) `test_terms.py`'s named cases and
  `test_registry_descriptor.py`'s (unit) fail, and the literal encoding of terms naming none
  passes, so the encoding is the one the terms had. End-to-end confirmed: none names a rule
  system until 8g; every payment scenario reads the registries' recommendation unchanged.
  Fresh-context check: taken — an integration case repeating the kit's validation dropped, a
  docstring on what an option's id is derived from, the registry README cut to what the
  configuration reference does not hold, `chart-render-tests.md`, and the pattern held equal
  to the vendored contract's. Declined: refusing a null case hold with no window, since a
  null states no hold, as in a clause.
  Handoff: closeout's guidance placement (11.10) reads the `chart-render-tests.md` sentence
  too. `make lock` moves every dependent's lock for a kit's new version, so a section's own
  lock run is not enough until the pre-commit's.
  Correction: the pre-commit claim above is wrong, and 8b was committed and pushed on it. Its
  last hook passed, but `pre-commit-functional` had failed: `make test` stopped at the VM
  storefront's `test_registry_dispute_authorities.py`, so the suites after it, `make
  test-deployment-packaging` among them, did not run on 8b's tree. The cause is in the tests: a
  fixture's `DisputeEntry.model_dump()` writes the section's new keys as null, which the entry
  refuses as it refuses any null for an omission; a registry serves only the keys its
  recommendation states. 8c's commit corrects the fixtures (the VM and bare-metal registry
  tests and the API-credits buyer's `test_negotiate_cli.py`), and its verification covers both
  sections.

## 8c. Offers take their dispute facts from the authority's entry

Delivers publication of options carrying the entry's rule system, and the window and case
hold from the clause or the entry, in all three storefronts. Implements D17 and D18; "An
option may name its authority's rule system" (`deal-lifecycle`, added), "An option's dispute
window comes from its clause or its authority's entry" and "Registries whose recommendations
for one authority differ are reported" (`settlement-configuration`, both added). Touches
`kit/arkhai-payments` (`settlement_config.py`, `presets.py`, `README.md`),
`kit/settlement-runtime` (`rate_publication.py`), `kit/storefront`
(`dispute_configuration.py`), and the three storefronts' integration tests. Rests on 8b.

- [x] 8c.1 Make a payments clause's `dispute_window_seconds` optional, an explicit null
  meaning unstated as a stored clause may hold it, and refuse a clause stating a case hold
  and no window (D18). Resolve the pair in one function of `kit/arkhai-payments` that the
  once option's builder and `PaymentsRatePresetHelper` both call: the clause's own pair
  where it states a window, else the entry's whole pair, else a refusal naming both places.
  The minimum and delivery-deadline checks run on the resolved pair. Verify, unit, in
  `kit/arkhai-payments/tests/test_settlement_config.py` and `test_presets.py`, each case on
  the once and the recurring path: the clause's window beside an entry's case hold giving an
  unbounded hold; the entry's pair; neither; a case hold alone; an entry's window too short
  for the clause's delivery deadline.
  Done: `option_adjudication` in `settlement_config.py` resolves the pair for the once
  builder and `PaymentsRatePresetHelper`. A window stated nowhere raises
  `DisputeWindowUnstated`, which `kit/settlement-runtime`'s `rate_publication.py` owns beside
  the refusal's code: a type of its own, because a plain `ValueError` on the once path refuses
  the whole candidate as `payload_unbuildable`, where D18 refuses the option alone. Both paths
  report it as `dispute_window_unstated`. Unit: every named case on both paths,
  `make -C kit/arkhai-payments test`, 378 passed.
- [x] 8c.2 Have both paths write the entry's `rule_system` into the option's adjudication
  terms, and omit it where the entry states none (D17). Verify, unit: the name in the
  published terms and in the option's identity on both paths; an option naming none keeping
  its present option id, held as a literal, for a once and a recurring clause;
  `kit/settlement-runtime/tests/unit/test_rate_publication.py`.
  Done, in the same function. The two literal option ids were computed with the code of 8b's
  commit. Unit: `kit/arkhai-payments` as above; `make -C kit/settlement-runtime test`, 323
  passed, the refusal alone on both paths among them.
- [x] 8c.3 Have `RegistryDisputePolicy` warn, naming the authority and the registries, where
  registries' resolved entries for one authority differ, so that it is offered through none;
  a local entry for it settles the difference and nothing is warned (D18). A registry whose
  read failed recommends nothing and is reported as unread, as now, not as differing.
  Verify, unit: `kit/storefront/tests/unit/test_dispute_configuration.py`, each of those, two
  equal recommendations, and an authority only one registry recommends.
  Done: `RegistryDisputePolicy` compares the entries it resolved per registry, so a local entry,
  which resolves to itself everywhere, leaves nothing differing. Unit, `make -C kit/storefront
  test`, 153 passed; `test-before` at 8b's commit fails the warning's test alone.
- [x] 8c.4 Prove publication in the running storefronts, application integration through each
  storefront's typed client: in each of the three `test_registry_dispute_authorities.py`, a
  recommended entry's rule system and window on the listing of a clause stating no window;
  in the VM storefront's `test_publication_loop.py`, a stored clause stating its own window
  keeping it, and a clause with no window under an entry with none refused as publication
  refuses an option today, naming both places; and, in the VM storefront, a deal accepted
  under one name keeping it in its Agreement after the seller's entry names another, the
  storefront servicing it by its Agreement alone (D17, D18).
  Done, application integration through the typed clients, the three
  `test_registry_dispute_authorities.py`, `test_publication_loop.py` and
  `test_restart_recovery.py` passing. `test-before` at 8b's commit, the kits' wheels rebuilt,
  fails the two new publication-loop tests and no other. "A stored clause" is shown as a stored
  listing whose clauses state their window, rederived by a restarted storefront whose entry now
  states another: the VM storefront's rebuild from a listing's persisted clauses
  (`reconcile_settlement_options`) has no caller but its unit tests, so no application test can
  reach it. API credits builds its options through the registry directly, not through the shared
  publication step, so it refuses the option alone in its own `publication_artifacts`, and a
  create left with no option names the reason; one more application integration test shows both.
  A spec delta to `storefront-publication` is added outside the plan: a scenario there gave "the
  per-option refusal covers only a window short of a published deadline" as its reason, which
  D18 makes false; its outcome is unchanged.
- [x] 8c.5 Verify the section: `make -C kit/arkhai-payments test`, `make -C
  kit/settlement-runtime test` and `make -C kit/storefront test` (unit and library
  integration), the three storefronts' suites through `make test-domains` (application
  integration), `make test-deployment-packaging`, whose renders hold both payments examples
  publishing as they did, and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: `e2e_vm_recurring_purchase`, `e2e_bare_metal_recurring_purchase`,
  `e2e_vm_payment_purchase` and `e2e_credits_payment_deal` publish and buy through these
  paths, their clauses stating their own windows; section 8g gives them a rule system.
  Done: `make -C kit/arkhai-payments test` 378 passed, `make -C kit/settlement-runtime test` 323
  and `make -C kit/storefront test` 153 (unit and library integration); the storefronts' suites
  within `make test` (application integration), VM 779 passed and its unit suite 1198, bare metal 808
  and API credits 325, their unit cases included; `make test-deployment-packaging` in the same run; and
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges` passed, each of
  its three hooks by its own closing line, on the tree this section commits but for this note. The
  run covers 8b's code as well. An earlier run failed in the API-credits buyer's suite for the
  cause 8b.4's correction names.
  End-to-end confirmed as written: every scenario's clause states its own window and no entry
  names a rule system, so their options are built as before.
  Fresh-context check: no departure from the design. Taken: the `storefront-publication` scenario
  made false (8c.4), a docstring its test disproved, a stored clause shown over a restarted
  storefront, a docstring claiming more than its test exercises, three module docstrings, the
  kit owning `DisputeWindowUnstated`, and a README wording. Declined: none. It was not run again
  after those fixes.
  Handoff: `openspec/specs/storefront-publication/architecture.md` says any refusal the builder
  raises but a deadline's refuses the whole candidate, and `docs/seller-quickstart.md` that a
  payments clause must state its `dispute_window_seconds`; both are 11.9's to rewrite. A test that
  dumps a `DisputeEntry` into configuration dumps it with `exclude_unset=True`, since the entry
  refuses an explicit null.

## 8d. The buyers' match and display of a rule system

Delivers a buyer that holds an option to the rule system its entry states and always shows
the one an option names. Implements D20; "A buyer accepts an authority only on an exact
identity match" (`deal-lifecycle`, modified) and "Buyers approve explicit compute price and
end terms" (`buyer-orchestration`, modified). Touches `kit/deal-lifecycle` (`terms.py`,
`selection.py`), `kit/arkhai-payments` (`settlement_config.py`, `presets.py`),
`kit/settlement-runtime` (`buyer_terms.py`), and the VM, bare-metal and API-credits buyers.
Rests on 8b.

- [x] 8d.1 Check the rule system where the authority is matched, for a buyer alone: an entry
  stating one admits only an option naming the same, the refusal naming both and none as the
  authority's default; an entry stating none admits any (D20). The check never runs for a
  seller, whose accepted deal keeps the name its Agreement holds whatever its entry says now
  (D17). A buyer reads nothing from its entry's window and case hold, and enforces the
  advertised minimums as before. Verify, unit: D20's table in
  `kit/deal-lifecycle/tests/unit/test_terms.py`, and in `test_selection.py` a refused option
  passed over for an admitted one.
  Done: `AuthorityRequirements` carries the entry's `rule_system`, and `validate_terms` holds a
  buyer's option to it after matching the authority, so `AuthoritySelection` refuses with it
  in every buyer. Unit, `make -C kit/deal-lifecycle test`, 126
  passed: D20's table with a seller admitted throughout, and in `test_selection.py` the other
  name and none passed over for the same name, the entry's window and case hold stated and
  bearing on nothing. `test-before` at 8c's commit fails both files' new tests; in `test_terms.py`
  for the requirement's missing field, in `test_selection.py` by admitting all three options.
- [x] 8d.2 Run it on both occasions in every buyer: when an option is selected and on the
  terms about to be approved, for a local entry and for one accepted from a registry (D20).
  Verify, unit: `kit/arkhai-payments/tests/test_buyer_term_context.py`;
  `domains/vms/buyer/tests/test_recurring_option_selection.py`,
  `domains/bare_metal/buyer/tests/test_recurring_options.py`, and the API-credits buyer's
  `tests/test_settlement_composition.py`, each refusing at selection and at approval.
  Done. Selection takes it from 8d.1 in every buyer. At approval only the API-credits buyer
  matched the authority, in its own code; `PaymentApproval` now does it for all three, given
  the `registry_url` the listing came from beside the run's terms policy, and the function the
  API-credits buyer alone called is removed. A resume whose payment the service already holds
  as approved is not refused, a lost acknowledgement included: `approve` asks the service
  before it refuses, and approves nothing when the service does not say. D20 did not say so and
  now does, as the standing "Payment buyers preserve accepted state" requires. A refused VM
  resume ends its run log `refused` and exits 7.
  Outside the plan: a `buyer-orchestration` requirement, "Payment approval applies the run's
  terms policy", forbade ranking the authority again at approval, which D20 and the
  `deal-lifecycle` delta require; the change's delta now modifies it. And a defect found here:
  a resumed VM settlement resolved its policy with neither the run's recorded waivers nor its
  registries' recommendations, so a resumed waived run was refused at approval; it now has both.
  Unit: `test_buyer_term_context.py`, once and recurring, a local and a recommended entry, and
  the approved, unapproved and unanswered resume; the bare-metal and API-credits tests the task
  names, each a local and a recommended entry; the VM one, a local entry. Each refuses the other
  name and none at selection and at approval. One more runs the API-credits settlement itself
  under a changed entry, refused and, once approved, replayed. Application integration, `test_watchdog_buy.py`:
  a VM purchase whose first approval is lost, resumed under its waiver and the recommendation
  of the listing's registry, a second recommending otherwise: completing when the
  recommendation is unchanged or the approval had been taken, refused when neither holds.
- [x] 8d.3 Add the "Rule system" row to the approval display of all three buyers: the name,
  or "none named; the authority's default applies" (D20). Verify, unit:
  `kit/settlement-runtime/tests/unit/test_buyer_terms.py`, both forms, and one case in each
  buyer's suite over the display it prints.
  Done: `rule_system_row` in `buyer_terms.py` words the row once. `lifecycle_disclosure` carries
  it for the VM and bare-metal buyers; the API-credits buyer adds it to its approval panel and to
  the header `market credits settle` prints before it approves. An API-credits buy run with
  `--yes` shows no approval display, as before, so no row. Unit: `test_buyer_terms.py`, both
  forms; the bare-metal command's printed Agreement; the API-credits panel and header, both
  forms. The VM command's printed row is in `test_watchdog_buy.py` (application integration).
- [x] 8d.4 Verify the section: `make -C kit/deal-lifecycle test`, `make -C
  kit/arkhai-payments test` and `make -C kit/settlement-runtime test` (unit), the buyers'
  suites through `make test-domains` (unit), one application-integration case in
  `domains/vms/storefront/tests/integration/test_watchdog_buy.py` or beside it, the buyer
  buying from the running storefront an option naming the rule system its entry states, and
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: the purchases section 8c names, whose buyers take the recommended rule system
  from section 8g on.
  Done. `pre-commit` passes: `after-functional-change`, `pre-commit-functional` (`make test` in
  827 s) and `pre-commit`, each by its own closing line. Its suites: deal-lifecycle 126,
  arkhai-payments 383, settlement-runtime 324, the VM buyer 360 (1 skipped), the bare-metal
  buyer 90, the API-credits buyer 40, the VM storefront 1198 unit and 784 integration,
  `test_watchdog_buy.py` among them, the bare-metal storefront 808 and the API-credits
  storefront 325. A first run failed on a comment worded as history, now corrected, and on three errors of
  `scripts/tests/test_pack_chart.py`, whose `docker push` to the test's own loopback registry
  failed; that file passed alone afterwards, unchanged, and in the second run.
  The application-integration case is in `test_watchdog_buy.py`: the VM buyer buys from the
  running storefront an option naming its entry's rule system, and refuses one naming another.
  Run at 8c's commit by `test-before` the file's tests fail in the test's own double, which
  takes the `registry_url` this section adds, so that shows less than the kit's tests of 8d.1.
  Two fresh-context checks. The first found eight things, seven fixed: a resume narrowing its
  policy to one registry crashed a buyer that pins two; the standing requirement against
  ranking the authority at approval; an approval whose acknowledgement was lost; the
  API-credits resume; notes that overstated; tests patching imported names; inaccurate
  comments. The second, over the fixed code, found no bug and six things, all fixed: the
  API-credits buyer's payments bound, a test through `settle_api_credit_payment`, D20 and 11.9
  amended, the test's two registries told apart, the remaining patched names, and a refused VM
  resume ending its log. It was not run again over those last fixes.
  End-to-end, confirmed: the purchases section 8c names, whose buyers take the recommended rule
  system from section 8g on.
  Handoff: this section's "Touches" names `settlement_config.py` and `presets.py`, where
  approval's match went into `buyer.py`; the first only lost a function. For 11.9, beside its
  D20 row: `openspec/specs/buyer-orchestration/architecture.md`, whose "Compute terms before
  approval" also says approval reads the waivers alone;
  `openspec/specs/deal-lifecycle/architecture.md` and `openspec/specs/api-credits/architecture.md`,
  which describe the match as identity and params only.
  `kit/deal-lifecycle-buyer/README.md`, "Authority selection", does not mention the rule
  system; section 8f, which changes that package, adds it. `settle --from` has no wait-clock
  seam, so a test of a resume drives `buy --from`.

## 8e. `check-mediation` checks the rule system, in three storefronts

Delivers the rule-system and registry steps of the mediation check and the command in the
bare-metal and API-credits storefronts. Implements D19; "A storefront checks its mediation
configuration from its own container" (`deployment-state`, modified). Touches
`kit/arkhai-mediation` (`access_check.py`, `README.md`), `kit/storefront`
(`dispute_configuration.py`), the three storefronts' `cli.py`, and the comment of
`helm/charts/storefront/templates/tests/mediation-check-test.yaml`, whose pod runs the
command unchanged. Rests on 8a's reader and 8b's entry.

- [x] 8e.1 Extend the kit's one check: after the authenticated read, read the public
  description and compare it with the rule system the storefront's options under the
  authority name, failing at `rule_system` with the name and the default its cases would
  take, or passing with the rule system a case takes and whether it holds the mechanical
  rules (D19). The kit takes what the storefront offers from its caller, as it takes its
  credentials: the entry, that the authority is not offered, or the registry that could not
  be read, which fails at `registry`; `kit/arkhai-mediation` imports no storefront kit.
  Verify, unit: `tests/unit/test_access_check.py`, each scenario of the requirement and that
  no outcome carries the token; library integration: `tests/integration/test_access_check_tls.py`.
  Done: `check_mediation_access` takes the caller's `offered_entry`, awaited once the
  authenticated read has succeeded, and reads the public description only where it answers an
  entry. `RegistriesUnread`, which it raises for a registry it could not read, is in
  `kit/deal-lifecycle`'s `configuration.py`, which both kits already rest on, beyond the files
  this section names. The description is held to the entry's authority, `params` included,
  which a credential does not state. The kit's `MediationContractFake` now serves the published
  description at its root. A description of another authority than the entry names fails at
  `configuration`, which D19 and the requirement did not say and now do. Unit and library
  integration, `make -C kit/arkhai-mediation test`, 186 passed: `test_access_check.py`, a name
  held with and without mechanical rules, none, one not held, not offered, an unread registry,
  an unreadable configuration, a description of another authority, one outside the contract
  and one refused, and no token in an outcome of each step; `test_access_check_tls.py`, both
  reads verified under the credential's CA bundle against a real TLS listener.
- [x] 8e.2 Give `kit/storefront` the caller's side once, for the three storefronts: the entry
  `RegistryDisputePolicy` resolves for an authority as the running storefront resolves it,
  no registry read where a local entry settles it, a registry unread where one it needs
  failed, and not offered where none names the authority or registries differ over it (D18,
  D19). Verify, unit: `kit/storefront/tests/unit/test_dispute_configuration.py`.
  Done: `offered_entry(config, authority, client_factory)` in `dispute_configuration.py`, over a
  policy of its own that `refresh` resolves as at startup. A registry that was read and does not
  recommend the authority, or two that recommend it differently, settle it as not offered
  whatever an unread one would say, since a shared listing offers only what every registry
  recommends alike; the unread one is reported only where it decides. A registry recommending
  an entry the storefront cannot read, for any authority, is reported as unread too, since it
  refuses the storefront's startup; the requirement gains that scenario. A local entry settles
  the check without reading it, so the check passes where the server would still refuse to
  start. Unit, `make -C kit/storefront test`, 169 passed.
- [x] 8e.3 Wire the command in the VM, bare-metal and API-credits storefronts, each a thin
  command reading its registries through the client factory its publication uses, its help
  naming the new steps and what it contacts (D19). Verify, unit, through each command
  module's factories: `domains/vms/storefront/tests/unit/cli/test_check_mediation.py` and
  its twins `domains/bare_metal/storefront/tests/test_check_mediation_cli.py` and
  `domains/apicredits/storefront/tests/unit/test_cli_check_mediation.py`, a success, each
  new step's failure and exit code; static configuration: the VM chart's render test, the
  check pod carrying the identity credential and registry settings the registry read needs.
  Done: each `cli.py` gives the kit's function its credentials, its entry through `offered_entry`,
  and its registries through the client publication builds, signed with the storefront's own
  credential; the VM and API-credits `publication_service.py` give that client a function
  taking the signer. The API-credits command reads no registry where `enable_registry_discovery`
  is off, as its server does. Unit: the VM file, the API-credits twin and the
  bare-metal twin, each a success, `rule_system` and exit codes, the bare-metal one over the
  real configuration files, and showing that a check whose own entry settles the authority
  loads no database or runtime module. Library integration, beyond the plan,
  `tests/integration/test_check_mediation_registry.py` in each: the real registry client, built
  from the configuration, against a port that refuses it, failing at `registry`, and one with
  no pin, failing at `configuration`. No test here reads a registry that answers. Static
  configuration, `helm/scripts/test-render.sh`: the check pod carries the identity credential
  its configuration names and every registry with its pin. Beyond the plan's files:
  `docs/guidance/repository/chart-render-tests.md` says so.
- [x] 8e.4 Verify the section: `make -C kit/arkhai-mediation test`, `make -C kit/storefront
  test`, the storefronts' suites through `make test-domains`, `make
  test-deployment-packaging`, and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: no pipeline scenario runs the command. The local Helm release's
  mediation-check pod does, against the double, which serves a description from section 8g.
  Done: `change-workflow run pre-commit` passes, its three hooks each by its own closing line, over
  every suite (`make test`, 803.0 s). Unit and library integration: the mediation kit 186 passed,
  `kit/storefront` 169, `kit/deal-lifecycle` 126. The VM storefront's unit suite 1202 passed and
  1 skipped, its integration suite 786; the bare-metal storefront's 817; the API-credits
  storefront's 335. `make test-deployment-packaging` ran in it. A first run failed. The table of internal dependencies in
  `docs/guidance/repository/published-packages.md` lacked the API-credits storefront's new
  `arkhai-kit-deal-lifecycle`, and is corrected. Three set-up errors in
  `scripts/tests/test_pack_chart.py`, whose `docker push` to its own loopback registry failed, did
  not recur when `make test-release-tooling` ran alone, nor in the second full run; section 8d
  met the same, and their cause is not known.
  At this section's starting commit the VM command's test file fails as it is collected, the
  kit's fake having no description there, which shows less than a failing assertion.
  Fresh-context check: nine findings, all taken. A registry's malformed recommendation was blamed
  on the storefront's own configuration, and is now a `registry` failure naming the registry; a
  description of another authority failed at `transport`, and now at `configuration`; three
  evidence claims were narrowed; the cases opening a real socket moved to integration; a false
  comment, the API-credits twin's repetition and the 11.9 row for `docs/development/TESTING.md`
  were corrected. It was not run again over those fixes.
  End-to-end, confirmed: no pipeline scenario runs the command. The local Helm release's
  mediation-check pod does, against the double, which serves no description until section 8g, so
  between this section and that one the check cannot read one and the pod fails.
  Handoff: `check_mediation_access(credentials, offered_entry, origin)` takes the entry second,
  and section 8g's double must answer `GET /` without a token. A test replacing a client class in
  the module that builds it needs that module to import the package, not the class, which is why
  the two publication services read `multi_registry_client.MultiRegistryClient`.

## 8f. One packaging of an evidence item

Delivers one function packaging an evidence item, and an append naming the party that
produced it. Implements D21's kit half; "An evidence item names the party that produced it"
(`deal-lifecycle`, added). Touches `kit/arkhai-mediation` (`adapter.py`, `README.md`),
`kit/deal-lifecycle` (`adapters.py`), `kit/deal-servicing` (`watch.py`) and
`kit/deal-lifecycle-buyer` (`lifecycle.py`, `examples/first_use.py`).

- [x] 8f.1 Add the function to `kit/arkhai-mediation`: an envelope from a kind, a producer
  identity, an instant and exact bytes, its hash over those bytes (D21). Verify, unit: the
  envelope of a market evidence item equal to the one `build_append` makes today, and one of
  kind `arkhai.payments.signed-snapshot.v1` over given bytes.
  Done: `evidence_item(kind, producer=, at=, body=)` in the new
  `kit/arkhai-mediation/src/market_arkhai_mediation/evidence.py`, beside `MARKET_EVIDENCE`, the
  kind of an item whose bytes are a deal-lifecycle `EvidenceItem`. Unit, `tests/unit/test_evidence.py`:
  the market evidence envelope against the literal `build_append` gave at this section's starting
  commit, and a signed-snapshot envelope over given bytes, each held to the published schema. The
  second test's bytes are a stand-in, not a payments-signed snapshot, which section 8h attaches.
- [x] 8f.2 Have `build_append`, and the protocol declaring it, take the producer from the
  caller and package through 8f.1; `build_answer` and the seller's watch pass the
  Agreement's seller, and the buyer's lifecycle the Agreement's buyer, refusing before
  anything is sent where the deal names none (D21). Verify, library integration:
  `kit/arkhai-mediation/tests/integration/test_adapter.py` and `test_semantic_filing.py`,
  `kit/deal-servicing/tests/integration/test_watch_and_seller.py`, and the buyer lifecycle
  kit's integration suite, a buyer's append naming the buyer, which fails before the fix
  (`change-workflow run test-before`).
  Done: `build_append(case_ref, items, *, producer)` in the adapter and in `DisputeAdapter`, the
  producer keyword-only. `build_answer` states its signer, which it already holds to the
  Agreement's seller; the watch states the `seller` of the deal's `DeliveryRecord`, which both
  storefronts register from the Agreement; the buyer's lifecycle states `BuyerDeal.buyer`, and
  answers a rejection where there is none, before the adapter is asked for anything.
  Library integration: `test_semantic_filing.py`, the buyer's append and then the seller's contest,
  each through the adapter to the contract fake, whose record holds for each the producer its
  packager stated; `test_watch_and_seller.py`, the watch stating the deal's seller; the respondent's
  contest in `test_respondent.py`, beyond the plan; and the buyer kit's new
  `tests/integration/test_append.py`, over its real evidence store and a double of the dispute
  adapter. `test_adapter.py` needed no change: its appends are the published vector's payloads.
  At this section's starting commit both tests of `test_append.py` fail on their assertions, the
  append naming no producer and the deal without a buyer accepted; `test_semantic_filing.py` and
  `test_watch_and_seller.py` fail by the missing parameter, which shows less. The assertion in
  `test_respondent.py` guards what was already true there, a seller's contest naming the seller. No test composes the buyer's lifecycle with the mediation
  adapter itself: each half is shown against the interface between them.
  Versions: `kit/deal-servicing` 0.6.1 and `kit/deal-lifecycle-buyer` 0.4.1; the mediation and
  deal-lifecycle kits had taken this change's bump. Both domains' buyers and storefronts raise
  their bounds, since either consumer kit at its earlier version calls `build_append` without a
  producer. Beyond the plan's files: the READMEs of `kit/deal-servicing` and
  `kit/deal-lifecycle-buyer`, the second also saying how authority selection reads an entry's rule
  system, which section 8d left to this one.
- [x] 8f.3 Verify the section: `make -C kit/<kit> test` for the four kits (unit and library
  integration), the storefronts' and buyers' suites through `make test-domains`, and
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: `e2e_vm_rate_dispute` and `e2e_bare_metal_rate_dispute`, whose contested rows
  hold the storefront's appended contest to its seller.
  Done: `change-workflow run pre-commit` passes, its three hooks each by its own closing line, over
  every suite. Unit and library integration: the mediation kit 189 passed, `kit/deal-lifecycle` 126,
  `kit/deal-servicing` 242, `kit/deal-lifecycle-buyer` 67. In `make test-domains`, the VM storefront's
  unit suite 1202 passed and 1 skipped and its integration suite 786, the bare-metal storefront's
  817, the VM buyer's 360 passed and 1 skipped, the bare-metal buyer's 90. The buyer kit's
  `examples/first_use.py`, which no target runs, passed by hand.
  Fresh-context check: no bug, no caller missed, no departure from D21. Taken: the protocol's
  documentation string called the producer the party whose evidence the items are, where a seller's
  contest also exports what the buyer signed; the mediation test had the seller contest with the
  buyer's own item; two evidence claims were narrowed. Declined: a minor version for
  `kit/deal-lifecycle-buyer`, as refusing a deal without a buyer corrects a defect and the
  incompatible interface is `DisputeAdapter`, in a package that took its minor version; and a
  stricter double in `test_append.py`, whose default is what lets the test fail on its assertion
  before the fix. It was not run again over these wording and test edits.
  End-to-end, confirmed: `test_contested_evidence.py` in `e2e_vm_rate_dispute` and in
  `e2e_bare_metal_rate_dispute`, whose `assert_contested_evidence` holds the storefront's contest to
  the Agreement's seller. That was so before this section too: no scenario appends a buyer's
  evidence, so none exercises the corrected producer.
  Handoff: section 8h packages the buyer's filing with `evidence_item`, passing
  `canonical_json(item)` and `MARKET_EVIDENCE` for the watchdog's observation and the signed
  object's canonical JSON for the snapshot. The producer is an `Identity`, where the harness's
  `market_evidence` takes a mapping.

## 8g. The double's adjudicator and description, and the lanes' rule system

Delivers a mediation double that rules as an adjudicator and serves its rule systems, and
lanes whose every hosted deal names one. Implements D23's double and lanes; "Lanes run a
mediation double that answers from programmed rules" (`test-compatibility`, modified).
Touches `tools/mediation-lane-double` (`app.py`, `service.py`, `authority.py`, `settings.py`,
`fixtures/authority.toml`, `README.md`), `tools/lane-double-controls` (`models.py`),
`dev-env/registry/config-payments-lane.env` and `helm/local-values.yaml`.

- [x] 8g.1 Let a programmed ruling state basis `adjudicator` with the adjudicator's id and
  key, recorded on the ruled entry; refuse at install one lacking either, and one of another
  basis stating them (D23). Verify, unit: `tools/lane-double-controls/tests/unit/test_models.py`;
  application integration through the typed controls and the mediation client:
  `tools/mediation-lane-double/tests/integration/test_rulings.py` and `test_controls.py`.
  Done: `Ruling.adjudicator`, the contract's `AdjudicatorIdentity`, stated with basis
  `adjudicator` and with no other. The double puts it on both ruled entries a ruling can write, the
  one recording it and the one attesting its effects where the case stays open; the contract's
  closed entry states the basis alone. The refusal is the model's, so the typed client cannot send
  such a rule either: `test_controls.py` posts it as raw JSON and finds `422` and nothing
  installed. Unit, `test_models.py`: every mismatch and malformed identity, 10 cases failing at this section's starting commit.
  Application integration: a rule's ruling and a decision's, each read back through the mediation
  client, which verifies every entry.
- [x] 8g.2 State the double's rule systems and default in `fixtures/authority.toml` and serve
  the public description at its root from its configuration: a default whose chain is empty,
  as the packaged one's is, and a named one whose chain holds the mechanical rules with
  revisions, then `contested-payer-end`, taking `delivery_end` and `effects` (D23). The
  double still rules only what a scenario programs, and its README says the chains describe
  and rule nothing. Verify, application integration: the kit's client describing the double,
  the vendored schema admitting it; `check_mediation_access` passing against it for the named
  rule system and failing at `rule_system` for one it does not hold.
  Done: the named rule system is `mechanical-and-contested`. The fixture states what an authority
  chooses — contact, default, rule systems, advertisement — and `authority.py` writes the fields
  for which the contract admits one value, holding the whole to the published `Description` at
  start and refusing a default the fixture does not list, which the schema cannot say.
  `settings.py` needed no change. Application integration, the new
  `tests/integration/test_description.py`: the kit's client, any caller or none, and the access
  check's two outcomes; unit, `tests/unit/test_fixtures.py`, the two refusals. The suite's
  authority takes the suite's loopback origin, since a client refuses a description of another
  authority than it pins.
- [x] 8g.3 Name that rule system in the recommendation every lane's registries and the local
  Helm release's registry serve (D23). Verify, static configuration: the recommendation held
  equal to the fixture, the name among its rule systems, by
  `tools/mediation-lane-double/tests/unit/test_lane_profile.py`,
  `scripts/tests/test_committed_stack_values.py` and
  `scripts/tests/test_change_build_and_helm_targets.py`.
  Done. Static configuration: `test_committed_stack_values.py` holds the lanes' registry profile
  equal to the fixture, naming the one rule system it holds beside its default;
  `test_change_build_and_helm_targets.py` holds the Helm values equal to that profile; and
  `test_lane_profile.py` holds the named rule system to a chain of the mechanical rules with
  revisions, then `contested-payer-end`, over both dispute types. Beyond the plan,
  `helm/tests/test_release_topology.py` already held the rendered release's recommendation to the
  fixture, and now expects the rule system in it.
- [x] 8g.4 Verify the section: `make test-lane-double-controls` and `make
  test-mediation-lane-double` (unit and application integration), `make
  test-deployment-packaging`, and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: every scenario settling through `arkhai.payments.v1` carries the term from
  registry to Agreement — the VM and bare-metal purchase, servicing, watchdog and dispute
  scenarios, `e2e_vm_payment_deal`, `e2e_bare_metal_payment_deal` and
  `e2e_credits_payment_deal`; the Helm release's mediation-check pod reads the double's
  description.
  Done, within the pre-commit run, whose three hooks each passed: controls 190; mediation double
  129, unit and application integration; `make test-deployment-packaging`, the scripts' tests
  1,928 and the chart's 203 with its lint and render assertions. Tests against this section's
  starting commit fail as they should: `test_models.py` 10, `test_fixtures.py` 2,
  `test_change_build_and_helm_targets.py` 1. The end-to-end line stands as planned; no lane has
  run on it here.
  Fresh-context check: no functional defect and no departure from D23. Taken: the consumers'
  lower bounds raised to the versions they use, notes and docstrings that claimed more than their
  tests, wording that called every programmed decision an operator's, and duplicated refusal
  cases cut. Declined: moving
  `test_the_local_release_recommends_the_mediation_double_as_every_lane_does` out of the file the
  plan names.
  Handoff: `lane-double-controls` and `mediation-lane-double` are 0.4.0. A lane's Agreement names
  `mechanical-and-contested`; a rule that rules as its second adjudicator states
  `adjudicator = {id, key}`, read from the double's description at `GET /` rather than copied.
  A version-bumped internal package needs its wheel built (`make dist-<package>`) before a
  consumer's suite resolves it.
  Triage of review 67, C1: the double refuses a `delivery_end` whose end its time has not
  reached, `400 invalid_request` with nothing kept under the key (D24); 8i's note on that
  triage gives the fix whole.

## 8h. Who ruled, and the stop's snapshot, in the shared assertions and lane rows

Delivers ruling assertions that state who ruled, and the contested evidence row filing the
payments-signed snapshot of the buyer's own stop. Implements D6's basis, D21's harness half
and D23's "Who ruled"; the lane half of "Rate deals and dispute filings are verified live
against a prepared topology" (`test-compatibility`, modified). Touches, in `e2e-tests`,
`tests/e2e/roles/helpers/producer_assertions.py`, `rate_dispute_stages.py`, `mediation.py`
and `recurring_purchase_stages.py`, their unit tests, and `README.md`, "Rate-deal disputes".
Rests on 8f and 8g.

- [x] 8h.1 Have `assert_contested_case_ruled` and `assert_payer_stopped_case_ruled` take the
  expected basis from their caller, with the adjudicator's id where it is `adjudicator`, and
  compare both with the ruled entry (D23). Verify, unit:
  `tests/unit/test_producer_dispute_assertions.py`, each assertion failing on the other
  basis and on another adjudicator's id.
  Done. `basis` has no default, so no caller leaves it unsaid; `adjudicator` is compared as
  absent where the caller names none. The closed entry states the basis alone, as the contract
  gives it, and is held to that basis. Unit: for each of the two assertions, an operator's ruling,
  an adjudicator's, another adjudicator's, and one naming an adjudicator the caller did not,
  each failing where the caller expects otherwise.
- [x] 8h.2 Program the contested case's and the contested evidence's lane rulings as
  `contested-payer-end`'s, in both compute domains, their effects in D6's order; the rows
  modelling a person's decision, the seller that never files among them, keep `operator`
  (D6, D23). The stages' names and prose say who rules. Verify, unit:
  `tests/unit/test_dispute_coverage.py` and the assertions' cases.
  Done. One function, `contested_payer_end_ruling`, builds both rulings, and the stages take the
  adjudicator's id and key from the double's description under the Agreement's own rule system, so
  a deal whose rule system holds no such adjudicator fails there. The seller that never files
  keeps `operator`; the lost filing answer, `payee_filed`. Correction: `test_dispute_coverage.py`
  holds dispute-window settings, not rulings; the two rulings' effects and their order are held
  by a new unit file, `tests/unit/test_rate_dispute_rulings.py`.
  Outside the plan: the permanent requirement "A dispute on a running rate deal is qualified in
  both compute lanes" had an operator ruling the contested case, which D23 changes, and no delta
  covered it; the change's `test-compatibility` delta now modifies it, and 11.9's D23 line names
  the passage of `docs/development/TESTING.md` that says the same.
- [x] 8h.3 Attach the stop's signed snapshot to the buyer's filing in the contested evidence
  stages: read as the payments client verified it, its bytes the JCS of the whole signed
  object, its producer the payments service's identity and its time `observedAt`, packaged
  by 8f.1's function, as the watchdog's observation now is; the harness's own
  `market_evidence` is deleted (D21). Have `assert_contested_evidence` expect both items on
  the buyer's entry and claim nothing of the snapshot but that it was filed. Verify, unit:
  `tests/unit/test_mediation_helper.py`, the packaged bytes parsing back to a signed snapshot
  that `verify_snapshot` accepts; `test_producer_dispute_assertions.py`, a missing and an
  altered snapshot failing.
  Done. `verified_snapshot` reads and verifies as the payer does, and the purchase's own mandate
  stage now uses it too; that read is the lanes' to show. The filed object keeps exactly the
  fields the service sent. Unit: the bytes a filing sends, taken from its request, parse to a
  signed object that verifies, over the payments kit's engine and a signature of its fixture's; a
  missing snapshot, one altered in a part, its instant or its issuer, and bytes failing their hash
  each fail the assertion. The live contested evidence module files through the same function
  from this section; its ruling stages still expect `operator`, until 8i.3.
- [x] 8h.4 Verify the section: `make test-e2e-unit` (unit) and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: `e2e_vm_rate_dispute` and `e2e_bare_metal_rate_dispute`, the contested case,
  the contested evidence and the seller that never files in each.
  Done. `make test-e2e-unit`: 1926 passed, 1 skipped, then 8 passed. The three hooks of the
  pre-commit run each passed, exit 0: the relock, the packaging check with `make test`, and the
  repository's checks. No lane has run on this commit: the rulings as the lanes make them are
  validation's to show.
  `test-before` at 8g's commit: `test_producer_dispute_assertions.py` and
  `test_rate_dispute_rulings.py` fail as they are collected, importing names only this section
  adds, which shows less than a failing case would; `test_mediation_helper.py` fails 5 of its 40.
  End-to-end confirmed as planned, with one row beside it: `test_lost_filing_answer.py` in the
  VM lane, whose stages state its basis.
  The fresh-context check found no functional defect on the lanes' normal path. Taken: the
  permanent requirement no delta covered; an evidence note naming the wrong basis for the lost
  filing answer; both lane markers' and the README's text of the contested evidence; stale live
  docstrings; the contested case resolving its adjudicator before it sets the deal's ending; the
  reason beside the double's version floor; a helper renamed `kept_evidence`; and two notes
  narrowed to what their tests show. Left to 8i.4: the README's input of the live contested
  evidence. None was declined. It was not run again after these fixes, which were small.
  Handoff to 8i: `mediation.py` has `CONTESTED_PAYER_END`, `agreement_rule_system` and
  `adjudicator_of`; both live ruling stages still pass `basis="operator"`. A stage writes each
  state field itself: `test_recurring_purchase_stages.py` reads the hand-offs from the stages'
  source, so a field a helper writes reads as produced by none.

## 8i. The live modules establish their rule system

Delivers live modules that buy only once the authority is shown to hold the rule system
their case needs, and that hold their deal to it. Implements D2's topology, D5, D6 and D23's
"The live modules' prerequisites"; the live half of "Rate deals and dispute filings are
verified live against a prepared topology" (`test-compatibility`, modified). Touches, in
`e2e-tests`, `tests/e2e/roles/helpers/live_stages.py`, the eight modules under
`tests/e2e/roles/scenarios/vms/live/` that file, `tests/unit/test_live_verification.py`,
`pyproject.toml`'s marker descriptions and `README.md`, "Live verification". Rests on 8a, 8b
and 8h.

- [x] 8i.1 Before its holds and anything it buys, have each module that files read the rule
  system the buyer's registry recommends for the run's authority and the authority's
  description, and skip as blocked, naming what is missing, unless the authority holds that
  rule system with what D23's table gives the module: `test_seller_filing.py`,
  `test_undelivered.py` and `test_setup_alone_held.py`, the mechanical rules;
  `test_earlier_evidence.py` and `test_site_end_unheard.py`, those with revisions;
  `test_buyer_contested_case.py` and `test_contested_evidence.py`, `contested-payer-end`;
  `test_paid_out_case.py`, the rule system held and nothing of its chain, beside its short
  filing window (D23). A registry recommending no rule system is such a requirement unmet.
  It replaces 8a.4's reading of the default. Verify, unit: `test_live_verification.py`, each
  requirement met, unmet, and the recommendation naming a rule system the authority lacks.
  Done. Each module declares its need as `RULE_SYSTEM_NEED`, and one fixture, `rule_system`,
  reads the recommendation and the description; it replaces 8a.4's fixture and requirement. A
  need also asks that the rule system accept `delivery_end`, since a claim of a type it does not
  accept goes to the authority's default. Unit: over descriptions served to the kit's client, each
  need met and unmet, none recommended, a name the authority lacks, a description the vendored
  schema refuses, and any other failure of the read raised; the registry's recommendation read
  and the skip; each module's declaration held to D23's table; and, in
  `test_scenario_cleanup_order.py`, the fixture ahead of every hold. The fixture's own reads of
  a registry and an authority run only on a live topology.
- [x] 8i.2 Once the deal is bought, have each of those modules assert, beside its authority
  check, that the Agreement names that rule system; a deal naming another or none fails the
  observations that rest on it rather than leaving them unproven (D23). Verify, unit: the
  same file, each case.
  Done. The check stands in the first live stage each module runs after its purchase's shared
  stages, but for two: the contested evidence's follows its two watchdog stages, and the paid-out
  case's the buyer's own stop, neither of which files. Unit: each of the five checking stages,
  called on a deal naming another rule system or none, fails before it uses any collaborator,
  and goes on where the deal names the recommended one; and every module declares one ahead of each stage that files, contests or rules.
- [x] 8i.3 Have the two contested modules' ruling stages expect basis `adjudicator` and
  `contested-payer-end`, name what they wait for as the adjudicator's ruling in their stages,
  logged observations and unproven reasons, and file through 8h.3's stages (D6, D21). A case
  ruled with another basis, or by another adjudicator, fails. Verify, unit: the same file,
  the outcomes with no ruling, an adjudicator's and an operator's.
  Done. Each ruling stage's comparison is a function of its own, so a unit test gives it a
  ruling by the adjudicator, by an operator and by another adjudicator, the record's entries
  written by hand and the payments snapshot the payments kit's engine's: made, failed, failed, the module's other observations standing. The two
  observations are logged as "the adjudicator's ruling" and "the adjudicator's ruling on a
  payer-stopped part".
  Outside the plan: the contested case's buyer files only once the first period has ended on the
  runner's clock too, which stamps its claim. A clock trailing the authority's could have claimed
  an end inside that period, whose stop would leave nothing to reverse, and the adjudicator
  declines such a case. Unit: the stage reaches the period's end before it claims or files.
  Superseded by the triage of review 67, C1 (below, after 8i.5): the claim's end is the later of
  the runner's clock and the first period's end, and no stage waits for a clock to pass another's.
- [x] 8i.4 Rewrite the requirements in `README.md`, "Live verification", per compute domain:
  the rule system the registry recommends and the authority holds, its chain and accepted
  dispute types, the two rulings of `contested-payer-end` in D6's order and that it exists
  only in the authority's test and mock modes, and the attached snapshot; retire the ruling
  policy and `automatic_rulings`. The marker descriptions in `pyproject.toml` follow (D2, D6,
  D23). Verify: `make check-doc-citations
  CHANGE=qualify-per-period-bare-metal-and-setup-charges`, and `git grep` finding
  `automatic_rulings` only in archived changes, `docs/attachments/`, this change's own
  documents and `openspec/specs/deal-lifecycle/architecture.md`, which 11.9 rewrites.
  Done. `make check-doc-citations` passes. `git grep` finds `automatic_rulings` in one place more,
  `kit/arkhai-mediation/tests/unit/test_advertisement.py`, whose case is that a description
  carrying the retired member is refused, and which stays. The bare-metal modules file nothing,
  and their requirements say they need no rule system.
- [x] 8i.5 Verify the section: `make test-e2e-unit` (unit), each live module collected and
  skipping as blocked where the run names no live target, and `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: none in a lane; `e2e_vm_live_dispute` and `e2e_vm_live_rate_servicing` are the
  coordinator's (section 9), and their lane twins `e2e_vm_rate_dispute` and
  `e2e_vm_rate_servicing` run the shared stages.
  Done. `make test-e2e-unit`: 1991 passed, 1 skipped, then 8 passed. The three hooks of the
  pre-commit run each passed, exit 0. With no profile the two markers collect 401 tests and every
  one skips naming the missing setting, `PROVISIONING.API_URL not configured`, the plain skip of
  the VM lane's host registration that 3.1 records, so no new prerequisite ran.
  `test-before` at 8h's commit: `test_live_verification.py` fails as it is collected, importing
  names only this section adds, which shows less than a failing case would;
  `test_scenario_cleanup_order.py` fails its order check for the eight filing modules, and
  `test_mediation_helper.py` its four new or changed cases.
  End-to-end confirmed as planned: nothing of this section runs in a lane, and no run has yet
  shown these modules against a live authority.
  The fresh-context check found no functional defect. Taken: the prerequisite comments of all
  eight modules, two naming a check that no longer exists; a test of who rules that accepted an
  unrelated failure; tests of the recommendation's read and skip and of the contested case's wait;
  the paid-out case's reason where the description is refused; the README's row for that wait; and
  four overstated notes. Declined: naming the filing stages in the order test otherwise than by the
  words of their class names, since a stage's name is what the modules declare it by. It was not
  run again after these fixes, which were small.
  Handoff to 8j: the two observations' names, above. To section 9: the two contested modules need
  the authority in its test or mock mode, where the adjudicator exists. To 11.9:
  `docs/development/TESTING.md`, "Live verification", still says a topology's ruling policy rules
  the contested case and that an authority advertises mechanical revisions, and lists a ruling
  policy among a module's requirements; the permanent requirement "Each live verification scenario
  states its topology requirements" still speaks of a ruling policy, which no module here needs.
  Triage of review 67, C1 and C2, after the section. The coordinator reported that the
  dispute authority refuses a `delivery_end` whose end is later than its own clock with the
  answer a malformed filing gets, and files the identical request once its clock has passed it.
  D24 is the design.
  C1: `MediationAdapter` sends a claim whatever the filer's clock reads and answers that refusal
  pending within `CLAIM_RESEND_SECONDS`, 300, of the claimed end; the double refuses the same;
  LC08, LCE09 and LPO09 send the buyer's filing, LS09 and LV09 repeat the storefront's
  interruption, and LSE09 reruns `market end`, each under its one key until answered, within
  POLL_BOUND_SECONDS. LC08 no longer waits for the first period's end on the runner's clock, and
  LCE08 no longer orders the runner's clock and the payment authority's, asserting only that the
  claimed end is not the payer's, since respondent discovery contests every other end; the shared
  evidence assertion no longer orders the storefront's availability and the claimed end; the
  README's row for LC08's wait is gone.
  C2: the README's "Live verification" says the ruling's `reverse` is of what the part still
  holds after its stop and that stop's reversal.
  Library integration: `kit/arkhai-mediation` 198 passed, mypy clean, its new cases a claim ahead
  of the filer's clock, one pending until the authority's clock reaches it under one key and one
  case, the five minutes' bounds, and other refusals final; `kit/deal-servicing` 243 passed, a
  storefront's repeated end sending its one filing, the end unchanged; `kit/deal-lifecycle-buyer`
  68, a repeated surrender sending its one pending filing until accepted. Application integration:
  `make test-mediation-lane-double` 130 passed. Unit: `make test-e2e-unit` 1997 passed, 1 skipped,
  then 8 passed. The suites of what installs the kit: the VM
  storefront 1202 unit (1 skipped) and 786 integration, the VM buyer 360 (1 skipped); the
  bare-metal storefront 817 and buyer 90; the API-credits storefront 335 and buyer 40.
  `test-before` at 8j's commit: the mediation kit's file fails four cases, and the servicing kit's
  its one, each answered rejected where pending or accepted is expected. The double's fails on
  its fixture's new argument and `test_live_verification.py` as it is collected, which show less.
  No lane meets the refusal: a lane's parties share one clock. No live run has shown it.
  Fresh-context check: no functional defect in the adapter, the double or the resending. Taken:
  LCE08's and the shared evidence assertion's orders of two parties' clocks, neither of which the
  contest needs; D24 and the proposal saying the five minutes' limit and what it still loses; the
  buyer quickstart named in 11.9; the claim that every filing stage resends, true of those filing
  an end just passed; the proposal's `deal-lifecycle` line; tests of a repeated surrender and of
  the harness's repeated filing; an unowned row for the real-provisioning lane's clock
  requirement. Declined: a stage test of LC08's use of `contested_claim_end`, which would restate
  the stage over fakes; and moving the two tests' refusing authority onto the kit's published
  fixture, whose interface the producer's behaviour does not require to grow. The check was not
  run again after these fixes, which touch assertions, their tests and text.
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges`:
  `after-functional-change`, `pre-commit-functional` (packaging, then `make test` in 827.7 s) and
  `pre-commit` each passed by its own closing line, over these fixes, 8g's and 8j's. A first run
  failed on two docstrings worded as history, corrected, and on `test_pack_chart.py`'s
  `docker push` (8j's note).

## 8j. The minimum commits recorded

Records the commit the coordinator runs from. Implements D2's minimum commits, superseding
8.1's. Touches `design.md`, "Evidence requirements".

- [x] 8j.1 Give every row of the evidence requirements table but D7's the commit of section
  8i, the first that holds every module, the shared stages they run and the product code they
  exercise in the form the table needs, and correct a row's observation name where 8i changed
  what its module logs (D2). A later commit changing any of those, a triage fix among them,
  moves every row, and that commit or the next records it. Verify: the commit is an ancestor
  of `HEAD` and holds each module's path, and `git diff <commit> HEAD` touches no product or
  harness code.
  Done. Fifteen rows take `13568c555`, section 8i's commit, and the two contested rulings are
  named as their modules log them, "the adjudicator's ruling" and "the adjudicator's ruling on a
  payer-stopped part"; the paragraph above the table names the commit and why. Checked: the commit is an
  ancestor of `HEAD` and holds each of the twelve modules; this section changes this change's own
  documents alone; and each module's declared observations are its rows' names.
- [x] 8j.2 Verify the section: `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end: none; the section
  records the requirements the coordinator's run reads.
  Done. The run's changed paths are all inert, so it ran `pre-commit` alone: passed, exit 0.
  End-to-end confirmed: none.
  The fresh-context check found the commit, the modules and the rows right. Taken: the reason the
  design gave for the commit, true only of a buyer from before this change; its definition of a
  minimum commit, which spoke of the module alone; a note claiming more of the paragraph than it
  says; and a correction beside 6's note naming the rows by their old names.
  Handoff to section 9: the coordinator runs from `13568c555` or later. A commit after it that
  changes a live module, a shared stage or the product code they exercise, a triage fix among
  them, moves every row.
  Superseded by the triage of review 67: its fix commit, `8cf1ea0e0`, changes the live stages and
  the mediation kit, so all fifteen rows take it, and the coordinator runs from it or later, its
  storefronts and buyers built from it too.
  Triage of validation 69, its observation A1, after the section: `scripts/tests/test_pack_chart.py`
  drew a free port that Docker may refuse to publish, Windows reserving ranges of them under
  WSL, and dropped Docker's message. It draws another port, five times at most, when Docker says
  the port is not available, and a failed Docker command carries its message. Tooling unit tests:
  the draw repeated on that answer, not on another, and its bound. The file holds its own fixture,
  so `test-before` passes at 8j's commit and shows nothing. The file passed in some 20 runs of 23;
  the other three failed at `docker push`, whose message names WSL's interop starting Docker
  Desktop's Windows credential program. That is the cause 8d.4 and 8e.4 could not name, and stays
  the unowned row in `openspec/changes/README.md`, narrowed to it.

## 9. The coordinator's live evidence

Replanned against the reviewed design for rule systems (D5–D7, D17–D24).

Records D2's evidence, D6's ruling and D7's mechanical-remedy evidence. Implements D2,
D6, D7 and D9, and the live half of `test-compatibility`'s modified "Rate deals and
dispute filings are verified live against a prepared topology". Touches
`docs/attachments/qualify-per-period-bare-metal-and-setup-charges/`, which the
coordinator writes, and the design's evidence requirements table.

- [x] 9.1 The coordinator prepares a topology meeting the README's requirements, runs
  the modules of the evidence requirements table at or after their minimum commits,
  and writes `live-verification.md` in
  `docs/attachments/qualify-per-period-bare-metal-and-setup-charges/`:
  a sanitized summary naming no host, project or path, the commit it ran, and each
  observation made, failed or unproven naming the requirement, a ruling's basis and
  adjudicator with it; and its evidence that the rule system production's options take,
  the one they name or the authority's default while they name none, holds the mechanical
  rules (D2, D6, D7). This section's session runs no live scenario: it takes the evidence in good
  faith, confirms it is present, public-safe and names each observation's outcome, and
  commits it if the coordinator left it uncommitted. Without it the session stops, the
  change waiting on it.
  Done. The coordinator reported its runs of `b9ec3c642` by message (workflow log, seq 115) and
  committed no file, so this session wrote `live-verification.md` from that message, taking it in
  good faith: the commit, the three runs, an outcome for each row and D7's evidence. It left out
  the identifiers and references the report quotes from the run's records. The report says
  "made" of the two rulings and not on what basis; the file says the shared assertion requires
  `adjudicator` and `contested-payer-end`. The report has the adjudicator ruling before the storefront's servicing step (finding 3);
  the file adds that the failed assertion follows the one finding the contest on the record, which
  puts the ruling after the contest. The report also places finding 4 in the VM and the
  bare-metal storefront, while the two observations it cost are both VM modules'; the file states
  both. The next run's outcomes are added to the same file.
  Correction: evidence on production's rule system is no longer required (D7, the owner's
  decision after that run); the file keeps the coordinator's report of it as finding 6.
- [x] 9.2 Record each observation's outcome against the evidence requirements table, and
  apply D9: every row but the paid-out case's made; the paid-out case made or unproven
  naming its requirement; a contested ruling made only with basis `adjudicator` by
  `contested-payer-end` (D6); a failure on the site's end before the buyer's case or the
  setup charge alone held goes to section 10; a failure in what D17 to D24 add is this
  change's own defect, fixed here with the lowest-level test that shows it; any other
  failure goes to triage, returning to the change that owns the code (D9). Verify: the table names an
  outcome for every row, one row for each observation a module logs.
  Done: every row is made, the paid-out case's among them. Two that must be made failed at
  `b9ec3c642` and were made at `fab70fa3f`, in the run the coordinator reported next (workflow
  log, seq 121), after the fixes below, each a difference between the live run and what this
  change's stages, assertion or double expected:
  - **lse09.** The storefront records the earliest end (`deal-lifecycle`, "End service keeps the
    earliest final request"), and the buyer sends its stop before its surrender, so on wall time the
    payments authority's stop is usually the earlier. The stage expected the surrender, which holds
    only in a lane, whose one instant the surrender wins. It now expects the earlier of the two,
    from the payments snapshot (`surrendered_end`), and fails naming it when that is not later than
    the site's end. Unit tests cover the choice of the two, and `assert_payer_surrender_ruled` on a
    payer's stop before and at the surrender; none covers the stage's read of the snapshot or its
    new failure. No product code changed.
  - **lce11.** The authority's record held an `arkhai.mediation.mapping.v1` item of its own; every
    filed entry of the vendored contract's ruling traces holds one, though its shorter record
    examples do not. The double added none. It now does,
    the item equal to the first trace's, its terms mapped as all six `mappings` vectors map them;
    a term missing or malformed gives an unreadable mapping naming it, never a refused filing;
    it compares no part with them, a deviation its README states. `assert_contested_evidence`
    requires exactly one, the authority's, and holds the filer's two items as before.
  - **lc09 and lce10.** The adjudicator may rule before the storefront's read that follows the
    contest. Both stages now expect the end that same read's record gives (`expected_end`): the
    standing one until the case is ruled, then the earlier of it and the ruling's. A ruling made before any contest
    still fails, on the answers the record holds, which no test shows. The function
    is unit-tested; no lane rules before that read, so only a live run reaches the ruled branch.
  - **lce08.** The watchdog's decision is a later read of its clock than its second probe, so the
    stage requires it no earlier, not equal. The lane twin keeps the equality, on one instant.
    No test holds the relaxed check.
  These four are differences in this change's own live modules, or in the evidence assertion D21
  reshaped, and small, so they are fixed here rather than sent to section 10 or triage; 10 keeps
  the reversal's arithmetic.
  Outside the plan, small and understood, so fixed here rather than left to triage:
  - **Finding 4.** `httpx` keeps an idle connection five seconds and the storefronts' `uvicorn`
    closes one after five, both by default, so a request sent about then fails unanswered. Read
    from the two defaults, not reproduced. The storefront, registry and provisioning clients the
    scenarios' fixtures and the lane's time keep between requests drop an idle connection after
    two (`kept_transport`), rather than one route retrying. The run saw it of storefronts alone;
    the other two services run the same server on the same default. The clients of the doubles'
    controls and the credits service are as they were. No test holds it.
  - **Finding 5.** `e2e-tests/README.md` requires a storefront holding no open listing of an
    earlier run. The modules' cleanup still closes none.
- [x] 9.3 Verify the section: `make check-public-content` on the staged summary and
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges`
  passing. End-to-end: the modules of the evidence requirements table, run by the
  coordinator; no pipeline lane runs them.
  Done. End-to-end: the coordinator's runs, every row made. The section's own checks pass:
  `make check-public-content` with the summary staged, and `pre-commit` in full, every suite
  included. Among them `make test-mediation-lane-double` (unit and library integration: the
  filed entry's mapping item, its terms against the contract's vectors, a malformed term) and
  `make test-e2e-unit` (unit, 2014 passed and one skipped, and 8 library integration). The
  double's integration test and the contested-evidence cases fail against the round's base,
  `b9ec3c642`; the stages' two helpers were not run there.

Handoff of section 9:

- The owner decided the rows made at `b9ec3c642` stand, so the last run made only the two that
  had failed there.
- The owner decided that no evidence from production is required: D7 is met by the two mechanical
  rulings the table already observes, both made, and its production row is gone from the table.
- End-to-end, corrected: beside the coordinator's modules, the double's mapping item and the two
  shared contest stages run in `e2e_vm_rate_dispute` and `e2e_bare_metal_rate_dispute`, and the
  kept clients' transport in every lane. Validation's pipeline must show
  them passing.
- Seen and left: a storefront that has already recorded the payer's stop when the surrender
  arrives selects the stop, signs no claim, and the buyer files no case. The specification says
  so ("An earlier selected end MUST suppress the claim"). The live stage would fail there at its
  acknowledgement; the module's holds keep the storefront from reading payments between the two.

## 10. The mediation double held to the authority's output

Delivers D9's correction of the double's own arithmetic on the two lane rows whose
assertion holds it, against the live outputs section 9 records. Implements D9. Touches,
only where a live output differs, `tools/mediation-lane-double`, the shared assertions in
`e2e-tests/tests/e2e/roles/helpers/producer_assertions.py` and their unit tests; and,
whatever the outputs, the descriptions that call these rows unqualified:
`e2e-tests/pyproject.toml` and `e2e-tests/README.md`, "Rate-deal disputes".

- [x] 10.1 For the site's end before the buyer's case: where the live revision's reversal
  of the period the payer's stop charged beyond the site's end differs from the lane
  double's, correct the double's stop rule over the payments engine and
  `assert_payee_revision_ruled`'s expectation to the authority's output, with unit tests
  of each, and run the lane rows in both compute lanes; where it matches, record that.
  Either way, state the reversal as qualified against the dispute authority in the
  marker descriptions and the README (D9).
  Matches, so neither the double nor the assertion changed and no lane row ran again here. The live
  revision, for a site's end 63 s before the payer's stop, reversed 140000 USD/6 and left 0 held,
  at 70000 a period. By the double's rule the stop charged two periods and one ending at the site's
  end keeps one, so the stop effect reverses 70000; the penalty, the first on the Agreement, then
  takes the 70000 still held. The report gives the total; `assert_payee_revision_ruled`, the lane
  row's own assertion, held each effect's share. The site's-end rows' descriptions now say
  qualified, in both lanes, bare metal's by the VM row's live twin; `TESTING.md` waits for 11.9.
  The surrender's ruling in the same run reversed 0, the payer's stop falling in the surrender's
  period, so the buyer's-end rows (`test_buyer_end_unreachable.py`) keep "unqualified".
- [x] 10.2 For the setup charge alone held: the same for the penalty's rule taking a
  delivered deal's setup charge, the double's penalty rule and the assertion, and for
  `test_penalty_above_holdings.py`, which the same rule rules (D9).
  Matches. Run C made "the setup charge alone held", which the module
  logs only once `assert_payee_filing_ruled`, the lane row's own assertion, held the authority's
  record and payments to the double's rule: the Agreement's penalty, capped at what the parts hold,
  taken from the setup charge. So the double matches, and neither it nor the assertion changed. The
  report gives no amounts. Run C ran `b9ec3c642`, after the row's minimum commit, `8cf1ea0e0`
  (corrected by 86 F2: the table had given every row `4ef03c3ae`); the owner decided the rows made
  there stand.
  `test_penalty_above_holdings.py` rests on that same rule; no live run has seen one penalty take
  two parts, which its docstring, its README row and the marker's description say. The setup
  penalty is stated as qualified in those, in `test_setup_alone_held.py`'s docstring and README row,
  and in the README's paragraph on outputs no trace covers. `TESTING.md`, the companion and the
  roadmap still call it unqualified until 11.5 and 11.9 write them.
  Outside the plan: `test-compatibility`'s "The remaining rate rows are qualified on lane time"
  requires these rows described as unqualified, and no delta amended it. The delta now does: the
  descriptions say whether a live verification has qualified the effect, naming it, which 10.1's
  rows meet as they stand.
- [x] 10.3 Verify the section: the double's tests (`make test-mediation-lane-double`,
  unit and library integration) and `make test-e2e-unit` (unit) where code
  changed, and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end:
  `e2e_vm_rate_dispute` and `e2e_bare_metal_rate_dispute`, which validation's pipeline
  run must show passing.
  Done: `pre-commit` in full, whose `make test`
  ran `make test-mediation-lane-double` (unit and library integration) and `make test-e2e-unit`
  (unit, 2014 passed and one skipped, and 8 library integration), and the strict validation of the
  amended delta. No test holds the kept clients' transport: they run in the lanes, the bare-metal
  live modules and, one, the real-host scenario.

Handoff of section 10:

- 11.6 retires the index's row on the setup penalty whole, and of the row on the reversal only
  the payee's revision: its other half, the reversal past a buyer's surrender, no live run has shown.
- Outside the plan: three kept clients section 9 missed now drop an idle connection as the others
  do — Alice's provisioning client, the bare-metal purchase's registry client and the reapply
  scenario's bare-metal provisioning client. The bare-metal live modules use the second,
  whose transport alone changed: no module, stage or product code did, so no row's minimum
  commit moves.
- Corrected by the triage of review 86 (F2), no live run repeated: each row of the evidence
  requirements table has its own minimum commit, `4ef03c3ae` for the three of
  `test_site_end_unheard.py` and `test_contested_evidence.py`, which section 9 changed, and
  `8cf1ea0e0` for the other twelve, whose needed form it did not. Every row was made at its minimum
  commit or later, and a later commit moves only the rows that run what it changes, not every row
  as 8j's note says.

## 11. Closeout

- [ ] 11.1 Comment hygiene: run `change-workflow check change-names
  qualify-per-period-bare-metal-and-setup-charges`, `change-workflow check
  task-references qualify-per-period-bare-metal-and-setup-charges` and `make
  check-comment-hygiene`, and read the comments the change added in `e2e-tests`,
  `helm/charts`, `kit`, `core/registry`, `core/storefront-client`, `domains`, `scripts`,
  `tools/lane-double-controls` and `tools/mediation-lane-double`; any finding returns the
  change to implementation.
- [ ] 11.2 Import placement: check the imports the change added in the paths 11.1 names; one
  that should move returns the change to implementation.
- [ ] 11.3 Documentation compliance: re-check D1–D24 against
  [`openspec/README.md`, "Documentation placement"](../../README.md#documentation-placement)
  and the workflow's placement rules, and confirm each permanent document written
  describes the current state with no wording relative to the change.
- [ ] 11.4 Narrative compression: shorten completed-task notes to final behaviour,
  material validation evidence, unresolved or deferred work, and permanent
  destinations, moving any rationale into `design.md` first.
- [ ] 11.5 Roadmap currency: in `docs/development/ROADMAP.md`, Goal 8 — remove this
  change's gap row or restate what remains of it; reword the "Done when"'s live-evidence
  clause to D5's rule, its contested case's ruling as an adjudicator's (D6) and its
  bare-metal claim as D10 shows it; record mechanical remedies met on the
  live mechanical rulings of the seller's filing and the payee's revision in test mode,
  reword to that the "Done when"'s clause on the deals a production seller's options name, and
  drop the gap row's block (D7); in the current state, correct the sentence that Arkhai
  operators rule disputes by hand for the deals a production seller's options name, which the
  coordinator's report contradicts (`live-verification.md`, finding 6: production's authority
  advertises mechanical rules in the earlier form), claiming no ruling there, since none was observed;
  in "Accepted limitations", state that rulings without a person were observed on a hosted
  authority in test mode, and that which rules a production seller's authority holds is its
  deployment's configuration: a deal naming no rule system takes that authority's default, and
  where the default lacks the mechanical rules an operator rules the filing (D7, 86 F1); there
  too, state that a person's
  ruling of a contested case stays unobserved live and what qualifies that route (D6), and
  correct the advisory time to rule (D15); add the unowned row
  for a case over paid-out money observed live where it closed unproven (D9). Name the
  update in the design promotion record.
- [ ] 11.6 Campaign index currency: update this change's row in `openspec/changes/README.md`;
  under converge's unowned work, remove the row on the double's setup penalty, which section 10
  retired, and cut the row on its reversal to the buyer's surrender case, the payee's revision
  being qualified (D9); confirm the row on a buyer's command
  filing a contested case states only the gap that remains, the append's producer and the
  harness's second envelope being done (D21); run `make check-change-index`. Name
  the update in the design promotion record.
- [ ] 11.7 Packaging: run `make check-packaging` and resolve every failure; run `make
  check-architecture-change CHANGE=qualify-per-period-bare-metal-and-setup-charges`.
- [ ] 11.8 End-to-end pipeline: record the pipeline run the latest passing validation
  gathered, its result, and the scenarios exercising the change — `e2e_bare_metal_rate_servicing`
  with its setup baseline, the bare-metal rows under the lane's `setup = true`,
  `e2e_vm_rate_dispute` and `e2e_bare_metal_rate_dispute` with their adjudicator's rulings
  and section 10's corrections, and the payment scenarios of all three lanes, whose deals
  name the lanes' rule system, `e2e_credits_payment_deal` among them — with the local Helm
  release's mediation-check pod from the same validation, and name the live modules as the
  coordinator's evidence, in no lane.
- [ ] 11.9 Promotion: write the permanent documents and complete the design promotion
  record:
  - D1, D11: `docs/bare-metal-seller-quickstart.md`, a new "Offering on-demand and spot"
    section, with the recommendation to price a setup charge and the payments example;
    `docs/buyer-quickstart.md`, "7. On-demand and spot", both domains and the setup
    charge; `docs/operator-handbook.md`, "Serving rate deals", both storefronts;
    `openspec/specs/settlement-configuration/configuration.md`, "Settlement consumer
    configuration and cutover".
  - D2, D3: `docs/guidance/repository/qualification-evidence.md`, a section on how a
    change gates on live evidence, in the wording the proposal's D2 line gives, and a
    section on when a real-host run is owed, unless
    `complete-real-provisioning-qualification` has written it, then confirmed;
    `docs/development/TESTING.md`, "Live verification", the new modules, both domains
    and the coordinator's evidence.
  - D5, D9: `openspec/specs/test-compatibility/architecture.md`, "Payment evidence
    ownership", which observations are live and which stay lane rows; and the passage on effects
    no published trace rules, which calls the setup penalty and the revision's reversal unqualified and is restated as section
    10 leaves it, with `docs/development/ROADMAP.md`, Goal 8, and `docs/development/TESTING.md`,
    "The canonical compute deal", which say the same.
  - D6, D10, D13, D14: through this change's deltas to `test-compatibility` and
    `deployment-state`; `e2e-tests/README.md` as sections 3–7 wrote it.
  - D7, D15: `openspec/specs/deal-lifecycle/architecture.md`, "External authorities" and
    "Current limits"; `docs/operator-handbook.md`, "What each dispute outcome shows", and, in
    D18's subsection of "Upgrading a deployment", that a deal naming no rule system takes the
    authority's default, which must hold the mechanical rules for its filings to be ruled
    without a person (D7).
  - D6, D7: `docs/development/ROADMAP.md`, Goal 8, as 11.5 writes it.
  - D4, D8: `docs/development/ROADMAP.md`, Goal 8, as 11.5 writes it.
  - D11: `openspec/specs/deal-lifecycle/spec.md`, through this change's delta.
  - D17: `openspec/specs/deal-lifecycle/architecture.md`, "External authorities": what a
    rule system is and what SCM does with its name, the text on `automatic_rulings` and R4
    restated, and `adjudicator` named among a ruling's signed bases.
  - D18: `openspec/specs/settlement-configuration/configuration.md`, "Dispute authority
    preferences", the three keys, the pair and recommendations that differ;
    `openspec/specs/registry-discovery/configuration.md`, "Registry descriptor
    configuration"; `docs/seller-quickstart.md`, "2. Configure", and
    `docs/bare-metal-seller-quickstart.md`, "Configure public bindings", an entry with
    placeholder values; `docs/operator-handbook.md`, a new subsection of "Upgrading a
    deployment", the upgrade order and that a storefront holding deals that name a rule
    system does not go back.
  - D19: `docs/development/TESTING.md`, the local release's mediation-check pod, which it
    says asserts nothing about the read's answer; `openspec/specs/deployment-state/architecture.md`,
    which says the same of the check and gives it to the VM storefront alone;
    `docs/operator-handbook.md`, "Payments access", its `check-mediation` passage: the
    three storefronts' commands, the new steps, that nothing runs the check for the
    operator, and the order of copying a name and then checking it; the same order beside
    each seller quickstart's entry; `openspec/specs/registry-discovery/configuration.md`,
    "Registry descriptor configuration", a recommended name copied from the authority's
    public description.
  - D20: `docs/buyer-quickstart.md`, "7. On-demand and spot", the match and the display;
    `docs/seller-quickstart.md`, "Offering on-demand and spot", naming a rule system once
    the seller's buyers have upgraded; `openspec/specs/buyer-orchestration/architecture.md`,
    "One policy, one waiver per term", which says approval does not rank the authority, and
    the replay of a mandate already approved.
  - D21: `openspec/changes/README.md`, the unowned row 11.6 confirms.
  - D22: `contracts.md` in `openspec/specs/deal-lifecycle/`, and
    `kit/arkhai-mediation/schema/SOURCE.md`, written by section 8a and confirmed here.
  - D23: `openspec/specs/test-compatibility/architecture.md`, "The in-lane mediation
    double"; `docs/development/TESTING.md`, "The canonical compute deal", which has an
    operator rule the contested case, "Private Service Dependencies" and "Live
    verification"; `e2e-tests/README.md` and the double's README as sections 8g–8i wrote
    them.
    The first also takes the double's mapping item on a filed entry, and that it states no
    mismatch (section 9).
  - D24: `openspec/specs/deal-lifecycle/architecture.md`, the passage on filing a
    `delivery_end`, that the authority judges the claimed end on its own clock and that a
    refusal near that end is sent again; `docs/operator-handbook.md`, "What each dispute
    outcome shows", `filing_unanswered`'s row, a filing the authority's clock has not reached,
    which the next cycle sends again; `docs/buyer-quickstart.md`, "7. On-demand and spot", its
    "Disputes", that a surrender whose `case` is `pending` is finished by running the same
    command again; `openspec/specs/test-compatibility/architecture.md`,
    "The in-lane mediation double"; the mediation kit's and the double's READMEs as the triage
    of review 67 wrote them.
  - D17–D21, D23, D24, their specification text: through this change's deltas to
    `deal-lifecycle`, `settlement-configuration`, `registry-discovery`,
    `buyer-orchestration`, `deployment-state` and `test-compatibility`.
  - D12, D16: no permanent destination, as the proposal records.
- [ ] 11.10 Guidance placement: read the guidance 11.9 wrote in
  `docs/guidance/repository/qualification-evidence.md` against the layer test — a rule
  of this repository, not engineering guidance — and
  `contracts.md` in `openspec/specs/deal-lifecycle/` as an exception beside the one
  capability it applies to (D22), and run `make check-guidance`.
  Read too, against the same test, round 1's triage edits (1.4, 8.2):
  `chart-render-tests.md`'s paragraph on the bare-metal render test,
  `package-versions.md`'s chart examples left out of the package, and
  `wheelhouse.md`'s upgrade held to the declared version, which may belong beside
  `packaging-uv.md`, "Refreshing a same-version wheel", as engineering guidance.
- [ ] 11.11 Documentation citations: run `make check-doc-citations
  CHANGE=qualify-per-period-bare-metal-and-setup-charges` and `change-workflow check
  citations qualify-per-period-bare-metal-and-setup-charges` and resolve every match,
  then `change-workflow openspec validate qualify-per-period-bare-metal-and-setup-charges
  --strict`.
- [ ] 11.12 Archival: `change-workflow openspec archive
  qualify-per-period-bare-metal-and-setup-charges -y`, merging the deltas into
  `deployment-state`, `deal-lifecycle`, `settlement-configuration`, `registry-discovery`,
  `buyer-orchestration` and `test-compatibility`; then read each merged
  `spec.md` against what the change shipped and fix text behind it there.
