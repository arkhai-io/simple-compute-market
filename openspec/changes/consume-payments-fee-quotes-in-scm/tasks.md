# Tasks

Sections 1 to 7 change no fee behaviour of a running storefront or buyer: every mandate is still
derived and checked with the configured `fee_bps` (`design.md`, D11). They are built, and their
notes stand as written. What the reviewed design changed in them since is work of later sections:
section 9 reworks section 3's preparation, and sections 9b and 11a rework section 7's resume.

Sections 8 to 15b are held. None starts until the signed fee-quote contract and its vectors are
published and reviewed, their source has an approved public provenance, and its exact schema pin is
verified (`design.md`, D8 and D11), which section 8 checks first. Notice to sellers and the
activation of any rate are separate gates outside this change: no task here gives notice, steps a
live rate, changes a hosted configuration or touches a live deal, and the lanes' rates are synthetic.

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

## 3. Prepare a verified quote for an acceptance behind a provisional port

Correction note: this section answers every failure `payments_fee_quote_unavailable` and compares no
explicit fee. The design now classes the refusals and checks an expected fee (`design.md`, D1, D17
and D18). Section 9 carries that rework, and settles this section's handoff on a credential or
protocol fault. What is recorded below is what was built.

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
stands as built. What is recorded below is what was built.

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
and vectors and the regenerated wire models. It answers to D8 and to `design.md`, "Open Questions".
Touches `kit/arkhai-payments`:
- `schema/SOURCE.md`, `schema/payments.schema.json` and `test-vectors/payments.json`;
- `src/market_arkhai_payments/contract_data/`, `src/market_arkhai_payments/models.py` and
  `kit/arkhai-payments/scripts/generate_models.py`;
- `tests/test_wire_contract.py` and `pyproject.toml`.

