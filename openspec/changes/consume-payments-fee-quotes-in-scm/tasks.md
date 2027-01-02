# Tasks

Sections 1 to 7 change no fee behaviour of a running storefront or buyer: every mandate is still
derived and checked with the configured `fee_bps` (`design.md`, D11). They are built, and their
notes stand as written. What the reviewed design changed in them since is work of later sections,
and each reworked section's correction note says which:
- sections 8a, 9 and 9d rework section 3's preparation;
- sections 8b and 9e rework section 5's prepared request, and 9e section 6's loader;
- sections 9a and 11 rework section 7's approval, and sections 9b, 9e, 11a and 11b its resume.

Sections 8 to 15e are held. None starts until the signed fee-quote contract and its vectors, the
approval timeout's and its recovery's and the buyer's signature's included, are published and
reviewed, their source has an approved public provenance, and its exact schema pin is verified
(`design.md`, D8 and D11), which section 8 checks first. Closeout then waits on section 15e: every
observation of the paired run of both real services in test mode, a quote held across a scheduled
rate change and a bad signature refused among them, which also gates integrated development
acceptance and the first release with fee quotes (`design.md`, D22). Notice to sellers and the
activation of any rate are separate gates outside this change, and meeting a gate here opens
neither: no task here gives notice, steps a live rate, changes a hosted configuration or touches a
live deal, and the lanes' rates are synthetic. An explicit fee and a provider without quotes stay
unset in every committed profile outside the scenarios that need them.

