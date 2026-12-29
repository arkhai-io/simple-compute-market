# Tasks

Each section bumps the version of every package it changes, once per change, as
[`package-versions.md`, "A version changes when its contents change"](../../../../docs/guidance/repository/package-versions.md#a-version-changes-when-its-contents-change)
asks; `make check-version-bumps`, which `change-workflow run pre-commit` runs, holds it.
A chart's version changes when a file its package stores changes, and the umbrella's
dependency entry names its subchart's version
([`package-versions.md`](../../../../docs/guidance/repository/package-versions.md)).

Sections 1 to 8 are the per-period and setup-charge work. Sections 8a to 8j take up the
dispute authority's rule systems, 8a to 8f in the product and 8g to 8j in the doubles, the
lanes and the live modules; they start from a tree holding `dev`'s merge. Sections 9 and 10
follow the coordinator's live run, which runs the modules of sections 3 to 7 and 8i at the
minimum commits the design's evidence requirements table gives (D2, D16).

In the notes, `run pre-commit` is `change-workflow run pre-commit
qualify-per-period-bare-metal-and-setup-charges`. A package version a note gives is the one its
section set; the merge of `dev` after section 10 raised six of them one step above `dev`'s own:
`arkhai-core-storefront-client` 0.34.0, `arkhai-kit-storefront` 0.15.0,
`arkhai-compute-provisioning-service` 0.32.2, and the VM, bare-metal and API-credits storefronts
0.36.0, 0.36.0 and 0.27.0.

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
  [`repository-content.md`](../../../../docs/guidance/engineering/repository-content.md)).
  Bump the bare-metal storefront chart's version and the umbrella's version and its
  dependency entry for it, since examples ship with the chart. Verify (unit):
  `scripts/tests/test_committed_time_sources.py` lists the example among the chart
  examples and passes (`make test-release-tooling
  TESTS=scripts/tests/test_committed_time_sources.py`).
  Done: `examples/payments-values.yaml` with D13's values, and `tests.paymentsAccount` so
  the payments check pod renders. Unit: `test_committed_time_sources.py`, 5 passed. The
  versions are 1.4's.
- [x] 1.2 Render it and run the bare-metal storefront's own loader and startup check over
  the rendered configuration under `BARE_METAL_STOREFRONT_PYTHON`, as the test does for
  the Alkahest example (scenario "The payments example is rendered"). Verify (unit, the
  chart render tests): the render succeeds and the startup check reports no problem.
  Done. Static configuration, with `BARE_METAL_STOREFRONT_PYTHON` set: the rendered document
  holds no `[Time]`, no secret and no Alkahest, and the storefront's loader, startup
  refusal, clause compilation and site binding accept it.