- [ ] 8.1 Decision gate, before any other task of sections 8 to 15b. Record in this task's note the
  evidence for each, and stop, changing nothing, while any is missing:
  - the signed fee-quote contract and its vectors are published and reviewed (D11);
  - their source has an approved public provenance, and an exact schema pin that verifies against
    the published bytes (D8). The open provenance row in `openspec/changes/README.md` is settled
    with it;
  - open pull request #387's edits to `kit/arkhai-payments` and the lock files are rebased on or
    settled with (this file's preamble).
- [ ] 8.2 Decision gate: read the published contract against `design.md`'s Context, D1 to D4, D13,
  D15, D17 and D18. Its route, field, header and refusal names may differ from the provisional ones,
  and each is used as published. A change to any of these returns the change to design instead of
  being implemented (`design.md`, "Open Questions"):
  - the approval semantics, and what a repeated approval and the payer's transaction read answer;
  - the quote's bindings, and the recovery of a stored quote before any expectation is compared;
  - the exact not-found answer, the expected fee, its conflict, and the schedule read.

  Record what was compared, and the result, in this task's note.
- [ ] 8.3 Vendor the published schema and vectors under the new pin in `schema/SOURCE.md`, in the
  approved public form, copy them into `contract_data/`, and regenerate `models.py`.
  `check-generated` and `check-vectors` cover the quote schemas and vectors. (D8.)
- [ ] 8.4 Verify:
  - `make -C kit/arkhai-payments test` passes, `check-vectors` and `check-generated` included, with
    `tests/test_wire_contract.py` covering the quote schemas (unit);
  - the digests `schema/SOURCE.md` records match the vendored files;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none. The vendored models change no running behaviour until section 10, and nothing
  is owed for this section alone.

## 8a. Quote, read and verify through the kit's client, and serve quotes from its fixtures

Delivers the client's quote creation, with its expected fee and conflict, and quote read; the
published verifier in place of the provisional one; and fixtures that serve quotes, or none. It
answers to D8, D2 and D17 (the request), and to D1 and D3 through the one verifier. Touches
`kit/arkhai-payments`:
- `src/market_arkhai_payments/client.py`, `src/market_arkhai_payments/fee_quotes.py` and
  `src/market_arkhai_payments/errors.py`;
- `src/market_arkhai_payments/fixtures/authority.py`,
  `src/market_arkhai_payments/fixtures/payments_client.py` and
  `src/market_arkhai_payments/fixtures/fee_quotes.py`;
- `tests/test_client.py`, `tests/test_fee_quotes.py` and `tests/test_wire_contract.py`.

- [ ] 8a.1 In `client.py`, add the HTTP implementation of section 3's quote port:
  - quote creation as payee, carrying the expected fee when one is given and omitting it otherwise;
  - the conflict refusal as its own typed error, holding the applicable rate for the seller's log;
  - the quote read by terms hash as payer, answering `active`, `expired`, or the exact
    `quote_not_found`. A missing route or a general `404` is never read as `quote_not_found`;
  - quote naming in `prepare_approval`, so the prepared body names the quote it adopts.

  (D2, D3, D8, D17.)
- [ ] 8a.2 Replace the provisional signature check in `fee_quotes.py` with the published verifier's
  scheme and protocol tag, verified against the receipt trust pins at the quote's `issuedAt`,
  keeping the interface and the typed result. `fixtures/fee_quotes.py` signs as the published
  fixture does. `tests/test_fee_quotes.py` runs every published vector. (D8.)
- [ ] 8a.3 Have `fixtures/authority.py` and `FakePaymentsClient` serve:
  - quote creation with its expected fee, conflict and stored-quote repeat;
  - the quote read, its exact not-found included;
  - quoted and quote-less approval, keyed, with a settable rate and legacy admission;
  - a repeated approval answered from its original operation, and the payer's transaction read with
    a definite not-found;
  - a mode serving no quote route, for a provider without quotes.

  So the storefronts' and buyers' local suites can settle in every mode. (D8, D13.)
- [ ] 8a.4 Verify:
  - `make -C kit/arkhai-payments test` passes, with `tests/test_client.py`'s quote cases over an
    HTTP mock transport: the expected fee sent and omitted, the conflict, a lost response repeated
    byte for byte, each read status, and a missing route told apart from `quote_not_found` (unit and
    library integration);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none exercises the client's quote routes until section 10 composes them. Sections 15
  to 15b add the scenarios.

## 9. State an explicit fee or a service without quotes, and class the seller's refusals

Replanned against the reviewed design. Delivers the kit's two new settings and the rework of section
3's preparation that design review 60 decided: the refusal classes, the expected fee and its
conflict, the comparison of a recovered quote, and the preparation for a provider without quotes. It
answers to D1 (the refusal table), D12, D13, D17, D18 and D19, and to the delta requirements:
- "Acceptance refusals say whether a retry can help", at kit level;
- "A storefront's explicit fee is an expectation the quote must meet";
- "A payments service without quotes settles at the explicit fee", the storefront's half;
- "A role may state an explicit fee and a service without quotes", its validation and defaults;
- "Seller integration faults are blocked, not retried".

The derivation from `fee_bps` stays until section 12, so the storefronts' suites pass while section
10 is unwritten. Touches `kit/arkhai-payments`:
- `src/market_arkhai_payments/settlement_config.py`, `src/market_arkhai_payments/seller.py`,
  `src/market_arkhai_payments/agreement.py`, `src/market_arkhai_payments/errors.py` and
  `src/market_arkhai_payments/fee_quotes.py`;
- `tests/test_settlement_config.py`, `tests/test_seller.py`, `tests/test_agreement.py`,
  `tests/test_fee_quote_preparation.py` and `tests/integration/test_fee_quote_preparation.py`.

- [ ] 9.1 In `settlement_config.py`, add `fee_override_bps`, an optional integer from 0 to 10000,
  unset by default, and `fee_quotes`, a boolean, `true` by default. A value outside the range is
  refused naming the setting. Neither is a clause input, a pool hint, a pool override or a published
  option term. No code infers `fee_quotes` from an error, a missing route, a missing quote or a
  stated fee. (D12, D13, D19.)
- [ ] 9.2 In `seller.py` and `errors.py`, class every refusal of the preparation as D1's table does,
  each carrying its code, whether it is retryable, and a cause for the log alone:
  - `payments_fee_quote_unavailable`, retryable: unreachable, a timeout, a `503`, a missing quote
    route, or any refusal not classed below;
  - `payments_seller_fault`, not retryable: a refused credential, an unauthorized or unknown
    account, a protocol violation (an empty, malformed, unknown-status or wrong-kind answer, or a
    quote that does not verify), or a missing explicit fee;
  - `payments_fee_override_conflict`, not retryable.

  This settles section 3's handoff on a credential or protocol fault. The bounded repeat covers
  temporary causes only. (D1.)
- [ ] 9.3 In `seller.py` and `fee_quotes.py`, have the preparation of a quoting provider:
  - send `fee_override_bps` as the expected fee when it is stated, and omit it otherwise;
  - repeat the identical request after an unknown outcome, its original expected fee included,
    whatever the configuration says by then;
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
  - `tests/test_settlement_config.py`: both defaults, the range, and a stated fee leaving the mode
    unchanged;
  - `tests/test_fee_quote_preparation.py`: one case per row and cause of D1's table, with its code
    and retryability; the fee expected, matched and in conflict; the repeat unchanged after the
    setting changes; an earlier quote recovered after a rate change; a recovered quote that differs;
    a provider without quotes, with and without a fee; a quoting provider that fails while a fee is
    stated, deriving nothing;
  - `tests/integration/test_fee_quote_preparation.py`: no row written on any refusal, nor for a
    provider without quotes.

  (Every scenario of "A storefront's explicit fee is an expectation the quote must meet"; the
  storefront scenarios of "A payments service without quotes settles at the explicit fee"; "Neither
  setting is stated", "A stated fee does not change the mode" and "A fee outside its range is
  stated".)
- [ ] 9.6 Verify:
  - `make -C kit/arkhai-payments test` passes (unit and library integration);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none until section 10 composes the preparation. Sections 15 and 15a add the scenarios.

## 9a. Adopt the verified quote, or the explicit fee, in the kit's buyer approval

Replanned against the reviewed design, from what section 9 held before. Delivers the payments kit's
buyer side for a new approval: with a quoting provider it reads, verifies and adopts the quote or
takes the legacy quote-less path; with a provider without quotes it derives the mandate at its own
explicit fee; and everything else approves nothing. The buyer no longer requires or reads `fee_bps`.
It answers to D2, D3, D5 (the event's content), D9, D14, D16 and D18, and to the delta requirements:
- "The buyer adopts only the verified quote it reads from the payments service";
- "A payments service without quotes settles at the explicit fee", the buyer's half;
- "Accepted deals keep the fee they were accepted at".

Touches `kit/arkhai-payments`: `src/market_arkhai_payments/buyer.py`,
`src/market_arkhai_payments/agreement.py`, `src/market_arkhai_payments/errors.py`,
`tests/test_buyer.py`, `tests/test_agreement.py` and `tests/integration/test_prepared_approval.py`.

- [ ] 9a.1 In `buyer.py`, have a new approval at a quoting provider compute the terms hash of the
  buyer's own derived mandate, read the quote as payer, and:
  - on `active`, verify it through `verify_fee_quote`, check that the buyer's account is the payer,
    and prepare the request naming the quote;
  - on the exact `quote_not_found` alone, prepare it quote-less, reporting a later
    `fee_quote_required` as the seller's storefront needing an upgrade;
  - refuse an expired quote before any new approval, as needing a new checkout;
  - refuse an altered or unrelated quote;
  - refuse any other answer, a missing route included, as a payments integration fault.

  The recording callback's event gains the signed quote, its status and terms hash, or the finding
  that no quote exists. (D2, D3, D5, D14.)
- [ ] 9a.2 Have a buyer stating `fee_override_bps` require the mandate's fee to equal it before
  approving, on the quoted and the quote-less path alike. The refusal names the buyer's own setting.
  A re-send of a recorded request compares nothing. (D4, D14, D16.)
- [ ] 9a.3 With `fee_quotes = false`, have the buyer read no quote, derive the mandate at
  `fee_override_bps`, refuse one that differs, and refuse before approving when it states no fee. The
  event records that the provider is configured as issuing none. `PaymentApproval`'s constructor no
  longer requires `fee_bps`. (D16, D18.)
- [ ] 9a.4 Confirm that `agreement.py`'s `require_bound_to` reads only the stored mandate's fee, and
  pin it with a case in `tests/test_agreement.py`: after acceptance the rate, `fee_override_bps` and
  `fee_quotes` each change, and the stored fee stays in force. (D9.)
- [ ] 9a.5 Extend `tests/test_buyer.py` and `tests/integration/test_prepared_approval.py` over the
  fixture authority:
  - a verified quote adopted; an earlier quote used just before its deadline across a rate change; a
    quote at its deadline; an altered and an unrelated quote;
  - the quote-less path and its upgrade report; each unusable answer approving nothing;
  - an explicit fee that matches and one that differs, quoted and quote-less;
  - a provider without quotes, with a matching, a differing and no fee; a default buyer meeting such
    a provider and approving nothing;
  - a stated `fee_bps` that no approval reads.
- [ ] 9a.6 Verify:
  - `make -C kit/arkhai-payments test` passes (unit and library integration);
  - `kit/deal-servicing`'s suite passes;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: shown deployed once sections 10 to 14a are in, by the scenarios sections 15 to 15b add
  and every paid scenario.

## 9b. Read the transaction before a resume approves anew, or hold the run

Delivers, in the payments kit and the core buyer, the rework of section 7's resume that design
reviews 60 and 72 decided, for a run with no recorded request: it reads the transaction as payer,
adopts one that verifies exactly, approves anew only at the authority the run recorded, and
otherwise holds. It answers to D4, and to the delta requirement "A payment approval keeps one
operation identity" in its scenarios of a released and an unsent run. Section 11a wires it into the
buyers. Touches:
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

Delivers the negotiation runtime's one mechanism-neutral refusal, carrying a code and whether it is
retryable, and its one mapping on every acceptance route of the three storefronts, an
administrator's force-accept included. It answers to D1, and to the delta requirement "Acceptance
refusals say whether a retry can help". Touches:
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
  cause or credential. Each storefront's opening and continuation, and `kit/storefront`'s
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

## 10. Quote at acceptance in each payments storefront

Replanned against the reviewed design. Delivers the three storefronts' composition of the
preparation step: each obtains, verifies and records the quote at acceptance and derives the mandate
with its fee, or settles at its explicit fee with a provider without quotes, or refuses the
acceptance by class. It answers to D1, D5, D7, D17 and D18, and to the delta requirements:
- "The storefront obtains the fee quote at acceptance and fails closed";
- "Acceptance refusals say whether a retry can help";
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
  `arkhai.payments.v1`, running section 9's preparation over section 8a's client and section 2's
  store. Its `accepted_data` or `agreement_artifacts` builds `settlement_data` from the prepared
  mandate, whose shape is unchanged. The hook raises section 9c's refusal from the kit's code and
  retryability. The storefront's log and stage events name the cause, a seller fault as an error and
  a conflict with both rates. Contact-only listings, other mechanisms and the servicing of accepted
  deals do not run the step. (D1, D5, D7, D17, D18.)
- [ ] 10.2 Add, per storefront, application-integration cases through the typed client and the kit's
  fixture authority, for a quoting provider:
  - a quote governs a new paid checkout, its row recorded with an unchanged `settlement_data`;
  - Payments unreachable, answering `503`, or serving no quote route: `503
    payments_fee_quote_unavailable`;
  - a refused credential, and an empty, malformed, wrong-kind or unverified answer: `409
    payments_seller_fault`, logged as an error with no cause in the body;
  - each refusal recording no acceptance and leaving the thread open, while an accepted deal and a
    contact-only listing continue;
  - a rate change reaching the same storefront, configuration and listing: the new checkout carries
    the new rate, and an earlier one keeps its quote;
  - an acceptance failing after its row was written recording no acceptance, and one retried within
    the same second;
  - an administrator's force-accept quoting too, and an opening preview contacting no quote route
    and building no payments artifact.

  Place them in the files named in 1.5, or beside them. (Every scenario of "The storefront obtains
  the fee quote at acceptance and fails closed", "Acceptance refusals say whether a retry can help"
  but the released buyer's, and "The storefront retains the signed fee quote"; D1's preview.)
- [ ] 10.3 Beside them, add the cases of the two settings:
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

## 10a. Prove the quote read in the payments check, and show the schedule as advice

Delivers `check-payments`' quote-read step, which fails the check of a storefront that could take no
paid booking, and its advisory fee schedule, which never changes the result. It answers to D6
(`check-payments`), D15 and D18, and to the delta requirements:
- "A storefront checks its payments access from its own container";
- "The payments check reports the fee schedule as advice".

Touches:
- `kit/arkhai-payments`: `src/market_arkhai_payments/access_check.py`,
  `src/market_arkhai_payments/client.py`, `tests/test_access_check.py` and
  `tests/test_access_check_tls.py`;
- the storefronts' commands: `domains/vms/storefront/src/market_storefront/cli.py`,
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/cli.py` and
  `domains/apicredits/storefront/src/apicredits_storefront/cli.py`, with the tests named below;
- the charts' Helm tests, unchanged but for what 10a.3 finds:
  `helm/charts/storefront/templates/tests/payments-check-test.yaml` and
  `helm/charts/bare-metal-storefront/templates/tests/payments-check-test.yaml`.

- [ ] 10a.1 In `access_check.py`, after the balance read, read the quote for a terms hash no mandate
  has, under the same credential. Only the exact `404 quote_not_found` passes. A missing route, a
  general `404`, any other answer or an unreadable one fails the check, naming the quote read as its
  step. With `fee_quotes = false` no request is made and the step is reported as not applicable,
  leaving the result unchanged. (D6, D18.)
- [ ] 10a.2 Read the provider's fee schedule as advice: its applicable rate, a pending change, and a
  conflict of either with `fee_override_bps`. A missing permission, a missing route or any error
  reports it as unknown. Neither the schedule nor its absence changes the result, and nothing but the
  check reads it. (D15.)
- [ ] 10a.3 Test every answer in `tests/test_access_check.py`, and the outcome's JSON line and exit
  code in each storefront's command test:
  - `domains/vms/storefront/tests/unit/cli/test_check_payments.py`;
  - `domains/bare_metal/storefront/tests/test_check_payments_cli.py`;
  - `domains/apicredits/storefront/tests/unit/test_cli_check_payments.py`.

  Confirm that the charts' Helm tests, which run the command, need no change to fail on the new step.
  (Scenarios "The service serves the quote read", "The service does not serve quotes", "The
  storefront's service issues no quotes", "The credential cannot read the schedule" and "A pending
  change conflicts with the explicit fee".)
- [ ] 10a.4 Verify:
  - `make -C kit/arkhai-payments test` and the three command tests pass (unit and library
    integration);
  - `make -C helm test-render` passes;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: no scenario runs the command. Each lane's target runs it from the storefront's own
  container before any scenario (`e2e-tests/Makefile`), so every lane fails on the quote read until
  section 14's double serves it, and its passing there is this section's deployed evidence.

## 11. Adopt the verified quote in each payment buyer

Replanned against the reviewed design. Delivers the VM, bare-metal and API-credit buyers' adoption of
section 9a's approval: each records what it found in the prepared-approval event, approves by it, and
reports each refusal as D3 and D16 state it. The confirmation is unchanged. It answers to D3, D5 (the
buyer), D7, D10, D14, D16 and D18, and to the delta requirements:
- "The buyer adopts only the verified quote it reads from the payments service";
- "A payments service without quotes settles at the explicit fee", the buyer's half;
- "Payment buyers record the verified fee quote and resume under one operation", its scenarios of a
  quote and of a service that issues none.

Touches the files section 7 named, and their tests.

- [ ] 11.1 Have each buyer read `fee_override_bps` and `fee_quotes` from its own section, and report a
  refusal from section 9a's approval:
  - an expired quote, as needing a new checkout;
  - a refusal requiring a quote, as the seller's storefront needing an upgrade;
  - a fee that differs from the buyer's own, naming its setting;
  - any other unusable answer, as a payments integration fault.

  Each buyer's confirmation shows what it shows today: the agreed terms for VM, the validated mandate
  for API credits, and the disclosures for bare metal. (D3, D10, D16.)
- [ ] 11.2 Add application-integration cases through the typed client and the fixture authority, in
  the files named in 7.3:
  - a verified quote adopted and named in the approval, with the run log holding the signed quote,
    its status, its terms hash and the prepared request before the first send;
  - an earlier quote used just before its deadline across a rate change, and a quote at its deadline
    refused as needing a new checkout;
  - an altered or unrelated quote refused, and an unusable answer approving nothing;
  - an older storefront's checkout approved quote-less while legacy admission is on, and reported as
    needing an upgrade once it is off;
  - a buyer's explicit fee that matches, and one that differs, approving nothing;
  - a provider without quotes: both roles at one fee; differing fees; a buyer stating none; a default
    buyer; and a lost response repeated with one approval and one charge;
  - a resume after the quote expired re-sending the recorded request with no new quote.

  (Every scenario of "The buyer adopts only the verified quote …"; the buyer scenarios of "A payments
  service without quotes …"; "A run is resumed after the quote expired"; "A resume finds the quote
  expired"; "The run log holds the quote"; "The payments service issues no quotes".)
- [ ] 11.3 Verify:
  - the cases of 11.2 pass (application integration through the typed client);
  - each buyer's suite passes;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: every paid purchase adopts a quote once section 14's double serves quotes, among them
  `e2e_vm_payment_purchase`, `e2e_bare_metal_payment_deal` and `e2e_credits_payment_deal`, and
  sections 15 and 15a add the quote scenarios.

## 11a. Record the buyer's authority before an acceptance, and hold a run that cannot prove it

Delivers the rework of section 7's VM and API-credit resumes over section 9b: each buyer records its
configured payments authority before it logs an acceptance, and a resume with no recorded request
adopts, approves anew or holds. Bare metal resumes no approval, so it is unchanged. It answers to D4
and D7, and to the delta requirements:
- "A payment approval keeps one operation identity", its scenarios "A released run's approval is
  found", "A released run's approval is not found" and "An unsent run proves its authority";
- "Payment buyers record the verified fee quote and resume under one operation", its scenario "A run
  with no recorded request is resumed".

Touches:
- `domains/vms/buyer/src/arkhai_vms_buyer/buy_cli.py`,
  `domains/vms/buyer/src/arkhai_vms_buyer/settle_cli.py`,
  `domains/vms/buyer/src/arkhai_vms_buyer/arkhai_payments.py` and
  `domains/vms/buyer/src/arkhai_vms_buyer/settlement_stages.py`;
- `domains/apicredits/buyer/src/arkhai_apicredits_buyer/buy_cli.py`,
  `domains/apicredits/buyer/src/arkhai_apicredits_buyer/settle_cli.py` and
  `domains/apicredits/buyer/src/arkhai_apicredits_buyer/payments.py`;
- `domains/vms/buyer/tests/test_recorded_approval.py`,
  `domains/vms/buyer/tests/test_buy_resume_cli.py`, and each storefront's
  `test_payment_approval_recovery.py`.

- [ ] 11a.1 In a fresh buy that may settle in `arkhai.payments.v1`, append section 9b's authority
  event under the run's lock before the acceptance is logged. A buy that settles another way records
  none. (D4.)
- [ ] 11a.2 On a resume, `settle` or the settlement step of `buy --from`, under the run's lock:
  - a run with a recorded request re-sends it as section 7 does, unchanged;
  - otherwise section 9b's read decides: an adopted transaction goes on to commit with no approval
    sent; a definite absence at the recorded authority goes through section 9a's new approval;
    anything else holds the run.

  A held run's log is kept as written, and the command exits with section 9b's report. No option
  overrides a hold. (D4.)
- [ ] 11a.3 Add application-integration cases for each buyer through the typed client and the fixture
  authority, in the two `test_payment_approval_recovery.py` suites, a released run being one written
  with neither record:
  - a released run whose approval exists, adopted, committed and charged once;
  - a released run with none, held with its run, transaction ID and approval deadline, nothing sent
    and its log unchanged;
  - an ambiguous answer, an unverified snapshot and a changed service, each held;
  - a run that recorded its authority but no request, approved once after a definite not-found;
  - the authority event preceding the acceptance's in a fresh buy's log.

  Section 7's tests that approve anew on a run with no record change with the decision they pinned.
  Name each in this task's note.
- [ ] 11a.4 Verify:
  - the cases of 11a.3 pass in both storefronts' suites (application integration through the typed
    client), and both buyers' suites pass (unit);
  - the bare-metal buyer's suite passes unchanged;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: section 15 resumes a lost approval, and section 15b resumes runs a released buyer
  wrote.

## 12. Retire the configured fee in the kit

Replanned against the reviewed design. Delivers the payments kit's retirement of `fee_bps`, now that
sections 10 and 11 left no caller of it:
- a mandate derived from a verified quote, or from `fee_override_bps` with a provider without quotes,
  and never from `fee_bps`;
- a stated `fee_bps` accepted, ignored and reported by readiness and status;
- `fee_policy_missing` kept for a provider without quotes and no explicit fee, and for nothing else.

It answers to D6 (configuration and readiness), D12, D13 and D18, and to the delta requirements:
- "Payments configuration separates accounts and credentials" (its `fee_bps` sentences);
- "A role may state an explicit fee and a service without quotes", its readiness;
- "The mandate binds the deal and its parties".

Touches `kit/arkhai-payments`: `src/market_arkhai_payments/agreement.py`,
`src/market_arkhai_payments/seller.py`, `src/market_arkhai_payments/settlement_config.py`,
`tests/test_settlement_config.py`, `tests/test_agreement.py`, the kit's other tests that derive with
a configured fee, and the three storefronts' readiness tests.

- [ ] 12.1 Remove every reading of `fee_bps` from `agreement.py` and `seller.py`, keeping the
  derivation itself for D18's path, where it reads `fee_override_bps`. Kit tests deriving with
  `fee_bps` derive from a quote, or state the path without quotes. (D1, D9, D18.)
- [ ] 12.2 In `settlement_config.py`:
  - accept a stated `fee_bps` as ignored, with readiness and status reporting it as ignored. This is
    a compatibility path whose retirement row closeout adds to the release handbook (D6);
  - narrow the blocker `arkhai_payments.fee_policy_missing` to `fee_quotes = false` with no
    `fee_override_bps`, naming `fee_override_bps` even where `fee_bps` is stated (D18);
  - have readiness and status report `fee_quotes = false` (D13).

  Readiness still contacts no service.
- [ ] 12.3 Extend `tests/test_settlement_config.py`:
  - a stated `fee_bps` accepted, ignored and reported, with no mandate derived or checked with it;
  - a seller publishing with no fee meeting no blocker;
  - a service without quotes and no explicit fee blocked, `fee_bps` stated or not, and reported.

  Have each storefront's readiness suite assert the same through its typed client, with an accepted
  deal still serviced under the blocker: in
  `domains/vms/storefront/tests/integration/test_publication_loop.py`, and the bare-metal and
  API-credit storefronts' readiness tests. (Scenarios "A profile still states the fee", "A seller
  publishes without a fee", "The fee comes from the quote" and "A service without quotes has no
  fee".)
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
and D12, and
the delta requirements "Marketplace deployment never owns payment-provider state" and
"Marketplace deployment config contains consumer data only". It also touches the e2e settings
and lane configurations, the kit's examples and their README section, and the seller quickstart.
The payments-lane double's own fee setting stays (D6). Touches:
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
  `grep -rn fee_bps` gives, outside `docs/attachments/`, which are records of their revision).

- [ ] 13.1 Remove `fee_bps` and every default supplying it from the profiles, examples, chart
  values, schema, e2e settings and quickstart above. Tests that state it only to satisfy the
  removed requirement drop it. Tests of the ignored-and-reported path keep stating it. Every rate
  left in a public test, example, document or log is a generic synthetic rate. None of these files
  gains `fee_override_bps` or `fee_quotes = false`. (D6, D8, D12.)
- [ ] 13.2 Have each storefront chart's render test, `helm/charts/bare-metal-storefront/tests/test_render.py`
  and `helm/tests/test_release_topology.py` among them, assert that no rendered value or profile
  states `fee_bps`, `fee_override_bps`, `fee_quotes = false` or another fee rate. Have one case per
  storefront chart state both new settings and render them unchanged, since a deployment using a
  provider without quotes needs them. Bump each chart whose packaged files changed
  ([`helm-charts.md`](../../../docs/guidance/repository/helm-charts.md);
  [`chart-render-tests.md`](../../../docs/guidance/repository/chart-render-tests.md)).
  (Scenario "No fee rate is rendered".)
- [ ] 13.3 Verify:
  - `make -C helm test-render` passes (system-level render checks);
  - `e2e-tests/tests/unit/test_domain_stack_configuration.py` passes (unit);
  - the kit's first-use examples run, `make -C kit/arkhai-payments first-use` and `first-use-rate`;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: every lane's storefronts and buyers start with no fee configured, so every paid
  scenario runs on the quote, as sections 14 to 15b make it.

## 14. Serve quotes from the payments-lane double

Replanned against the reviewed design. Delivers the lanes' Payments stand-in serving the published
quote routes, its schedule, and quoted or quote-less keyed approval. It answers to D8, D13, D15 and
D17, and to the provider's admission the Migration Plan's matrix states. Touches
`tools/payments-lane-double`:
- `src/payments_lane_double/app.py`, `src/payments_lane_double/admission.py` and
  `src/payments_lane_double/accounts.py`;
- `fixtures/accounts.toml`;
- `tests/unit/test_admission.py`, `tests/integration/test_double.py` and `pyproject.toml`.

- [ ] 14.1 Serve the published quote creation and quote read over the double's engine:
  - one quote per deal, the stored quote returned to an identical request before any expectation is
    compared;
  - a first request whose expected fee differs from the current rate refused
    `fee_override_conflict`, storing nothing;
  - the `expires == at + termSeconds` and `at <= now < expires` checks, and its rate as the fee;
  - the read by payer or payee, `active` or `expired`, and the exact `quote_not_found` otherwise;
  - signing as the published fixture does, in test mode only.

  The double keeps its own fee setting as its current rate. (D8, D17.)
- [ ] 14.2 Admit a quoted approval by its quote until the quote's deadline at the quoted fee, and a
  quote-less one at the current rate only while legacy admission is on, refusing as the contract
  names it (`fee_quote_required`, `fee_mismatch`). Answer a repeated approval of one transaction from
  its original operation, under its key, and the payer's transaction read with a definite not-found
  when there is none. (D8, D13; the Migration Plan's matrix.)
- [ ] 14.3 Serve the fee schedule read, with its applicable and pending rates, refusing a credential
  without its permission. (D15.)
- [ ] 14.4 Extend the double's suites with each case above, among them an approval at the quoted fee
  after the rate moved, a repeat after the quote expired, and an identical create after the rate
  moved. Bump the package's version.
- [ ] 14.5 Verify:
  - the double's unit and integration suites pass (library integration over HTTP);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: every paid scenario now quotes against the double, among them
  `e2e_vm_payment_purchase`, `e2e_bare_metal_payment_deal` and `e2e_credits_payment_deal`, and
  sections 15 to 15b add the quote scenarios.

## 14a. Step the double's rate, admission and quote routes through typed controls

Delivers the controls a scenario needs to move the double between the design's provider states, each
a deterministic step. It answers to D8 and D13, and to
[`lane-doubles.md`](../../../docs/guidance/repository/lane-doubles.md). Touches:
- `tools/lane-double-controls/src/lane_double_controls/routes.py`,
  `tools/lane-double-controls/src/lane_double_controls/models.py`,
  `tools/lane-double-controls/src/lane_double_controls/client.py`, its tests and `pyproject.toml`;
- `tools/payments-lane-double`: `src/payments_lane_double/app.py`,
  `src/payments_lane_double/rules.py`, `tests/integration/test_controls.py`,
  `tests/integration/test_faults.py` and `pyproject.toml`.

- [ ] 14a.1 Add typed controls, in the contract `lane_double_controls` holds, for:
  - setting the current rate and a pending one, both synthetic;
  - switching legacy admission;
  - switching the quote routes off, so the double serves the vendored contract without them, as a
    provider that issues no quotes or one rolled back.

  Each is served and proven as the double's other controls are, and states how a scenario restores
  it. (D8, D13.)
- [ ] 14a.2 Have the double's rules match the quote routes, so a scenario can lose a quote creation's
  answer after it is stored, lose an approval's answer after it is recorded, refuse either before the
  engine, and answer a quote read with an altered, an unrelated or a malformed quote. (D8; D11's
  lanes session.)
- [ ] 14a.3 Extend `tests/integration/test_controls.py` and `tests/integration/test_faults.py` with
  each control and rule, no fault applying to a control route or the health check. Bump both
  packages' versions.
- [ ] 14a.4 Verify:
  - the double's and `tools/lane-double-controls`' suites pass (library integration over HTTP);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: none of its own. The scenarios of sections 15 to 15b drive each control.

## 15. Prove the quote across a rate step and a lost response in the lanes

Replanned against the reviewed design. Delivers the end-to-end scenarios of a quoting provider. It
answers to D11 and the proposal's Acceptance, and to the deployed scenarios of "The storefront
obtains the fee quote at acceptance and fails closed", "The buyer adopts only the verified quote it
reads from the payments service" and "A payment approval keeps one operation identity". Touches
`e2e-tests`:
- `pyproject.toml`, to register the markers;
- `tests/e2e/roles/scenarios/vms/test_vm_fee_quote.py` and
  `tests/e2e/roles/scenarios/apicredits/test_credits_fee_quote.py`;
- helpers under `tests/e2e/roles/helpers/`.

- [ ] 15.1 Add `e2e_vm_fee_quote` in the VM lane, on lane time:
  - a checkout quoted at r1, the double's rate stepped to r2, approved just before its deadline at
    r1 with exactly one approval and one settlement;
  - a checkout read at its deadline, refused as needing a new checkout, and a new checkout quoting
    r2;
  - the approval's answer lost and the run resumed, before and after the deadline, recovering the one
    original operation with no renewal;
  - an altered and an unrelated quote refused before approval;
  - the quote routes switched off, so a new paid acceptance is refused
    `payments_fee_quote_unavailable`, while an accepted deal's servicing and a contact-only listing
    continue.

  Every rate is synthetic. (D11; the proposal's Acceptance.)
- [ ] 15.2 Add `e2e_credits_fee_quote` in the API-credit lane: the rate step, and the lost answer
  resumed. (D7, D11.)
- [ ] 15.3 Register both markers in `e2e-tests/pyproject.toml`, each with its description and its
  lane, and bump `e2e-tests`' version.
- [ ] 15.4 Verify:
  - both scenarios pass in their lanes, run locally through each lane's target, not concurrently with
    another integrated acceptance gate (system);
  - each lane's `check-payments` passes the quote read, and the lanes' other paid scenarios pass, the
    bare-metal lane's included;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: `e2e_vm_fee_quote` and `e2e_credits_fee_quote`, with every paid scenario, among them
  `e2e_vm_payment_purchase`, `e2e_vm_payment_deal`, `e2e_vm_recurring_purchase`,
  `e2e_bare_metal_payment_deal` and `e2e_credits_payment_deal`.

## 15a. Prove an explicit fee and a provider without quotes in the lanes

Delivers the end-to-end scenarios of the two settings: the Migration Plan's table of explicit fees,
row by row. It answers to D11, D12, D13, D16, D17 and D18, and to the deployed scenarios of "A
storefront's explicit fee is an expectation the quote must meet" and "A payments service without
quotes settles at the explicit fee". The lanes' own profiles state neither setting (D6), so each
storefront here is a service of the VM lane with a configuration of the scenario's own. Touches:
- `compose.vms-lane.yml`, and the scenario storefronts' configuration under `e2e-tests/config/`;
- `e2e-tests`: `pyproject.toml`, `tests/e2e/roles/scenarios/vms/test_vm_explicit_fee.py`,
  `tests/e2e/roles/scenarios/vms/test_vm_provider_without_quotes.py`, and helpers under
  `tests/e2e/roles/helpers/`.

- [ ] 15a.1 Add `e2e_vm_explicit_fee`, with a storefront stating r1:
  - quoted and settled at r1 while the double's rate is r1;
  - a quote creation's answers lost until the acceptance is refused `payments_fee_quote_unavailable`,
    the rate stepped to r2 with lane time held, and the acceptance made again at the same instant,
    recovering the quote issued at r1 and settling at it;
  - a new booking after the step refused `409 payments_fee_override_conflict`, with nothing recorded,
    the negotiation open and neither rate in the answer;
  - a buyer whose own explicit fee differs from the quoted one refusing before it approves.

  (D16, D17.)
- [ ] 15a.2 Add `e2e_vm_provider_without_quotes`, the double's quote routes off and the storefront
  stating `fee_quotes = false`:
  - both roles at one fee, settled with no quote route called;
  - the approval's answer lost, then repeated and resumed, with exactly one approval and one charge;
  - a buyer stating another fee, and one on the default settings, each approving nothing;
  - a storefront stating no fee publishing no new paid listing and reporting its blocker;
  - with the quote routes on again and a buyer stating `fee_quotes = false`, a quote-less approval
    admitted only while legacy admission is on and at the current rate.

  (D13, D16, D18.)
- [ ] 15a.3 Register both markers in `e2e-tests/pyproject.toml`, each with its description and its
  lane. A unit test in `e2e-tests/tests/unit/test_domain_stack_configuration.py` holds that only the
  scenario storefronts' configuration states either setting.
- [ ] 15a.4 Verify:
  - both scenarios pass in the VM lane, run locally through its target, not concurrently with another
    integrated acceptance gate (system), and the `e2e-tests` unit suite passes;
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: `e2e_vm_explicit_fee` and `e2e_vm_provider_without_quotes`.

## 15b. Prove the compatibility matrix and a released buyer's runs in the lanes

Delivers the evidence that upgraded and released parties settle, or refuse, as the Migration Plan's
matrix states, and that an upgraded buyer never approves a released run twice. It answers to D4, D11
and D14, to the Migration Plan's matrix, and to the deployed scenarios "A released buyer is
refused", "A released run's approval is found" and "A released run's approval is not found". Touches
`e2e-tests`:
- `pyproject.toml`, `tests/e2e/roles/scenarios/vms/test_fee_quote_compatibility.py`, and helpers
  under `tests/e2e/roles/helpers/`;
- `compose.vms-lane.yml`, for the released storefront.

- [ ] 15b.1 Add `e2e_fee_quote_compatibility` in the VM lane, one row per cell of the matrix. Each row
  runs with the rate unchanged, after a step from r1 to r2, and with legacy admission off. It asserts
  exactly one approval for each admitted combination, and the stated refusal, with no approval, for
  each refused one. An older party is the latest marketplace release's own artifact, not a
  simulation: the storefront as that release's published image, pulled as release-image mode pulls it
  (`scripts/release_images.py`), and the buyer as its published package in an environment of its own.
  Each states its own `fee_bps`. (D11, D14; the Migration Plan's matrix; the proposal's Acceptance.)
- [ ] 15b.2 With the released buyer, meet each of `payments_fee_quote_unavailable`,
  `payments_seller_fault` and `payments_fee_override_conflict` at an upgraded storefront: its
  negotiation ends as failed and it approves nothing. (D1.)
- [ ] 15b.3 Resume with the upgraded buyer two runs the released buyer wrote:
  - one whose approval's answer was lost, adopted and committed with exactly one approval and one
    charge;
  - one whose approval was refused before the engine, held with its run, transaction ID and approval
    deadline, nothing sent and its log unchanged.

  (D4.)
- [ ] 15b.4 Register the marker in `e2e-tests/pyproject.toml`, with its description and its lane.
- [ ] 15b.5 Verify:
  - the scenario passes in the VM lane, run locally through its target, not concurrently with another
    integrated acceptance gate (system);
  - `change-workflow run pre-commit consume-payments-fee-quotes-in-scm` reports no failure.

  End-to-end: `e2e_fee_quote_compatibility`, with `e2e_vm_fee_quote`, `e2e_credits_fee_quote`,
  `e2e_vm_explicit_fee`, `e2e_vm_provider_without_quotes` and every paid scenario passing on the same
  commit.

## 16. Closeout

The closeout task works through the parts of the workflow guidance's section "Closeout", in its
order, with this repository's own parts where
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts)
places them, archival last. It changes only inert paths, the change's records and the archive's
own writes; a part that would change any other path returns the change to implementation.

- [ ] 16.1 Comment hygiene: run `change-workflow check change-names`, `change-workflow check
  task-references` and `make check-comment-hygiene` over the change's diff. Confirm that the
  comments and docstrings it added, in `kit/negotiation-runtime`, `kit/arkhai-payments`,
  `kit/storefront`, `core/buyer`, the three storefronts and buyers, `tools/payments-lane-double`,
  `tools/lane-double-controls` and `e2e-tests`, describe the code as it is and name no change, task, section or review.
- [ ] 16.2 Import placement: confirm every import the change added sits at its module's top,
  unless the module records why not.
- [ ] 16.3 Documentation compliance: check each decision's destination against the placement
  tables, and confirm that the promoted text describes the current state, names no change, and
  holds only generic synthetic rates.
- [ ] 16.4 Narrative compression: shorten the completed tasks' notes to behaviour, evidence and
  destinations, moving implementation detail into `design.md` first.
- [ ] 16.5 Roadmap currency: confirm whether `docs/development/ROADMAP.md`, "Goal 6 — Make the
  settlement mechanism a composed choice" or any other goal, states a configured service fee or a
  gap this change closes. Update its current state if one does. Otherwise record that the roadmap
  is unchanged in the design-promotion record.
- [ ] 16.6 Campaign index currency: update the change's row in `openspec/changes/README.md` to
  `in closeout`, naming what it promoted and where, and drop the gates section 8 met from its notes.
  Remove the unowned provenance row section 8 settled. Run `make check-change-index`.
- [ ] 16.7 Packaging: run `make check-packaging` and resolve every failure it reports. Run `make
  check-architecture-change CHANGE=consume-payments-fee-quotes-in-scm`. The change touches no
  `.agents/`, `.claude/` or `.codex/` path.
- [ ] 16.8 End-to-end pipeline: from the latest passing validation's record, record the pipeline
  run it gathered and its result, and the scenarios exercising the change: `e2e_vm_fee_quote`,
  `e2e_credits_fee_quote`, `e2e_vm_explicit_fee`, `e2e_vm_provider_without_quotes`,
  `e2e_fee_quote_compatibility` and the paid scenarios named in section 15. Dispatch no run.
- [ ] 16.9 Promotion: write `proposal.md`'s "Knowledge to promote" into its destinations, then
  fill in `design.md`'s design-promotion record and run `make check-spec-index
  CHANGE=consume-payments-fee-quotes-in-scm`. None of these capabilities has an `index.md`, and no
  capability or companion is new, so `openspec/specs/README.md` is unchanged. The destinations:
  - D1, D4, D5 (the storefront) and D18: `openspec/specs/settlement-servicing/architecture.md`,
    "Charge-first payment settlement". It gains the preparation step at acceptance and the
    preview's exception, the refusal classes, the quote table and its retention, the prepared
    approval request with its one sending path and its authority, and settling with a provider
    without quotes;
  - D1: `openspec/specs/market-composition/architecture.md`, "Negotiation runtime composition", for
    the awaited preparation step and the runtime's neutral refusal with its one mapping;
  - D1 and the Principles: `docs/development/ARCHITECTURE.md`. "Deciding which party is
    authoritative" gets the fee as the provider's decision, an explicit fee as a checked statement
    and never a fallback, only new paid bookings pausing, and one verified quote per checkout.
    "Discovery and negotiation" gets the quote at acceptance;
  - D2 and D8: `kit/arkhai-payments/README.md`, "Seller option and mandate" (the quote and its
    terms hash) and "Installed contract and authority fixture" (the quote schemas, vectors and the
    fixture's quote routes). `schema/SOURCE.md` was written in section 8;
  - D4 and D5 (the buyer): `openspec/specs/buyer-orchestration/architecture.md`, "Persisted runs",
    for the authority and prepared-approval events, the resume to its authority, and the
    transaction read that adopts, approves or holds. "API-credit payment recovery" is reconciled
    with it;
  - D5, D6, D12 and D13, configuration:
    `openspec/specs/settlement-configuration/configuration.md`, "Settlement consumer configuration
    and cutover". It gains `fee_quote_retention_seconds` and its sweep interval, `fee_override_bps`,
    `fee_quotes`, `fee_bps` ignored and reported, and an unconfirmed approval resumed before a
    retiring receipt identity is removed;
  - D12 and D19: `openspec/specs/settlement-configuration/architecture.md`, "Precedence and secret
    boundaries", for the fee's precedence with no default tier, and why the fee is no clause input;
  - D5, migrations: `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup", for the
    payments segment in the three storefronts' chains;
  - D6, the release handbook: `docs/release-handbook.md`, "Compatibility to retire". Its row: the
    `fee_bps` accepting and reporting path; first released in the release that carries it;
    retiring in the second release after that one; what retiring removes; and that a deployment
    still stating it is then refused naming its removal, that the fee comes from the provider's
    quote, and `fee_override_bps` for a role that must state one;
  - D6, D12, D16 and the Migration Plan, the operator handbook: `docs/operator-handbook.md`,
    "Upgrading a deployment". It gets Payments with quotes deploying first; the matrix's limits; the
    two settings for a provider without quotes, agreed with each buyer outside the marketplace;
    accepted runs settled before a buyer upgrade; a held run's recovery; a storefront's rollback
    with its backup and matching configuration; and a buyer's unconfirmed approvals resolved before
    its rollback;
  - D5, D6, D13 and D15, the operator handbook: "Payments access" gets `check-payments` failing on
    the quote read, the advisory schedule, a provider without quotes, and, as a subsection, the
    `fee-quote-retention` loop with its routes and two settings;
  - D4, the operator handbook: "Draining payment deals before a receipt key change" gets resuming an
    unconfirmed approval before the retiring identity is removed;
  - D6: `docs/seller-quickstart.md`, "2. Configure", which section 13 already changed, is confirmed
    to state no fee;
  - D8, testing: `docs/development/TESTING.md`, "4. System Integration Tests (End-to-End)" and
    "Private Service Dependencies". They gain the payments double's quote routes and controls, and
    the five quote scenarios;
  - D1 to D6, D9 and D12 to D18 in the specifications, which the archive merges;
  - D7, D10 and D11: no permanent destination.
- [ ] 16.10 Guidance placement: confirm the change wrote no guidance, or place what it wrote, and
  run `make check-guidance`.
- [ ] 16.11 Documentation citations: run `make check-doc-citations
  CHANGE=consume-payments-fee-quotes-in-scm` and `change-workflow openspec validate
  consume-payments-fee-quotes-in-scm --strict`, and resolve every citation they report.
- [ ] 16.12 Archival: run `change-workflow openspec archive consume-payments-fee-quotes-in-scm -y`.
  It merges the deltas into `openspec/specs/settlement-servicing/spec.md`,
  `openspec/specs/settlement-configuration/spec.md`, `openspec/specs/deployment-state/spec.md` and
  `openspec/specs/buyer-orchestration/spec.md`. Correct any link it reports. Then read the merged
  requirements against the shipped code and fix any text behind it.
