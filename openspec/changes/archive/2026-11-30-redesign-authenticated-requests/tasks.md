# Tasks

Planned against the design as design review 35's triage left it (decisions D1–D20).
Section 1 holds the design phase's decision gates, each settled in `design.md`.
Sections 2–5 build the foundations and change no authority; sections 6–16 move every
authority and client onto them; the version 3 cutover is atomic (D9), so no
end-to-end lane passes until section 16 lands, and an `End-to-end:` line below is
evidence for its section only on a commit holding every section through 16.

*Amended 2026-11-27* against the design as design review 61's triage left it
(D21–D23, with D2, D7, D9, D11–D14 and D20 amended). Section 6 stopped before its
first task because retained evidence of signed messages was undesigned. Sections
5a–5c amend the foundations: `kit/identity`, the replay component and the admission
core. Sections 6, 9, 10, 11, 12, 15, 16 and 17 were replanned against the reviewed
design, and so were the route-declaration tasks of 7, 8 and 13. Sections 2–4 stay as
done, with correction notes.

*Amended again 2026-11-27* against the design as design review 85's triage left it
(D24–D29, with D2, D3, D11, D14, D20 and D21 amended). Section 6 stopped a second time,
before its first task: the registry's descriptor bootstrap could not name an audience,
and the profile signed no query values. Sections 5d and 5e amend the foundations again
(`kit/identity`, then the admission core). Section 6 was replanned against the reviewed
design. Tasks in 7–13 and 15 that move a client or declare routes now also carry the
query rule below; 9 and 10 move the storefronts' replay-table migration so that section
9 can be committed alone. Sections 2, 4, 5a and 5c stay as done, with correction notes.

*Amended a third time 2026-11-27* after section 7 stopped before its first task:
sections 7 and 8 became one section, 7, since one typed client signs both sections'
authorities. 7.7 names the doubles in other packages, and section 8's tasks are marked
moved.

*Amended a fourth time 2026-11-27* against the design as design review 112's triage left
it (D30–D40, with D3, D5, D6, D7, D14, D20, D27 and D31 amended). Section 7 stopped at
7.1 on routes D6's table omitted; D6's table is now complete. Every route-declaration
task declares from that table and stops only on a route it does not list. Section 7 was
replanned again; 9–14 gain D36's reorders and D37's and D40's tasks, and 16 and 17
follow.

*Amended a fifth time 2026-11-29:* sections 9–13 and tasks 15.1 and 15.2 became one
section, 9, since no smaller unit of the storefront cutover passes a functional
commit's checks; the tasks of 10–13, 15.1 and 15.2 are marked moved. Section 9 then
gained D45–D47's stage-event read (design settled again 2026-11-29, its review
waived): the read a page, a stream request refused by the storefront kit's route
service after admission, and `Last-Event-ID` no longer read.

Every section that declares routes declares, for each operation, whether it acts on a
target object. `Market-Resource` is sent only for one that does (D2, D21). Every
classification task's note names the declaration. Each authority here runs SQLite, so
every classification also names any `RECORDED` route that holds a write transaction
near its lease period or writes in more than one transaction (D7, design review 61 F1),
and confirms each read D6's table names for a `RECORDED` route, marking any further
`RECORDED` route with none (D31). Such a route is a defect the section fixes, or, where
the fix is a design question, the change returns to design. A `RERUN` route that
recognises an applied request by a record answers it before any check governing a new
request (D30), and its double-dispatch case has a variant whose retry follows the
precondition that moved (D5).

Every request's query is covered by `@query` (D25). So every section that moves an
authority or a client removes the query values that version 2 folded into a signed
body or a resource: the registry's `canonical_query_body`, the site kit's and
provisioning's canonical query forms, and the storefronts' negotiation-list and
stage-event resources. Such a query travels as the query, and the resource names only
the object the operation acts on, or is absent (D2, D28). Each typed client builds the
query it signs and sends from `kit/identity`'s one query encoding (5d.3). Each
authority's section proves a read whose query was altered after signing is refused.

Every section bumps each package it changes once against `dev`
(`docs/guidance/engineering/versioning.md`, "One bump per unit of work"; held by
`make check-version-bumps`), and the after-functional-change hook relocks.

## 1. Decision gates

- [x] 1.1 Decide where the shared replay contract and store implementation live.
      Settled by design D4: a standalone component under `tools/`,
      `kit/authenticated-requests` over it, and `kit/identity` for the profile and
      vocabulary.
- [x] 1.2 Decide how a route declares exact-retry resolution, its default, and its
      proof. Settled by D5 (required `RERUN`/`RECORDED`, no default, a double-dispatch
      harness with an interleaved write) and D6 (which routes record).
- [x] 1.3 Decide the reservation horizon and pruning. Settled by D7 (bounds from the
      origin, the lease floor, expired rows treated as absent, a periodic sweep the core
      owns).
- [x] 1.4 Decide how long a retained outcome lives and what a retry receives after.
      Settled by D8 (a configurable retention, 24 h by default; a signed 410) and D7
      (`exact_retry_outcome_unknown`, the renewed `RECORDED` lease).
- [x] 1.5 Decide the migration of existing rows. Settled by D9 (the 0.4.0 tables
      dropped in the version 3 release, SQLite compacted).
- [x] 1.6 Decide the restated `marketplace-identity` requirement. Settled by D14 and the
      delta specifications; `unify-compute-delivery-path` is archived and its clause is
      carried in the modified requirement.
- [x] 1.7 Decide the disposition of `retain-authenticated-request-outcomes`. Settled by
      D18: superseded, its row deferred, archived at this change's closeout.

## 2. The version 3 profile in `kit/identity`

Delivers the version 3 RFC 9421 request and response profile, its wire names, the
exact-retry vocabulary and the version 2 evidence reader (D2, D5, D10, D10a, D11's
codes, D12, D13, D17), beside the version 2 request code the authorities still use
until their sections move them. Touches `kit/identity` (`src/market_identity/`,
`pyproject.toml`, `tests/unit/`) and the `arkhai-kit-identity` bound of every
dependent.