- [x] 1.3 The publication check: from the rendered example's loaded configuration,
  derive its recurring clauses through the bare-metal storefront's publication path
  against a representative dispute authority advertising a fourteen-day minimum filing
  window, under the example's own listing horizon, as the VM chart's publication probe
  does (`helm/charts/storefront/tests/test_render.py`), and assert
  an on-demand and a spot option published, each with the clause's setup amount,
  delivery deadline, a dispute window covering it plus the minimum filing window, and
  `charged` and `returned`, no clause refused (scenario "The payments example publishes
  both recurring options with a setup charge"). Verify (unit, the chart render tests).
  Done. Static configuration: both options publish, each with its clause's setup amount,
  deadline and window. The probe copies the wiring
  `BareMetalStorefrontSettlementComposition` gives `ClausePublication`, as the VM chart's
  does, since the composition's own path needs a listing candidate and readiness resources.
  "The Alkahest example is unchanged" rests on that example's own tests, which pass
  unedited.
- [x] 1.4 Verify the section: `make -C helm test-render` with
  `BARE_METAL_STOREFRONT_PYTHON` set (`make init-bare-metal-storefront`), the Alkahest
  example's existing render checks passing unchanged (scenario "The Alkahest example is
  unchanged"), and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end: none; no
  pipeline lane or Helm scenario deploys a chart example, and none is owed: the render
  test's startup and publication checks are the example's evidence.
  Done: `make -C helm test-render` with both storefront interpreters set, and `run
  pre-commit`, passed. End-to-end: none, as planned.
  Triage of round 1 (23 O1, the owner's choice (b)) corrects 1.1's reason for a bump:
  `helm/.helmignore` leaves `charts/*/examples/` out of every package, so an example's edit
  takes no version ([design](design.md#what-implementation-found)). That edit itself moves
  the bare-metal storefront chart to 0.5.1, the VM storefront chart to 0.5.2 and the
  umbrella to 0.7.1. Unit: `scripts/tests/test_release_bom.py`, 36 passed, its new assertion
  failing at the round's head. The `deployment-state` delta says the same of both examples.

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
  Done. Unit: the four configuration tests reading the lane file, 57 passed; static
  configuration: the bare-metal chart's schema test, passed. The four markers collect 558
  tests. The VM lane's comment lost the same stale claim, that no shipped configuration
  declares rate servicing.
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
  Done: the VM twin's stages with bare metal's own listing and delivery stages, over a
  `RateRow` and a purchase driver that take `setup_amount`. `docs/development/TESTING.md`'s
  servicing rows name the row in both lanes. `e2e-tests` 0.3.3 → 0.3.4. Unit: `make
  test-e2e-unit`, 1640 passed, 1 skipped; the module collects 31 tests. With no lane profile
  its first stage errors on the missing registry URL, as every bare-metal rate row does,
  rather than skipping.
- [x] 2.3 Verify the section: `make test-e2e-unit` (unit) and
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges`
  passing. End-to-end: `e2e_bare_metal_rate_servicing`, its new setup baseline among
  its rows, and `e2e_bare_metal_recurring_purchase`, `e2e_bare_metal_rate_dispute` and
  `e2e_bare_metal_rate_watchdog` under the lane's new declaration, which validation's
  pipeline run must show passing.
  Done: `make test-e2e-unit` and `run pre-commit`, passed. End-to-end scenarios confirmed as
  planned; validation's pipeline runs them (11.8).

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
  Done: `helpers/live_stages.py` holds the stages and prerequisite fixtures, and
  `vms/live/conftest.py` only what is VM's. Every stage reads the rate part through
  `live_rate_part`, and a snapshot whose parts differ ends the poll at once. Unit:
  `test_live_verification.py`, 53 passed, the part identified for one-part and two-part
  deals over the payments kit's engine, and each missing, extra or wrong part failing. The
  stages' polls run only against a live target. Differs from the plan: with no external
  target every VM live module skips on the VM lane's own host registration,
  `PROVISIONING.API_URL not configured`, a plain skip ahead of the live prerequisites; this
  holds for every VM live module below.
- [x] 3.2 State the live topology requirements in `e2e-tests/README.md`, "Live
  verification", per compute domain — "a storefront serving the VM domain", "a
  storefront serving the bare-metal domain", each on mock provisioning — never per
  storefront program, and name the shared stages' new home (D14).
  Done: the requirements are stated per compute domain, bare metal's written with its
  modules (7.4).
- [x] 3.3 Check whether the live cleanup's release of a module's reserved resources,
  which `scenarios/vms/live/conftest.py`'s `purchase_cleanup` leaves to the lane's
  cleanup, sends a lease-end report for a reservation the storefront does not hold and
  so parks the storefront's lease-end destination (design, Open Questions). Record what
  the check found in the task. Where it does, add resuming the storefront's lease-end
  destination to the README's "What the caller owes between runs", or release through
  a route the storefront answers, whichever the check shows the cleanup can reach;
  where it does not, record that and close the open question in `design.md`.
  Done: it does not. Both storefronts answer a report for a reservation outside their deals
  `200 {"status": "no_deal"}`, so nothing parks; the design's open question is closed and
  the README gains nothing. Triage of round 1 (32 O1): the change index's rows describing a
  404 are removed or cut to their follow-up.
- [x] 3.4 Verify the section: `make test-e2e-unit` (unit), every module under
  `e2e_vm_live_rate_servicing` and `e2e_vm_live_dispute` collecting and skipping blocked
  with no external target, and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end:
  `e2e_vm_live_rate_servicing` and `e2e_vm_live_dispute`, run only by the coordinator;
  no pipeline lane runs them, and every lane marker is untouched.
  Done: `make test-e2e-unit`, 1648 passed, 1 skipped; `run pre-commit` passed. End-to-end
  scenarios confirmed: the coordinator's; no lane marker changed.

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
  Done: `LiveNoticeBuyerStop08` sends the buyer's stop a minute into the term and asserts it
  took effect before the notice's recorded instant; `09` waits past that instant and holds
  the snapshot to `assert_payer_stop`, the stop unchanged. The pending stop's absence is not
  asserted: the contract allows one beside a final stop. A live module declares its lane
  twin's GPU model, stated in `host_registry.py`. It collects 29 tests.
- [x] 4.2 Add `vms/live/test_maximum_term_late_start.py` under
  `e2e_vm_live_rate_servicing`, the twin of `vms/rate_servicing/test_maximum_term_late_start.py`:
  the mock create gate held past the Agreement's start inside the delivery deadline,
  released, and the authority's own `terms` stop at the Agreement's end, inside a
  period, polled and held to the term end's assertion with `returned` (D5). It fails
  naming the run's settings where the period, the deadline and the term leave no late
  start inside a period. Verify: as 4.1.
  Done, differing from the plan: the activation is held by the fulfillment's convergence,
  not the create gate ([design](design.md#what-implementation-found)). `late_start_offset`
  picks the least lateness that still starts inside the delivery deadline and ends inside a
  period, and fails naming the run's settings where there is none. Unit:
  `test_live_verification.py` holds that choice. It collects 29 tests.
- [x] 4.3 Update `e2e_vm_live_rate_servicing`'s description in `e2e-tests/pyproject.toml`
  and the README's table and requirements for the two modules, the run's balance
  covering each. Bump `e2e-tests` if no earlier section of the change has.
  Done: the marker's description, the README's table and requirements, and the unit suite's
  live lists name both modules.
- [x] 4.4 Verify the section: `make test-e2e-unit` (unit), the two modules
  collecting and skipping blocked with no external target, and `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end:
  `e2e_vm_live_rate_servicing`'s two new modules, run only by the coordinator; no
  pipeline lane runs them.
  Done: `make test-e2e-unit`, 1666 passed, 1 skipped; `run pre-commit` passed. End-to-end
  scenarios confirmed: the coordinator's.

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
  Done: a shared `live_rate_terms` fixture gives the option's terms at the run's period with
  the row's setup charge, and `funded_buyer` requires a term's price plus that charge. The
  README states `setup = true`, the option, the balance, and a premature-stop penalty above
  the setup charge for 5.3's module.
- [x] 5.2 Add `vms/live/test_undelivered.py` under `e2e_vm_live_dispute`, the twin of
  `vms/rate_servicing/test_undelivered.py`: on the setup-priced option, the mock create
  job held at its gate past the delivery deadline, the storefront's own `delivery_end`
  filing as the payee with `delivered: false` for the Agreement's start, the
  authority's ruling polled until the case is closed and held, with the payment
  snapshot, to `assert_non_delivery_ruled` — the setup charge returned whole and the
  payer returned everything it paid (D5, D11). Verify: it collects, and with no
  external target it is a blocked skip naming what is missing.
  Done: `LiveUndelivered05`, `08` and `09`. The deadline waited out counts from the
  receipt's approval where that is later than the start
  ([design](design.md#what-implementation-found)). That the payer has everything back is
  held of the snapshot, not of a balance, since the run's buyer is shared. Unit:
  `live_delivery_deadline`'s two cases. It collects 20 tests.
- [x] 5.3 Add `vms/live/test_setup_alone_held.py` under `e2e_vm_live_dispute`, the twin
  of `vms/rate_dispute/test_setup_alone_held.py`: on the setup-priced option, the
  storefront's administrator end a minute into the first period, before the rate part
  has earned a period, the storefront's filing as the payee, and the authority's ruling
  held to `assert_payee_filing_ruled`, the penalty taking the setup charge alone (D5,
  D9). Verify: as 5.2.
  Done: `LiveSetupAlone08` requires a penalty above the setup charge, a blocked skip
  otherwise, and the stop inside the first period; `LiveSetupAlone10` holds the ruling and
  the setup charge reversed whole, failing naming the run's settings when the authority's
  stop fell past that period. It collects 29 tests.
- [x] 5.4 Update `e2e_vm_live_dispute`'s description in `e2e-tests/pyproject.toml` and
  the README's table for the two modules.
  Done: the description, the README's table and the unit suite's live lists name both; "What
  the caller owes between runs" names the cases left unruled.
- [x] 5.5 Verify the section: `make test-e2e-unit` (unit), the two modules
  collecting and skipping blocked with no external target, and `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end:
  `e2e_vm_live_dispute`'s two new modules, run only by the coordinator; no pipeline
  lane runs them.
  Done: `make test-e2e-unit`, 1682 passed, 1 skipped; `run pre-commit` passed. End-to-end
  scenarios confirmed: the coordinator's.
  Triage of round 1 (21 F1, the owner's choice (a)): a VM storefront not declaring `setup =
  true` names the publication diagnostics when it refuses the listing, and the live driver's
  `create_listing` turns that refusal into a blocked skip
  ([design](design.md#what-implementation-found)). `arkhai-vms-storefront` 0.32.0 → 0.33.0.
  Application integration: `test_publication_loop.py`, the refusal naming its cause, failing
  at the round's head; unit: `test_live_verification.py`, the skip and every other refusal
  still failing.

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
  Done: `LiveSiteEnd08` to `12`: the lease terminated unheard and the site's end read from
  its verified report, the surrender a minute later, its ruling, the storefront's revision
  and that ruling. Each instant is checked against the period and the Agreement's end,
  failing naming the run's setting. The recorded end is as 9.2 corrects it. It collects 32
  tests.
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
  Done: bought through `market buy --watchdog` in the harness's process, then
  `LiveContestedEvidence08` to `12`. The probes and the stop are held to bounds, not the
  lane's equalities. It logs two observations, both parties' evidence and the ruling, each
  with its own row in the evidence table (triage of round 1, 32 O2 and O6).
  `assert_payer_stopped_case_ruled` takes the ruled end and the reverse amount as optional,
  compared when given, since the authority chooses them live. The ruling is an adjudicator's
  (8i.3). Unit: `test_producer_dispute_assertions.py` and `test_live_verification.py`, the
  optional values, the first probe's lateness and the observations' outcomes. It collects 31
  tests.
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
  Done: `LivePaidOut08` and `09`, and the fixture `short_filing_window` ahead of the holds,
  a blocked skip naming the requirement when the advertised minimum plus the delivery
  deadline exceeds the term. A run whose own dispute window exceeds the term fails naming
  both settings. Unit: `test_live_verification.py`, the window met, unmet, on the production
  default and on a refused description. It collects 29 tests.
- [x] 6.4 Update `e2e_vm_live_dispute`'s description in `e2e-tests/pyproject.toml` and the
  README's table for the three modules, and what the caller owes between runs: a case
  a module left open closed, the paid-out module's part left to pay out.
  Done: the description, the README's table, observations, requirements and what the caller
  owes, and the unit suite's live lists.
- [x] 6.5 Verify the section: `make test-e2e-unit` (unit), the three modules
  collecting and skipping blocked with no external target, and `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end:
  `e2e_vm_live_dispute`'s three new modules, run only by the coordinator; no pipeline
  lane runs them.
  Done: `make test-e2e-unit`, 1725 passed, 1 skipped; `run pre-commit` passed. End-to-end
  scenarios confirmed: the coordinator's.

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
  Done: `bare_metal/live/conftest.py` takes the shared prerequisites and
  `BareMetalLiveRatePurchaseDriver`; the fixtures the bare-metal purchases share are in
  `bare_metal/purchase_fixtures.py`, the lane markers collecting the same tests as before.
  The driver previews one publication cycle, and a refusal of the module's option as
  undeclared is a blocked skip naming the README's requirement. The cleanup is the lane
  row's, and disables the module's host so its machine leaves publication; the reclaim runs
  once the holds are released, observed by nothing in the run. The option bought is of the
  kind the payments example ships, at the run's own period and amounts (D10; triage of round
  1, 32 O3). Unit: `test_live_verification.py`, the driver over mocked clients.
- [x] 7.2 Add `bare_metal/live/test_buyer_stop.py` under
  `e2e_bare_metal_live_rate_servicing`, the twin of section 2's
  `bare_metal/rate_servicing/test_setup_baseline.py`: the setup-priced on-demand option,
  the buyer's own `market bare-metal end`, and the snapshot held to `assert_payer_stop`
  on the rate part and the setup part kept for the seller, as the lane twin holds it,
  through the shared stages' part identification (D10, D14). Verify: it collects, and
  with no external target it is a blocked skip naming what is missing.
  Done: the live order with bare metal's listing stages, then
  `LiveBuyerStop_PayerStopCharged` and `LiveSetupBaseline_SetupChargeKept`, which the VM
  namesake, setup-free, does not declare; the delta's scenario admits it (triage of round 1,
  32 O4). `assert_setup_charge_kept` is shared with both lanes' `SetupBaseline11`. Unit:
  `test_producer_assertions.py`, each field's failure. It collects 28 tests and, with no
  external target, each is a blocked skip naming `PAYMENTS.SERVICE_URL`.
- [x] 7.3 Add `bare_metal/live/test_preemption.py` under
  `e2e_bare_metal_live_rate_servicing`, the twin of
  `bare_metal/rate_servicing/test_preemption.py`: a setup-free spot option, the
  bare-metal storefront's notice through the typed seller lifecycle client, and the
  snapshot held to `assert_payee_stop_pending` then `assert_payee_stop` (D10). Verify:
  as 7.2.
  Done: the notice the run's, then `LivePreemption07` and `08` unchanged. Unit:
  `test_recurring_purchase_stages.py` holds both modules to their VM namesakes' stages. It
  collects 28 tests and skips as 7.2's.
- [x] 7.4 Register `e2e_bare_metal_live_rate_servicing` in `e2e-tests/pyproject.toml`,
  in no lane; add the two modules and the bare-metal storefront's requirements to the
  README's "Live verification", its balance covering a term's price and the setup
  charge (D10).
  Done: the marker is registered and in no lane; the README states the bare-metal
  requirements, the `BARE_METAL_LANE` settings a run owes, and what the caller removes
  afterwards: the pool, the disabled host and the machine each module declares.
- [x] 7.5 Verify the section: `make test-e2e-unit` (unit), both modules
  collecting and skipping blocked with no external target, and `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end:
  `e2e_bare_metal_live_rate_servicing`, run only by the coordinator; no pipeline lane
  runs it.
  Done: `make test-e2e-unit`, 1758 passed, 1 skipped; `run pre-commit` passed on its second
  run, the first failing one intermittent VM storefront test. End-to-end scenarios
  confirmed: the coordinator's; the lanes' `SetupBaseline11` is the pipeline's to show
  (11.8).
  Triage of round 1 (32 O5, the owner's choice (b)): that test's cause is fixed in the
  storefront client, whose `negotiate_new` refuses an escrow opening naming a `request_id`
  and no expiry ([design](design.md#what-implementation-found)).
  `arkhai-core-storefront-client` 0.31.1 → 0.32.0, and the provisioning service, which pins
  it, 0.30.1 → 0.30.2. Unit: `test_negotiate_new_payload.py`, the refusal failing at the
  round's head; the client's suite, 123 passed.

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
  Done: every row named the commit that last changed its module, each checked an ancestor of
  `HEAD` holding the module. Superseded by 8j and then by the triage of review 86 (the
  handoff of section 10).
- [x] 8.2 Verify the section: `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end: none; the
  section records the requirements the coordinator's run reads.
  Done: `run pre-commit` passed. End-to-end scenarios confirmed: none.
  Triage of round 1, outside the plan. 26 V1 (the owner's choice (a)): `reinit` and `lock`
  hold each internal package to its declared version
  ([design](design.md#what-implementation-found)); unit: `scripts/tests/test_uv_project.py`,
  24 passed, its new cases failing at the round's head; `make lock` moved 13 locks, each
  only for this change's versions. 23 O2 (the owner's choice (1)): `e2e-tests/README.md`'s
  scenario sections cut to what the stages and requirements say, every heading kept. A
  fresh-context check of the round's fixes gave eleven findings, ten taken; declined,
  sharing one constant between the VM and bare-metal drivers, each of which names its own
  storefront's diagnostic.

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
  Done: both files vendored unedited at D22's digests, `models.py` regenerated,
  `check-contract` and `check-generated` passing. Unit: `test_invalid_claims.py` takes the
  republished invalid claims through the model and `verify_claim`, which holds the
  contract's EIP-191 proof form ([design](design.md#what-implementation-found)). No test
  reads the vectors' `mappings` or `webhook` in the kit; the double reads the first (9.2).
- [x] 8a.2 Move the kit's own code, fixtures, tests and README off `automatic_rulings`: the
  description is read through `default_rule_system` and `rule_systems`, a `mechanical`
  link's `rules` holding what the field stated, and a ruled entry of basis `adjudicator`
  reads with its adjudicator's id and key (D22, D17). Add the one reader the later sections
  use: given a description and a name or none, the rule system a case takes, and its chain's
  links. Verify, library integration: `tests/integration/test_describe.py`,
  `test_ruling_traces.py` and `test_case_read.py`, a ruled entry by an adjudicator among
  them; unit: `tests/unit/test_advertisement.py`, a name held, a name not held and no name.
  Done: `rule_system_taken(description, name)` in `rule_systems.py` is the one reader, and
  `describe()` refuses a description whose default it does not list.
  `arkhai-kit-arkhai-mediation` 0.4.0 → 0.5.0. Library integration and unit: the files the
  task names. No published vector carries an adjudicator's entry, so its case rests on the
  kit's fake, held to the published schema.
- [x] 8a.3 Write `contracts.md` in `openspec/specs/deal-lifecycle/`: a guidance file, with `tags`
  frontmatter from the declared vocabularies and an exceptions table whose one row overrides
  [`versioning.md`, "A versioned contract is never changed in place"](../../../../docs/guidance/engineering/versioning.md)
  for `arkhai.mediation.v1`, with D22's reason and what ends it, a version 2 once a party
  outside this release runs against the interface. It describes the current state and names
  no change. Verify: `make check-guidance`, and `make check-doc-citations
  CHANGE=qualify-per-period-bare-metal-and-setup-charges`.
  Done: `contracts.md`, its one row; `make check-guidance` and `make check-doc-citations`
  passed.
- [x] 8a.4 Keep the harness reading the new description: `revision_requirement_unmet` in
  `live_stages.py`, and the description in `tests/unit/test_live_verification.py` and
  `test_mediation_helper.py`, take the mechanical rules' `revisions` from the authority's
  default rule system through 8a.2's reader (D22). Section 8i moves it to the rule system
  the buyer's registry recommends. Verify, unit: revisions held, a chain without them, and a
  description the contract refuses.
  Done, and superseded by 8i.1, which reads the recommended rule system. `e2e-tests`
  requires the mediation kit at 0.5.0.
- [x] 8a.5 Verify the section: `make -C kit/arkhai-mediation test` (unit and library
  integration), `make test-mediation-lane-double` and `make test-lane-double-controls`,
  whose models are the kit's, `make test-e2e-unit` (unit), and `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: `e2e_vm_rate_dispute`, `e2e_bare_metal_rate_dispute`, `e2e_vm_payment_deal`
  and the `e2e_vm_dispute_*` scenarios file and read under the contract.
  Done: the mediation kit, 173 passed; the double, 117; the controls, 180; `make
  test-e2e-unit`, 1905 passed, 1 skipped; `run pre-commit` passed. End-to-end scenarios
  confirmed as planned. A fresh-context check's findings were taken but one: the EIP-191
  rule stays out of `kit/identity` here.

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
  Done: `RuleSystemName` holds the pattern, held equal to the vendored contract's by a test
  of the mediation kit. Unit: `test_terms.py`, the unnamed terms' encoding held as a literal
  that passes before the section too.
- [x] 8b.2 Give `DisputeEntry` optional `rule_system`, `dispute_window_seconds` and
  `case_hold_max_seconds`: the name held to the same pattern in every role's configuration,
  and a case hold with no window refused (D18, D19). A local entry still wins whole over a
  recommendation of its authority. Verify, unit, beside the entry's present tests: each key
  read, a malformed name refused naming the entry and the key, a case hold alone refused, and
  a local entry stating no rule system leaving none though the recommendation names one.
  Done: the three keys on `DisputeEntry`, a null case hold read as an absent one.
  `arkhai-kit-deal-lifecycle` 0.6.0 → 0.7.0. Unit: a new `test_dispute_entry.py`.
- [x] 8b.3 Have the registry's descriptor serve only the optional keys its entry states, no
  key as null, so a recommendation stating none keeps its present signed bytes (D18). Verify,
  unit: `core/registry/tests/unit/test_registry_descriptor.py`; application integration
  through the typed registry client: `tests/integration/test_registry_descriptor.py`, a
  recommendation stating the three keys and one stating none; static configuration:
  `helm/charts/registry/tests/test_render.py`, the keys passing from values to the rendered
  environment.
  Done. `arkhai-core-registry` 0.11.0 → 0.12.0; no chart version moves. Unit, application
  integration through the typed client's bootstrap, and static configuration, as the task
  names them.
- [x] 8b.4 Verify the section: `make -C kit/deal-lifecycle test` (unit), `make test-registry`
  (unit and application integration), `make test-deployment-packaging` (chart renders), and
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: none names a rule system until section 8g; every payment scenario reads the
  registries' recommendation unchanged.
  Done: `kit/deal-lifecycle` 119 passed; the registry 445 unit and 479 application
  integration. End-to-end confirmed: none names a rule system until 8g. Correction: the
  section was committed on a pre-commit run whose functional hook had failed, because
  fixtures dumped an entry's new keys as null, which the entry refuses; 8c's commit corrects
  them, and its run covers both sections.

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
  Done: `option_adjudication` resolves the pair on both paths, and a window stated nowhere
  refuses the option alone as `dispute_window_unstated`
  ([design](design.md#what-implementation-found)). Unit: every named case on both paths,
  `kit/arkhai-payments` 378 passed.
- [x] 8c.2 Have both paths write the entry's `rule_system` into the option's adjudication
  terms, and omit it where the entry states none (D17). Verify, unit: the name in the
  published terms and in the option's identity on both paths; an option naming none keeping
  its present option id, held as a literal, for a once and a recurring clause;
  `kit/settlement-runtime/tests/unit/test_rate_publication.py`.
  Done, in the same function. Unit: both literal option ids, computed with the code before
  the section; `kit/settlement-runtime` 323 passed.
- [x] 8c.3 Have `RegistryDisputePolicy` warn, naming the authority and the registries, where
  registries' resolved entries for one authority differ, so that it is offered through none;
  a local entry for it settles the difference and nothing is warned (D18). A registry whose
  read failed recommends nothing and is reported as unread, as now, not as differing.
  Verify, unit: `kit/storefront/tests/unit/test_dispute_configuration.py`, each of those, two
  equal recommendations, and an authority only one registry recommends.
  Done. Unit: `kit/storefront` 153 passed, the warning's test failing before the section.
- [x] 8c.4 Prove publication in the running storefronts, application integration through each
  storefront's typed client: in each of the three `test_registry_dispute_authorities.py`, a
  recommended entry's rule system and window on the listing of a clause stating no window;
  in the VM storefront's `test_publication_loop.py`, a stored clause stating its own window
  keeping it, and a clause with no window under an entry with none refused as publication
  refuses an option today, naming both places; and, in the VM storefront, a deal accepted
  under one name keeping it in its Agreement after the seller's entry names another, the
  storefront servicing it by its Agreement alone (D17, D18).
  Done, application integration through the typed clients in the files the task names. The
  stored clause is a listing's, rederived by a restarted storefront. API credits publishes
  through its own `publication_artifacts`, which refuses the option alone too. Outside the
  plan: a `storefront-publication` delta, for a scenario whose stated reason D18 makes
  false.
- [x] 8c.5 Verify the section: `make -C kit/arkhai-payments test`, `make -C
  kit/settlement-runtime test` and `make -C kit/storefront test` (unit and library
  integration), the three storefronts' suites through `make test-domains` (application
  integration), `make test-deployment-packaging`, whose renders hold both payments examples
  publishing as they did, and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: `e2e_vm_recurring_purchase`, `e2e_bare_metal_recurring_purchase`,
  `e2e_vm_payment_purchase` and `e2e_credits_payment_deal` publish and buy through these
  paths, their clauses stating their own windows; section 8g gives them a rule system.
  Done: the kits as above; the VM storefront 1198 unit and 779 application integration, bare
  metal 808, API credits 325; `run pre-commit` passed, covering 8b's code. End-to-end
  confirmed: these clauses state their own windows and no entry names a rule system yet.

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
  Done: `AuthorityRequirements` carries the entry's rule system and `validate_terms` holds a
  buyer's option to it, so selection refuses with it in every buyer. Unit:
  `kit/deal-lifecycle` 126 passed.
- [x] 8d.2 Run it on both occasions in every buyer: when an option is selected and on the
  terms about to be approved, for a local entry and for one accepted from a registry (D20).
  Verify, unit: `kit/arkhai-payments/tests/test_buyer_term_context.py`;
  `domains/vms/buyer/tests/test_recurring_option_selection.py`,
  `domains/bare_metal/buyer/tests/test_recurring_options.py`, and the API-credits buyer's
  `tests/test_settlement_composition.py`, each refusing at selection and at approval.
  Done: `PaymentApproval` matches the authority for all three buyers, and replays a mandate
  the payments service already holds as approved (D20). Outside the plan: the
  `buyer-orchestration` delta amends the requirement that forbade ranking at approval, and a
  resumed VM settlement resolves its run's waivers and recommendations
  ([design](design.md#what-implementation-found)). Unit: the files the task names, each
  refusing at selection and at approval; application integration: `test_watchdog_buy.py`, a
  lost approval resumed.
- [x] 8d.3 Add the "Rule system" row to the approval display of all three buyers: the name,
  or "none named; the authority's default applies" (D20). Verify, unit:
  `kit/settlement-runtime/tests/unit/test_buyer_terms.py`, both forms, and one case in each
  buyer's suite over the display it prints.
  Done: `rule_system_row` words the row once. An API-credits buy run with `--yes` shows no
  approval display, so no row. Unit: both forms in the kit and in each buyer's display; the
  VM command's in `test_watchdog_buy.py` (application integration).
- [x] 8d.4 Verify the section: `make -C kit/deal-lifecycle test`, `make -C
  kit/arkhai-payments test` and `make -C kit/settlement-runtime test` (unit), the buyers'
  suites through `make test-domains` (unit), one application-integration case in
  `domains/vms/storefront/tests/integration/test_watchdog_buy.py` or beside it, the buyer
  buying from the running storefront an option naming the rule system its entry states, and
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: the purchases section 8c names, whose buyers take the recommended rule system
  from section 8g on.
  Done: `run pre-commit` passed; deal-lifecycle 126, arkhai-payments 383, settlement-runtime
  324, the VM buyer 360 (1 skipped), the bare-metal buyer 90, the API-credits buyer 40, the
  VM storefront 1198 unit and 784 integration. Application integration:
  `test_watchdog_buy.py`, the buyer buying an option naming its entry's rule system and
  refusing another. Two fresh-context checks; every finding taken but one, none open.
  End-to-end, confirmed as planned.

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
  authenticated read succeeds; a registry unread is `RegistriesUnread`, in
  `kit/deal-lifecycle`. A description of another authority fails at `configuration`, which
  D19 and the requirement say. Unit and library integration: the kit, 186 passed, each
  scenario, no token in any outcome, both reads under the credential's CA bundle over real
  TLS.
- [x] 8e.2 Give `kit/storefront` the caller's side once, for the three storefronts: the entry
  `RegistryDisputePolicy` resolves for an authority as the running storefront resolves it,
  no registry read where a local entry settles it, a registry unread where one it needs
  failed, and not offered where none names the authority or registries differ over it (D18,
  D19). Verify, unit: `kit/storefront/tests/unit/test_dispute_configuration.py`.
  Done: `offered_entry` in `dispute_configuration.py`; an unread registry is reported only
  where it decides the answer ([design](design.md#what-implementation-found)). Unit:
  `kit/storefront` 169 passed.
- [x] 8e.3 Wire the command in the VM, bare-metal and API-credits storefronts, each a thin
  command reading its registries through the client factory its publication uses, its help
  naming the new steps and what it contacts (D19). Verify, unit, through each command
  module's factories: `domains/vms/storefront/tests/unit/cli/test_check_mediation.py` and
  its twins `domains/bare_metal/storefront/tests/test_check_mediation_cli.py` and
  `domains/apicredits/storefront/tests/unit/test_cli_check_mediation.py`, a success, each
  new step's failure and exit code; static configuration: the VM chart's render test, the
  check pod carrying the identity credential and registry settings the registry read needs.
  Done: three thin commands over the client their publication builds. The API-credits one
  reads no registry where discovery is off, as its server does. Unit: the three files;
  library integration: `test_check_mediation_registry.py` in each, a registry that refuses
  the connection and one with no pin; static configuration: the check pod's credential and
  registries. No test reads a registry that answers; the Helm release's pod does (11.8).
- [x] 8e.4 Verify the section: `make -C kit/arkhai-mediation test`, `make -C kit/storefront
  test`, the storefronts' suites through `make test-domains`, `make
  test-deployment-packaging`, and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: no pipeline scenario runs the command. The local Helm release's
  mediation-check pod does, against the double, which serves a description from section 8g.
  Done: `run pre-commit` passed; the VM storefront 1202 unit (1 skipped) and 786
  integration, bare metal 817, API credits 335. `published-packages.md`'s dependency table
  gains the API-credits storefront's `arkhai-kit-deal-lifecycle`. End-to-end, confirmed: no
  pipeline scenario runs the command. Every finding of the fresh-context check was taken.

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
  Done: `evidence_item` in `evidence.py`. Unit: `test_evidence.py`, both envelopes held to
  the published schema, the first equal to what `build_append` gave before.
- [x] 8f.2 Have `build_append`, and the protocol declaring it, take the producer from the
  caller and package through 8f.1; `build_answer` and the seller's watch pass the
  Agreement's seller, and the buyer's lifecycle the Agreement's buyer, refusing before
  anything is sent where the deal names none (D21). Verify, library integration:
  `kit/arkhai-mediation/tests/integration/test_adapter.py` and `test_semantic_filing.py`,
  `kit/deal-servicing/tests/integration/test_watch_and_seller.py`, and the buyer lifecycle
  kit's integration suite, a buyer's append naming the buyer, which fails before the fix
  (`change-workflow run test-before`).
  Done: the producer is a required keyword of `build_append` and its protocol; the watch
  states the deal's seller, and the buyer's lifecycle its buyer, refusing first where the
  deal names none. `kit/deal-servicing` 0.6.1, `kit/deal-lifecycle-buyer` 0.4.1, and the
  consumers' bounds raised. Library integration: the files the task names and the buyer
  kit's `test_append.py`, whose two tests fail before the fix.
- [x] 8f.3 Verify the section: `make -C kit/<kit> test` for the four kits (unit and library
  integration), the storefronts' and buyers' suites through `make test-domains`, and
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: `e2e_vm_rate_dispute` and `e2e_bare_metal_rate_dispute`, whose contested rows
  hold the storefront's appended contest to its seller.
  Done: `run pre-commit` passed; the four kits 189, 126, 242 and 67. End-to-end, confirmed:
  the contested evidence rows hold the storefront's contest to its seller. No scenario
  appends a buyer's evidence, so none exercises the corrected producer. The fresh-context
  check found no bug.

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
  Done: `Ruling.adjudicator`, stated with its basis and with no other, recorded on both
  ruled entries a ruling can write. Unit: `test_models.py`, each mismatch; application
  integration: the refusal posted as raw JSON, and the entries read through the mediation
  client.
- [x] 8g.2 State the double's rule systems and default in `fixtures/authority.toml` and serve
  the public description at its root from its configuration: a default whose chain is empty,
  as the packaged one's is, and a named one whose chain holds the mechanical rules with
  revisions, then `contested-payer-end`, taking `delivery_end` and `effects` (D23). The
  double still rules only what a scenario programs, and its README says the chains describe
  and rule nothing. Verify, application integration: the kit's client describing the double,
  the vendored schema admitting it; `check_mediation_access` passing against it for the named
  rule system and failing at `rule_system` for one it does not hold.
  Done: the named rule system is `mechanical-and-contested`. The fixture states what an
  authority chooses, held whole to the published `Description` at start. Application
  integration: `test_description.py`; unit: `test_fixtures.py`.
- [x] 8g.3 Name that rule system in the recommendation every lane's registries and the local
  Helm release's registry serve (D23). Verify, static configuration: the recommendation held
  equal to the fixture, the name among its rule systems, by
  `tools/mediation-lane-double/tests/unit/test_lane_profile.py`,
  `scripts/tests/test_committed_stack_values.py` and
  `scripts/tests/test_change_build_and_helm_targets.py`.
  Done. Static configuration: the lanes' registry profile, the Helm values and the fixture
  held equal, by the files the task names and `helm/tests/test_release_topology.py`.
- [x] 8g.4 Verify the section: `make test-lane-double-controls` and `make
  test-mediation-lane-double` (unit and application integration), `make
  test-deployment-packaging`, and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: every scenario settling through `arkhai.payments.v1` carries the term from
  registry to Agreement — the VM and bare-metal purchase, servicing, watchdog and dispute
  scenarios, `e2e_vm_payment_deal`, `e2e_bare_metal_payment_deal` and
  `e2e_credits_payment_deal`; the Helm release's mediation-check pod reads the double's
  description.
  Done: `run pre-commit` passed; the controls 190, the double 129. `lane-double-controls`
  and `mediation-lane-double` are 0.4.0. End-to-end as planned, validation's to show (11.8).
  Triage of review 67, C1: the double refuses a claimed end its time has not reached (D24).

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
  Done: `basis` has no default, and an adjudicator is compared as absent where the caller
  names none. Unit: each assertion failing on another basis, another adjudicator and an
  unexpected one.
- [x] 8h.2 Program the contested case's and the contested evidence's lane rulings as
  `contested-payer-end`'s, in both compute domains, their effects in D6's order; the rows
  modelling a person's decision, the seller that never files among them, keep `operator`
  (D6, D23). The stages' names and prose say who rules. Verify, unit:
  `tests/unit/test_dispute_coverage.py` and the assertions' cases.
  Done: `contested_payer_end_ruling` builds both rulings, taking the adjudicator from the
  double's description under the Agreement's own rule system. The seller that never files
  keeps `operator`. Unit: a new `test_rate_dispute_rulings.py`. Outside the plan: the delta
  amends "A dispute on a running rate deal is qualified in both compute lanes", which had an
  operator rule the contested case.
- [x] 8h.3 Attach the stop's signed snapshot to the buyer's filing in the contested evidence
  stages: read as the payments client verified it, its bytes the JCS of the whole signed
  object, its producer the payments service's identity and its time `observedAt`, packaged
  by 8f.1's function, as the watchdog's observation now is; the harness's own
  `market_evidence` is deleted (D21). Have `assert_contested_evidence` expect both items on
  the buyer's entry and claim nothing of the snapshot but that it was filed. Verify, unit:
  `tests/unit/test_mediation_helper.py`, the packaged bytes parsing back to a signed snapshot
  that `verify_snapshot` accepts; `test_producer_dispute_assertions.py`, a missing and an
  altered snapshot failing.
  Done: `verified_snapshot` reads as the payer does, and the filed object keeps exactly the
  fields the service sent. Unit: the filed bytes parse to a signed object that verifies; a
  missing, altered or mis-hashed snapshot fails.
- [x] 8h.4 Verify the section: `make test-e2e-unit` (unit) and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: `e2e_vm_rate_dispute` and `e2e_bare_metal_rate_dispute`, the contested case,
  the contested evidence and the seller that never files in each.
  Done: `make test-e2e-unit`, 1926 passed, 1 skipped, then 8; `run pre-commit` passed.
  End-to-end confirmed as planned, with `test_lost_filing_answer.py` beside them;
  validation's to show (11.8). Every finding of the fresh-context check was taken.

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
  Done: each module declares `RULE_SYSTEM_NEED`, and one fixture, `rule_system`, checks it
  ahead of every hold; a need also asks that the rule system accept `delivery_end`. Unit:
  each need met and unmet, none recommended, a name not held, a description refused, and
  each declaration held to D23's table.
- [x] 8i.2 Once the deal is bought, have each of those modules assert, beside its authority
  check, that the Agreement names that rule system; a deal naming another or none fails the
  observations that rest on it rather than leaving them unproven (D23). Verify, unit: the
  same file, each case.
  Done: the check stands before any stage that files, contests or rules. Unit: each checking
  stage failing on a deal naming another rule system or none.
- [x] 8i.3 Have the two contested modules' ruling stages expect basis `adjudicator` and
  `contested-payer-end`, name what they wait for as the adjudicator's ruling in their stages,
  logged observations and unproven reasons, and file through 8h.3's stages (D6, D21). A case
  ruled with another basis, or by another adjudicator, fails. Verify, unit: the same file,
  the outcomes with no ruling, an adjudicator's and an operator's.
  Done: the observations are logged as "the adjudicator's ruling" and "the adjudicator's
  ruling on a payer-stopped part". The contested claim's end is the later of the runner's
  clock and the first period's end, and no stage waits for one clock to pass another's
  (triage of review 67, C1). Unit: a ruling by the adjudicator made; by an operator or
  another adjudicator failed.
- [x] 8i.4 Rewrite the requirements in `README.md`, "Live verification", per compute domain:
  the rule system the registry recommends and the authority holds, its chain and accepted
  dispute types, the two rulings of `contested-payer-end` in D6's order and that it exists
  only in the authority's test and mock modes, and the attached snapshot; retire the ruling
  policy and `automatic_rulings`. The marker descriptions in `pyproject.toml` follow (D2, D6,
  D23). Verify: `make check-doc-citations
  CHANGE=qualify-per-period-bare-metal-and-setup-charges`, and `git grep` finding
  `automatic_rulings` only in archived changes, `docs/attachments/`, this change's own
  documents and `openspec/specs/deal-lifecycle/architecture.md`, which 11.9 rewrites.
  Done; `make check-doc-citations` passed. `automatic_rulings` remains in one test, whose
  case is that a description carrying the retired member is refused. The bare-metal modules
  file nothing and need no rule system.
- [x] 8i.5 Verify the section: `make test-e2e-unit` (unit), each live module collected and
  skipping as blocked where the run names no live target, and `change-workflow run
  pre-commit qualify-per-period-bare-metal-and-setup-charges` passing.
  End-to-end: none in a lane; `e2e_vm_live_dispute` and `e2e_vm_live_rate_servicing` are the
  coordinator's (section 9), and their lane twins `e2e_vm_rate_dispute` and
  `e2e_vm_rate_servicing` run the shared stages.
  Done: `make test-e2e-unit`, 1991 passed, 1 skipped, then 8; the two markers collect 401
  tests and skip with no target; `run pre-commit` passed. End-to-end confirmed: the
  coordinator's.
  Triage of review 67, C1 and C2 (D24): a filing refused near its claimed end is pending and
  sent again under its one key, in the adapter, in the storefront's and the buyer's repeats
  and in the live stages; the double refuses the same. Library integration: the mediation
  kit 198 passed, `kit/deal-servicing` 243, `kit/deal-lifecycle-buyer` 68; application
  integration: the double 130; unit: `make test-e2e-unit`, 1997 passed, 1 skipped, then 8;
  `run pre-commit` passed. No lane meets the refusal, since a lane's parties share one
  clock, and no live run has shown it.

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
  Done, and superseded by the triages of reviews 67 and 86: the rows' commits are those of
  the evidence requirements table.
- [x] 8j.2 Verify the section: `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end: none; the section
  records the requirements the coordinator's run reads.
  Done: `run pre-commit` passed. End-to-end confirmed: none. Triage of validation 69, A1:
  `test_pack_chart.py` draws another port when Docker cannot publish one
  ([design](design.md#what-implementation-found)); its remaining failure is an unowned row
  in the change index.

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
  Done: `live-verification.md`, written from the coordinator's messages (workflow log, seq
  115 and 121) and taken in good faith: the commits, the runs and each observation's
  outcome, with the run's own identifiers left out. Evidence on production's rule system is
  not required (D7, the owner's decision after the first run); the file keeps the
  coordinator's report of it as finding 6.
- [x] 9.2 Record each observation's outcome against the evidence requirements table, and
  apply D9: every row but the paid-out case's made; the paid-out case made or unproven
  naming its requirement; a contested ruling made only with basis `adjudicator` by
  `contested-payer-end` (D6); a failure on the site's end before the buyer's case or the
  setup charge alone held goes to section 10; a failure in what D17 to D24 add is this
  change's own defect, fixed here with the lowest-level test that shows it; any other
  failure goes to triage, returning to the change that owns the code (D9). Verify: the table names an
  outcome for every row, one row for each observation a module logs.
  Done: every row is made, the paid-out case's among them; two failed at `b9ec3c642` and
  were made at `fab70fa3f`. Their causes, and what the live runs differed in from the lanes,
  are corrected in the stages, the evidence assertion and the double, with no product code
  changed ([design](design.md#what-implementation-found)). Unit: `surrendered_end`,
  `expected_end` and the mapping item's cases. Held by no test: the stage's read of the
  snapshot, a ruling before that read, the watchdog's relaxed instant, and the kept clients'
  transport. `e2e-tests/README.md` requires a storefront holding no open listing of an
  earlier run.
- [x] 9.3 Verify the section: `make check-public-content` on the staged summary and
  `change-workflow run pre-commit qualify-per-period-bare-metal-and-setup-charges`
  passing. End-to-end: the modules of the evidence requirements table, run by the
  coordinator; no pipeline lane runs them.
  Done. End-to-end: the coordinator's runs, every row made. `make check-public-content` and
  `run pre-commit` passed; `make test-e2e-unit`, 2014 passed, 1 skipped, and 8 library
  integration.

Handoff of section 9:

- The owner decided that the rows made at `b9ec3c642` stand, and that no evidence from
  production is required: D7 is met by the two mechanical rulings the table observes.
- End-to-end, corrected: beside the coordinator's modules, the double's mapping item and the
  two shared contest stages run in `e2e_vm_rate_dispute` and `e2e_bare_metal_rate_dispute`,
  and the kept clients' transport in every lane.
- Seen and left: a storefront that has already recorded the payer's stop when the surrender
  arrives selects the stop and signs no claim, as the specification says ("An earlier
  selected end MUST suppress the claim"), and the live stage would fail there at its
  acknowledgement; the module's holds keep the storefront from reading payments between the
  two.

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
  Done: it matches, so neither the double nor the assertion changed. The live revision, for
  a site's end 63 s before the payer's stop, reversed 140000 USD/6 and left nothing held, at
  70000 a period: the stop effect one period, the penalty the other. The site's-end rows are
  described as qualified in both lanes, bare metal's by the VM row's live twin. The
  surrender's ruling in that run reversed nothing, so the buyer's-end rows stay unqualified.
- [x] 10.2 For the setup charge alone held: the same for the penalty's rule taking a
  delivered deal's setup charge, the double's penalty rule and the assertion, and for
  `test_penalty_above_holdings.py`, which the same rule rules (D9).
  Done: it matches. The module logs the observation only once `assert_payee_filing_ruled`
  holds the authority's record and payments to the double's rule. The setup penalty is
  described as qualified; no live run has seen one penalty take two parts, which
  `test_penalty_above_holdings.py`'s descriptions say. Outside the plan: the delta amends
  "The remaining rate rows are qualified on lane time", which required these rows described
  as unqualified.
- [x] 10.3 Verify the section: the double's tests (`make test-mediation-lane-double`,
  unit and library integration) and `make test-e2e-unit` (unit) where code
  changed, and `change-workflow run pre-commit
  qualify-per-period-bare-metal-and-setup-charges` passing. End-to-end:
  `e2e_vm_rate_dispute` and `e2e_bare_metal_rate_dispute`, which validation's pipeline
  run must show passing.
  Done: `run pre-commit` passed, the double's suite and `make test-e2e-unit` (2014 passed, 1
  skipped, and 8) among it. End-to-end: validation's (11.8).

Handoff of section 10:

- The change index loses its row on the setup penalty, and of the row on the reversal only
  the payee's revision: no live run has shown the reversal past a buyer's surrender.
- Triage of review 86 (F2), no live run repeated: each row of the evidence requirements
  table has its own minimum commit, `4ef03c3ae` for the three section 9 changed and
  `8cf1ea0e0` for the other twelve. A later commit moves only the rows that run what it
  changes.

## 11. Closeout

- [x] 11.1 Comment hygiene: run `change-workflow check change-names
  qualify-per-period-bare-metal-and-setup-charges`, `change-workflow check
  task-references qualify-per-period-bare-metal-and-setup-charges` and `make
  check-comment-hygiene`, and read the comments the change added in `e2e-tests`,
  `helm/charts`, `kit`, `core/registry`, `core/storefront-client`, `domains`, `scripts`,
  `tools/lane-double-controls` and `tools/mediation-lane-double`; any finding returns the
  change to implementation.
  Done: the three checks pass. All 569 comment lines the change added were read; none
  describes history or names the change.
- [x] 11.2 Import placement: check the imports the change added in the paths 11.1 names; one
  that should move returns the change to implementation.
  Done: the change adds seven function-level imports, all in the three storefronts'
  `cli.py`, each with its reason beside it: the settings resolve once `--config` has run, and
  only a check that reads a registry loads publication's modules. None should move.
- [x] 11.3 Documentation compliance: re-check D1–D24 against
  [`openspec/README.md`, "Documentation placement"](../../../README.md#documentation-placement)
  and the workflow's placement rules, and confirm each permanent document written
  describes the current state with no wording relative to the change.
  Done: D1–D24 each have the permanent home the design promotion record names, or none with
  the reason (D12, D16). Beyond 11.9's list,
  `openspec/specs/storefront-publication/architecture.md` said a missing dispute window
  refuses the whole candidate, which D18 makes false, and is corrected. The documents
  written were reread for wording relative to the change and for records of work cited as
  sources.
- [x] 11.4 Narrative compression: shorten completed-task notes to final behaviour,
  material validation evidence, unresolved or deferred work, and permanent
  destinations, moving any rationale into `design.md` first.
  Done: the notes of sections 1 to 10 are cut to final behaviour, evidence, deviations and
  deferrals. The defects fixed outside the plan, what differed live and the interface
  choices settled in implementation moved to `design.md`, "What implementation found".
- [x] 11.5 Roadmap currency: in `docs/development/ROADMAP.md`, Goal 8 — remove this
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
  Done: Goal 8 as the task lists it. The row for a case over paid-out money observed live is
  not added, since that observation was made (9.2).
- [x] 11.6 Campaign index currency: update this change's row in `openspec/changes/README.md`;
  under converge's unowned work, remove the row on the double's setup penalty, which section 10
  retired, and cut the row on its reversal to the buyer's surrender case, the payee's revision
  being qualified (D9); confirm the row on a buyer's command
  filing a contested case states only the gap that remains, the append's producer and the
  harness's second envelope being done (D21); run `make check-change-index`. Name
  the update in the design promotion record.
  Done: the change's row and Goal 8's introduction restated; the setup-penalty row removed;
  the reversal row cut to the buyer's surrender; the buyer's-command row states only the
  command that is missing. `make check-change-index` passed. The status stays `in closeout`.
- [x] 11.7 Packaging: run `make check-packaging` and resolve every failure; run `make
  check-architecture-change CHANGE=qualify-per-period-bare-metal-and-setup-charges`.
  Done at `f7ddcf88b`, through `change-workflow run pre-archive`: `make check-packaging`
  passed and `check-architecture-change` found no row the change owns. The change touched no
  agent skill.
- [x] 11.8 End-to-end pipeline: record the pipeline run the latest passing validation
  gathered, its result, and the scenarios exercising the change — `e2e_bare_metal_rate_servicing`
  with its setup baseline, the bare-metal rows under the lane's `setup = true`,
  `e2e_vm_rate_dispute` and `e2e_bare_metal_rate_dispute` with their adjudicator's rulings
  and section 10's corrections, and the payment scenarios of all three lanes, whose deals
  name the lanes' rule system, `e2e_credits_payment_deal` among them — with the local Helm
  release's mediation-check pod from the same validation, and name the live modules as the
  coordinator's evidence, in no lane.
  Done: unrun on the merged code. The owner waived the pipeline, local and Helm evidence for
  the merged `f7ddcf88b` (workflow log, seq 140), so validation 99 assessed none, and no
  change owes the run. Each side of the merge passed the pipeline on its own: this change at
  `0a586b03f` (validation 93), and `dev` in run 52594145739 of `3a697cada`, whose tree is
  `6fc289da6`'s. The merged tree passed every suite and the packaging checks in the merge's
  pre-commit run.
  Validation 93's run, of the code before the merge: its jobs `e2e-vm`, `e2e-bare-metal`,
  `e2e-apicredits` (4 passed) and `native-ansible-gate` (19 run, none failed) passed. Their
  log prints no scenario name; the scenarios the task lists are the ones the lanes' marker
  expressions select, section 9's and 10's owed lane rows among them. Helm, in the same
  validation: the local release's payments check and mediation-check pods passed.
  The live modules are in no lane. They are the coordinator's evidence, every row made:
  `docs/attachments/qualify-per-period-bare-metal-and-setup-charges/live-verification.md`.
- [x] 11.9 Promotion: write the permanent documents and complete the design promotion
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
  Done: every document the task lists, and the design promotion record. Written beyond the
  list: `docs/guidance/repository/deterministic-tests.md` (11.10).
- [x] 11.10 Guidance placement: read the guidance 11.9 wrote in
  `docs/guidance/repository/qualification-evidence.md` against the layer test — a rule
  of this repository, not engineering guidance — and
  `contracts.md` in `openspec/specs/deal-lifecycle/` as an exception beside the one
  capability it applies to (D22), and run `make check-guidance`.
  Read too, against the same test, round 1's triage edits (1.4, 8.2):
  `chart-render-tests.md`'s paragraph on the bare-metal render test,
  `package-versions.md`'s chart examples left out of the package, and
  `wheelhouse.md`'s upgrade held to the declared version, which may belong beside
  `packaging-uv.md`, "Refreshing a same-version wheel", as engineering guidance.
  Done. The two sections of `qualification-evidence.md` name this repository's modules,
  attachments and runbook, so they are repository guidance; `contracts.md`'s exception
  applies to one capability and sits beside it. `chart-render-tests.md`'s and
  `package-versions.md`'s edits name this repository's charts and tests.
  `deterministic-tests.md` said a storefront refuses a report for a reservation it holds no
  deal on, which parks the site's destination; it answers `no_deal`, and the sentence is
  corrected. `make check-guidance` passed.
  For the closeout review, not settled here: `wheelhouse.md` holds an upgrade to the
  declared version, `--upgrade-package <name>==<version>`, where `packaging-uv.md`,
  "Refreshing a same-version wheel", names the bare flag. The reason, that a package index
  may hold a newer release, holds in any repository that publishes what it also builds, so
  the rule may belong there as engineering guidance.
- [x] 11.11 Documentation citations: run `make check-doc-citations
  CHANGE=qualify-per-period-bare-metal-and-setup-charges` and `change-workflow check
  citations qualify-per-period-bare-metal-and-setup-charges` and resolve every match,
  then `change-workflow openspec validate qualify-per-period-bare-metal-and-setup-charges
  --strict`.
  Done: the three commands pass, and `run pre-commit`.
- [x] 11.12 Archival: `change-workflow openspec archive
  qualify-per-period-bare-metal-and-setup-charges -y`, merging the deltas into
  `deployment-state`, `deal-lifecycle`, `settlement-configuration`, `registry-discovery`,
  `buyer-orchestration` and `test-compatibility`; then read each merged
  `spec.md` against what the change shipped and fix text behind it there.
  Done: archived, exit 0, no link reported. Seven specifications merged, the seventh
  `storefront-publication`, whose delta the list above omits: 5 requirements added, 16
  modified, each there once and as its delta states it. Read against the code, four
  statements no delta carries are corrected in the permanent text ([design](design.md#design-promotion-record)),
  with `deal-lifecycle`'s companion, which sent every claim the mechanical rules do not rule
  straight to an operator, and one clause of the chart example's scenario worded relative to
  the change.