Each section that changes a package's contents
bumps that package's version once on this branch, as
[`package-versions.md`, "A version changes when its contents change"](../../../docs/guidance/repository/package-versions.md#a-version-changes-when-its-contents-change)
and "Before 1.0.0" give it, leaving a version this branch already bumped as it is; the
`after-functional-change` hook runs `make lock`. Open pull request #387 also changes
`kit/arkhai-payments` and the lock files: the first edit to either rebases on it, or settles the
version with it, before it is made (`design.md`, "Risks / Trade-offs").

## 1. Await a preparation step at acceptance, and never in a preview

Delivers the negotiation runtime's awaited preparation step, run after `_fix_acceptance_time` and
before `build_artifacts` on every acceptance path and never in the opening preview: D1 (the seam
and "The opening preview runs no preparation step"), and the delta requirement "The storefront
obtains the fee quote at acceptance and fails closed" in its ordering and its refusal recording
nothing. Touches `kit/negotiation-runtime` only: `src/market_negotiation_runtime/runtime.py`,
`pyproject.toml`, `tests/unit/test_runtime.py`, `tests/unit/test_opening_preview.py`.

- [x] 1.1 In `runtime.py`, add an optional awaited hook to `NegotiationDomainHooks`, the
  acceptance preparation step, taking the repository and the `Acceptance` with its acceptance time
  fixed and returning the `Acceptance` carrying what it prepared, which `build_artifacts` then
  reads. Make `_accepted_artifacts` asynchronous and run the hook in it, so all four acceptance
  paths await it before building any accepted artifact or making any write: the opening
  (`_plan_opening`), the buyer's acceptance and the seller's accepting decision in
  `continue_negotiation`, and `accept_administratively`. A domain supplying no hook builds its
  artifacts as today. A refusal the hook raises propagates before the first write, so the thread
  stays open. (D1.)

  Done: `NegotiationDomainHooks.prepare_acceptance` (type `PrepareAcceptanceHook`, exported) takes
  `(repository, acceptance)` and returns the `Acceptance`, whose new `prepared` field carries what it
  prepared (`None` where a domain prepares nothing). `_accepted_artifacts` is an async static method
  returning `(acceptance, artifacts)`, and every caller continues with the returned acceptance, so
  `_commit_acceptance`, `place_hold` and `persist_artifacts` see the prepared one. On an accepting
  opening the step runs inside `_plan_opening`, before `create_negotiation_thread`; on the seller's
  accepting decision it runs before the buyer's counter message is appended, so a refusal leaves the
  transcript as it was.
- [x] 1.2 Have `preview_opening` plan without the preparation step: on an accepting decision it
  neither awaits the hook nor builds the accepted artifacts that need what the hook prepares, and
  reports its decision, amounts and strategy as today. Its docstring says the preview never runs
  the preparation step. (D1, "The opening preview runs no preparation step";
  `market-composition`'s "Kit-owned synchronous negotiation runtime", scenario "An opening is
  previewed".)

  Done: `_plan_opening(..., preview=True)` still fixes the acceptance time (so a bad `start_utc` or a
  `resolve_acceptance` refusal is still reported), never awaits the step, and on an accepting
  decision builds no accepted artifact when the domain supplies a step; a domain with no step
  previews exactly as before, accepted artifacts included.
- [x] 1.3 Extend `tests/unit/test_runtime.py`, a unit test over the runtime with fake hooks and
  repository:
  - on each of the four acceptance paths, the hook is awaited once after the acceptance time is
    fixed, and `build_artifacts` receives what it prepared;
  - a hook raising a retryable refusal leaves the thread open, with no agreed terms, hold,
    artifact or terminal state recorded, and a later acceptance gets a new `accepted_at`;
  - a domain with no hook accepts as before.

  Extend `tests/unit/test_opening_preview.py`: a preview of an accepting opening never awaits the
  hook and records nothing. (D1.)

  Done (unit, 74 passed): `PreparationStep` records each call with the writes made before it;
  `test_an_accepting_opening_awaits_the_preparation_step_before_any_write` and
  `test_each_continued_acceptance_awaits_the_preparation_step_before_any_write[buyer|seller|admin]`
  show one await after `accepted_at` is fixed and before any write, and the builder receiving
  `prepared`; `test_a_refused_opening_preparation_records_nothing` and
  `test_a_refused_preparation_leaves_the_thread_open_and_a_retry_fixes_a_new_time[...]` show a
  refusal recording no thread, message, agreed terms, hold, artifact, event or terminal state, and
  a later acceptance getting a new `accepted_at`;
  `test_a_domain_with_no_preparation_step_builds_its_artifacts_unprepared[...]` the hook-less path.
  `test_preview_of_an_accepting_opening_never_runs_the_preparation_step` shows the preview awaiting
  nothing, building no accepted artifact and recording nothing. The refusal the tests raise is a
  neutral `NegotiationUnavailableError("preparation_unavailable")`: the runtime knows no mechanism.
  `change-workflow run test-before` against the round's base: every test of `test_runtime.py`
  fails, as collected — the harness passes `prepare_acceptance`, which the base's
  `NegotiationDomainHooks` does not have — which shows less than a behavioural failure.
- [x] 1.4 Bump `arkhai-kit-negotiation-runtime`'s version
  ([`package-versions.md`](../../../docs/guidance/repository/package-versions.md)).

  Done: 0.6.4 → 0.7.0 (new public API). Outside the plan's file list, because the three storefronts
  pin the runtime exactly: their pins move to `==0.7.0`, so each storefront's contents change and
  it is bumped here, once for the branch, by a minor (the later sections change them
  incompatibly): VM 0.33.0 → 0.34.0, bare metal 0.34.0 → 0.35.0, API credits 0.25.0 → 0.26.0. The
  VM storefront pins the bare-metal storefront exactly, so that pin moves to `==0.35.0`. Task 4.4
  leaves these versions as they are. The relock rewrote the storefronts' locks; open pull request
  #387 (base `dev`, still open and unmerged, and claiming `arkhai-kit-arkhai-payments` 0.10.0
  against a `dev` that already carries 0.10.3) also edits those locks, so whichever lands second
  relocks — a lock is regenerated, never merged by hand.
- [x] 1.5 Verify:
  - `kit/negotiation-runtime`'s unit suite passes, `test_runtime.py` and `test_opening_preview.py`
    among them (unit);
  - the three storefronts' negotiation suites pass unchanged, with no composition supplying the
    hook (application integration through the typed client):
    `domains/vms/storefront/tests/integration/test_payment_settlement.py`,
    `domains/apicredits/storefront/tests/integration/test_payment_settlement.py` and
    `domains/bare_metal/storefront/tests/test_http_negotiation.py`;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: every paid scenario's acceptance passes through the changed runtime with no hook
  supplied, among them `e2e_vm_payment_purchase`, `e2e_bare_metal_payment_deal` and
  `e2e_credits_payment_deal`, and must pass unchanged. No scenario exercises the hook, since no
  composition supplies it until section 10, and none is owed here.

  Done: `make -C kit/negotiation-runtime test` passed (unit, 74 passed). Application integration
  through the typed client, each storefront's environment holding runtime 0.7.0: VM
  `test_payment_settlement.py` 25 passed, API credits `test_payment_settlement.py` 12 passed, bare
  metal `test_http_negotiation.py` 55 passed. The end-to-end paragraph above is confirmed: the three
  storefronts compose no step, so every paid scenario accepts through the hook-less path, and none
  is owed.

  `change-workflow run pre-commit` (with `--base feat/improve-seller-quickstarts`): the lock hook,
  `check-packaging`, the change's index, task, skill, specification-index, decision, comment and
  guidance checks and its strict OpenSpec validation pass. `make test` ran three times:
  - first, it failed on `test_a_refund_recorded_before_issuance_start_stops_issuance`, fixed below;
  - second, it failed on `test_exact_retries.py::test_a_close_retried_after_a_later_write_changes_nothing`
    (API-credit storefront), a defect outside this change recorded in the handoff; the test passes
    on its own;
  - third, every suite passed until `test-deployment-packaging` stopped for want of a `helm`
    binary in this environment.

  With Helm v4.3.0, as `.helm-version` pins it, `make -k` over the targets the third run never
  reached passed them all: `test-deployment-packaging` (Helm render tests included),
  `test-frp-grant-admission`, `test-injected-time`, `test-keyset-aead`, `test-request-replay`,
  `test-eventing` and the four lane-double targets. `make check-repository`'s citation check fails
  inside the hook only because it runs `scripts/check_citations.py` under `/bin/sh`: the Makefile
  reads the interpreter from the shebang of this environment's `change-workflow` wrapper, a shell
  script. Run with the workflow's Python, it passes ("every citation the check reads resolves").

  Outside the plan: `test_a_refund_recorded_before_issuance_start_stops_issuance` in
  `domains/apicredits/storefront/tests/integration/test_payment_settlement.py` waited a fixed 50 ms
  for the settlement to reach its issuance claim before recording the refund, and failed under the
  whole suite's load. It now waits on an event the gated claim sets (12 passed, three runs).

  Handoff:
  - **Promotion destination D1's list lacks.** The fresh-context check found that the runtime's
    preparation step, and the preview's exception for it, belong in
    `openspec/specs/market-composition/architecture.md`, "Negotiation runtime composition", beside
    the hooks it lists. D1's promotion list does not name that companion; closeout should add it.
  - **Defect outside this change.** The API-credit storefront's re-run `close_listing` on a closed
    listing rewrites its `updated_at`. An exact retry that lands in a later second than the close
    changes the state, and the double-dispatch harness then fails. The fix belongs in the
    publication runtime's close (a shared kit and its pins), which is not small beside this change.
    The close route of the API-credit storefront is `kit-owned-storefront-shell`'s to rebuild; the
    triage places the defect.
  - **Environment.** A full `make test` here needs `cargo` (the API-credit middleware suites), `bunx`
    (the OpenSpec validation) and `helm` on `PATH`. It takes about 80 minutes, so each section's
    pre-commit is costly; the next session should start it in the background early.

## 2. Keep verified fee quotes in a kit-owned table under a configured retention

Delivers the payments kit's quote store, its migration segment and its retention: D5 (storefront,
and the table's retention), and the delta requirements "The storefront retains the signed fee
quote" (the table, its keys and its pruning) and "Payments configuration separates accounts and
credentials" (`fee_quote_retention_seconds` and its sweep interval). Touches `kit/arkhai-payments`
only:
- new modules: `src/market_arkhai_payments/quote_store.py`,
  `src/market_arkhai_payments/migrations.py` and `src/market_arkhai_payments/quote_retention.py`;
- changed: `src/market_arkhai_payments/settlement_config.py`, `src/market_arkhai_payments/__init__.py`
  and `pyproject.toml`;
- tests: new `tests/test_fee_quote_store.py`, and `tests/test_settlement_config.py`.

- [x] 2.1 Settle `kit/arkhai-payments`' version and lock edits with open pull request #387 before
  making them: rebase on it if it has merged into the branch this change lands on, or else take
  the next version beyond the one it claims. (Index row's notes; `design.md`, "Risks / Trade-offs".)

  Done: #387 is still open against `dev` and unmerged. It claims 0.10.0, while the landing branch
  already carries 0.10.3, so this branch takes 0.11.0 for `arkhai-kit-arkhai-payments`, a minor
  (new public API, and later sections change it incompatibly). Whichever of the two lands second
  relocks.
- [x] 2.2 Add `migrations.py`: the payments kit's segment for a storefront's migration chain, as
  `market_contact_exchange_storefront.migrations` contributes one. It holds one migration creating
  the fee-quote table, keyed by negotiation ID and terms hash, with:
  - the signed quote as read;
  - its transaction ID;
  - its deadline, the quote's `expires`;
  - when it was recorded.

  Nothing else refers to its rows. (D5.)

  Done: `FEE_QUOTES`, ID `arkhai_payments_fee_quotes`, creates `arkhai_payments_fee_quotes`
  (`negotiation_id`, `terms_hash`, `transaction_id`, `signed_quote`, `deadline`, `recorded_at`;
  primary key the first two; an index on `deadline`, which retention selects by). `MIGRATIONS` is
  the segment a chain composes. Times are Unix seconds.
- [x] 2.3 Add `quote_store.py`: a store over a migrated connection that records a verified quote,
  reads the quote recorded for a negotiation ID and terms hash, and deletes the rows whose deadline
  is older than a retention window, reading the injected time source. An `indefinite` retention
  deletes nothing. The store never reads or writes `settlement_data`. (D5; "The storefront retains
  the signed fee quote".)

  Done: `SQLiteFeeQuoteStore(db_path)` runs each operation on a worker thread over its own
  connection. `record` keeps the first row under a key, since an identical quote request answers
  the quote first issued; `read`, `count_deadlines_before` and `delete_deadlines_before` are the
  rest. The cutoff comes from `quote_retention.py`, which reads the injected time.
- [x] 2.4 In `settlement_config.py`, add `fee_quote_retention_seconds`, a positive integer of
  seconds or `indefinite` with `indefinite` the default, and its sweep interval. Validation refuses
  zero, a negative number and any other value, naming the setting, following
  `market_contact_exchange`'s `retention_seconds`. Add `quote_retention.py`: the retention policy
  built from them, and one sweep cycle and its preview over the store, under a loop name and route
  name a storefront registers, as `market_contact_exchange_storefront.retention` names
  `introduction_retention`. (D5; the configuration requirement's retention sentence.)

  Done: `fee_quote_retention_seconds` (default `INDEFINITE_FEE_QUOTE_RETENTION`) and
  `fee_quote_retention_sweep_interval_seconds` (default 3600, positive) are seller-role fields of
  `ArkhaiPaymentsConfig`. The strict model refuses a string, float, boolean or null window, and
  the validator a window of zero or less, each naming the setting. `quote_retention.py` holds
  `FeeQuoteRetention`, `fee_quote_retention(config)`, `FeeQuoteRetentionSweep` (`run_cycle`,
  `preview`), and `retention_cycle` and `retention_preview`, which answer
  `{"loop", "enabled": False}` for a storefront with no sweep. The names are
  `FEE_QUOTE_RETENTION_LOOP = "fee_quote_retention"` and
  `FEE_QUOTE_RETENTION_ROUTE = "fee-quote-retention"`.

  Correction (section 4): `retention_cycle` and `retention_preview` are now
  `run_fee_quote_retention` and `preview_fee_quote_retention`, exported from the package, since
  `market_contact_exchange_storefront` exports the shorter names to the same storefront modules.

  Outside the plan's file list: the storefronts' Helm values schemas are generated from this model,
  so `make helm-values-schema` regenerated three files: `helm/values.schema.json`,
  `helm/charts/storefront/values.schema.json` and
  `helm/charts/bare-metal-storefront/values.schema.json`. Each gains the two keys, with `null`
  accepted as everywhere. A packaged schema file changed, so the charts are bumped: `storefront`
  and `bare-metal-storefront` 0.6.0 → 0.7.0, and the umbrella 0.9.0 → 0.10.0, with its dependency
  entries.
- [x] 2.5 Add `tests/test_fee_quote_store.py`, library integration over a SQLite file migrated
  through the kit's own segment
  ([`migration-chain-tests.md`](../../../docs/guidance/repository/migration-chain-tests.md)):
  - a recorded quote reads back by negotiation ID and terms hash;
  - a finite retention prunes only rows whose deadline is older than it, orphan rows included;
  - `indefinite` keeps every row;
  - `settlement_data` is never touched.

  Extend `tests/test_settlement_config.py` with the scenario "Fee quote retention is configured".
  (D5; scenarios "Quote evidence is kept by default" and "Fee quote retention is configured".)

  Done, at `tests/integration/test_fee_quote_store.py` rather than the plan's flat path, as
  [`test-placement.md`, "Integration tests"](../../../docs/guidance/repository/test-placement.md#integration-tests)
  places a kit's library integration; `tests/integration/` is a package, and the kit's existing
  tests stay flat. Library integration over a SQLite file migrated through the kit's own segment as
  a chain's baseline, under a held injected time: 5 passed. They cover:
  - read-back by key, and a repeated record keeping the first;
  - finite pruning by deadline alone: past the window, inside it and exactly at its edge. The
    store reads no acceptance, so a row whose acceptance was never recorded is pruned as any other;
    the test's orphan row is such a row by name only;
  - the default configuration's retention keeping every row;
  - a storefront table holding `settlement_data` left unchanged.

  Unit: `tests/test_quote_retention.py` (3) covers the cutoff and the loop's disabled answers given
  no sweep. `tests/test_settlement_config.py` adds 12 cases: the default, a finite window and
  interval, and refusals each naming its setting. `change-workflow run test-before` on the store
  test fails at the base as collected (no `market_arkhai_payments.migrations`), which shows less
  than a behavioural failure.

  Also outside the plan's file list, found by the fresh-context check:
  - `docs/guidance/repository/published-packages.md`'s package table gains the kit's new
    dependency, which `scripts/tests/test_publish_matrix.py` holds it to;
  - the kit's README and its `pyproject.toml` description no longer call it stateless;
  - the Makefile's `test-unit` label names both levels it runs.
- [x] 2.6 Bump `arkhai-kit-arkhai-payments`' version, as 2.1 settled it. Add its dependency on
  `arkhai-kit-schema-migrations`, and confirm `make check-architecture` admits it
  ([`package-layers.md`](../../../docs/guidance/repository/package-layers.md)).

  Done: 0.10.3 → 0.11.0, depending on `arkhai-kit-schema-migrations>=0.2.0`; `make
  check-architecture` passes. Outside the plan's file list: the bare-metal storefront and buyer
  pin the kit exactly, so both pins move to `==0.11.0`. The storefront keeps the version section 1
  gave it. The buyer is bumped once for the branch, 0.11.1 → 0.12.0, a minor because section 7
  changes it incompatibly; task 7.4 leaves it as it is. `make lock` rewrote the locks of every
  project that resolves the kit.
- [x] 2.7 Verify:
  - `kit/arkhai-payments`' suite passes, `make -C kit/arkhai-payments test` included (library
    integration and unit);
  - `make check-architecture` passes;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none exercises the store before section 4 adds it to the storefronts' chains, and
  none is owed.

  Done: `make -C kit/arkhai-payments test` passed: mypy, the vectors, the generated-model check
  and 383 tests (unit and library integration). `make check-architecture` passes. The storefronts'
  values-schema tests pass against the regenerated schemas (VM 36, bare metal 14), and
  `make -C helm test-render` passes with the bumped charts. `change-workflow run pre-commit` (Helm
  v4.3.0, `cargo` and `bunx` on `PATH`): every functional check passed, including `check-packaging`
  and the whole `make test`, as did every change check and the strict OpenSpec validation. In
  `make check-repository`, 7 of 8 checks pass; the eighth, citations, fails only on the
  interpreter, as in section 1, and passes when run with the workflow's Python. The end-to-end
  paragraph above is confirmed.

  Handoff:
  - **Switching payments off keeps the sweep, against task 4.2's wording.** The fresh-context
    check cited
    [`implementation.md`, "Operator lifecycle controls"](../../../docs/guidance/engineering/implementation.md#operator-lifecycle-controls):
    a subsystem an operator switches off keeps running the cleanup that needs neither the secret
    nor the service. Pruning recorded quotes needs neither, so `quote_retention.py` says the sweep
    keeps running while payments are switched off. Task 4.2's "with Arkhai payments disabled it
    answers disabled" is taken to mean a storefront with no `[Settlement.arkhai_payments]` section.
    That is how the VM composition already builds its payments stage: from the servicing fields,
    whatever `enabled` says. Contact exchange's sweep stops while that mechanism is disabled, which
    the rule would also refuse. That is outside this change, and noted for the triage.
  - The settings reach the Helm values schemas through `make helm-values-schema`; any later
    setting on `ArkhaiPaymentsConfig` regenerates them, and bumps the charts if this branch has not
    already done so.

  Fix (merge review 109, F2): `quote_retention.py`'s module docstring now says only what the module
  is for, as [`comments.md`, "Comments do not repeat the specification or the
  handbook"](../../../docs/guidance/engineering/comments.md#comments-do-not-repeat-the-specification-or-the-handbook)
  requires, and why quotes are kept by default moved to `FeeQuoteRetention`'s. No behaviour changes,
  so no test is added. `make -C kit/arkhai-payments test` passed: mypy, the vectors, the
  generated-model check and 472 tests (unit and library integration). `change-workflow run
  pre-commit` on tree `a28c4e93` closed `after-functional-change` passed, `pre-commit-functional`
  passed (`check-packaging` and the whole `make test`) and `pre-commit` passed, the strict OpenSpec
  validation and `make check-repository` among its checks. A fresh-context check of the diff found
  the docstring change consistent with the guidance and nothing private. Its findings were all in
  8.3's task text and D8: the package-index case, the checkout build, the one local folder, naming
  the store once, `schema/SOURCE.md`'s manual update paragraph and a line's wrapping; all fixed.

## 3. Prepare a verified quote for an acceptance behind a provisional port

Correction note: this section answers every failure `payments_fee_quote_unavailable`, compares no
explicit fee, and repeats only a transport failure, up to three times with no pause. The design now
classes the refusals, an uncoded `404` at the quote route among the seller's faults, checks an
expected fee (`design.md`, D1, D17 and D18), and paces the repeat over a 5-second bound that also
covers the storefront's clock running ahead (D1). Section 9 carries the classes and the expected fee,
and settles this section's handoff on a credential or protocol fault; section 9d carries the paced
repeat, in place of `FEE_QUOTE_ATTEMPTS`. What is recorded below is what was built.

Second correction note: this section's request names no buyer key and its verifier checks none. The
design now has the storefront name the Agreement's `buyer` principal when it asks for the quote, and
both parties refuse a quote naming no key or another (`design.md`, D26). Section 8a carries that in
the request, the quote's type, the verifier and this preparation.

Delivers the payments kit's seller preparation behind a provisional in-kit quote port, which no
deployed composition uses in this round:
- D1, the preparation's four steps, its refusal and its bounded repeat;
- D8, the one verifier's interface and its typed result;
- D5, the row written only once the quote verifies;
- the delta requirement "The storefront obtains the fee quote at acceptance and fails closed", at
  kit level.

Touches `kit/arkhai-payments` only:
- a new module, `src/market_arkhai_payments/fee_quotes.py`;
- changed: `src/market_arkhai_payments/errors.py`, `src/market_arkhai_payments/agreement.py`,
  `src/market_arkhai_payments/seller.py` and `src/market_arkhai_payments/__init__.py`;
- a new fixture, `src/market_arkhai_payments/fixtures/fee_quotes.py`;
- new tests: `tests/test_fee_quotes.py` and `tests/test_fee_quote_preparation.py`.

- [x] 3.1 Add `fee_quotes.py`:
  - the pre-fee terms of a mandate and their terms hash, `jcs_sha256` of the mandate without `fee`
    (D2);
  - the typed quote, and the typed, fully bound verified quote;
  - the provisional quote port: create as payee, and read by terms hash as payer;
  - `verify_fee_quote`, which checks the bindings and returns a verified quote or a stated failure.

  The bindings `verify_fee_quote` checks: the issuer and signature against the receipt trust pins
  at its issue time, its `livemode` against the configured mode, its terms hash, its fee as the
  mandate's, its transaction as the derived mandate's transaction ID, and its attested `at`,
  `termSeconds` and `expires` against the caller's derivation. Each caller adds only its own role's
  account check. Its signature check is provisional, against the in-kit double's signing, and
  section 8 replaces it with the published verifier behind the same interface. Every rate in the
  kit's tests and fixtures is a generic synthetic rate. (D1, D2, D8.)

  Done: `pre_fee_terms` and `terms_hash`; `FeeQuote` and `SignedFeeQuote` (strict models);
  `FeeQuoteAnswer` (status, the parsed quote, and the signed quote as read in its RFC 8785 form);
  `FeeQuoteRefused(reason)`; and `VerifiedFeeQuote` (the quote, the mandate, the terms hash and
  transaction ID, `fee_bps`, `deadline`). Also:
  - `FeeQuotePort` (`create(payee, request)`, `read(payer, terms)`, each blocking and answering
    the body as read);
  - `fee_quote_request` and `parse_fee_quote_answer`, which refuses an empty, malformed,
    unknown-status or wrong-kind body;
  - `verify_fee_quote(answer, *, mandate, at, term_seconds, trusted, livemode)`.

  The signature frame is the kit's own, `arkhai.payments.fee-quote.v1` over the quote's
  `jcs_sha256`, and its docstring says so without naming what replaces it.
- [x] 3.2 In `errors.py`, add the retryable refusal `payments_fee_quote_unavailable`, and the
  payments integration fault it carries when an answer was not a verified quote. In
  `agreement.py`, let `PaymentSettlementData` derive a mandate with a given fee, beside today's
  derivation from the configured fee, which every composition still uses. (D1.)

  Done: `PaymentsFeeQuoteUnavailable(PaymentsUnavailable)`, its `code`
  `payments_fee_quote_unavailable`, with `reason` and an optional `fault`, a
  `PaymentsIntegrationFault`. `PaymentSettlementData.with_fee(agreement, *, fee_bps,
  rate_servicing)` derives exactly as `for_agreement` does, with the given fee. `for_agreement` is
  unchanged.
- [x] 3.3 In `seller.py`, add the seller's acceptance preparation to `PaymentSellerStage`. It
  takes a quote port and the store of section 2, and returns the verified quote and its mandate:
  - derive the pre-fee terms from the accepted Agreement, attesting `floor(accepted_at)` and the
    option's approval term;
  - create the quote as payee off the event loop, in a worker thread, repeating the identical
    request on an unknown outcome within a stated bound;
  - derive the mandate with the quote's fee, verify through `verify_fee_quote`, and check that the
    storefront's account is the payee;
  - record the verified quote in the store, only once it verifies.

  An unreachable service, a refusal, a `503`, an empty, malformed, unknown-status or wrong-kind
  answer, or a quote that does not verify raises `payments_fee_quote_unavailable` and records
  nothing. A failure of verification, and an answer that is not a quote, is also reported as a
  payments integration fault. There is no path to a configured fee. (D1, D5.)

  Done: `PaymentSellerStage.prepare_acceptance(agreement, *, negotiation_id, quotes, store)`
  returns `PreparedPayment(quote, settlement_data)`. It derives the unquoted mandate (fee 0) for
  the pre-fee terms, and reads the attested `at` back from it: the mandate's `expires` is
  `floor(accepted_at)` plus the approval term. It creates the quote in `asyncio.to_thread`,
  repeating the identical request on `PaymentsTransportError` up to `FEE_QUOTE_ATTEMPTS = 3`.
  It derives the mandate with the quote's fee, verifies it, and records the row only then.

  Refusals: any other `PaymentsError` from the port (a refusal, a `503`) refuses with no fault. A
  body that is no quote, a new quote answered `expired`, and a quote that does not verify carry a
  `PaymentsIntegrationFault`.

  Differs from the plan: no separate payee check. The mandate pays the selected option's payee
  account by derivation, and the terms hash binds the quote to that mandate, so a payee check
  compares the derivation with itself and no test could reach a refusal. The fresh-context check
  found this, and the docstring says why none is made.
- [x] 3.4 Add `fixtures/fee_quotes.py`, the in-process double of the provisional port. It
  programmes, per request:
  - an issued quote, stored and returned again for an identical request;
  - an unreachable service, a refusal and a `503`;
  - an empty, malformed, unknown-status or wrong-kind answer;
  - a lost response.

  It signs with the receipt fixture's test key. (D11, "test doubles"; D8.)

  Done: `FeeQuoteDouble(clock, signer, fee_bps=175, livemode, alter)` with `answer_next(...)` for
  `issue`, `unreachable`, `refuse`, `unavailable`, `empty`, `malformed`, `expired`,
  `unknown_status`, `wrong_kind` and `lost`. It records each create call with its thread, and
  serves `read` by terms hash (active, or expired past its deadline; else 404). The `read` path is
  the port's payer half; no test reads it until the buyer's adoption uses it. The signer is
  injected, as `fixtures/receipts.py`'s is, so the fixture holds no key: the tests pass
  `payment_terms.SERVICE`, the receipt tests' key. Its docstrings say it signs the kit's own
  frame, which no published payments contract defines.
- [x] 3.5 Add `tests/test_fee_quotes.py` (unit): each binding of `verify_fee_quote` fails alone
  on an altered signature, issuer, mode, terms hash, fee, transaction or attested acceptance or
  deadline, and a quote bound to every one verifies.

  Add `tests/test_fee_quote_preparation.py`, library integration over the double and a migrated
  store:
  - a quote governs the mandate's fee and its row is recorded;
  - a lost response repeated as the identical request returns the original quote, and no second
    quote is created;
  - each failure answer refuses `payments_fee_quote_unavailable` with no row written;
  - a failure of verification or a wrong-kind answer is reported as an integration fault;
  - the create call runs off the event loop.

  (Scenarios "A lost quote response is recovered", "The payments service cannot quote", "A quote
  fails verification" and "The payments service answers with no usable quote", at kit level.)

  Done: `tests/test_fee_quotes.py` (unit, 21 passed) covers:
  - the terms hash excluding the fee;
  - a fully bound quote verifying;
  - each binding refused alone: signature, issuer (signed by the trusted key but naming another
    issuer), mode, terms hash, fee, transaction, acceptance, term and deadline;
  - a quote for another acceptance, and an issuer outside its validity;
  - each kind of body that is no quote, refused with its reason.

  `tests/integration/test_fee_quote_preparation.py` (library integration over the double and a
  migrated store, 13 passed), placed under `integration/` as section 2's store test is, covers:
  - the quote's fee governing the mandate, under a configuration still stating `fee_bps` 250, and
    its row recorded;
  - a lost response repeated as the identical request, answered with the original quote;
  - an unknown outcome past the bound refusing;
  - a refusal and a `503` refusing with no fault and no row;
  - an empty, malformed, expired, unknown-status or wrong-kind answer, an altered quote and a quote
    in another mode each refusing as an integration fault, with no row;
  - the create call running on a thread other than the event loop's.

  `change-workflow run test-before` on `test_fee_quotes.py` fails at the base as collected (no
  `market_arkhai_payments.fee_quotes`), which shows less than a behavioural failure.
- [x] 3.6 Verify:
  - `kit/arkhai-payments`' suite passes (unit and library integration);
  - every suite of `kit/arkhai-payments` that derives settlement data passes unchanged, among them
    `tests/test_agreement.py` and `tests/test_seller.py`;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none exercises the preparation, which no composition uses until section 10; the
  quote scenarios section 15 adds are owed to it.

  Done: `make -C kit/arkhai-payments test` passed: mypy, the vectors, the generated models and 417
  tests. `test_agreement.py` and `test_seller.py` pass unchanged (40). `change-workflow run
  pre-commit`: `check-packaging` and the whole `make test` passed, as did every change check and the
  strict validation. `make check-repository`'s citation check failed only on its interpreter, as in
  sections 1 and 2, and passes with the workflow's Python. The repository's history-wording,
  local-import, time-read and version-bump checks pass. The end-to-end paragraph above is
  confirmed.

  Handoff:
  - **A credential or protocol fault from the port refuses as unavailable, with no fault.** The
    fresh-context check noted that `prepare_acceptance` turns every `PaymentsError` the port
    raises, a `401`/`403` or a `PaymentsProtocolError` included, into the retryable refusal with
    no `fault`. That follows D1 and the delta ("a refusal ... raises
    `payments_fee_quote_unavailable`"). But `settlement-servicing`'s "Seller integration faults
    are blocked, not retried" classes an authentication error or a protocol violation as a seller
    integration fault. Section 8, which replaces the port with the published client, or the
    round's triage, should decide whether those carry the fault too.
  - Declined from the same check: making `for_agreement` delegate to `with_fee` (the two refuse in
    different orders, and `for_agreement`'s callers' refusal tests would read differently), and
    exporting `FEE_QUOTE_ATTEMPTS` from the package (a storefront has no use for it).
  - The double's `read` (payer side) has no test yet; the buyer's adoption is its first reader.

## 4. Add the quote table to each payments storefront and sweep it

Delivers the table in the VM, bare-metal and API-credit storefronts' migration chains, and its
retention sweep as a lifecycle loop of each: D5 and D7, and the delta requirement "The storefront
retains the signed fee quote" (its chains and its pruning), in the running storefronts. The table
stays empty until section 10. Touches the three storefronts' migration chains, lifecycle steps and
their tests:
- `domains/vms/storefront/src/market_storefront/utils/migrations.py` and
  `domains/vms/storefront/src/market_storefront/lifecycle_steps.py`;
- `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/migrations.py` and
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/lifecycle_steps.py`;
- `domains/apicredits/storefront/src/apicredits_storefront/utils/migrations.py` and
  `domains/apicredits/storefront/src/apicredits_storefront/lifecycle_steps.py`;
- each storefront's `tests/integration/test_migration_chain.py` and
  `tests/integration/test_store_open.py`, and a lifecycle-loop test;
- each storefront's `pyproject.toml`.

- [x] 4.1 Append the payments kit's segment from section 2 to each of the three chains, after
  their current last migration, as the contact-exchange segment is composed. Roll back by
  restoring the pre-upgrade backup, as every storefront migration does. (D5;
  [`migrations-at-startup.md`](../../../docs/guidance/repository/migrations-at-startup.md).)

  Done: `*arkhai_payments_migrations.MIGRATIONS` follows `INTRODUCTIONS_INTO_CUSTODY` in the VM
  and bare-metal chains and `ADMISSION_MIGRATIONS` in the API-credit chain. The VM and API-credit
  storefronts' lower bound on `arkhai-kit-arkhai-payments` moves to `>=0.11.0`, as the segment
  needs; bare metal already pinned `==0.11.0` in section 2. `make lock` relocked both.
- [x] 4.2 Register the fee-quote retention sweep as a lifecycle loop in each storefront's
  `lifecycle_steps.py`, with its step and preview, at the configured sweep interval. Its policy
  comes from `[Settlement.arkhai_payments]`, and with Arkhai payments disabled it answers disabled.
  (D5.)

  Done: the kit gains `fee_quote_retention_sweep(section, db_path)`, a sweep for any
  `ArkhaiPaymentsConfig` and `None` for anything else. Each storefront registers the loop
  `fee_quote_retention`, route `fee-quote-retention`, with its step and preview, at
  `fee_quote_retention_sweep_interval_seconds`, its first cycle one interval later, as its other
  sweeps' are:
  - VM: `fee_quote_sweep()` in `lifecycle_steps.py` reads the container's composition; its step
    is always registered, and `startup._start_lifecycle_loops` registers the timer only while a
    section is configured.
  - Bare metal: `BareMetalStorefrontRuntime.fee_quote_retention_sweep()`, and a `_Loop` in
    `_loops` while it is not `None`.
  - API credits: `fee_quote_sweep()` in `lifecycle_steps.py`; step and timer are registered only
    while a section is configured.

  Two departures from this task's wording, for the round's triage:
  - **A configured section that is not enabled still sweeps**, in all three, as section 2's
    handoff reads [`implementation.md`, "Operator lifecycle controls"](../../../docs/guidance/engineering/implementation.md#operator-lifecycle-controls):
    pruning needs neither the payments service nor its key. "Disabled" here is a storefront with
    no `[Settlement.arkhai_payments]` section.
  - **With no section, the storefronts answer as each answers its other optional loops.** The VM
    step answers `{"loop": "fee_quote_retention", "enabled": false}`, as its introduction
    retention and chain probe do. Bare metal and API credits register no step, so the route
    answers 404, as their custody loops, chain probe and payment reconciliation do. Making them
    alike is a storefront-shell question, not this change's.

  Outside the plan's file list: `retention_cycle` and `retention_preview` in the kit are renamed
  `run_fee_quote_retention` and `preview_fee_quote_retention` and exported from the package
  (correction note under 2.4). The API-credit `test_lifecycle_status.py` stand-in composition's
  `_config` is renamed `settlement_config`, the real composition's field, which the sweep reads.
- [x] 4.3 Extend each storefront's `test_migration_chain.py` with a later-migration test reaching
  the segment's migration by its ID, starting from the floor fixture's `ddl.sql` database
  ([`migration-chain-tests.md`](../../../docs/guidance/repository/migration-chain-tests.md)). Have
  each `test_store_open.py` cover the store if the storefront opens it. Add an
  application-integration case per storefront that steps the sweep through its lifecycle control:
  - a row past a configured finite retention is pruned;
  - a row is kept under the default.

  (Scenario "Quote evidence is kept by default".)

  Done, per storefront:
  - **The chain.** Library integration over SQLite files:
    `test_a_floor_database_gains_the_payments_kits_empty_fee_quote_table` starts from the
    `ddl.sql` floor database. It finds `arkhai_payments_fee_quotes` among the applied IDs, the
    table's columns and primary key, and no row. VM 31, bare metal 23, API credits 11 pass.
  - **The store open.** Application integration: the real app and lifespan, through the typed
    client. Each `test_store_open.py` configures a payments section that is not enabled, with a
    60-second window, steps `fee-quote-retention`, and asserts `(deleted, window_seconds) == (0,
    60)` and an unchanged schema (2 pass each).
  - **The sweep.** Each `tests/integration/test_fee_quote_retention.py` records quotes through
    `SQLiteFeeQuoteStore`, each deadline a day clear of the window's edge, then previews and
    steps the sweep through the typed client. A quote past a 30-day window is pruned, and one
    inside it kept; under the default every quote is kept. The level differs by storefront:
    - **API credits:** application integration over the real app and lifespan, under a section
      that is not enabled. A third case shows that with no section no step is composed and the
      route answers 404 (3 pass).
    - **Bare metal:** application integration over the recurring world's runtime and app.
      `recurring_world` gains `payments_settings`, further keys of its payments section (2 pass).
    - **VM:** through the typed client over the recurring world's publication harness. That
      harness assembles the storefront's routers and admission, not its app factory or lifespan,
      and the test installs the world's composition in the container as the lifespan would. The
      lifespan's composition of the sweep is proven by the VM's `test_store_open.py` (2 pass).
  - **The timer.** Unit and composition tests show the timer registered at a configured 1234
    seconds while a section, even a disabled one, is configured, and absent without one:
    - VM: `TestFeeQuoteRetentionLoop` in `test_loop_gate_wiring.py`, through startup and its
      logged interval;
    - API credits: `test_the_fee_quote_sweep_runs_at_its_configured_interval`, and the payments
      case of `test_startup_registers_and_starts_every_loop`, in `test_server_composition.py`;
    - bare metal: `test_the_fee_quote_sweep_runs_at_its_interval_while_a_payments_section_is_configured`
      in `test_app_composition.py`, over the runtime composed from configuration files.
    The VM's `test_lifecycle_advance_routes.py` lists the new loop and route.
- [x] 4.4 Bump the three storefront packages' versions
  ([`package-versions.md`](../../../docs/guidance/repository/package-versions.md)).

  Done: no further bump. Section 1 already bumped all three on this branch, VM 0.33.0 → 0.34.0,
  bare metal 0.34.0 → 0.35.0 and API credits 0.25.0 → 0.26.0, each one minor step, which covers
  this section's new loop and table. `make check-version-bumps` passes.
- [x] 4.5 Verify:
  - each storefront's `test_migration_chain.py` and `test_store_open.py` pass (library
    integration over SQLite files);
  - the sweep cases pass (application integration through the typed client);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: every lane starts each storefront through its migration phase, so every lane applies
  the segment. No scenario asserts the table, and none is owed.

  Done:
  - **Correction to the levels above.** `test_migration_chain.py` is library integration;
    `test_store_open.py` is application integration in all three storefronts, the real app and
    lifespan driven through the typed client. The VM's sweep cases run over the publication
    harness, as 4.3 says, not over its app factory.
  - **Suites.** Every suite in 4.3 passes. So do the storefronts' affected suites: VM 66, API
    credits 166 unit plus `test_lifecycle_status.py`, and bare metal 159. `make -C
    kit/arkhai-payments test` passed: mypy, the vectors, the generated models and 419 tests.
  - **Test-before.** `change-workflow run test-before --test
    domains/vms/storefront/tests/integration/test_migration_chain.py --at a6defd1a` failed there on
    its assertion: the floor database applied no `arkhai_payments_fee_quotes`.
  - **`change-workflow run pre-commit`.** `after-functional-change` and `pre-commit-functional`
    passed, among them `check-packaging` and the whole `make test`, as did the change checks.
    - The strict validation warned of duplicated task IDs 4.2 and 4.3: an edit of these notes
      had left the unchecked lines beside the checked ones. Once they were removed, `make
      check-tasks` and `scripts/openspec validate --strict` pass.
    - `make check-repository`'s citation check failed only on its interpreter, as in sections 1
      to 3, and passes with the workflow's Python.
    - The history-wording, local-import, time-read and version-bump checks pass.
  - The end-to-end paragraph above is confirmed.

  Handoff:
  - **Promotion owed at closeout.** `DEPLOYMENT_AND_CONFIG.md`'s "Migrations at startup" lists
    each chain's later migrations, and needs `arkhai_payments_fee_quotes` in all three. The
    operator handbook's lifecycle loops and routes, and the payments section's configuration
    keys, need `fee_quote_retention` / `fee-quote-retention` and the two settings. The
    fresh-context check named both; neither is in this section's file list.
  - **The disabled-section reading** (4.2) stands from section 2; the triage confirms or
    reverses it. Reversing it means building the sweep only for an enabled section in
    `fee_quote_retention_sweep` and its callers, and the store-open tests then configure an
    enabled section.
  - **Declined from the fresh-context check.**
    - Registering an always-present step in bare metal and API credits so the route answers
      disabled, as the VM's does: each storefront keeps its own convention for optional loops
      (4.2).
    - Composing the API-credit startup test's payments case with an enabled section: the stand-in
      reads only the section's retention, and an enabled `ArkhaiPaymentsConfig` needs the
      service's URL and identity, which nothing there reads.
  - **Seams.**
    - The VM's publication harness does not install `container.resolved_settlement_composition`,
      so its sweep cases set it.
    - Bare metal's `recurring_world` gains `payments_settings`. The VM's gained `payments`, a
      mapping of further section keys; bare metal's `payments` already names the fake payments
      client.
    - After a kit change, the storefront environments need `make lock` and each storefront's
      `make reinit`; a stale wheel fails the import of the new names.

## 5. Prepare an approval once and send it through one path

Correction note: here a prepared request's transaction ID is read out of its key, by stripping
`approve-`, and no request states which attempt it is. The design now has each request record its
attempt and its transaction ID, both checked with the key against the body's mandate, and admits one
successor under another key after the provider's terminal approval timeout (`design.md`, D4 and D20).
Section 9e carries that rework. The one sending path and the exact recorded body stand. What is
recorded below is what was built.

Second correction note: this section's body names no quote and carries no signature. The design now
puts the buyer's signed statement in the body of an approval that names a quote, signed as the
request is prepared (`design.md`, D24). Section 8b carries that. A recorded request's re-send is
unchanged: it sends the bytes first signed and is handed no signer.

Delivers the payments kit's prepared approval request and its one sending operation:
- D4: the operation key, the immutable prepared request with its authority, `prepare` and
  `send_prepared`, the refusal of another authority before sending, and the report of a reused-key
  refusal;
- D10: the request carries the key;
- the delta requirement "A payment approval keeps one operation identity", at kit level.

Touches `kit/arkhai-payments`: `src/market_arkhai_payments/client.py`,
`src/market_arkhai_payments/buyer.py`, `src/market_arkhai_payments/errors.py`,
`src/market_arkhai_payments/fixtures/payments_client.py`, `src/market_arkhai_payments/__init__.py`,
`tests/test_client.py` and `tests/test_buyer.py`.

- [x] 5.1 In `client.py`, add the immutable prepared approval request:
  - its operation key `approve-<transaction_id>`;
  - its exact encoded body;
  - its authority: the configured service origin, service identity and mode.

  Add `prepare(mandate, agreement)`, which checks the Agreement's hash against the mandate as
  approving does today and returns the prepared request. Add `send_prepared(prepared)`, which sends
  that body unchanged under `Idempotency-Key`. It refuses before sending, naming the recorded
  authority, when the client's authority is not the prepared request's. Remove the sending path of
  `approve`, so no other path sends an approval. A refusal of the key as reused is raised naming
  the conflict and is never re-sent under another key. (D4.)

  Done: `ServiceAuthority(origin, service_identity, livemode)` and `PreparedApproval(operation_key,
  body, authority)` are frozen dataclasses with `to_wire`/`from_wire`, the form a run log records.
  `service_origin` keeps an IPv6 host's brackets, and refuses anything but an HTTP(S) URL with a
  host. `from_wire` refuses, as `ValueError`:
  - a key that is not its body's mandate's;
  - a body that is not an approval request;
  - a missing or malformed authority.

  The body is the request's RFC 8785 bytes. `prepare_approval(mandate, *, agreement, authority)`
  builds it, and `approval_key(transaction)` gives the key. `PaymentsClient` takes
  `service_identity` and `livemode` beside its origin, and exposes `authority`;
  `payments_client_for_owner` passes the configuration's. `send_prepared` posts
  `content=prepared.body` under `Idempotency-Key`. It refuses another authority with
  `PaymentsAuthorityMismatch` before any request, and raises a `409` carrying `KEY_REUSED_CODE`
  as `PaymentsApprovalKeyConflict` naming the key. Both errors and the constant are new in
  `errors.py`. `KEY_REUSED_CODE` is `request_id_reused`, the vendored contract's code for a
  reused request identity. That the approval route answers a reused key with it is an assumption
  until the fee-quote contract is published; section 8 checks it.

  Differs from the plan: `approve` is kept, as `send_prepared(prepare(...))`, so it has no sending
  path of its own. Removing it would edit about forty callers outside this section's files: the
  lane doubles' suites, the kit's examples and its wire tests. `PaymentApproval` never calls it.
  Outside the plan's file list: `settlement_config.py` (the client factory passes the authority)
  and `tests/test_settlement_config.py`, which pins that factory's arguments.
- [x] 5.2 In `buyer.py`, have `PaymentApproval.approve` check the mandate under the configured
  fee as today, prepare the request, and hand it to a recording callback its caller gives before
  the first send. It then sends the request through `send_prepared` and verifies the receipt as
  today. A retry within the call re-sends the same prepared request.

  Add a re-send from a recorded prepared request. It neither rebuilds the request nor re-derives
  it under the current configuration, so a changed `attach_agreement` does not change it. It sends
  the request only to the recorded authority and verifies the receipt and snapshot against the
  settlement data. Give `fixtures/payments_client.py`'s `FakePaymentsClient` `send_prepared`,
  answering an exact re-send from the original operation. (D4, D5.)

  Done: `PaymentApproval.authority` is the configured origin, identity and mode. `approve(...,
  record=None)` checks as before, prepares with `prepare_approval` for that authority, calls
  `record(prepared)` before opening a client, then sends. A send raising `PaymentsTransportError`
  is repeated with the same request up to `APPROVAL_SEND_ATTEMPTS = 3`. `resend(prepared,
  agreement_bytes, settlement_data)` refuses another configured authority before opening a
  client. It refuses a record for another mandate than the settlement data's, runs no `check`
  under the current configuration, and sends and verifies through the same `_send`.
  `FakePaymentsClient.send_prepared` records `("send_prepared", key)`. It approves through its own
  `approve`, so test subclasses overriding `approve` still see the approval, and keeps each key's
  body and receipt. An exact re-send answers that receipt without approving again; another body
  under the key raises `PaymentsApprovalKeyConflict`. `sent_bodies` lists every body sent. The
  new control `lose_approval_responses` keeps the operation and loses its answer. The fake does
  not check an authority: `PaymentApproval` refuses another one before it opens a client.
  Its docstring says it answers by key as the provisional contract states it, while today's
  service and the lanes' double ignore the key. The kit's README describes the prepared request,
  `record` and `resend`.
- [x] 5.3 Extend `tests/test_client.py` (library integration over an HTTP mock transport):
  - the body sent is the prepared body byte for byte, under `approve-<transaction_id>`;
  - another origin, identity or mode is refused before any request is made;
  - a reused-key refusal surfaces naming the conflict.

  Extend `tests/test_buyer.py`:
  - the recording callback runs before the first send;
  - a retry re-sends the recorded request;
  - a re-send after `attach_agreement` changed sends the recorded body;
  - a re-send to another authority sends nothing.

  (Scenarios "The logged request is the sent request", "A retry recovers the original operation",
  "The attachment policy changed between attempts" and "The payments service changed before a
  resume", at kit level.)

  Done, placed as section 2's tests are: library integration in `tests/integration/`, and the new
  record tests beside the flat unit tests. `tests/test_client.py` keeps its existing cases.
  - `tests/integration/test_prepared_approval.py` (library integration: the real client and
    `PaymentApproval` over `httpx.MockTransport`, 7 passed):
    - a prepared request sent twice, each request's bytes the prepared body under
      `approve-<transaction_id>`;
    - another origin, identity or mode refused with no request made;
    - a `409 request_id_reused` raised once as the conflict, naming the key, with no second
      request;
    - `approve` sending the prepared body;
    - a buyer approval through the client `payments_client_for_owner` builds: the recorded
      authority is the configured one, and the bytes received are the recorded body.
  - `tests/test_prepared_approval.py` (unit, 11 passed): a record read back exactly for loopback,
    IPv6 and HTTPS origins, and each malformed record refused.
  - `tests/test_buyer.py` (unit over `FakePaymentsClient`, 28 passed):
    - the callback running before any `send_prepared`, and the fake receiving the recorded body;
    - one lost answer retried with the same key, one approval at the fake;
    - answers lost past the bound raising after three sends and one approval;
    - a resend from a record round-tripped through `to_wire`/`from_wire`, under
      `attach_agreement` turned on, sending the recorded attachment-less bytes (`sent_bodies`);
    - a resend under another origin, identity or mode refused naming the recorded authority, with
      no call reaching the fake;
    - a record for another mandate refused;
    - another body under a recorded key refused as a conflict.

  `change-workflow run test-before` on `test_buyer.py` at `fa9517d4` fails as collected (no
  `PaymentsAuthorityMismatch`), which shows less than a behavioural failure.
- [x] 5.4 Verify:
  - `kit/arkhai-payments`' suite passes (unit and library integration);
  - `kit/deal-servicing/examples/preempt_first_use.py`'s check still runs;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: every paid purchase now sends its approval through `send_prepared` under its key,
  among them `e2e_vm_payment_purchase`, `e2e_bare_metal_payment_deal` and
  `e2e_credits_payment_deal`, and must pass unchanged, as the lanes' double ignores the key.
  Recovery is shown at application integration in section 7, and the lane's lost-response
  recovery is owed to section 15.

  Done:
  - `make -C kit/arkhai-payments test`: mypy, the vectors, the generated models and 446 tests.
  - With the kit's wheel rebuilt, `kit/deal-servicing`'s `preempt_first_use.py` exits 0.
  - The lane doubles' suites, whose clients approve over HTTP, pass: payments 101, mediation 117.
  - `change-workflow run pre-commit` (with `--base feat/improve-seller-quickstarts`): the lock
    hook, `check-packaging` and the whole `make test` (52 minutes) passed. So did every change
    check and the strict OpenSpec validation. `make check-repository`'s citation check failed
    only on its interpreter, as in sections 1 to 4. Run with the workflow's Python, scoped to the
    change, it passes. The history-wording, local-import and version-bump checks pass.
  - No version moves: section 2 already bumped `arkhai-kit-arkhai-payments` to 0.11.0.
  - The end-to-end paragraph above is confirmed: the lanes' double parses the RFC 8785 body as
    any JSON body and ignores the key.

  Handoff:
  - **Fresh-context check.** Fixed:
    - an IPv6 origin losing its brackets;
    - the placement of the client cases;
    - the fake's unused authority control;
    - the fake's docstring on the provisional key handling;
    - untested `from_wire` refusals;
    - no case through the client the configuration builds;
    - a resend's bytes read from the first send's;
    - the reused-key code defined twice;
    - the README.

    Declined: pausing between the bounded repeats of a send. A transport failure is an unknown
    outcome, and the repeat is the identical request, as the storefront's quote creation repeats
    in section 3. Each attempt is bounded by the client's own timeout.
  - **For section 7.** A buyer records `prepared.to_wire()` through `approve(..., record=...)`,
    and resumes with `PaymentApproval.resend(PreparedApproval.from_wire(...), agreement_bytes,
    settlement_data)`. `resend` refuses another configured authority with
    `PaymentsAuthorityMismatch`, before opening a client; the buyer adds the run's ID to the
    message. `FakePaymentsClient.lose_approval_responses` gives a lost answer whose operation the
    fake keeps, and `operations` / `sent_bodies` show one operation per key.
  - **`approve` stays on the client**, as `send_prepared(prepare(...))` (5.1). If the triage wants
    it removed, its callers are the lane doubles' suites, the kit's examples and its wire tests.

## 6. Carry a recorded settlement operation through the core buyer's deal context

Correction note: here the loader reads one recorded request for a negotiation. The design now also
has it read the run's payments authority and the one successor to that request, each from an event of
its own, and hold a successor with no original, two that differ and a malformed one as faults
(`design.md`, D4 and D20). Sections 9b and 9e carry that. Refusing two different originals stands.
What is recorded below is what was built.

Delivers what `load_deal_context` reads back on resume: the prepared approval event, which stays
opaque to core. It answers to D5 (the buyer reads it back on resume) and to the delta requirement
"Payment buyers record the verified fee quote and resume under one operation", within core's
boundary
([`ARCHITECTURE.md`, "Package and dependency layers"](../../../docs/development/ARCHITECTURE.md#package-and-dependency-layers)).
Touches `core/buyer` only: `src/core_buyer/deal_helpers.py`, `pyproject.toml` and
`tests/unit/test_resume_helpers.py`.

- [x] 6.1 In `deal_helpers.py`, give `DealContext` the latest recorded settlement operation
  request, a mapping opaque to core, and have `load_deal_context` capture it from its run-log event
  as it captures `settlement_data`. Two different recorded requests for one negotiation are refused
  as a conflicting run log. Core names no mechanism, and imports nothing of the payments kit. (D5.)

  Done: `DealContext.settlement_request` (a mapping or `None`) and the event name
  `SETTLEMENT_REQUEST_PREPARED = "settlement_request_prepared"`. The event's fields are
  `negotiation_id` and `settlement_request`; `load_deal_context` keys the recorded requests by the
  event's own `negotiation_id` and returns the one for the deal's final negotiation, so a request
  recorded for an earlier negotiation of a `market buy` log is not the deal's. A repeated
  identical record is accepted; a different one for the same negotiation is refused as
  "conflicting recorded settlement requests", and a record missing either field as "malformed".
  Named `settlement_request`, not "settlement operation", because `settlement_operation_identities`
  already names the plan's operation identities. Core reads only those two fields: `settlement_data`
  or Agreement bytes in this event are not captured from it (core reads them from the acceptance
  events), which section 7's writers rely on.
- [x] 6.2 Extend `tests/unit/test_resume_helpers.py` (unit):
  - a run log holding the event yields its mapping unchanged;
  - one holding none yields none;
  - two conflicting events are refused.

  Done: the file is new, not extended; none existed. Unit over a real run log under a temporary
  `XDG_STATE_HOME`, as `test_identity_recovery.py` builds one (6 passed). It covers:
  - a neutral nested mapping read back unchanged, an identical repeat included;
  - none recorded;
  - a request recorded for an earlier negotiation not being the deal's;
  - two different requests refused;
  - a record with no negotiation, or a request that is not a mapping, refused.

  `change-workflow run test-before` at `ccc29e65` fails as collected (no
  `SETTLEMENT_OPERATION_PREPARED`, the name before the rename this section made), which shows less
  than a behavioural failure.
- [x] 6.3 Bump `arkhai-core-buyer`'s version
  ([`package-versions.md`](../../../docs/guidance/repository/package-versions.md)).

  Done: 0.11.1 → 0.12.0, a new public field and constant. Its dependants' lower bounds stay as they
  are until section 7, whose buyers read the field. The relock moves every lock that resolves it,
  outside this section's file list.
- [x] 6.4 Verify:
  - `core/buyer`'s unit and integration suites pass;
  - `make check-architecture` passes;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none exercises the field before section 7 writes the event, and none is owed.

  Done:
  - `make -C core/buyer test`: unit and integration, 361 passed.
  - `make check-architecture` passes; core imports nothing new.
  - `change-workflow run pre-commit` (with `--base feat/improve-seller-quickstarts`): the lock
    hook relocked the nine projects that resolve `arkhai-core-buyer`, committed with this section.
    `check-packaging` and the whole `make test` (50 minutes) passed, as did every change check and
    the strict OpenSpec validation. `make check-repository`'s citation check failed only on its
    interpreter, as in sections 1 to 5, and passes with the workflow's Python. The history-wording,
    local-import and version-bump checks pass.
  - The end-to-end paragraph above is confirmed.

  Handoff:
  - **Fresh-context check.** Fixed:
    - the comments, which stated the payments invariant ("none recorded, so nothing was sent") as
      core's;
    - the name, `settlement_operation` → `settlement_request`;
    - payments-shaped test data, now a neutral mapping.

    The stale downstream locks it named were the lock hook's to rebuild, and it did.
  - **For section 7.** A buyer appends `SETTLEMENT_REQUEST_PREPARED` with `negotiation_id=<the
    deal's>` and `settlement_request=prepared.to_wire()`. D5 asks for `settlement_data` and the
    Agreement bytes beside it; those fields may sit in the same event, but core reads them only
    from the acceptance events. A resume reads `deal.settlement_request`. The VM and API-credit
    buyers' `>=` bounds on `arkhai-core-buyer` move to `>=0.12.0` when they read it.
  - **What section 7's session will meet, read but not started here.**
    - *Where each buyer approves.* VM: `settle_payment` in `arkhai_payments.py` calls
      `buyer.approve`, a fresh buy logging through `buy_cli._observe` (`run_log.event(stage,
      **body)`) and a resume (`PaymentsBuyerStage.resume` in `settlement_stages.py`) through
      `log.event`, so `settle_payment` gains the recorded request and chooses `approve(...,
      record=...)` or `resend`. API credits: `settle_api_credit_payment` in `payments.py`, called
      by `settle_cli._payment`. That catches every exception as exit 5, so a
      `PaymentsAuthorityMismatch` needs its own message naming the run. Bare metal:
      `PaymentStage.settle` in `settlement_stages.py`, through `run_log.event`.
    - *Tests that pin the event order.*
      `domains/bare_metal/buyer/tests/test_run_log_recovery.py`'s first test asserts the exact
      events of a purchase; the new event goes between `negotiation_completed` and
      `payment_approved`. Tests whose `FakePaymentsClient` subclass overrides `approve` still work,
      since the fake's `send_prepared` approves through `approve`.
    - *The harnesses 7.3 names drive no buyer.* `domains/vms/storefront/tests/integration/test_payment_settlement.py`
      drives the storefront through `StorefrontClient` directly. `domains/apicredits/storefront/tests/integration/test_payment_recovery.py`
      drives the storefront's settlement service. Neither runs a buyer's approval or resume. The VM
      storefront's `test_watchdog_buy.py` does run the production buyer command against the served
      storefront: `recurring_world`, `settlement` and `served`, with its `_buyer` seams and
      `WallClockPayments`. It is the nearest harness for a buy whose approval answer is lost, then a
      `settle --from` / `buy --from` resume. API credits has `test_credits_buy_selection.py`, the
      buyer command against the served negotiation routes. Its settlement is stubbed, so a resume
      case needs its settle routes mounted too.

## 7. Record each buyer's approval before sending, and resume it to its authority

Correction note: here a resume that finds no recorded request approves anew. The design now requires
it to read the transaction first, and to adopt it, approve only at the authority the run recorded, or
hold (`design.md`, D4). Sections 9b and 11a carry that rework. The resume of a recorded request
stands as built where the run records no successor; one that does reads the transaction first and
never re-sends the original (D20), which sections 9e and 11b carry. What is recorded below is what
was built.

Second correction note: here no buyer hands its marketplace signer to its approval. The design now
has each do so for a new approval that names a quote (`design.md`, D24 and D25). Sections 9a and 11
carry that, and section 11a for a new approval made on a resume.

Delivers the VM, bare-metal and API-credit buyers' run-log event holding the prepared request,
recorded before the first send, and the VM and API-credit resumes that re-send it to the recorded
authority or refuse before sending. It answers to D4, D5 (the buyer) and D7, and to the delta
requirements:
- "Payment buyers record the verified fee quote and resume under one operation", its scenarios
  except those of a quote, which section 11 adds;
- "A payment approval keeps one operation identity".

Touches the three buyers:
- `domains/vms/buyer/src/arkhai_vms_buyer/arkhai_payments.py`,
  `domains/vms/buyer/src/arkhai_vms_buyer/settlement_stages.py` and
  `domains/vms/buyer/src/arkhai_vms_buyer/deal_helpers.py`;
- `domains/apicredits/buyer/src/arkhai_apicredits_buyer/payments.py`,
  `domains/apicredits/buyer/src/arkhai_apicredits_buyer/settle_cli.py` and
  `domains/apicredits/buyer/src/arkhai_apicredits_buyer/deal_helpers.py`;
- `domains/bare_metal/buyer/src/arkhai_bare_metal_buyer/settlement_stages.py`;
- each buyer's `pyproject.toml` and tests;
- the storefront-side buyer recovery suites named in 7.3.

- [x] 7.1 In each buyer, give `PaymentApproval.approve` a recording callback that appends the run
  log's prepared-approval event, holding:
  - the operation key, the exact body and the authority;
  - beside them, the `settlement_data` and Agreement bytes the run log already holds.

  The event is appended before the first send: through `on_event` for the VM and API-credit
  buyers, and through `run_log.event` for the bare-metal buyer. The bare-metal buyer gains no
  resume. (D4, D5, D7.)

  Done: each buyer appends core's `SETTLEMENT_REQUEST_PREPARED` with `negotiation_id`,
  `settlement_request` (`prepared.to_wire()`), `agreement_bytes` (base64, as the acceptance events
  hold it) and `settlement_data`, from `approve(..., record=...)`:
  - VM: `settle_payment` in `arkhai_payments.py`, through `on_event`. The event body is built by
    the new `prepared_approval_event`.
  - API credits: `settle_api_credit_payment` in `payments.py`, through `on_event`.
  - Bare metal: `PaymentStage.settle`, through `run_log.event`.
- [x] 7.2 In the VM buyer's payment `resume` (`settlement_stages.py`) and the API-credit buyer's
  `_payment` resume (`settle_cli.py`): a deal context holding a recorded request re-sends it
  through 5.2's re-send, whatever the configuration now states of the request. When the configured
  service origin, service identity or mode differs, it refuses before any send, naming the
  recorded authority and the run, and exits non-zero. A context with none approves as a new
  approval. The deal-context wrappers in each buyer's `deal_helpers.py` pass the recorded request
  through. (D4.)

  Done:
  - `settle_payment` and `settle_api_credit_payment` take `recorded: PreparedApproval | None`.
    Given one, they call `PaymentApproval.resend`; given none, `approve` with the recording
    callback.
  - Both resumes read `deal.settlement_request` with `PreparedApproval.from_wire`. VM does this in
    the new `recorded_approval` in `settlement_stages.py`. A malformed record is refused as
    `typer.BadParameter`. `domains/vms/buyer/tests/test_recorded_approval.py` (unit, 4 passed)
    covers VM's none and malformed records. API credits' inline refusal has no test.
  - `PaymentsAuthorityMismatch` is caught before any other error. The run ends `error` with `Run
    <run_id>: <the kit's message>`, which names the recorded and configured authorities, and the
    command exits 2.
  - Both `deal_helpers.py` wrappers already return core's `DealContext` unchanged, so
    `settlement_request` passes through with no edit.

  Differs from the plan:
  - The API-credit resend path skips `validate_payment_lifecycle`. That is the buyer's check of
    the option's dispute authorities against its current `[[Dispute]]` configuration. As the
    kit's `resend` runs no `check`, a resume of an operation that may already have charged is
    not refused under a changed configuration. The structural checks stay: the Agreement bytes
    against the recorded Agreement, the listing and the selected option.
  - Outside the plan's file list, `payments.py` gains `payment_approval(config, payer_account)`.
    It is the command's factory for its payments service, which the 7.3 cases replace, as the
    bare-metal CLI's `payment_approval` is replaced. Before, `PaymentApproval` was built inline
    and could not be reached.
- [x] 7.3 Add application-integration cases, each driving the buyer against the storefront through
  its typed client and the kit's fixture authority:
  - in `domains/vms/storefront/tests/integration/test_payment_settlement.py` and
    `domains/apicredits/storefront/tests/integration/test_payment_recovery.py`, an approval whose
    response is lost and the run resumed from its log, giving one approval and one settlement at
    the authority;
  - a resume after `attach_agreement` changed, re-sending the recorded body;
  - a resume after the configured service origin changed, sending nothing and refusing naming the
    recorded authority, then, the origin restored, recovering the original operation;
  - for bare metal, in `domains/bare_metal/buyer/tests/test_run_log_recovery.py`, the run log
    holding the event before the approval was sent.

  (Scenarios "A quoted approval's response is lost", here quote-less; "A run is resumed after its
  configuration changed"; "A run is resumed after its payments service changed"; "The payments
  service changed before a resume"; "A retry recovers the original operation".)

  Done. Application integration: the production buyer command against the storefront served on
  loopback. Each storefront's case sets the kit fake's `lose_approval_responses` to
  `APPROVAL_SEND_ATTEMPTS`, so the buy's three sends of one request each lose their answer and the
  fake approves once. The buy fails; the case then resumes the run with `settle --from`.
  - `domains/vms/storefront/tests/integration/test_payment_approval_recovery.py` (3 passed): the
    composed storefront (`recurring_world`, `settlement`), with its payments settle path and
    lifecycle routes.
  - `domains/apicredits/storefront/tests/integration/test_payment_approval_recovery.py`
    (3 passed): the negotiation and settle routes, the admission core, the API-credit runtime,
    SQLite and the payment settlement service.

  Each of the two files covers:
  - the lost answer recovered: the recorded body re-sent, one approval at the engine and one
    operation key, then one rate start (VM) or one credit issuance with its
    `credentials_delivered` (API credits);
  - `attach_agreement` turned on before the resume: the recorded attachment-less body sent, one
    approval;
  - the origin moved: exit 2, naming the run, the recorded authority and the configured one,
    nothing sent, and the run ended `error`. With the origin restored, the resume recovers with
    one approval.

  Only an origin change is driven here. A changed service identity or mode reaches the same
  `PaymentApproval.resend` check, which is shown for all three at kit level (5.3,
  `tests/test_buyer.py`).

  Bare metal: `test_run_log_recovery.py` now expects `settlement_request_prepared` between
  `negotiation_completed` and `payment_approved`. A fake reading the run log at
  `send_prepared` shows the event was there when the request was sent. That event's body is
  the body sent, under `approve-<transaction_id>`, for the configured service, beside the
  acceptance's Agreement bytes and settlement data.

  Differs from the plan:
  - The cases are in a new file in each storefront, not in `test_payment_settlement.py` /
    `test_payment_recovery.py`. Those files drive the storefront's settlement directly and run no
    buyer, as section 6's handoff found.
  - The VM served-buyer harness moved from `test_watchdog_buy.py` into
    `domains/vms/storefront/tests/buyer_command.py`. It gained a rewritable `buyer.toml` (origin,
    `attach_agreement`), and the watchdog test now uses it.
  - The API-credit case composes `test_credits_buy_selection.py`'s served negotiation routes
    with `test_payment_settlement.py`'s settle routes. The fake issuer returns no secret, because
    the private result store needs the canonical issuance identity only the real credits
    authority gives.

  `change-workflow run test-before` at `40892743`, with `TEST_BEFORE_DIST=dist-domains`:
  - bare metal fails on the event order;
  - VM fails behaviourally under `arkhai-vms-buyer` 0.15.1: no recorded event;
  - API credits fails at setup, since 0.10.1 has no `payment_approval` factory, which shows less.

  The throwaway wheelhouse is seeded from the checkout's `.dist`. While it still held the new
  buyer wheels, those were installed and the storefront cases passed. The first run did that;
  the reported runs had the new wheels set aside.
- [x] 7.4 Bump the three buyer packages' versions
  ([`package-versions.md`](../../../docs/guidance/repository/package-versions.md)).

  Done:
  - `arkhai-vms-buyer` 0.15.1 → 0.16.0 and `arkhai-apicredits-buyer` 0.10.1 → 0.11.0. A resume
    may now refuse.
  - `arkhai-bare-metal-buyer` stays at 0.12.0, which this branch already bumped.
  - The three buyers' bounds move to `arkhai-core-buyer>=0.12.0`, whose event constant and
    `settlement_request` they read. VM's and API credits' move to
    `arkhai-kit-arkhai-payments>=0.11.0`, for `record` and `resend`; bare metal pins 0.11.0
    already.
  - The storefronts' test dependencies move to `arkhai-vms-buyer>=0.16.0` and
    `arkhai-apicredits-buyer>=0.11.0`, since their new cases drive the new buyers. Both
    storefronts' versions were already bumped on this branch.
- [x] 7.5 Verify:
  - the cases of 7.3 pass (application integration through the typed client);
  - each buyer's suite passes, among them `domains/vms/buyer/tests/test_buy_resume_cli.py`,
    `domains/apicredits/buyer/tests/test_settle_credentials.py` and
    `domains/bare_metal/buyer/tests/test_run_log_recovery.py`;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  Recorded at the round 1 repeat triage: the criterion above that pre-commit reports no failure
  is **not met**. A complete `change-workflow run pre-commit` with `CHANGE_WORKFLOW_PYTHON`
  given through `MAKEFLAGS` reported a failure: `make check-repository`'s citation check, on its
  interpreter. The engine removes `MAKEFLAGS` from the environment of the commands it runs, so
  the override did not reach the check. Everything else in that run passed, and the same
  `make check-repository`, run directly with the override, passes.

  End-to-end: `e2e_vm_payment_purchase`, `e2e_bare_metal_payment_deal` and
  `e2e_credits_payment_deal` approve through the recorded request, and `e2e_credits_payment_deal`'s
  run-log re-drive resumes from it. None loses a response or changes the authority; the lane's
  lost-response recovery is owed to section 15.

  Done:
  - The 7.3 cases pass: VM 3, API credits 3, bare metal's recovery file 3. They run at
    application integration. The production buyer command drives the storefront served on
    loopback through the buyer's own clients, not the storefront's typed client over
    `ASGITransport`. The plan's "through its typed client" overstates that.
  - Each buyer's suite passes: `make -C domains/vms/buyer test` 353, apicredits 35, bare metal
    88. `test_buy_resume_cli.py`, `test_settle_credentials.py` and `test_run_log_recovery.py` are
    among them. The storefronts' suites pass too: VM 1173 unit and 778 integration, API credits
    331.
  - `change-workflow run pre-commit` (with `--base feat/improve-seller-quickstarts`): the lock
    hook relocked the projects resolving the bumped buyers, committed with this section. So did
    `check-packaging` and the whole `make test` (53 minutes). Every change check and the strict
    OpenSpec validation passed. So did `make check-repository`'s other seven checks, the
    history-wording, local-import and version-bump checks among them.
  - `make check-repository`'s citation check failed only on its interpreter, as in sections 1 to 6.
    `make check-citations CHANGE=… CHANGE_BASE=… CHANGE_WORKFLOW_PYTHON=<the workflow's
    bin/python3>` passes. `change-workflow`'s first line is a `/bin/sh` trampoline, which the
    target's `sed` reads as the interpreter.
  - The end-to-end paragraph above is confirmed from the code; no lane ran here. The credits
    re-drive's `settle --from` reads the event the buy recorded and re-sends that body, which the
    lanes' double accepts as it accepted the earlier keyless repeat.

  Outside the plan, a fix: the first pre-commit run failed one test that this section does not
  touch, `provisioning/compute/service/tests/integration/test_fulfillment_convergence.py::
  test_converge_teardowns_leaves_claim_intact_while_status_is_pending`. Its claim lease was the
  1 s initial backoff on the wall clock, and a loaded run let it lapse between two back-to-back
  cycles. Alone it passed three times. It now takes a 60 s initial backoff, so the lease outlasts
  the cycles. The rerun passed.

  Handoff:
  - **Fresh-context check.** Fixed:
    - the refusal's configured authority, now asserted;
    - a unit test for VM's malformed record;
    - the bare-metal mode assertion;
    - the notes' claims: identity and mode changes are shown at kit level only, API credits'
      malformed-record refusal has no test, and the cases do not use the typed client.

    Declined:
    - Patching the buyer CLI's imported names (`common.resolve_*`, `load_user_config`,
      `fetch_listing_dict`, VM's `payment_buyer`), which `testing-python.md` rules out for new
      tests. The VM harness is `test_watchdog_buy.py`'s, moved into `tests/buyer_command.py`,
      and the API-credit one follows `test_credits_buy_selection.py`. The buyer commands own no
      factories for these yet; that is the ROADMAP's gap for `buyers-use-the-storefront-client`.
      Where this section needed a seam it added a real factory, `payments.payment_approval`.
    - The resumes' settlement wait runs on real time, polling every 0.1 s within a 60 s or 30 s
      bound. `settle` has no wait-clock factory, unlike `buy`'s `wait_clock`, so it cannot be
      given a fake clock. Each poll waits only for a delivery task the storefront has already
      started.
  - **For section 9 / 11.** The recorded event is built in three places:
    - VM: `prepared_approval_event` in `arkhai_payments.py`;
    - API credits: inline in `settle_api_credit_payment`;
    - bare metal: inline in `PaymentStage.settle`.

    D5's quote fields (the signed quote, its status, the terms hash, or the finding that none
    exists) go beside `settlement_request` in each. A resume reads `deal.settlement_request` only,
    and must keep not re-reading a quote.
  - **Round-1 triage fixes (27 F1–F5, 25 O1–O6, triaged in `27-implementation.triage.md`).**
    - 27 F3: the event body and its read-back are now the kit's `approval_event_fields` and
      `prepared_from_event`, which refuses a malformed record with `RecordedApprovalMalformed`;
      the three buyers call them, so section 11 extends the event once, in the kit, and the note
      above naming three copies no longer holds.
    - 25 O2: `PaymentApproval.resend` binds the recorded settlement data to the accepted
      Agreement with `require_bound_to` before it sends.
    - 27 F1: a resume matches the recorded origin and mode exactly and the recorded identity
      against any configured receipt identity, retiring included (`ServiceAuthority.admits`);
      `PaymentsClient` takes the trusted identities for the same check.
    - 25 O1: a resume holds the run's exclusive lock (`exclusive_run`, an advisory lock beside the
      log) across reading, recording and sending, and a contender is refused at once naming the
      run. Bare metal has no resume, so its lock covers a new buy's prepare, record and send.
    - 27 F5: the loader records a conflicting or malformed record as
      `DealContext.settlement_request_fault`, and the VM and API-credit resumes refuse it through core's
      `require_settlement_request`, so `end` and the read verbs still load such a run.
    - 25 O3: the quote's `fee` is a strict subclass of the generated `Fee`, and a parse
      round-trip must reproduce the signed bytes.
    - 25 O4: a different quote under a recorded key is refused as an integration fault, and
      an identical repeat is still accepted.
    - 25 O5: D1 now says an identical retry at the identical whole-second instant may adopt the
      same verified quote; a runtime case covers it.
    - 25 O6 (outside the plan): `test_fulfillment_convergence.py`'s pending-poll case uses the
      held time source at the default backoff and advances it past the lease.
    - 27 F2: both settle command modules have a `wait_clock()` factory, and the six recovery
      cases wait in fake time; the fake payments service still stamps its approval with the wall
      clock, because the served storefront world runs on it.
    - Evidence: kit unit and library integration 469 passed with mypy clean; core buyer 364
      passed; negotiation runtime unit 77; the three buyers' unit suites 354, 35 and 88; the VM
      storefront application-integration suite 1953 passed (1 skipped) and the API-credit one
      334; `test_fulfillment_convergence.py` 48; `make check-version-bumps` OK. Thirteen new kit
      tests and the new core test fail against `HEAD`'s sources; the storefront cases could not
      be set against `HEAD` here. `change-workflow run pre-commit` passed `make check-packaging`,
      the whole `make test` (3098 s) and the change checks; `make check-repository` failed its
      citation check only through the `/bin/sh` interpreter fault of sections 1–7 (it passes with
      the workflow's Python) and one history-wording hit in a new docstring, fixed and rechecked
      directly. A fresh-context review of the diff found a dead `directory` parameter on
      `exclusive_run` (removed: the log is always in `runs_dir()`), a busy message naming a
      resume where bare metal's new buy also holds the lock (reworded), a stale README sentence,
      this note's count of resumes, and an import; all fixed. It also noted a second
      `WaitClock` type in the API-credit buyer, left as is, and a constant `UNTIL` in a kit test
      that `resend` never compares to the clock.
  - **For section 15.** The storefront cases' lost answer is the kit fake's
    `lose_approval_responses`. The lane's double still ignores the key, so the lane's
    lost-response recovery needs the double to keep each key's answer (section 14).
  - **The API-credit resend skips `validate_payment_lifecycle`** (7.2). If the triage wants the
    current dispute configuration checked on a resume, the spec's "whatever its configuration now
    states of the request" is the line to weigh it against.
  - **`test-before` and the wheelhouse.** Its throwaway `.dist` is a copy of the checkout's.
    Before a run, move aside the new wheels of the package under test, then restore them, or it
    installs the new code and passes. See 7.3.
  - **Session size.** This session implemented one section, with three storefront harnesses and
    two full pre-commit runs; it did not compact.

  **Round 1 repeat triage** (notes 41 and review 45, on `7b82ada3`):
  - 41 O1: a fresh VM or API-credit buy holds the run lock from before its acceptance is
    logged until its settlement returns. Each storefront suite has a case that resumes the run
    while the buy is approving: refused as busy, then recovered once the buy ends.
  - 41 O2 (section 3's parser): a fee-quote answer that repeats a name at any depth is refused
    as malformed.
  - 41 O3: 7.5 records the complete pre-commit run and its failure. The `Makefile`'s interpreter fault is an unowned gap
    in `openspec/changes/README.md`.
  - 45 F1: the two deltas state the run lock, the resume refusals, the conflicting-quote
    refusal and the same-second retry. 45 F3: the proposal names two more destinations for D4.
  - 45 F2: `test_payment_run_lock.py` holds a bare-metal run and shows the payment step refused,
    then approving once the run is released.
  - Evidence: `make -C kit/arkhai-payments test` (unit and library integration) 471 passed, mypy
    and vectors clean; buyer unit suites VM 354, API credits 35, bare metal 89; the two
    `test_payment_approval_recovery.py` modules (application integration) 6 and 7 passed.
    `change-workflow run test-before` at `7b82ada3` fails there for both new parser cases and
    both new overlap cases; the bare-metal case covers a lock that commit already had.
    `make check-repository` passed every check with `CHANGE_WORKFLOW_PYTHON` given through
    `MAKEFLAGS`. A fresh-context review of the diff found the deltas claiming more than the
    lock covers, the buy's hold described as ending at the send, and two tests patching an
    import; all fixed.
  - `change-workflow run pre-commit` (`--base origin/dev`), complete: `after-functional-change`
    passed; `pre-commit-functional` passed (`check-packaging` and the whole `make test`, local
    evidence for tree `18c787443d81`); `pre-commit`: the change checks and strict validation
    passed, `make check-repository` failed 1 of 8 checks, citations, as 7.5 records. Run
    directly on the final tree with the override, all 8 pass.

## 8. Vendor the published fee-quote contract

Replanned against the reviewed design. Delivers, once every gate below is met, the vendored schema
and vectors, the one target that imports them and the regenerated wire models. It answers to D8, to
the design's "Contract" gate and to `design.md`, "Open Questions". Touches `kit/arkhai-payments`:
- `Makefile`, a new import script, its pin file and its tests;
- `schema/SOURCE.md`, `schema/payments.schema.json` and `test-vectors/payments.json`;
- `src/market_arkhai_payments/contract_data/`, `src/market_arkhai_payments/models.py` and
  `kit/arkhai-payments/scripts/generate_models.py`;
- `tests/test_wire_contract.py` and `pyproject.toml`.

- [ ] 8.1 Decision gate, before any other task of sections 8 to 15e. Record in this task's note the
  evidence for each, and stop, changing nothing, while any is missing:
  - the signed fee-quote contract is published and reviewed, with vectors for the quote, its limit
    and its refusals, for the approval timeout and its recovery, and for the buyer's signature under
    both schemes with its refusals (D11, D24);
  - their source has an approved public provenance, and an exact schema pin that verifies against
    the published bytes (D8). The open provenance row in `openspec/changes/README.md` is settled
    with it;
  - the publication gives the schema and the vectors each a version and a digest in an approved
    public store (D8);
  - open pull request #387's edits to `kit/arkhai-payments` and the lock files are rebased on or
    settled with (this file's preamble).

  Meeting this gate opens no other: seller notice and rate activation stay outside this change.
- [ ] 8.2 Decision gate: read the published contract against `design.md`'s Context, D1 to D4, D6,
  D13, D15, D17, D18, D20, D21 and D24 to D27. Its route, field, header and refusal names may differ
  from the provisional ones, and each is used as published. A contract that lacks one of these, or
  changes what it means, returns the change to design instead of being implemented (`design.md`, D1,
  "Risks / Trade-offs" and "Open Questions"):
  - a repeated approval answered from its original operation, and a payer's transaction read that
    says definitely when there is none;
  - a typed, terminal approval timeout, distinct from a pending answer and from a lost one, whose
    operation is void;
  - at most one approval in effect for a transaction across every key naming it, and a late one
    answered so that another key cannot approve twice;
  - the quote's bindings, and a stored quote returned before any expectation is compared;
  - a distinct refusal of an acceptance instant the provider's clock has not reached;
  - the approval-term limit's read under the permission quote creation uses, and the refusal of a
    longer term;
  - the exact not-found answer, the expected fee, its conflict, and the schedule read;
  - the buyer's key in the quote request and in the signed quote, outside the terms hash (D26);
  - an approval naming a quote admitted only with the signature of the key that quote names, over
    the exact transaction, quote, service identity, mode and submitting account, under a protocol
    tag of its own and either scheme a marketplace principal has; and a missing, altered or other
    key's signature refused with a typed answer before anything is held (D24);
  - no operation key among the values signed, and a repeat, an expired one included, answered from
    its original operation whatever the service would now say of its signature, with a statement
    naming a retiring service identity still accepted (D4, D20, D24);
  - a payer's own submission under its present credential, and no standing authority or debit from a
    signature alone where another account may submit (D25);
  - a quote that reserves nothing, one quote for each payee and deal, and one approval for each
    payer, payee and deal whatever names it, an unrelated account's use of the deal changing nothing
    (D27);
  - an approval naming no quote admitted unsigned, only by legacy admission, at the current fee (D14).

  Compare the form of the signature apart from what it binds. The published request may carry the
  whole statement or only its proof, which the service checks against a statement it derives, and
  the statement may or may not name its signer. Where only that form, or a name, differs from D24's
  example, correct the example and the deltas' wording of it in this task before any code is
  written. Where a value D24 to D27 bind is missing, added or means something else, return the
  change to design. Record too whether a party can later read the signature from the service
  (`design.md`, "Open Questions"); nothing here depends on it.

  Record what was compared and the result in this task's note, with whether the timeout answers are
  signed or name the transaction (D20's first condition verifies what the contract gives), and
  whether the refusal of a future instant states the provider's own instant, which D1's log names.
- [ ] 8.3 Add one import target, ahead of the existing generator, and vendor the published schema and
  vectors through it, as
  [`cross-repository.md`, "Another repository's artifacts are vendored by one target"](../../../docs/guidance/engineering/cross-repository.md#another-repositorys-artifacts-are-vendored-by-one-target)
  requires (merge review 109, F1):
  - the target takes the source as a parameter: the published store, a directory of built artifacts,
    or a checkout of the producer, its path a parameter, built by a command the producer offers,
    encoding nothing of that repository's layout. Naming a checkout always builds it, even where the
    local folder already holds the pinned artifacts;
  - it fills one local folder, and the generator takes both the schema and the vectors from there;
  - one pin file, the only place the published store is named, gives the version and digest of the
    schema and of the vectors. The target checks the published bytes against it and refuses others,
    and only then applies the neutral `$id` and fills that folder;
  - a checkout build re-pins for local work, and a check refuses a committed pin that does not name a
    published version and its store;
  - neither the target, the pin nor `schema/SOURCE.md` names anything private.

  The generator then works from the imported files alone: run it to copy them into `contract_data/`
  and regenerate `models.py`, and record the provenance in `schema/SOURCE.md` in the approved public
  form, without naming the store the pin names. Rewrite its "Updating and installed resources", which
  describes replacing the files by hand, for the target. `check-generated` and `check-vectors` cover
  the quote, limit, timeout and signature schemas and vectors. (D8, D24.)

  Where the contract is instead published as a package on a package index, lock it from the index:
  the import target, its pin and folder, their part of 8.1's gate and of 8.4 fall away, recorded in
  this task's note.
- [ ] 8.4 Verify:
  - `make -C kit/arkhai-payments test` passes, `check-vectors` and `check-generated` included, with
    `tests/test_wire_contract.py` covering the new schemas (unit);
  - the import target, run over a directory of built artifacts, fills the folder and refuses bytes
    that differ from the pin; run over a checkout, it builds it and re-pins; and the check refuses a
    pin left naming a local build;
  - the digests the pin and `schema/SOURCE.md` record match the published bytes and the vendored
    files;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none. The vendored models change no running behaviour until section 10, and nothing
  is owed for this section alone.

## 8a. Quote, read and verify through the kit's client, and serve the contract from its fixtures

Replanned against the reviewed design. Delivers the client's quote creation, with the buyer's key,
its expected fee and typed refusals, its quote read and its approval-term limit read; the typed
approval answers D20 acts on; the published verifier in place of the provisional one; and fixtures
that serve the contract, or the contract without quotes. It answers to D8, D2, D17 (the request),
D20 (the typed answers and the fixture's one approval), D21 (the read) and D26, and to D1 and D3
through the one verifier. Section 8b adds the signature. Touches `kit/arkhai-payments`:
- `src/market_arkhai_payments/client.py`, `src/market_arkhai_payments/fee_quotes.py`,
  `src/market_arkhai_payments/seller.py` and `src/market_arkhai_payments/errors.py`;
- `src/market_arkhai_payments/fixtures/authority.py`,
  `src/market_arkhai_payments/fixtures/payments_client.py` and
  `src/market_arkhai_payments/fixtures/fee_quotes.py`;
- `tests/test_client.py`, `tests/test_fee_quotes.py`, `tests/test_wire_contract.py` and
  `tests/integration/test_fee_quote_preparation.py`.

- [ ] 8a.1 In `client.py`, add the HTTP implementation of section 3's quote port:
  - quote creation as payee, carrying the expected fee when one is given and omitting it otherwise;
  - its refusals as typed errors: the conflict, holding the applicable rate for the seller's log; an
    instant not reached; and a term too long. An uncoded `404` is told apart from every coded one;
  - the quote read by terms hash as payer, answering `active`, `expired`, or the exact
    `quote_not_found`. A missing route or a general `404` is never read as `quote_not_found`.

  (D1, D2, D3, D8, D17.)
- [ ] 8a.2 In `client.py`, add the approval-term limit read, authenticated as the payee: only a `200`
  whose `maxTermSeconds` is a positive integer is a limit, a boolean, a string and a fraction
  refused. Every other outcome is one typed failure naming its kind (unreachable, refused, route
  missing, malformed) and no credential. It sends no `fees:read` request. (D6, D21.)
- [ ] 8a.3 In `client.py` and `errors.py`, raise the exact terminal `approval_timeout` and
  `deal_already_approved` as errors of their own, verified as 8.2 recorded. A gateway's timeout, an
  untyped `5xx` or body, a pending answer and a lost one are never read as either. (D20.)
- [ ] 8a.4 Replace the provisional signature check in `fee_quotes.py` with the published verifier's
  scheme and protocol tag, verified against the receipt trust pins at the quote's `issuedAt`,
  keeping the typed result. `fixtures/fee_quotes.py` signs as the published fixture does.
  `tests/test_fee_quotes.py` runs every published vector. (D8.) Give the quote's type,
  `fee_quote_request` and `verify_fee_quote` the buyer's key: the request names the principal its
  caller gives, and the verifier requires the quote to name that principal exactly, scheme included,
  so each caller passes its Agreement's `buyer`. `PaymentSellerStage.prepare_acceptance` passes it
  to both. The key enters no terms hash, and a test holds the hash equal with and without it. A
  quote naming no key, or another, is refused like any that does not verify. (D26, D2.)
- [ ] 8a.5 Have `fixtures/authority.py` and `FakePaymentsClient` serve:
  - quote creation with the buyer's key, its expected fee, conflict and stored-quote repeat,
    refusing an attested instant their clock has not reached and a term above their settable limit;
  - the quote read, its exact not-found included, and the limit read;
  - quoted and quote-less approval, keyed, with a settable rate and legacy admission;
  - a repeated approval answered from its original operation, and the payer's transaction read with
    a definite not-found;
  - at most one approval in effect for a transaction, whatever keys name it; and a programmed
    terminal timeout, which voids its operation or lets it take effect late;
  - a mode serving neither the quote routes nor the limit, for a provider without quotes.

  So the storefronts' and buyers' local suites can settle in every mode. (D8, D13, D20, D21.)
- [ ] 8a.6 Verify:
  - `make -C kit/arkhai-payments test` passes, with `tests/test_client.py` over an HTTP mock
    transport covering: the buyer's key sent, the expected fee sent and omitted, each typed refusal,
    a lost response repeated byte for byte, each read status, a missing route told apart from
    `quote_not_found`, each limit answer and failure kind, and each approval answer that is not a
    terminal timeout (unit and library integration);
  - `tests/integration/test_fee_quote_preparation.py` covers a request naming the Agreement's buyer,
    of either scheme, and a quote naming no key, another key, or the same identifier under the other
    scheme, each refused with no row written (library integration);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none exercises these routes until sections 10 to 11b compose them. Sections 14b to 15d
  add the scenarios.

## 8b. Sign a quoted approval, and hold the signature and the one approval in the fixtures

Delivers the buyer's signed statement as the payments kit builds, signs and verifies it, its place
in the prepared request, which is the rework of section 5's preparation, and fixtures that admit a
quoted approval only under it and count one approval for each payer, payee and deal. No buyer calls
it until section 9a. It answers to D4 (the body), D8, D24, D25 and D27, and to the delta
requirements:
- "A quoted approval carries its buyer's signature", at kit level;
- "An unrelated account cannot block a quoted deal", the fixture authority's rules;
- "A payment approval statement is its own signed protocol".

Touches `kit/arkhai-payments`:
- a new module, `src/market_arkhai_payments/approval_statement.py`, with
  `src/market_arkhai_payments/client.py` and `src/market_arkhai_payments/errors.py`;
- `src/market_arkhai_payments/fixtures/authority.py`,
  `src/market_arkhai_payments/fixtures/payments_client.py` and
  `src/market_arkhai_payments/fixtures/fee_quotes.py`;
- a new test, `tests/test_approval_statement.py`, with `tests/test_prepared_approval.py`,
  `tests/test_wire_contract.py` and `tests/integration/test_prepared_approval.py`.

- [ ] 8b.1 In `approval_statement.py`, build the statement from a mandate, its verified quote, the
  authority the approval is prepared for and the submitting account; frame it through the identity
  kit's `frame_fields` under the published protocol tag; and sign and verify it with any
  `market_identity` signer. It has the values 8.2 recorded, in the published form, and names no
  operation key. The kit has this one framing: its verifier and its fixtures use it
  ([`contract-fixtures.md`, "Signed protocol messages come from the producer's fixture"](../../../docs/guidance/engineering/contract-fixtures.md#signed-protocol-messages-come-from-the-producers-fixture)).
  (D24, D25.)
- [ ] 8b.2 In `client.py`, have `prepare_approval` take a verified quote and a signer together. With
  both, the body names the quote and carries the signature. A signer that is not the principal the
  quote names, or a quote with no signer, is refused before a request is built, with a typed error;
  nothing prepares a request naming a quote without its signature. With neither, the body is section
  5's and carries none. `send_prepared` and reading a record back take no signer. (D4, D24.)
- [ ] 8b.3 Have `fixtures/authority.py` and `FakePaymentsClient` refuse, with the published typed
  answers and nothing held or recorded, a quoted approval whose signature is missing, altered, made
  by another key, made over another transaction, quote, service, mode or submitter, or sent by
  another account than it names. A repeat of a recorded operation is answered from it first. A
  quote-less approval is admitted as 8a.5 says, with no signature. (D24, D25.)
- [ ] 8b.4 Have the same fixtures count as D27 does:
  - a quote refuses nobody else's quote or approval, and holds nothing;
  - one quote for each payee and deal, a second naming other terms, payer or key refused and the
    first unchanged;
  - one approval in effect for each payer, payee and deal, quoted or not, whatever key names it;
  - another pair's quote or approval under the same deal is judged alone.

  The rules take the accounts from the mandate and the caller, never from the deal hash. (D27.)
- [ ] 8b.5 Extend the suites:
  - `tests/test_approval_statement.py` (unit): every published vector; both schemes signing and
    verifying; each bound value altered alone and refused; and a statement refused as a receipt, a
    quote, a marketplace request, response or rotation, and each of those refused as a statement;
  - `tests/test_prepared_approval.py` (unit): a quoted body that names the quote and carries the
    signature, a wrong or absent signer refused, and a quote-less body byte for byte as before;
  - `tests/integration/test_prepared_approval.py` (library integration): the bytes received are the
    recorded body, signature included, on a first send and on a re-send given no signer; each
    refusal of 8b.3 leaving no transaction and the payer's balance unchanged, and the valid approval
    then admitted; and each rule of 8b.4, among them an unrelated account's quote and quote-less
    approval before the real pair's one approval.

  (Scenarios "A quoted approval is signed", "The statement is missing, altered or another key's", "A
  signed approval is recovered", "Another account quotes or approves the same deal", "The seller
  names a second payer or key", "A buyer of either scheme signs" and "A statement is presented as
  another message", at kit level.)
- [ ] 8b.6 Verify:
  - `make -C kit/arkhai-payments test` passes, `check-vectors` and `check-generated` included (unit
    and library integration);
  - `make check-architecture` passes: the kit takes the signer from its caller and reads no profile;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none until sections 9a and 11 sign with it. Sections 14b to 15d add the scenarios.

## 9. State an explicit fee or a service without quotes, and class the seller's refusals

Replanned against the reviewed design. Delivers the kit's new settings and the first part of section
3's rework: the refusal classes, the expected fee and its conflict, the comparison of a recovered
quote, and the preparation for a provider without quotes. Section 9d gives the repeat its pacing. It
answers to D1 (the refusal table), D12, D13, D17, D18, D19 and D21 (its setting), and to the delta
requirements:
- "Acceptance refusals say whether a retry can help", at kit level;
- "A storefront's explicit fee is an expectation the quote must meet";
- "A payments service without quotes settles at the explicit fee", the storefront's half;
- "A role may state an explicit fee and a service without quotes", its validation and defaults;
- "A payments option's approval term stays within the provider's limit", its setting;
- "Seller integration faults are blocked, not retried".

The derivation from `fee_bps` stays until section 12, so the storefronts' suites pass while section
10 is unwritten. Touches:
- `kit/arkhai-payments`: `src/market_arkhai_payments/settlement_config.py`,
  `src/market_arkhai_payments/seller.py`, `src/market_arkhai_payments/agreement.py`,
  `src/market_arkhai_payments/errors.py`, `src/market_arkhai_payments/fee_quotes.py`,
  `tests/test_settlement_config.py`, `tests/test_seller.py`, `tests/test_agreement.py` and
  `tests/integration/test_fee_quote_preparation.py`;
- the schemas generated from the settings: `helm/values.schema.json`,
  `helm/charts/storefront/values.schema.json` and
  `helm/charts/bare-metal-storefront/values.schema.json`.

- [ ] 9.1 In `settlement_config.py`, add:
  - `fee_override_bps`, an optional integer from 0 to 10000, unset by default;
  - `fee_quotes`, a boolean, `true` by default;
  - `approval_validity_max_seconds`, a seller-role positive integer, 604800 by default. A role whose
    service quotes accepts a stated value, ignores it, warns, and reports it ignored in readiness
    and status.

  A value outside its range, and a boolean, string or fraction in an integer's place, is refused
  naming the setting. None is a clause input, a pool hint, a pool override or a published option
  term. No code infers `fee_quotes` from an error, a missing route, a missing quote or a stated fee.
  Run `make helm-values-schema`, which regenerates the three schemas; this branch already bumped
  their charts. (D12, D13, D19, D21;
  [`chart-render-tests.md`, "A chart's values schema types the chart's own values"](../../../docs/guidance/repository/chart-render-tests.md#a-charts-values-schema-types-the-charts-own-values).)
- [ ] 9.2 In `seller.py` and `errors.py`, class every refusal of the preparation as D1's table does,
  each carrying its code, whether it is retryable, and a cause for the log alone:
  - `payments_fee_quote_unavailable`, retryable: unreachable, a timeout, a lost answer, a `5xx`, a
    `429`, the refusal of an instant not reached, or an availability code the contract publishes;
  - `payments_seller_fault`, not retryable: a refused credential, an unauthorized or unknown
    account, a protocol violation (an empty, malformed, unknown-status or wrong-kind answer, or a
    quote that does not verify, one naming no buyer key or another among them), a missing explicit
    fee, a term too long, a deal already quoted on other terms or already approved, or any other
    `4xx`. An uncoded `404` is one of these: its cause says the quote route was not found, and
    nothing reads it as the absence of a quote;
  - `payments_fee_override_conflict`, not retryable.

  This settles section 3's handoff on a credential or protocol fault. (D1, D21.)
- [ ] 9.3 In `seller.py` and `fee_quotes.py`, have the preparation of a quoting provider:
  - send `fee_override_bps` as the expected fee when it is stated, and omit it otherwise;
  - carry the original expected fee in every repeat, whatever the configuration says by then;
  - verify a recovered quote first, then compare its fee with the explicit fee, before recording
    anything;
  - refuse a conflict with nothing recorded, and never ask again without the expected fee or with
    another. The log's cause names both rates.

  (D17.)
- [ ] 9.4 With `fee_quotes = false`, have the preparation derive the mandate from the Agreement with
  `fee_override_bps`, call no quote route and write no row in the quote table. With no explicit fee
  it refuses `payments_seller_fault`, its cause naming the missing setting. A failed quote never
  reaches this path. (D13, D18.)
- [ ] 9.5 Extend the kit's suites, with synthetic rates:
  - `tests/test_settlement_config.py` (unit): each default, each range, a stated fee leaving the mode
    unchanged, and a quoting role's stated limit reported ignored;
  - `tests/integration/test_fee_quote_preparation.py` (library integration): one case per row and
    cause of D1's table, with its code and retryability, an uncoded `404` and an unknown `4xx`
    among them; the fee expected, matched and in conflict; the repeat unchanged after the setting
    changes; an earlier quote recovered after a rate change; a recovered quote that differs; a
    provider without quotes, with and without a fee; a quoting provider that fails while a fee is
    stated, deriving nothing; and no row written on any refusal, nor for a provider without quotes.

  (Every scenario of "A storefront's explicit fee is an expectation the quote must meet"; the
  storefront scenarios of "A payments service without quotes settles at the explicit fee"; "The
  quote route is missing" and "An unknown refusal is terminal", at kit level; "Neither setting is
  stated", "A stated fee does not change the mode", "A fee outside its range is stated" and "The
  configured limit is not a positive integer".)
- [ ] 9.6 Verify:
  - `make -C kit/arkhai-payments test` passes (unit and library integration);
  - the storefronts' values-schema tests and `make -C helm test-render` pass against the regenerated
    schemas (static configuration);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none until section 10 composes the preparation. Sections 15 and 15a add the scenarios.

## 9a. Adopt and sign for the verified quote, or take the fee of a provider without quotes

Replanned against the reviewed design. Delivers the payments kit's buyer side for a new approval:
with a quoting provider it reads, verifies, adopts and signs for the quote or takes the legacy
quote-less path; with a provider without quotes it derives the mandate at its own explicit fee, or,
stating none, at the seller's; and everything else approves nothing. The buyer no longer requires or
reads `fee_bps`. It answers to D2, D3, D5 (the event's content), D9, D10, D14, D16, D18, D24, D25
and D26, and to the delta requirements:
- "The buyer adopts only the verified quote it reads from the payments service";
- "A quoted approval carries its buyer's signature";
- "A payments service without quotes settles at the explicit fee", the buyer's half;
- "Accepted deals keep the fee they were accepted at".

Touches `kit/arkhai-payments`: `src/market_arkhai_payments/buyer.py`,
`src/market_arkhai_payments/client.py`, `src/market_arkhai_payments/agreement.py`,
`src/market_arkhai_payments/errors.py`, `tests/test_buyer.py`, `tests/test_agreement.py` and
`tests/integration/test_prepared_approval.py`.

- [ ] 9a.1 In `buyer.py`, have a new approval at a quoting provider compute the terms hash of the
  buyer's own derived mandate, read the quote as payer, and:
  - on `active`, verify it through `verify_fee_quote` with the Agreement's `buyer` as its key, check
    that the buyer's account is the payer, and, once `confirm` has been given, prepare the request
    naming the quote, signed through 8b.2;
  - on the exact `quote_not_found` alone, prepare it quote-less and unsigned, reporting a later
    `fee_quote_required` as the seller's storefront needing an upgrade;
  - refuse an expired quote before any new approval, as needing a new checkout;
  - refuse an altered or unrelated quote;
  - refuse any other answer, a missing route included, as a payments integration fault.

  The kit's `approval_event_fields` gains the signed quote, its status and terms hash, or the
  finding that no quote exists. (D2, D3, D5, D14.)

  `approve` takes the buyer's signer from its caller, and `check` and `resend` take none. The
  statement names the paying account as its submitter, and the call is authenticated by that
  account's credential as today. For a quoted approval, a signer that is absent, or is not the
  Agreement's `buyer`, prepares, records and sends nothing. No failure of a quote, a signer or a
  signature, the service's refusal of one included, leads to a quote-less approval or a successor;
  the service's refusal is reported by its type. (D24, D25, D26.)
- [ ] 9a.2 Have a buyer stating `fee_override_bps` require the mandate's fee to equal it before
  approving, on the quoted and the quote-less path alike. The refusal names the buyer's own setting.
  A re-send of a recorded request compares nothing. (D4, D14, D16.)
- [ ] 9a.3 With `fee_quotes = false`, have the buyer read no quote and:
  - stating a fee, derive the mandate at it and refuse one that differs;
  - stating none, derive the mandate at the fee the seller's carries, and refuse one that differs in
    anything else or whose fee is not an integer from 0 to 10000.

  Either way the checked mandate's fee, and whether the buyer's setting or the seller's statement
  supplied it, is available to the caller before any request is prepared, so each buyer can show it.
  The event records that the provider is configured as issuing none, the fee and its source.
  `PaymentApproval`'s constructor no longer requires `fee_bps`. (D10, D16, D18.)
- [ ] 9a.4 Confirm that `agreement.py`'s `require_bound_to` reads only the stored mandate's fee, and
  pin it with a case in `tests/test_agreement.py`: after acceptance the rate, `fee_override_bps` and
  `fee_quotes` each change, and the stored fee stays in force. (D9.)
- [ ] 9a.5 Extend `tests/test_buyer.py` (unit) and `tests/integration/test_prepared_approval.py`
  (library integration) over the fixture authority:
  - a verified quote adopted; an earlier quote used just before its deadline across a rate change; a
    quote at its deadline; an altered and an unrelated quote; a quote naming no key or another;
  - the quoted approval signed by an Ed25519 and by an EIP-191 buyer, only after its confirmation,
    and a declined one signing nothing; an absent and a wrong signer recording and sending nothing;
    each typed refusal of a signature reported with no second request; and the statement rebuilt
    from the recorded event alone and verified, in whichever form the contract carries it;
  - no signature on the quote-less path, nor at a provider without quotes;
  - the quote-less path and its upgrade report; each unusable answer approving nothing;
  - an explicit fee that matches and one that differs, quoted and quote-less;
  - a provider without quotes, with a matching fee, a differing fee and none; with none, a mandate
    differing in amount, party, authority or deadline, and a fee that is out of range or no integer,
    each approving nothing;
  - a default buyer meeting such a provider and approving nothing;
  - a stated `fee_bps` that no approval reads.
- [ ] 9a.6 Verify:
  - `make -C kit/arkhai-payments test` passes (unit and library integration);
  - `kit/deal-servicing`'s suite passes;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: shown deployed once sections 10 to 14a are in, by the scenarios sections 14b to 15c
  add and every paid scenario.

## 9b. Read the transaction before a resume approves anew, or hold the run

Replanned against the reviewed design. Delivers, in the payments kit and the core buyer, the rework
of section 7's resume for a run with no recorded request: it reads the transaction as payer, adopts
one that verifies exactly, approves anew only at the authority the run recorded, and otherwise
holds. Section 9e's successor uses the same read. It answers to D4, and to the delta requirement "A
payment approval keeps one operation identity" in its scenarios of a released and an unsent run.
Section 11a wires it into the buyers. Touches:
- `kit/arkhai-payments`: `src/market_arkhai_payments/buyer.py`,
  `src/market_arkhai_payments/client.py`, `src/market_arkhai_payments/errors.py`,
  `tests/test_buyer.py` and `tests/integration/test_prepared_approval.py`;
- `core/buyer`: `src/core_buyer/deal_helpers.py`, `pyproject.toml` and
  `tests/unit/test_resume_helpers.py`.

- [ ] 9b.1 In `buyer.py`, add the operation a resume calls when its run holds no recorded request. It
  takes the run's recorded authority, or none, and reads the transaction for the accepted mandate's
  ID as payer, at the recorded authority, or at the configured trusted service when none is recorded.
  It answers one of three typed results:
  - **adopted**, when the signed snapshot verifies exactly against the accepted Agreement, the
    mandate, its parties, its transaction ID and the configured mode;
  - **definitely absent**, only on a definite not-found from the recorded authority;
  - **held**, for everything else: an ambiguous or unreadable answer, a snapshot that does not
    verify, a configured service that is not the recorded one, or a not-found where no authority is
    recorded.

  Nothing is sent by this operation, and it takes no operator statement. (D4.)
- [ ] 9b.2 In `core/buyer`, add a mechanism-neutral run-log event holding the authority a buyer is
  configured for, read back into `DealContext`. Records that conflict or are malformed are a fault,
  as those of `SETTLEMENT_REQUEST_PREPARED` are, and never read as no record. (D4.)
- [ ] 9b.3 Give the held result one report: the run, its transaction ID and its approval deadline,
  with no suggestion of a new checkout. (D4; the Migration Plan.)
- [ ] 9b.4 Extend the suites:
  - `tests/test_buyer.py`: each adopted, absent and held case above, a differing Agreement, mandate,
    party, transaction ID and mode among them, and no approval sent in any;
  - `tests/integration/test_prepared_approval.py`: an approval whose response was lost, found and
    adopted with one operation at the fixture authority;
  - `core/buyer/tests/unit/test_resume_helpers.py`: the authority read back, absent, malformed and
    in conflict.
- [ ] 9b.5 Verify:
  - `make -C kit/arkhai-payments test` and `core/buyer`'s suite pass (unit and library integration);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none until section 11a wires it into the buyers. Section 15b adds the released-run
  rows.

## 9c. Answer a refused preparation once on every acceptance route

Replanned against the reviewed design. Delivers the negotiation runtime's one mechanism-neutral
refusal, carrying a code and whether it is retryable, and its one mapping on every acceptance route
of the three storefronts, an administrator's force-accept included. It answers to D1, and to the
delta requirement "Acceptance refusals say whether a retry can help". Touches:
- `kit/negotiation-runtime`: `src/market_negotiation_runtime/runtime.py`,
  `src/market_negotiation_runtime/__init__.py`, `tests/unit/test_runtime.py` and
  `tests/unit/test_administrative_acceptance.py`;
- `kit/storefront`: `src/market_storefront_kit/deal_control_routes.py` and
  `tests/unit/test_deal_control_routes.py`;
- `domains/vms/storefront/src/market_storefront/controllers/negotiate_controller.py`,
  `domains/apicredits/storefront/src/apicredits_storefront/controllers/negotiate_controller.py` and
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/api.py`;
- `core/buyer`: a new test, `tests/unit/test_acceptance_refusals.py`;
- each changed package's `pyproject.toml`.

- [ ] 9c.1 In `runtime.py`, add the refusal a preparation step raises: a code, whether it is
  retryable, and the listing ID, with no mechanism named. It propagates before the first write on
  every acceptance path. (D1.)
- [ ] 9c.2 Map it once, in a component the routes share: `503` when retryable and `409` when not,
  with the body `{"error": <code>, "listing_id": …, "hint": <fixed text for the code>}` and no rate,
  instant, cause or credential. Each storefront's opening and continuation, and `kit/storefront`'s
  force-accept, answer through it. No route catches a payments error itself. (D1.)
- [ ] 9c.3 Test the mapping and what a released buyer does with it:
  - in `kit/negotiation-runtime` and `kit/storefront`, both statuses, the exact body, and nothing
    recorded, through an opening, a continuation and a force-accept;
  - in `core/buyer`, that each of the three answers ends the negotiation as failed and approves
    nothing. Section 15b proves the same with a released buyer's own artifact.

  The new values are an incompatible change to the packages that serve them, so each takes its
  version bump
  ([`package-versions.md`, "Before 1.0.0"](../../../docs/guidance/repository/package-versions.md#before-100)).
  (Scenarios "A force-accept is refused" and "A released buyer is refused".)
- [ ] 9c.4 Verify:
  - the suites of `kit/negotiation-runtime`, `kit/storefront` and `core/buyer` pass (unit), with the
    three storefronts' suites (application integration through the typed client);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none raises the refusal until section 10. Sections 15 and 15a exercise it.

## 9d. Pace a repeated quote request to its bound

Delivers the second part of section 3's rework: the paced, bounded repeat of the identical quote
request, in place of its three unpaused attempts, which covers a storefront clock up to 5 seconds
ahead of the provider's. It answers to D1 ("The repeat is paced and bounded"), and to the delta
requirement "A quote request is repeated within a stated bound". Touches `kit/arkhai-payments`:
`src/market_arkhai_payments/seller.py`, `src/market_arkhai_payments/errors.py`,
`src/market_arkhai_payments/fixtures/fee_quotes.py`, and a new test,
`tests/test_fee_quote_repeat.py`.

- [ ] 9d.1 In `seller.py`, replace `FEE_QUOTE_ATTEMPTS`. The identical request, its attested instant
  and expected fee unchanged, is repeated only after a lost answer, a `5xx`, a `429` or the refusal
  of an instant not reached; any other cause is answered at once. The repeat:
  - pauses between attempts, never holding the event loop;
  - measures its bound, 5 seconds from the first failure, on the monotonic clock, through a clock
    and a pause its caller can inject;
  - makes a last attempt at the bound while the answers stay ones it repeats on, cutting short a
    pause that would run past it, and starts none after the bound;
  - sends nothing at or after the request's own `expires`, read on the process's time source.

  It never attests an earlier instant. (D1;
  [`implementation.md`, "One time source per process"](../../../docs/guidance/engineering/implementation.md#one-time-source-per-process).)
- [ ] 9d.2 When the bound is exhausted on an instant not reached, refuse
  `payments_fee_quote_unavailable` and log an error naming the difference between the clocks: the
  difference the answer states, or, where the contract states none (8.2), that it exceeds the bound.
  The refusal carries neither an instant nor a cause. (D1.)
- [ ] 9d.3 Add `tests/test_fee_quote_repeat.py`, unit tests on a controlled clock and pause, with no
  real wait:
  - a provider reaching the instant within the bound, and one reaching it just under 5 seconds after
    the first refusal, which only the attempt at the bound admits;
  - a difference past the bound, refused with its logged error;
  - an expiry inside the bound, with no attempt at or after it, and one exactly at the bound;
  - a `429` and a `5xx` followed by a quote, with one quote held at the provider;
  - a lost answer repeated byte for byte;
  - a seller fault and a conflict, each sent once;
  - the wall clock moved during the repeat, changing no bound.

  (Every scenario of "A quote request is repeated within a stated bound"; "A lost quote response is
  recovered".)
- [ ] 9d.4 Verify:
  - `make -C kit/arkhai-payments test` passes (unit and library integration);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none on a clock difference, since every party of a lane shares one lane time; the
  controlled-clock tests are its evidence. A provider error through a running storefront is section
  10's, and section 15 shows an unavailable one deployed.

## 9e. State each approval's attempt, and prepare its one successor

Delivers, in the payments kit and the core buyer, the rework of section 5's prepared request, section
6's loader and section 7's resume that the provider's terminal approval timeout needs. It answers to
D20, D4 (the prepared request's identity) and D5 (its record), and to the delta requirements:
- "A void approval has at most one successor";
- "A payment approval keeps one operation identity", its attempt and transaction ID;
- "Payment buyers record the verified fee quote and resume under one operation", the successor's
  event and its faults, at the loader.

Section 11b wires it into the buyers. Touches:
- `kit/arkhai-payments`: `src/market_arkhai_payments/client.py`,
  `src/market_arkhai_payments/buyer.py`, `src/market_arkhai_payments/errors.py`,
  `tests/test_prepared_approval.py`, `tests/test_buyer.py` and
  `tests/integration/test_prepared_approval.py`;
- `core/buyer`: `src/core_buyer/deal_helpers.py` and `tests/unit/test_resume_helpers.py`.

- [ ] 9e.1 In `client.py`, have `PreparedApproval` state its attempt, `original` or `successor`, and
  its transaction ID. Remove the property that strips `approve-` from the key: the ID is the body's
  mandate's. `from_wire` checks the attempt, the ID and the key against that mandate, and refuses a
  record that states no attempt, which no release wrote. No code reads an ID or an attempt out of a
  key. (D4, D20; section 5's correction note.)
- [ ] 9e.2 Add the successor's preparation: the original's exact body bytes, the signature of a
  quoted one included, and its authority, under `approve-successor-<transaction_id>`. It takes no
  signer. It refuses to build one from anything but an original, and no function builds a third
  request. (D20.)
- [ ] 9e.3 In `buyer.py`, act on an approval's answer as D20's table does:
  - `approval_timeout` or `deal_already_approved`: read the transaction through 9b.1's read, and
    adopt one that verifies exactly;
  - on a definite not-found after an original's `approval_timeout`, prepare, record through the
    caller's callback, and send one successor, only while the configured service is still the
    recorded one, a retiring identity included, the mandate's deadline has not passed, and the run
    records no successor;
  - past the deadline, report the approval as expired; on an issuer no longer trusted, refuse naming
    the recorded authority;
  - hold on every other answer, and after a successor's own timeout and its final read, with 9b.3's
    report;
  - every other outcome keeps its type and prepares no successor.

  A lost answer re-sends the same request, whichever attempt it is. (D20.)
- [ ] 9e.4 Add the resume of a recorded successor. It checks the successor's body and authority
  against the original's, reads the transaction first, adopts a verified one, re-sends the
  successor's recorded bytes only on a definite not-found, and otherwise holds. It never re-sends the
  original. (D20.)
- [ ] 9e.5 In `core/buyer`, add the event `settlement_request_successor_prepared`, with its reason,
  and have `DealContext` read the successor beside the original without interpreting either. A
  successor with no original before it, two that differ and a malformed one are faults, refused
  through `require_settlement_request`. The original's event is never rewritten. (D5, D20.)
- [ ] 9e.6 Extend the suites:
  - `tests/test_prepared_approval.py` (unit): both attempts read back exactly, and each mismatch of
    attempt, ID, key and body refused;
  - `tests/test_buyer.py` (unit) and `tests/integration/test_prepared_approval.py` (library
    integration), over the fixture authority: one successor and one charge; a late approval adopted
    from the read, and from `deal_already_approved` to the successor; a late approval that does not
    verify; a second timeout held; a crash before the successor is recorded, and one after; the
    deadline passed; the issuer removed; and no successor after a lost, pending, conflicting,
    reused-key, expired or unknown answer, a refused signature, a gateway's timeout or an untyped
    `5xx`; and a quoted successor carrying the signature first made, admitted by the fixture's
    check;
  - `core/buyer/tests/unit/test_resume_helpers.py` (unit): the successor read back, and each fault.

  (Every scenario of "A void approval has at most one successor", at kit level.)
- [ ] 9e.7 Verify:
  - `make -C kit/arkhai-payments test` and `core/buyer`'s suite pass (unit and library integration);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none until section 11b wires it into the buyers. Section 15c adds the scenario.

## 9f. Refuse one settlement option alone, and hold a payments option to its provider's limit

Delivers, in the shared kits, the mechanism-neutral refusal of one option while it is built, and the
payments kit's check of an option's approval term. It answers to D21, and to the delta requirements:
- "Publication derives all ready settlement options", its option refusal;
- "A payments option's approval term stays within the provider's limit", at kit level.

Sections 10b and 10c wire it into the storefronts. Touches:
- `kit/settlement-runtime`: `src/market_settlement_runtime/rate_publication.py`,
  `src/market_settlement_runtime/configuration.py`, `src/market_settlement_runtime/__init__.py`,
  `tests/unit/test_rate_publication.py` and `pyproject.toml`;
- `kit/arkhai-payments`: `src/market_arkhai_payments/settlement_config.py`,
  `src/market_arkhai_payments/presets.py`, `tests/test_settlement_config.py`,
  `tests/test_presets.py` and `tests/test_approval_window.py`;
- the `pyproject.toml` of each package pinning the settlement runtime exactly.

- [ ] 9f.1 In `kit/settlement-runtime`, add one option refusal an option builder or a preset helper
  raises. It carries a reason code, a detail, and whether the mechanism is ruled out by configuration
  or unknown, and names no mechanism's rule. `ClausePublication` catches it on its once and its
  recurring path alike, reports it through `diagnose` with its code and detail, publishes the clause's
  and the candidate's other options, and returns it beside the artifacts, so a composition can class
  the mechanism. `derive_rate_preset` lets it through rather than turning it into
  `recurring_preset_unusable`. Every other `ValueError` keeps its present effect, the whole
  candidate's refusal included. (D21.)
- [ ] 9f.2 In `kit/arkhai-payments`, have the once builder and the recurring helper take the limit
  publication passes them, a number of seconds or the failure 8a.2 names, and check the clause's
  approval term under either of its names, `window` or `approval_window`:
  - a term above the limit is refused `approval_term_exceeds_provider_limit`, ruled out by
    configuration, its detail naming both values;
  - a failed read refuses the option `approval_term_limit_unavailable`, unknown, its detail naming
    the kind of failure and no credential;
  - a term equal to the limit publishes unchanged, and no term is lowered;
  - a builder given neither a limit nor a failure refuses, naming the missing input, so no
    composition publishes unchecked.

  Neither reads a rental's duration, a rate part's maximum term, a delivery deadline or a dispute
  window. Readiness is unchanged and contacts no service. (D21.)
- [ ] 9f.3 Add the kit function a storefront's publication calls for its limit: with `fee_quotes =
  true` the authenticated read of 8a.2 as the payee, off the event loop; with `fee_quotes = false`
  `approval_validity_max_seconds`, with no request. It keeps nothing between calls. (D21.)
- [ ] 9f.4 Extend the suites (unit):
  - `tests/unit/test_rate_publication.py`: with a neutral mechanism, an option refused alone on each
    path, ruled out and unknown, its peers publishing; and any other failure still refusing the whole
    candidate;
  - the payments kit's: a term below, at and above the limit under each name, once and recurring; a
    long rental with a short approval term; each failure kind; no request with `fee_quotes = false`,
    whose default is 604800 seconds; and no credential in any detail.

  (Scenarios "A quoting service states its limit", "An approval term equals the limit", "A long
  rental has a short approval term", "The limit read is refused" and "A service without quotes has
  no limit route", at kit level.)
- [ ] 9f.5 Bump `arkhai-kit-settlement-runtime` by a minor, 0.9.3 to 0.10.0, for its new public API.
  Move the exact pins on it in `core/buyer`, `kit/arkhai-payments`, `kit/config`,
  `kit/contact-exchange` and the VM and bare-metal buyers, and bump each package a moved pin changes
  that this branch has not already bumped
  ([`package-versions.md`](../../../docs/guidance/repository/package-versions.md)).
- [ ] 9f.6 Verify:
  - `kit/settlement-runtime`'s and `kit/arkhai-payments`' suites pass (unit and library integration);
  - `make check-architecture` passes: the settlement runtime names no payments concept;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none until sections 10b and 10c wire it.

## 10. Quote at acceptance in each payments storefront

Replanned against the reviewed design. Delivers the three storefronts' composition of the
preparation step: each obtains, verifies and records the quote at acceptance and derives the mandate
with its fee, or settles at its explicit fee with a provider without quotes, or refuses the
acceptance by class. It answers to D1, D5, D7, D17, D18 and D26, and to the delta requirements:
- "The storefront obtains the fee quote at acceptance and fails closed";
- "Acceptance refusals say whether a retry can help";
- "A quote request is repeated within a stated bound";
- "A storefront's explicit fee is an expectation the quote must meet";
- "A payments service without quotes settles at the explicit fee", the storefront's half;
- "The storefront retains the signed fee quote";
- "The mandate binds the deal and its parties";
- "Seller integration faults are blocked, not retried".

Touches the three storefronts' negotiation runtimes and settlement stages, and the tests named
below:
- `domains/vms/storefront/src/market_storefront/negotiation_runtime.py`,
  `domains/vms/storefront/src/market_storefront/settlement_stages.py` and
  `domains/vms/storefront/src/market_storefront/settlement_composition.py`;
- `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/negotiation_runtime.py` and
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/settlement_stages.py`;
- `domains/apicredits/storefront/src/apicredits_storefront/negotiation_runtime.py`,
  `domains/apicredits/storefront/src/apicredits_storefront/settlement_stages.py` and
  `domains/apicredits/storefront/src/apicredits_storefront/settlement_composition.py`.

- [ ] 10.1 Have each storefront supply section 1's hook on an Agreement selecting
  `arkhai.payments.v1`, running sections 9 and 9d's preparation over section 8a's client and section
  2's store. Its `accepted_data` or `agreement_artifacts` builds `settlement_data` from the prepared
  mandate, whose shape is unchanged. The quote request names the accepted Agreement's `buyer`
  principal, never one from the route's caller or configuration (D26). The hook raises section 9c's
  refusal from the kit's code and retryability. The storefront's log and stage events name the
  cause, a seller fault as an error and a conflict with both rates. Contact-only listings, other
  mechanisms and the servicing of accepted deals do not run the step. (D1, D5, D7, D17, D18.)
- [ ] 10.2 Add, per storefront, application-integration cases through the typed client and the kit's
  fixture authority, for a quoting provider:
  - a quote governs a new paid checkout, its row recorded with an unchanged `settlement_data`, and
    the request names the Agreement's buyer key, through a negotiation route and a force-accept;
  - a quote naming no key, or another: `409 payments_seller_fault`, with nothing recorded;
  - Payments unreachable, or answering `503` past the bound: `503 payments_fee_quote_unavailable`;
  - a `429` or an instant not reached that clears within the bound, the acceptance carrying the
    instant first fixed and one quote held; the bound is waited on an injected pause;
  - an uncoded `404` at the quote route, an unknown `4xx`, a refused credential, and an empty,
    malformed, wrong-kind or unverified answer: `409 payments_seller_fault`, sent once, logged as an
    error with no cause in the body, the missing route named in the log;
  - each refusal recording no acceptance and leaving the thread open, while an accepted deal and a
    contact-only listing continue;
  - a rate change reaching the same storefront, configuration and listing: the new checkout carries
    the new rate, and an earlier one keeps its quote;
  - an acceptance failing after its row was written recording no acceptance, and one retried within
    the same second;
  - a different quote answered for recorded terms, refused with the first row unchanged;
  - an administrator's force-accept quoting too, and an opening preview contacting no quote route
    and building no payments artifact.

  Place them in the files named in 1.5, or beside them. (Every scenario of "The storefront obtains
  the fee quote at acceptance and fails closed", "Acceptance refusals say whether a retry can help"
  but the released buyer's, and "The storefront retains the signed fee quote"; D1's preview.)
- [ ] 10.3 Beside them, add the cases of the two fee settings:
  - an explicit fee that matches;
  - one in conflict, through a negotiation route and a force-accept: `409
    payments_fee_override_conflict`, with neither rate in the body and both in the log;
  - `fee_quotes = false` with a fee: the mandate at that fee, no quote route called and no row;
  - `fee_quotes = false` with none: refused `409 payments_seller_fault`, the log naming
    `fee_override_bps`;
  - a preview under `fee_quotes = false` building no payments artifact.

  (D12, D13, D17, D18.)
- [ ] 10.4 Verify:
  - the cases of 10.2 and 10.3 pass in all three storefronts (application integration through the
    typed client), with each storefront's integration suite;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: every paid scenario's acceptance quotes once section 14's double serves quotes, among
  them `e2e_vm_payment_purchase`, `e2e_bare_metal_payment_deal` and `e2e_credits_payment_deal`, and
  sections 15 and 15a add the quote scenarios.

## 10a. Prove the quote read and the limit read in the payments check, and show the schedule as advice

Replanned against the reviewed design. Delivers `check-payments`' quote-read and limit-read steps,
each failing the check of a storefront that could take no paid booking or publish no paid option,
and its advisory fee schedule, which never changes the result. It answers to D6 (`check-payments`),
D15, D18 and D21, and to the delta requirements:
- "A storefront checks its payments access from its own container";
- "The payments check reports the fee schedule as advice".

Touches:
- `kit/arkhai-payments`: `src/market_arkhai_payments/access_check.py`,
  `src/market_arkhai_payments/client.py`, `tests/test_access_check.py` and
  `tests/test_access_check_tls.py`;
- the storefronts' commands: `domains/vms/storefront/src/market_storefront/cli.py`,
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/cli.py` and
  `domains/apicredits/storefront/src/apicredits_storefront/cli.py`, with the tests named below;
- the charts' Helm tests, unchanged but for what 10a.4 finds:
  `helm/charts/storefront/templates/tests/payments-check-test.yaml` and
  `helm/charts/bare-metal-storefront/templates/tests/payments-check-test.yaml`.

- [ ] 10a.1 In `access_check.py`, after the balance read, read the quote for a terms hash no mandate
  has, under the same credential. Only the exact `404 quote_not_found` passes. A missing route, a
  general `404`, any other answer or an unreadable one fails the check, naming the quote read as its
  step. (D6, D18.)
- [ ] 10a.2 Then make 8a.2's limit read as the named account, under the same credential and with no
  `fees:read`. Only a `200` with a positive integer `maxTermSeconds` passes. Any other outcome fails
  the check, naming the limit read as its step, the kind of failure and no credential. With
  `fee_quotes = false` neither read is requested, each is reported as not applicable, and the result
  is unchanged. (D6, D21.)
- [ ] 10a.3 Read the provider's fee schedule as advice: its applicable rate, a pending change, and a
  conflict of either with `fee_override_bps`. A missing permission, a missing route or any error
  reports it as unknown. Neither the schedule nor its absence changes the result, and nothing but the
  check reads it. (D15.)
- [ ] 10a.4 Test every answer in `tests/test_access_check.py`, and the outcome's JSON line and exit
  code, both steps' failures included, in each storefront's command test:
  - `domains/vms/storefront/tests/unit/cli/test_check_payments.py`;
  - `domains/bare_metal/storefront/tests/test_check_payments_cli.py`;
  - `domains/apicredits/storefront/tests/unit/test_cli_check_payments.py`.

  Confirm that the charts' Helm tests, which run the command, need no change to fail on the new
  steps. (Scenarios "The service serves the quote read", "The service does not serve quotes", "The
  storefront's service issues no quotes", "The service answers the limit read", "The limit cannot be
  read by the check", "The credential cannot read the schedule" and "A pending change conflicts with
  the explicit fee".)
- [ ] 10a.5 Verify:
  - `make -C kit/arkhai-payments test` and the three command tests pass (unit and library
    integration);
  - `make -C helm test-render` passes (static configuration);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: no scenario runs the command. Each lane's target runs it from the storefront's own
  container before any scenario (`e2e-tests/Makefile`), and the local Helm release's test pods run
  it, so both fail on the quote read or the limit read until section 14's double serves them. Its
  passing there is this section's deployed evidence.

## 10b. Hold the compute storefronts' payments options to the limit

Delivers the VM and bare-metal storefronts' publication over section 9f: each obtains the limit when
it publishes payments clauses, publishes every other option when one is refused, and holds, closes or
withholds a listing by why the option was refused. It answers to D21, and to the delta requirements:
- "Publication derives all ready settlement options";
- "A compute candidate with no settlement option yields no listing";
- "A payments option's approval term stays within the provider's limit".

Touches:
- `domains/vms/storefront/src/market_storefront/settlement_composition.py`,
  `domains/vms/storefront/src/market_storefront/services/listing_service.py` and
  `domains/vms/storefront/src/market_storefront/services/publication_loop.py`;
- `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/settlement_composition.py`,
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/publication_composition.py` and
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/publication.py`;
- `domains/vms/storefront/tests/integration/test_publication_loop.py`,
  `domains/vms/storefront/tests/integration/test_listings_api.py`,
  `domains/vms/storefront/tests/unit/test_unbacked_settlement_options.py`,
  `domains/vms/storefront/tests/unit/test_settlement_publication.py`,
  `domains/bare_metal/storefront/tests/test_publication_cycle.py` and
  `domains/bare_metal/storefront/tests/test_http_publication_settlement.py`.

- [ ] 10b.1 Have each storefront's publication step obtain the limit through 9f.3 when a candidate
  has an admissible payments clause and payments is ready, and pass it to the shared step. A cycle
  asks a quoting provider at most once and a later cycle asks again; a create asks for itself. A
  candidate with no payments clause, a contact-only listing, a negotiation, an acceptance and a deal
  already accepted ask for nothing. Every other path that builds an option, the VM storefront's
  rebuild of a stored listing among them, passes the limit too. (D21.)
- [ ] 10b.2 Where a candidate is left with no option, class each mechanism from its readiness blockers
  and from the refusals the step returned: a ready mechanism whose options were all refused is
  unknown when any refusal says so, and ruled out otherwise. In the VM storefront
  `_admissible_settlement_terms` decides this, and in bare metal `publication_payload`; a ready
  mechanism that built nothing and was refused nothing stays ruled out. `NoSettlementOption` and the
  shared cycle then hold or close as they do today. (D21.)
- [ ] 10b.3 Report every refused option under its site and pool in `publication_derivation` and in
  the storefront's log: `approval_term_exceeds_provider_limit` with both values, and
  `approval_term_limit_unavailable` with the mechanism and the kind of failure, once while it stands,
  and no credential. (D21; the operator's word for a permanent failure.)
- [ ] 10b.4 Add application-integration cases per storefront, through the publication loop's typed
  controls and the kit's fixture authority:
  - a payments-only open listing held on its last-published terms, and no new listing for a new
    candidate, for a limit that is unreachable, refused `401`, `403`, `404`, or malformed, the
    listing refreshed once a read succeeds;
  - a mixed listing published with its Alkahest option alone, its payments option back on the first
    cycle that reads the limit, under the same listing identity;
  - a read limit refusing a payments-only listing's only term, closing it `no_settlement_option`,
    and reopening it once the term fits; the same refusal in a mixed listing dropping that option
    alone;
  - once and recurring options alike; a term equal to the limit; a recurring option with a ten-minute
    approval term and a ninety-day maximum term;
  - `fee_quotes = false` with the default and with a stated limit, requesting none;
  - a limit lowered under an accepted deal, which is serviced as before;
  - a VM create whose only mechanism is payments, refused while the limit cannot be read;
  - the report and the log of each, with no credential in either.

  (Scenarios "A mechanism cannot verify its option beside a ready one", "A payments-only listing
  cannot verify its limit", "A read limit refuses the only option", "The limit cannot be read", "The
  limit read is refused" and "The limit is lowered under an accepted deal".)
- [ ] 10b.5 Verify:
  - the cases of 10b.4 pass (application integration through the typed client), with both
    storefronts' suites;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: every compute lane publishes its payments options through the limit once section 14's
  double serves it, and section 15 adds the failed read and the excessive term.

## 10c. Hold the API-credit storefront's payments options to the limit

Delivers the same for the API-credit storefront, which builds its options when a listing is created,
through the registry and without the shared step: its seed waits, its create answers by class, and a
listing with another mechanism is created without payments. It answers to D7 and D21, and to the
delta requirements "API-credit listing creation waits for or names an unreachable mechanism" and "A
payments option's approval term stays within the provider's limit". Touches:
- `domains/apicredits/storefront/src/apicredits_storefront/settlement_composition.py`,
  `domains/apicredits/storefront/src/apicredits_storefront/services/listing_service.py`,
  `domains/apicredits/storefront/src/apicredits_storefront/controllers/listings_controller.py` and
  `domains/apicredits/storefront/src/apicredits_storefront/listing_seed.py`;
- `domains/apicredits/storefront/tests/unit/test_unreached_mechanisms.py`,
  `domains/apicredits/storefront/tests/unit/test_startup_seed_quota.py` and
  `domains/apicredits/storefront/tests/integration/test_publish_reconcile.py`.

- [ ] 10c.1 In `publication_artifacts`, obtain the limit through 9f.3 when a payments clause is ready
  to build, pass it to the builder, catch 9f.1's option refusal for that clause alone, log it as
  10b.3 does, and return the refusals beside the readiness. (D21.)
- [ ] 10c.2 In `listing_service.py`, count a ready mechanism refused as unknown among the unreached
  ones:
  - a create with nothing else to publish answers `503` naming payments, and the same request
    succeeds once a read succeeds;
  - a create with another mechanism's option succeeds without payments, and the listing keeps the
    options it was created with;
  - a create refused because a read limit rules out its only option answers `400` with that refusal's
    code;
  - the seed waits while payments is unknown, whatever other mechanisms it uses, and names it in its
    report; a term a read limit refuses beside another option does not stop it, and with nothing
    else to publish gives it up.

  (D21.)
- [ ] 10c.3 Add the cases:
  - in the two unit files, the classification and the seed's waiting, resuming and giving up;
  - in `test_publish_reconcile.py`, application integration through the typed client and the fixture
    authority: each create above, the retried create, the seed published with both options after a
    read succeeds and without a restart, and `fee_quotes = false` requesting no limit.

  (Scenarios "The seed cannot verify the payments limit", "An operator creates a payments-only
  listing while the limit cannot be read" and "An operator creates a mixed listing while the limit
  cannot be read".)
- [ ] 10c.4 Verify:
  - the cases of 10c.3 pass (unit, and application integration through the typed client), with the
    storefront's suite;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: the API-credit lane's seed and creates publish through the limit once section 14's
  double serves it, among them `e2e_credits_payment_deal`'s. No scenario fails the read there, and
  none is owed: section 15 shows the failed read deployed, and these cases the API-credit outcomes.

## 11. Adopt and sign for the verified quote, or show the seller's fee, in each payment buyer

Replanned against the reviewed design. Delivers the VM, bare-metal and API-credit buyers' adoption
of section 9a's approval: each hands over its marketplace signer, records what it found in the
prepared-approval event, approves by it, and reports each refusal as D3 and D16 state it. With a
quoting provider its confirmation is unchanged; with a provider without quotes it also shows the fee
and who stated it. It answers to D3, D5 (the buyer), D7, D10, D14, D16, D18, D24, D25 and D26, and
to the delta requirements:
- "The buyer adopts only the verified quote it reads from the payments service";
- "A quoted approval carries its buyer's signature", with "Composition roots inject signers" and
  "Arkhai payment request and receipt authentication", in each buyer;
- "A payments service without quotes settles at the explicit fee", the buyer's half;
- "Payment buyers record the verified fee quote and resume under one operation", its scenarios of a
  quote and of a service that issues none.

Touches:
- `domains/vms/buyer/src/arkhai_vms_buyer/arkhai_payments.py`,
  `domains/vms/buyer/src/arkhai_vms_buyer/settlement_stages.py`,
  `domains/vms/buyer/src/arkhai_vms_buyer/buy_cli.py` and
  `domains/vms/buyer/src/arkhai_vms_buyer/settle_cli.py`;
- `domains/apicredits/buyer/src/arkhai_apicredits_buyer/payments.py`,
  `domains/apicredits/buyer/src/arkhai_apicredits_buyer/buy_cli.py` and
  `domains/apicredits/buyer/src/arkhai_apicredits_buyer/settle_cli.py`;
- `domains/bare_metal/buyer/src/arkhai_bare_metal_buyer/settlement_stages.py` and
  `domains/bare_metal/buyer/src/arkhai_bare_metal_buyer/cli.py`;
- the VM and API-credit storefronts' `tests/integration/test_payment_approval_recovery.py`, a new
  `test_payment_approval.py` in the bare-metal storefront's `tests/integration/`,
  `domains/bare_metal/buyer/tests/test_run_log_recovery.py`, and each buyer's own tests.

- [ ] 11.1 Have each buyer read `fee_override_bps` and `fee_quotes` from its own section, and report a
  refusal from section 9a's approval:
  - an expired quote, as needing a new checkout;
  - a refusal requiring a quote, as the seller's storefront needing an upgrade;
  - a fee that differs from the buyer's own, naming its setting;
  - any other unusable answer, as a payments integration fault;
  - a signer that is not the Agreement's buyer, and a signature the service refuses, each by its
    type and as sending no unsigned approval.

  Each passes the signer it already holds where it approves: VM's `settle_payment`, API credits'
  `settle_api_credit_payment` and bare metal's `PaymentStage.settle`. The payments call keeps the
  payer's own credential, and no signer or credential enters the run log. The VM storefront's
  `domains/vms/storefront/examples/payment_smoke.py`, which approves in process, hands one over too. `buy` without a prompt
  signs as it approves today. (D24, D25.)

  With a quoting provider each buyer's confirmation shows what it shows today: the agreed terms for
  VM, the validated mandate for API credits, and the disclosures for bare metal. (D3, D10, D16.)
- [ ] 11.2 With `fee_quotes = false`, have each buyer show the mandate's fee and whether its own
  setting or the seller's statement supplied it: before the confirmation it asks for, or, where the
  command or `--yes` asks for none, before the approval's first send. Every confirmation asked for
  today is still asked. The run log's event holds the fee and its source. (D10, D16, D18.)
- [ ] 11.3 Add application-integration cases, each running the production buyer command against the
  served storefront and the fixture authority. The VM and API-credit cases go in the two
  `test_payment_approval_recovery.py` suites; bare metal's go in the new file, over the harness
  `domains/bare_metal/storefront/tests/integration/test_watchdog_buy.py` composes:
  - a verified quote adopted and named in the approval, with the run log holding the signed quote,
    its status, its terms hash and the prepared request before the first send, whose signature
    verifies as the run's own principal's; and, in one storefront's suite, for an EIP-191 buyer too;
  - a quote naming another key refused, nothing sent;
  - an earlier quote used just before its deadline across a rate change, and a quote at its deadline
    refused as needing a new checkout;
  - an altered or unrelated quote refused, and an unusable answer approving nothing;
  - an older storefront's checkout approved quote-less and unsigned while legacy admission is on,
    and reported as needing an upgrade once it is off;
  - a buyer's explicit fee that matches, and one that differs, approving nothing;
  - a provider without quotes: both roles at one fee; the buyer stating none, shown the seller's fee
    before it approves, with and without a confirmation, and declining; differing fees; a mandate
    that differs in more than its fee; and a default buyer;
  - for VM and API credits, a response lost at a provider without quotes, repeated and resumed with
    one approval and one charge, and a resume after the quote expired re-sending the recorded
    request, its signature unchanged, with no new quote.

  (Every scenario of "The buyer adopts only the verified quote …"; the buyer scenarios of "A payments
  service without quotes …"; "A run is resumed after the quote expired"; "A resume finds the quote
  expired"; "The run log holds the quote"; "The payments service issues no quotes".)
- [ ] 11.4 Verify:
  - the cases of 11.3 pass (application integration);
  - each buyer's suite passes (unit), `domains/bare_metal/buyer/tests/test_run_log_recovery.py`'s
    event order among them;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: every paid purchase adopts a quote once section 14's double serves quotes, among them
  `e2e_vm_payment_purchase`, `e2e_bare_metal_payment_deal` and `e2e_credits_payment_deal`, and
  sections 15 and 15a add the quote scenarios.

## 11a. Record the buyer's authority before an acceptance, and hold a run that cannot prove it

Replanned against the reviewed design. Delivers the rework of section 7's VM and API-credit resumes
over section 9b: each buyer records its configured payments authority before it logs an acceptance,
and a resume with no recorded request adopts, approves anew or holds. Bare metal resumes no approval,
so it is unchanged. It answers to D4 and D7, and to the delta requirements:
- "A payment approval keeps one operation identity", its scenarios "A released run's approval is
  found", "A released run's approval is not found" and "An unsent run proves its authority";
- "Payment buyers record the verified fee quote and resume under one operation", its scenarios "A
  run with no recorded request is resumed" and "A run's signer is recovered for a new approval".

Touches:
- `domains/vms/buyer/src/arkhai_vms_buyer/buy_cli.py`,
  `domains/vms/buyer/src/arkhai_vms_buyer/negotiate_cli.py`,
  `domains/vms/buyer/src/arkhai_vms_buyer/settle_cli.py`,
  `domains/vms/buyer/src/arkhai_vms_buyer/arkhai_payments.py` and
  `domains/vms/buyer/src/arkhai_vms_buyer/settlement_stages.py`;
- `domains/apicredits/buyer/src/arkhai_apicredits_buyer/buy_cli.py`,
  `domains/apicredits/buyer/src/arkhai_apicredits_buyer/negotiate_cli.py`,
  `domains/apicredits/buyer/src/arkhai_apicredits_buyer/settle_cli.py` and
  `domains/apicredits/buyer/src/arkhai_apicredits_buyer/payments.py`;
- `domains/vms/buyer/tests/test_recorded_approval.py`,
  `domains/vms/buyer/tests/test_buy_resume_cli.py`, and the two storefronts'
  `test_payment_approval_recovery.py`.

- [ ] 11a.1 In every command that logs an acceptance which may settle in `arkhai.payments.v1`, a
  fresh `buy` and a `negotiate` whose run `settle` later resumes, append section 9b's authority event
  before the acceptance is logged; a fresh buy does it under the run's lock. A run that settles
  another way records none. (D4.)
- [ ] 11a.2 On a resume, `settle` or the settlement step of `buy --from`, under the run's lock:
  - a run with a recorded request re-sends it as section 7 does, but for section 11b's successor;
  - otherwise section 9b's read decides: an adopted transaction goes on to commit with no approval
    sent; a definite absence at the recorded authority goes through section 9a's new approval,
    signed with the signer of the principal the run recorded, whatever the profile's current key is,
    and approving nothing when that signer cannot be recovered (D24); anything else holds the run.

  A held run's log is kept as written, and the command exits with section 9b's report. No option
  overrides a hold. (D4.)
- [ ] 11a.3 Add application-integration cases for each buyer, in the two
  `test_payment_approval_recovery.py` suites, a released run being one written with neither record:
  - a released run whose approval exists, adopted, committed and charged once;
  - a released run with none, held with its run, transaction ID and approval deadline, nothing sent
    and its log unchanged;
  - an ambiguous answer, an unverified snapshot and a changed service, each held;
  - a run that recorded its authority but no request, one left by `negotiate` among them, approved
    once after a definite not-found, and again after the buyer's profile rotated, signed by the
    run's own principal;
  - the authority event preceding the acceptance's in a fresh buy's and a negotiate's log.

  Section 7's tests that approve anew on a run with no record change with the decision they pinned.
  Name each in this task's note.
- [ ] 11a.4 Verify:
  - the cases of 11a.3 pass in both storefronts' suites (application integration), and both buyers'
    suites pass (unit);
  - the bare-metal buyer's suite passes unchanged;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: section 15 resumes a lost approval and approves a negotiated run, and section 15b
  resumes runs a released buyer wrote.

## 11b. Send and recover the one successor in each payment buyer

Delivers the three buyers' use of section 9e: a terminal approval timeout is recovered by one
recorded successor, a late approval is adopted, and a second timeout ends held. Bare metal uses it
within its one purchase command and still resumes nothing. It answers to D7 and D20, and to the delta
requirements:
- "A void approval has at most one successor";
- "Payment buyers record the verified fee quote and resume under one operation", its scenarios "A
  timed-out approval gets its successor", "A run with a successor is resumed" and "A run's records
  are unsound".

Touches the buyers' source and test files section 11 names, and
`domains/bare_metal/buyer/tests/test_payment_run_lock.py`.

- [ ] 11b.1 Have each buyer append core's successor event through the kit's recording callback before
  the successor's first send, under the lock that already covers its approval, and report a hold after
  two timeouts, an expired approval and an untrusted issuer as 9e.3 states them. (D20.)
- [ ] 11b.2 Have the VM and API-credit resumes of a run whose log holds a successor call 9e.4's
  resume. Unsound records send nothing and refuse, naming the fault. (D20.)
- [ ] 11b.3 Add application-integration cases per buyer over the served storefront and the fixture
  authority:
  - one successor approved and one charge, the log holding the original unchanged and the successor
    recorded before its first send, each marked with its attempt and both carrying one signature;
  - a late approval adopted, before and after the successor is sent;
  - a second timeout, held with its run, transaction ID and approval deadline and no third key;
  - a lost and a pending answer, preparing no successor;
  - for VM and API credits: a run stopped after its successor was recorded, resumed to one approval;
    a second resume of a held run, sending no third key; a run whose recorded issuer was removed; and
    each unsound record.
- [ ] 11b.4 Verify:
  - the cases of 11b.3 pass (application integration), and the three buyers' suites pass (unit);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: section 15c adds the scenario. The bare-metal buyer's successor is shown here only,
  since the VM lane proves the code the buyers share.

## 12. Retire the configured fee in the kit

Replanned against the reviewed design. Delivers the payments kit's retirement of `fee_bps`, now that
sections 10 to 11b left no caller of it:
- a mandate derived from a verified quote, or, with a provider without quotes, from the storefront's
  `fee_override_bps`, and never from `fee_bps`;
- a stated `fee_bps` accepted, ignored and reported by readiness and status;
- `fee_policy_missing` kept for a seller of a provider without quotes and no explicit fee, and for
  nothing else.

It answers to D6 (configuration and readiness), D12, D13, D16 and D18, and to the delta requirements:
- "Payments configuration separates accounts and credentials" (its `fee_bps` sentences);
- "A role may state an explicit fee and a service without quotes", its readiness;
- "The mandate binds the deal and its parties".

Touches `kit/arkhai-payments`: `src/market_arkhai_payments/agreement.py`,
`src/market_arkhai_payments/seller.py`, `src/market_arkhai_payments/settlement_config.py`,
`tests/test_settlement_config.py`, `tests/test_agreement.py`, the kit's other tests that derive with
a configured fee, and the three storefronts' and the buyers' readiness tests.

- [ ] 12.1 Remove every reading of `fee_bps` from `agreement.py` and `seller.py`, keeping the
  derivation itself for D18's path, where it reads `fee_override_bps`. Kit tests deriving with
  `fee_bps` derive from a quote, or state the path without quotes. (D1, D9, D18.)
- [ ] 12.2 In `settlement_config.py`:
  - accept a stated `fee_bps` as ignored, with readiness and status reporting it as ignored. This is
    a compatibility path whose retirement row closeout adds to the release handbook (D6);
  - narrow the blocker `arkhai_payments.fee_policy_missing` to a seller's `fee_quotes = false` with
    no `fee_override_bps`, naming `fee_override_bps` even where `fee_bps` is stated (D18). A buyer
    stating none has no blocker (D16);
  - have readiness and status report `fee_quotes = false` (D13).

  Readiness still contacts no service.
- [ ] 12.3 Extend `tests/test_settlement_config.py`:
  - a stated `fee_bps` accepted, ignored and reported, with no mandate derived or checked with it;
  - a seller publishing with no fee meeting no blocker;
  - a seller of a service without quotes and no explicit fee blocked, `fee_bps` stated or not, and
    reported; a buyer of one not blocked.

  Have each storefront's readiness suite assert the seller's cases through its typed client, with an
  accepted deal still serviced under the blocker: in
  `domains/vms/storefront/tests/integration/test_publication_loop.py`, and the bare-metal and
  API-credit storefronts' readiness tests. (Scenarios "A profile still states the fee", "A seller
  publishes without a fee", "The fee comes from the quote", "A service without quotes has no fee" and
  "A buyer of a service without quotes states no fee".)
- [ ] 12.4 Verify:
  - `make -C kit/arkhai-payments test` passes (unit and library integration);
  - the three storefronts' and buyers' suites pass with no `fee_bps` read (application integration
    through the typed client);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: every lane's storefronts and buyers ignore any `fee_bps` they still state, and section
  13 removes it from the lanes' settings.

## 13. Remove the service fee from every profile, example and chart

Replanned against the reviewed design. Delivers the removal of `fee_bps` and its defaults from what a
seller or buyer is given, with neither `fee_override_bps` nor `fee_quotes = false` in its place: D6
and D12, and the delta requirements "Marketplace deployment never owns payment-provider state" and
"Marketplace deployment config contains consumer data only". It also touches the e2e settings and
lane configurations, the kit's examples and their README section, and the seller quickstart. The
payments-lane double's own fee setting stays (D6). Touches:
- the storefront profiles: `domains/apicredits/storefront/src/apicredits_storefront/settings.toml`,
  `domains/apicredits/storefront/storefront.credits.toml`,
  `domains/apicredits/storefront/storefront.credits.lane.toml`,
  `domains/bare_metal/storefront/storefront.dev.toml` and
  `domains/vms/storefront/storefront.bob.lane.toml`;
- the examples: `domains/vms/storefront/examples/README.md`,
  `domains/vms/storefront/examples/payment_smoke.py`,
  `domains/vms/buyer/examples/authority_selection.py`,
  `domains/vms/buyer/src/arkhai_vms_buyer/config_cli.py`,
  `kit/arkhai-payments/examples/lifecycle.py`, `kit/arkhai-payments/examples/local_e2e.py`,
  `kit/arkhai-payments/examples/rate.py`, `kit/arkhai-payments/README.md` ("Seller option and
  mandate" and "Local first use"), and `kit/deal-servicing/examples/preempt.lane.toml`;
- the charts: `helm/local-values.yaml`, `helm/bare-metal-release-values.yaml`,
  `helm/charts/storefront/examples/production-values.yaml`,
  `helm/fixtures/payments-ed25519-values.yaml` and `helm/charts/e2e-tests/values.schema.json`,
  with their render tests;
- the e2e settings: `e2e-tests/settings.toml`, `e2e-tests/config/config-payments-lane.yml`,
  `e2e-tests/tests/e2e/roles/helpers/payments.py` and
  `e2e-tests/tests/unit/test_domain_stack_configuration.py`;
- `docs/seller-quickstart.md`, and the tests that state `fee_bps` today (the list
  `git grep -n fee_bps` gives, outside `docs/attachments/`, which are records of their revision).

- [ ] 13.1 Remove `fee_bps` and every default supplying it from the profiles, examples, chart
  values, schema, e2e settings and quickstart above. Tests that state it only to satisfy the
  removed requirement drop it. Tests of the ignored-and-reported path keep stating it. Every rate
  left in a public test, example, document or log is a generic synthetic rate. None of these files
  gains `fee_override_bps` or `fee_quotes = false`. (D6, D8, D12.)
- [ ] 13.2 Have each storefront chart's render test, `helm/charts/bare-metal-storefront/tests/test_render.py`
  and `helm/tests/test_release_topology.py` among them, assert that no rendered value or profile
  states `fee_bps`, `fee_override_bps`, `fee_quotes = false` or another fee rate. Have one case per
  storefront chart state `fee_override_bps`, `fee_quotes = false` and
  `approval_validity_max_seconds` and render them unchanged, since a deployment using a provider
  without quotes needs them. Bump each chart whose packaged files changed and this branch has not
  already bumped
  ([`helm-charts.md`](../../../docs/guidance/repository/helm-charts.md);
  [`chart-render-tests.md`](../../../docs/guidance/repository/chart-render-tests.md)).
  (Scenario "No fee rate is rendered".)
- [ ] 13.3 Verify:
  - `make -C helm test-render` passes (static configuration);
  - `e2e-tests/tests/unit/test_domain_stack_configuration.py` passes (unit);
  - the kit's first-use examples run, `make -C kit/arkhai-payments first-use` and `first-use-rate`;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: every lane's storefronts and buyers start with no fee configured, so every paid
  scenario runs on the quote, as sections 14 to 15c make it.

## 14. Serve quotes, the limit and voided approvals from the payments-lane double

Replanned against the reviewed design. Delivers the lanes' Payments stand-in serving the published
quote routes, its approval-term limit, its schedule, quoted or quote-less keyed approval, and the
rule that a transaction has at most one approval in effect. It answers to D8, D13, D15, D17, D20,
D21 and D24 to D27, and to the provider's admission the Migration Plan's matrix states. Touches
`tools/payments-lane-double`:
- `src/payments_lane_double/app.py`, `src/payments_lane_double/admission.py` and
  `src/payments_lane_double/accounts.py`;
- `fixtures/accounts.toml`;
- `tests/unit/test_admission.py`, `tests/integration/test_double.py` and `pyproject.toml`.

It also touches the two `e2e-tests` scenario modules 14.6 names, and `e2e-tests/pyproject.toml`.

- [ ] 14.1 Serve the published quote creation and quote read over the double's engine:
  - the buyer's key required in the request and repeated in the signed quote;
  - one quote for each payee and deal, holding nothing, the stored quote returned to an identical
    request before any expectation is compared, and another payer, key or terms refused;
  - a first request whose expected fee differs from the current rate refused
    `fee_override_conflict`, storing nothing;
  - the `expires == at + termSeconds` and `at <= now < expires` checks, an instant not yet reached
    refused as the contract names it, a term above the limit refused with the limit, and its rate as
    the fee;
  - the read by payer or payee, `active` or `expired`, and the exact `quote_not_found` otherwise;
  - signing as the published fixture does, in test mode only.

  The double keeps its own fee setting as its current rate. (D1, D8, D17, D21.)
- [ ] 14.2 Serve the limit read under the permission quote creation uses, its limit a setting of the
  double, seven days by default. A credential without that permission is refused. (D6, D21.)
- [ ] 14.3 Admit a quoted approval by its quote until the quote's deadline at the quoted fee, only
  with the signature of the key that quote names, checked by the payments kit's own verifier,
  refusing any other as the contract names it before anything is held; and a quote-less one at the
  current rate only while legacy admission is on, refusing as the contract names it
  (`fee_quote_required`, `fee_mismatch`). Answer a repeated approval of one transaction from its
  original operation, under its key, and the payer's transaction read with a definite not-found when
  there is none. Keep at most one approval in effect for each payer, payee and deal, and so for a
  transaction, another pair's use of the deal changing nothing: another key for one that took effect
  is answered `deal_already_approved`, and a voided operation's key repeats its terminal answer.
  (D8, D13, D20, D24, D27; the Migration Plan's matrix.)
- [ ] 14.4 Serve the fee schedule read, with its applicable and pending rates, refusing a credential
  without its permission. (D15.)
- [ ] 14.5 Extend the double's suites with each case above, among them an approval at the quoted fee
  after the rate moved, a repeat after the quote expired, an identical create after the rate moved,
  both keys of one transaction in either order, each refused signature leaving no transaction and
  the payer's balance unchanged, and an unrelated account's quote and quote-less approval leaving
  the real pair's checkout payable once. Bump the package's version.
- [ ] 14.6 Hand a signer to the end-to-end callers that approve in process,
  `tests/e2e/roles/scenarios/vms/payment_deal.py` and
  `tests/e2e/roles/scenarios/vms/test_vm_activation_lapse.py` in `e2e-tests`: the marketplace signer
  of the buyer their Agreement names, from the settings they already read. No buyer command needs a
  change. Bump `e2e-tests`' version. (D24.)
- [ ] 14.7 Verify:
  - the double's unit and integration suites pass (unit, and library integration over HTTP);
  - each lane comes up and its storefront's `check-payments` passes both reads, run locally through
    the lane's target (system);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: every paid scenario now quotes against the double and signs for its quote, among them
  `e2e_vm_payment_purchase`, `e2e_vm_payment_deal`, `e2e_vm_activation_lapse`,
  `e2e_bare_metal_payment_deal` and `e2e_credits_payment_deal`, and sections 14b to 15c add the
  quote scenarios.

## 14a. Step the double's rate, limit, admission and answers through typed controls

Replanned against the reviewed design. Delivers the controls a scenario needs to move the double
between the design's provider states, each a deterministic step. It answers to D8, D13, D20, D21 and
D26, and to [`lane-doubles.md`](../../../docs/guidance/repository/lane-doubles.md). Touches:
- `tools/lane-double-controls/src/lane_double_controls/routes.py`,
  `tools/lane-double-controls/src/lane_double_controls/models.py`,
  `tools/lane-double-controls/src/lane_double_controls/client.py`, its tests and `pyproject.toml`;
- `tools/payments-lane-double`: `src/payments_lane_double/app.py`,
  `src/payments_lane_double/rules.py`, `tests/integration/test_controls.py`,
  `tests/integration/test_faults.py` and `pyproject.toml`.

- [ ] 14a.1 Add typed controls, in the contract `lane_double_controls` holds, for:
  - setting the current rate and a pending one, both synthetic;
  - setting the approval-term limit;
  - switching legacy admission;
  - switching the quote routes and the limit read off, so the double serves the vendored contract
    without them, as a provider that issues no quotes or one rolled back.

  Each is served and proven as the double's other controls are, and states how a scenario restores
  it. (D8, D13, D21.)
- [ ] 14a.2 Have the double's rules match the quote, limit and approval routes, so a scenario can:
  - lose a quote creation's answer after it is stored, or an approval's after it is recorded, and
    refuse either before the engine;
  - refuse the limit read with a published code, and answer it malformed;
  - answer a quote creation, or a quote read, with an altered, an unrelated or a malformed quote, or
    with one validly signed that names another key or none;
  - answer an approval `approval_timeout` with its operation void, or with the approval taking effect
    at the scenario's own later step, for a named transaction and a stated number of matches.

  The double decides none of these itself. (D8, D20; D11's lanes session;
  [`test-doubles.md`, "A double mirrors its producer"](../../../docs/guidance/engineering/test-doubles.md#a-double-mirrors-its-producer).)
- [ ] 14a.3 Extend `tests/integration/test_controls.py` and `tests/integration/test_faults.py` with
  each control and rule through the typed client, no fault applying to a control route or the health
  check. Bump both packages' versions.
- [ ] 14a.4 Verify:
  - the double's and `tools/lane-double-controls`' suites pass (library integration over HTTP);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none of its own. The scenarios of sections 14b to 15c drive each control.

## 14b. Prove the buyer's key and the one approval per deal in the VM lane

Delivers the end-to-end scenario of a quoted checkout only its own buyer can sign for and no
unrelated account can block, and the first stages the quote scenarios share. Section 15 adds the
refusal of a bad signature to the rate-change scenario, whose live counterpart observes it too. It
answers to D11, D24, D26 and D27, and to the deployed scenarios of "A quoted approval carries its
buyer's signature" and "An unrelated account cannot block a quoted deal". Touches `e2e-tests`:
- `tests/e2e/roles/scenarios/vms/test_vm_signed_approval.py`, a new helper,
  `tests/e2e/roles/helpers/fee_quote_stages.py`, and `tests/unit/test_fee_quote_stages.py`;
- `pyproject.toml`, `Makefile` and `README.md`.

- [ ] 14b.1 In `fee_quote_stages.py`, define two stages through the shipped buyer: a checkout
  negotiated and quoted and held unapproved, by `negotiate`; and its approval, by `settle --from`.
  Beside them, an assertion, unit-tested failing on each part alone, that a run's recorded request
  carries a signature verifying as its Agreement's buyer, over its own quote and transaction, with
  the paying account as submitter. (D11, D24.)
- [ ] 14b.2 Add `e2e_vm_signed_approval` in the VM lane, holding the lane's loops:
  - a checkout approved and settled once under its buyer's signature;
  - a quote creation answered with a quote naming another key: the acceptance refused
    `payments_seller_fault`, with nothing recorded;
  - a quote read answered with one naming another key: the buyer approving nothing, quoted or
    quote-less, and the payer's transaction read finding none; the rule removed, the run then
    settled once;
  - while a checkout is held, two uses of its deal hash by the lane's second payer account, through
    the payments kit's own client: a quote it creates as payee, and, legacy admission on, a quote-less
    approval it makes to the same seller. The checkout is then approved and settled once, and nothing
    is delivered for the other payment. The scenario funds that account through the double's funding
    control.

  (D24, D26, D27.)
- [ ] 14b.3 Register the marker in `e2e-tests/pyproject.toml` with its description, select it in the
  VM lane, and describe it in `e2e-tests/README.md`.
- [ ] 14b.4 Verify:
  - the scenario passes in the VM lane, run locally through its target, not concurrently with
    another integrated acceptance gate (system), and the `e2e-tests` unit suite passes;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: `e2e_vm_signed_approval`. API credits and bare metal sign through the same kit, shown
  at application integration in section 11 and by their paid scenarios.

## 15. Prove the quote across a rate step and a lost response in the lanes

Replanned against the reviewed design. Delivers the end-to-end scenarios of a quoting provider. It
answers to D11, D21, D24 and the proposal's Acceptance, and to the deployed scenarios of "The
storefront obtains the fee quote at acceptance and fails closed", "The buyer adopts only the
verified quote it reads from the payments service", "A payment approval keeps one operation
identity" and "A payments option's approval term stays within the provider's limit". Touches
`e2e-tests`:
- `pyproject.toml`, to register the markers, and `Makefile`, whose marker expressions are each lane's
  selection;
- `tests/e2e/roles/scenarios/vms/test_vm_fee_quote.py` and
  `tests/e2e/roles/scenarios/apicredits/test_credits_fee_quote.py`;
- `tests/e2e/roles/helpers/fee_quote_stages.py` and
  `tests/e2e/roles/helpers/producer_assertions.py`, with `tests/unit/test_fee_quote_stages.py` and
  `tests/unit/test_producer_assertions.py`;
- `README.md`.

- [ ] 15.1 In `fee_quote_stages.py`, complete the stages the lane and section 15d's paired scenario
  share, beside section 14b's held checkout and its approval: the same request re-sent, by a second
  `settle --from`; a new checkout on the same storefront, configuration and listing; and three bad
  approvals of a held checkout. The bad approvals name its valid quote with no signature, an altered
  one and another key's. The scenario builds them, since SCM's client prepares none: from the payments
  kit's own statement and signer, then altered, each sent once under the payer's test credential and an
  operation key of its own, never the run's. A stage that calls a control of the
  double is the lane's own
  ([`test-doubles.md`, "Shared stages never depend on a double"](../../../docs/guidance/engineering/test-doubles.md#shared-stages-never-depend-on-a-double)).
  In `producer_assertions.py`, add the one assertion both hold a checkout to. It compares exactly the
  fee of its quote, mandate, receipt and snapshot, its terms hash, transaction ID, attested instants
  and deadline, and that the transaction has one approval. Add a second, on the bad approvals: each
  answered with the contract's typed refusal and followed by the payer's transaction read finding
  none, and the valid approval then taking effect once. The unit cases show each field, and each part
  of the second, failing alone. (D11, D22, D24.)
- [ ] 15.2 Add `e2e_vm_fee_quote` in the VM lane, on lane time, holding the lane's loops as every
  module there does
  ([`deterministic-tests.md`, "Pause the loop, then advance it explicitly"](../../../docs/guidance/repository/deterministic-tests.md#pause-the-loop-then-advance-it-explicitly)):
  - a checkout quoted at r1 and held, its three bad approvals each refused with no transaction left;
    then the double's rate stepped to r2, and the checkout approved just before its deadline at r1
    with exactly one approval and one settlement;
  - a checkout read at its deadline, refused as needing a new checkout, and a new checkout quoting
    r2;
  - the approval's answer lost and the run resumed, before and after the deadline, recovering the one
    original operation with no renewal;
  - an altered and an unrelated quote refused before approval;
  - quote creation refused `503`, so a new paid acceptance is answered
    `payments_fee_quote_unavailable`; then the quote routes switched off, so it is answered
    `payments_seller_fault`. In both, an accepted deal's servicing and a contact-only listing
    continue;
  - the limit read refused, a publication step leaving an open payments-only listing as it was and
    status naming the failed read; then the limit set below the option's term, a step closing it, and
    restored, a step reopening it.

  Every rate is synthetic. (D11, D21; the proposal's Acceptance.)
- [ ] 15.3 Add `e2e_credits_fee_quote` in the API-credit lane: the rate step with a checkout held
  across it, and the lost answer resumed. (D7, D11.)
- [ ] 15.4 Register both markers in `e2e-tests/pyproject.toml`, each with its description, add each to
  its lane's selection in `e2e-tests/Makefile`, describe both in `e2e-tests/README.md`, and bump
  `e2e-tests`' version.
- [ ] 15.5 Verify:
  - both scenarios pass in their lanes, run locally through each lane's target, not concurrently with
    another integrated acceptance gate (system);
  - each lane's `check-payments` passes the quote read and the limit read, and the lanes' other paid
    scenarios pass, the bare-metal lane's included;
  - the `e2e-tests` unit suite passes, its source checks of holds and cleanup order included;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: `e2e_vm_fee_quote` and `e2e_credits_fee_quote`, with every paid scenario, among them
  `e2e_vm_payment_purchase`, `e2e_vm_payment_deal`, `e2e_vm_recurring_purchase`,
  `e2e_bare_metal_payment_deal` and `e2e_credits_payment_deal`.

## 15a. Prove an explicit fee and a provider without quotes in the lanes

Replanned against the reviewed design. Delivers the end-to-end scenarios of the two fee settings:
the Migration Plan's table of explicit fees. Its row of a storefront stating no fee at a provider
without quotes is proven at application integration in section 12, and needs no lane. It answers to
D10, D11, D12, D13, D16, D17 and D18, and to the deployed scenarios of "A storefront's explicit fee
is an expectation the quote must meet" and "A payments service without quotes settles at the explicit
fee". The lanes' own profiles state neither setting (D6), so each storefront here is a service of the
VM lane with a configuration of the scenario's own, beside a provisioning service of its own, since a
provisioning service serves one storefront
([`DEPLOYMENT_AND_CONFIG.md`, "Release topology"](../../../docs/development/DEPLOYMENT_AND_CONFIG.md#release-topology)).
Touches:
- `compose.vms-lane.yml`, and the scenario storefronts' and provisioning services' configuration
  under `e2e-tests/config/`;
- `e2e-tests`: `pyproject.toml`, `Makefile`, `README.md`, `config/config-vms-lane.yml`,
  `tests/e2e/roles/scenarios/vms/conftest.py`,
  `tests/e2e/roles/scenarios/vms/test_vm_explicit_fee.py`,
  `tests/e2e/roles/scenarios/vms/test_vm_provider_without_quotes.py`, and
  `tests/e2e/roles/helpers/fee_quote_stages.py`.

- [ ] 15a.1 Add the two storefronts to the lane, one stating `fee_override_bps` and one also
  `fee_quotes = false`. Name every service they bring in the lane profile's `lane_time` section and
  hold its loops through the lane's hold fixtures, so none runs on wall time or acts unstepped.
- [ ] 15a.2 Add `e2e_vm_explicit_fee`, with the storefront stating r1:
  - quoted and settled at r1 while the double's rate is r1;
  - a quote creation's answers lost until the acceptance is refused `payments_fee_quote_unavailable`,
    the rate stepped to r2 with lane time held, and the acceptance made again at the same instant,
    recovering the quote issued at r1 and settling at it;
  - a new booking after the step refused `409 payments_fee_override_conflict`, with nothing recorded,
    the negotiation open and neither rate in the answer;
  - a buyer whose own explicit fee differs from the quoted one refusing before it approves.

  (D16, D17.)
- [ ] 15a.3 Add `e2e_vm_provider_without_quotes`, the double's quote routes and limit read off and the
  storefront stating `fee_quotes = false`:
  - its payments listing published with no limit requested, and both roles at one fee settled with
    no quote route called and no signature sent;
  - a buyer stating no fee, shown the seller's before it approves, settled at it;
  - the approval's answer lost, then repeated and resumed, with exactly one approval and one charge;
  - a buyer stating another fee, and one on the default settings, each approving nothing;
  - with the quote routes on again and a buyer stating `fee_quotes = false`, a quote-less approval
    admitted only while legacy admission is on and at the current rate.

  (D10, D13, D16, D18, D21.)
- [ ] 15a.4 Register both markers in `e2e-tests/pyproject.toml` with their descriptions, select them in
  the VM lane, and describe them in `e2e-tests/README.md`. A unit test in
  `e2e-tests/tests/unit/test_domain_stack_configuration.py` holds that only the scenario storefronts'
  configuration states either setting.
- [ ] 15a.5 Verify:
  - both scenarios pass in the VM lane, run locally through its target, not concurrently with
    another integrated acceptance gate (system), and the `e2e-tests` unit suite passes;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: `e2e_vm_explicit_fee` and `e2e_vm_provider_without_quotes`.

## 15b. Prove the compatibility matrix and a released buyer's runs in the lanes

Replanned against the reviewed design. Delivers the evidence that upgraded and released parties
settle, or refuse, as the Migration Plan's matrix states, and that an upgraded buyer never approves a
released run twice. It answers to D4, D11 and D14, to the Migration Plan's matrix, and to the
deployed scenarios "A released buyer is refused", "A released run's approval is found" and "A
released run's approval is not found". An older party is the latest marketplace release's own
published packages, at the versions that release's bill of materials records, installed from the
public package index: a lane reaches no private registry
([`repository-content.md`, "Private dependencies stay out of its tests"](../../../docs/guidance/engineering/repository-content.md#private-dependencies-stay-out-of-its-tests)).
Touches:
- `compose.vms-lane.yml`, a new directory `released/` in `e2e-tests` holding the released buyer's and
  storefront's pinned requirements and the storefront's Dockerfile, and the released storefront's
  configuration under `e2e-tests/config/`;
- `e2e-tests`: `pyproject.toml`, `Makefile`, `README.md`, `config/config-vms-lane.yml`,
  `tests/e2e/roles/scenarios/vms/conftest.py`,
  `tests/e2e/roles/scenarios/vms/test_fee_quote_compatibility.py`, helpers under
  `tests/e2e/roles/helpers/`, and a new `tests/unit/test_released_parties.py`.

- [ ] 15b.1 Install the released parties, each in an environment of its own, from the public index at
  exact versions, with hashes, never from the repository's wheelhouse: the buyer as `market` with its
  VM domain, and the storefront as a lane service over a database its own migration command builds,
  configured as that release reads it, its credential included, beside a provisioning service of its
  own. The pins name the release they are of. `tests/unit/test_released_parties.py` holds that every
  repository distribution they install is pinned with its hash and none comes from the wheelhouse,
  and holds each to that release's bill of materials where the checkout holds its tag. Each added
  service joins lane time and the holds as 15a.1's do. (D11.)
- [ ] 15b.2 Add `e2e_fee_quote_compatibility` in the VM lane, one row per cell of the matrix. Each
  row runs with the rate unchanged, after a step from r1 to r2, and with legacy admission off. It
  asserts exactly one approval for each admitted combination, and the stated refusal, with no
  approval, for each refused one. Each older party states its own `fee_bps`. Both upgrade orders are
  rows of their own: a storefront upgraded first, whose quoted checkout the older buyer approves
  quote-less and unsigned; and a buyer upgraded first, which approves an older storefront's checkout
  so. Each is asserted unsigned and admitted only while legacy admission is on, and the upgraded
  pair's approval asserted signed in every column. (D11, D14, D24; the Migration Plan's matrix; the
  proposal's Acceptance.)
- [ ] 15b.3 With the released buyer, meet each of `payments_fee_quote_unavailable`,
  `payments_seller_fault` and `payments_fee_override_conflict` at an upgraded storefront: its
  negotiation ends as failed and it approves nothing. (D1.)
- [ ] 15b.4 Resume with the upgraded buyer two runs the released buyer wrote:
  - one whose approval's answer was lost, adopted and committed with exactly one approval and one
    charge;
  - one whose approval was refused before the engine, held with its run, transaction ID and approval
    deadline, nothing sent and its log unchanged.

  (D4.)
- [ ] 15b.5 Register the marker in `e2e-tests/pyproject.toml` with its description, select it in the VM
  lane, and describe it in `e2e-tests/README.md`.
- [ ] 15b.6 Verify:
  - the scenario passes in the VM lane, run locally through its target from a checkout with no
    registry credential, not concurrently with another integrated acceptance gate (system);
  - the `e2e-tests` unit suite passes;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: `e2e_fee_quote_compatibility`.

## 15c. Prove the one successor after a provider's terminal timeout in the lanes

Delivers the end-to-end scenario of an approval the provider voids: one successor and one charge, a
late approval adopted, and no third key. It answers to D11 and D20, and to the deployed scenarios of
"A void approval has at most one successor". Touches `e2e-tests`: `pyproject.toml`, `Makefile`,
`README.md`, `tests/e2e/roles/scenarios/vms/test_vm_approval_successor.py` and
`tests/e2e/roles/helpers/fee_quote_stages.py`.

- [ ] 15c.1 Add `e2e_vm_approval_successor` in the VM lane, each row a deal of its own through the
  shipped buyer, holding the lane's loops:
  - the first approval answered `approval_timeout` with its operation void: one successor approved,
    one charge, and the run log holding both requests, each marked with its attempt, their bodies
    and so their signature the same;
  - the first approval timed out and taking effect late, before the successor and after it is sent:
    adopted, with one charge;
  - both timed out: the run held with its transaction ID and approval deadline, and a later `settle
    --from` sending no third key;
  - an answer lost, a pending answer, a reused-key conflict and an expired mandate: no successor, the
    double's record showing the original key alone.

  (D20.)
- [ ] 15c.2 Register the marker in `e2e-tests/pyproject.toml` with its description, select it in the VM
  lane, and describe it in `e2e-tests/README.md`.
- [ ] 15c.3 Verify:
  - the scenario passes in the VM lane, run locally through its target, not concurrently with
    another integrated acceptance gate (system), and the `e2e-tests` unit suite passes;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: `e2e_vm_approval_successor`, with `e2e_vm_fee_quote`, `e2e_credits_fee_quote`,
  `e2e_vm_explicit_fee`, `e2e_vm_provider_without_quotes`, `e2e_fee_quote_compatibility` and every
  paid scenario passing on the same commit.

## 15d. Write the paired scenario that holds a quote across a scheduled rate change

Delivers the live verification scenario of D22, in no lane, over the stages and the two assertions
section 15 shares with it. It answers to D22, and to the delta requirement "A held fee quote is
verified live across a scheduled rate change". Touches `e2e-tests`:
- `tests/e2e/roles/scenarios/vms/live/test_fee_quote.py`,
  `tests/e2e/roles/scenarios/vms/live/conftest.py` and
  `tests/e2e/roles/helpers/live_verification.py`;
- a new `tests/unit/test_fee_quote_live_wiring.py`;
- `pyproject.toml`, `Makefile`'s note of the scenarios no lane selects, and `README.md`, "Live
  verification".

- [ ] 15d.1 Add `e2e_vm_live_fee_quote`, on wall time with mock provisioning, extending
  `e2e_vm_fee_quote` in the live verification form. Before it buys anything it checks what it can
  read, and each unmet requirement is a blocked skip naming it: an external payments target, neither
  a lane's own double nor one in live mode; its provenance; the instant of the rate change and its
  two synthetic rates in the run's settings; and an approval term reaching past that instant. It
  then:
  - negotiates a checkout quoted at the first rate, and holds it unapproved;
  - sends its three bad approvals, before the change and before any valid approval, to the
    topology's own test-mode service from its own test accounts alone, through section 15's stage;
  - waits, bounded, for the scheduled instant alone, and approves after it, before the quote's
    deadline;
  - re-sends the same request under its key;
  - makes a new checkout on the same storefront, configuration and listing.

  It holds each checkout to section 15's first assertion and to the vendored contract, and the bad
  approvals to its second. (D22;
  [`system-tests.md`, "Locally verifiable and external-topology scenarios"](../../../docs/guidance/engineering/system-tests.md#locally-verifiable-and-external-topology-scenarios).)
- [ ] 15d.2 Report five observations through the qualification helper, each made, failed or unproven:
  - the held quote approved after the change at the quoted fee, with one approval in effect;
  - the same request returning that approval;
  - the new checkout quoted at the second rate;
  - every signed quote, receipt and snapshot verifying, `livemode` false, against the vendored pin;
  - the held quote's approval refused with no signature, an altered one and another key's, each
    leaving the payer no transaction, and its valid approval then succeeding once.

  A bad approval that is admitted, or that leaves a transaction, fails its observation and ends the
  run before the valid approval. A service still quoting the first rate at the bound after the
  instant fails or leaves unproven each observation needing the change, and never makes it. The
  evidence is labelled live and names the SCM revision and the contract pin.
- [ ] 15d.3 State its topology requirements beside its description in `e2e-tests/README.md`, "Live
  verification", naming no infrastructure: both services isolated from every other deployment, the
  payments service in test mode serving the vendored contract, no live funds, mock provisioning, the
  provider's rate change scheduled at the instant the settings name, legacy admission in the state the
  settings name, the test accounts and their balances, with the buyer's marketplace key, the settings
  read, and the cleanup and reset owed between runs. Register the marker in
  `e2e-tests/pyproject.toml`; no lane selects it.
- [ ] 15d.4 Verify:
  - `tests/unit/test_fee_quote_live_wiring.py` passes (unit): the module runs section 15's shared
    stages in order, calls no control of a double and no stage after the producer's output, no lane's
    marker expression selects it, and each unmet requirement is a blocked skip that buys nothing;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: `e2e_vm_live_fee_quote`, in no lane, which the pipeline neither runs nor stands in for.
  Section 15e takes its evidence.

## 15e. Record the paired run's observations

Delivers the evidence D22 requires before closeout: every observation made by a run of both real
services in test mode, a quote held across the scheduled change among them. A deployment prepares the
topology, runs the scenario and keeps the raw evidence; this section runs nothing against a hosted
service. Adds `paired-run.md` under `docs/attachments/`, in a directory named for this change.

- [ ] 15e.1 Decision gate. Take the sanitized summary the deployment supplies of
  `e2e_vm_live_fee_quote`'s run, and hold it to D22. It passes only when each of 15d.2's five
  observations is made, on the SCM revision whose builds this change closes out and on the contract
  pin `schema/SOURCE.md` records, with the provider's confirmation from its own ledger of one
  approval per deal, the identical retry and the scheduled boundary. While no summary is supplied,
  or an observation is failed or unproven, this task stays unchecked and closeout does not start. A
  rerun clears it, not an explanation. (D22.)
- [ ] 15e.2 Record the summary in `paired-run.md`: the SCM revision, the contract pin and each
  observation, with the synthetic rates, and no host, account, project or private build. Note in it
  that it opens neither seller notice nor a rate's activation, and that a development acceptance or a
  release on another revision or pin repeats the run. (D22.)
- [ ] 15e.3 Verify:
  - the recorded revision and pin are the branch's: nothing a build contains has changed since the
    observed revision, or else the run is repeated;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: `e2e_vm_live_fee_quote`, run by a deployment. No pipeline result is evidence for this
  section.

## 16. Closeout

The closeout task works through the parts of the workflow guidance's section "Closeout", in its
order, with this repository's own parts where
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts)
places them, archival last. It starts only once section 15e's gate is met. It changes only inert
paths, the change's records and the archive's own writes; a part that would change any other path
returns the change to implementation.

- [ ] 16.1 Comment hygiene: run `change-workflow check change-names`, `change-workflow check
  task-references` and `make check-comment-hygiene` over the change's diff. Confirm that the
  comments and docstrings it added, in `kit/negotiation-runtime`, `kit/arkhai-payments`,
  `kit/settlement-runtime`, `kit/storefront`, `core/buyer`, the three storefronts and buyers,
  `tools/payments-lane-double`, `tools/lane-double-controls` and `e2e-tests`, describe the code as it
  is and name no change, task, section or review.
- [ ] 16.2 Import placement: confirm every import the change added sits at its module's top,
  unless the module records why not.
- [ ] 16.3 Documentation compliance: check each decision's destination against the placement
  tables, and confirm that the promoted text describes the current state, names no change, nothing
  private and no provider's own step, and holds only generic synthetic rates.
- [ ] 16.4 Narrative compression: shorten the completed tasks' notes to behaviour, evidence and
  destinations, moving implementation detail into `design.md` first.
- [ ] 16.5 Roadmap currency: confirm whether `docs/development/ROADMAP.md`, "Goal 6 — Make the
  settlement mechanism a composed choice" or any other goal, states a configured service fee or a
  gap this change closes. Update its current state if one does. Otherwise record that the roadmap
  is unchanged in the design-promotion record.
- [ ] 16.6 Campaign index currency: update the change's row in `openspec/changes/README.md` to
  `in closeout`, naming what it promoted and where, and drop the gates sections 8 and 15e met from its
  notes. Remove the unowned provenance row section 8 settled. The two gates that outlive the change
  go to the release handbook (16.9), not to the index. Run `make check-change-index`.
- [ ] 16.7 Packaging: run `make check-packaging` and resolve every failure it reports. Run `make
  check-architecture-change CHANGE=consume-payments-fee-quotes-in-scm`. The change touches no
  `.agents/`, `.claude/` or `.codex/` path.
- [ ] 16.8 End-to-end pipeline: from the latest passing validation's record, record the pipeline run
  it gathered and its result, and the scenarios exercising the change: `e2e_vm_fee_quote`,
  `e2e_credits_fee_quote`, `e2e_vm_signed_approval`, `e2e_vm_explicit_fee`,
  `e2e_vm_provider_without_quotes`, `e2e_fee_quote_compatibility`, `e2e_vm_approval_successor` and
  the paid scenarios named in section 15. Dispatch no run. Beside it, name the paired run's recorded
  summary, and confirm that the code being closed out and its contract pin are the ones it observed;
  where a merge since then changed a build, the run is repeated before closeout goes on (D22).
- [ ] 16.9 Promotion: write `proposal.md`'s "Knowledge to promote" into its destinations, then
  fill in `design.md`'s design-promotion record and run `make check-spec-index
  CHANGE=consume-payments-fee-quotes-in-scm`. None of these capabilities has an `index.md`, and no
  capability or companion is new, so `openspec/specs/README.md` is unchanged. The destinations:
  - D1, D4, D5 (the storefront), D18 and D20: `openspec/specs/settlement-servicing/architecture.md`,
    "Charge-first payment settlement". It gains the preparation step at acceptance and the
    preview's exception, the refusal classes, the paced repeat and the clock difference it covers,
    the quote table and its retention, the prepared approval request with its attempt, its one
    sending path and its authority, why it has one successor and never a third key, and settling with
    a provider without quotes;
  - D1: `openspec/specs/market-composition/architecture.md`, "Negotiation runtime composition", for
    the awaited preparation step and the runtime's neutral refusal with its one mapping;
  - D1 and the Principles: `docs/development/ARCHITECTURE.md`. "Deciding which party is
    authoritative" gets the fee as the provider's decision, an explicit fee as a checked statement
    and never a fallback, only new paid bookings pausing, and one verified quote per checkout.
    "Discovery and negotiation" gets the quote at acceptance;
  - D2 and D8: `kit/arkhai-payments/README.md`, "Seller option and mandate" (the quote and its
    terms hash) and "Installed contract and authority fixture" (the quote, limit and timeout schemas,
    vectors and the fixture's routes). `schema/SOURCE.md` was written in section 8;
  - D4, D5 (the buyer) and D20: `openspec/specs/buyer-orchestration/architecture.md`, "Persisted
    runs", for the authority, prepared-approval and successor events, how the two requests are told
    apart, the resume to its authority, and the transaction read that adopts, approves or holds.
    "API-credit payment recovery" is reconciled with it;
  - D10 and D16: `openspec/specs/buyer-orchestration/architecture.md`, "Compute terms before
    approval", for the seller's fee a buyer of a provider without quotes is shown;
  - D5, D6, D12, D13 and D21, configuration:
    `openspec/specs/settlement-configuration/configuration.md`, "Settlement consumer configuration
    and cutover". It gains `fee_quote_retention_seconds` and its sweep interval, `fee_override_bps`,
    `fee_quotes`, `approval_validity_max_seconds`, `fee_bps` ignored and reported, `check-payments`'
    two reads, and an unconfirmed approval resumed before a retiring receipt identity is removed;
  - D12 and D19: `openspec/specs/settlement-configuration/architecture.md`, "Precedence and secret
    boundaries", for the fee's precedence with no default tier, and why the fee is no clause input;
  - D21: `openspec/specs/storefront-publication/architecture.md`, "Reconciliation" and "One
    per-clause step for both compute domains", for the option refused alone and why a failed read
    holds and never closes; and `openspec/specs/storefront-publication/configuration.md`, "Storefront
    listing shapes and pool overrides", whose "A candidate with no settlement option yields no
    listing" gains the refused option, and "A storefront starts with its dependencies unreachable",
    whose seed also waits on the limit;
  - D5, migrations: `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup", for the
    payments segment in the three storefronts' chains;
  - D8 and D20, testing: `docs/development/TESTING.md`, "4. System Integration Tests (End-to-End)"
    and "Private Service Dependencies". They gain the payments double's quote and limit routes, its
    controls, the seven lane scenarios, and the released parties a lane installs;
  - D22: `docs/development/TESTING.md`, "Live verification", for the paired scenario;
    `e2e-tests/README.md` was written in section 15d;
  - D22, the gates: `docs/release-handbook.md`, a new section "Outstanding acceptance gates", before
    "Compatibility to retire" and read when a release candidate is loaded. It holds one table with two
    rows, integrated acceptance in a development environment and the first release with fee quotes.
    Each names the observations it needs and that they are made on the builds and the contract pin it
    accepts, and is removed only once met, its sanitized evidence kept. The prose states no one-time
    condition;
  - D6, the release handbook: `docs/release-handbook.md`, "Compatibility to retire". Its row: the
    `fee_bps` accepting and reporting path; first released in the release that carries it;
    retiring in the second release after that one; what retiring removes; and that a deployment
    still stating it is then refused naming its removal, that the fee comes from the provider's
    quote, and `fee_override_bps` for a role that must state one;
  - D23, D6, D12, D16, D20 and the Migration Plan: `docs/operator-handbook.md`, "Upgrading a
    deployment", the one checklist of 16.10;
  - D5, D6, D13, D15, D20 and D21, the operator handbook: "Payments access" gets `check-payments`
    failing on the quote read or the limit read, the advisory schedule, a provider without quotes and
    its limit, what a failed limit read does to listings, a run held after two timeouts, and, as a
    subsection, the `fee-quote-retention` loop with its routes and two settings;
  - D4, the operator handbook: "Draining payment deals before a receipt key change" gets resuming an
    unconfirmed approval before the retiring identity is removed;
  - D6, D21 and D23: `docs/seller-quickstart.md`, "2. Configure", which section 13 already changed, is
    confirmed to state no fee, and states the approval term's limit and links the checklist.
    `docs/buyer-quickstart.md`, "2. Configure" and "5. Resume an interrupted buy", link it too;
  - D24, D25 and D27: `openspec/specs/settlement-servicing/architecture.md`, "Charge-first payment
    settlement". It gains what the buyer's signature proves and does not, the account-held key's
    limit among it, what the payer's credential authorizes, why the payer submits its own approval,
    and one approval for each payer, payee and deal;
  - D24: `openspec/specs/marketplace-identity/architecture.md`, "Protocol ownership" (the
    statement's protocol, apart from marketplace messages), and `docs/buyer-quickstart.md`, "Common
    pitfalls" (a buyer that loses its marketplace key before approving cannot pay that checkout);
  - D24 and D26: `kit/arkhai-payments/README.md`, "Seller option and mandate" (the buyer's key in
    the quote, the signature in the approval, and what the provider learns);
  - D14 and D24 to D27, the design's own principle: `docs/development/ARCHITECTURE.md`, "Deciding
    which party is authoritative" (an approval naming a quote binds only with its buyer's signature,
    a quote-less one rests on the payer's credential, and a quote binds nobody);
  - D1 to D6, D9, D10, D12 to D18, D20 to D22 and D24 to D27 in the specifications, which the
    archive merges;
  - D7 and D11: no permanent destination.
- [ ] 16.10 Promotion, the upgrade checklist (D23): write it for sellers and buyers together, as a
  subsection of `docs/operator-handbook.md`, "Upgrading a deployment", that "Upgrading from marketplace
  0.5.0" links. Each step is a named outcome someone can observe, with its exact local commands and
  its reversal, in this order:

  | Outcome | Who | Commands | Observed when | Reversal |
  |---|---|---|---|---|
  | Accepted runs are settled | buyer | `market settle --from <run>`, `market credits settle --from <run>` | each run the buyer means to pay ends settled | none needed |
  | The storefront is ready to upgrade | seller | back up its database; the new image's `market-storefront-migrate`, `bare-metal-storefront-migrate` or `apicredits-storefront-migrate` with `--check` | the preview lists only pending migrations, and the configuration states no `fee_bps` | keep the running release |
  | The storefront is upgraded and its payments check passes | seller | deploy; `<storefront CLI> check-payments --account <payee account>`, or `helm test`; for a compute storefront, `publish --dry-run` | the check exits 0 with the quote read and the limit read passed, or not applicable, and no option is reported refused for its approval term | restore the backup and that release's configuration |
  | Buyers are upgraded | buyer | install the release's `market`; `market plugins` | the buyer runs that release, and its configuration states no `fee_bps` | settle every unconfirmed approval, a successor's included, then install the earlier `market` |
  | The `fee_bps` path is retired | both | the later release's own upgrade | a profile stating it is refused | none |

  Beside it: what differs for a provider without quotes, seller and buyer, agreed between them
  outside the marketplace; what the storefront needs of a quoting provider, as a condition its check
  shows; the matrix's limits across a rate step; that either party may upgrade first, an older
  buyer's approval then being unsigned and admitted only while the provider's legacy admission is
  on; that `fee_quotes = false` against a quoting provider is a misconfiguration, never a way to
  pay; and a held run's recovery. Run each command's `--help` against the change's build and confirm
  its spelling. The checklist states no rate, no provider step and no cross-service order, cites
  nothing private, and says that seller notice, a rate's activation and a release are approvals of
  their own that no step gives.
- [ ] 16.11 Guidance placement: confirm the change wrote no guidance, or place what it wrote, and
  run `make check-guidance`.
- [ ] 16.12 Documentation citations: run `make check-doc-citations
  CHANGE=consume-payments-fee-quotes-in-scm` and `change-workflow openspec validate
  consume-payments-fee-quotes-in-scm --strict`, and resolve every citation they report.
- [ ] 16.13 Archival: run `change-workflow openspec archive consume-payments-fee-quotes-in-scm -y`.
  It merges the deltas into `openspec/specs/settlement-servicing/spec.md`,
  `openspec/specs/settlement-configuration/spec.md`, `openspec/specs/deployment-state/spec.md`,
  `openspec/specs/buyer-orchestration/spec.md`, `openspec/specs/storefront-publication/spec.md`,
  `openspec/specs/market-composition/spec.md`, `openspec/specs/marketplace-identity/spec.md` and
  `openspec/specs/test-compatibility/spec.md`. Correct any link it reports. Then read the merged
  requirements against the shipped code and fix any text behind it.