- [x] 2.1 Gate (D2): prove Ed25519 and EIP-191 signing and verification of an RFC 9421
      request and response through `http-message-signatures`' algorithm interface,
      `alg` omitted and the scheme selected from `keyid`, and that a small ASGI adapter
      can read the signature base from a Starlette request. Record the result in this
      task's note. If the interface cannot take a scheme-dispatched algorithm,
      `kit/identity` implements the profile's signature base itself and the library
      becomes an interoperability test oracle in `tests/` (D2's stated fallback).
      **Passed; no fallback.** In `http-message-signatures` 3.0.0 one
      scheme-dispatching algorithm, `_PrincipalAlgorithm` (`http_profile.py`), takes
      what the key resolver returns: the caller's `Signer` or the `Identity` parsed
      from `keyid`. Starlette needs no adapter: `request.headers` and `await
      request.body()` pass straight in (unit
      `test_a_request_read_through_starlette_verifies`). Two library behaviours are
      worked around: it judges `created` by the wall clock, so `_Verifier` checks
      presence only and the caller judges freshness; it parses a URL for every request,
      so an audience-bound request and a response's bound request carry the reserved
      `https://market.invalid/`, which no signature base reads.
- [x] 2.2 Add the profile (D2): sign and verify request parts (method, covered
      `Market-*` fields, `Content-Digest` over the body bytes, `created`, `keyid`,
      `tag` `arkhai.market-request.v3`) and response parts (`@status`,
      `content-digest`, and the request's method, operation, resource and request ID
      under `;req`, tag `arkhai.market-response.v3`); `Market-Request-Origin` covered
      and part of the request hash (D8); `Market-Audience` a structured list of
      principals (D10); a signed delivery covering `@target-uri` in place of the audience
      (D10a). Add `http-message-signatures` and `http-sf` to the package allowlist
      (`[tool.arkhai.architecture]`) and dependencies. Verify by unit tests over one
      fixture matrix under both schemes (`openspec/specs/marketplace-identity/testing.md`):
      byte-identical vectors, field-by-field tamper rejection (every covered field and
      `created`), a response verified against its request, and the library oracle
      agreeing where 2.1 fell back.
      `market_identity.http_profile`: `sign_market_request` / `verify_market_request`,
      `sign_market_response` / `verify_market_response`, `MarketRequest`,
      `RequestBinding`, `VerifiedRequest` (`request_hash`, `fresh`, `addressed_to`,
      `binding`), `stated_request_binding`. Unit: `tests/unit/test_http_profile.py`,
      both schemes: byte-identical vectors (`tests/unit/vectors/market_v3.json`, a
      regression pin generated by this code; RFC 9421 conformance rests on the
      library), tamper on every covered part, a response verified against its request,
      trust overlap, skew, a delivery refused elsewhere, exact parameters and coverage;
      passed. No oracle owed. The request hash covers profile, principal, role, method,
      operation, resource, origin and the body's SHA-256, not `created`, the request ID
      or the audience (rationale: design.md, D8). A request with no profile signature
      is `unsupported_version` (section 4's `unsupported_protocol`);
      `stated_request_binding` takes any stated value; the time-setting freshness
      exemption is the admission core's.
- [x] 2.3 Own the wire names (D13): every version 3 field name, both tags, the refusal
      codes `operation_not_served`, `operation_mismatch`, `audience_mismatch`,
      `unsupported_protocol`, and `exact_retry_expired`, `exact_retry_outcome_unknown`,
      exported from one module. Verify by a unit test that the exports are the complete
      set the delta names.
      `market_identity.wire`. Unit: `tests/unit/test_wire.py`; passed.
- [x] 2.4 Add the exact-retry vocabulary as data (D5): `ExactRetry.RERUN` and
      `ExactRetry.RECORDED`, importable by contracts packages under their kind allowlist.
      Verify by a unit test, and by `make check-architecture`.
      `market_identity.exact_retry.ExactRetry`, re-exported. Unit:
      `test_exact_retry_declares_rerun_or_recorded_and_nothing_else`; `make
      check-architecture`; passed.
- [x] 2.5 Keep version 2 verifiable as an evidence format (D12): the version 2 response
      and request verifiers stay importable for retained evidence, separated from
      version 2 signing so section 15 can remove signing alone. Verify by a unit test
      verifying a captured version 2 signed response vector
      (marketplace-identity "Version 2 evidence is verified").
      Signing moved to `market_identity/v2_signing.py`; `verification.py` imports
      nothing from it. Unit: `tests/unit/test_v2_evidence.py` over
      `tests/unit/vectors/market_response_v2.json`, both schemes; passed.
- [x] 2.6 Bump `arkhai-kit-identity` to 0.6.0 and move every dependent's bound to it in
      the form it uses today, exact or lower bound (D17). Verify by `make lock` and
      `make check-packaging`.
      42 dependents moved and each patch-bumped once against `dev`; the API-credits
      middleware's unbounded `signed` extra unchanged. `make lock` (adding
      `http-message-signatures` 3.0.0, `http-sf` 1.5.0) and `make check-packaging`:
      passed.
- [x] 2.7 Verify the section: `kit/identity` unit suite; `make check-architecture`;
      `make check-packaging`.
      End-to-end: none — no authority speaks version 3 yet; the lanes run on version 2
      until section 16.
      `make -C kit/identity test`: 311 passed (unit). `make check-architecture`, `make
      check-packaging`, `make test`: passed. End-to-end confirmed: none.

Notes (section 2):

- Correction (plan amended again 2026-11-27; D24, D25): section 5d changes what 2.2
  delivered. Every request covers `@query` second in both coverage lists, and
  verification takes the raw query string; the request hash covers the query.
  `kit/identity` gains one query encoding and a public request builder.
- Correction (plan amended 2026-11-27; D2, D13, D21, D22): section 5a changes what
  2.2, 2.3 and 2.5 delivered. The tags become `arkhai.market-request-signature.v3` and
  `arkhai.market-response-signature.v3`. The profile accepts one spelling of what it
  signs, and `Market-Resource` is present only when an operation has a target.
  `admission_unavailable` joins the wire names. Version 2 evidence is read through the
  evidence verifiers beside version 3 records, and a version 2 request vector is
  captured, which 2.5 lacked.
- Outside the plan: `kit/identity/tests/unit/conftest.py` says its keys are well-known
  development values.
- Typed clients' tests take signed version 3 messages from a producer fixture in
  `kit/identity`'s `src/` (`contract-fixtures.md`), not the unit vectors.
- Each dependent patch-bumped here is bumped again to the next minor by the section
  moving it to version 3.
- The suite's `PytestConfigWarning` about `asyncio_mode` predates this section.

## 3. The standalone replay component

Delivers the generic replay and exactly-once machinery (D4, D5's harness, D7):
reserve, lease, renew, resolve (`RERUN`/`RECORDED`), record, expire and sweep over an
opaque key and hash, with `sqlite3` and SQLAlchemy stores, its DDL as published
statements, and ASGI and dependency wrappers. A new project, `tools/request-replay`
(distribution `request-replay`), following `tools/frp-grant-admission`'s layout, with
its `Makefile`, `README.md`, `pyproject.toml`, `uv.lock`, `src/`, `tests/unit/` and
`tests/integration/`; the root `Makefile`'s `test` target and
`.github/workflows/tests.yml`'s matrix gain `test-request-replay`.

- [x] 3.1 Implement the store contract and both stores (D7): a row keyed by opaque
      principal and request ID, holding the request hash, kind, `expires_at`, lease
      deadline and owner, and on `RECORDED` the outcome; `expires_at` the later of the
      bound (`RERUN`: origin + 2 × skew; `RECORDED`: origin + max(retention + skew,
      2 × skew)) and the lease deadline, raised on reclaim and renewal; an expired row
      treated as absent and replaced by a reservation under its key; a lease reclaimed
      only on `RERUN`; on `RECORDED` with no outcome, in progress while the lease is
      held and outcome-unknown after; the first-use origin rule and the
      retention-expired answer for `RECORDED` (D7, D8). The component names no market
      concept. Verify by unit tests per rule against an injected clock, and library
      integration tests running the same cases on the `sqlite3` store and on the
      SQLAlchemy store over SQLite.
      `request_replay.store`, `.policy`, `.guard` (`RequestReplay.admit` answering
      `Dispatch(attempt, exact_retry)`, `Answered`, `InProgress`, `ChangedReuse`,
      `OutcomeUnknown` or `Expired`; `complete`, `renew`, `sweep`),
      `SqliteReplayStore` (each step `BEGIN IMMEDIATE`) and
      `sqlalchemy_store.SqlAlchemyReplayStore` (a key conflict read as held; every
      other step one conditional statement). A `RECORDED` request with an origin older
      than the skew is never claimed (no row: `Expired`); a `RERUN` one is dispatched
      with `exact_retry` true. The 18 rule cases (`tests/rules.py`, a `ManualClock`):
      unit `tests/unit/test_rules.py` and library integration
      `tests/integration/test_store_rules.py` on each store; unit
      `tests/unit/test_policy.py`; library integration
      `tests/integration/test_concurrency.py` on both stores (racing first uses and
      racing `RERUN` reclaims each ending one winner, a held `sqlite3` write lock
      refused with no busy timeout, a vanished conflicting row claimed again up to
      three times); passed.
- [x] 3.2 Implement lease renewal (D7): a renewal operation extending a held lease and
      raising `expires_at`, and a wrapper that renews every third of the lease period
      while a wrapped awaitable runs and stops when it returns or raises; renewal writes
      nothing for an attempt shorter than a third of its lease. Verify by library
      integration tests: a handler running past its lease is renewed and its concurrent
      retry refused as in progress, then answered with the recorded outcome; a renewal
      racing the handler's record leaves the outcome recorded and the lease cleared.
      `RequestReplay.renew` and `renewing(replay, attempt, sleep=)`; an ended lease is
      not renewed. Library integration `tests/integration/test_renewal.py` on both
      stores, waits stepped: each case the task names (the race as both orders of the
      store's steps, not two threads), renewal stopping on a raise, and a locked
      renewal retried; passed.
- [x] 3.3 Implement the sweep (D7): delete expired rows through an index on
      `expires_at` in bounded batches, each its own transaction, idempotent under
      concurrent sweepers. Verify by library integration tests: a backlog swept in
      batches, a running old-origin `RERUN` attempt's row kept by its lease floor, two
      concurrent sweeps.
      `RequestReplay.sweep(batch_size=500)`. Library integration
      `tests/integration/test_sweep.py` on both stores, each case the task names;
      passed. SQLite serializes writers, so concurrent sweeps are shown as interleaved
      batches, not overlapping transactions.
- [x] 3.4 Publish the DDL (D4, D9 support): the table and index statements per dialect
      as data the market kit wraps into migrations, the component issuing no DDL when a
      store opens. Verify by a unit test that opening a store changes no schema.
      `request_replay.ddl.statements(dialect, table=)` (`sqlite`, `postgresql`;
      default table `request_replay`), `replay_table()`. Unit `tests/unit/test_ddl.py`
      (PostgreSQL as text only); passed. Correction to the plan's level: the
      store-open proof needs a real database, so it is library integration,
      `tests/integration/test_store_open.py` on both stores; passed.
- [x] 3.5 Implement the double-dispatch harness (D5): a case is a request, a later
      write to the same resource, and the first request's exact retry re-signed;
      the harness asserts the domain state after the retry equals the state before it,
      replay table excluded, and that the retry's answer is the route's current answer;
      a completeness helper fails for a `RERUN` operation with no case. Verify by unit
      tests over a toy application with one convergent and one non-convergent route,
      the latter failing the harness.
      `request_replay.harness` (`DoubleDispatchCase`, `run_double_dispatch`,
      `assert_complete`, `DoubleDispatchFailure`, `sqlite_snapshot`) and
      `sqlalchemy_store.table_snapshot`. Unit `tests/unit/test_harness.py` over a toy
      of two async functions, not an HTTP application; library integration
      `tests/integration/test_snapshots.py`; passed.
- [x] 3.6 Hold the standalone boundary: a structure test that the project imports and
      declares no internal distribution and names no market concept, as
      `tools/frp-grant-admission` does (`tools/README.md`, "Standalone infrastructure
      components"); `make test-request-replay` runs its unit and integration suites;
      the root `test` target and the CI matrix include it. Verify by running the target
      and `make test` resolving it.
      Unit `tests/unit/test_structure.py` (imports, declarations, lock, marketplace
      words; the import and word checks shown catching a planted violation); passed.
      Root `Makefile`: `test-request-replay`, `dist-request-replay`; `tests.yml`'s
      matrix entry. `make test-request-replay`: passed; `make -n test` runs it. `make
      test-release-tooling`: 223 passed.
- [x] 3.7 Verify the section: `make test-request-replay` (unit and library
      integration).
      End-to-end: none — nothing deployed uses it yet.
      Owed by validation (ci tests.yml): the job `test · test-request-replay` runs and
      passes on a clean runner, showing the component's suites in CI.
      `make test-request-replay`: mypy strict clean; 67 unit and 67
      library-integration passed. End-to-end confirmed: none. The owed line is
      confirmed as written.

Notes (section 3):

- Outside the plan: the distribution is `arkhai-request-replay` (`published-packages.md`
  prefix), import `request_replay`, declared in `manifests/release-components.json`
  and `published-packages.md`; it follows `arkhai-injected-time`'s library layout.
- `complete(attempt, outcome)` records only on `RECORDED`; on `RERUN` it releases the
  lease, so the next exact retry reclaims at once.
- For closeout: `tools/README.md`'s "Standalone infrastructure components" says a
  component names no "lease", meaning a compute lease; this component's central
  concept is the dispatch lease, so the entry 17.9 writes reconciles that wording.
- Declined from the fresh-context check: running the renewal's store step on a thread
  (rationale: design.md, D7).
- No test-before run: every test imports what only this project adds.

## 4. The admission core, `kit/authenticated-requests`

Delivers the market layer over the component (D3, D4, D7, D8, D11): version 3
verification through `kit/identity`, audience, trust, the stated-operation check,
signed refusals and 500s, the outcome-unknown 409 and the 410, the signed-outcome
hook, the middleware and dependency forms, the unmatched-request fallback, the route
inventory, lease renewal around `RECORDED` handlers, the sweep's lifespan task, its
settings, and its migrations. A new foundation kit, `kit/authenticated-requests`
(distribution `arkhai-kit-authenticated-requests`), with a package allowlist;
`docs/development/ARCHITECTURE.toml`'s `[kit_areas] foundation` gains it.

- [x] 4.1 Gate (D3): confirm the framework's route table can tell a route admitted
      through the dependency form from one that is not, and that the dependency form can
      hold a renewal task for the handler's whole run. Record the result in this task's
      note. Where the route table cannot tell, the dependency form registers each
      declaration in an explicit table at import and the inventory reads that (D3's
      stated fallback); where the dependency form cannot hold the task, stop: that is a
      design question (35 F3's trigger), and the change returns to design.
      **Passed; no fallback.** Each FastAPI `APIRoute`'s `dependant` tree holds its
      `RouteAdmission`, which the inventory walks. The dependency starts a `Renewal`
      when it admits and the core's application wrapper, around the whole application
      in both forms, stops it once the response completes, independent of how a
      `yield` dependency exits. Shown by a scratch script on FastAPI 0.162.0 and
      0.115.14 (the kit declares `fastapi>=0.115`); the committed suite reproduces it
      on the locked FastAPI.
- [x] 4.2 Implement admission (D3, D10, D11): verify signature, freshness on `created`,
      the origin's future bound, audience containing the authority's own signing
      principal, role and principal against an injected trust provider, stated operation
      and resource against the route's; reserve; resolve to `dispatch`, `rerun` (with
      `exact_retry`), `answered` or `in progress`; the time-setting operation mounted
      under injected time exempt from both `created`'s and the origin's bounds, every
      other check kept (D8, 35 F1). Verify by library integration tests over a Starlette
      application in each form: one case per refusal row of D11's table with its status,
      code and binding; a request with no request identity answered unsigned; a version 2
      request answered unsigned `unsupported_protocol`; a request under an unknown
      profile carrying the version 3 fields refused signed; a rotated authority accepted
      by an audience holding both principals; a reused request ID with a changed body,
      operation, role, principal or origin refused as changed reuse before dispatch.
      `market_authenticated_requests`: `AdmissionCore`; the middleware form
      `install(app, core, routes=<RouteTable>)` and the dependency form
      `Depends(RouteAdmission(core, operation=, roles=, exact_retry=, resource=))`,
      both wrapped by `AuthenticatedApplication`. Check order: route, signature, stated
      operation and resource, audience, freshness, role, trust, reservation; a proof
      failing on a route is refused signed over the route's operation and resource.
      Library integration `tests/integration/test_admission.py`, both schemes and
      forms, 70 passed: every case the task names, the verification refusals (401,
      403), the time-setting exemption 900 s ahead, and a request failing before its
      admission answered a signed 500. The "changed principal" case is an altered
      `keyid`, refused 401: a different principal re-signing is a different
      reservation key, not a reuse.
- [x] 4.3 Implement answers (D3, D7, D8): a signed 500 with a fixed detail for a handler
      that raises, logged, recorded on a `RECORDED` route and not on `RERUN`; a signed
      409 `exact_retry_outcome_unknown` for an ended attempt with no outcome; a signed
      410 `exact_retry_expired`; the signed-outcome hook handing the signed response's
      raw body and headers to the caller. Verify by library integration tests for each
      answer, and for the hook receiving the exact bytes and headers sent.
      Library integration `tests/integration/test_answers.py`, both forms and schemes:
      each answer the task names (the outcome-unknown 409 under 4.4), a recorded
      retry answered freshly signed after a later write, a re-run retry told it is a
      retry, the hook receiving the exact status, headers and body; passed. The hook,
      `on_signed_outcome`, receives every signed answer to a verified request,
      refusals included.
- [x] 4.4 Implement renewal around `RECORDED` handlers in both forms (D7), through 3.2's
      wrapper. Verify by library integration tests in each form: a crash after a domain
      write and before the outcome is recorded answered `exact_retry_outcome_unknown`,
      never dispatched again; a handler running past its lease renewed, its retry in
      progress then answered with the outcome; a write that commits and then raises
      answered with a recorded 500 whose retry dispatches nothing.
      The core renews every `RECORDED` admission until `finish`; a `RERUN` attempt
      holds a fixed lease. Library integration `tests/integration/test_answers.py`,
      both forms: each case the task names (the crash modelled by a store whose
      `record` raises) and a cancelled handler leaving no task; passed.
- [x] 4.5 Implement the unmatched-request fallback and the route inventory (D3): an
      application-level fallback the core installs, answering a request carrying request
      identity that no route admitted with D11's signed refusal; the inventory, checked
      when the core is constructed, refusing to start naming any route with neither a
      declaration nor an explicit unauthenticated mark (health, the OpenAPI document,
      and an unsigned time route). Verify by library integration tests: an unmatched path
      in the dependency form answered signed 404; a route with no declaration refusing
      startup by name; a signed time-setting route declared `RERUN` passing
      (marketplace-identity "A signed time-setting route in the inventory").
      The fallback is in `AuthenticatedApplication` (404 or 405 signed, either form).
      `install` raises `RouteInventoryError` naming each route neither taking a
      `RouteAdmission`, in the middleware table, nor marked `Unauthenticated` (health
      and the OpenAPI document by default); a mounted application is one route (none
      today). Library integration: the unmatched 404 in both forms
      (`test_admission.py`), the toy authority's signed time route `RERUN`. Unit
      `tests/unit/test_inventory.py`: the refusals in either form, the time-route
      marks, a route served without the wrapper refusing to run; passed.
- [x] 4.6 Implement the sweep's lifespan task and the settings (D7):
      `authenticated_requests.recorded_outcome_retention_seconds` and
      `authenticated_requests.replay_prune_interval_seconds`, positive integers defaulting
      to 86400 when absent, as a settings model each authority composes into its own; the
      sweep run at startup then every interval from the lifespan the authority already
      composes. Verify by unit tests of the settings model's bounds and defaults
      (marketplace-identity "The retention is not configured", "The sweep's interval is
      not configured") and a library integration test of the startup sweep.
      `AuthenticatedRequestsSettings` (unknown keys refused) and
      `AdmissionCore.sweeping()`, each sweep in a worker thread. Unit
      `tests/unit/test_settings.py`; library integration
      `tests/integration/test_sweep.py` (startup and interval sweeps, a failing sweep
      logged); passed.
- [x] 4.7 Wrap the component's DDL into `kit/schema-migrations` migrations for the
      `sqlite3` and SQLAlchemy adapters, exported for each service's chain to compose,
      and the DDL the registry's Alembic revision mirrors (deployment-state "The
      authenticated-request replay table belongs to its kit"). Verify by a library
      integration test applying the migration to an empty database of each adapter.
      `SQLITE_REPLAY_TABLE_MIGRATION` and `SQLALCHEMY_REPLAY_TABLE_MIGRATION`
      (`sqlalchemy` extra), id `authenticated_requests_0001_replay_table`, table
      `authenticated_request_replay`; `replay_table_statements(dialect)` for the
      registry; `sqlite_replay_store`, `sqlalchemy_replay_store`. Library integration
      `tests/integration/test_migrations.py`, both adapters; passed.
- [x] 4.8 Verify the section: the kit's unit and library integration suites;
      `make check-architecture`; `make check-packaging`.
      End-to-end: none — no authority composes the core yet.
      `make -C kit/authenticated-requests test`: 26 unit, 116 library-integration
      passed. `make -C tools/request-replay test`: 67 unit, 71 library-integration
      passed. `make check-architecture`, `make check-packaging`: passed. End-to-end
      confirmed: none.

Notes (section 4):

- Correction (plan amended again 2026-11-27; D3, D11, D24, D25; design review 85 F1):
  section 5e changes what 4.2 and 4.5 delivered. Admission verifies against the raw
  query string in both forms. The route inventory admits a third mark, a public
  operation, answered signed with nothing reserved. The fallback answers an unmatched
  request that states a request identity and carries no signature field with the signed
  404 or 405 over its stated identity, without verifying it.
- Correction (plan amended 2026-11-27; D3, D7, D11, D23): section 5c changes what
  4.2–4.4 delivered.
  - A replay-store failure while admitting, resolving or concluding a request is a
    signed 503 `admission_unavailable`, not the signed 500 4.3 answers.
  - An ended attempt's retry concludes it before it is answered outcome-unknown.
  - The signed-outcome hook hands over records rather than raw headers, and the
    admission carries the request's record and body.
  - A resource stated for an operation with no target is an `operation_mismatch`.
- Outside the plan: the kit (import `market_authenticated_requests`) is declared in
  `manifests/release-components.json`, `published-packages.md`, `ARCHITECTURE.toml`'s
  foundation area and `kit/Makefile`.
- Correction to section 3's handoff: `request_replay` holds `Renewal` and the
  framework-free ASGI plumbing; admission, dispatch, recording and answering are the
  kit's `AuthenticatedApplication` and `RouteAdmission`, each interleaved with
  verification or signing. For closeout: 17.9's promotion describes them there.
- A dependency-form refusal raises `HTTPException` so no handler runs, the wrapper
  sending the signed answer; a 422 after admission is the route's answer.
- Every response the wrapper sends is held whole; no authenticated route streams.
- Verification failures outside D11's rows keep today's `{"detail": ...}` bodies, so
  typed clients read them as before.
- `install` refuses a middleware-form application whose routes also take a
  `RouteAdmission`. A route's HEAD is not implied by its GET.
- A failed record still sends the handler's answer signed; its retry is outcome-unknown
  once the lease ends.
- No test-before run: every test imports what only this kit adds.
- Fix from implementation review 45, F1 (D7's third case; the owner's choice not to
  stop the handler is in design.md, D7): an `Attempt` carries its `lease_until`;
  `RequestReplay.renew` answers the lease's new end or `None`; `RequestReplay.now()`
  added. A `Renewal` that finds its lease lost logs one error naming the request and
  stops renewing. 6.1 and 7.1 name SQLite authorities' `RECORDED` routes holding a
  write transaction near the lease period. Library integration: `tools/request-replay`
  `make test` (67 unit, 77 integration passed); `kit/authenticated-requests` `make
  test`, 146 passed, among them
  `test_a_recorded_handler_whose_renewals_all_fail_loses_its_lease_while_it_runs`.
  `change-workflow run test-before` at `01b2f4434`: the three loss tests fail there.
  `change-workflow run pre-commit` at `01b2f4434`: passed (`make test` in 470.9 s).

## 5. Space-freeing migrations in `kit/schema-migrations`

Delivers a migration's declaration that it frees space, and the migrate command's
`VACUUM` after a chain that applied one (D9; deployment-state "A migration that frees
space is followed by compaction"). Touches `kit/schema-migrations`
(`src/market_schema_migrations/engine.py`, `sqlite.py`, the command's entry, tests).

- [x] 5.1 Let a `Migration` declare that it frees space, and have the migrate command
      run `VACUUM` on a SQLite connection after the chain, outside any transaction, when
      a migration so declared was applied in that run; the SQLAlchemy adapter on a
      non-SQLite dialect does nothing. Verify by library integration tests: a chain
      dropping a populated table leaves a smaller file; a chain with no such migration
      does not vacuum.
      `Migration(..., frees_space=True)`. Applying one records an owed compaction
      (`MigrationConnection.owe_compaction`; SQLite's header `user_version`, used by no
      service otherwise); every `migrate` run performs an owed compaction after its
      last migration (`compact`), so a failed one (`CompactionFailed`) is performed by
      the next run (rationale: design.md, D9). The SQLAlchemy adapter restores the
      driver's isolation level and owes nothing on other dialects;
      `MigrateReport.compacted`. Library integration
      `kit/schema-migrations/tests/integration/test_compaction.py`, both adapters:
      each case the task names, a failed compaction performed next run, isolation
      unchanged; unit `tests/unit/test_sqlalchemy_compaction.py`; passed.
      `test-before`: every `test_compaction.py` test failed on `frees_space`.
- [x] 5.2 Keep the check mode read-only: `--check` lists the pending space-freeing
      migration and neither drops nor compacts (deployment-state "An operator previews
      the upgrade"). Verify by a library integration test.
      Unchanged: the check runs no migration. Library integration
      `test_compaction.py`, the file byte-for-byte unchanged; passed.
- [x] 5.3 Verify the section: `kit/schema-migrations` unit and integration suites.
      End-to-end: none — no chain declares such a migration until sections 7 and 10.
      `make -C kit/schema-migrations test`: 79 passed (unit and library integration).
      End-to-end confirmed: none.

Notes (section 5):

- `arkhai-kit-schema-migrations` is bumped 0.1.0 to 0.2.0; dependents' `>=0.1.0`
  bounds unchanged.
- A command reports `compacted` only if its section adds it. `VACUUM` needs free space
  of about the database's remaining size.
- For section 6, a premise to settle: the registry runs SQLite and migrates through
  Alembic, not this engine, so 6.3's revision dropping `publisher_replay_reservations`
  compacts nothing as planned. Section 6 decides whether `registry-migrate` compacts
  after Alembic, or returns the question to the owner.

## 5a. The version 3 profile amended, and evidence records, in `kit/identity`

Amends the profile and adds the evidence records, their verifiers and the version 3
capture seam (D2, D11's codes, D13, D21, D22, D23; marketplace-identity "Body-bound
authenticated request and response version", "A signed message retained as evidence
verifies offline as a record"). Touches `kit/identity`
(`src/market_identity/http_profile.py`, `wire.py`, `capture.py`, a new evidence module,
`__init__.py`, `tests/unit/`). `arkhai-kit-identity` 0.6.0 is unreleased and already
bumped against `dev` by 2.6, so this section bumps nothing.

- [x] 5a.1 Rename the tags to `arkhai.market-request-signature.v3` and
      `arkhai.market-response-signature.v3`. Add `admission_unavailable` to the wire
      names beside the other refusal codes (D2, D7, D13). Regenerate the version 3
      vectors. Verify by `tests/unit/test_wire.py` holding the exports to the delta's set,
      and the vector tests.
      `wire.REQUEST_PROFILE`/`RESPONSE_PROFILE` renamed;
      `RefusalCode.ADMISSION_UNAVAILABLE`. `tests/unit/vectors/market_v3.json`
      regenerated (a regression pin), gaining `targetless_request_headers` and
      `targetless_response_headers`. Unit: `test_wire.py` (exports, tags, the seven
      codes) and the vector tests in `test_http_profile.py`, both schemes; passed.
- [x] 5a.2 Accept one spelling of everything the profile signs (D2):
      - the covered components in the profile's order;
      - the signature parameters in the order `created`, `keyid`, `tag`;
      - `Market-Audience` equal to its canonical list serialization;
      - one `sha-256` member in `Content-Digest`, in canonical form.

      Refuse any other spelling as malformed. Verify by unit tests under both schemes:
      a request whose parameters, components, audience spacing or digest members are
      spelled otherwise refused, though its RFC 9421 signature verifies
      (marketplace-identity "A request signs its parameters in another order").
      `_select` compares components and parameters as ordered tuples; `_audience` and
      `_require_canonical_digest` compare the field with its re-serialization, on
      requests and responses; a principal in `keyid` or the audience must be written
      as `principal_text` writes it (an upper-case EIP-191 address is malformed).
      Unit, `test_http_profile.py`, both schemes: each misspelling, request and
      response, re-signed by `http-message-signatures`' own signer and verified by
      the library's verifier as a test oracle, then refused as malformed; passed.
- [x] 5a.3 Send `Market-Resource` only for an operation with a target (D2, D11). A
      request with no resource omits the field and its component. A response to it omits
      `"market-resource";req`, so each of request and response has two coverage lists.
      `RequestBinding`, `MarketRequest` and `stated_request_binding` carry an absent
      resource as absent, not as an empty string. The request hash tells absent from
      present. Verify by unit tests under both schemes:
      - a targetless request and its response sign and verify;
      - adding or removing the field after signing fails;
      - a response bound with the other coverage list fails.

      `RequestBinding.resource` is `str | None` (default `None`, a present one
      non-empty); verification picks the coverage list by whether the request carries
      the field; `stated_request_binding` needs only `Market-Operation` and
      `Market-Request-ID`; the hash frames `("absent",)` or `("present", resource)`.
      Unit, `test_http_profile.py`, both schemes: the cases above, the targetless
      vectors, the hash telling absent from a resource named `"absent"`, an empty
      resource refused; passed.
- [x] 5a.4 Add the evidence records (D21, D13). The request record holds `protocol`,
      `principal` as one string, `role`, `method`, `operation`, `resource` only when the
      request carried one, `request_id`, `timestamp`, `origin`, `audience` as strings,
      and `proof` as the signature value. The response record holds `protocol`,
      `principal`, `status`, `timestamp`, `proof`, and the answered request's `method`,
      `operation`, `resource` where present and `request_id`.
      - Neither keeps a digest or a header.
      - Signing and verifying produce the record, so no caller builds one.
      - A delivery bound by `@target-uri` produces none (design review 61 F3).
      - The field names are wire names exported with the rest.

      Verify by unit tests under both schemes:
      - the record from signing equals the record from verifying;
      - a record survives a JSON round trip;
      - a targetless request's record has no `resource` key.

      `market_identity.records`: `RequestRecord`, `ResponseRecord` (strict, frozen;
      principals written as `keyid` writes them; `proof` in its scheme's canonical
      encoding, as `SignatureProof` writes it; a `None` resource reads as absent and is
      left out when serialized; a response record's answered-request values are
      bounded only by what a header carries, since a refusal of an unverified request
      binds its stated values). `wire.RecordField` names their keys.
      `sign_market_request`/`sign_market_response` return `SignedRequest`/
      `SignedResponse` (`headers`, `record`); `VerifiedRequest` gains `proof` and
      `record`; `ResponseVerification` gains `record`; a `@target-uri` delivery has
      `record=None`. Unit, both schemes, targeted and targetless: `test_records.py`
      (the three cases, no digest or header key, a record holding what no signature
      carries refused), `test_http_profile.py` (a refusal over a 200-character stated
      operation, a delivery with no record), `test_wire.py`; passed.
- [x] 5a.5 Add the two evidence verifiers (D22). The request verifier takes a record,
      the body, the trusted principals, and the expected role, operation and resource.
      The response verifier takes the same but no role (design review 61 F4).
      - Each reads a version 3 record or a stored version 2 envelope by its `protocol`.
      - Each rebuilds the signature base, computes the digest from the body, checks the
        proof and the principal, and applies no freshness and no audience check.
      - Each returns one view: principal, timestamp, operation, resource, request ID,
        and the role or the status.
      - A version 2 response's signed role is not checked.

      Capture a version 2 request vector beside 2.5's response vector. Verify by unit
      tests under both schemes (marketplace-identity "A buyer verifies a seller's
      publication long after it was signed", "A retained record is altered", "A version
      2 record and a version 3 record are verified alike", "An end acknowledgement's
      response is verified without a role", "Version 2 evidence is verified"):
      - sign, record, store as JSON and verify days later with no freshness;
      - every altered field and an altered body fail;
      - the version 2 request and response vectors verify through the same verifiers
        into the same view.

      `market_identity.evidence`: `verify_request_evidence(retained, body=, trusted=,
      expected_role=, expected_operation=, expected_resource=)` and
      `verify_response_evidence` (no role), answering
      `RequestEvidenceVerification`/`ResponseEvidenceVerification` with a
      `RequestEvidence`/`ResponseEvidence` view (no `method`, as D22 lists). A version
      3 record is verified by rebuilding its headers and running the profile's own
      verifier without freshness, through the profile's private
      `_rebuild_request_headers`, `_rebuild_response_headers`, `_record_binding` and
      `_check_market_response` (`verify_market_response` less the skew), imported by
      the evidence module alone; a version 2 envelope through its canonical bytes and
      body hash. `expected_resource` defaults to unchecked, `None` expects none; a
      version 2 empty resource reads as `None`. Captured
      `tests/unit/vectors/market_request_v2.json` and
      `market_request_v2_targetless.json` (version 2 signing, conftest's keys). Unit,
      `test_evidence.py`, both schemes: the listed cases (each altered field of either
      record failing, another principal as `invalid_proof`), an end acknowledgement
      verified by the seller alone, untrusted principals, unmet expectations, unknown
      protocols and malformed records refused, version 2 views equal to their
      envelopes' values; passed. 2.5's `test_v2_evidence.py` still passes.
- [x] 5a.6 Carry records in the client-side capture seam (D23). `CapturedEnvelope` holds a
      version 3 record, its body and the expected principals. The version 2 form stays
      until section 15 removes version 2 signing, since clients move section by section.
      `capture_envelope` checks the body against the record's digest. Verify by unit tests:
      a captured version 3 response and request whose records verify through 5a.5; a body
      differing from the signed one refused before the sink runs.
      `capture_envelope(sink, envelope=<record>, raw_body=, verified_at=,
      expected_principals=)` verifies the record against the body and principals
      through 5a.5 before the sink runs (a record keeps no digest, so the check is its
      own verification) and hands the sink a `CapturedEnvelope` whose `envelope` is the
      record and whose `headers` are empty; a record given headers is refused; the
      version 2 form and the positional fields are unchanged. Unit, `test_capture.py`,
      both schemes: the listed cases, another principal set refused unsunk, headers
      refused; passed.
- [x] 5a.7 Add a producer fixture to `kit/identity`'s `src/`: signed version 3 requests
      and responses, and their records under both schemes. Later sections' consumer tests
      draw their messages from it (`contract-fixtures.md`, "Signed protocol messages come
      from the producer's fixture"; section 2's notes). Verify by a unit test that every
      fixture message verifies and every record verifies through 5a.5.
      `market_identity.fixtures.messages`: `build_signed_request`,
      `build_signed_response`, `build_market_request`, `development_signer`,
      `development_authority`, `validate_request_record`, `validate_response_record`;
      keys derived by SHA-256 from fixed labels, so no key literal is committed. Unit,
      `test_fixtures.py`, both schemes, targeted and targetless: every message verifying
      live and as evidence from its JSON, the validators, the signers distinct and
      deterministic; passed.
- [x] 5a.8 Verify the section: `make -C kit/identity test` (unit); `make
      check-architecture`; `make check-packaging`.
      End-to-end: none — no authority speaks version 3 until section 16.
      `make -C kit/identity test`: 477 passed (unit). `make -C
      kit/authenticated-requests test` against the rebuilt wheel: 146 passed (unit
      and library integration). `make check-architecture`: passed. `make
      check-packaging`: passed. End-to-end confirmed: none.

Notes (section 5a):

- Correction (plan amended again 2026-11-27; D21, D25): section 5d adds `query` to the
  request record 5a.4 defined (`?` where the request had none) and regenerates 5a.7's
  fixture with a queried request.
- Outside the plan: `kit/authenticated-requests` was adapted only so its suite passes
  (reads `.headers` from `sign_market_response`; a route resource `""` treated as none
  by `or None` in `AdmissionCore.verify` and `admit`; tests send `resource=None` and
  the renamed tag). 5c.2 replaced the stopgap with a route's targetless declaration,
  so a targetless route's `operation_mismatch` body names its resource `null`, proven
  by 5c.2's tests.
- `VerificationCode` moved to `market_identity.codes`, re-exported from
  `market_identity.verification` and the package, since the capture seam verifies
  through the evidence verifiers and `verification.py` imports the capture seam (an
  import cycle otherwise).
- `test-before` at `f4af51435` on `tests/unit/test_http_profile.py`: 143 failed, 23
  passed, mostly on `sign_market_request(...).headers`, which the base lacks (less
  than a behavioural failure); the other new test files fail at collection there.
- Two fresh-context checks' findings were fixed; their outcomes are the behaviour
  above.

## 5b. The replay component concludes an ended attempt

Makes an exact retry conclude an ended `RECORDED` attempt by a write before it is told
the outcome is unknown, so that answer cannot overtake a transaction the attempt still
holds (D7, design review 61 F1; marketplace-identity "Each route declares how an exact
retry is resolved"). Touches `tools/request-replay` (`store.py`, `guard.py`,
`sqlite_store.py`, `sqlalchemy_store.py`, `tests/support.py`, `tests/rules.py`,
`tests/integration/`). The component is new in this change, so nothing is bumped.

- [x] 5b.1 Add the concluding step to the store contract and both stores. One
      conditional write marks a `RECORDED` row concluded where it has no outcome and its
      lease has ended. It keeps the row's owner, so the attempt's own later `complete`
      still records its outcome. `RequestReplay.admit` answers `OutcomeUnknown` only when
      that write applied, or the row was already concluded, and never from a read. A store
      refusing or timing out on any step surfaces as one distinct store-unavailable
      failure, which the kit maps to its 503. Verify by new rule cases in `tests/rules.py`,
      as unit tests against the in-memory double and library integration on both stores:
      - a retry after the lease ends concludes the attempt and is `OutcomeUnknown`;
      - the attempt's later `complete` records, and a later retry receives the outcome;
      - a renewal after conclusion revives nothing;
      - a store refusing the concluding write surfaces store-unavailable.

      `ReplayStore.conclude` (taking the retry's `Entry` since review 71 F1, 5b's
      notes): one transaction clearing a live `RECORDED` row's lease end where it has
      no outcome and its lease has ended, keeping the owner, then reading the row. A
      concluded row is no lease end, an owner, no outcome — a shape no other row has,
      so no column. `SqliteReplayStore` runs it under `BEGIN IMMEDIATE`;
      `SqlAlchemyReplayStore` as an `UPDATE` then a read in one transaction, the update
      taking SQLite's write lock even when it matches nothing. `RequestReplay._resolve`
      answers such a row only from `conclude`'s row: `Answered` if recorded meanwhile,
      `OutcomeUnknown` only if concluded (`Row.concluded`), `Expired` if gone, else
      `InProgress`. `StoreUnavailable` (exported) is raised, chained, for any failure
      of any store step in `admit`, `renew`, `complete` and `sweep`. Rule cases, unit
      on the double (which gains `conclude`) and library integration on both stores
      over real SQLite files: the first three cases, and an outcome recorded between
      the retry's read and its concluding write answered `Answered`; passed. Unit,
      `tests/unit/test_store_failures.py` (an adapter failing the named step): a
      refused concluding write, and every other step, surfacing `StoreUnavailable`
      chained; passed. The refused concluding write is unit only, the adapter raising
      before any store is reached; a real lock refusing it is 5b.2's SQLAlchemy cases.
- [x] 5b.2 Prove the ordering against a real database. Library integration on both
      stores over one SQLite file the "handler" also writes. The handler holds its own
      write transaction past its lease; its exact retry is not answered `OutcomeUnknown`
      while that transaction is open. It is answered store-unavailable, or waits, as the
      store's lock handling gives. After the handler commits, the retry concludes the
      attempt. A read then shows the handler's write, and a replacement write is not
      overwritten. Cover the SQLAlchemy store's retry older than the skew, which read
      plainly before (D7's 61 F1 note).
      Library integration, `tests/integration/test_conclusion_order.py`, both stores,
      no busy timeout, a retry within the skew and one older: the handler holds `BEGIN
      IMMEDIATE` and an insert past the lease; the retry raises `StoreUnavailable`,
      the lease end untouched; after the commit the retry is `OutcomeUnknown`, a read
      shows the write, the replacement stands after the late `complete`, and a later
      retry receives the outcome; passed (4 cases). The lock is met by the claim within
      the skew, the `sqlite3` store's `get` older than it, and only on the SQLAlchemy
      store older than the skew by the concluding write itself after a plain read. A
      second test: a concluded attempt's older retry refused while a transaction holds
      the lock, then `OutcomeUnknown`; passed (2 cases). `change-workflow run
      test-before` at `f4af51435` (scratch copy, deleted): only the SQLAlchemy store's
      older retry fails there, answered `OutcomeUnknown` from the read (`DID NOT
      RAISE`).
- [x] 5b.3 Verify the section: `make test-request-replay` (unit and library
      integration).
      End-to-end: none — nothing deployed uses it until section 16.
      `make test-request-replay`: mypy strict clean; 73 unit and 91
      library-integration tests passed. `make -C kit/authenticated-requests test`
      against the rebuilt wheel: 146 passed. End-to-end confirmed: none.

Notes (section 5b):

- Documented in the package README (admission table, stores section) and the renewal
  module's docstring and loss log: a retry concludes the attempt before
  `OutcomeUnknown`, and a handler holding its own SQLite database's write lock loses
  its lease but keeps the guarantee. The section also changed the README,
  `renewal.py`, `__init__.py` and `tests/unit/`, which its "Touches" line omits.
- The ordering holds on SQLite alone, where the concluding write waits for the one
  write lock; on PostgreSQL a handler's transaction on its own tables does not conflict
  with the replay row. The owner's direction in the triage of review 71: the delta
  requirement "Each route declares how an exact retry is resolved" is narrowed to
  promise the conclusion's order only where the replay store is on the authority's own
  SQLite database, PostgreSQL getting no such order; D7 records it.
- `RequestReplay._step` maps every exception a store step raises to
  `StoreUnavailable`, a store's own defect included, as the delta's "a failure of the
  authority's replay store" reads; the caller retries the same request.
- Declined from the fresh-context check: `MagicMock(wraps=...)` in place of the test
  adapters; the package interleaves and refuses steps through small adapters
  (`CompetingFirst`, `VanishingConflicts`), as `concurrency-tests.md` admits.
- Fix from implementation review 71 F1 (triage of round 2): `conclude` took only the
  key, so a retry whose row expired and was claimed by another request was answered
  that request's outcome, or in progress. `ReplayStore.conclude` now takes the retry's
  `Entry`; both stores condition the update on its hash and origin and answer `None`
  for another request's row (`store.same_request`), and the guard rechecks the
  returned row, so the retry is `Expired`; the double and the README follow. Rule
  cases, unit on the double and library integration on both stores: a retry meeting a
  replacement recorded or still running is `Expired`, the replacement's row untouched;
  `conclude` called directly after the replacement's lease ended answers `None`. A
  unit case proves the guard's recheck.
  Evidence: `make test-request-replay` — mypy strict clean; 77 unit and 97
  library-integration tests passed. `make -C kit/authenticated-requests test` against
  the rebuilt wheel: 199 passed. `change-workflow run test-before` at `528a5a945`
  over `tests/rules.py`, `tests/support.py` and `tests/integration/test_store_rules.py`:
  6 failed, 44 passed (the two retry cases on both stores, and the direct `conclude`
  case). A scratch mutation confirmed each half proven alone (guard recheck: the unit
  case; stores' identity check: the direct case on both stores).
  End-to-end: none — nothing deployed uses it until section 16.
  `change-workflow run pre-commit`: `after-functional-change at 528a5a945: passed,
  exit 0`; `pre-commit-functional at 528a5a945: passed, exit 0`; `pre-commit at
  528a5a945: passed, exit 0`. Its fresh-context check found no correctness defect;
  its wording findings were fixed.

## 5c. The admission core amended

Answers a failed admission with a signed 503, concludes an ended attempt through 5b, and
checks a targetless operation's absent resource. It also hands records to evidence
capture (D3, D7, D11, D13, D23; marketplace-identity "The replay store fails while a
request is admitted", "A retry arrives while the handler holds the authority's
database", "A recorded route's store refuses every renewal while its handler runs", "A
request for an operation with no target states a resource"). Touches
`kit/authenticated-requests/src/market_authenticated_requests/` (`core.py`, the two
forms, the route table and `RouteAdmission`, and `__init__.py`) and its tests. The kit
is new in this change, so nothing is bumped.

- [x] 5c.1 Answer a replay-store failure to reserve, resolve or conclude a request with
      a signed 503 whose body code is `admission_unavailable`, on either route kind, with
      nothing dispatched. Keep the signed 500 for a route raising after admission alone
      (D3, D7). Verify by library integration tests in both forms and schemes, over both
      stores where the case names a store:
      - a reservation the store refuses answered the 503, not the 500;
      - a store refusing every renewal and then every write: the retry answered the 503,
        the loss logged at error naming the request, then the outcome recorded once the
        store accepts writes and a later retry receiving it;
      - a `RECORDED` handler holding the database's write lock past its lease: its retry
        not answered `exact_retry_outcome_unknown` before the handler commits, then a
        read showing the write and a replacement write not overwritten.

      `AdmissionCore.admit` catches only `StoreUnavailable`, answering a signed 503
      `{"code": "admission_unavailable", "detail": ADMISSION_UNAVAILABLE_DETAIL}`,
      logged at error, nothing dispatched; any other error while admitting (trust or
      signer raising) is a signed 500 through `fail_unadmitted` in either form.
      Library integration, `tests/integration/test_answers.py`, both forms and schemes:
      the listed cases on `RECORDED` and `RERUN` routes (the loss logged once over the
      whole attempt, one dispatch); the lock case over the `sqlite3` and SQLAlchemy
      stores, no busy timeout, a `POST /hold` handler holding `BEGIN IMMEDIATE` past
      its lease — its retry the 503, then after the commit 409
      `exact_retry_outcome_unknown`, a replacement 200 standing; passed. The last two
      run within the skew (the store met at its claim) and older than it (the
      concluding write; on the SQLAlchemy store after a plain read, design review 61
      F1's case, confirmed from the logged tracebacks). The existing renewal-loss test
      (renewal refused, writes accepted) still answers outcome-unknown, D7's
      whole-lease outage case. A trust raising while admitting: a signed 500, nothing
      dispatched, both forms; passed.
- [x] 5c.2 Let a route declare that its operation has no target (D2, D11). In either form,
      a request stating a resource for such a route, or stating none for a route with a
      target, is answered a signed 400 `operation_mismatch`. A targetless route's answers
      bind no resource. Verify by library integration tests in both forms: the delta's
      scenario, the reverse case, and a targetless request admitted and answered signed.
      `RouteBinding.resource` is `str | None`, `None` for no target (`""` refused at
      declaration); a `RouteAdmission` given no `resource=` declares no target;
      `fixed_resource` takes its value. `admit` compares stated operation and resource
      with the route's; the mismatch body names `null` for the side with none.
      `ResourceUnbound` applies only to a route with a target; a targetless route
      refuses a bad body in its handler. Library integration, `test_admission.py`,
      both forms and schemes: the three cases on the toy's `POST /items` (targetless)
      and `POST /items/{item}/set`, each mismatch naming `null`; passed. Unit,
      `tests/unit/test_routes.py`: `""` and `fixed_resource("")` refused at
      declaration; passed. The toy's time route is now targetless; its body-resource
      cases moved to `POST /claims`.
- [x] 5c.3 Hand records to evidence capture (D23):
      - the admission (`Admitted`) carries the verified request's record and body bytes,
        for a handler that keeps the request before it answers;
      - `SignedOutcome` carries the request's and the response's records with both
        bodies, in place of the response's raw headers.

      Verify by library integration tests in both forms: a dependency-form handler and a
      middleware-form handler each reading the admission's record; the hook's records
      verifying through `kit/identity`'s evidence verifiers with the authority's and the
      caller's principals.
      `AdmissionCore.verify` answers `Verified(request, body)`, taken by `admit`,
      `refuse_unserved` and `refuse_unbound`; `Admitted` gains `record` and `body`;
      `SignedOutcome` is `request`, `request_body`, `response`, `response_body`, its
      status in the response record. Library integration, both forms and schemes:
      `test_admission.py` (the publish handler's kept record verifying from JSON) and
      `test_answers.py` (each hooked outcome's two records); passed.
- [x] 5c.4 Verify the section: `make -C kit/authenticated-requests test` (unit and
      library integration) against 5a's and 5b's builds; `make check-architecture`.
      End-to-end: none — no authority composes the core until section 6.
      `make -C kit/authenticated-requests test` against the rebuilt identity and
      replay wheels: 27 unit and 172 library-integration tests passed. `make
      check-architecture`: passed. End-to-end confirmed: none.

Notes (section 5c):

- Correction (plan amended again 2026-11-27): section 5e builds on 5c.2's targetless
  declaration for the public operation, which has no target (D24, D28).
- `change-workflow run test-before` at the round's base `f4af51435` shows nothing (the
  kit fails against the new identity wheel throughout). At `--at dc3dc1003`:
  `test_answers.py` fails at collection (`ADMISSION_UNAVAILABLE_DETAIL`);
  `test_admission.py` 24 failed, 66 passed, the new cases on 404 (the base's toy lacks
  `/items` and `/claims`); the reverse mismatch passes there, 5a having made an absent
  stated resource differ. 5b's test-before shows the ordering defect at the component.
- Two fresh-context checks' findings were fixed, among them the middleware form's
  unsigned answer to a non-store admission error (now the signed 500, tested).

## 5d. Query coverage and the public request in `kit/identity`

Covers `@query` in the profile, the request record and the request hash, and adds the
one query encoding and the public request builder (D2, D21, D24, D25, D28;
marketplace-identity "Body-bound authenticated request and response version", its
`@query` sentences and "A read's query is changed in transit"; "A signed message
retained as evidence verifies offline as a record"; "A public operation is answered
signed without request authentication"). Touches `kit/identity/src/market_identity/`
(`http_profile.py`, `records.py`, `wire.py`, `evidence.py`, `fixtures/`,
`__init__.py`) and its unit tests. `arkhai-kit-identity` is already at 0.6.0 against
`dev` (2.6), so nothing is bumped. `kit/authenticated-requests`' suite must still pass
against this build: a verification given no query reads `?` until 5e passes the raw
one.

- [x] 5d.1 Cover `@query` (D2, D25). `sign_market_request` takes the request's encoded
      query string and signs it as `@query`, the string with its leading `?`, or `?`
      alone where there is none. It sits second in both request coverage lists, after
      `@method`, and the delivery shape (D10a) covers it too. `verify_market_request`
      takes the raw query string the authority received and verifies against it,
      never a re-encoding. `VerifiedRequest.request_hash` frames the query. The response
      coverage is unchanged. Verify by unit tests, `test_http_profile.py`:
      - a request signed for `?limit=50&offset=0&status=open` verifies against that
        raw string;
      - the same request verified against `?limit=50&offset=0&status=closed` fails as
        an invalid proof (the delta's "A read's query is changed in transit");
      - a request with no query covers `?`, and verifies with no query or an empty one;
      - a query signed with `%20` fails against the same query spelled with `+`;
      - two requests differing only in their query have different request hashes;
      - 2.1's interoperability oracle, `http-message-signatures`, agrees on a base
        covering `@query`;
      - a delivery covering `@target-uri` covers its query too.

      `sign_market_request`/`verify_market_request` take `query`, the target's query
      suffix (`""` or `?…`, as `encode_query` builds it; both `""` and `?` cover `?`;
      optional, default `""`). A suffix without `?` is a `ValueError`; a received query
      outside RFC 3986's grammar is `malformed_envelope`; a delivery given a query
      beside its target URI is a `ValueError`. `VerifiedRequest.query` is the covered
      value; `request_hash` frames the query's SHA-256, since `frame_fields` caps a
      field at 4096 bytes. `tests/unit/vectors/market_v3.json` regenerated (request
      vectors changed, response vectors asserted byte-identical), gaining
      `query_request_headers` for `GET ?limit=50&offset=0&status=open`. Unit,
      `test_http_profile.py`, both schemes: each listed case, an uncovered `@query`
      malformed, an over-long query hashing, out-of-grammar queries (a `#` among them)
      refused; passed.
- [x] 5d.2 Carry `query` in the request record (D21, D25). `RequestRecord.query` is
      required, `?` where the request had no query. Its wire name is `RecordField`'s,
      and the evidence verifier rebuilds the signature base with it. A version 2 record
      is unaffected. Regenerate 5a.7's producer fixture with a request carrying a query.
      Verify by unit tests, `test_records.py`, `test_evidence.py`, `test_wire.py`,
      `test_fixtures.py`:
      - a record round trip under both schemes, with a non-empty query and with `?`;
      - a record whose query is altered refused by the request evidence verifier;
      - a publish record with `query` `?` verifying;
      - the version 2 evidence vectors still verifying;
      - the record's fields held to `RecordField`.

      `RecordField.QUERY` sits after `method`, so a record serializes in the design's
      order; `RequestRecord.query` holds only a covered value (`?…`, never `""`).
      `build_signed_request` takes `query` (opt-in; the default POST has none), which
      `FixtureRequest.query` carries for the consumer's path; `READ_QUERY` gives a
      read's query; `validate_response_record` refuses `query`. Unit, both schemes,
      the four files: each listed case, the JSON order, empty, unprefixed, spaced,
      bad-escape and missing queries refused, an altered query as `invalid_proof`,
      every fixture request with and without a query verifying; passed.
- [x] 5d.3 Add the one query encoding (D25). One `kit/identity` function encodes an
      ordered sequence of query items into the exact string a typed client signs and
      sends: RFC 3986 percent-encoding with spaces as `%20`, repeated keys kept in their
      given order, with the leading `?` added only for a non-empty query. Typed clients
      build both the signed value and the request URL from it, never through `httpx`'s
      `params=`. Verify by unit tests:
      - the encoding is deterministic for a given item sequence;
      - repeated keys and reserved characters encode as stated;
      - a URL built from the encoded string and sent through `httpx`'s mock transport
        arrives with a byte-identical query, so the authority verifies what was signed.

      `encode_query(items)` in `http_profile.py`: `urllib.parse.quote(…, safe="")` on
      each key and value of `(str, str)` pairs (a typed client converts its integers).
      `httpx` joins `kit/identity`'s dev group (relocked). Unit,
      `test_http_profile.py`: the listed cases, empty for no items, `+`, `~` and
      non-ASCII; passed.
- [x] 5d.4 Add the public request builder and the public-shape check (D24, D28). The
      builder takes the method and operation, a targetless operation stating no resource,
      and returns the headers — `Market-Operation` and a fresh 128-bit
      `Market-Request-ID`, nothing else the profile adds — with the `RequestBinding`
      its answer is verified against through `verify_market_response`. The check tells an
      authority whether a request is public-shaped: it states a request identity and
      carries no `Signature` or `Signature-Input` field. Verify by unit tests:
      - the builder's headers carry no `Signature`, `Signature-Input`, `Market-Audience`,
        `Market-Request-Origin` or `Content-Digest`, and two builds differ in their
        request ID;
      - a response signed over the binding verifies, and one signed over another
        request ID fails (registry-discovery "A replayed descriptor is offered to a
        bootstrap", at its unit);
      - the check holds for the builder's request and fails for a signed one, or for one
        missing `Market-Operation` or `Market-Request-ID`.

      `build_public_request(method=, operation=)` answers `PublicRequest(headers,
      binding)`, its request ID `secrets.token_hex(16)`; `is_public_request(headers)`
      reads fields case-insensitively and checks presence only (whether the stated
      values can be signed over is `stated_request_binding`'s). Unit,
      `test_http_profile.py`: each listed case, the binding equal to
      `stated_request_binding`'s, lower-cased names, either signature field alone;
      passed (corrected by review 92 F1, below).
- [x] 5d.5 Verify the section: `make -C kit/identity test` (unit); `make -C
      kit/authenticated-requests test` against this build, still passing; `make
      check-architecture`.
      End-to-end: none — no authority composes the core until section 6.
      `make -C kit/identity test`: 538 passed (unit). `make -C
      kit/authenticated-requests test` against the rebuilt identity wheel: 199 passed
      (unit and library integration), its verification covering `?`. `make
      check-architecture`: passed. End-to-end confirmed: none.

Notes (section 5d):

- Corrected by implementation review 92 F1 (triage of round 3, recorded in 5e's
  notes): 5d.4's check tested only the signature fields, short of the delta's public
  request; `is_public_request` is now the strict shape, and the fallback's rule is
  `carries_signature_fields`.
- A typed client signs and sends `encode_query(items)` appended to its path, never
  `params=`; a public request's answer verifies through
  `verify_market_response(request=public.binding, …)`.
- `change-workflow run test-before` for `test_evidence.py` at the round's base
  (`2744f8d1c`): 34 failed, 24 passed, each on a `TypeError` (the base's
  `sign_market_request` takes no `query`: the API is new more than a behavioural
  failure); `test_http_profile.py` fails at collection, importing `encode_query`.
- `query` defaulting to `""` means an authority verifying outside the core with no
  query would cover `?` while its URL carries one; every authority verifies through
  the core (D3), which passes it from 5e.
- Declined from the fresh-context check: making the fixture sign a query by default.

## 5e. The admission core: raw query, public operations and unmatched public requests

Hands the raw query to verification, adds the public route mark and answers unmatched
public requests signed (D3, D11, D24, D25; design review 85 F1; marketplace-identity "A
public operation is answered signed without request authentication" and its four
scenarios, "Each route declares how an exact retry is resolved", its inventory sentence,
and "Body-bound authenticated request and response version", the authority verifying
the raw query). Touches `kit/authenticated-requests/src/market_authenticated_requests/`
(`core.py`, `application.py`, `dependency.py`, `routes.py`, `inventory.py`,
`__init__.py`) and its tests. The kit is new in this change, so nothing is bumped.

- [x] 5e.1 Hand the raw query to verification in both forms (D25). Each form reads the
      ASGI scope's `query_string` and passes it, decoded as received, to
      `verify_market_request`; the reservation keys on 5d.1's request hash. Verify by
      library integration tests in both forms and schemes:
      - a read whose query was altered after signing refused as an invalid proof, signed
        over its stated identity, nothing dispatched;
      - an exact retry with the same query resolved as its route declares;
      - a request ID reused with a changed query refused as changed reuse.

      `received_query(scope)` (`application.py`, not exported) answers `?` and the
      `query_string` decoded as Latin-1, so a byte no query may hold fails as
      malformed, or `""`; `AdmissionCore.verify` requires `query=`, passed by the
      wrapper, `RouteAdmission` and the unmatched-request fallback. Library
      integration, `test_admission.py`, both forms and schemes: the listed cases on a
      read and on recorded and re-run writes (the same read with its signed query
      served), a reuse dropping the query also changed reuse, a raw `\xe9` query byte
      (through the ASGI scope) a signed 401 `Malformed request proof`; passed.
- [x] 5e.2 Add the public route mark (D3, D24). A route admission declares a public
      operation: its operation, and no target. The core answers its request with the
      version 3 response signed over the stated binding, through the route's handler, and
      reserves nothing. A request to it carrying signature fields is refused as
      malformed, signed over its stated identity. One stating another operation, or a
      resource, is answered `operation_mismatch`. The route inventory accepts the public
      mark beside a declaration and the unauthenticated mark. Verify by library
      integration tests in both forms (marketplace-identity "A client reads a public
      operation knowing no principal", "A public operation's request is signed"):
      - a public read answered 200 signed, verifying through 5d.4's binding, with no
        replay row written;
      - a signed request to it refused as malformed;
      - another operation, or a stated resource, answered `operation_mismatch`.

      Add a unit test, `test_inventory.py`: a public-marked route passes the inventory,
      and a route with no mark still fails it naming the route.

      The mark is `PublicBinding(operation)` (`routes.py`), returned by a
      middleware-form table's `resolve` and covered by its `declares`, and
      `PublicAdmission(core, operation=)` (`dependency.py`) in the dependency form; the
      handler receives `PublicAdmitted(binding)`. `AdmissionCore.admit_public` refuses
      a request not of the public shape with a signed 400 over its stated identity,
      answers `operation_mismatch` over the route's operation and the stated request
      ID, and answers a request stating no identity unsigned; `finish_public` signs the
      answer over the binding, `fail_public` a 500; neither reserves, records, nor calls
      the signed-outcome hook. Library integration, `test_public.py`, both forms (the
      caller's scheme varies only the signed-request case): the listed cases (no
      hooked outcome either), either signature field alone a signed 400, no identity
      unsigned, a raising handler a signed 500 with the error logged. Unit:
      `test_inventory.py` (the listed cases in either form, a public route outside the
      core's wrapper refusing to serve), `test_routes.py` (an empty public operation
      refused); passed.
- [x] 5e.3 Answer unmatched public requests (D3, D11, design review 85 F1). The fallback
      answers an unmatched request that states a request identity and carries no
      signature field with the signed 404, or 405 with `Allow`, `operation_not_served`,
      over its stated identity and unverified. One carrying signature fields is verified
      first, as now. Verify by library integration tests in both forms
      (marketplace-identity "A public request names a path no route serves", "A public
      request uses a method its path does not serve"):
      - a public-shaped request on a mistyped path answered a signed 404;
      - a public-shaped POST to a GET-only public path answered a signed 405 with
        `Allow: GET`;
      - a signed request under an unknown profile tag on an unmatched path still
        answered `unsupported_protocol` (D16);
      - a forged signature on an unmatched path still refused as an invalid proof.

      The wrapper's `_refuse_unserved`, reached from both forms' unmatched paths,
      answers a request whose identity `stated_request_binding` reads and which carries
      no signature field (`carries_signature_fields`, since 92 F1) through
      `AdmissionCore.refuse_unserved_public`, unverified; any other is verified first.
      Library integration, `test_public.py`, both forms: each listed case, every
      answer verifying over the stated identity; passed.
- [x] 5e.4 Verify the section: `make -C kit/authenticated-requests test` (unit and
      library integration) against 5d's build; `make check-architecture`.
      End-to-end: none — no authority composes the core until section 6.
      `make -C kit/authenticated-requests test` against 5d's rebuilt identity wheel:
      31 unit and 224 library-integration tests passed. `make check-architecture`:
      passed. End-to-end confirmed: none.

Notes (section 5e):

- A handler wanting the query reads it from the framework; only verification needs it
  raw, which the core reads itself. `verify_market_request`'s `query` stays optional:
  the core always passes it, and the evidence verifier passes the record's.
- `change-workflow run test-before` not run: it copies only the named file into the
  earlier commit, and 5e's tests rest on `support.py`'s new public route and query
  parameter, so it would show only their absence.
- Fix from implementation review 92 F1 (triage of round 3): one predicate,
  `is_public_request`, served both the public route and the unmatched fallback and
  checked only the signature fields, so a descriptor request carrying
  `Market-Audience`, `Market-Request-Origin` or `Content-Digest` unsigned was answered
  200. `is_public_request` is now the builder's shape (both identity fields, none of
  the five a signed request carries); `admit_public` refuses any other request stating
  an identity with the signed 400, its detail naming the five. The unmatched fallback
  keeps the delta's broader rule through the new `carries_signature_fields`
  (`kit/identity`), so review 85 F1's disposition stands; the docstrings follow. Unit,
  `test_http_profile.py`: each of the five fields defeats the public shape; only the
  two signature fields set `carries_signature_fields`. Library integration,
  `test_public.py`, both forms and schemes: audience, origin and digest each unsigned
  to the descriptor a signed 400, no replay row; each on a mistyped path still the
  signed 404.
  Evidence: `make -C kit/identity test`: 545 passed (unit). `make -C
  kit/authenticated-requests test` against the rebuilt identity wheel: 279 passed
  (31 unit, 248 library integration). `make check-architecture`: passed.
  `change-workflow run test-before --at 38ba2876a` (`TEST_BEFORE_DIST=dist-identity`)
  over `test_public.py`: 16 failed, 44 passed (the twelve matched-route cases answered
  200, the signed-request case's four on the detail now naming five fields; the
  mistyped-path cases pass, the fallback already this broad); over
  `test_http_profile.py` a collection error, `carries_signature_fields` being new.
  End-to-end: none — no authority composes the core until section 6.
  The fresh-context check found no correctness defect; its docstring and test nits
  were fixed. Declined: exporting the refusal's detail as `ROUTE_FAILURE_DETAIL` is,
  which adds to the kit's interface for a test's literal; a 405 case with an extra
  field, which runs the 404's code.
  `change-workflow run pre-commit` (local validation of tree `844658931`):
  `after-functional-change at 38ba2876a: passed, exit 0`; `pre-commit-functional at
  38ba2876a: passed, exit 0`; `pre-commit at 38ba2876a: passed, exit 0`.

## 6. The registry on the admission core

*Replanned 2026-11-27 against the reviewed design:* 6.1–6.6 were superseded before any
was started; the section stopped at 6.1, as its notes record. *Replanned again
2026-11-27* (D24–D28, design review 85): the section stopped a second time before 6.1,
and its tasks were replaced; none had started.

Moves the registry onto the core in the dependency form, with its typed client. Keeps
its publication evidence as records, serves its descriptor as a public read, signs its
query values, and answers late rotation retries (D3, D5, D6, D7, D9, D21, D23, D24, D25,
D26, D27, D28). Requirements: registry-discovery "Durable replay reservation", "Seller
publication evidence is independently verifiable", "Body-bound registry
authentication", "Filter-spec consistency", "Resource query compilation preserves
filter-spec authority", "Publisher principal rotation", "Registry self-description is
authority-authenticated"; marketplace-identity "A public operation is answered signed
without request authentication". Touches:
- `core/registry/src/core_registry/api/`: `publisher_auth.py` and every route calling
  it, `listing_routes.py`, `publisher_routes.py`, `descriptor_routes.py`,
  `filter_spec.py`, `system_routes.py`, `utils.py`, `validate_routes.py`, and
  `main.py`'s unsigned-error path;
- `core/registry/src/core_registry/`: `db/models.py`, a new Alembic revision under
  `alembic/versions/`, the migrate command, `config.py`;
- the registry chart's values and schema;
- `core/registry-client/src/registry_client/`: `auth.py`, `client.py`, `models.py`,
  `query.py`;
- `core/buyer/src/core_buyer/orchestrator.py`, where it passes the ETag;
- the VM storefront's `tests/unit/test_registry_client_contract.py`, which doubles
  the registry's wire against the installed client;
- `kit/authenticated-requests`, where its `trust` becomes a protocol (the notes'
  choices).

- [x] 6.1 Classify every authenticated registry route against D6's criterion and declare
      it, naming whether each operation has a target. Record the table in this task's
      note.
      - Listing publish, update and delete are `RECORDED`.
      - Publish, the listing and publisher collection reads, validate, the filter spec,
        health and stats have no target (D28).
      - The descriptor read is public (D24).
      - Identity rotation and retirement are `RERUN`, keyed by the rotation's nonce
        (D6, D27). Every other read follows the criterion.

      A route whose classification differs from the design's table, or a `RECORDED` route
      whose caller could not learn by reading whether its write applied, stops the
      section: it is a design question, and the change returns to design (D6, D7). The
      table names any `RECORDED` route holding a write transaction near the lease period
      or writing in more than one transaction (the plan's preamble).

      *Done:* every route is declared in the dependency form beside its handler in
      `core/registry/src/core_registry/api/`; the inventory at `install` refuses an
      undeclared, unmarked route, and the registry starts.

      | Operation | Route | Exact retry | Target | Roles |
      |---|---|---|---|---|
      | `listing.publish` | `POST /listings` | `RECORDED` | none | seller |
      | `listing.list` | `GET /listings` | `RERUN` | none | buyer, seller, service |
      | `listing.get` | `GET /listings/{listing_id}` | `RERUN` | the listing | buyer, seller, service |
      | `listing.update` | `PUT /listings/{listing_id}` | `RECORDED` | the listing | seller |
      | `listing.delete` | `DELETE /listings/{listing_id}` | `RECORDED` | the listing | seller |
      | `listing.validate` | `POST /api/v1/listings/validate-publish` | `RERUN` | none | buyer, seller, service |
      | `filter.get` | `GET /filter-spec` | `RERUN` | none | buyer, seller, service |
      | `health.read` | `GET /api/v1/system/health` | `RERUN` | none | buyer, seller, service |
      | `system.stats.read` | `GET /api/v1/system/stats` | `RERUN` | none | buyer, seller, service |
      | `publisher.list` | `GET /publishers` | `RERUN` | none | buyer, seller, service |
      | `publisher.get` | `GET /publishers/{publisher_id}` | `RERUN` | the publisher | buyer, seller, service |
      | `publisher.identity.rotate` | `POST /publishers/{publisher_id}/identity-rotations` | `RERUN`, keyed by nonce | the publisher | seller |
      | `publisher.identity.rotation.read` | `GET /publishers/{publisher_id}/identity-rotations/{nonce}` | `RERUN` | `<publisher>:<nonce>` | buyer, seller, service |
      | `publisher.identity.retire` | `POST …/identity-rotations/{nonce}/retire` | `RERUN`, keyed by nonce | `<publisher>:<nonce>` | seller |
      | `registry.descriptor.read` | `GET /.well-known/arkhai/registry-descriptor.json` | public | none | none |

      Unauthenticated: `/health`, the OpenAPI document, and the administrator routes
      (`/admin/api-keys`, `/admin/api-keys/{key_id}`, `/admin/status`, `/admin/time`),
      which take the shared administrator key. Matches D6's table, no difference.
      `listing.validate` writes nothing, so needs no outcome, but as a non-GET `RERUN`
      route has a double-dispatch case (6.7). Each `RECORDED` route writes in one
      transaction committed at its end, calls no other service, holds no write
      transaction near the 30 s lease, and its caller learns by `listing.get` whether
      the write applied.
- [x] 6.2 Authenticate every route through the core's dependency form. Its store is bound
      to the registry's database through the SQLAlchemy store, on an engine of its own
      (the notes' choices). Its trust admits any verified principal, the routes checking
      ownership, so the kit's `trust` parameter becomes a protocol. Remove
      `publisher_auth.py`'s own reservation, caching and completion. Verify by
      application integration tests through the typed client (registry-discovery
      scenarios):
      - a delayed retry of a publish after a later update answered with the recorded
        outcome, the update kept;
      - a delete retried after the listing was republished answered with the recorded
        outcome, the republished listing kept;
      - an unmatched path answered signed;
      - a request stating a resource on publish refused `operation_mismatch`.

      Re-run `kit/authenticated-requests`' suite for the trust protocol.

      *Done:* `core_registry/api/admission.py` builds `registry_core`; startup binds
      its signer and a `SqlAlchemyReplayStore` on an engine of its own
      (`admission.bind`; reason in `main.py`'s comment), and the lifespan runs
      `registry_core.sweeping()`. `main.py` serves `app = install(api, registry_core,
      unauthenticated=…)`; its unsigned-error handler is gone. `publisher_auth.py` is
      removed. The kit's `trust` is a `Trust` protocol of `allows`
      (`kit/authenticated-requests/…/core.py`). Application integration
      (`core/registry/tests/integration/test_identity_publish.py`, typed client; raw
      only on rejection paths, asserting status and signature): the four scenarios
      above (recorded 201 with the listing still `closed`; recorded 204 with the
      republished listing kept; `/listingz` a signed 404; `Market-Resource` on
      publish a signed 400, nothing written), plus a recorded 404 and a recorded
      signed 500 whose retry is not dispatched (collaborator replaced at module
      level, since the routes inject none). Library integration:
      `test_admission.py::test_a_trust_rule_admits_a_principal_no_configured_set_lists`.
      `make -C kit/authenticated-requests test`: 283 passed.
- [x] 6.3 Keep publication evidence as records (D21, D23). Publish and update store the
      seller's request record and body from the admission as `publication`, and in
      `updates` per changed field. The listing read returns both. A row retained under
      version 2 is returned as stored. `publication`, `updates`, `publisher_publication`
      and `publisher_updates` join the reserved listing fields, refused by name at
      publication (design review 61 F2). Verify by application integration tests through
      the typed client (registry-discovery "A consumer verifies a listing's commercial
      term", "A seller publishes a term named like the evidence", "A listing published
      before the cutover is read", "A seller changes status or oracle after
      publication"):
      - a publication's record, its `query` `?`, verifying through `kit/identity`'s
        request evidence verifier with the listing's publisher principals;
      - a seller term named `publication` refused by name;
      - a listing migrated from a 0.4.0 database read with its version 2 evidence intact;
      - an update adding its entry under `updates`, the publication unchanged.

      *Done:* `listing_routes.publication_evidence` keeps `{"body_base64", "request":
      <record>}` as `publication` and per field in `updates`;
      `RESERVED_LISTING_FIELDS` holds all four names. Application integration
      (`test_retained_publications.py`, typed client): the record validated by
      `validate_request_record` and verified by `verify_request_evidence` with
      `publisher_principals`, a forged body refused `invalid_proof`; an update's record
      naming its listing; each of the four names refused; a version 2 row read as
      stored (inserted as the migration leaves it; the migration is 6.4's); an update
      adding its entry, the publication unchanged.
- [x] 6.4 Add the Alembic revision, refusing to downgrade, as the evidence columns'
      revision does. It creates the replay table from 4.7's DDL, renames the evidence
      columns to `publication` and `updates`, and drops `publisher_replay_reservations`
      (D9, D21). The registry's migrate command runs `VACUUM` on SQLite after an upgrade
      that applied the drop, outside any transaction, and only then (D9). Verify by the
      registry's migration tests:
      - from its v0.3.0 baseline;
      - from a database holding the 0.4.0 table with rows and version 2 evidence: the
        file compacted, the evidence carried under the new names;
      - a rerun not compacting.

      *Done:* `alembic/versions/20261127_001_registry_replay_table.py` creates the
      table from `replay_table_statements(dialect)`, renames the columns, drops the old
      table and on SQLite marks `user_version` owed a compaction, as
      `kit/schema-migrations` does; `migrate_database` (`db/migrations.py`,
      `_compact_if_owed`) runs `VACUUM` outside any transaction and clears the mark; a
      failing `VACUUM` raises `CompactionFailed` and keeps the mark (untested here: it
      needs a held lock outlasting SQLite's busy timeout; the kit's engine proves the
      order). `registry-migrate` logs the compaction. Library integration
      (`test_migrations.py`, 23 passed): the floor fixture through both revisions equal
      to a fresh chain; a 0.4.0 database (from the floor fixture's DDL, 2,000 replay
      rows, version 2 evidence) compacted to under a quarter of its size, evidence
      renamed, table gone, snapshot equal to a fresh chain's; a rerun changing no byte;
      `--check` dropping and compacting nothing (deployment-state "An operator previews
      the upgrade"); the compaction reported.
- [x] 6.5 Serve the descriptor as a public read, and rebuild the bootstrap on it (D24,
      design review 85 F2). The route carries 5e.2's public mark.
      `bootstrap_registry_descriptor`, async and sync:
      - drops `signer` and `caller_role` and gains `allow_insecure_http`;
      - refuses a URL whose scheme is not `https`, before sending, unless opted in;
      - sends 5d.4's public request;
      - verifies the signed answer's binding and its signer against the descriptor's
        principals;
      - refuses a descriptor whose base URL is not the URL it bootstrapped from.

      `get_registry_descriptor` sends the same public request and verifies against the
      configured registries. Verify by application integration tests through the typed
      client:
      - registry-discovery "Client inspects a public registry", "Registry reads require a
        key", "Descriptor is used as a trust bootstrap" and "A descriptor claims another
        base URL";
      - "A replayed descriptor is offered to a bootstrap", by a transport that returns
        another request's signed answer;
      - marketplace-identity's public-operation scenarios through the registry's
        application: a key-less read, a signed request refused as malformed, a mistyped
        descriptor path answered a signed 404, a POST answered a signed 405 with
        `Allow: GET`.

      Add unit tests: "A bootstrap is given a plain-HTTP URL" refused naming the scheme,
      no request sent (a transport that fails if called); the async and sync signatures
      equal.

      *Done:* `descriptor_routes.py` takes `PublicAdmission(registry_core,
      operation="registry.descriptor.read")` and reads no key; both bootstraps and
      `get_registry_descriptor()` behave as stated, sending `build_public_request`
      (`registry_client/client.py`). Application integration
      (`test_registry_descriptor.py`): the typed read; both bootstraps; a foreign
      signer, another base URL and a replayed answer (`invalid_proof`) refused; the
      read served without the read key a gated registry requires (filter-spec refused
      401 beside it); two key-less typed reads, the replay table empty; signature
      fields refused 400, a mistyped path 404 and a POST 405 `Allow: GET`, each signed
      over the stated identity. Unit (`core/registry-client/tests/test_auth.py`): `http`
      and `ftp` refused naming the scheme, no request sent (sync), `http` (async);
      signature parity in `core/registry/tests/unit/test_client_parity.py`.
- [x] 6.6 Sign the registry's query values and move the filter-spec ETag (D25, D26, D28).
      - Remove `canonical_query_body` and the client's `_query_body`. Every read's query
        travels as its query, built through 5d.3's encoding.
      - `listing.list` reads the `filter_spec_etag` parameter, 412 on a stale value, and
        refuses an `If-Match` header as malformed, naming it.
      - `list_listings(etag=…)` sends the parameter, and the query compiler and
        `core_buyer`'s orchestrator keep passing the ETag.
      - The filter-spec route's documentation names the parameter.

      Verify by application integration tests through the typed client:
      - registry-discovery "Cached filter spec is stale", "A listing query sends the
        ETag as `If-Match`" and "Filter specification changes during query
        construction";
      - a listing read whose query an intermediary changed, by a transport rewriting
        the URL, refused as an invalid proof.

      *Done:* both removed; the client builds every query with `encode_query` and sends
      exactly the signed suffix (`registry_client/auth.py`, `sign_registry_request`).
      `listing.list` answers a stale `filter_spec_etag` 412 and `If-Match` 400 naming
      it; the compiler reserves the parameter's name; `core_buyer`'s orchestrator
      already passed `etag=` and needed only its client pin. Application integration:
      stale ETag 412 naming the current one, current passing
      (`test_listings_filtering.py`); `If-Match` refused (raw); a query compiled under a
      replaced spec 412 and a `limit` rewritten in transit 401 (`test_filter_spec.py`).
      Unit (`core/registry-client/tests/test_query.py`): both clients send
      `filter_spec_etag` and no `If-Match` to a signed mock registry.
- [x] 6.7 Answer an applied rotation or retirement first (D27). Rotation answers an
      applied intent with the same nonce and intent hash, to the principal it names,
      before its proof-expiry, primary and overlap checks. Retirement answers an already
      retired rotation, to its replacement, before its primary check. Verify by
      application integration tests through the typed client (registry-discovery "A
      rotation is retried after its intent expired", "A retirement is retried after a
      later rotation", "Rotation is retried"). Each route's double-dispatch case sends
      its retry after the intent's expiry and after a later write, and the completeness
      test covers both.

      *Done:* in `publisher_routes.py`, rotation answers an existing rotation with the
      same nonce and intent hash once the caller is checked as the intent's current
      principal, before the overlap bound, proof expiry and primary and overlap checks;
      retirement answers a retired rotation, to its replacement, before the primary
      check. Application integration (`test_publisher_rotation.py`, typed client,
      `request_replay.harness.run_double_dispatch`): rotation retried after a later
      rotation and past its expiry, retirement after a later rotation, each changing
      only the replay table and answering what the rotation read answers; "Rotation is
      retried"; `listing.validate`'s case; the completeness test over the non-GET
      `RERUN` routes in the route table. An exact retry re-signs the same intent from
      the first attempt's nonce and expiry. `change-workflow run test-before`: fails at
      the base at collection (imports `RouteAdmission`, `request_replay.harness`), so
      it shows the cases cannot run before the change, not that the old order fails.
- [x] 6.8 Move `core/registry-client` to version 3 signing and response verification,
      sending its expected-authority set as the audience, and reading `publication` and
      `updates` in `ListingSummary`. Move the VM storefront's
      `tests/unit/test_registry_client_contract.py` to the version 3 wire. Bump
      `core/registry-client` and `core/registry` once against `dev`. Verify by:
      - the client's unit suite, with its messages from 5a.7's fixture;
      - the contract test;
      - 6.2–6.7's application integration tests.

      *Done:* `core/registry-client` 0.13.0 → 0.14.0 and `core/registry` 0.6.1 → 0.7.0
      from the merge base (`dev` has since bumped the registry, `core/buyer`, the
      bare-metal buyer and `e2e-tests` itself, so the merge bumps those four again).
      `ListingSummary` reads `publication` and `updates`; retries pass `request_id` and
      `origin` for `timestamp`. Client bounds move to 0.14.0: exact pins in
      `core/buyer` and the bare-metal buyer, lower bounds in `core/storefront`, the
      three storefronts and `e2e-tests`. The VM storefront's contract test signs with
      `build_signed_response` and verifies with `verify_market_request`; the bare-metal
      storefront's `test_registry_bearer.py` looks for `Signature`. `make
      test-registry-client` 49 passed; contract and multi-registry tests 35 passed;
      `test_registry_bearer.py` 5 passed; 6.2–6.7's tests in `make test-registry`.
- [x] 6.9 Add the retention and sweep-interval settings to the registry's settings and
      chart values schema. Verify by the registry's configuration tests and its chart
      render test.

      *Done:* `Settings.authenticated_requests` (`config.py`) reads
      `AUTHENTICATED_REQUESTS__RECORDED_OUTCOME_RETENTION_SECONDS` and
      `…__REPLAY_PRUNE_INTERVAL_SECONDS` from a profile env file, positive integers
      defaulting to 86400, held to the kit's model by `registry_core`. The chart
      renders them from `config.authenticatedRequests` only where stated; the umbrella
      schema's `registryInstance` refuses anything but a positive integer. Unit
      (`test_config_profiles.py`): defaults, profile values, `0`, `-1`, `a-day` refused
      naming each key. Chart render (`helm/charts/registry/tests/test_render.py`): lines
      only where stated, a stated `0` rendered for the registry to refuse; the schema
      refuses `0` and `a-day` per key. Not done: the release topology test does not
      parse the two rendered lines with the registry's loader, left to whoever next
      touches it. Registry chart 0.2.0, umbrella 0.6.0.
- [x] 6.10 Verify the section: `make test-registry`, `make test-registry-client`, `make
      -C kit/authenticated-requests test`, the VM storefront's unit suite (via `make
      test-domains`) for its contract test, and `core/buyer`'s suite for the ETag's
      caller.
      End-to-end: `registry`, `multi_registry`, `roles_layer_registry` — evidence once
      section 16 lands. No end-to-end scenario runs the URL bootstrap; none is owed,
      since no deployed role calls it (D24).
      *Done:* `make test-registry` 362 passed; `make test-registry-client` 49 passed;
      `make -C kit/authenticated-requests test` 283 passed; VM storefront contract and
      multi-registry tests 35 passed, `test_registry_bearer.py` 5 passed (focused);
      `core/buyer` 190 passed. `change-workflow run pre-commit` passed (`make
      validate-local`: `check-packaging`, `make test` over every suite with the domains'
      and chart render tests, then the repository's checks).
      End-to-end: confirmed as planned — `registry`, `multi_registry`,
      `roles_layer_registry`, evidence once section 16 lands; none runs the bootstrap.

Notes (section 6):

- **Stopped twice before 6.1, each time returning to design.** First: replacing
  `publisher_auth.py` left no version 3 form for the publisher evidence it retained
  (`publisher_publication`, `publisher_updates`, verified offline by the VM buyer's
  `pricing_record.py`), and section 9 (end-delivery receipt, deal-servicing's end
  envelope, the buyer store's captured items) and sections 11 and 15 had the same gap;
  settled as D21–D23. Second (2026-11-27): the descriptor bootstrap could not name an
  audience under D10, settled as D24 (the alternatives weighed are D24's "Rejected:");
  the read's query values, settled as D25 (with D26–D28). The two planning findings —
  section 9 cannot pass a functional commit's checks alone, and the VM storefront's
  contract test was unnamed — went to planning (D29). Nothing was implemented in
  either stop.
- **Implemented (2026-11-27), round 4's first session.** Handoff:
  - The FastAPI application is `api`, wrapped by the core as `app` (`uvicorn
    core_registry.main:app`); tests touching FastAPI attributes use `api`, tests
    sending requests use `app`. Signer and store bind at startup because the core is
    built at import and the database opens only after its compatibility check.
  - The integration suite runs each test over a database the migration chain built
    (`registry_database`, file `served-registry.db`), one session per request, the
    replay store bound to it. An autouse fixture signs raw requests under version 3
    as a seller; a request already carrying a request identity, or marked
    `X-Test-Unsigned`, passes as is. New tests use the typed client.
  - Fixed outside the plan: `kit/authenticated-requests`' `dependency.py` no longer
    postpones annotations (FastAPI 0.123 in the registry's lock read
    `RouteAdmission.__call__`'s `request` as a query parameter and answered 422);
    reason in the module's docstring; sections 7–13 must not reintroduce the import.
  - FastAPI closes yield dependencies before the wrapped application returns, so a
    `RECORDED` route that flushed then refused has rolled back before the core records
    its outcome (probed with a 403 after a flush; not kept as a test).
  - Still version 2, for section 15: `e2e-tests/…/roles/scenarios/vms/conftest.py`'s
    `signed_listing_read_headers` and the VM buyer's `pricing_record.py` reading
    `publisher_publication`; no in-process suite runs either against the registry.
  - The fresh-context check's findings were fixed in the section (among them the
    `kit/schema-migrations` bound `>=0.2.0`, the registry README, rejection-path
    assertions, the parity test's place, the 0.4.0 fixture, `--check` on 0.4.0, the
    chart's stated `0`). Declined: the raw ETag-header read in `test_filter_spec.py`
    (the typed client exposes no response header); the module-level replacement in the
    recorded-500 test (no collaborator is injected); a failing-`VACUUM` test (needs a
    held lock past SQLite's busy timeout; the kit proves the order); parsing the
    chart's new lines in the release topology test (left to its next editor).

## 7. The provisioning service, its hosted site, the site kit and the API-credits service on the admission core

*Replanned 2026-11-27 against the reviewed design* (section 7's stop, as its notes
record): sections 7 and 8 are one section, since `kit/site-client` signs the requests of
both sections' authorities and neither could pass the functional checks alone. 7.1–7.6
were replaced and 8.1–8.7 moved here; none had started.

*Replanned again 2026-11-27* after section 7's second stop, at 7.1, on routes D6's table
omitted: D6's table is now complete (D39), and this section gains the site's reserve and
release wire (D32, D35), the provisioning operations made recognisable (D33, D34, D40)
and the reorders D36 places here. No task had started; the tasks below replace 7.1–7.10.

*Amended 2026-11-29* after section 7's third stop, at 7.1, on two routes D6's table did
not list (its notes): 7.1 declares the fulfillment validation dry run `RERUN` (D42) and
marks the API-credits version probe unauthenticated beside health, naming every mark
(D41, D43); 7.4 makes the inventory see routes FastAPI includes lazily (D3), which the
same stop found; 7.5 proves the probe. No task had started; no task is replaced.

Moves the provisioning service, the site it hosts, `kit/site`'s middleware, the
API-credits service, and their typed clients onto the core in the middleware form, with
the suites in other packages that double their wire (D3, D5, D6, D7, D9, D25, D30–D36,
D38–D43). The requirements:
- physical-provisioning "Service calls use the shared version 3 identity contract", "A
  failure after authentication is answered signed", "Provisioning operations are
  recognisable when repeated";
- site-capacity "Reservation lifecycle", "Reserve replay is keyed by the deal's
  placement", "Idempotent release recording";
- compute-provisioning-contract "Deal-scoped lifecycle events";
- api-credits "Online bearer consumption";
- marketplace-identity "Each route declares how an exact retry is resolved" (its
  recognition-first and read-first rules among them), "A recorded route's attempt is
  lost after its domain write", "A recorded route's handler runs longer than its lease
  period", "A recorded route raises after its domain write commits", "An issuance answer
  is lost", "A relay token rotation is retried after a later rotation", "An authority
  restarts", "A recorded outcome expires".

Touches:
- `kit/authenticated-requests/src/market_authenticated_requests/` (`application.py`,
  `inventory.py`), for the route walk 7.4 names;
- `provisioning/compute/service/src/compute_provisioning_service/` (`middleware/auth.py`,
  `route_table.py`, `container.py`, `main.py`, `db/models.py`, `db/migrations.py`,
  `services/principal_authority.py`, settings) and its tests, the integration conftest's
  `provisioning_clients` among them;
- `provisioning/compute/src/compute_provisioning/relays/` (`service.py`,
  `route_service.py`);
- `provisioning/compute/contracts/` route declarations, the relay create and activation
  models, and `routes.py`'s canonical query form;
- `provisioning/compute/client/src/compute_provisioning_client/` (`base.py`,
  `client.py`);
- `domains/vms/provisioning/adapter/src/vm_provisioning_adapter/` route declarations,
  and `controllers/hosts_controller.py`;
- `kit/fulfillment/src/market_fulfillment/scheduler.py`;
- `kit/site/src/market_site/` (`auth.py`, `identity.py`, `router.py`, `http_models.py`,
  `ledger.py`);
- `kit/site-client/src/market_site_client/client.py`;
- the reserve and release callers: `kit/capacity-publication` (`admin_routes.py`,
  `capacity.py`), `core/storefront/src/core_storefront/aggregation.py`,
  `domains/compute/delivery/src/compute_delivery/path.py`, the VM storefront's
  `negotiation_runtime.py` and `controllers/admin_controller.py`, the bare-metal
  storefront's `api.py` and `deal_controls.py`, and the API-credits storefront's
  `settlement_stages.py` and `services/fulfillment_service.py`;
- `domains/apicredits/service/src/apicredits_service/` (`main.py`,
  `middleware/route_contracts.py`, `models/keys_model.py`, `services/keys_service.py`,
  settings, migrations);
- `domains/apicredits/src/arkhai_apicredits/settlement/credits_client.py`;
- `domains/apicredits/middleware/python/src/apicredits_middleware/` (`client.py`,
  `signing.py`);
- the provisioning and API-credits service charts;
- the doubles 7.9 names.

The section is large: it is one commit because no smaller one passes every suite. Its
tasks are ordered so the declarations, the wire changes and the core's composition land
before the clients and doubles move. Section 6's handoff applies: keep `dependency.py`'s
annotations evaluated, for the older FastAPI some authorities lock.

- [x] 7.1 Declare every provisioning, hosted-site, site-kit and API-credits route as
      D6's table gives it, naming whether its operation has a target (the plan's
      preamble), and record the declarations in this task's note.
      - `kit/site`'s `SiteRouteContract` gains the required `exact_retry` field, from
        `kit/identity`'s vocabulary, replacing `exact_retry_safe`; provisioning's
        `route_table.py` carries it through `site_route_contracts` for the hosted site's
        routes, beside its own contracts' declarations.
      - Confirm each read the table names for a `RECORDED` route, and mark any further
        `RECORDED` route with none (D31): the relay token rotation, the convergence and
        watchdog pause and resume are already marked.
      - Both services run SQLite, so the note names any `RECORDED` route holding a write
        transaction near the lease period or writing in more than one transaction, as
        the table does (D7, the plan's preamble).
      - `provisioning_fulfillment_validate` is `RERUN`, a dry run beside
        `provisioning_pools_validate`, its target the reservation its body names (D42).
        The mock profile's `/test/bare-metal` copies (`provisioning_test_bare_metal_*`)
        take their originals' declarations: the job evaluation and rule list `RERUN`,
        the rule writes `RECORDED` (D43).
      - The unauthenticated marks are exactly D3's (D41, D43): `/health` and the OpenAPI
        pages (`/docs`, `/docs/oauth2-redirect`, `/openapi.json`, `/redoc`) on both
        services; on the API-credits service also `/api/v1/system/health` and the
        version probe `/api/v1/system/version`, which keep today's unsigned answers
        (`main.py`'s `_UNSIGNED_PATHS`, and `test_route_contract_coverage.py`'s list);
        provisioning's `/api/v1/system/health` and `/api/v1/system/version` stay the
        signed reads `provisioning_system_health` and `provisioning_system_version`.

      A route the table does not list, or one the code shows the table misreads, stops
      the section as a design question (D39). Verify with a unit test over each route
      table: every route declared or marked, and each declaration the table's.

      *Declared:* every route matches D6's table as D39, D42 and D43 complete it; none
      outside it. `ProvisioningRouteContract` takes a required keyword-only
      `exact_retry` (refused unless an `ExactRetry`; plain-data `"rerun"`/`"recorded"`,
      refused by route name when absent or unknown); `optional_body_resource` is gone
      on every contract type (`credits_issue`'s `fulfillment_id` and
      `capacity_release`'s `capacity_reservation_id` are required). An operation has a
      target exactly when it binds `path_resource` or `body_resource` (`has_target`).
      - Provisioning, `RECORDED`: `relay_update`, `relay_enable`, `relay_disable`,
        `relay_grant_key_stage`, `relay_rotate_token` (no read), `host_update`,
        `host_enable`, `host_disable`, `host_key_capture`, `hosts_import` (no
        target), `host_definitions_import` (no target), `pool_replace`,
        `pool_update`, `pool_disable`, `pools_import` (no target),
        `check_leases`, `fulfillment_convergence`, `_advance`, `_pause`, `_resume`,
        `lease_watchdog_pause`, `_resume` (no target; the toggles no read),
        `lease_retry_release`, and the mock rule writes `test_rule_add` (no
        target), `_delete`, `_resume` and their `test_bare_metal_` copies.
      - Provisioning, `RERUN`: every other route — `relay_create`, `host_create`,
        `pool_create` (no target; keyed by the caller's name), `relay_grant_key_activate`,
        `host_capacity`, `host_diagnostics`, the nine VM job routes,
        `job_cancel_admin`, the lease, fulfillment and rotation routes,
        `system_time` (no target), the dry runs `pools_validate` (no target),
        `fulfillment_validate` (target: the body's reservation), `test_job_evaluate`
        and its copy, `host_connectivity`, the credential reads, and every read.
      - Hosted site: `capacity_resource_put` `RECORDED` (target),
        `provisioning_capacity_definitions_import` `RECORDED` (no target);
        `capacity_reserve` `RERUN` (no target; keyed by `placement_key`),
        `capacity_release` `RERUN` (target: the body's reservation), commit, lease
        activation and truncation `RERUN` (target), the probe and reads `RERUN`.
      - API credits: `credits_key_adjust` `RECORDED` (target: the key); every other
        route `RERUN`, `credits_key_consume_batch`, `credits_keys_list`,
        `credits_system_status` and `credits_system_time` with no target.
      - Unauthenticated, exactly D3's (`Unauthenticated.of` adds the OpenAPI pages).
      - Reads for `RECORDED` routes confirmed in the code: each setter's get or list
        read; the lease read for `retry-release`; the rule list for the mock writes.
      - SQLite: every `RECORDED` route writes in one transaction, none held near the
        30 s lease, except the three cycle routes and `retry-release` (several
        transactions, provider and storefront calls outside them, as D6 says) and
        `capacity_definitions_import` (one transaction under the ledger lock over the
        whole document, D6's row); the toggles and mock rules write no database.

      Unit: `provisioning/compute/service/tests/unit/test_route_declarations.py` (the
      assembled table, both mock mounts included, equal to D6's table, declarations
      and targets); `kit/site/tests/unit/test_route_contract_declarations.py`;
      `domains/apicredits/service/tests/unit/test_route_declarations.py` and
      `test_route_contract_coverage.py` (the unauthenticated marks exactly, over the
      core's inventory); refusals in
      `provisioning/compute/contracts/tests/unit/test_route_table.py` (contracts suite,
      187 passed). The read and SQLite checks rest on reading the code, not on tests.
- [x] 7.2 Make the site's reserve and release recognisable (D32, D35).
      - `ReserveRequest` gains `placement_key`, a required top-level field; a reserve
        without it is refused as malformed. The ledger recognises a reserve by its key
        alone: its recognition by `escrow_uid` alone and its adoption of an unkeyed row
        go, and a reserve whose escrow another placement holds is still refused.
      - The release request requires `capacity_reservation_id`; the ledger's escrow
        lookup for release goes.
      - `kit/site-client`'s `SiteCapacityClient.reserve`,
        `core_storefront.aggregation.AggregateCapacityClient.reserve` and
        `kit/capacity-publication`'s `CapacityRuntime.reserve` and
        `CapacityEffects.reserve` take the key as a parameter.
      - The callers move: the VM negotiation hold and compute delivery's hold replay and
        settlement reserve send `{nid}:hold` and `{nid}:settlement` as the field, no
        longer in `deal_ref`; the API-credits storefront's quota hold sends `{nid}:hold`;
        the API-credits service's `_commit_quota` passes `{fulfillment_id}:issuance`;
        `CapacityAdminRouteService.reserve` gains a placement-key argument, which the VM
        and bare-metal administrator routes give as `admin:<request_id>` from the
        request's identity (under their current authentication until sections 11 and
        12 take it from the admission's request record); the API-credits storefront's
        fulfillment service skips a release when it holds no reservation ID.

      Verify by `kit/site`'s library integration suite (site-capacity scenarios: a
      reserve retried before and after its hold expired, a replay changing its window
      refused, a reserve with no key refused, a release naming only an escrow refused),
      and the callers' unit suites.

      *Done:* as planned: `placement_key` required (422 when absent, empty or null), a
      reserve whose escrow another held reservation holds refused 409; `ReleaseRequest`
      carries no `deal_ref`, and a release naming no reservation is refused 400 as an
      unbound resource. The VM administrator reserve takes `admin:<request_id>` from
      `request.state.marketplace_authenticated`, bare metal's from the
      `X-Market-Request-ID` header (both until sections 11 and 12). Outside the plan:
      the VM failure path (`failure_actions.py`, `_release_capacity`) skips the release
      with no reservation ID, as the API-credits fulfillment service does. Library
      integration: `kit/site/tests/integration/test_ledger.py` (the planned scenarios,
      plus a committed reservation answering its key, distinct keys reserving distinct
      capacity, a key in `deal_ref` as bookkeeping, a released escrow admitting another
      placement); through the core, `test_capacity_routes.py` (no key refused 422, an
      escrow-only release refused 400, nothing written). Callers' unit suites
      (kit/site-client, kit/capacity-publication, core/storefront, compute delivery, VM
      `test_admin_api`, bare-metal `test_deal_controls`, API-credits storefront) and
      `tests/integration/test_failure_release.py`, in `make test`.
- [x] 7.3 Make the provisioning operations recognisable, and answer an applied request
      first (D33, D34, D36, D40).
      - Relay create requires `relay_id` (`create_relay`), and a repeat under it is
        refused 409.
      - A grant-key activation names the staged key's ID it activates, and is refused,
        activating nothing, when that key is not the one staged (`activate_grant_key`).
      - Host `capacity` and `diagnostics` pass `_request_operation_id`
        (`hosts_controller.py`), as `vms_controller.py` does.
      - `principal_authority.py:rotate` answers a nonce already recorded with the same
        intent before its active-principal and intent-expiry checks.
      - `scheduler.py:schedule_resource` answers a reservation's existing assignment
        before the pool's delivery check.

      Verify by the provisioning service's and `kit/fulfillment`'s unit suites, and 7.4's
      integration cases.

      *Done:* `RelayCreate.id` is required (wire name `id`, matching `RelayResponse.id`);
      a recorded ID is refused `RelayExistsError` (409) before the endpoint is compared.
      Activation takes `RelayGrantKeyActivate(kid)`, the stage route's `kid`; any other
      key, the already active one included, is refused 409 naming its state and the
      staged key (the delta's "MUST be refused"; D33's "current state" is that
      refusal's detail). Host `capacity` and `diagnostics` submit under
      `request_operation_id`, moved to the VM adapter's `route_binding.py`, reading
      `request.state.authenticated_request`. `schedule_resource` answers an existing
      assignment first, the no-host refusal reading the assignment's provider. `rotate`
      answers an applied intent from its audit, which gains `generation` and
      `current_valid_until` (backfilled by 7.10); a nonce reused for another intent is
      refused. Library integration: `provisioning/compute/tests/integration/test_relay_administration.py`,
      `kit/fulfillment/tests/integration/test_scheduler.py`, provisioning's
      `tests/integration/test_principal_authority.py` (over the migrated database).
      Unit: relay route service conflicts, relay models, host operations,
      `test_request_operation_id.py`.
- [x] 7.4 Replace `ProvisioningAuthMiddleware` and `SqlAlchemyProvisioningReplayStore`
      with the core's middleware form over provisioning's database, the hosted site's
      routes included. The core's route inventory and its application wrapper read
      `app.routes` one level deep, but FastAPI 0.139, which provisioning's lock
      resolves, includes a router lazily as one `_IncludedRouter` route with no path, so
      they would see none of the service's routes and refuse every one: walk the route
      table through `fastapi.routing.iter_route_contexts` where the installed FastAPI
      has it, each context with its path, methods, `matches` and `dependant`, keeping
      the one-level walk for the registry's 0.123 and the 0.136 locks, which include
      eagerly (D3; section 7's notes). Prove it by a unit test of the inventory and the
      wrapper over a lazily included router where the lock allows, and by every case
      below reaching its route. Verify by application integration tests through the
      typed clients (physical-provisioning, site-capacity and marketplace-identity
      scenarios):
      - an exact `terminate` retry re-run, converging;
      - a relay create retried after a later `PATCH` moved its endpoint refused under its
        ID, and no second relay;
      - a relay token rotation retried after a later rotation answered with the recorded
        outcome, the later token kept;
      - a grant-key staging retried after a later staging answered with the recorded
        outcome, the later key kept;
      - an activation of one staged key retried after a later staging, the later key
        staged and not activated;
      - a principal rotation retried after its intent expired answered with the applied
        rotation;
      - a fulfillment scheduling retried after its pool stopped delivering answered with
        its assignment;
      - a host capacity check retried, answering the first job and submitting no second;
      - a reserve retried after its release answering the released reservation, and no
        new capacity;
      - a route raising after authentication answered with a signed 500, recorded on a
        `RECORDED` route and re-run on a `RERUN` route;
      - a hosted-site capacity call through `kit/site-client`'s `SiteCapacityClient`
        admitted under version 3;
      - a double-dispatch case per `RERUN` mutation, with the moved-precondition variant
        for the rotation and the scheduling (D5), and the completeness test.

      *Done:* `compute_provisioning_service/admission.py` builds `provisioning_core`
      (container signer, principal authority's trust, SQLAlchemy replay store on the
      service's engine, each read per request); `main.py` serves `app = install(api,
      provisioning_core, routes=AdmissionRouteTable(...),
      unauthenticated=Unauthenticated.of("/health"))`, the lifespan running the sweep.
      `middleware/auth.py` is removed; the rate limiter and the lease and rotation
      routes read the admitted principal. The kit's `served_routes` walks
      `iter_route_contexts` where FastAPI has it (wrapper and inventory). Unit:
      `kit/authenticated-requests/tests/unit/test_inventory.py` (286 passed; its three
      included-router cases fail at the base under `change-workflow run test-before`);
      the service's `test_route_binding.py`. Application integration through the typed
      clients: `test_exact_retries.py` (13, every case listed, plus a 410 on
      `relay_update` past the retention); `test_double_dispatch.py` (one case per
      non-GET `RERUN` operation, 30, and per job-submitting GET `host_capacity`,
      `host_diagnostics`, `vm_list`, `vm_monitor`, with the moved-precondition variants
      and the completeness test); `test_admission.py` (24 refusals). The VM operator
      client's job methods and the mock rules client's `evaluate_job` gained
      `request_id`. `make test-provisioning`: 692 unit, 668 integration passed.
- [x] 7.5 Replace `SiteAuthMiddleware` and `InMemoryReplayStore` with the core's
      middleware form. The store is bound to each hosting service's database, and no
      in-memory store remains outside tests (D7). Verify by `kit/site`'s integration
      suite, and application integration tests that a replay inside the skew across a
      restart is refused (marketplace-identity "An authority restarts"), and that the
      API-credits service, starting with its version probe marked, answers
      `/api/v1/system/version` and `/api/v1/system/health` unsigned to a caller holding
      no credential (D41).

      *Done:* `SiteAuthMiddleware`, `InMemoryReplayStore`, the version 2 headers and the
      site's canonical query form are gone; `SiteRouteTable` is the core's table over
      site contracts and `SiteIdentity.trust` its trust (`TrustsNoOne`, logged, for an
      unconfigured role). The API-credits service serves `app = install(api,
      credits_core, routes=SiteRouteTable(...), unauthenticated=Unauthenticated.of(
      "/health", "/api/v1/system/health", "/api/v1/system/version"))`, its store on the
      credits database; without an identity it keeps the `X-Admin-Key` gate. kit/site
      integration over migrated SQLite through the typed clients
      (`test_site_admission.py`, `test_site_reads_and_retries.py`,
      `test_site_time_setting.py`, `test_site_replay_across_restart.py`): `make -C
      kit/site test` 401 passed. API-credits application integration
      (`test_service_start.py`): an adjust's exact retry answered and a changed reuse
      refused across a restart; the three probes answered unsigned without a
      credential; startup refused on a zero setting.
- [x] 7.6 Require `idempotency_key` on consume and consume-batch in the version 3 wire
      models; the Python middleware client mints one where its caller gives none
      (api-credits "Consumption omits its idempotency key"). `keys_service.py:consume`
      answers a recorded idempotency key as a duplicate before the key's status (D36).
      Verify by application integration tests:
      - a consume without the key refused before charging;
      - an exact consume retry re-run, charged once;
      - a consume retried after its key was revoked answered as a duplicate, charging
        nothing (api-credits "A consume is retried after its key was revoked").

      *Done:* as planned. Outside the plan, the TypeScript and Rust clients
      (`client.ts`, `client.rs`; 0.1.2 and 0.1.1) also mint a key for a direct
      consume, which the shared models would otherwise refuse 422. Application
      integration: `test_consume_retries.py` (the three cases). Library integration:
      `test_keys_service.py::test_a_recorded_consumption_is_a_duplicate_before_the_keys_status`.
      Unit: the Python client's minting; the TypeScript and Rust suites and the
      conformance session pass in `make test`.
- [x] 7.7 Prove adjust's crash boundary, renewal and post-commit failure through the API
      (D7). Verify as application integration tests through the typed client:
      - a crash after `KeysService.adjust` commits and before the outcome is recorded:
        its exact retry answered `exact_retry_outcome_unknown`, the balance adjusted
        once, then a read showing the final balance;
      - a handler held past its lease: its retry in progress, then answered with the
        recorded outcome;
      - adjust raising after it commits: a recorded 500 whose retry dispatches nothing,
        the balance adjusted once;
      - an exact adjust retry whose origin is older than the retention answered with a
        signed 410 `exact_retry_expired`, and no adjustment (marketplace-identity "A
        recorded outcome expires");
      - an issuance answer lost, its retry rotating the unused key's secret, and no
        secret in the replay store;
      - a double-dispatch case per `RERUN` mutation, and the completeness test.

      *Done:* through `CreditsServiceClient`, `test_adjust_retries.py` holds every case
      listed (the renewal on a stepped sleep, the expiry under a 600 s retention);
      `test_double_dispatch.py` 13 cases over the 12 non-GET `RERUN` operations and the
      consume-after-revocation variant, and the completeness test. The credits clients
      gained `request_id`. `make -C domains/apicredits/service test`: 139 passed.
- [x] 7.8 Move the clients to version 3 signing and response verification:
      `compute_provisioning_client`, `kit/site-client`, the settlement credits client
      and the Python middleware client. `compute_provisioning_client`'s relay create
      takes `relay_id` and its activation the staged key's ID (D33, D40).
      - Remove the canonical query forms: the family's
        (`compute_provisioning_contracts/routes.py`, `canonical_provisioning_request_body`)
        and the site kit's (`kit/site/src/market_site/auth.py`, the signed body of the
        reservation and projection reads). The clients build every query through 5d.3's
        encoding, and `@query` covers it (D25, the plan's preamble).
      - Record each capacity-released notification's origin beside its request identity
        in provisioning's callback outbox, a column 7.10's migration adds, so every
        resend carries the same identity and origin. The callbacks themselves are sent
        through `core/storefront-client`, which moves to version 3 in section 10; 11.3
        proves the resent notification end to end.

      Verify by:
      - the clients' unit suites and the outbox's unit tests;
      - 7.4–7.7's integration tests;
      - application integration tests: a job-list read, and a projection read whose
        `after` an intermediary changed, each refused as an invalid proof.

      *Done:* the family client signs through `SigningBase.build` (bytes as sent,
      `encode_query`, the expected authorities as audience, an exact retry repeating
      its origin from a bounded map of recent request IDs) and verifies with
      `verify_market_response`; the site, settlement credits and middleware clients
      likewise. The canonical query forms and version 2 header constants are gone. The
      outbox records `request_origin` at first queueing; nothing sends it until section
      10. Unit: the family client (100 passed), kit/site-client (68), the credits
      clients (`test_credits_client_signed.py`, the middleware's `test_client.py`).
      Integration: the outbox origin (`test_injected_time.py`); provisioning's
      `test_altered_queries.py` (a job-list `limit` and a projection `after` rewritten
      in transit each refused 401, unaltered answered); kit/site's reservation-list read
      likewise (`test_site_reads_and_retries.py`).
- [x] 7.9 Move the suites in other packages that double these wires to version 3. Each
      signs or verifies the version 2 provisioning or site wire, or imports
      `canonical_provisioning_request_body`, against the installed clients:
      - `domains/vms/storefront/tests/integration/test_site_trust.py`;
      - `domains/vms/storefront/tests/fake_site.py`;
      - `domains/bare_metal/storefront/tests/signed_sites.py`, with the
        `test_site_clients.py`, `test_site_trust.py` and `test_app_composition.py` that
        use it;
      - `domains/bare_metal/storefront/tests/integration/test_site_reservation.py`;
      - `domains/apicredits/service/tests/integration/test_signed_authority.py`;
      - `e2e-tests/src/e2e_harness/provisioning_test_client.py`, which `make
        test-e2e-unit` runs inside `make test`, its relay create and activation carrying
        7.8's fields. Section 15 keeps the rest of the harness.

      Any further suite the functional checks find doubling these wires, or a reserve
      double carrying the key in `deal_ref`, moves here too, named in this task's note.
      Verify by those suites passing, via `make test-domains` and `make test-e2e-unit`.

      *Done:* moved against the installed clients: the VM storefront's `fake_site.py`
      (a changed repeat under a key refused 409), `test_site_trust.py`,
      `test_capacity_reservation_boundary.py` and `test_lifecycle_ends.py`'s lease-read
      double; bare metal's `signed_sites.py` with its users and `test_store_open.py`,
      and `test_site_reservation.py`; the API-credits service's
      `test_signed_authority.py`; and, found by the checks, the API-credits storefront's
      `test_startup_seed_quota.py` and `test_lifecycle_status.py` and the sample app's
      `test_time_control.py`. The e2e harness's `provisioning_test_client.py` signs
      version 3; it has no relay create or activation. Reserve doubles moved with 7.2.
      Suites: VM storefront 1199 unit and 654 integration, bare metal 694, API-credits
      storefront 299, sample app 11, `make test-e2e-unit` 1334, all passed.
- [x] 7.10 Migrations (D9). Add to provisioning's chain the kit's replay-table migration,
      the outbox's origin column, and a space-freeing migration dropping
      `provisioning_replay_reservations`. Add the kit's replay-table migration to the
      API-credits service's chain. Verify by each chain's migration test:
      - provisioning's from its floor fixture, and from a database holding the 0.4.0
        table with rows, the file compacted after;
      - the API-credits service's from its floor.

      *Done:* provisioning's chain appends the kit's replay table,
      `20261129_001_drop_provisioning_replay_reservations` (`frees_space`),
      `20261129_002_capacity_release_request_origin` and `20261129_003_rotation_answers`;
      the API-credits chain appends the replay table. *Since the merge of `dev` on
      2026-11-30*, whose event store replaced the callback outbox, the chain appends
      these after the event store's migrations, without
      `20261129_002_capacity_release_request_origin`. Library integration
      (`test_migration_chain.py`): the floor adopted equal to a fresh chain; a 0.4.0
      database with 2,000 replay rows compacted from 8.7 MB to 340 KB; a rerun and
      `--check` changing nothing; the outbox origin and rotation answers backfilled.
      API-credits (`test_migrations.py::TestTheReplayTable`): the table added, rows kept.
- [x] 7.11 Add the retention and sweep-interval settings to provisioning's and the
      API-credits service's settings and chart values schemas. Verify by their
      configuration tests and chart render tests.

      *Done:* both services read `authenticated_requests.recorded_outcome_retention_seconds`
      and `…replay_prune_interval_seconds`, positive integers defaulting to 86400,
      documented in each `settings.toml`; provisioning refuses a bad or unknown key at
      startup naming it (`InvalidSettingError`). Unit: provisioning's `test_config.py`,
      the credits `test_authenticated_requests_settings.py`; integration: provisioning's
      startup refusal. The provisioning chart renders them as
      `config.authenticated_requests.*` only where stated; the chart's and umbrella's
      schemas refuse anything but a positive integer
      (`helm/charts/provisioning/tests/test_render.py`); the chart is 0.2.0 and the
      umbrella's pin with it (umbrella already 0.6.0). The API-credits service has no
      chart (`domains/apicredits/compose.yml` deploys it), so the chart half does not
      apply there.
- [x] 7.12 Verify the section:
      - `make test-compute-provisioning`, `make test-compute-provisioning-client`,
        `make test-compute-provisioning-contracts`, `make test-provisioning`;
      - `kit/site`, `kit/site-client`, `kit/capacity-publication` and `kit/fulfillment`
        suites (via `make test-kits`), and `make test-core` for the aggregation client;
      - the API-credits service, domain, storefront and Python middleware suites, the
        compute delivery suite, and the VM and bare-metal storefronts' suites for 7.2's
        callers and 7.9's doubles (via `make test-domains`);
      - `make test-e2e-unit`;
      - the credits middleware's cross-language conformance session,
        `domains/apicredits/middleware/conformance/session.json`, still passing for the
        Python port.

      End-to-end: `provisioning`, `provisioning_readonly`, `provisioning_security`,
      `e2e_compute_dynamic_listings`, `e2e_credits_deal`, `e2e_credits_payment_deal` —
      evidence once section 16 lands.

      *Done:* `change-workflow run pre-commit` passed (`make validate-local`: packaging,
      `make test` with every suite listed, the chart render suites and the credits
      middleware's TypeScript and Rust suites and conformance session, then the
      repository's checks).
      End-to-end: confirmed as planned — `provisioning`, `provisioning_readonly`,
      `provisioning_security`, `e2e_compute_dynamic_listings`, `e2e_credits_deal`,
      `e2e_credits_payment_deal`, evidence once section 16 lands. No evidence is owed
      by validation: nothing here needs a push to produce.

Notes (section 7):

- **Three stops before implementation (2026-11-27, 2026-11-27, 2026-11-29)**, each
  committing notes only, no task checked. The first returned the change to planning:
  `kit/site-client` signs both the hosted site's and the API-credits service's
  requests and a typed client never sends version 2 (D9), so neither section 7 nor 8
  could pass alone; sections 7 and 8 were joined and the doubling suites named (7.9).
  The second returned to design on routes D6's table omitted (D32–D36, D39, D40). The
  third, on the owner's answer, returned to design on `provisioning_fulfillment_validate`
  and the API-credits version probe (D41–D43). The same stop found FastAPI 0.139
  (provisioning's lock) including routers lazily as one pathless `_IncludedRouter`
  route, which the kit's one-level walk would miss; `iter_route_contexts` flattens
  them, and the 0.123 and 0.136 locks include eagerly (7.4).
- **Implemented (2026-11-29), round 4's first session.** Handoff:
  - Both services are composed as the registry is: FastAPI's application is `api`, the
    core wraps it as `app` (`uvicorn …main:app`); tests reaching FastAPI's attributes
    use `api`, tests sending requests `app`. Signer, trust and replay store are read
    per request (`admission.py`), so a container override reaches the core.
  - A route matching under the framework but bound by no contract (a rotation role
    outside `admin|seller`) is answered the core's signed 404.
  - The admitted request is at `request.state.authenticated_request`
    (`market_authenticated_requests.application.ADMITTED_KEY`); sections 11 and 12
    replace the VM and bare-metal administrator reserve's request ID with it.
  - The outbox's `request_origin` is recorded and unread: section 10 passes it on every
    send of a capacity-released notification, and 11.3 proves the resend end to end.
  - The typed clients' bounded map holds the last 1024 request IDs.
  - The integration conftest's autouse signer patches `ASGITransport` to sign raw
    requests under version 3, as the registry's does, for rejection paths and setup.
  - Outside the plan, fixed here: the VM failure path's escrow release (7.2); the
    TypeScript and Rust credits clients' idempotency key (7.6); the rotation audit's
    answer (7.3, 7.10); `production-code.md`'s statement that unmatched requests are
    answered unsigned.
  - Recorded for another change: the Rust gate's `idem-<counter>` keys restart at 0
    each process, so a consume after a restart can be answered as a duplicate and
    charge nothing; `sign-multi-language-credits-middleware`'s row now owns it.
  - Known and left: the rate limiter runs inside the core, so a 429 on a `RECORDED`
    route would be recorded as its outcome (the limiter is off by default); the
    permanent `site-capacity` and `compute-delivery` documents still describe the
    placement key inside `deal_ref` (closeout's promotion).
  - The fresh-context check's findings were fixed here (missing double-dispatch cases,
    unbounded request-context maps, the VM site double, missing floors and dev
    dependencies, `create_all` and raw-body tests, stale comments). Declined: the
    conftest's `ASGITransport` patch (above); exporting `ADMITTED_KEY` through
    `__all__` (public in its module); asserting the adjust refusals' body code through
    the typed client, which raises `HTTPStatusError` while that code alone tells a lost
    outcome from one in progress; two storefront tests patching module-imported names
    where the code offers no seam.
  - Five subagents implemented 7.2, 7.3 and the test moves; the next sections start in
    a fresh session.

## 8. The site kit and the API-credits service on the admission core

*Replanned 2026-11-27:* every task moved to section 7, which moves this section's
authorities together with the provisioning service; none had started.

*Correction (2026-11-27, second replan of section 7):* the moved tasks are now 7.1,
7.5, 7.6, 7.7, 7.8, 7.10, 7.11 and 7.12, in the order below.

Moves `kit/site`'s middleware and the API-credits service onto the core, with the
credits clients (D3, D5, D6, D7; api-credits "Online bearer consumption";
marketplace-identity "A recorded route's attempt is lost after its domain write",
"A recorded route's handler runs longer than its lease period", "A recorded route
raises after its domain write commits", "An issuance answer is lost"). Touches
`kit/site/src/market_site/` (`auth.py`, `identity.py`, `router.py`),
`kit/site-client/src/market_site_client/client.py`,
`domains/apicredits/service/src/apicredits_service/` (`main.py`,
`middleware/route_contracts.py`, `models/keys_model.py`, settings, migrations),
`domains/apicredits/src/arkhai_apicredits/settlement/credits_client.py`,
`domains/apicredits/middleware/python/src/apicredits_middleware/` (`client.py`,
`signing.py`), and the API-credits service chart.

- [x] 8.1 (Moved to section 7, as 7.1.) Classify every authenticated site and API-credits route against D6's
      criterion and declare it, naming whether each operation has a target (the plan's
      preamble), replacing `SiteRouteContract.exact_retry_safe`;
      `credits_key_adjust` is `RECORDED`, consume and issuance `RERUN`; record the table
      in this task's note; a difference stops the section as in 6.1.
- [x] 8.2 (Moved to section 7, as 7.3.) Replace `SiteAuthMiddleware` and `InMemoryReplayStore` with the core's
      middleware form, the store bound to each hosting service's database; no in-memory
      store remains outside tests (D7). Verify by `kit/site`'s integration suite and an
      application integration test that a replay inside the skew across a restart is
      refused (marketplace-identity "An authority restarts").
- [x] 8.3 (Moved to section 7, as 7.4.) Require `idempotency_key` on consume and consume-batch in the version 3 wire
      models; the Python middleware client mints one where its caller gives none
      (api-credits "Consumption omits its idempotency key"). Verify by application
      integration tests: a consume without the key refused before charging; an exact
      consume retry re-run, charged once.
- [x] 8.4 (Moved to section 7, as 7.5.) Prove adjust's crash boundary, renewal and post-commit failure through the API
      (D7): a crash after `KeysService.adjust` commits and before the outcome is recorded,
      its exact retry answered `exact_retry_outcome_unknown` and the balance adjusted
      once, then a read showing the final balance; a handler held past its lease, its
      retry in progress then answered with the recorded outcome; adjust raising after it
      commits, a recorded 500 whose retry dispatches nothing and the balance adjusted
      once; an exact adjust retry whose origin is older than the retention answered with a
      signed 410 `exact_retry_expired` and no adjustment (marketplace-identity "A recorded
      outcome expires"); an issuance answer lost and its retry rotating the unused key's secret, no
      secret in the replay store. Verify as application integration tests through the
      typed client, with a double-dispatch case per `RERUN` mutation and the completeness
      test.
- [x] 8.5 (Moved to section 7, as 7.6.) Move `kit/site-client`, the settlement credits client and the Python middleware
      client to version 3 signing and response verification. Remove the site kit's
      canonical query form (`kit/site/src/market_site/auth.py`, the signed body of the
      reservation and projection reads). The site client builds those queries through
      5d.3's encoding, and `@query` covers them (D25, the plan's preamble). Verify by:
      - their unit suites and 8.3–8.4's integration tests;
      - an application integration test: a projection read whose `after` an
        intermediary changed refused as an invalid proof.
- [x] 8.6 (Moved to section 7, as 7.8 and 7.9.) Add the kit's replay-table migration to the API-credits service's chain, and the
      retention and sweep-interval settings to its settings and chart values schema.
      Verify by its migration-chain test, configuration tests and chart render test.
- [x] 8.7 (Moved to section 7, as 7.10.) Verify the section: `kit/site` and `kit/site-client` suites (via
      `make test-kits`); the API-credits service, domain and Python middleware suites
      (via `make test-domains`); the cross-language conformance session of the credits
      middleware, `domains/apicredits/middleware/conformance/session.json`, still passing
      for the Python port.
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` — evidence once section
      16 lands.

## 9. The storefronts, their clients and the deal-lifecycle routes on the admission core

*Replanned 2026-11-27 against the reviewed design* (D21–D23); no task had been started.
*Amended 2026-11-27* (D36, D37, D39): 9.1 declares from D6's table, and 9.5 and 9.6 are
added; the verification is now 9.7.

*Replanned 2026-11-29* after section 9 stopped before its first task (its notes): no
part of the storefront cutover passes a functional commit's checks alone: the
lifecycle administrator routes are called through `SellerLifecycleClient`, which sends
through the storefront client; once those routes admit version 3 alone, the storefront
client must sign version 3, which every storefront route still under version 2
refuses; and the storefronts' suites drive the buyer's negotiation client and store. So the former sections 9–13 and tasks 15.1 and
15.2 are one section (D20 and D29 leave sections to the plan); their tasks are marked
moved where they stood, each naming its task here. Each storefront installs the core's
application wrapper, with its fallback and route inventory, over its whole application,
so the lifecycle routes need no wrapper scoped to them, and the seller lifecycle client
keeps sending through the storefront client, which moves to version 3 here.

*Amended 2026-11-29* against D45–D47, the design settled again for the stage-event
read: 9.2 rebuilds the kit's stage-event route service as a page read refusing a
stream request, 9.3–9.5 declare each storefront's read, and 9.12, 9.15 and 9.17 move
each storefront's read onto it, each proving the restated `market-composition`
scenarios. None had started.

Moves the core storefront's authentication, the deal-lifecycle routes, the VM,
bare-metal and API-credits storefronts and every client calling them onto the core:
the lifecycle routes in the dependency form, the storefronts' routes in the form each
authenticates in today, under one wrapper per storefront. It gives the lifecycle routes
the reservation they lack and removes their invented refusal identity, keeps every
storefront's evidence as records, drops core's replay table and the lifecycle transport
rows, signs the callback refusals and binds the kit route services, the stage-event
read among them as a page that refuses a stream request (D3, D5, D6, D7, D9, D15,
D21–D23, D25, D28, D30, D36–D40, D45–D47). The requirements:
- deal-lifecycle "The end-delivery acknowledgement is signed by the Agreement's seller",
  "A storefront keeps the buyer's signed opening", "A buyer accepts", "The buyer's
  transport verifies an acceptance", "A dispute submit is retried after its credential
  was removed";
- storefront-publication "Scheme-neutral storefront authorization", "Exact retry of an
  administrator setter";
- settlement-servicing "An accepted heartbeat is retried";
- compute-provisioning-contract "The storefront's acknowledgement is lost";
- deployment-state "A storefront upgrades from marketplace 0.4.0", "A storefront upgrades
  with lifecycle transport rows";
- market-composition "Storefront deal controls are kit-owned route services": "An event
  read carries a parameter the signature does not bind", "An event read asks for a
  stream", "An event read carries a Last-Event-ID header";
- marketplace-identity "Each route declares how an exact retry is resolved", "A
  storefront route raises after authentication", "A delayed retry of an absolute setter
  follows a later write", "An applied rotation is retried after its proofs expired", "A
  settlement answer carrying credentials is lost", "A notification is retried after its
  reservation expired", "An end acknowledgement's response is verified without a role".

Touches:
- `kit/deal-servicing/src/market_deal_servicing/` (`routes.py`, `ingress.py`,
  `seller.py`, `schema.py`), its examples and tests;
- `kit/deal-lifecycle-contracts/` (route declarations, `models.py`'s
  `SignedEndDeliveryReceipt`), `kit/deal-lifecycle/src/market_deal_lifecycle/acknowledgements.py`;
- `kit/deal-lifecycle-client/src/market_deal_lifecycle_client/` (`client.py`, `seller.py`);
- `kit/deal-lifecycle-buyer/src/market_deal_lifecycle_buyer/store.py`;
- `core/storefront/src/core_storefront/` (`auth.py`, `sqlite_client.py`'s replay methods,
  `migrations.py`, `identity_authority.py`, `heartbeats.py`, settings);
- `core/storefront-client/src/storefront_client/` (`auth.py`, `client.py`);
- `core/buyer/src/core_buyer/` (`negotiation_client.py`, `run_log.py`) and the buyer
  plugins under `domains/vms/buyer`, `domains/bare_metal/buyer` and
  `domains/apicredits/buyer`;
- `kit/storefront/src/market_storefront_kit/deal_control_routes.py`, `kit/pool-overrides`
  route binding;
- `domains/vms/storefront/src/market_storefront/` (`middleware/` `seller_auth.py`,
  `admin_identity.py`, `buyer_auth.py`, `service_peer_auth.py`; `controllers/`
  `negotiate_controller.py`, `deals_controller.py`, `settle_controller.py`,
  `introductions_controller.py`, `admin_controller.py`, `listings_controller.py`;
  `settlement_stages.py`; `server.py`; `utils/migrations.py`; `groups/deals.py`) and its
  tests and examples;
- `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/` (`api.py`,
  `response_auth.py`, `runtime.py`, `settlement_stages.py`, `server.py`,
  `migrations.py`, `deals_cli.py`) and its tests;
- `domains/apicredits/storefront/src/apicredits_storefront/` (`middleware/`
  `admin_auth.py`, `seller_auth.py`, `buyer_auth.py`, `response_auth.py`; `controllers/`)
  and its tests;
- `docs/attachments/lifecycle-routes/end_first_use.py`;
- `docs/configuration.md` ("Storefront: fulfillment failure policy", the `emit_event`
  row);
- the doubles 9.21 names.

The section is large: it is one commit because no smaller one passes every suite. Its
tasks are ordered so the declarations and the core storefront's composition land before
each storefront's, and the clients, doubles and migrations last. Section 6's handoff
applies: keep `dependency.py`'s annotations evaluated, for the older FastAPI some
authorities lock; section 7's handoff too: the inventory walks lazily included routers.

- [x] 9.1 Declare each lifecycle route as D6's table gives it and record it in this task's
      note: submit and peer keyed by `operation_key`, reads `RERUN`. Each names its
      negotiation as its target, but `lifecycle_list`, a collection read with no
      target, whose filters `dispatch` folds into its resource today: they travel as
      the query, covered by `@query` (D25, D28). A route the table does not list stops
      the section (D39).

      *Declared:* `LIFECYCLE_ROUTES` (`kit/deal-lifecycle-contracts` 0.4.0): all five
      routes `RERUN`; `has_target` reads the route's `path_resource` (submit, seller read,
      peer and buyer read name their negotiation; `lifecycle_list` none, its filters the
      query); `create_lifecycle_router` builds each `RouteAdmission` from it. No route
      outside D6's table. Unit: `tests/unit/test_routes.py`, 57 passed.
- [x] 9.2 Declare and bind the shared route services' operations (deal-control routes,
      lifecycle routes, pool overrides) as D6's table gives them, each naming whether it
      has a target (the plan's preamble): among them trading, listing and lifecycle-loop
      pause and resume, the pool-override `PUT` and `DELETE`, force-accept, admin reserve
      and release, run-cycle and projection refresh `RECORDED`. Record them in this
      task's note; a route the table does not list stops the section (D39).
      Rebuild the stage-event route service, `StageEventRouteService` in
      `kit/storefront/src/market_storefront_kit/deal_control_routes.py`, as a page read
      (D45, D46): remove `signed_resource`, `_EVENT_QUERY`, `resume_point` and `stream`;
      add the one stream check every storefront calls after admission and before
      `page`, refusing a `stream` value other than `false` with
      `DealControlRouteError(400, …)` naming polling, and admitting it absent or
      `false`. In `docs/configuration.md`, the `emit_event` row drops "and its SSE
      stream" (D45).
      Verify by `kit/storefront` and `kit/pool-overrides` suites, and an application
      integration test through the storefront client: a delayed exact retry of a listing
      pause after a later resume answered with the recorded outcome, the listing left
      resumed (marketplace-identity "A delayed retry of an absolute setter follows a later
      write"; storefront-publication "Exact retry of an administrator setter").
      `kit/storefront`'s unit suite proves the stream check: `stream=true`, `stream=0`
      and `stream=TRUE` refused 400, an absent or `false` value admitted, and no page
      read on a refusal.

      *Declared and bound:* `kit/storefront` has no route-contract table for the shared
      deal-control, lifecycle-loop and trading routes, so each storefront declares them
      where it binds them, from D6's table (9.3–9.5). `kit/pool-overrides` (0.4.0)
      `POOL_OVERRIDE_ROUTES`: put and delete `RECORDED`, get `RERUN`, each targeting the
      address; list `RERUN`, no target, filters the query; all `admin`. Get and list share
      `GET /api/v1/admin/pool-overrides`, so they bind through the core's new
      `ContractAdmission`, fed by `pool_override_contract(method, query_items, body)`
      (outside the plan, in `kit/authenticated-requests`: a dependency-form admission whose
      contract binds each request's operation and resource; library integration
      `test_contract_admission.py`). `StageEventRouteService` is a page read
      (`signed_resource`, `_EVENT_QUERY`, `resume_point`, `stream`, `poll_seconds` gone);
      `check_stream(stream)` admits only absent or exactly `false`, else
      `DealControlRouteError(400, "event streaming is unsupported; poll the page read")`.
      `docs/configuration.md`'s `emit_event` row updated.
      Evidence: unit `test_deal_control_routes.py` (`stream=true`, `0`, `TRUE` refused;
      absent and `false` answered; no page read on a refusal is proven through each
      storefront's handler, 9.12, 9.15, 9.17); `kit/storefront` 148, `kit/pool-overrides`
      85 passed. Application integration (VM `test_listings_api`): a delayed exact retry of
      a listing pause after a later resume answered with the recorded pause, the listing
      left resumed.
- [x] 9.3 Declare every VM storefront route as D6's table gives it; credential-bearing
      and contact-bearing routes `RERUN` recording no body (D38); each operation names
      whether it has a target (the plan's preamble). The lifecycle-loop `pause` and
      `resume` paths precede the lifecycle router's
      `/api/v1/admin/lifecycle/{negotiation_id}` in the route table (D39). The negotiation
      list names its listing alone. The stage-event read names none. Their filters,
      folded into the resource today (`admin_identity.py`'s
      `_negotiation_list_resource`, `StageEventRouteService.signed_resource`), travel
      as the query (D25, D28); the stage-event read keeps its `stream` parameter for
      the kit's stream check and stops reading `Last-Event-ID` (D45). Record the
      declarations in this task's note; a route the table does not list stops the
      section (D39).

      *Declared* through `market_storefront/admission.py` (`admission(...)` over
      `RouteAdmission`; `contract_admission(...)` over `ContractAdmission` for the pool
      overrides); the introduction routes take `INTRODUCTION_ROUTES`. Target in parentheses:
      - `RECORDED`: `admin_pause`, `admin_resume`, `admin_pause_lifecycle_loops`,
        `admin_resume_lifecycle_loops`, `admin_refresh_site_projections`,
        `admin_reserve_capacity`, `admin_release_reservations`, `create_listing` (none);
        `admin_run_lifecycle_cycle` (the loop); `admin_pause_listing`,
        `admin_resume_listing`, `close_listing`, `refund_listing`, `claim_listing`,
        `arbitrate_listing`, `reclaim_listing` (buyer) (the listing);
        `admin_delete_introduction_payloads` (obligation); `admin_advance_negotiation`,
        `admin_force_accept_negotiation` (`{listing}/{neg}`); `negotiate_new` (the body's
        `listing_id`); `negotiate_continue` (negotiation); pool-override put and delete
        (the address).
      - `RERUN` with a target, no body recorded where the answer carries a credential or
        contact: `settle_escrow`, `settle_status`, `refund_settlement`, `deal_heartbeat`,
        `introduction_start` (the body's `obligation_ref`), `introduction_read` (buyer and
        seller), `admin_interrupt_deal`, `admin_rotate_identity`, `admin_retire_identity` (the
        body's `quote(authority)/quote(subject)`), `fulfillment_capacity_released`
        (service; the body's reservation), `lease_ended` (service),
        `admin_evaluate_negotiation`, `admin_verify_settlement`,
        `admin_evaluate_settlement`, `admin_dry_run_lifecycle_cycle`,
        `admin_list_negotiations` (its listing alone, the buyer filter the query),
        `admin_get_negotiation`, `admin_settle_wait`; pool-override get; the kit's
        lifecycle routes.
      - `RERUN`, no target: `admin_time`, `admin_system_status` (admin or service),
        `admin_system_events` (filters the query, `stream` kept for the kit's check, no
        `Last-Event-ID`), `admin_identity_status`, `lifecycle_list`, pool-override list.
      - Unauthenticated: `/health`, `/api/v1/system/health` (as 9.4's note reads it), the
        public listing reads, the OpenAPI pages.
      - The lifecycle-loop pause and resume precede the lifecycle router's
        `/{negotiation_id}`.

      The four middlewares and `admin_auth.py` are removed. No route outside D6's table.
      Unit (`tests/unit/test_route_declarations.py`): every route of the built application
      against this table, each admitting once, the unauthenticated marks, the route order.
- [x] 9.4 Declare every bare-metal storefront route as D6's table gives it, naming
      whether each operation has a target (the plan's preamble), replacing `CREDENTIAL_CAPABLE_ROUTES` and `without_access_material` with
      `RERUN` declarations that record no body. The negotiation list names its listing
      alone and the stage-event read none, their filters (`api.py`'s
      `_negotiation_list_resource` and stage-event resource) travelling as the query
      (D25, D28); the stage-event read gains the `stream` parameter for the kit's
      stream check and stops reading `Last-Event-ID` (D45). The lifecycle-loop `pause`
      and `resume` paths precede the lifecycle router's `/{negotiation_id}` route (D39). Record the declarations in this task's
      note; a route the table does not list stops the section (D39).

      *Declared* in `api.py`'s one route table, `STOREFRONT_ROUTES`, every route added by
      `build_storefront_routers(core, time_route=...)` with its `RouteAdmission`. Target
      in parentheses:
      - `RECORDED`: `close_listing` (seller), `admin_pause_listing`,
        `admin_resume_listing` (the listing); `negotiate_new` (the body's `listing_id`);
        `negotiate_continue` (negotiation); `admin_force_accept_negotiation`
        (`{listing}/{neg}`); `admin_reserve_capacity`, `admin_pause`, `admin_resume`,
        `admin_pause_lifecycle_loops`, `admin_resume_lifecycle_loops` (none);
        `admin_run_lifecycle_cycle` (the loop); `admin_delete_introduction_payloads`
        (obligation); pool-override put and delete.
      - `RERUN`, no body recorded where the answer carries a credential or contact
        (replacing `CREDENTIAL_CAPABLE_ROUTES` and `without_access_material`):
        `introduction_start` (buyer; the body's `obligation_ref`), `introduction_read`
        (buyer or seller),
        `settle_escrow`, `settle_status`, `bare_metal_fulfillment_status`, `_access`,
        `_result` (buyer; negotiation), `refund_settlement` (seller), lease-ready evidence
        (`resolve_bare_metal_lease_ready_evidence`; buyer, seller or admin; its digest),
        `admin_system_status` (admin or service; none), `admin_system_events` (none;
        filters the query, taking `stream`, no `Last-Event-ID`),
        `admin_list_negotiations` (its listing alone), `admin_get_negotiation`
        (`{listing}/negotiations/{neg}`), `admin_evaluate_negotiation`,
        `admin_verify_settlement`, `admin_evaluate_settlement`, `admin_settle_wait`
        (escrow), `admin_interrupt_deal` (negotiation), `fulfillment_capacity_released`
        (service; the body's reservation), `lease_ended` (service; the path's
        reservation), `admin_rotate_identity`, `admin_retire_identity` (the body's
        `quote(authority)/quote(subject)`), `admin_identity_status`, `admin_time` (none),
        `admin_dry_run_lifecycle_cycle` (the loop); pool-override get and list; the kit's
        lifecycle routes.
      - Unauthenticated: `/health`, `/api/v1/system/health`, `/api/v1/listings`,
        `/api/v1/listings/{listing_id}`, the OpenAPI pages. `/api/v1/system/health` is
        read as D6's "Health … unauthenticated on every authority", though D3's list
        names it only for the API-credits service: the review may confirm.
      - The lifecycle-loop pause and resume precede the lifecycle router's submit route.

      No route outside D6's table. Unit (`tests/unit/test_route_declarations.py`, 5):
      every declaration, the pool-override contract routes, the unauthenticated set
      exactly, the time route, the pause/resume order.
- [x] 9.5 Declare every API-credits storefront route as D6's table gives it, naming
      whether each operation has a target (the plan's preamble); `publish-from-quota` and the shared `RECORDED` routes are `RECORDED`. The
      negotiation list names its listing alone, its buyer filter
      (`admin_auth.py`'s `negotiation_list_resource`) travelling as the query (D25,
      D28); the stage-event read names none, its filters travelling as the query, and
      reads no `Last-Event-ID` (D45). `settle` and `settle_status` are `RERUN` recording no body, their answers
      carrying the buyer's API key (D38). Record the declarations in this task's note; a
      route the table does not list stops the section (D39).

      *Declared* in `apicredits_storefront/admission.py` (`storefront_core`, `ROUTES`,
      `admission(operation)`). Target in parentheses:
      - `RECORDED`: `create_listing` (publish-from-quota, seller), `admin_pause`,
        `admin_resume`, `admin_pause_lifecycle_loops`, `admin_resume_lifecycle_loops`
        (none); `admin_pause_listing`, `admin_resume_listing` (listing); `negotiate_new`
        (the body's `listing_id`); `negotiate_continue` (negotiation);
        `admin_advance_negotiation`, `admin_force_accept_negotiation` (`{listing}/{neg}`);
        `admin_run_lifecycle_cycle` (the loop).
      - `RERUN`: `admin_system_status`, `admin_system_events` (filters the query, no
        `Last-Event-ID`), `admin_time` (none); `close_listing` (seller; listing);
        `admin_list_negotiations` (its listing alone, its buyer filter the query);
        `admin_get_negotiation`; `settle_escrow`, `settle_status` (buyer; escrow), no body
        recorded, their answers carrying the buyer's API key; `admin_settle_wait` (escrow,
        its timeout the query); `refund_settlement` (seller; negotiation);
        `admin_dry_run_lifecycle_cycle` (the loop).
      - Unauthenticated: `/health`, `/api/v1/system/health` (as 9.4's note reads it), the
        public listing reads, the OpenAPI pages.
      - Publish-from-quota names no resource (it had signed the seller's principal as a
        constant), so `seller_resource` and `ApiCreditListingClient`'s `seller=` go.
      - SQLite check, by reading the code: the negotiation rounds and publish-from-quota
        write in several transactions, as D6's table says; listing pause and resume write
        one, resume then calling the registry; the toggles write process memory.

      No route outside D6's table. Unit (`tests/unit/test_route_declarations.py`, replacing
      `test_admin_auth.py`): every route declared or marked, the core installing over them.
- [x] 9.6 Replace `core_storefront.auth`'s request authentication, `ReplayStore` and the
      SQLite client's `claim_replay` and `record_replay_outcome` with the core, its store
      on the storefront's database through the `sqlite3` store, and install the core's
      application wrapper, its fallback and route inventory, over each storefront's whole
      application through `install` (D3): the VM, bare-metal and API-credits storefronts'
      composition, and every test or example that builds a storefront application. An
      application built from the lifecycle router alone — `kit/deal-servicing`'s
      examples and integration tests, `domains/vms/storefront/examples/payment_smoke.py`,
      `docs/attachments/lifecycle-routes/end_first_use.py` — installs a core over that
      application. The storefront's evidence capture takes records from the admission and
      the signed outcome, not headers (D23). Give every storefront the sweep from its
      lifespan. Verify by `core/storefront`'s integration suite:
      - a storefront route raising after authentication answered with a signed 500 its
        typed client verifies (marketplace-identity "A storefront route raises after
        authentication");
      - a captured negotiation message whose record verifies through the evidence
        verifiers;
      - a storefront composed with a route carrying no declaration or mark refusing to
        start, naming it.

      *Done:* `core_storefront/admission.py`: the role constants, `ADMIN_TIME_OPERATION`,
      `STOREFRONT_UNAUTHENTICATED_PATHS`, `AnyVerifiedPrincipal` (the buyer role's trust;
      routes check the principal against the body, durable owner or Agreement, 403),
      `SignedOutcomeCaptures` (dispatch by operation, a duplicate registration refused) and
      `storefront_admission_core(signer, trust, database_path, settings, captures)`, its
      `sqlite3` replay store on the storefront's own database. `core_storefront.auth` keeps
      only `AuthError`; the version 2 authentication, `ReplayStore`, the header constants,
      the SQLite replay methods and `tests/unit/test_auth.py` are gone. `kit/storefront`'s
      `StorefrontRouteHooks(routers, admission, unauthenticated=())` has no `middleware`
      hook; `build_composed_storefront_app` returns `install(app, admission,
      unauthenticated=Unauthenticated.of("/health", *extra))`, its lifespan running
      `admission.sweeping()`. Each storefront builds its core in its `admission.py`
      (trust: `admin` its active administrators, `seller` its signer, `service` its sites'
      peers, `buyer` any verified principal); every test and example building a storefront
      application moved, a partial application installing the core over itself. The
      OpenAPI description names the version 3 signature's fields.
      Outside the plan, in `kit/authenticated-requests`: the installed
      `AuthenticatedApplication` reads public attributes through to the wrapped application
      (`.wrapped`; unit `test_inventory.py`); the signed-outcome hook
      (`AdmissionCore.capture`) runs in a worker thread before the answer is sent, as a
      storefront's SQLite capture on the event loop would stall every request while another
      writer holds the lock (library integration `test_answers.py`).
      Evidence: unit `core/storefront` `test_admission.py` (dispatch, an unregistered
      operation not captured, a duplicate refused, the buyer trust) and `kit/storefront`
      `test_composition.py` (an `AuthenticatedApplication`, the sweep in the lifespan, an
      undeclared route refusing the build, an extra unauthenticated path served). Library
      integration (`core/storefront` `tests/integration/test_admission.py`, a minimal
      application over a migrated database): a recorded route's exact retry answered from
      the replay row; an untrusted administrator a signed 403; a signed 500 revealing
      nothing; `/health` unsigned; an undeclared route refusing install, naming it; through
      `StorefrontClient.authenticated_request`,
      `test_a_route_raising_after_authentication_answers_a_500_the_typed_client_verifies`
      and `test_a_negotiation_message_sent_through_the_typed_client_is_captured_as_records`
      (the real route's capture is 9.12's). `make -C core/storefront test`: 255 passed.
- [x] 9.7 Authenticate the lifecycle routes through the core's dependency form, the
      router taking the admission core its storefront composes, wherever
      `create_lifecycle_router` is built: the bare-metal and VM storefronts' `server.py`;
      the VM storefront's integration tests (`tests/recurring_world.py`,
      `test_spot_notice.py`, `test_vm_delivery_path.py`, `test_payment_settlement.py`);
      and the applications 9.6 names. Evidence is kept as records (D23):
      - `lifecycle_response` from the signed outcome;
      - the buyer's end request (`buyer-end-envelope:`) from the admission, in the
        ingress's transaction;
      - no headers in either.

      A refusal for a request with no request identity is answered unsigned. The buyer
      role's trust admits every verified principal and the route admits only the
      Agreement's buyer, as today, so a wrong buyer is refused by the route after
      admission, signed, its request ID reserved. Verify by `kit/deal-servicing`'s
      integration suite, binding a core over a test database migrated with 4.7's
      migration:
      - a replayed lifecycle request inside the skew refused by its reservation;
      - a `lifecycle_list` read stating no resource admitted, and one whose query an
        intermediary changed refused as an invalid proof;
      - a buyer read signed by a principal other than the Agreement's buyer refused with
        a signed 403;
      - each evidence item's record verifying through the evidence verifiers with the
        Agreement's parties;
      - a double-dispatch case per `RERUN` mutation.

      *Done:* `create_lifecycle_router(services, *, core)` (`kit/deal-servicing` 0.5.0) runs
      in the dependency form under its storefront's core; `LifecycleRouteServices` loses
      `signer` and `administrators`. The version 2 verification, the routes' own signing
      and the `"unauthenticated"` refusal identity are gone; a request with no request
      identity is answered unsigned by the core. A buyer route refuses a principal other
      than the Agreement's buyer with a signed 403 after admission, its request ID
      reserved. `lifecycle_list` reads its page selector from the query. Evidence as
      records, no headers: `lifecycle-request:` from the admission; `buyer-end-envelope:`
      by `DeliveryIngress.end_delivery(record, *, body)` in its transaction (an exact retry
      keeps the first copy); `lifecycle_response` through
      `lifecycle_outcome_capture(services)`, registered by the VM and bare-metal
      storefronts for `LIFECYCLE_OPERATIONS`, keeping only a known deal's answer to a
      request its buyer signed and running `verify_end_acknowledgement` on a 200
      end_delivery. Built over the core: both `server.py`, the VM tests named here and the
      router-only applications.
      Library integration (`kit/deal-servicing` `test_routes.py`, a real core over migrated
      SQLite, through `LifecycleClient` and `SellerLifecycleClient` over the version 3
      `StorefrontClient`, other commands and exact retries through `authenticated_request`
      or signed raw): a wrong-buyer read a signed 403 keeping nothing; the administrator
      role refused on buyer routes; a reused request ID with other content 409;
      `lifecycle_list` with no resource admitted, its query altered a signed 401, stating a
      resource 400; every evidence item verifying with the Agreement's parties; an unknown
      deal a signed 404; a request with no identity answered unsigned.
      `test_route_double_dispatch.py`: submit, commit, hint, end_delivery, the submit's
      moved-precondition variant, the completeness test. `make -C kit
      test-deal-servicing`: 149 passed, mypy clean, every first-use example run.
      *Differs from the plan:* a replayed request inside the skew is, on a `RERUN` route,
      an exact retry dispatched again (D5); the reservation's refusal of a reused request
      ID with changed content is proven instead. The double-dispatch snapshot leaves out
      `servicing_evidence_items`, each case checking that the retry added only
      lifecycle-request, lifecycle-response or buyer-end-envelope items.
      *Left as found:* `docs/attachments/lifecycle-routes/end_first_use.py`, run by no
      suite and broken before this section, now stops after the end-delivery
      acknowledgement on `EndDeliveryProgress.contested`, which the buyer kit no longer has.
- [x] 9.8 Make the end-delivery receipt records (D21, D22). `SignedEndDeliveryReceipt` holds
      a request record with its body and a response record with its body. A receipt
      stored under version 2, in a buyer's end journal or as an `end_delivery_receipt`
      item, still decodes by its `protocol`. `verify_end_acknowledgement` verifies both
      parts through `kit/identity`'s evidence verifiers, the response with no role, the
      Agreement's seller binding it. Deal-servicing's self-check calls it unchanged.
      Verify by unit tests (deal-lifecycle "A case export carries an acknowledgement", "A
      receipt kept before the cutover is verified"; marketplace-identity "An end
      acknowledgement's response is verified without a role"):
      - a version 3 receipt verified against the Agreement;
      - a 0.4.0 receipt's JSON decoded and verified;
      - a receipt whose response a principal other than the seller signed refused.

      *Done:* `SignedEndDeliveryReceipt.request` is `RequestRecord | AuthenticatedRequest`,
      `.response` `ResponseRecord | AuthenticatedResponse`, discriminated by `protocol`,
      JSON field names unchanged. `verify_end_acknowledgement` checks both parts only
      through the evidence verifiers, no version branch: the request with the Agreement's
      buyer, role `buyer`, `lifecycle_peer`, the negotiation; the response with the seller
      the only trusted principal and no role, answering that request ID with a 2xx;
      deal-servicing's capture calls it. Unit (`kit/deal-lifecycle`
      `test_acknowledgements.py`, both schemes; 88 passed): the three cases above (the
      wrong signer `wrong_principal`), a spliced response, a 409, a JSON round trip.
- [x] 9.9 Answer a recorded lifecycle submit first (D36): `seller.py:submit` answers an
      `operation_key` already recorded for its negotiation with the same request before
      the Agreement authority's credential availability and the other checks that govern
      a new submission. Verify by `kit/deal-servicing`'s integration suite (deal-lifecycle
      "A dispute submit is retried after its credential was removed"), with the
      moved-precondition variant of the submit's double-dispatch case.

      *Done:* `SellerServicing.submit` answers a command recorded under its
      `operation_key` with the same digest (`_recorded`, `_resubmit`) before the payee and
      credential checks; a dispute command whose credential was removed is answered
      `Pending` ("this operation key's submission is recorded; its outcome is read once the
      Agreement authority credential is restored"), since nothing records the authority's
      answer locally. Library integration (`test_routes.py`):
      `test_a_dispute_submit_retried_after_its_credential_was_removed_is_answered_as_recorded`,
      a new submission still refused; the moved-precondition variant in
      `test_route_double_dispatch.py`.
- [x] 9.10 Answer an applied identity rotation or retirement first (D36):
      `identity_authority.py:apply_rotation` answers a nonce applied with the same intent
      before proof expiry and the overlap bound, and `complete_rotation` answers "already
      retired" before "replacement still primary". Verify by `core/storefront`'s
      integration suite (marketplace-identity "An applied rotation is retried after its
      proofs expired"), and a retirement retried after a later rotation answered with its
      status.

      *Done:* `apply_rotation` looks up the nonce's applied intent first (the same intent
      answered with the subject's status, another refused); `complete_rotation` answers an
      already-retired identity first. Library integration (`core/storefront`
      `tests/integration/test_identity_authority.py`): an applied rotation retried after
      its proofs expired and a later rotation answered as applied, no second row; a new
      expired rotation refused; a retirement retried after a later rotation answered with
      its status. `test-before`: the two reorder tests fail at the base. The storefronts'
      rotate and retire double-dispatch cases: 9.12, 9.15.
- [x] 9.11 Answer an accepted heartbeat first (D36): `heartbeats.py:record_heartbeat`
      answers a heartbeat already stored for the same deal, principals and send time as
      recorded, before the skew and "newer" checks. Verify by `core/storefront`'s unit
      suite and the VM storefront's heartbeat integration test in 9.12
      (settlement-servicing "An accepted heartbeat is retried").

      *Done:* `record_heartbeat` first asks `HeartbeatStore.stored_heartbeat(deal_ref,
      sent_at)`; one stored with the same principals is answered as recorded. Unit
      (`core/storefront` `test_heartbeats.py`): an accepted heartbeat resent after a newer
      one, outside the skew, answered as recorded, nothing stored; the same send time under
      other principals judged anew (403); an older one still 409. `test-before`: the new
      case fails at the base. The VM's send time is the request's signed origin, which a
      re-signed exact retry keeps (9.12).
- [x] 9.12 Replace the four middlewares and every controller's `recorded_outcome`
      handling with the core, the Alkahest settle stage's replay of `recorded_outcome`
      among them; handlers needing to know a retry read `exact_retry`
      (`settle_controller`'s `refuse_after_end` on `settle_status`); the Alkahest settle
      stage answers the coordinator's existing job before its chain and mechanism checks
      (D36); negotiation evidence
      (`buyer-envelope:`, `seller-envelope:`) captured as records through the
      signed-outcome hook, no headers kept (D23). Verify by application integration tests
      through the typed client: the kept buyer request's and seller response's records
      verifying through the evidence verifiers (deal-lifecycle "A storefront keeps the
      buyer's signed opening"); a `negotiate_new` retry answered with the recorded outcome and no second
      negotiation; a credential-capable read retried after an end refused and no body
      recorded (marketplace-identity scenarios); a negotiation-list read whose buyer
      filter an intermediary changed refused as an invalid proof (D25); a settle retried
      after the escrow's chain state moved answered with its settlement and credentials;
      a heartbeat retried after its send time left the skew window answered as recorded
      (9.11); a double-dispatch case per `RERUN` mutation, with the moved-precondition
      variants, and the completeness test.
      The stage-event read (D45, D46): `controllers/system_controller.py`'s handler
      calls the kit's stream check and `page`, its `StreamingResponse` branch and
      `resume_point` call removed, and `admin_identity.py`'s `Last-Event-ID` refusal
      goes with the middleware. Its integration tests replace `test_admin_api.py`'s
      `test_an_event_read_the_signature_does_not_bind_is_refused` (market-composition
      "Storefront deal controls are kit-owned route services"):
      - a signed read with `stream=true` refused with a 400 the typed client's verifier
        accepts, the log not read;
      - a signed read with `since_id=40` and `Last-Event-ID: 90` answered with the page
        after event 40;
      - a signed read whose query an intermediary changed refused 401;
      - a signed read with an unknown parameter answered with its page.

      *Done:* `market_storefront.admission.core` (trust read per request: `admin` the active
      administrators, `initialize_administrator_identities` moved here; `seller` the
      signer; `service` every configured site's peers; `buyer` any verified principal).
      Every controller's `recorded_outcome` and stripped-body handling is gone; ownership
      checks run in the routes after admission, each a 403. `settle_status` reads
      `admitted.exact_retry` for `refuse_after_end`; the administrator reserve uses
      `admin:<admitted.record.request_id>`. Negotiation evidence is records
      (`VmDealLifecycle.capture_negotiation(outcome)` on `SignedOutcomeCaptures`). The
      Alkahest settle stage answers an existing job before its terms, chain and mechanism
      checks. The heartbeat's send time is the request's signed origin. The stage-event
      read calls `check_stream` then `page`; its stream branch and `Last-Event-ID` handling
      are gone. `install_admission(app)` wraps a partial application.
      Application integration through the typed clients: the kept records verifying
      (`test_negotiate_controller`); a `negotiate_new` exact retry answered from the
      recorded round, one thread; an altered buyer filter a signed 401
      (`test_negotiations_api`); a `settle_status` retry after an end refused 410, no
      outcome or credentials recorded (`test_vm_delivery_path`). Heartbeats
      (`test_deals_controller`, signed raw): an exact retry answered as recorded, a changed
      reuse 409, a retry outside the skew after a newer one answered as recorded. The
      stage-event read (`TestStageEventRead`, replacing
      `test_an_event_read_the_signature_does_not_bind_is_refused`): `stream=true` a signed
      400, the log not read; an altered query 401; `since_id=40` with `Last-Event-ID: 90`
      answered from event 41; an unknown signed parameter answered.
      Double dispatch: `settle_escrow`, `refund_settlement`, `deal_heartbeat`,
      `admin_time`, `admin_interrupt_deal` (9.14), `fulfillment_capacity_released`,
      `lease_ended` (`test_lifecycle_ends`' snapshot leaving out `servicing_delivery`, which
      every report re-drives), and the moved-precondition variants of
      `admin_rotate_identity` and `admin_retire_identity`; completeness
      (`tests/unit/test_double_dispatch_completeness.py`), excluding the dry runs and the
      kit-covered `lifecycle_submit`, `lifecycle_peer`, `introduction_start`. Busy writer
      (`test_lifecycle_database_execution.py`): the negotiation capture waits off the loop
      while another writer holds SQLite's lock, then keeps both records.
      *Differs from the plan:* the settle retried after the escrow's chain moved is proven
      at controller level
      (`tests/unit/test_settlement_start_authority.py::test_a_settle_retried_after_its_chain_left_is_answered_with_its_settlement`),
      since the VM suite has no in-process Alkahest mechanism or chain double; the payments
      path's settle retry is covered through the client.
- [x] 9.13 Sign the service-peer callback's refusals (D15), and prove the resent
      capacity-released notification: provisioning's sender, through the version 3
      storefront client, resends a notification hours later under the same request
      identity and origin, re-signed, and the storefront dispatches it again, converging
      on the released reservation (compute-provisioning-contract "The storefront's
      acknowledgement is lost"; marketplace-identity "A notification is retried after its
      reservation expired"). Verify by application integration tests: a malformed
      callback answered with a signed refusal; the resent notification.

      *Done:* the core signs the callback's refusals. Provisioning's sender passes the
      recorded origin (`deliver(event, *, origin)`,
      `notify_storefront_capacity_released(…, origin=)`); since the merge of `dev`
      (2026-11-30) the event store delivers it (`CapacityReleasedDestination`), its origin
      the instant `site.capacity_released` was recorded (`capacity_release_request_origin`).
      Application integration (VM `test_site_trust`): a notification resent four hours
      later under the same request ID and origin, re-signed, dispatched again and answered
      released; a malformed callback a signed 422. Provisioning: `test_deal_event_sink`
      (unit) and `test_ledger_lease_lifecycle` (integration) assert the origin; unit suite
      692, related integration modules 105 passed.
- [x] 9.14 Key the splitter-escrow interrupt (D40): `admin_controller.py`'s splitter
      branch goes through the same `operation_key` as the hosted branch, so the route is
      `RERUN`. Verify by an application integration test: an interrupt retried after a
      later write truncates nothing again.

      *Done:* the splitter interrupt is recognised by its operation key (the body's, or a
      digest of the request), recorded as a `splitter-interrupt:<key>` evidence item and
      answered from it before any check; `RERUN`. Application integration
      (`tests/integration/test_interrupt_retries.py`, through
      `StorefrontClient.admin_interrupt_deal(..., operation_key=..., request_id=...)`): an
      interrupt, a later escrow write, the exact retry: the database unchanged, the answer
      equal to a new request's under the key, the lease truncated once.
- [x] 9.15 Replace `response_auth.py` and `api.py`'s authentication with the core;
      seller-response evidence captured as a record through the signed-outcome hook, no
      headers kept (D23). Verify by application integration tests through the typed
      client: the fulfillment access route retried after an end refused with no body
      recorded; the `seller-response:` item's record verifying through the evidence
      verifiers with the seller's principal; a double-dispatch case per `RERUN`
      mutation and the completeness test.
      The stage-event read (D45, D46): `api.py`'s `read_events` takes the `stream`
      parameter, calls the kit's stream check before `page`, and stops reading
      `Last-Event-ID`. Its integration tests (market-composition "Storefront deal
      controls are kit-owned route services"):
      - a signed read with `stream=true` refused with a 400 the typed client's verifier
        accepts, the log not read;
      - a signed read with `since_id=40` and `Last-Event-ID: 90` answered with the page
        after event 40;
      - a signed read whose query an intermediary changed refused 401 (D25).

      *Done:* `response_auth.py` is removed and `api.py`'s authentication replaced by the
      core (`admission.py`: `RuntimeSlot`, filled by the lifespan since routes are declared
      before the runtime exists; `storefront_trust`; `bare_metal_admission_core` registering
      `seller_response_capture` and `lifecycle_outcome_capture`); ownership checks after
      admission; the administrator reserve keyed `admin:<request_id>`. The
      `seller-response:` item is a record, no headers, its first copy kept on a retry;
      `lease_ended` passes the site report without transport headers. `read_events` takes
      `stream`, calls `check_stream` before `page`, reads no `Last-Event-ID`.
      Application integration through the typed clients: the access route retried after an
      end refused, its replay row `rerun` with no outcome (`test_delivery_path.py`); both
      signed messages verifying as records
      (`test_http_negotiation.py::test_an_acceptance_keeps_both_signed_messages_as_records`);
      the stage-event read (`tests/integration/test_http_events.py`): `stream=true` a signed
      400, the log not read; `since_id=40` with `Last-Event-ID: 90` answered with events
      41–45; an altered query 401. `tests/integration/test_double_dispatch.py` (11): settle,
      refund, interrupt, `lease_ended`, `fulfillment_capacity_released`, `admin_time`,
      rotate and retire moved-precondition variants, `introduction_start` (signed raw)
      retried after a payload deletion answered as a fresh start, the seller told once;
      completeness, leaving out the dry runs and `LIFECYCLE_OPERATIONS`.
      Outside the plan: the capacity-released hook (`deal_controls.py`) rewrote the
      lifecycle row, bumped the delivery revision and logged a stage event on every repeat
      (found by its double-dispatch case); a repeat now writes nothing. An unsigned request
      is now 400 `unsupported_protocol`, unsigned, not 401.
- [x] 9.16 Answer an applied settle first (D36): the settle answers its settlement's
      status before `physical_terms`, so a listing changed or removed since does not
      refuse it. Verify by an application integration test: a settle retried after its
      listing changed answered with its settlement, and the double-dispatch case's
      moved-precondition variant.

      *Done:* `settle_payment` checks `physical_terms` only when verifying a new receipt;
      the Alkahest settle answers an adopted escrow before it, without re-persisting
      evidence. Application integration (`test_double_dispatch.py`'s moved-precondition
      variant): an Alkahest settle retried after its listing's machine changed answered with
      its settlement. *Left:* a payment settle retried after a listing change is still
      refused by the fulfillment drive's evidence-matches-listing check
      (`fulfillment_service._verified_evidence`), a delivery-integrity check rather than
      the settle precondition D36 names.
- [x] 9.17 Replace the four middlewares and `negotiate_controller`'s `recorded_outcome`
      handling with the core. `_prepare_alkahest_settlement` answers existing progress
      before `verify_escrow_against_plan` (D36). Verify by application integration tests through the typed
      client: a `publish-from-quota` retry answered with the recorded outcome and no
      second listing; a negotiation-list read whose buyer filter an intermediary changed
      refused as an invalid proof (D25); a settle whose answer carried the API key
      retried and answered from the settlement, no key in the replay store
      (marketplace-identity "A settlement answer carrying credentials is lost"); a settle
      retried after its escrow expired answered with its progress; a double-dispatch case
      per `RERUN` mutation and the completeness test.
      The stage-event read (D45, D46): `controllers/system_controller.py`'s handler
      calls the kit's stream check and `page`, its `StreamingResponse` branch and
      `resume_point` call removed. Its integration tests replace
      `test_trading_pause_api.py`'s parametrised refusal of the three queries
      (market-composition "Storefront deal controls are kit-owned route services"):
      - a signed read with `stream=true` refused with a 400 the typed client's verifier
        accepts, the log not read;
      - a signed read with `since_id=40` and `Last-Event-ID: 90` answered with the page
        after event 40;
      - a signed read whose query an intermediary changed refused 401.

      *Done:* the four middlewares and the recorded-outcome handling are removed; buyer
      ownership after admission (`_require_buyer`, 403); `time_controller` imports
      `ADMIN_TIME_OPERATION` from `core_storefront.admission`. The storefront keeps no
      signed-message evidence, so registers no capture. `_prepare_alkahest_settlement`
      answers from the obligation index its first verification recorded
      (`_verified_obligation_index`) before `verify_escrow_against_plan`. The stage-event
      read calls `check_stream` then `page`; its `StreamingResponse` branch, `resume_point`
      and `Last-Event-ID` handling are gone.
      Application integration through the typed client (`test_exact_retries.py`): a
      publish-from-quota retry answered as recorded, one listing; a settle answer carrying
      the API key retried, the credentials answered from the settlement, its replay row
      holding no status or body; double-dispatch cases for `settle_escrow`,
      `refund_settlement`, `close_listing`, `admin_time`, and completeness.
      `test_administrator_reach.py`: an altered buyer filter a signed 401.
      `test_trading_pause_api.py`'s refusal replaced: `stream=true` a verified 400, no page
      read; `since_id=40` with `Last-Event-ID: 90` answered with events 41–45; an altered
      query a signed 401.
      *Differs from the plan:* "a settle retried after its escrow expired" is library
      integration at the settlement coordinator (`tests/integration/test_settlement_retries.py`,
      the escrow verification and credits client doubled by name as its sibling tests do),
      since the storefront's suites have no Alkahest escrow settle path; `test-before`
      fails it at the base. A skewed pause or time-set is now 401, not 403; an unsigned
      request 400 `unsupported_protocol`.
- [x] 9.18 Move the storefront and deal-lifecycle clients to version 3:
      - `core/storefront-client`, sending its expected-authority set as the audience; its
        captures pass records through the seam (5a.6); replace its "reuse `request_id`"
        guidance with the declared resolution, and tell a caller answered
        `admission_unavailable` to retry the same request (D7). It builds every query
        through 5d.3's encoding, `@query` covering it (D25).
      - The deal-lifecycle client, `LifecycleClient`: its captures pass records through
        the seam (5a.6), and it builds the end receipt from the records of what it sent
        and verified.
      - `SellerLifecycleClient` and `SyncSellerLifecycleClient` keep sending through the
        storefront client's `authenticated_request`, now version 3, and their callers —
        the VM storefront's `deals` group (`groups/deals.py`), bare metal's
        `deals_cli.py`, and `kit/deal-servicing/examples/preempt_first_use.py` — are
        proven by their suites (`test_lifecycle_cycle.py`, `test_spot_notice.py`,
        `test_degraded_startup.py` on the VM storefront; `test_lifecycle_dispatch.py`,
        `test_spot_notice.py`, `test_unserviceable_startup.py` on bare metal;
        `kit/deal-servicing/tests/integration/test_preempt_first_use.py`).

      Verify by the clients' unit suites, their messages from 5a.7's fixture, and the
      suites named above.

      *Done:*
      - `core/storefront-client` (0.31.0) signs version 3 as `kit/site-client` does: the
        query by `encode_query`, the RFC 8785 body signed as sent, the audience
        `expected_publishers`, the response verified by `verify_market_response` before its
        status, an exact retry under a remembered request ID (up to 1024) repeating its
        origin, changed content, origin or signer refused locally; captures pass both
        records, no headers. The version 2 header constants, `_query_resource` and
        `ADMIN_TIME_RESOURCE` are gone; `build_authenticated_request` and
        `verify_authenticated_response(..., body: bytes) -> ResponseRecord` keep their
        names. `authenticated_request` documents each declaration's exact-retry resolution
        (recorded: answered within the retention, then 410 `exact_retry_expired`; re-run:
        run again) and a 503 `admission_unavailable` as asking for the same request again.
        `notify_capacity_released` takes `origin=`. An operation states a resource exactly
        when it acts on one object (`admin_reserve_capacity` none). Unit: 81 passed, every
        storefront double verifying under version 3 (`tests/storefront_double.py`).
      - `LifecycleClient` (`kit/deal-lifecycle-client` 0.3.0) signs version 3 itself,
        repeating a remembered origin, verifies with `verify_market_response`, captures
        both records and builds the end receipt from them with their exact bytes; the seller
        clients send through `authenticated_request`, `lifecycle_list` with its page
        selector as the query. Unit and example: 6 passed.
      - The callers named above pass under version 3, with bare metal's `deals_cli` tests.
- [x] 9.19 Move `core_buyer`'s negotiation client and every buyer plugin to version 3, the
      audience from `expected_response_principals`. Captures pass records through the seam
      (5a.6). The run log records version 3 request identities for recovery. Any query
      is built through 5d.3's encoding (D25). Verify by the buyer suites, including
      run-log recovery.

      *Done:* `core_buyer._authenticated_json` (`core/buyer` 0.9.0) signs with
      `sign_market_request` addressed to `expected_response_principals`, verifies with
      `verify_market_response` before the status (an unsigned or partly signed answer
      refused naming its status and the missing fields), and captures both records, no
      headers; `expected_response_role` and the version 2 header constants are gone, and
      `timestamp=` becomes `origin=` on `_authenticated_json`,
      `orchestration._signed_json`, `signed_storefront_json`. `submit_settlement_request`
      repeats one request ID and origin per attempt; bare metal's
      `BareMetalFulfillmentTransport` remembers its last 1024 request IDs' origins. The
      run log records no request identity under either version and recovery never re-sends,
      so nothing in it was version-specific; no buyer request carries a query. The VM,
      bare-metal and API-credits buyers (0.14.0, 0.10.0, 0.9.0) follow, their seller
      doubles under version 3 (core/buyer `test_identity_http.py`,
      `test_settlement_progress_privacy.py`; the VM buyer's `identity_helpers.py` and the
      header assertions of `test_buyer_client.py`, `test_buyer_client_resume.py`,
      `test_aggregation_policy.py`, `test_buy_orchestrator.py`; bare metal's
      `test_run_log_recovery.py` and an exact-retry origin test; API credits'
      `test_negotiation_flow.py`, `test_negotiate_cli.py`). Suites: core/buyer 190, VM
      buyer 337, bare-metal buyer 88, API-credits buyer 35 passed, run-log recovery
      included.
- [x] 9.20 Keep the buyer's evidence as records (D23). The buyer store captures a record,
      its body and the expected principals, and keeps no headers. Its acceptance lookup
      and case export read version 3 records and stored version 2 items alike. Verify by
      `kit/deal-lifecycle-buyer`'s suites (deal-lifecycle "A buyer accepts", "The buyer's
      transport verifies an acceptance"):
      - a version 3 acceptance captured and found as the commitment's acceptance;
      - a 0.4.0 evidence record's version 2 items still found and exported;
      - a case export's items verifying through the evidence verifiers.

      *Done:* `FileEvidenceStore.capture` (`kit/deal-lifecycle-buyer` 0.4.0) keeps a version
      3 record in the item's context under `request` or `response`, with
      `expected_principals`, `producer` and `digest`, no headers; version 2 items keep
      their shape. The acceptance lookup counts a captured `response` record and version 2
      items with role `seller`; `retained_message(item)` hands the verifiers either.
      Library integration (`test_export.py`, both versions): the three cases above;
      `test_end_recovery.py` for both versions. Suite: 62 passed.
- [x] 9.21 Move the suites in other packages that double the storefronts' version 2 wire
      to version 3: each signs or verifies a storefront request or answer under version
      2, or imports `core_storefront.auth`'s version 2 request code, against the
      installed clients. Any such suite the functional checks find, the end-to-end
      harness's included where `make test-e2e-unit` runs it, moves here, named in this
      task's note; section 15 keeps the rest of the harness (15.6). If 15.3's VM buyer
      pricing cannot pass behind this section, it moves here too, its move recorded in
      this task's note. Verify by those suites passing, via `make test-domains`, `make
      test-kits` and `make test-e2e-unit`.

      *Done:* moved to version 3, against the installed clients:
      - the VM storefront: `test_admin_api`, `test_deals_controller`,
        `test_time_controls`, `test_lifecycle_acceptance`, `test_storefront_client` (now the
        typed client), `test_vm_delivery_path`, `test_site_projection_state`, and every
        harness that mounted the middlewares (`publication_app.py`, `recurring_world.py`,
        `test_listings_api`, `test_negotiate_controller`, `test_negotiations_api`,
        `test_settle_controller`, `test_site_trust`, `test_lifecycle_admin`,
        `test_lifecycle_ends`, `test_introduction_origins`, `test_payment_settlement`,
        `test_administrator_reach`); `test_admin_auth.py`, `test_identity_dispatch.py`,
        `test_service_peer_identity.py` removed;
      - the bare-metal storefront: `test_http_negotiation.py`, `test_http_settlement.py`,
        `test_http_system.py`, `test_time_controls.py`, `test_delivery_path.py`,
        `test_deal_controls.py`, through a new `tests/signed_requests.py`;
      - the API-credits storefront: `test_administrator_reach`,
        `test_credits_buy_selection`, `test_credits_negotiate_cli`,
        `test_exact_selection_api`, `test_force_accept_api`, `test_lifecycle_status`,
        `test_payment_settlement`, `test_time_controls`, `test_trading_pause_api`,
        `test_lifecycle_routes`, `test_listing_publication_client`,
        `test_alkahest_release_conditions`, through `tests/admission.py`;
        `test_admin_auth.py` removed;
      - the buyer doubles of 9.19; `core/storefront`'s own (9.6);
      - `e2e-tests/tests/unit/test_lane_time.py`'s wire storefront. The harness's smoke
        and scenario signers stay section 15's (15.6): `make test-e2e-unit` does not run
        them.

      15.3's recovered-pricing check moved here: `pricing_record.verify_recovered_pricing`
      (`domains/vms/buyer`) reads version 2 and version 3 items through the evidence
      verifiers and `retained_message`; its publication check stays 15.3's. Suites: VM
      storefront 1169 unit (1 skipped) and 671 integration, bare metal 721, API-credits
      storefront 313, the API-credits domain aggregate, the VM buyer 337, `make
      test-e2e-unit` 1334 passed.
- [x] 9.22 Migrations (D9, D37):
      - add the kit's replay-table migration to core storefront's chain, and a
        space-freeing migration dropping `auth_replay_reservations`;
      - remove the lifecycle transport rows: the routes stop writing
        `_lifecycle_transport` rows into `servicing_operations`, since the core's
        reservation replaces them; `kit/deal-servicing` exports the deletion of those
        rows, and the VM and bare-metal storefronts' chains append it as a space-freeing
        migration (section 5's declaration), leaving every other operation row and
        evidence item.

      Verify by each storefront's migration-chain test from its floor fixture, and from
      a database holding the 0.4.0 table and the transport rows, the file compacted
      after (deployment-state "A storefront upgrades from marketplace 0.4.0", "A
      storefront upgrades with lifecycle transport rows").

      *Done:* `core_storefront.migrations.ADMISSION_MIGRATIONS` holds the kit's
      `SQLITE_REPLAY_TABLE_MIGRATION`, then `20261129_001_drop_auth_replay_reservations`
      (`frees_space`), appended by the VM, bare-metal and API-credits chains. The lifecycle
      routes no longer write `_lifecycle_transport` rows; `market_deal_servicing` exports
      `delete_lifecycle_transport_rows(conn)` (with `LIFECYCLE_TRANSPORT_NEGOTIATION`,
      `LIFECYCLE_TRANSPORT_ROWS_DELETION`), appended `frees_space` by the VM
      (`20261129_002_vm_lifecycle_transport_rows_deleted`) and bare-metal
      (`bare-metal-storefront-0022-lifecycle-transport-rows-deleted`) chains. Library
      integration, each `test_migration_chain.py`: from the floor fixture (API credits,
      with no floor, from its previous head), 2,000 `auth_replay_reservations` rows
      dropped, `authenticated_request_replay` added, the file compacted under a quarter;
      20,000 transport rows deleted, another operation row and an evidence item kept,
      compacted under half. VM 17 and bare metal 13 cases passed.
- [x] 9.23 Add the retention and sweep-interval settings to core storefront's settings,
      through `kit/config`'s values-schema generator into each storefront chart's schema.
      Verify by the configuration tests and the generated-schema test.

      *Done:* each storefront reads `[authenticated_requests]`
      `recorded_outcome_retention_seconds` and `replay_prune_interval_seconds` (positive
      whole seconds, 86400 by default, anything else refused naming the key) through
      `core_storefront.admission.authenticated_requests_settings`, documented in each
      `settings.toml`; the generators wrote `helm/charts/storefront/values.schema.json`,
      `helm/values.schema.json` and `helm/charts/bare-metal-storefront/values.schema.json`
      (API credits has no chart). Unit: the VM's and bare metal's `test_config_loader.py`
      and `test_values_schema.py`, API credits' `test_authenticated_requests_settings.py`.
- [x] 9.24 Verify the section:
      - `make test-core`, for the core storefront, its client, the buyer and the
        aggregation client;
      - `kit/deal-servicing`, `kit/deal-lifecycle-contracts`, `kit/deal-lifecycle`,
        `kit/deal-lifecycle-client`, `kit/deal-lifecycle-buyer`, `kit/storefront`,
        `kit/pool-overrides`, `kit/contact-exchange` and `kit/config` suites (via `make
        test-kits`); the buyer kit is run because its ending verifies the receipt;
      - the VM, bare-metal and API-credits storefronts' suites and the buyer plugins'
        suites (via `make test-domains`);
      - `make test-e2e-unit`.

      End-to-end: `storefront`, `e2e_deal`, `e2e_vm_payment_deal`,
      `e2e_vm_dispute_ruled_end`, `e2e_vm_payment_purchase`, `e2e_vm_introduction`,
      `e2e_bare_metal_deal`, `e2e_bare_metal_mock_deal`, `e2e_bare_metal_payment_deal`,
      `e2e_credits_deal`, `e2e_deal_buyer_cli`, `e2e_buy` — evidence once section 16
      lands.

      *Done:* `change-workflow run pre-commit`: passed — the relock, then `make validate-local`
      (`check-packaging`, then `make test`: `make test-core`, `make test-kits`, `make
      test-domains`, `make test-e2e-unit`, the provisioning, registry and release-tooling suites
      among them), then the repository's checks. Focused runs are in each task's note.
      End-to-end: confirmed as planned — `storefront`, `e2e_deal`, `e2e_vm_payment_deal`,
      `e2e_vm_dispute_ruled_end`, `e2e_vm_payment_purchase`, `e2e_vm_introduction`,
      `e2e_bare_metal_deal`, `e2e_bare_metal_mock_deal`, `e2e_bare_metal_payment_deal`,
      `e2e_credits_deal`, `e2e_deal_buyer_cli`, `e2e_buy` — evidence once section 16 lands. No
      evidence is owed by validation: nothing here needs a push to produce.

Notes (section 9):

- **Stopped before 9.1 (2026-11-29); returned to planning.** As first planned, section 9
  could not pass a functional commit's checks alone: the seller lifecycle clients send
  through the storefront client's `authenticated_request`, then version 2, so the core
  would refuse every caller (the VM and bare-metal `deals` commands, their lifecycle
  integration suites, `kit/deal-servicing/examples/preempt_first_use.py`); and the
  dependency form needs the core's application wrapper, which `install` refused over a
  storefront with undeclared routes and which over a whole storefront would hold the
  VM's stage-event stream unsent. Nothing was implemented.
- **Planning (2026-11-29): one section, then back to design.** Section 10 could not
  commit alone either, and the storefronts' suites drive the buyer's client and store,
  so 9–13, 15.1 and 15.2 became this section (the section's intro); the recommended
  alternatives — the seller lifecycle client signing version 3 itself, section 9 after
  10, a wrapper scoped to the core's routes — were not taken. The stage-event read
  under version 3, which the permanent `market-composition` requirement described by
  the signed resource this change removes, went back to design and was settled by
  D45–D47 (planned into 9.2–9.5, 9.12, 9.15, 9.17; every stream request refused before
  the handler, so the whole-application wrapper never holds one). The design review of
  D45–D48 was waived (seq 181).
- **Implemented (2026-11-29), round 4's second session, with section 14.** Handoff:
  - Every storefront route admits in the dependency form (a middleware-form route table
    cannot sit beside the lifecycle router's `RouteAdmission`s), the pool overrides
    through `ContractAdmission`. The installed `AuthenticatedApplication` reads its
    application's attributes through, so tests keep `app.state` and
    `app.dependency_overrides`.
  - The signed-outcome hook runs in a worker thread before the answer is sent; a hook
    that raises keeps the answer from being sent. The storefronts' captures
    (negotiation evidence, `seller-response:`, `lifecycle_response`) are synchronous
    SQLite writes relying on that.
  - An unsigned request to a storefront is answered 400 `unsupported_protocol`,
    unsigned, where version 2 answered 401; a skewed request 401 where some routes
    answered 403.
  - Read as covered, not stopped on: each storefront's `/api/v1/system/health` is marked
    unauthenticated as health (D6), though D3's list names that path only for the
    API-credits service; the review may confirm. A lifecycle route's wrong buyer is
    refused by the route after admission, its request ID reserved (the buyer role's
    trust admits every verified principal). 9.9's `Pending` answer.
  - Left for section 15: the end-to-end harness's smoke and scenario signers
    (`e2e-tests/tests/smoke/test_storefront_smoke.py`,
    `e2e-tests/tests/e2e/roles/scenarios/vms/conftest.py`), which `make test-e2e-unit`
    does not run (15.6); `kit/deal-servicing/examples/first_use.py`'s version 2
    `sign_request` (15.7); `kit/delivery`'s webhook signing (15.4); the VM buyer's
    publication check (15.3's other bullets; its recovered-pricing check moved here,
    9.21).
  - For closeout's promotion and citations: `openspec/specs/storefront-publication/spec.md`
    cites `core/storefront/tests/unit/test_auth.py` and the VM's
    `test_service_peer_identity.py` and `test_identity_dispatch.py`, which this section
    removed; `docs/development/DEPLOYMENT_AND_CONFIG.md` still describes the stripped
    bodies of `auth_replay_reservations`, now dropped. No delta touches either.
  - Typed-client gaps the tests work around, recorded in the roadmap: the lifecycle
    clients name no seller command but a notice and take no request ID; the buyer's
    introduction client takes no request ID; no typed client sends the heartbeat
    (`send_heartbeat` goes through `core_buyer.orchestration._signed_json`, with no
    transport or request-ID seam) — the roadmap's row for production buyers building
    storefront requests by hand (`buyers-use-the-storefront-client`) covers it. Those
    tests sign raw or send through `authenticated_request`.
  - The fresh-context check's 27 places were fixed here (stale version 2 descriptions,
    a duplicated body-resource reader now the kit's `body_resource`, unreachable trust
    branches, tests at the wrong level or reading the wall clock, undeclared dev
    dependencies, stale buyer lower bounds, bare metal's rotate, retire and introduction
    cases that proved only idempotence, among others). Declined: the API-credits
    coordinator's doubles by name (9.17); closing the typed-client gaps; the nit on
    `kit/storefront` importing `core_storefront.admission`, the existing
    `arkhai-kit-storefront` → `arkhai-core-storefront` exception, whose owner
    (`kit-owned-storefront-auth-and-persistence`) composes this core.
  - `docs/attachments/lifecycle-routes/end_first_use.py`, `docs/attachments/vm-site-report`
    and `vm-admin-interrupt` and `domains/vms/storefront/examples/payment_smoke.py` are run
    by no suite; they were moved onto the core but not run end to end.
- Fix from implementation review 132 F1 (triage of round 4): two comments still described
  the removed stage-event stream. The VM storefront's failure-policy comment
  (`domains/vms/storefront/src/market_storefront/settings.toml`) now says `emit_event`
  writes a `stage_events` row, which the page read serves; `list_stage_events`'s
  `after_id` (`core/storefront/src/core_storefront/sqlite_client.py`) is documented as
  the cursor a polling reader passes. Comments only, no test level; no other SSE or
  event-stream reference remains outside changes' records. Evidence: `change-workflow run
  pre-commit` passed (`make validate-local` on tree `8573db304`, every suite, and `make
  check-repository`, each exit 0; the note's evidence lines were added after the run).
  End-to-end: none — comments change no behaviour.
- Fixes from pre-closeout review 144 (its triage, after the merge of `dev`):
  - F2: `send_capacity_released`'s docstring
    (`core/storefront-client/src/storefront_client/client.py`) now says provisioning
    retries the callback "from its durable event store", not "from its durable outbox";
    `_sign`'s generic "durable outbox" example stays. A docstring only, no test level.
    Left as `dev`'s behaviour: the storefront client raises an unverifiable 400, 404 or
    409 (a proxy's, say) with its status and no code, so the callback consumer abandons
    it as a refusal.
  - Evidence: `change-workflow run pre-commit` passed (`make validate-local` on tree
    `b4880351279e`, attempt `20261130T113839.026871Z`, every suite, and `make
    check-repository` with the change's strict OpenSpec validation, each exit 0; the
    evidence lines were added after the run).
    End-to-end: none — a docstring and the change's documents change no behaviour; the
    merged `HEAD`'s validation covers the commit.
  - F1: the physical-provisioning delta now modifies "The capacity-released callback is
    a consumer of the release event": a signed 409 coded `request_in_progress` refuses
    nothing and the callback stays pending, with a scenario; 17.9 names the four
    permanent descriptions of the callback's refusals that closeout rewrites to match.
    No code: 9.13's callback consumer already retries it (`deal_event_sink.py`, proven by
    `test_capacity_released_callbacks.py`).

## 10. The core storefront and its client on the admission core

*Replanned 2026-11-29:* every task moved to section 9, which moves the core storefront,
the three storefronts, the deal-lifecycle routes and their clients together, since no
smaller unit passes a functional commit's checks; none had started.

Moves core's storefront authentication and the storefront client onto the core, drops
core's replay table, and binds the kit route services (D3, D7, D9; storefront-publication
"Scheme-neutral storefront authorization"). Touches
`core/storefront/src/core_storefront/` (`auth.py`, `sqlite_client.py`'s replay methods,
`migrations.py`, `identity_authority.py` callers, settings),
`core/storefront-client/src/storefront_client/` (`auth.py`, `client.py`),
`kit/storefront/src/market_storefront_kit/deal_control_routes.py`, and
`kit/pool-overrides` route binding, `core/storefront/src/core_storefront/identity_authority.py`
and `heartbeats.py` (D36).

*Amended 2026-11-27* (D36, D39): 10.4 declares from D6's table; 10.5 and 10.6 added.

- [x] 10.1 (Moved to section 9, as 9.6.) Replace `core_storefront.auth`'s request authentication, `ReplayStore` and the
      SQLite client's `claim_replay` and `record_replay_outcome` with the core, its store
      on the storefront's database through the `sqlite3` store. The storefront's evidence
      capture takes records from the admission and the signed outcome, not headers (D23).
      Give every storefront the sweep from its lifespan. Verify by `core/storefront`'s
      integration suite:
      - a storefront route raising after authentication answered with a signed 500 its
        typed client verifies (marketplace-identity "A storefront route raises after
        authentication");
      - a captured negotiation message whose record verifies through the evidence
        verifiers.
- [x] 10.2 (Moved to section 9, as 9.22.) Add to core storefront's chain a space-freeing migration dropping
      `auth_replay_reservations` (D9); the kit's replay-table migration moved to 9.2,
      which first composes a storefront's core. Verify by each
      storefront's migration-chain test from its floor fixture and from a database holding
      the 0.4.0 table with rows, the file compacted after (deployment-state "A storefront
      upgrades from marketplace 0.4.0").
- [x] 10.3 (Moved to section 9, as 9.18.) Move `core/storefront-client` to version 3, sending its expected-authority set
      as the audience; its captures pass records through the seam (5a.6); replace its
      "reuse `request_id`" guidance with the declared resolution, and tell a caller
      answered `admission_unavailable` to retry the same request (D7). It builds every
      query through 5d.3's encoding, `@query` covering it (D25). Verify by its unit
      suite, its messages from 5a.7's fixture.
- [x] 10.4 (Moved to section 9, as 9.2.) Declare and bind the shared route services' operations (deal-control routes,
      lifecycle routes, pool overrides) as D6's table gives them, each naming whether it
      has a target (the plan's preamble): among them trading, listing and lifecycle-loop
      pause and resume, the pool-override `PUT` and `DELETE`, force-accept, admin reserve
      and release, run-cycle and projection refresh `RECORDED`. Record them in this
      task's note; a route the table does not list stops the section (D39).
      Verify by `kit/storefront` and `kit/pool-overrides` suites, and an application
      integration test through the storefront client: a delayed exact retry of a listing
      pause after a later resume answered with the recorded outcome, the listing left
      resumed (marketplace-identity "A delayed retry of an absolute setter follows a later
      write"; storefront-publication "Exact retry of an administrator setter").
- [x] 10.5 (Moved to section 9, as 9.10.) Answer an applied identity rotation or retirement first (D36):
      `identity_authority.py:apply_rotation` answers a nonce applied with the same intent
      before proof expiry and the overlap bound, and `complete_rotation` answers "already
      retired" before "replacement still primary". Verify by `core/storefront`'s
      integration suite (marketplace-identity "An applied rotation is retried after its
      proofs expired"), and a retirement retried after a later rotation answered with its
      status.
- [x] 10.6 (Moved to section 9, as 9.11.) Answer an accepted heartbeat first (D36): `heartbeats.py:record_heartbeat`
      answers a heartbeat already stored for the same deal, principals and send time as
      recorded, before the skew and "newer" checks. Verify by `core/storefront`'s unit
      suite and the VM storefront's heartbeat integration test in 11.2
      (settlement-servicing "An accepted heartbeat is retried").
- [x] 10.7 (Moved to section 9, as 9.23.) Add the retention and sweep-interval settings to core storefront's settings,
      through `kit/config`'s values-schema generator into each storefront chart's schema.
      Verify by the configuration tests and the generated-schema test.
- [x] 10.8 (Moved to section 9, as 9.24.) Verify the section: `make test-core`; `kit/storefront`, `kit/pool-overrides`,
      `kit/config` suites (via `make test-kits`).
      End-to-end: `storefront` — evidence once section 16 lands.

## 11. The VM storefront on the admission core

*Replanned 2026-11-29:* every task moved to section 9, which moves the core storefront,
the three storefronts, the deal-lifecycle routes and their clients together, since no
smaller unit passes a functional commit's checks; none had started.

Moves the VM storefront's middlewares and controllers onto the core and signs its
callback refusals (D3, D5, D6, D15). Touches
`domains/vms/storefront/src/market_storefront/middleware/` (`seller_auth.py`,
`admin_identity.py`, `buyer_auth.py`, `service_peer_auth.py`), `controllers/`
(`negotiate_controller.py`, `deals_controller.py`, `settle_controller.py`,
`introductions_controller.py`, `admin_controller.py`, `listings_controller.py`),
`settlement_stages.py`, and its tests.

*Amended 2026-11-27* (D36, D38–D40): 11.1 declares from D6's table, 11.2 carries settle's
reorder, 11.4 added.

- [x] 11.1 (Moved to section 9, as 9.3.) Declare every VM storefront route as D6's table gives it; credential-bearing
      and contact-bearing routes `RERUN` recording no body (D38); each operation names
      whether it has a target (the plan's preamble). The lifecycle-loop `pause` and
      `resume` paths precede the lifecycle router's
      `/api/v1/admin/lifecycle/{negotiation_id}` in the route table (D39). The negotiation
      list names its listing alone. The stage-event read names none. Their filters,
      folded into the resource today (`admin_identity.py`'s
      `_negotiation_list_resource`, `StageEventRouteService.signed_resource`), travel
      as the query (D25, D28). Record the declarations in this task's note; a route the
      table does not list stops the section (D39).
- [x] 11.2 (Moved to section 9, as 9.12.) Replace the four middlewares and every controller's `recorded_outcome`
      handling with the core, the Alkahest settle stage's replay of `recorded_outcome`
      among them; handlers needing to know a retry read `exact_retry`
      (`settle_controller`'s `refuse_after_end` on `settle_status`); the Alkahest settle
      stage answers the coordinator's existing job before its chain and mechanism checks
      (D36); negotiation evidence
      (`buyer-envelope:`, `seller-envelope:`) captured as records through the
      signed-outcome hook, no headers kept (D23). Verify by application integration tests
      through the typed client: the kept buyer request's and seller response's records
      verifying through the evidence verifiers (deal-lifecycle "A storefront keeps the
      buyer's signed opening"); a `negotiate_new` retry answered with the recorded outcome and no second
      negotiation; a credential-capable read retried after an end refused and no body
      recorded (marketplace-identity scenarios); a negotiation-list read whose buyer
      filter an intermediary changed refused as an invalid proof (D25); a settle retried
      after the escrow's chain state moved answered with its settlement and credentials;
      a heartbeat retried after its send time left the skew window answered as recorded
      (10.6); a double-dispatch case per `RERUN` mutation, with the moved-precondition
      variants, and the completeness test.
- [x] 11.3 (Moved to section 9, as 9.13.) Sign the service-peer callback's refusals (D15), and prove the resent
      capacity-released notification: provisioning's sender, through the version 3
      storefront client, resends a notification hours later under the same request
      identity and origin, re-signed, and the storefront dispatches it again, converging
      on the released reservation (compute-provisioning-contract "The storefront's
      acknowledgement is lost"; marketplace-identity "A notification is retried after its
      reservation expired"). Verify by application integration tests: a malformed
      callback answered with a signed refusal; the resent notification.
- [x] 11.4 (Moved to section 9, as 9.14.) Key the splitter-escrow interrupt (D40): `admin_controller.py`'s splitter
      branch goes through the same `operation_key` as the hosted branch, so the route is
      `RERUN`. Verify by an application integration test: an interrupt retried after a
      later write truncates nothing again.
- [x] 11.5 (Moved to section 9, as 9.24.) Verify the section: the VM storefront's unit and integration suites (via
      `make test-domains`).
      End-to-end: `e2e_deal`, `e2e_vm_payment_purchase`, `e2e_vm_introduction` —
      evidence once section 16 lands.

## 12. The bare-metal storefront on the admission core

*Replanned 2026-11-29:* every task moved to section 9, which moves the core storefront,
the three storefronts, the deal-lifecycle routes and their clients together, since no
smaller unit passes a functional commit's checks; none had started.

*Amended 2026-11-27* (D36, D39): 12.1 declares from D6's table, 12.3 added.

Moves the bare-metal storefront onto the core (D3, D5, D6, D36). Touches
`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/` (`api.py`,
`response_auth.py`, `runtime.py`, `settlement_stages.py`) and its tests.

- [x] 12.1 (Moved to section 9, as 9.4.) Declare every bare-metal storefront route as D6's table gives it, naming
      whether each operation has a target (the plan's preamble), replacing `CREDENTIAL_CAPABLE_ROUTES` and `without_access_material` with
      `RERUN` declarations that record no body. The negotiation list names its listing
      alone and the stage-event read none, their filters (`api.py`'s
      `_negotiation_list_resource` and stage-event resource) travelling as the query
      (D25, D28). The lifecycle-loop `pause` and `resume` paths precede the lifecycle
      router's `/{negotiation_id}` route (D39). Record the declarations in this task's
      note; a route the table does not list stops the section (D39).
- [x] 12.2 (Moved to section 9, as 9.15.) Replace `response_auth.py` and `api.py`'s authentication with the core;
      seller-response evidence captured as a record through the signed-outcome hook, no
      headers kept (D23). Verify by application integration tests through the typed
      client: the fulfillment access route retried after an end refused with no body
      recorded; the `seller-response:` item's record verifying through the evidence
      verifiers with the seller's principal; a stage-event read whose query an
      intermediary changed refused as an invalid proof (D25); a double-dispatch case per
      `RERUN` mutation and the completeness test.
- [x] 12.3 (Moved to section 9, as 9.16.) Answer an applied settle first (D36): the settle answers its settlement's
      status before `physical_terms`, so a listing changed or removed since does not
      refuse it. Verify by an application integration test: a settle retried after its
      listing changed answered with its settlement, and the double-dispatch case's
      moved-precondition variant.
- [x] 12.4 (Moved to section 9, as 9.24.) Verify the section: the bare-metal storefront's suites (via
      `make test-domains`).
      End-to-end: `e2e_bare_metal_deal`, `e2e_bare_metal_mock_deal`,
      `e2e_bare_metal_payment_deal` — evidence once section 16 lands.

## 13. The API-credits storefront on the admission core

*Replanned 2026-11-29:* every task moved to section 9, which moves the core storefront,
the three storefronts, the deal-lifecycle routes and their clients together, since no
smaller unit passes a functional commit's checks; none had started.

*Amended 2026-11-27* (D36, D38, D39): 13.1 declares from D6's table, and 13.2 carries
settle's reorder.

Moves the API-credits storefront onto the core (D3, D5, D6, D36, D38). Touches
`domains/apicredits/storefront/src/apicredits_storefront/middleware/` (`admin_auth.py`,
`seller_auth.py`, `buyer_auth.py`, `response_auth.py`), `controllers/` and its tests.

- [x] 13.1 (Moved to section 9, as 9.5.) Declare every API-credits storefront route as D6's table gives it, naming
      whether each operation has a target (the plan's preamble); `publish-from-quota` and the shared `RECORDED` routes are `RECORDED`. The
      negotiation list names its listing alone, its buyer filter
      (`admin_auth.py`'s `negotiation_list_resource`) travelling as the query (D25,
      D28). `settle` and `settle_status` are `RERUN` recording no body, their answers
      carrying the buyer's API key (D38). Record the declarations in this task's note; a
      route the table does not list stops the section (D39).
- [x] 13.2 (Moved to section 9, as 9.17.) Replace the four middlewares and `negotiate_controller`'s `recorded_outcome`
      handling with the core. `_prepare_alkahest_settlement` answers existing progress
      before `verify_escrow_against_plan` (D36). Verify by application integration tests through the typed
      client: a `publish-from-quota` retry answered with the recorded outcome and no
      second listing; a negotiation-list read whose buyer filter an intermediary changed
      refused as an invalid proof (D25); a settle whose answer carried the API key
      retried and answered from the settlement, no key in the replay store
      (marketplace-identity "A settlement answer carrying credentials is lost"); a settle
      retried after its escrow expired answered with its progress; a double-dispatch case
      per `RERUN` mutation and the completeness test.
- [x] 13.3 (Moved to section 9, as 9.24.) Verify the section: the API-credits storefront's suites (via
      `make test-domains`).
      End-to-end: `e2e_credits_deal` — evidence once section 16 lands.

## 14. Introduction starts re-run

Makes the introduction start `RERUN`, so an exact replay of a failed start completes it
and no contact is recorded (D6; introduction-delivery "Delivery fires once per reveal and
re-delivery is explicit"). Touches
`kit/contact-exchange/src/market_contact_exchange/introduction_routes.py` and its tests,
and the storefronts' introduction route declarations.

- [x] 14.1 Declare the introduction start, reads and reveal `RERUN`, and remove the
      start's recorded-outcome path, its failed-start answer still saying a new start
      completes it. A start whose introduction holds a record with the same buyer
      payload is answered from it before the seller's contact is resolved (D36). Verify
      by `kit/contact-exchange`'s integration suite: a failed start replayed exactly
      completes the reveal and dispatches the seller's side once; a completed start
      replayed dispatches nothing; a completed start replayed after the seller's
      configured contact changed answered from the stored reveal; no replay row holds a
      response body (introduction-delivery scenarios).

      *Done:* `kit/contact-exchange` 0.6.0's `INTRODUCTION_ROUTES`: the start (`POST
      /api/v1/introductions`, buyer, `RERUN`, target the body's `obligation_ref`), the read
      (buyer and seller, `RERUN`), `admin_delete_introduction_payloads` (admin,
      `RECORDED`); the recorded-outcome path is gone. *Differs from the plan:* a start
      whose record holds the same buyer payload takes the seller's contact from it but still
      goes through `persist`, so a deletion committing in between is answered 410
      (rationale: design.md, D36). Evidence: unit tests of the declarations and the
      changed-contact repeat; library integration
      `tests/integration/test_introduction_admission.py` (real `AdmissionCore`, migrated
      SQLite, signed and verified) covering each case named, `outcome_body` NULL throughout.
- [x] 14.2 Verify the section: `kit/contact-exchange` suites (via `make test-kits`) and
      the VM and bare-metal storefronts' introduction integration tests.
      End-to-end: `e2e_vm_introduction`, `e2e_bare_metal_introduction`,
      `e2e_bare_metal_unbacked_introduction` — evidence once section 16 lands.

      *Done:* `make -C kit test-contact-exchange`: 150 passed. The VM and bare-metal
      storefronts bind `INTRODUCTION_ROUTES`; their introduction integration suites pass
      under version 3 (VM `test_introduction_origins`; bare metal
      `test_http_introductions.py`, with an `introduction_start` double-dispatch case).
      End-to-end: confirmed as planned — `e2e_vm_introduction`, `e2e_bare_metal_introduction`,
      `e2e_bare_metal_unbacked_introduction`, evidence once section 16 lands.

## 15. Buyers, the harness, signed deliveries and the end of version 2 signing

*Amended 2026-11-29:* 15.1 and 15.2 moved to section 9, as 9.19 and 9.20, since the
storefronts' suites drive the buyer's negotiation client and store; 15.3–15.8 stay.

*Replanned 2026-11-27 against the reviewed design* (D21–D23); no task had been started.
15.2–15.6 are the former tasks, renumbered.

Moves every remaining signer onto version 3, and the buyers' evidence onto records. It
binds signed webhook deliveries to their endpoint and proves a typed client's time
advance beyond the skew. It removes version 2 request signing, leaving version 2
readable through the evidence verifiers (D2, D8, D9, D10a, D12, D21, D22, D23). Touches:
- `core/buyer/src/core_buyer/` (`negotiation_client.py`, `run_log.py`);
- the buyer plugins under `domains/vms/buyer`, `domains/bare_metal/buyer` and
  `domains/apicredits/buyer`, the VM buyer's `pricing_record.py` among them;
- `kit/deal-lifecycle-buyer/src/market_deal_lifecycle_buyer/store.py`;
- `kit/delivery/src/market_delivery/builtin/webhook_sink.py`;
- `e2e-tests/src/e2e_harness/` signing clients;
- `kit/identity`.

- [x] 15.1 (Moved to section 9, as 9.19.) Move `core_buyer`'s negotiation client and every buyer plugin to version 3, the
      audience from `expected_response_principals`. Captures pass records through the seam
      (5a.6). The run log records version 3 request identities for recovery. Any query
      is built through 5d.3's encoding (D25). Verify by the buyer suites, including
      run-log recovery.
- [x] 15.2 (Moved to section 9, as 9.20.) Keep the buyer's evidence as records (D23). The buyer store captures a record,
      its body and the expected principals, and keeps no headers. Its acceptance lookup
      and case export read version 3 records and stored version 2 items alike. Verify by
      `kit/deal-lifecycle-buyer`'s suites (deal-lifecycle "A buyer accepts", "The buyer's
      transport verifies an acceptance"):
      - a version 3 acceptance captured and found as the commitment's acceptance;
      - a 0.4.0 evidence record's version 2 items still found and exported;
      - a case export's items verifying through the evidence verifiers.
- [x] 15.3 Verify the VM buyer's pricing through the evidence verifiers (D21, D22). The
      retained pricing record copies `publication` and `updates`. The publication check
      reads `publication`, or `publisher_publication` in a record retained before the
      cutover, with the request verifier and the listing's publisher principals. The
      recovered-pricing check reads the buyer store's version 2 and version 3 items with
      both verifiers and the Agreement's parties. Verify by the VM buyer's integration
      tests:
      - an acceptance against a version 3 publication read through the registry client;
      - an acceptance against a pricing record retained under version 2 with the old key;
      - recovered pricing over a version 3 negotiation's evidence;
      - a publication record altered after signing refused.

      *Done:* `domains/vms/buyer` 0.14.0's `pricing_record.py` keeps `publication` and
      `updates` and checks `publication`, or `publisher_publication` in a record retained
      before the cutover, through `verify_request_evidence` (publisher principals, role
      `seller`, `listing.publish`); `verify_request` is gone; recovered pricing already read
      both versions (9.21). Evidence, unit:
      `test_registry_publication.py` (listing read through `SyncRegistryClient` over a
      verifying registry double; re-attributed publication refused),
      `test_per_period_acceptance.py`, `test_pricing_record.py` (altered publication
      refused); library integration over the buyer's `FileEvidenceStore`: recovered pricing
      over version 3 and version 2 evidence, each altered and refused, version 2
      items from `build_v2_evidence_item` (15.7). VM buyer: 348 passed.
      The buyer has no application and one flat test suite (a gap recorded in
      `openspec/changes/README.md`). `test-before` could not build the buyer at the round's
      base (pins moved) and at `HEAD` fails at collection.
- [x] 15.4 Bind signed webhook deliveries to their endpoint by covering `@target-uri`
      (D10a). Verify by `kit/delivery`'s suite: a receiver verifies a delivery made for
      its endpoint and refuses one made for another (introduction-delivery "A signed
      delivery is sent to another receiver").

      *Done:* `kit/delivery` 0.3.0's `webhook_sink.py` signs version 3 with `target_uri` the
      configured URL (role `seller`, `introduction_delivery`, the obligation as target, no
      audience); dependants' pins moved. Unit `test_builtin_sinks.py`: a delivery for the
      receiver's endpoint accepted; another host, path or query refused `invalid_proof`.
      `make -C kit test-delivery`: 69 passed. *Outside the plan:*
      `openspec/specs/introduction-delivery/configuration.md` now says version 3 (in 17.9's
      promotion list).
- [x] 15.5 Prove a typed client's time advance beyond the skew through the core (D8,
      35 F1): a storefront at 1794822300 accepts a version 3 time-set signed with
      `created` and origin at 1794823200, moves, and answers signed at the new instant,
      while another operation 900 s skewed is refused (marketplace-identity "The harness
      advances past the skew", "Another operation arrives skewed"). Verify as an
      application integration test through the storefront client.

      *Done:* VM storefront
      `test_time_controls.py::test_a_time_set_signed_beyond_the_skew_moves_the_storefront_and_nothing_else_is_admitted`,
      two clocks in one process through the client's transport: the time-set admitted and
      the answer signed at 1794823200; the same status read admitted at 1794823200 and
      refused with a signed 401 at 1794824100, so the refusal is the skew's; the storefront
      stays at 1794823200. The VM time-control module: 6 passed.
- [x] 15.6 Move the end-to-end harness's signing clients to version 3, building any query
      through 5d.3's encoding (D25); `provisioning_test_client.py` moved in 7.7. Verify by `make test-e2e-unit`.

      *Done:* the two raw signers left sign version 3: the storefront smoke's status probe
      through `build_authenticated_request` (raw since two checks read a degraded 503's
      body), the VM scenarios' listing read (`signed_listing_read_headers`) through
      `sign_registry_request` (raw since it asserts 200 against 404); neither carries a
      query. `make test-e2e-unit`: 1334 passed, 1
      skipped, running neither read against a stack — the `storefront` and
      `e2e_deal_buyer_cli` scenarios are their proof, once section 16 lands.
- [x] 15.7 Remove version 2 request signing and acceptance from `kit/identity`, and the
      version 2 form of the capture seam. Keep version 2 verification inside the evidence
      verifiers (D9, D12). Confirm no package outside them imports version 2 request code.
      Verify by the `kit/identity` unit suite, a repository search, and `make test`.

      *Done:* `kit/identity` 0.6.0 drops version 2 signing, live verification and replay
      classification (`v2_signing.py` removed; `verification.py` keeps rotation
      verification); the version 2 envelopes and canonicalisers stay unexported for the
      evidence verifiers, the stored models and protocol names exported for decoding. The
      capture seam takes a record alone; the buyer store's item identity still hashes an
      empty header map, so items keep their IDs. *Outside the plan:* version 2 test
      fixtures `market_identity.fixtures.messages` (`build_v2_request`, `build_v2_response`,
      matching the committed vectors) and `market_deal_lifecycle_buyer.fixtures.evidence`
      (`build_v2_evidence_item`, pinned by `tests/unit/vectors/evidence_item_v2.json`,
      `test_evidence_fixture.py`). Repository search: no removed name imported outside
      `kit/identity`. Unit (`kit/identity`): 526 passed, with an export test over every
      removed name; `kit/deal-lifecycle-buyer` 64, `kit/deal-lifecycle` 88,
      `kit/authenticated-requests` 306, `kit/deal-servicing` 149 passed;
      `kit/deal-servicing/examples/first_use.py` signs version 3. *Left:*
      `core_buyer.run_log`'s `signature_protocol`, a run-log format marker 0.4.0 run logs
      carry that still names the version 2 protocol; changing it needs a run-log migration
      this section does not plan.
- [x] 15.8 Verify the section: the buyer, `kit/deal-lifecycle-buyer`, `kit/delivery`,
      `core/storefront` and `kit/identity` suites; `make test-e2e-unit`; `make test`.
      End-to-end: `e2e_deal_buyer_cli`, `e2e_buy`, `e2e_vm_payment_purchase`,
      `e2e_bare_metal_payment_deal` — evidence once section 16 lands.

      *Done:* `change-workflow run pre-commit` passed: `make validate-local`
      (`check-packaging`, `make test` with every named suite: VM buyer 348, bare-metal buyer
      88, API-credits buyer 35, `core/buyer` 190, `kit/deal-lifecycle-buyer` 64,
      `kit/delivery` 69, `core/storefront` 255, `core/storefront-client` 81, `kit/identity`
      526, VM storefront 1169 unit and 672 integration, bare metal 721, API credits 313,
      `make test-e2e-unit` 1334), the repository's checks and strict OpenSpec validation.
      End-to-end: confirmed as planned — `e2e_deal_buyer_cli`, `e2e_buy`,
      `e2e_vm_payment_purchase`, `e2e_bare_metal_payment_deal`, and `storefront` for the smoke
      probe 15.6 moved — evidence once section 16 lands. No evidence is owed by validation:
      nothing here needs a push to produce.

Notes (section 15):

- **Implemented (2026-11-29), with section 16.** Handoff:
  - `test-before` at the round's base needs the wheels named (`TEST_BEFORE_DIST`) or
    `--at HEAD`; the pre-commit checks fail if the worktree, `tasks.md` included, changes
    while they run.
  - `kit/delivery` 0.3.0 collides with `dev`'s 0.3.0; the merge with `dev` takes the next
    minor.
  - The fresh-context check's findings were fixed, but two: the VM buyer's flat test suite
    (a row in `openspec/changes/README.md`), and, declined, `kit/delivery`'s webhook tests
    patching `urllib.request.urlopen` — pre-existing, the sink offers no transport seam,
    and adding one is outside the plan.

## 16. The cutover proven end to end

Confirms the atomic cutover across the lanes (D9) and that every authority's route
inventory is complete. Touches no production code unless a lane exposes a defect, which
its fix and test land here.

- [x] 16.1 Run `make test` and `make check-packaging` on the whole tree: every
      authority's application-startup tests construct its admission core over its whole
      route table, so an incomplete route inventory fails them (D3). Verify by the
      commands' results, recorded in this task's note.

      *Done:* `change-workflow run pre-commit` on this tree (local evidence attempt
      `20261129T192222.110439Z`): `check-packaging` and `make test` passed, including every
      authority's startup and composition tests over its whole route table (sections 6, 7,
      9.3–9.7).
- [x] 16.2 Confirm the 0.4.0 upgrade path once more. A storefront, provisioning and
      registry database from the `marketplace-v0.4.0` floor fixtures migrate, the replay
      tables gone and the SQLite files compacted. The registry's version 2 publication
      evidence is carried under `publication` and still verifies, and the storefronts'
      lifecycle transport rows are gone. Verify by the migration-chain tests named in
      6.4, 7.10 and 9.22 run together.

      *Done:* library integration, run together: registry `test_migrations.py` 23 passed,
      provisioning `test_migration_chain.py` 13, VM storefront 17, bare-metal 13, API-credits
      6 — replay tables dropped, files compacted, lifecycle transport rows gone, evidence
      kept. The registry's carried version 2 publication is now a real one
      (`build_v2_request`, formerly a placeholder proof) that verifies through
      `verify_request_evidence` after migration; the VM buyer verifies one served under
      `publication`
      (`test_pricing_record.py::test_a_version_2_publication_the_registry_carried_under_publication_verifies`,
      unit; pricing tests 25 passed).
- [x] 16.3 Verify the section: the full local suites through the pre-commit functional
      checks.
      End-to-end: every lane's scenarios — `e2e_deal`, `e2e_buy`, `e2e_deal_buyer_cli`,
      `e2e_credits_deal`, `e2e_credits_payment_deal`, `e2e_bare_metal_deal`,
      `e2e_bare_metal_mock_deal`, `e2e_bare_metal_payment_deal`,
      `e2e_vm_payment_deal`, `e2e_vm_payment_purchase`, `e2e_vm_introduction`,
      `e2e_bare_metal_introduction`, `e2e_compute_dynamic_listings`, `registry`,
      `storefront`, `provisioning`, `provisioning_security`, `multi_registry` — the
      first commit on which they are evidence for the change.

      *Done:* the pre-commit functional checks and the repository's checks passed (16.1).
      End-to-end: confirmed as planned — every lane's scenarios listed above; this section's
      commit is the first on which they are evidence for the change. No evidence is owed by
      validation: nothing here needs a push to produce.

Notes (section 16):

- **Implemented (2026-11-29), with section 15, closing round 4.** No production code
  changed; the two test edits strengthen 16.2's proof. The round's validation runs the
  lanes, the first end-to-end evidence for the cutover.

## 17. Closeout

- [x] 17.1 Comment hygiene: run `make check-comment-hygiene`; any finding, or a comment
      the change added naming a review, decision or change, returns the change to
      implementation.
      `make check-comment-hygiene` passed: no change id, task number or change name
      outside `openspec/`. The comments the change added (`git diff 7a34a4e39...HEAD`,
      the merge base with `dev`) were read: none describes history or names a review,
      decision or change. The few naming "the cutover"
      (`domains/vms/buyer/tests/test_per_period_acceptance.py`, a registry migration
      test) describe version 2 records still read, in the words of `registry-
      discovery`'s scenario "A listing published before the cutover is read".
- [x] 17.2 Import placement: check the imports the change added (`git diff dev...` over
      `*.py`); a local import that should move returns the change to implementation.
      The imports the change added in `*.py` were checked. One is not at module level as
      a plain import: `fastapi.routing.iter_route_contexts` in `kit/authenticated-
      requests/src/market_authenticated_requests/application.py`, a module-level `try`
      that detects the feature, its reason in a comment. The rest are usage examples in
      fixture docstrings (`market_identity.fixtures.messages`,
      `market_deal_lifecycle_buyer.fixtures.evidence`). Nothing to move.
- [x] 17.3 Documentation compliance: re-check D1–D48 against
      `openspec/README.md`, "Documentation placement", and confirm every permanent
      document this closeout writes describes the current state with no wording relative
      to the change.
      D1–D48 checked against `openspec/README.md`'s placement table and the workflow's:
      each has its home in the design-promotion record. Capability narrative is in its
      companion, cross-system description in `ARCHITECTURE.md` and
      `DEPLOYMENT_AND_CONFIG.md`, rules that hold anywhere in
      `docs/guidance/engineering/`, operator procedure in the operator handbook,
      normative rules in the deltas. Every permanent document written here was scanned
      for change-relative wording, decision or finding ids and change names; `make
      check-doc-citations CHANGE=redesign-authenticated-requests` reports that no
      specification, guidance, architecture or handbook names a change.
- [x] 17.4 Narrative compression: shorten section 1–16 notes to final behaviour,
      validation evidence, deferred work and destinations; move any rationale not in
      `design.md` there first.
      Sections 1–16's notes shortened (`tasks.md` from 356 KB to 263 KB). Every task
      statement, `End-to-end:` and owed line, correction and deferral is kept; debugging
      narratives, intermediate attempts, handoffs later sections delivered and restated
      design were dropped. Rationale the notes held and `design.md` did not was moved
      there first: *Implementation* paragraphs under D3, D7, D8, D9, D11, D12, D33 and
      D36, implementation reviews 71 F1 (under D7) and 92 F1 (under D24), and section
      9's return (under D20). Four gaps the notes left with no owner are rows of the
      "Service-to-service trust and event delivery" campaign's "No change owns this yet"
      table: the release topology test's settings lines (6.9), `end_first_use.py` (9.7),
      a bare-metal payment settle retried after a listing change (9.16), and the run
      log's `signature_protocol` (15.7).
- [x] 17.5 Roadmap currency: in `docs/development/ROADMAP.md`, Goal 6's gap table,
      remove the row "Recorded responses kept for exact retry … are never bounded",
      now closed; the retention disclosure's scope in `contact-exchange-settlement` is
      unchanged and stays accurate. Record the update in the design-promotion record.
      Goal 6's gap table in `docs/development/ROADMAP.md`: the row "Recorded responses
      kept for exact retry … are never bounded" removed, closed by bounded replay state
      and introductions recording no body. Goal 6's current state, and the retention
      disclosure's scope in `contact-exchange-settlement`, stay accurate. No other goal
      is affected. Recorded in the design-promotion record.
- [x] 17.6 Campaign index currency: set this change's row in `openspec/changes/README.md`
      to `in closeout`, then `archived` as the archive leaves it; archive
      `retain-authenticated-request-outcomes` as superseded
      (`change-workflow openspec archive retain-authenticated-request-outcomes --skip-specs -y`)
      and move its row to "Archived and superseded" with a line naming D18; update the
      "Service-to-service trust and event delivery" graph; run `make check-change-index`.
      Record the update in the design-promotion record.
      This change's row set `in closeout`, its notes rewritten. `change-workflow
      openspec archive retain-authenticated-request-outcomes --skip-specs -y` archived
      that change as `archive/2026-11-30-retain-authenticated-request-outcomes/` (never
      designed; 24 tasks unticked); its row was removed and an "Archived and superseded"
      paragraph naming D18 added; the campaign graph's line records the archive. No
      other row's `Depends on` or status changed. `make check-change-index` passed.
      Correction: the row stays `in closeout`, pointed at the archive at 17.12; archive
      cleanup writes `archived` after the closeout review's triage, as the change-
      closeout skill directs, not this task. Recorded in the design-promotion record.
- [x] 17.7 Packaging: run `make check-packaging`; `make check-architecture-change
      CHANGE=redesign-authenticated-requests`, which must find no exception or override
      row this change owns; the change touches no `.agents/`, `.claude/` or `.codex/`
      path, so `make check-agent-skills` is not owed.
      `make check-packaging` passed; `make check-architecture-change CHANGE=redesign-
      authenticated-requests` passed: the change owns no architecture row. `git diff
      7a34a4e39...HEAD -- .agents .claude .codex` is empty, so `make check-agent-skills`
      is not owed. `change-workflow run pre-archive redesign-authenticated-requests`
      passed at `86a38cac4`.
- [x] 17.8 End-to-end pipeline: record the pipeline run the latest passing validation
      gathered, its result, and the scenarios of 16.3 with their lanes, from that
      validation's record.
      From validation 149 (`reviews/149-validation.md`), of `86a38cac4`, the pre-
      closeout `HEAD` this closeout commit follows: pipeline run 46413269948 of
      `e2e.yml`, `success` — e2e-vm 516 passed, e2e-bare-metal 251 passed,
      e2e-apicredits 4 passed, none failed. 16.3's scenarios by lane: e2e-vm `e2e_deal`,
      `e2e_buy`, `e2e_deal_buyer_cli`, `e2e_vm_payment_deal`, `e2e_vm_payment_purchase`,
      `e2e_vm_introduction`, `e2e_compute_dynamic_listings`, `registry`, `storefront`,
      `provisioning`, `provisioning_security`, `multi_registry`; e2e-bare-metal
      `e2e_bare_metal_deal`, `e2e_bare_metal_mock_deal`, `e2e_bare_metal_payment_deal`,
      `e2e_bare_metal_introduction`; e2e-apicredits `e2e_credits_deal`,
      `e2e_credits_payment_deal`. Owed by validation (section 3, task 3.7): the
      `tests.yml` job `test · test-request-replay` ran and passed on a clean runner, run
      46413277748 (mypy clean; 77 and 97 passed). Closeout changes no code, so this
      evidence describes the code the closeout commit carries; nothing was waived.
- [x] 17.9 Promotion: write and complete the design-promotion record in `design.md`:
      - `openspec/specs/marketplace-identity/architecture.md`: "Canonical version 2
        proofs" rewritten as the version 3 RFC 9421 profile, with audience, stated
        operation, origin, wire names owned by `kit/identity` and version 2 as an evidence
        format, the profile's tags, its one accepted spelling, `Market-Resource` only
        where an operation has a target, and `@query` covered on every request with the
        raw query verified (D2, D10, D12, D13, D25, D28); a new section on the
        admission core, its two forms, the fallback (unmatched public requests answered
        signed unverified), the route inventory and its three marks, the unauthenticated
        mark's routes named in full — health, the OpenAPI pages, the API-credits version
        probe, an unsigned time route (D41, D43) — the public
        operation answered signed with nothing reserved, the signed 503
        `admission_unavailable`, and the records it hands to evidence capture (D3, D7,
        D23, D24); a new section, "Signed messages retained as evidence", on the record of a
        message's signed values, its scope to authority-bound messages, and the two
        evidence verifiers reading either version (D21, D22); a new section on exact-retry
        resolution, which routes record, and secrets never recorded, re-read or
        superseded; a `RERUN` repeat recognised by a record answered as applied before
        any check governing a new request, one recognised by state answered from current
        state, the exact retry and the keeping of a first outcome being the
        replay-specific part of the engineering idempotency principle; which `RECORDED`
        routes need a read, and the caller reading first wherever a route has one, a
        replacement on a route with none last-writer-wins (D5, D6, D30, D31, D38); a new
        section on the replay state's bounds, the lease floor and renewal, the concluding
        write before `exact_retry_outcome_unknown`, expired rows treated as absent, and the
        sweep (D7);
      - `openspec/specs/marketplace-identity/configuration.md`: a settings table for
        `authenticated_requests.recorded_outcome_retention_seconds` and
        `authenticated_requests.replay_prune_interval_seconds` (D7);
      - `openspec/specs/marketplace-identity/testing.md`, "Marketplace Identity
        Verification": the double-dispatch harness with its interleaved write, the
        completeness test, and the crash-boundary cases (D5, D7);
      - `openspec/specs/registry-discovery/architecture.md`, "Seller publication
        evidence": `publication` and `updates` as the seller's request record beside the
        body, a version 2 row returned as stored, and the four reserved names (D21);
        "Self-description boundary": the descriptor a public read whose signed answer,
        bound to the client's fresh request ID, proves possession; the bootstrap's HTTPS
        precondition and base-URL check; trust on first use kept for adding a registry
        by URL, a directory's countersignature a separate layer (D24);
      - `openspec/specs/deal-lifecycle/architecture.md`, "Buyer surrender and cases": the
        end-delivery receipt as a request record and a response record with their bodies,
        verified through the evidence verifiers, a version 2 receipt still read (D21, D22,
        D23);
      - `openspec/specs/deployment-state/architecture.md`, "One engine, one contract":
        space-freeing migrations and the command's `VACUUM`, the registry's migrate
        command compacting after Alembic under the same rule, and the replay table a kit
        contributes to every authority's chain (D9);
      - `docs/development/ARCHITECTURE.md`: "Marketplace identity" for the version 3
        profile and the admission core (D2, D3); "Registry self-description" for the
        descriptor's public read and the bootstrap's trust on first use (D24); "Kit areas" for
        `kit/authenticated-requests` in the foundation area, with
        `docs/development/diagrams/kit-areas.drawio` and its SVG export (D4);
        "Authenticated service boundaries" reduced to this repository's instance — the
        300 s skew, lane time, the time-setting exemption — citing the engineering
        messaging file (D11); the paragraph on the lease-end report and capacity-released
        consumers: a callback answered a signed 409 coded `request_in_progress` stays
        pending and is retried, every other 400, 404 or 409 abandoned (pre-closeout
        review 144 F1);
      - `openspec/specs/physical-provisioning/architecture.md`, the capacity-released
        consumer's refusals, and `docs/operator-handbook.md`, "A callback the storefront
        refused" and the `released` row of the lease-status table: the same distinction,
        a coded in-progress 409 pending and retried, never in the finally sink's log
        (144 F1);
      - `docs/development/DEPLOYMENT_AND_CONFIG.md`: "Stateful service persistence" for
        the replay table in each authority's own database and its two settings (D7);
        "Migrations at startup" for the 0.4.0 replay tables dropped and SQLite compacted
        in the version 3 release (D9);
      - `tools/README.md`, "Standalone infrastructure components": the replay
        component's entry (D4);
      - `docs/guidance/engineering/implementation.md`, "Route contracts and their HTTP
        binding": the route contract's exact-retry resolution, required with no default,
        a run-again declaration proven by a test dispatching the same request twice (D5);
        and a new section, "Idempotent operations", opening "An operation can be
        idempotent and safe to repeat when one of the following holds: there is no side
        effect, the side effect itself is idempotent, or the service can recognise a
        repeat and handle the repeat safely", then recognising a repeat before judging it
        again, before any check that governs only whether a new request may apply, and
        answering it from the record the first request left, or, where only the state it
        produced recognises it, as a first request would be answered now; an operation
        recognisable by neither is not safe to repeat on its own (D30). It names no
        replay, exact retry or market concept;
      - a new `messaging.md` in `docs/guidance/engineering/`, tags
        `[engineering, messaging]`, with a `messaging` topic row in
        `docs/guidance/engineering/README.md`'s tag table: both directions signed; trust
        from configured public principals, never from the payload, a token or access to a
        signer; a standard signature format over a bespoke frame; the audience bound; each
        response bound to its request; every refusal bound to a request signed; a
        timestamp a claim checked within a tolerance, citing `implementation.md`'s "One
        time source per process"; and a message carrying a secret never stored or logged
        as it stands, stripped before any persistence; and a signature covering every
        request input that changes behaviour, the query included (D2, D6, D10, D11,
        D25); and the two
        principles the owner stated with D21 — each kind of message carries exactly the
        fields some message of that kind needs, presence fixed by the kind and never by
        one message's values; and a retained signed message is stored as its signed
        values, readable as data, not as its transport form (D21);
      - `docs/release-handbook.md`, "Compatibility to retire": no row — D9 builds no
        compatibility path, and D12's evidence reader is current behaviour;
      - the delta specifications' `spec.md` files are written by the archive and named
        in the record (D14), carrying D26's filter-spec parameter and D27's rotation
        retries, D32's and D35's reserve and release in `site-capacity`, D33's, D34's
        and D40's provisioning operations, D36's reorders and the capacity-released
        callback's in-progress retry (144 F1) in `physical-provisioning`,
        `api-credits`, `introduction-delivery`, `deal-lifecycle` and
        `settlement-servicing`, D37's transport rows in `deployment-state`, and D45's and
        D46's stage-event read in `market-composition`'s "Storefront deal controls are
        kit-owned route services" (D47); D28, D29, D39, D42, D44, D47 and D48 have no
        destination beyond them, the route contracts and the plan, and D32's wire
        principle is this design's alone;
      - `docs/configuration.md`, "Storefront: fulfillment failure policy", the
        `emit_event` row: "and its
        SSE stream" removed by 9.2 (D45); confirm it in the record.
      - `openspec/specs/introduction-delivery/configuration.md`, the webhook's
        `sign = true` sentence: a version 3 signature covering the URL as its target
        URI, edited by 15.4 (D10a); confirm it in the record.
      Run `make check-spec-index CHANGE=redesign-authenticated-requests`.
      Every listed document written; each decision's destination is in `design.md`'s
      design-promotion record. Passages still describing version 2 as live were
      corrected in place: `ARCHITECTURE.md` (identity ownership, the authority-table
      row, the site authority paragraph), `physical-provisioning/architecture.md`
      ("Canonical requests, durable replay, and signed responses", package ownership),
      `registry-discovery/architecture.md` ("Body-bound exchanges and durable replay"),
      `deployment-state/architecture.md` and `DEPLOYMENT_AND_CONFIG.md` (the rollback
      wording, the stripped-body bullet), and the identity companion's layering.
      `docs/guidance/repository/package-layers.md` names `tools/request-replay` among
      the standalone components and the admission core among the allowlisted kits. `kit-
      areas.svg` was edited in lockstep with its `.drawio`, one box added, as the
      diagram's earlier updates were: the draw.io export available here writes a 1.5 MB
      SVG of raster fallbacks unlike every committed export. The documents describe the
      code where it differs from the design: the unauthenticated mark also carries the
      storefronts' `/api/v1/system/health` and listing reads and the registry's API-key
      administrator routes (`/admin/api-keys`, `/admin/api-keys/{key_id}`,
      `/admin/status`), beyond D3's and D43's list; the provisioning service's
      middleware form uses its own route table, the site kit's table only the API-
      credits service's. No capability the change touches has an `index.md`, so no index
      entry is owed; `make check-spec-index CHANGE=redesign-authenticated-requests`
      passed. `docs/release-handbook.md`: no row. `docs/configuration.md`'s `emit_event`
      row and `introduction-delivery/configuration.md`'s `sign = true` sentence
      confirmed.
- [x] 17.10 Guidance placement: read the new `messaging.md`, the `implementation.md`
      sections (the route contract's declaration and "Idempotent operations") and the
      moved `ARCHITECTURE.md` text against the layer test — the
      engineering text names no market concept and holds with neutral examples, the
      repository's instance stays in `ARCHITECTURE.md` and `marketplace-identity` — and
      run `make check-guidance`.
      Read `messaging.md`, `implementation.md`'s route-contract paragraph and
      "Idempotent operations", and the reduced "Authenticated service boundaries"
      against the layer test: the engineering text names no market concept, its examples
      an orders and a billing service, and the repository's instance — the 300 s skew,
      lane time, the time-setting exemption, the configured service principals — stays
      in `ARCHITECTURE.md` and the `marketplace-identity` companion, which cite it.
      `package-layers.md`'s edit is repository guidance spanning systems. `make check-
      guidance` passed. No placement needs a decision.
- [x] 17.11 Documentation citations: run
      `make check-doc-citations CHANGE=redesign-authenticated-requests` and resolve every
      match; then `change-workflow openspec validate redesign-authenticated-requests
      --strict`.
      `make check-doc-citations CHANGE=redesign-authenticated-requests` passed. `change-
      workflow run pre-commit redesign-authenticated-requests`, whose OpenSpec check
      runs `validate redesign-authenticated-requests --strict`, passed.
- [x] 17.12 Archival: `change-workflow openspec archive redesign-authenticated-requests -y`,
      merging the deltas into `marketplace-identity`, `physical-provisioning`,
      `registry-discovery`, `storefront-publication`, `introduction-delivery`,
      `compute-provisioning-contract`, `api-credits`, `deployment-state`,
      `deal-lifecycle`, `site-capacity`, `settlement-servicing` and
      `market-composition`; no `--skip-specs`,
      since no `spec.md` was edited by hand.
      Archived with `change-workflow openspec archive redesign-authenticated-requests
      -y`, without `--skip-specs`: no permanent `spec.md` held any delta's requirement
      beforehand (each added requirement's name absent from `openspec/specs/*/spec.md`).
