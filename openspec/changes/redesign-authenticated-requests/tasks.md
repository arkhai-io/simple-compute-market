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
      **Passed; no fallback.** `http-message-signatures` 3.0.0 instantiates the
      configured `HTTPSignatureAlgorithm` class with whatever the key resolver returns,
      so the resolver hands it the caller's `Signer` (signing) or the `Identity` parsed
      from `keyid` (verifying), and one algorithm dispatches through the identity scheme
      registry for both schemes, `alg` omitted (`_PrincipalAlgorithm` in
      `http_profile.py`). No adapter code is needed for Starlette: `request.headers` (a
      mapping that keeps repeated field lines) and `await request.body()` pass straight
      in (unit tests `test_a_request_read_through_starlette_verifies` and
      `test_a_repeated_covered_field_line_is_malformed_through_starlette`). Two library
      behaviours are worked around: it judges `created` against the wall clock, so
      `_Verifier` checks presence only and the caller judges freshness against its own
      time source; and it parses a URL for every request message, so an audience-bound
      request and a response's bound request carry the reserved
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
      Delivered as `market_identity.http_profile`: `sign_market_request` /
      `verify_market_request`, `sign_market_response` / `verify_market_response`,
      `MarketRequest`, `RequestBinding`, `VerifiedRequest` (`request_hash`, `fresh`,
      `addressed_to`, `binding`) and `stated_request_binding`; the audience is a
      structured list of `<scheme>:<identifier>` tokens. Unit:
      `tests/unit/test_http_profile.py`, every case under both schemes (conftest's
      `signer` matrix) — 311 passed with the rest of the suite. It covers byte-identical
      request and response vectors (`tests/unit/vectors/market_v3.json`, generated by
      this code, so a regression pin: RFC 9421 conformance rests on the library), both
      vectors verified without re-signing, request tamper on every covered `Market-*`
      field, the method, `created`, the digest, the `keyid` and the body, response tamper
      on the status, the body, `created`, the digest, the `keyid` and each bound request
      part, a response verified against a verified request, trust overlap, skew, a
      delivery refused at another endpoint, and the profile's structure (exact
      parameters `created`, `keyid`, `tag`; exact coverage; one signature per tag). The
      library oracle is not owed, since 2.1 did not fall back.
      Choices the design leaves open, for the round's review: the request hash covers
      the profile, principal, role, method, operation, resource, origin and the body's
      SHA-256, and excludes `created`, the request ID and the audience or target, so a
      retry re-sent after the caller's trust set rotated still resolves as an exact
      retry (D8 says only that the origin is included). `verify_market_request` answers
      `unsupported_version` for any request without a profile signature — version 2
      headers, another tag, or none — which section 4 maps to `unsupported_protocol`.
      `stated_request_binding` takes any stated value a signature base can hold, not
      only well-formed tokens, since the delta's request identity is the fields being
      carried. Freshness (`created` within the skew, the origin no later than now plus
      the skew) is `VerifiedRequest.fresh`; exempting the time-setting operation is the
      admission core's.
- [x] 2.3 Own the wire names (D13): every version 3 field name, both tags, the refusal
      codes `operation_not_served`, `operation_mismatch`, `audience_mismatch`,
      `unsupported_protocol`, and `exact_retry_expired`, `exact_retry_outcome_unknown`,
      exported from one module. Verify by a unit test that the exports are the complete
      set the delta names.
      `market_identity.wire`: the field names, `REQUEST_PROFILE`, `RESPONSE_PROFILE`,
      `SIGNATURE_LABEL` and `RefusalCode`. Unit: `tests/unit/test_wire.py` holds
      `wire.__all__`, the covered fields, the tags and the six codes to exactly the
      delta's; passed.
- [x] 2.4 Add the exact-retry vocabulary as data (D5): `ExactRetry.RERUN` and
      `ExactRetry.RECORDED`, importable by contracts packages under their kind allowlist.
      Verify by a unit test, and by `make check-architecture`.
      `market_identity.exact_retry.ExactRetry`, re-exported from `market_identity`. Unit:
      `test_exact_retry_declares_rerun_or_recorded_and_nothing_else`; passed.
      `make check-architecture`: passed. No contracts package imports it yet (sections 6
      onward), so the check shows only that `kit/identity` stays within its allowlist,
      which every contracts kind already admits.
- [x] 2.5 Keep version 2 verifiable as an evidence format (D12): the version 2 response
      and request verifiers stay importable for retained evidence, separated from
      version 2 signing so section 15 can remove signing alone. Verify by a unit test
      verifying a captured version 2 signed response vector
      (marketplace-identity "Version 2 evidence is verified").
      Version 2 signing (`sign_request`, `sign_response`) moved from `canonical.py` to
      `market_identity/v2_signing.py`, still re-exported from `market_identity`, so
      today's version 2 signers are unchanged; `verify_request` and `verify_response`
      stay in `verification.py`, which imports nothing from `v2_signing`. Unit:
      `tests/unit/test_v2_evidence.py` verifies captured version 2 responses under both
      schemes (`tests/unit/vectors/market_response_v2.json`) through `verify_response`
      alone, and a changed one fails; passed. No version 2 request vector is captured,
      as the task asks for the response.
- [x] 2.6 Bump `arkhai-kit-identity` to 0.6.0 and move every dependent's bound to it in
      the form it uses today, exact or lower bound (D17). Verify by `make lock` and
      `make check-packaging`.
      42 dependents moved their bound in its existing form (`==0.6.0`, or `>=0.6.0`
      from `>=0.4.0`/`>=0.5.0`) and are each patch-bumped once against `dev`; the exact
      pins on those bumped packages moved with them. The API-credits middleware's
      `signed` extra names `arkhai-kit-identity` with no bound, so it is unchanged and
      not bumped. `core/storefront-client/README.md` named the old exact pin and now
      names 0.6.0. `make lock`: passed, adding `http-message-signatures` 3.0.0 and
      `http-sf` 1.5.0 to every lock that installs `kit/identity`. `make check-packaging`:
      passed.
- [x] 2.7 Verify the section: `kit/identity` unit suite; `make check-architecture`;
      `make check-packaging`.
      End-to-end: none — no authority speaks version 3 yet; the lanes run on version 2
      until section 16.
      `make -C kit/identity test`: 311 passed (unit). `make check-architecture`: passed.
      `make check-packaging`: passed. `make test` over every project passed with the
      moved bounds; the pre-commit functional checks ran it again on the committed tree.
      End-to-end confirmed: none.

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
- Outside the plan: `kit/identity/tests/unit/conftest.py` now says its two keys are
  well-known development values, as `repository-content.md` asks of a fixture key the
  committed vectors are signed with.
- For section 4: verify with `verify_market_request(method=, headers=, body=)`, map its
  `VerificationCode`, and sign every answer with `sign_market_response(request=…)`,
  passing the verified request's `binding`, the route's binding, or
  `stated_request_binding(...)` for a request that failed before verifying; `None`
  from it means the answer is unsigned. `VerifiedRequest.request_hash` is the
  reservation's hash, `.fresh(now=, max_skew=)` the freshness check, and
  `.addressed_to(own principal)` the audience check.
- The vectors sit under `tests/unit/vectors/`, which no consumer can import. When a
  typed client's tests in sections 6–15 need a signed version 3 message, they obtain it
  from a producer fixture in `kit/identity`'s `src/` (`contract-fixtures.md`, "Signed
  protocol messages come from the producer's fixture"), which that section adds.
- Every dependent bumped here by a patch is bumped again to the next minor, one step
  from `dev`, by the section that moves it to version 3, and its exact pins move again
  then.
- `tests/unit/test_http_profile.py` reads requests through Starlette, a dev-group
  dependency of `kit/identity`; the package itself imports no HTTP framework.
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
      `request_replay.store` (`ReplayStore`, `Entry`, `Row`, `Outcome`),
      `request_replay.policy` (`Resolution`, `Policy`), `request_replay.guard`
      (`RequestReplay.admit` answering `Dispatch(attempt, exact_retry)`, `Answered`,
      `InProgress`, `ChangedReuse`, `OutcomeUnknown`, `Expired`; `complete`, `renew`,
      `sweep`), `SqliteReplayStore` (a connection per step, each `BEGIN IMMEDIATE`)
      and `sqlalchemy_store.SqlAlchemyReplayStore` (insert, a key conflict read as
      held; every other step one conditional statement). The rules are one module,
      `tests/rules.py`, of 18 cases against a `ManualClock`: unit
      (`tests/unit/test_rules.py`, against the in-memory double in
      `tests/support.py`) and library integration (`tests/integration/test_store_rules.py`,
      the same 18 on each store over a real SQLite file migrated from the published
      DDL); passed. `tests/unit/test_policy.py` holds the bounds' arithmetic (unit);
      passed. A `RECORDED` request whose origin is older than the skew is never
      claimed: only its row can answer it, and with none it is `Expired`. A `RERUN`
      request claimed with an origin older than the skew is a retry whose row has
      gone, so it is dispatched with `exact_retry` true. Library integration,
      `tests/integration/test_concurrency.py` on both stores: two first uses racing,
      the competitor's claim run inside the other's through a test-only adapter, end
      one dispatched and one in progress (the SQLAlchemy store through a real key
      conflict); two retries racing for an ended `RERUN` lease end one reclaiming and
      one in progress; a `sqlite3` step finding the write lock held is refused with no
      busy timeout; and the SQLAlchemy claim whose conflicting row vanished before the
      read claims again, giving up after three; passed.
- [x] 3.2 Implement lease renewal (D7): a renewal operation extending a held lease and
      raising `expires_at`, and a wrapper that renews every third of the lease period
      while a wrapped awaitable runs and stops when it returns or raises; renewal writes
      nothing for an attempt shorter than a third of its lease. Verify by library
      integration tests: a handler running past its lease is renewed and its concurrent
      retry refused as in progress, then answered with the recorded outcome; a renewal
      racing the handler's record leaves the outcome recorded and the lease cleared.
      `RequestReplay.renew` and `renewing(replay, attempt, sleep=asyncio.sleep)`, an
      async context manager; a renewal extends only a lease its owner still holds,
      so an ended lease is not revived (rule case `test_an_ended_lease_is_not_renewed`).
      Library integration, `tests/integration/test_renewal.py` on both stores: the
      handler past its lease (the waits stepped by the test, never slept), the short
      attempt writing no renewal, renewal stopping when the handler raises, and the
      race in both orders (renew after record, renew then record), and a renewal
      failing once with "database is locked" tried again before the lease ends;
      passed. The race is shown as the two orders of the store's steps, not as two
      threads.
- [x] 3.3 Implement the sweep (D7): delete expired rows through an index on
      `expires_at` in bounded batches, each its own transaction, idempotent under
      concurrent sweepers. Verify by library integration tests: a backlog swept in
      batches, a running old-origin `RERUN` attempt's row kept by its lease floor, two
      concurrent sweeps.
      `RequestReplay.sweep(batch_size=500)` over `ReplayStore.sweep_batch`. Library
      integration, `tests/integration/test_sweep.py` on both stores: 250 expired rows
      swept as batches of 100, 100 and 50; an old-origin `RERUN` attempt's row kept
      and its retry in progress; two stores over one database alternating batches
      deleting each of 120 rows once; passed. SQLite serializes writers on its write
      lock, so two sweepers' batches interleave rather than overlap; the test drives
      that interleaving batch by batch, and shows idempotence, not overlapping
      transactions.
- [x] 3.4 Publish the DDL (D4, D9 support): the table and index statements per dialect
      as data the market kit wraps into migrations, the component issuing no DDL when a
      store opens. Verify by a unit test that opening a store changes no schema.
      `request_replay.ddl.statements(dialect, table=)` for `sqlite` and `postgresql`,
      default table `request_replay`, and `replay_table()` describing it for
      SQLAlchemy without creating it. Unit: `tests/unit/test_ddl.py`; passed.
      Correction to the plan's level: the store-open proof needs a real database, so
      it is library integration, `tests/integration/test_store_open.py` on both stores
      — opening and using a store leaves `sqlite_master` unchanged, a store over a
      database without its table fails with "no such table" and creates nothing, and a
      recorded response outlives the store that recorded it; passed. The PostgreSQL
      statements are rendered and unit-tested as text only; nothing in this section
      runs them.
- [x] 3.5 Implement the double-dispatch harness (D5): a case is a request, a later
      write to the same resource, and the first request's exact retry re-signed;
      the harness asserts the domain state after the retry equals the state before it,
      replay table excluded, and that the retry's answer is the route's current answer;
      a completeness helper fails for a `RERUN` operation with no case. Verify by unit
      tests over a toy application with one convergent and one non-convergent route,
      the latter failing the harness.
      `request_replay.harness`: `DoubleDispatchCase`, `run_double_dispatch(case,
      snapshot=)`, `assert_complete`, `DoubleDispatchFailure` (an `AssertionError`), and
      `sqlite_snapshot`; `sqlalchemy_store.table_snapshot` for SQLAlchemy databases.
      The route's current answer is the case's own `current_answer` callable. Unit:
      `tests/unit/test_harness.py` over a toy of two async methods — `raise_to` passes,
      `set_to` fails on the state, a stale answer fails on the answer, completeness
      names the missing operations; passed. Library integration:
      `tests/integration/test_snapshots.py`, both snapshots over a real SQLite file,
      the excluded table's writes unseen; passed. The toy is plain async functions, not an
      HTTP application: the harness drives whatever callables a case supplies.
- [x] 3.6 Hold the standalone boundary: a structure test that the project imports and
      declares no internal distribution and names no market concept, as
      `tools/frp-grant-admission` does (`tools/README.md`, "Standalone infrastructure
      components"); `make test-request-replay` runs its unit and integration suites;
      the root `test` target and the CI matrix include it. Verify by running the target
      and `make test` resolving it.
      Unit: `tests/unit/test_structure.py` — imports only the standard library, itself,
      and SQLAlchemy in `sqlalchemy_store.py` alone; declares no runtime dependency and
      only the `sqlalchemy` extra; its lock resolves nothing from the wheelhouse; and
      no source token names a marketplace word (`host` and `site` among them); the
      import and marketplace-word checks are each also shown finding a planted
      violation, the declaration and lock checks are not; passed. `make test-request-replay`: passed; `make -n test` runs it.
      The root `Makefile` gains `test-request-replay` and `dist-request-replay` (in
      `dist-release-set` and `dist-ci`), and `tests.yml`'s matrix
      `test-request-replay`. `make test-release-tooling` over `test_publish_matrix.py`,
      `test_init_targets.py`, `test_tests_workflow.py` and `test_release_components.py`:
      223 passed.
- [x] 3.7 Verify the section: `make test-request-replay` (unit and library
      integration).
      End-to-end: none — nothing deployed uses it yet.
      Owed by validation (ci tests.yml): the job `test · test-request-replay` runs and
      passes on a clean runner, showing the component's suites in CI.
      `make test-request-replay`: mypy strict clean; 67 unit and 67 library-integration
      tests passed. End-to-end confirmed: none. The owed line is confirmed as written.

Notes (section 3):

- Outside the plan: the distribution is `arkhai-request-replay`, not `request-replay`
  as the section's heading named it, because a released package's name takes the
  `arkhai-` prefix (`published-packages.md`, "Published packages") and the admission
  core's wheel will depend on it. The directory is `tools/request-replay` and the
  import `request_replay`. Being a runtime dependency of released services from
  section 6 on, it is declared in `manifests/release-components.json` and in
  `published-packages.md`'s table now, beside `arkhai-injected-time`, whose layout
  (a library with `make build DIST_DIR=`) it follows rather than
  `frp-grant-admission`'s image layout.
- For section 4: the component's resolution vocabulary is its own
  `request_replay.Resolution` (`"rerun"`, `"recorded"`), since it may not import
  `kit/identity`; the kit maps `ExactRetry` onto it by value. The entry's
  `principal` is an opaque string — the kit passes `principal_text(identity)` — and
  `request_hash` is `VerifiedRequest.request_hash`. `RequestReplay` takes the time
  source as `clock` (integer seconds); pass `injected_time.now`.
- For section 4: `complete(attempt, outcome)` records only on `RECORDED`; on `RERUN`
  it releases the lease, so the next exact retry reclaims at once rather than waiting
  out the lease. Hold a `RECORDED` handler inside `renewing(...)`.
- Outside the plan, for section 4: D4 places "ASGI and dependency wrappers" in this
  component, and this section built only their framework-free parts —
  `request_replay.asgi` (`read_body`, `replayed_receive`, `capture`,
  `send_response`) and `renewing`. The wrappers that admit, dispatch, record and
  answer are built in section 4 beside the kit's two forms, once its gate (4.1) has
  settled what the dependency form can hold; their generic part lands here, in
  `request_replay`, and only the market's verification and signing in the kit. The
  kit's migrations wrap `ddl.statements(...)`, choosing their table name (the default
  is `request_replay`).
- For closeout: `tools/README.md`'s "Standalone infrastructure components" says a
  component names no "lease"; it means a compute lease. This component's central
  concept is the dispatch lease an attempt holds on its request, so the entry 17.9
  writes for it reconciles that wording.
- Declined from the fresh-context check: running the renewal's store step on a
  thread (`asyncio.to_thread`). Every store step is one short transaction, as the
  admission's own steps are on the same loop; a lock held past the busy timeout
  fails the step, which renewal now retries at its next interval.
- The sweep's default batch is 500 rows (`DEFAULT_SWEEP_BATCH`).
- No test-before run: every test imports what only this project adds, so each would
  fail at collection against the base, which shows nothing more.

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
      **Passed; no fallback.** FastAPI's route table tells an admitted route from one
      that is not: each `APIRoute`'s `dependant` tree holds the declaration's callable
      (a `RouteAdmission` instance), which the inventory walks. The dependency form
      holds the renewal for the handler's whole run without relying on how a
      dependency with `yield` exits: the dependency starts a `Renewal` when it admits,
      and the core's application wrapper, which runs around the whole application in
      both forms, stops it once the handler's response is complete. Shown on FastAPI
      0.162.0 (`kit/deal-servicing`'s lock) and 0.115.14 (the VM storefront's) by a
      scratch script: a task started in a dependency is still running when the
      wrapper regains control after the response, and `scope["state"]` written by the
      wrapper is the route's `request.state`. The kit declares `fastapi>=0.115`; the
      0.115.14 observation is that scratch run, and the committed suite runs only the
      kit's locked FastAPI, where the dependency-form renewal and cancellation tests
      reproduce the gate.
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
      `market_authenticated_requests`: `AdmissionCore` (`verify`, `admit`,
      `refuse_unserved`, `refuse_unbound`, `finish`, `fail`, `answer`), the
      middleware form through `install(app, core, routes=<RouteTable>)` and the
      dependency form through `Depends(RouteAdmission(core, operation=, roles=,
      exact_retry=, resource=))`, both wrapped by `AuthenticatedApplication`. Checks in
      order: route, signature, stated operation and resource, audience, freshness,
      role, trust, then the reservation; a proof failing on a route is refused signed
      over the route's operation and resource and the stated request ID. Library
      integration, `tests/integration/test_admission.py`, under both caller schemes and,
      but where a case names one form, in both forms (70 passed): a signed first use; 404 and 405 with `Allow`
      `operation_not_served` over the stated fields; 400 `operation_mismatch` for a
      stated operation and for a stated resource, bound over the route; 421
      `audience_mismatch`; a signed 400 `unsupported_protocol` for a request whose tag
      names another profile; an unsigned `unsupported_protocol` for a real version 2
      request; unsigned answers for requests carrying no identity; a rotated authority
      accepted by an audience holding both principals; changed reuse of body, role,
      origin and operation refused 409 before dispatch, and a principal swapped into
      the proof refused 401; wrong role and untrusted principal 403; `created` and
      origin outside the skew 401; the time-setting operation 900 s ahead accepted and
      answered signed at the new instant while another operation as far ahead is
      refused; a body holding no resource a signed 400; a broken proof on a route a
      signed 401 bound over the route; and, in the dependency form, a declared route
      whose earlier dependency refuses first answering signed over the stated fields;
      and a request failing before its admission (a body the route cannot parse)
      answered a 500 signed over its stated fields, in both forms. The "changed
      principal"
      reuse is a proof whose `keyid` was altered: a different principal re-signing is a
      different reservation key, not a reuse.
- [x] 4.3 Implement answers (D3, D7, D8): a signed 500 with a fixed detail for a handler
      that raises, logged, recorded on a `RECORDED` route and not on `RERUN`; a signed
      409 `exact_retry_outcome_unknown` for an ended attempt with no outcome; a signed
      410 `exact_retry_expired`; the signed-outcome hook handing the signed response's
      raw body and headers to the caller. Verify by library integration tests for each
      answer, and for the hook receiving the exact bytes and headers sent.
      Library integration, `tests/integration/test_answers.py` in both forms and
      schemes: a recorded route's exact retry answered with the same status and body
      under a fresh signature after a later write; a re-run route's retry run again,
      told it is a retry; a recorded route raising after its write answered a signed
      500 with the fixed detail, the error logged, its retry the same 500 with one
      dispatch; a re-run route raising answered a signed 500 and its retry dispatched
      again; a recorded retry past the retention a signed 410 `exact_retry_expired`;
      the hook receiving the status, the headers in order and the body sent; and a
      reservation
      the store fails answered a signed 500 with nothing dispatched; passed. The
      hook, `on_signed_outcome`, receives every signed answer to a request that
      verified, refusals after verification included; a consumer filters by the
      request's operation. The outcome-unknown 409 is 4.4's.
- [x] 4.4 Implement renewal around `RECORDED` handlers in both forms (D7), through 3.2's
      wrapper. Verify by library integration tests in each form: a crash after a domain
      write and before the outcome is recorded answered `exact_retry_outcome_unknown`,
      never dispatched again; a handler running past its lease renewed, its retry in
      progress then answered with the outcome; a write that commits and then raises
      answered with a recorded 500 whose retry dispatches nothing.
      Library integration in both forms, `tests/integration/test_answers.py`: an
      attempt whose outcome never lands after its write (a store wrapper whose
      `record` raises; the handler's answer is still sent signed) answered
      `exact_retry_outcome_unknown` once its lease ends, never dispatched again, a
      read then showing the write; a handler held past its lease, renewed every third
      of it (the waits stepped by the test and their durations asserted), its retry
      refused in progress, then answered with the outcome once it returns; a handler
      cancelled mid-run leaving no task behind, its renewal stopped with it; and a
      write that commits and then raises answered with a recorded
      500 whose retry dispatches nothing (the `/fail` case of 4.3); passed. The
      process stopping between commit and record is modelled by the failing record,
      not by stopping a process. The core starts renewal for every
      `RECORDED` admission and stops it in `finish`; a `RERUN` attempt holds a fixed
      lease that its retry may reclaim.
- [x] 4.5 Implement the unmatched-request fallback and the route inventory (D3): an
      application-level fallback the core installs, answering a request carrying request
      identity that no route admitted with D11's signed refusal; the inventory, checked
      when the core is constructed, refusing to start naming any route with neither a
      declaration nor an explicit unauthenticated mark (health, the OpenAPI document,
      and an unsigned time route). Verify by library integration tests: an unmatched path
      in the dependency form answered signed 404; a route with no declaration refusing
      startup by name; a signed time-setting route declared `RERUN` passing
      (marketplace-identity "A signed time-setting route in the inventory").
      The fallback is part of `AuthenticatedApplication`: before the application runs,
      it matches the request against the application's own routes, and a request
      carrying a request identity that none serves is verified and answered 404 or 405
      signed, in either form; a request carrying none goes on to the application
      unchanged. `install` checks the inventory (`undeclared_routes`) and raises
      `RouteInventoryError` naming each route that neither takes a `RouteAdmission`,
      nor is bound by the middleware form's table (`RouteTable.declares`), nor is
      marked by `Unauthenticated` (health and the OpenAPI document by default). Library
      integration: the unmatched path signed 404 in the dependency form (and the
      middleware form) in `test_admission.py`; the toy authority installing in both
      forms with its signed time route declared `RERUN`. Unit,
      `tests/unit/test_inventory.py` over applications whose routes never reach a
      store: a dependency-form route with no declaration refusing startup by name, a
      middleware table missing a route refusing it, a route admitting through a
      dependency in the middleware form refused, an unsigned time route passing once
      marked and a signed one declared `RERUN` passing, a declaration with no
      resolution failing where it is declared, a route served without the wrapper
      refusing to run, and a caller leaving before its body is whole answered nothing;
      passed. A mounted application is one route by its mount's path, declared or
      marked whole, in the inventory and at request time alike; no test mounts one,
      and no authority mounts an application today.
- [x] 4.6 Implement the sweep's lifespan task and the settings (D7):
      `authenticated_requests.recorded_outcome_retention_seconds` and
      `authenticated_requests.replay_prune_interval_seconds`, positive integers defaulting
      to 86400 when absent, as a settings model each authority composes into its own; the
      sweep run at startup then every interval from the lifespan the authority already
      composes. Verify by unit tests of the settings model's bounds and defaults
      (marketplace-identity "The retention is not configured", "The sweep's interval is
      not configured") and a library integration test of the startup sweep.
      `AuthenticatedRequestsSettings` (strict positive integers, 86400 when absent,
      unknown keys refused) and `AdmissionCore.sweeping()`, an async context manager
      for the authority's lifespan sweeping at startup and every interval, each sweep
      in a worker thread. Unit: `tests/unit/test_settings.py`; passed. Library
      integration: `tests/integration/test_sweep.py`, the startup sweep deleting
      expired rows and a second sweep, after the test steps the wait, deleting a later
      one, each wait asked for `replay_prune_interval_seconds`; and a sweep the store
      fails logged and the next one sweeping; passed. That the
      default is a day rests on the settings unit test.
- [x] 4.7 Wrap the component's DDL into `kit/schema-migrations` migrations for the
      `sqlite3` and SQLAlchemy adapters, exported for each service's chain to compose,
      and the DDL the registry's Alembic revision mirrors (deployment-state "The
      authenticated-request replay table belongs to its kit"). Verify by a library
      integration test applying the migration to an empty database of each adapter.
      `SQLITE_REPLAY_TABLE_MIGRATION` (in `migrations`) and
      `SQLALCHEMY_REPLAY_TABLE_MIGRATION` (in `sqlalchemy_support`, the `sqlalchemy`
      extra), both id `authenticated_requests_0001_replay_table`, creating
      `authenticated_request_replay` and its expiry index from the component's
      statements; `replay_table_statements(dialect)` for the registry's Alembic
      revision; `sqlite_replay_store` and `sqlalchemy_replay_store` over that table.
      Library integration: `tests/integration/test_migrations.py`, each migration
      applied by the engine to an empty SQLite database, the table and index present,
      a store admitting over it, and using the store leaving the schema snapshot
      unchanged, for both adapters; passed. Unit: the kit's statements are the
      component's for its table; passed. The toy authority every
      other integration test uses is migrated by a chain composing the sqlite3
      migration.
- [x] 4.8 Verify the section: the kit's unit and library integration suites;
      `make check-architecture`; `make check-packaging`.
      End-to-end: none — no authority composes the core yet.
      `make -C kit/authenticated-requests test`: 26 unit and 116 library-integration
      tests passed. `make -C tools/request-replay test`: 67 unit and 71
      library-integration tests passed, `Renewal.start`, `stop` and `cancel` among
      them. `make check-architecture`: passed. `make check-packaging`: passed
      in the pre-commit functional checks. End-to-end confirmed: none.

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
- Outside the plan: the kit is `kit/authenticated-requests` (distribution
  `arkhai-kit-authenticated-requests`, import `market_authenticated_requests`),
  declared in `manifests/release-components.json` and `published-packages.md`'s table
  after `arkhai-kit-identity`, in `ARCHITECTURE.toml`'s foundation area, and in
  `kit/Makefile`'s `test`, `dist` and `dist-ci`. Its package allowlist names the
  identity, migration and time components, the replay component, FastAPI, Starlette,
  pydantic and SQLAlchemy.
- Correction to section 3's handoff: the generic part of the wrappers that landed in
  `request_replay` is `Renewal` (start where a request is admitted, stop where its
  response completes) beside `asgi.capture` and `replayed_receive`. Admission,
  dispatch, recording and answering stay in the kit's `AuthenticatedApplication`,
  since each step is interleaved with verification or signing.
- For sections 6–15, composing the core: build `AdmissionCore(signer=, trust=,
  store=, settings=, time_setting_operation=)` — `signer` and `trust` are callables,
  so a rotation or a reloaded trust set is read per request — and wrap the
  application last with `install(app, core, routes=..., unauthenticated=...)`, after
  every route is added; the inventory reads the routes then. The middleware form's
  route table implements `resolve(method, path, body)` raising `RouteNotServed` or
  `ResourceUnbound`, and `declares(method, path_template)`. A middleware-form handler
  reads the admission from `request.state.authenticated_request`; a dependency-form
  route receives it from its `RouteAdmission`. `Admitted.exact_retry` is the retry
  flag. Compose `core.sweeping()` into the lifespan, and the kit's migration into the
  chain.
- A refusal in the dependency form raises Starlette's `HTTPException` with the
  answer's status so no handler runs; the wrapper sends the signed answer in place of
  what the framework rendered. A request-validation 422 after admission is the
  route's answer, recorded on a `RECORDED` route.
- Every response the wrapper sends is held whole before it is sent, unauthenticated
  routes' included; no authenticated route streams today.
- The verification failures other than D11's rows keep the `{"detail": ...}` bodies
  the authorities answer today (`Invalid request proof`, `Request timestamp is outside
  the allowed skew`, `Request principal is not trusted`, `Marketplace role is not
  authorized`), so a typed client's error handling reads them as before.
- An application in the middleware form admits every unmarked request through its
  table, so `install` refuses one whose routes also take a `RouteAdmission`: a route
  admitted twice would find its own lease held.
- A route's HEAD is not implied by its GET: a route table or a mark names it.
- A replay-store failure after authentication is answered signed: a failed
  reservation is a signed 500 with nothing dispatched; a failed record still sends the
  handler's answer signed, and the request's exact retry is outcome-unknown once its
  lease ends.
- For closeout: D4 places "ASGI and dependency wrappers" in the standalone component;
  admission, dispatch, recording and answering live in the kit's
  `AuthenticatedApplication` and `RouteAdmission`, and the component holds `Renewal`
  and the framework-free ASGI plumbing. The promotion in 17.9 describes them where
  they are.
- No test-before run: every test imports what only this kit adds.
- Fix from implementation review 45, F1 (D7's third case): a lease that ended under a
  live `RECORDED` handler, its store refusing every renewal for the whole period, was
  only retried or ended in silence. An `Attempt` now carries the `lease_until` it was
  admitted with; `RequestReplay.renew` answers the lease's new end, or `None` once
  the attempt no longer holds it (it answered a bool); `RequestReplay.now()` is added.
  A `Renewal` tracks the lease's end from those, and logs one error naming the
  request, saying its retry is told the outcome is unknown while the attempt can still
  commit, when a failed renewal finds the lease ended, a renewal finds it no longer
  held, or its holder stops it after the lease ended between renewals; it then stops
  renewing. The handler is not stopped (the owner's choice over cancelling it). 6.1
  and 7.1 name SQLite authorities' `RECORDED` routes holding a write transaction near
  the lease period.
- The fix's evidence. Library integration, `tools/request-replay` `make test` (mypy
  strict, unit 67 passed, integration 77 passed): on both stores, a store refusing
  every renewal lets the lease end under the live handler, its retry `OutcomeUnknown`,
  one loss logged at error naming the request; a lease ending between renewals is
  logged when the handler returns; a renewal finding its lease ended (a stalled loop
  or a moved time source) logs it; the rule cases assert the admitted and renewed
  lease ends. Library integration through the kit, `kit/authenticated-requests` `make
  test` against the rebuilt wheel, 146 passed:
  `test_a_recorded_handler_whose_renewals_all_fail_loses_its_lease_while_it_runs`, in
  each form and scheme, renewals refused past the lease, the exact retry answered a
  signed 409 `exact_retry_outcome_unknown`, the loss logged once at error, the handler
  still running, then its answer recorded and a later retry receiving it, one
  dispatch. `change-workflow run test-before` at `01b2f4434` on `test_renewal.py`: the
  three loss tests fail there (no error logged), and the two record-race tests fail
  only on `renew`'s new answer; the kit test's sequence but its log passes there,
  since answering outcome-unknown is unchanged. The fresh-context check found the
  deadline comment backwards, the deadline read after the renewal trailing the
  lease's written end (now `renew`'s answer), a "retrying" log on the final failure,
  tests not checking the level and request, a loss between renewals going unlogged,
  and this note's missing evidence; all fixed. Its question whether 6.1 and 7.1's
  route check is in scope: it is, part of the option the owner chose. A second
  fresh-context check of the revised `Renewal` found it sound, and found the final
  failure logged twice at error, the finds-ended test passing on its stop alone, no
  test that renewal stops after a loss or that a renewed attempt logs none, and the
  README's retry sentence unqualified; all fixed. The pre-commit history-wording check
  refused "no longer" in `renew`'s docstring; reworded. Then `change-workflow run
  pre-commit`: "after-functional-change at 01b2f4434…: passed, exit 0", local
  evidence PASSED (`make test` passed in 470.9 s), "pre-commit-functional at
  01b2f4434…: passed, exit 0", "pre-commit at 01b2f4434…: passed, exit 0".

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
      `Migration(..., frees_space=True)`. Applying such a migration records, in its
      own transaction, that the database owes a compaction
      (`MigrationConnection.owe_compaction`; on SQLite the header's `user_version`);
      every run of `migrate` then performs an owed compaction once, after its last
      migration (`compact`: `VACUUM`, outside any transaction, then the record
      cleared), so a compaction that fails — `CompactionFailed`, naming the command —
      is performed by the next run, even one applying nothing. The SQLAlchemy
      adapter runs it through the SQLite driver connection, leaving the connection's
      isolation level as it was, and owes nothing on any other dialect.
      `MigrateReport.compacted` says whether the run compacted. Library integration,
      `kit/schema-migrations/tests/integration/test_compaction.py`, over real SQLite
      files through the SQLAlchemy adapter and the `sqlite3` adapter under each of its
      three transaction controls: a chain dropping a populated table that frees space
      leaves a file smaller by more than half the table's bytes, its free list empty;
      the same chain not declaring it leaves the pages on the free list; a rerun
      owing nothing does not compact; a compaction failing once (a test subclass of
      each adapter) leaves the migrations recorded and the compaction owed, and the
      next run performs it; and the SQLAlchemy driver connection's isolation level is
      unchanged after, for the default and for an `AUTOCOMMIT` engine; passed. Unit,
      `tests/unit/test_sqlalchemy_compaction.py`: on a non-SQLite dialect the adapter
      issues nothing to its connection — a `MagicMock` standing in for a database
      this suite does not have; passed. `test-before` against the round's base: every
      test of `test_compaction.py` failed there on `Migration` refusing
      `frees_space` — the declaration is absent, which shows less than a behaviour
      failing.
- [x] 5.2 Keep the check mode read-only: `--check` lists the pending space-freeing
      migration and neither drops nor compacts (deployment-state "An operator previews
      the upgrade"). Verify by a library integration test.
      The check is unchanged: it runs no migration, so it neither drops nor compacts.
      Library integration, `test_compaction.py`: `check_sqlite_file` over a database
      whose space-freeing migration is pending reports it behind with that migration
      pending, the file byte-for-byte unchanged and the table still present; passed.
      This is the engine's check, which every service's `--check` reports; a service's
      own command entry is proven by its chain tests in sections 7 and 10.
- [x] 5.3 Verify the section: `kit/schema-migrations` unit and integration suites.
      End-to-end: none — no chain declares such a migration until sections 7 and 10.
      `make -C kit/schema-migrations test`: 79 passed (unit and library integration).
      End-to-end confirmed: none.

Notes (section 5):

- `arkhai-kit-schema-migrations` is bumped 0.1.0 to 0.2.0 (new public API); every
  dependent declares a lower bound `>=0.1.0`, so none moves here, and the
  after-functional-change hook relocked every lock installing it.
- For sections 7 and 10: a space-freeing migration is declared
  `Migration("<id>", <drop>, frees_space=True)` in the service's chain after the kit's
  replay-table migration, and the service raises its lower bound on
  `arkhai-kit-schema-migrations` to `>=0.2.0`. The engine logs the compaction; the
  commands log only `report.applied` today, so a command reports `compacted` only if
  its section adds it. The VACUUM needs free space of about the database's remaining
  size while it rewrites the file.
- For section 6, a premise to settle: D9 says the registry's PostgreSQL returns the
  space on `DROP TABLE`, but the registry runs SQLite today
  (`helm/charts/registry/values.yaml`, `databaseUrl: sqlite:///…`) and migrates
  through Alembic, not this engine, so 6.3's Alembic revision dropping
  `publisher_replay_reservations` compacts nothing as planned. Section 6 decides
  whether `registry-migrate` compacts after Alembic, or returns the question to the
  owner.
- The SQLite adapter takes the database header's `user_version` as its record of an
  owed compaction; no service's database uses it otherwise.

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
      regenerated by this code (still a regression pin), and gains
      `targetless_request_headers` and `targetless_response_headers`, the second
      coverage list. Unit: `test_wire.py` (exports, tags, the seven codes) and the
      vector tests in `test_http_profile.py`, both schemes; passed.
- [x] 5a.2 Accept one spelling of everything the profile signs (D2):
      - the covered components in the profile's order;
      - the signature parameters in the order `created`, `keyid`, `tag`;
      - `Market-Audience` equal to its canonical list serialization;
      - one `sha-256` member in `Content-Digest`, in canonical form.

      Refuse any other spelling as malformed. Verify by unit tests under both schemes:
      a request whose parameters, components, audience spacing or digest members are
      spelled otherwise refused, though its RFC 9421 signature verifies
      (marketplace-identity "A request signs its parameters in another order").
      `_select` compares the covered components and the parameters as ordered
      tuples; `_audience` and `_require_canonical_digest` compare the field value
      with its re-serialization (one `sha-256` member, no parameters), on requests
      and responses; a principal in `keyid` or the audience must be written as
      `principal_text` writes it. Unit, `test_http_profile.py`, both schemes: each
      misspelling is re-signed by `http-message-signatures`' own signer (its base
      builder, for a parameter order its public `sign` does not write), and a
      test-local oracle (the library's verifier over the public scheme registry)
      verifies it, then the profile refuses it as malformed —
      parameters `keyid, created, tag`, two components swapped, an audience without
      the space after its comma, a digest with a second member, a parameter, or
      another algorithm; a response re-signed the same way with its parameters or
      components reordered or a digest parameter is malformed; an EIP-191 address
      in upper case as a request's or a response's `keyid`, or as an audience member,
      is malformed; the oracle accepts the profile's own spelling of each; passed.
- [x] 5a.3 Send `Market-Resource` only for an operation with a target (D2, D11). A
      request with no resource omits the field and its component. A response to it omits
      `"market-resource";req`, so each of request and response has two coverage lists.
      `RequestBinding`, `MarketRequest` and `stated_request_binding` carry an absent
      resource as absent, not as an empty string. The request hash tells absent from
      present. Verify by unit tests under both schemes:
      - a targetless request and its response sign and verify;
      - adding or removing the field after signing fails;
      - a response bound with the other coverage list fails.

      `RequestBinding.resource` is `str | None`, defaulting to `None`; a present
      resource is non-empty. Verification picks the coverage list by whether the
      request carries the field; `stated_request_binding` needs only
      `Market-Operation` and `Market-Request-ID`. The request hash frames
      `("absent",)` or `("present", resource)`. Unit, `test_http_profile.py`, both
      schemes: the four cases above, the targetless vectors, a binding without the
      resource failing against a targeted response, the hash differing for an
      absent resource and one named `"absent"`, and an empty resource refused;
      passed.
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
      `principal` and `audience` members must be written as `keyid` writes them;
      `proof` is the signature in its scheme's canonical encoding, as `SignatureProof`
      writes it; a `None` resource is left out when serialized; a response record's
      answered-request values are bounded only by what a header carries, since a
      refusal binds what its request stated). `wire.RecordField`
      names their keys. `sign_market_request` and `sign_market_response` now return
      `SignedRequest`/`SignedResponse` (`headers`, `record`); `VerifiedRequest`
      gains `proof` and `record`; `ResponseVerification` gains `record`. A delivery
      bound by `@target-uri` produces `record=None`. Unit, `test_records.py`, both
      schemes, targeted and targetless: the three cases above, no digest or header
      key in either record, and a request or response record holding what no
      signature carries refused; `test_http_profile.py` a refusal over a 200-character
      stated operation signed, its record and verification equal; `test_wire.py`
      holds the record models' fields to `RecordField`; `test_http_profile.py` a
      delivery with no record; passed.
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

      `market_identity.evidence`: `verify_request_evidence(retained, body=,
      trusted=, expected_role=, expected_operation=, expected_resource=)` and
      `verify_response_evidence` (no role), answering
      `RequestEvidenceVerification`/`ResponseEvidenceVerification` with a
      `RequestEvidence`/`ResponseEvidence` view. A version 3 record is verified by
      rebuilding its headers (`http_profile.rebuild_request_headers`,
      `rebuild_response_headers`) and running the profile's own verifier without
      freshness (`check_market_response` is `verify_market_response` less the skew);
      a version 2 envelope through its canonical bytes and its canonical body hash.
      `expected_resource` defaults to unchecked, and `None` expects none; a version 2
      empty resource reads as `None`. Captured: `tests/unit/vectors/market_request_v2.json`
      and `market_request_v2_targetless.json`, signed by version 2 signing with
      conftest's keys. Unit, `test_evidence.py`, both schemes: a publication record
      stored as JSON verifying with no clock anywhere; each altered request field
      (role, method, operation, resource added or removed, request ID, timestamp,
      origin, audience, proof) and response field (status, timestamp, method,
      operation, resource, request ID, proof) and an altered body failing; another
      principal of the signer's own scheme failing the proof (`invalid_proof`) for
      each; an end acknowledgement verified by the seller alone with no role; for
      each verifier, an untrusted principal, each unmet expectation, an unknown
      protocol and a malformed record refused; the version 2 request and response
      vectors (the response's signed role unread) verifying into the same view
      types as version 3 records, each version 2 view equal to its envelope's
      values, a changed version 2 body or field failing for each, and a
      version 2 empty resource read as `None`; passed. 2.5's
      `test_v2_evidence.py` still passes.
- [x] 5a.6 Carry records in the client-side capture seam (D23). `CapturedEnvelope` holds a
      version 3 record, its body and the expected principals. The version 2 form stays
      until section 15 removes version 2 signing, since clients move section by section.
      `capture_envelope` checks the body against the record's digest. Verify by unit tests:
      a captured version 3 response and request whose records verify through 5a.5; a body
      differing from the signed one refused before the sink runs.
      `capture_envelope(sink, envelope=<record>, raw_body=, verified_at=,
      expected_principals=)` verifies the record against the body and the expected
      principals through 5a.5 before the sink runs (a record keeps no digest, so the
      check is the record's own verification), and hands the sink a
      `CapturedEnvelope` whose `envelope` is the record and whose `headers` are
      empty; a record given headers is refused. The version 2 form and the
      dataclass's positional fields are unchanged. Unit, `test_capture.py`, both
      schemes: the two captures verifying, a changed body and another principal set
      refused with the sink not run, and headers refused; passed.
- [x] 5a.7 Add a producer fixture to `kit/identity`'s `src/`: signed version 3 requests
      and responses, and their records under both schemes. Later sections' consumer tests
      draw their messages from it (`contract-fixtures.md`, "Signed protocol messages come
      from the producer's fixture"; section 2's notes). Verify by a unit test that every
      fixture message verifies and every record verifies through 5a.5.
      `market_identity.fixtures.messages`: `build_signed_request`,
      `build_signed_response`, `build_market_request`, `development_signer`,
      `development_authority`, `validate_request_record`,
      `validate_response_record`. Its keys are derived by SHA-256 from fixed labels,
      so no key literal is committed. Unit, `test_fixtures.py`, both schemes,
      targeted and targetless: every request and response verifying live (the record
      verification produces equal to the fixture's) and as evidence from its JSON,
      the validators accepting them and refusing a resource that should be absent,
      and the development signers distinct and deterministic; passed.
- [x] 5a.8 Verify the section: `make -C kit/identity test` (unit); `make
      check-architecture`; `make check-packaging`.
      End-to-end: none — no authority speaks version 3 until section 16.
      `make -C kit/identity test`: 477 passed (unit). `make -C
      kit/authenticated-requests test` against the rebuilt wheel: 146 passed (unit
      and library integration). `make check-architecture`: passed. `make
      check-packaging`: passed. End-to-end confirmed: none.

Notes (section 5a):

- Correction (plan amended again 2026-11-27; D21, D25): section 5d adds `query` to the
  request record 5a.4 defined, `?` where the request had no query, and regenerates
  5a.7's fixture with a request carrying a query.
- Outside the plan: the new API reaches `kit/authenticated-requests`, which this
  commit adapts only so its suite passes: it reads `.headers` from
  `sign_market_response`, and treats a route resource `""` as none (`or None` in
  `AdmissionCore.verify` and `admit`), since `RequestBinding` now refuses an empty
  resource; its tests send `resource=None` by default and expect the renamed tag.
  Section 5c replaces the `or None` with a route's declaration that its operation
  has no target. An `operation_mismatch` body therefore names a targetless
  route's resource as `null` where it named `""`.
- The targetless `operation_mismatch` body's `null` is proven by 5c.2's tests,
  where the route's declaration lands.
- Fixed from the fresh-context check: a response record capped the stated values a
  refusal binds, so signing a refusal over a long stated operation raised; a request
  record capped the audience and `timestamp` a verified request may carry; the
  profile's record-rebuilding and freshness-free response check were public
  (`_check_market_response`, `_rebuild_request_headers`, `_rebuild_response_headers`
  and `_record_binding` now, imported by the evidence module alone); one test was
  weakened to accept either code; the response verifier's refusals, the response
  record's validation, the response spelling cases, a changed version 2 response
  body, the response validator's refusal and the sink left unrun on a principal
  mismatch were untested; test keys lacked their development-value comment. A
  second check found the profile accepting an EIP-191 principal in another case,
  whose record could not rebuild its base and whose response record raised (now
  malformed); the tests building RFC 9421 bases by hand (now the library's own
  signer, so no framing is the test's); an unreachable comparison in the request
  evidence verifier; a docstring naming readers that do not yet exist; a `method`
  in the evidence view, which D22 does not list (dropped); and altered-principal
  cases that failed at parsing rather than at the proof under one scheme, an
  untested response proof change, and version 2 views compared by type alone.
- `VerificationCode` moved to `market_identity.codes`, re-exported from
  `market_identity.verification` and the package: the capture seam verifies records
  through the evidence verifiers, and `verification.py` imports the capture seam, so
  the codes could not stay there without an import cycle.
- A record's `resource` may be given as `None` on construction, which reads as
  absent; serialization leaves the key out.
- `test-before` at `f4af51435` on `tests/unit/test_http_profile.py`: 143 failed, 23
  passed — most on `sign_market_request(...).headers`, which the base lacks; that
  shows less than a behavioural failure. The other new test files import what only
  this section adds, so they fail at collection there.
- For sections 6–15: sign with `sign_market_request(...)` and read `.headers` and
  `.record`; the admission's verified request carries `.record`; verify retained
  evidence only through `verify_request_evidence`/`verify_response_evidence`;
  consumer tests draw messages from `market_identity.fixtures.messages`. A response
  record's method, operation, resource and request ID are whatever its signature
  bound, which for a refusal of an unverified request are the stated values, so they
  are held only to what a header can carry.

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

      `ReplayStore.conclude(principal, request_id, *, now)`: one transaction that
      clears a live `RECORDED` row's lease end where it has no outcome and its lease
      has ended, keeping the owner, then reads the row — `None` when no live row holds
      the key. A concluded row is no lease end, an owner, no outcome; no other row has
      that shape, so it needs no column. `SqliteReplayStore` runs it under `BEGIN
      IMMEDIATE`; `SqlAlchemyReplayStore` as an `UPDATE` then a read in one
      transaction, the update taking SQLite's write lock even when it matches nothing
      (5b.2's second test). `RequestReplay._resolve` answers a `RECORDED` row with no
      outcome and an ended lease only from `conclude`'s row: `Answered` if recorded
      meanwhile, `OutcomeUnknown` only if that row is concluded (`Row.concluded`),
      `Expired` if gone, else `InProgress`. `StoreUnavailable` (exported) is raised,
      chained, for any failure of any store step in `admit`, `renew`, `complete` and
      `sweep`. Rule cases in `tests/rules.py`, unit against the in-memory double
      (which gains `conclude`) and library integration on both stores over real
      SQLite files: the first three cases above (the conclusion keeping the owner
      and a second retry still `OutcomeUnknown`), and an outcome recorded between
      the retry's read and its concluding write (a test adapter recording first)
      answered `Answered`; passed. Unit, `tests/unit/test_store_failures.py`,
      against the double behind an adapter failing the named step: the concluding
      write refused surfacing `StoreUnavailable` chained to the store's error with
      the row not concluded, and every other step refused (`claim`, `get`,
      `release`, `record`, `renew`, `sweep_batch`, `reclaim`) surfacing it, each
      chained; passed. The task asked for the refused concluding write as a rule case
      on both stores too; the adapter raises before any store is reached, so a real
      store adds nothing there, and a real lock refusing the concluding write is
      5b.2's SQLAlchemy cases. Existing integration tests now expect `StoreUnavailable`:
      two chained to the driver's error, one ("kept changing") to the SQLAlchemy
      store's own `RuntimeError`.
- [x] 5b.2 Prove the ordering against a real database. Library integration on both
      stores over one SQLite file the "handler" also writes. The handler holds its own
      write transaction past its lease; its exact retry is not answered `OutcomeUnknown`
      while that transaction is open. It is answered store-unavailable, or waits, as the
      store's lock handling gives. After the handler commits, the retry concludes the
      attempt. A read then shows the handler's write, and a replacement write is not
      overwritten. Cover the SQLAlchemy store's retry older than the skew, which read
      plainly before (D7's 61 F1 note).
      Library integration, `tests/integration/test_conclusion_order.py`, on both
      stores, each meeting the held lock with no busy timeout, for a retry within the
      skew and one older than it: the handler's connection holds `BEGIN IMMEDIATE`
      and an insert past the lease; the retry raises `StoreUnavailable` and the row's
      lease end is untouched; after the handler commits, the retry is
      `OutcomeUnknown`, a read shows the handler's write, the caller's replacement
      write stands after the attempt's late `complete`, and a later retry receives
      the recorded outcome; passed (4 cases). Which step meets the lock: the claim
      within the skew on both stores, the `sqlite3` store's `get` (under `BEGIN
      IMMEDIATE`) older than it, and only on the SQLAlchemy store older than the
      skew the concluding write itself, after a plain read. The replacement check
      shows that the late `complete` touches no domain row; the handler writes once,
      so nothing of its could overwrite it. A second test, both stores: a concluded
      attempt's retry older than the skew is still refused while a transaction holds
      the lock, then `OutcomeUnknown`; passed (2 cases). Only on the SQLAlchemy store
      is that refusal the matchless concluding write's; the `sqlite3` store's read
      already takes the lock.
      `change-workflow run test-before` at `f4af51435` on a scratch copy expecting any
      exception (so it imports nothing new): only the SQLAlchemy store's retry older
      than the skew fails there, answered `OutcomeUnknown` from the read (`DID NOT
      RAISE`); the `sqlite3` store already ordered it, and the SQLAlchemy claim met
      the lock. The scratch copy was deleted.
- [x] 5b.3 Verify the section: `make test-request-replay` (unit and library
      integration).
      End-to-end: none — nothing deployed uses it until section 16.
      `make test-request-replay`: mypy strict clean; 73 unit and 91
      library-integration tests passed. `make -C kit/authenticated-requests test`
      against the rebuilt wheel: 146 passed. End-to-end confirmed: none.

Notes (section 5b):

- For section 5c: catch `StoreUnavailable` from `RequestReplay.admit` for the 503;
  `complete` raises it too, which `AdmissionCore.finish` already logs and survives.
  A store wrapper in a test refuses a step by raising anything — the guard wraps it.
- The README's admission table, its stores section, the renewal module's docstring
  and its loss log now say a retry concludes the attempt before `OutcomeUnknown`, and
  that a handler holding its own SQLite database's write lock loses its lease but
  keeps the guarantee.
- For the round's review and the authority sections: the ordering holds on SQLite
  alone, where the concluding write waits for the database's one write lock. On
  PostgreSQL, which the stores and the DDL support and the registry may run, a
  handler's transaction on its own tables does not conflict with the replay row, so
  `OutcomeUnknown` may precede its commit. D7 states the guarantee for SQLite, but
  the delta's requirement ("Each route declares how an exact retry is resolved")
  says it without that scope; the docstrings and README here say SQLite. No
  authority runs a `RECORDED` route on PostgreSQL in this change's tests; whether the
  requirement is narrowed or PostgreSQL needs its own ordering is the owner's.
- `RequestReplay._step` maps every exception a store step raises to
  `StoreUnavailable`, a store's own defect included, as the delta's "a failure of the
  authority's replay store" reads; the caller retries the same request.
- Fixed from the fresh-context check: the ordering claims, stated for any database,
  now name SQLite; `OutcomeUnknown` after `conclude` required no concluded row
  (`Row.concluded` now); an unreachable re-raise in `_step` and a redundant
  `lease_until IS NOT NULL` were removed; the conclude/record race, a refused
  `record`, the chained cause in the refusal cases and a non-matching concluding
  write against a held lock were untested; the refusal cases ran at both levels
  though the adapter never reaches a store (now unit only, the adapter in
  `tests/support.py`); the ordering test left connections open and its comment
  misdescribed the `sqlite3` store's read; the renewal's loss log said a retry is
  told the outcome is unknown where SQLite's lock orders it. Declined: a
  `MagicMock(wraps=...)` in place of the adapters, which `testing-python.md` names
  for injected collaborators; the package's existing tests interleave and refuse
  steps through small adapters (`CompetingFirst`, `VanishingConflicts`), which
  `concurrency-tests.md` admits, and these follow them.
- A second fresh-context check found the second ordering test's claim and comment
  stated for both stores where only the SQLAlchemy store's concluding write meets the
  lock (reworded), the two branches after `conclude` reachable only across processes
  uncommented (each now names its case), and wording nits; fixed. It repeated the
  PostgreSQL scope and the broad `StoreUnavailable` mapping, both recorded above for
  the owner. The section's "Touches" line omits the README, `renewal.py`,
  `__init__.py` and `tests/unit/`, which it also changed.
- Fix from implementation review 71 F1 (triage of round 2): `conclude` took only the
  key, so a retry whose row expired between its read and its concluding write, its key
  then claimed by another request, was answered that request's recorded outcome, or
  told it was in progress. `ReplayStore.conclude` now takes the retry's `Entry`; both
  stores condition the concluding update on its hash and origin and answer `None` when
  the row under the key holds another request (`store.same_request`), and the guard
  rechecks the returned row, so the retry is `Expired`. The in-memory double and the
  README follow. Proven by three rule cases, each run on the in-memory double (unit)
  and both stores over real SQLite (library integration): a retry meeting a
  replacement recorded, and one still running, is `Expired` and leaves the
  replacement's row as it was; and `conclude` called directly once the replacement's
  own lease has ended answers `None` and leaves its row, proving the stores' condition
  apart from the guard. A unit case proves the guard's recheck against a store
  answering another request's row.
  Evidence: `make test-request-replay` — mypy strict clean; 77 unit and 97
  library-integration tests passed. `make -C kit/authenticated-requests test` against
  the rebuilt wheel: 199 passed (unit and library integration). `change-workflow run
  test-before` at `528a5a945` over `tests/rules.py`, `tests/support.py` and
  `tests/integration/test_store_rules.py`: 6 failed, 44 passed — the two retry cases
  on both stores on `admission == Expired()`, and the direct `conclude` case, whose
  signature is new; the unit cases cannot run there, the double's `conclude` taking
  the new signature. A scratch mutation confirmed each half alone is proven: without
  the guard's recheck the unit case fails, and without the stores' identity check the
  direct case fails on both stores. End-to-end: none — nothing deployed uses it until
  section 16.
  `change-workflow run pre-commit`: `after-functional-change at 528a5a945: passed,
  exit 0`; `pre-commit-functional at 528a5a945: passed, exit 0`; `pre-commit at
  528a5a945: passed, exit 0`.
  The fresh-context check found no correctness defect; it found that neither half of
  the fix was proven alone (the direct `conclude` case and the guard's unit case were
  added), the proposal's two statements of the order unscoped to SQLite, D7's opening
  sentence unscoped, the decision recorded inline rather than as a history paragraph,
  the `Expired` wording in the guard's docstring and the README conflating cases, the
  guard's recheck uncommented, and a blank line at the end of `tests/rules.py`; all
  fixed.
- The owner's direction in that triage: the delta requirement "Each route declares how
  an exact retry is resolved" is narrowed to promise the conclusion's order only where
  the replay store is on the authority's own SQLite database, PostgreSQL getting no
  such order; D7 records it. That settles the PostgreSQL scope recorded above.

## 5c. The admission core amended

Answers a failed admission with a signed 503, concludes an ended attempt through 5b, and
checks a targetless operation's absent resource. It also hands records to evidence
capture (D3, D7, D11, D13, D23; marketplace-identity "The replay store fails while a
request is admitted", "A retry arrives while the handler holds the authority's
database", "A recorded route's store refuses every renewal while its handler runs", "A
request for an operation with no target states a resource"). Touches
`kit/authenticated-requests/src/market_authenticated_requests/` (`core.py`, the two
forms, the route table and `RouteAdmission`) and its tests. The kit is new in this
change, so nothing is bumped.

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

      `AdmissionCore.admit` catches the component's `StoreUnavailable` and answers a
      signed 503 `{"code": "admission_unavailable", "detail":
      ADMISSION_UNAVAILABLE_DETAIL}`, logged at error, nothing dispatched; a
      replay-store failure no longer reaches the 500. Library integration,
      `tests/integration/test_answers.py`, in both forms and schemes: a refused
      reservation answered the 503 on a `RECORDED` and a `RERUN` route, nothing
      dispatched, the failure logged at error naming the request; a store refusing
      every renewal, then every write while the test holds it closed — the retry
      after the lease answered the 503, the loss logged once at error naming the
      request, then, the store open again, the handler's outcome recorded and a
      later retry receiving it, one dispatch; and, over the `sqlite3` and the
      SQLAlchemy store each with no busy timeout and the renewal's waits never
      stepped, a `POST /hold` handler holding `BEGIN IMMEDIATE` and a write on the
      toy's database past its lease: its retry answered the 503, then after the
      handler commits answered 409 `exact_retry_outcome_unknown`, a read showing
      the write, a replacement set answered 200 and standing after the handler
      returns, and a later retry receiving the recorded outcome; passed. The last
      two each run with the retry within the skew, meeting the store at its claim,
      and older than it: then the closed store refuses the concluding write, and on
      the SQLAlchemy store the held lock meets the concluding write after a plain
      read, the case design review 61 F1 named — which step meets it was confirmed
      by hand from the logged tracebacks; the tests assert the answers, 503 then 409.
      Under the `sqlite3` store the older retry's read already takes the lock. The
      loss is asserted logged once over the whole attempt, its stop included. The
      existing renewal-loss test, renewal refused but writes accepted, still answers
      outcome-unknown: the case D7 names of a store unwritable for a whole lease,
      after which the retry concludes the attempt. A trust that raises while
      admitting is a signed 500 with nothing dispatched, in both forms (library
      integration); passed.
- [x] 5c.2 Let a route declare that its operation has no target (D2, D11). In either form,
      a request stating a resource for such a route, or stating none for a route with a
      target, is answered a signed 400 `operation_mismatch`. A targetless route's answers
      bind no resource. Verify by library integration tests in both forms: the delta's
      scenario, the reverse case, and a targetless request admitted and answered signed.
      `RouteBinding.resource` is `str | None`, `None` for an operation with no target
      (an empty string refused where it is declared); a `RouteAdmission` given no
      `resource=` declares no target; `fixed_resource` takes its value. `admit`
      compares the stated operation and resource with the route's, so either
      direction is an `operation_mismatch` whose body names `null` for the side with
      none. 5a's `or None` stopgap is gone. Library integration,
      `test_admission.py`, both forms and schemes: a resource stated for the
      targetless `POST /items` answered 400 with `bound.resource` `null`, nothing
      dispatched; none stated for `POST /items/{item}/set` answered 400 with
      `stated.resource` `null`; a targetless publish admitted and answered signed
      over a binding without the resource, its `Signature-Input` covering no
      `market-resource`; passed. Unit, `tests/unit/test_routes.py`: a binding of
      `""` and `fixed_resource("")` refused where they are declared, `None`
      accepted; passed. The toy's time route is now targetless; the "body holds
      no resource" and "fails before its admission" cases moved to `POST /claims`,
      whose resource is the body's `item`.
- [x] 5c.3 Hand records to evidence capture (D23):
      - the admission (`Admitted`) carries the verified request's record and body bytes,
        for a handler that keeps the request before it answers;
      - `SignedOutcome` carries the request's and the response's records with both
        bodies, in place of the response's raw headers.

      Verify by library integration tests in both forms: a dependency-form handler and a
      middleware-form handler each reading the admission's record; the hook's records
      verifying through `kit/identity`'s evidence verifiers with the authority's and the
      caller's principals.
      `AdmissionCore.verify` answers `Verified(request, body)`, which `admit`,
      `refuse_unserved` and `refuse_unbound` take; `Admitted` gains `record` and
      `body`; `SignedOutcome` is now `request`, `request_body`, `response`,
      `response_body` (the two records and bodies), its status in the response record.
      Library integration, both forms and schemes: `test_admission.py`, the publish
      handler keeping its `Admitted`, whose body is the bytes sent and whose record,
      from JSON, verifies through `verify_request_evidence` with the caller's
      principal, role, operation and no resource; `test_answers.py`, each hooked
      outcome's request record verifying with the caller's principal and its response
      record with the authority's, both bodies the bytes exchanged; passed.
- [x] 5c.4 Verify the section: `make -C kit/authenticated-requests test` (unit and
      library integration) against 5a's and 5b's builds; `make check-architecture`.
      End-to-end: none — no authority composes the core until section 6.
      `make -C kit/authenticated-requests test` against the rebuilt identity and
      replay wheels: 27 unit and 172 library-integration tests passed. `make
      check-architecture`: passed. End-to-end confirmed: none.

Notes (section 5c):

- Correction (plan amended again 2026-11-27): section 5e builds on 5c.2's targetless
  declaration for the public operation, which has no target (D24, D28).
- For sections 6–15: a route whose operation has a target passes `resource=`
  (`path_resource`, a body-derived `ResourceOf`, or `fixed_resource(value)`); one
  with none passes nothing, and a middleware-form table returns `resource=None`.
  A handler keeping the request reads `admitted.record` and `admitted.body`; a
  signed-outcome hook reads `outcome.request`/`request_body` and
  `outcome.response`/`response_body`, filtering by `outcome.request.operation`.
  A caller answered 503 `admission_unavailable` retries the same request.
- A body the route cannot bind (`ResourceUnbound`) applies only to a route with a
  target; a targetless route refuses a bad body in its handler.
- `change-workflow run test-before` at the round's base `f4af51435` shows nothing:
  that kit code predates 5a and fails against the new identity wheel on every test.
  At 5c's starting commit (`--at dc3dc1003`): `test_answers.py` fails at collection
  (`ADMISSION_UNAVAILABLE_DETAIL`); `test_admission.py` 24 failed, 66 passed — the
  new cases fail with 404, since the base's toy lacks `/items` and `/claims`,
  which shows less than a behavioural failure; the reverse mismatch case passes
  there, 5a having made an absent stated resource differ from a route's. 5b's
  test-before shows the ordering defect at the component.
- `AdmissionCore.admit` catches only `StoreUnavailable`, for the 503; any other
  error while admitting — the authority's trust or signer raising — reaches the
  wrapper, which answers it a signed 500 through `fail_unadmitted` in either form
  (the middleware form now catches it around `admit`, as the dependency form's
  wrapper already did).
- Fixed from the fresh-context check: every 503 case met the store at its claim, so
  none drove the concluding write through the core (now the older-than-skew
  variants); the hold test renewed on real time, so a slow run could renew after
  the commit (now a never-stepped sleep); the 503's log was unasserted;
  `fixed_resource("")` passed declaration (now refused there); the test-before note
  was wrong (now run, above); wrapping nits. A second check found the middleware
  form answering a non-store error while admitting unsigned (now a signed 500, with
  a test), the core's docstring saying a 500 means only a route raised, a test name
  describing a wait the test never makes, the loss's single log asserted before the
  renewal stopped, an unneeded yield, and a misnumbered D7 case; all fixed. The
  section's "Touches" line omits `__init__.py`, which it also changed.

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

      `sign_market_request` and `verify_market_request` take `query`, the target's
      query suffix: empty for none, else `?` and the query, as `encode_query` builds
      it; the authority passes `?` and the raw received query. `""` and `?` both cover
      `?`. A suffix not starting with `?` is a `ValueError`; a received query outside
      RFC 3986's grammar is `malformed_envelope` (the library parses every URL to it).
      A delivery's query is its target URI's, so passing both is a `ValueError`.
      `VerifiedRequest.query` is the covered value; `request_hash` frames the query's
      SHA-256, since `frame_fields` caps a field at 4096 bytes. The published vectors
      `tests/unit/vectors/market_v3.json` were regenerated (request vectors changed,
      response vectors byte-identical, asserted while regenerating) and gained a
      `query_request_headers` vector for `GET ?limit=50&offset=0&status=open`. Unit,
      `test_http_profile.py`, both schemes: each listed case, plus the query vector
      byte-identical, an uncovered `@query` malformed, a query longer than a framed
      field still hashing, suffixes outside the grammar refused for signing; passed.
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

      `RecordField.QUERY` sits after `method`, so a record serializes in the
      design's order (`protocol`, `principal`, `role`, `method`, `query`, …).
      `RequestRecord.query` is required and only a covered value (`?…`, never `""`).
      `market_identity.fixtures.messages.build_signed_request` takes `query`, which
      `FixtureRequest.query` carries for the consumer to append to its path, and
      `READ_QUERY` gives a read's query; `validate_response_record` refuses `query`.
      Unit, both schemes: `test_records.py`, a round trip with a query and with
      none, its JSON order, an empty, unprefixed, spaced or bad-escape query refused,
      a missing query refused; `test_evidence.py`, a publish record's query `?` and
      it verifying, an altered query among the altered fields, a queried record
      verifying and failing as `invalid_proof` once its query is altered, the version
      2 vectors unchanged and verifying; `test_wire.py`, the fields held to
      `RecordField`; `test_fixtures.py`, every fixture request with and without a
      query verifying live and as evidence; passed.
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

      `encode_query(items)` in `http_profile.py`: `urllib.parse.quote(…, safe="")`
      on each key and value, so only unreserved characters stay literal. It takes
      `(str, str)` pairs; a typed client converts its integers. `httpx` joins
      `kit/identity`'s dev group for the transport test (relocked). Unit,
      `test_http_profile.py`: deterministic and empty for no items; repeated keys,
      reserved characters, `+`, `~` and non-ASCII as stated; a URL sent through
      `httpx.MockTransport` arriving with the signed query and verifying; passed.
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
      reads the fields case-insensitively and checks presence only: whether the stated
      values can be signed over is `stated_request_binding`'s, as for every refusal.
      Unit, `test_http_profile.py`: each listed case, the binding equal to what
      `stated_request_binding` reads from the headers, the check holding for
      lower-cased names and failing for either signature field alone; passed.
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
- For 5e and sections 6–15: an authority passes `query="?" + raw` where the ASGI
  `query_string` is non-empty, else nothing; a typed client signs and sends
  `encode_query(items)` appended to its path, never `params=`. The public request's
  answer verifies through `verify_market_response(request=public.binding, …)`.
- `change-workflow run test-before` for `test_evidence.py` at the round's base
  (`2744f8d1c`): 34 failed, 24 passed — the base's `sign_market_request` takes no
  `query`, so every case signing through the helper fails with a `TypeError`, which
  shows the API is new more than a behavioural failure. `test_http_profile.py` fails
  there at collection, importing `encode_query`.
- `query` defaults to `""` on signing and verifying, so the core's suite passes until
  5e hands it the raw query. An authority verifying outside the core with no query
  would cover `?` while its URL carries one; every authority verifies through the
  core (D3), which passes it from 5e.
- Fixed from the fresh-context check: the received-query grammar check was tested
  only with a character the library refuses anyway (now also a `#`, which a URL
  parser would read as a fragment, covering less than the verified request states);
  docstring wrapping; `_UNCOVERED_TARGET` renamed `_PLACEHOLDER_URL`, since its query
  is covered; the fixture's usage example now imports `READ_QUERY` and sends a GET;
  the change index row's "Planning next" sentence, stale since the re-plan. Declined:
  making the fixture sign a query by default — consumers opt in with `query=`, and
  the default request, a POST reservation, has none.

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

      `received_query(scope)` (`application.py`) answers `?` and the
      `query_string` decoded as Latin-1, so a byte no query may hold fails as
      malformed, or `""`; `AdmissionCore.verify` now requires `query=`, which the
      wrapper and `RouteAdmission` pass, and which the unmatched-request fallback
      passes too. Library integration, `test_admission.py`, both forms and schemes:
      a read and a re-run write whose query was changed after signing each a signed
      401 `Invalid request proof` bound over the route, nothing dispatched, and the
      same read with its signed query then served (before this the core covered `?`
      for every request, so that read would have been refused too); a recorded and a
      re-run route's exact retries with the same query answered the recorded outcome
      and re-run told it is a retry; a request ID reused with a changed query, or
      none, a signed 409 changed reuse; a raw `\xe9` query byte, sent through the
      application's ASGI scope since an HTTP client percent-encodes it, a signed 401
      `Malformed request proof` bound over the route; passed.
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

      The mark is `PublicBinding(operation)` (`routes.py`), which a middleware-form
      table's `resolve` returns and its `declares` covers, and
      `PublicAdmission(core, operation=)` (`dependency.py`) in the dependency form;
      the handler receives `PublicAdmitted(binding)`. `AdmissionCore.admit_public`
      refuses a request carrying `Signature` or `Signature-Input` with a 400 signed
      over its stated identity, answers `operation_mismatch` signed over the route's
      operation and the stated request ID, and answers a request stating no request
      identity unsigned; `finish_public` signs the handler's answer over the
      binding, `fail_public` a 500, and neither reserves, records, nor calls the
      signed-outcome hook, which carries a verified request's record. Library
      integration, `test_public.py`, both forms and schemes: the public read 200,
      verifying through 5d.4's binding and not another's, no replay row and no hooked
      outcome; a signed request, and one carrying either signature field alone,
      refused 400 signed; another operation and a stated resource each a signed
      `operation_mismatch`; no identity unsigned; a raising public handler a signed
      500 whose log holds the error. The caller's scheme varies only the signed
      request's case: a public request carries no caller signature, and the toy
      authority signs under Ed25519. Unit: `test_inventory.py`, a public route
      passing the inventory in either form, a route with no mark beside it still
      refusing startup naming it, a public route outside the core's wrapper refusing
      to serve; `test_routes.py`, an empty public operation refused; passed.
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

      The wrapper's `_refuse_unserved`, which both forms' unmatched paths reach,
      answers a request whose identity `stated_request_binding` reads and which
      `is_public_request` holds through `AdmissionCore.refuse_unserved_public`,
      unverified; any other is verified first, as before. Library integration,
      `test_public.py`, both forms: each listed case, every answer verifying over the
      stated identity; the caller's scheme varies the unknown-profile and forged
      cases alone; passed.
- [x] 5e.4 Verify the section: `make -C kit/authenticated-requests test` (unit and
      library integration) against 5d's build; `make check-architecture`.
      End-to-end: none — no authority composes the core until section 6.
      `make -C kit/authenticated-requests test` against 5d's rebuilt identity wheel:
      31 unit and 224 library-integration tests passed. `make check-architecture`:
      passed. End-to-end confirmed: none.

Notes (section 5e):

- For sections 6–15: a middleware-form table returns `PublicBinding(operation)` for
  a public route and declares it; a dependency-form route takes
  `Depends(PublicAdmission(core, operation=...))`. The registry's descriptor read
  is the only public operation (D24). A handler wanting the query reads it from the
  framework as usual; only verification needs it raw, which the core reads itself.
- `change-workflow run test-before` copies only the named file into the earlier
  commit, and 5e's tests rest on `support.py`'s new public route and query
  parameter, so it would show only their absence: not run.
- `verify_market_request`'s `query` stays optional (5d's notes): the core now
  always passes it, and the evidence verifier passes the record's.
- Fixed from the fresh-context check: two docstrings left unwrapped, one
  ungrammatical, and `routes.py`'s not naming `PublicAdmission`; the public
  binding's test moved to `test_routes.py`; `PublicAdmission`'s missing-wrapper
  guard untested (now tested); `received_query` exported with no consumer (no longer
  exported); the 404/405 body and the unsigned 400 built twice (now one helper, and
  `answer(None, …)`); the claims of both schemes for public cases, and of a
  malformed query byte through the core, overstated (now reworded, and the byte
  tested); the stated-resource mismatch's code unasserted (now asserted).
- Fix from implementation review 92 F1 (triage of round 3): one predicate,
  `is_public_request`, served both the public route and the unmatched fallback, and
  checked only that `Signature` and `Signature-Input` were absent, as 5d.4 planned,
  so a descriptor request carrying `Market-Audience`, `Market-Request-Origin` or
  `Content-Digest` without a signature was dispatched and answered 200, though the
  delta's public request carries none of them. `is_public_request` is now that
  shape, the builder's: both identity fields and none of the five a signed request
  carries; `admit_public` refuses any other request stating an identity with the
  signed 400, its detail naming the five. The unmatched fallback keeps the delta's
  broader rule through the new `carries_signature_fields` (`kit/identity`): an
  identity stated and no signature field, whatever else it carries, is answered the
  signed 404/405 unverified, so review 85 F1's disposition stands. Docstrings of the
  profile, `PublicBinding`, `PublicAdmission` and the fallback follow. Unit,
  `test_http_profile.py`: each of the five fields, in either case, defeats the public
  shape, and only the two signature fields set `carries_signature_fields`. Library
  integration, `test_public.py`, both forms and schemes: audience, origin and digest
  each sent unsigned to the descriptor is a signed 400 bound over the stated
  identity, the handler not answering and no replay row; each on a mistyped path is
  still the signed 404, no replay row.
  Evidence: `make -C kit/identity test`: 545 passed (unit). `make -C
  kit/authenticated-requests test` against the rebuilt identity wheel: 279 passed
  (31 unit, 248 library integration). `make check-architecture`: passed.
  `change-workflow run test-before --at 38ba2876a` (`TEST_BEFORE_DIST=dist-identity`)
  over `test_public.py`: 16 failed, 44 passed — the twelve matched-route cases
  answered 200, and the signed-request case's four on the detail now naming five
  fields; the mistyped-path cases pass there, as the fallback was already this broad.
  Over `test_http_profile.py`: a collection error, `carries_signature_fields` being
  new. End-to-end: none — no authority composes the core until section 6.
  The fresh-context check found no correctness defect. Fixed from it: the profile's
  module docstring, `PublicBinding`'s and `PublicAdmission`'s, and the test module's
  heading still describing the signature-only shape; `_SIGNED_ONLY` moved beside
  the module's other constants with a `#` comment; the origin test value given its
  wire form, integer seconds; a repeated signature-field assertion folded; the
  mistyped-path cases now assert no replay row. Declined: exporting the refusal's
  detail as the neighbouring `ROUTE_FAILURE_DETAIL` is, which would add to the kit's
  interface for a test's literal; a 405 case with an extra field, which runs the
  404's code.
  `change-workflow run pre-commit` (local validation of tree `844658931`): `after-functional-change
  at 38ba2876a: passed, exit 0`; `pre-commit-functional at 38ba2876a: passed, exit
  0`; `pre-commit at 38ba2876a: passed, exit 0`.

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

      *Done:* every route is declared in the dependency form, in
      `core/registry/src/core_registry/api/` beside its handler; the inventory at
      `install` refuses any route with no declaration or mark, and the registry starts.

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
      which take the shared administrator key, not a signature. Matches D6's table.
      `listing.validate` writes nothing, so it is a read for D6 and needs no outcome;
      as a non-GET `RERUN` route it still has a double-dispatch case (6.7). Each
      `RECORDED` route (publish, update, delete) writes in one transaction, committed
      once at its end, and holds no write transaction near the 30 s lease: no route
      calls another service, and a refusal before the commit rolls back with the
      request's session. Each caller learns by reading whether its write applied
      (`listing.get`). No difference from the design.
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

      *Done:* `core_registry/api/admission.py` builds `registry_core` as the routes
      import; startup binds its signer and a `SqlAlchemyReplayStore` over an engine of
      its own on the registry's database (`admission.bind`), and the lifespan runs
      `registry_core.sweeping()`. `main.py` serves `app = install(api, registry_core,
      unauthenticated=…)`, the FastAPI application being `api`; its unsigned-error
      handler is gone, so every answer naming a request is signed by the core.
      `publisher_auth.py` is removed (`git rm`). The kit's `trust` is a `Trust`
      protocol of `allows` (`kit/authenticated-requests/…/core.py`), and the
      registry's admits any verified principal. Application integration
      (`core/registry/tests/integration/test_identity_publish.py`, through the typed
      client; raw requests only on the rejection paths): a delayed publish retry after
      a later update answered with the recorded 201, the listing still `closed`; a
      delete retried after a republication, its recorded 204 row held and the
      republished listing kept; `/listingz` answered a 404 signed over the operation
      it stated; a publish stating `Market-Resource` refused 400, signed over the
      route's operation with no resource, nothing written; plus a recorded refusal
      (404) and a recorded signed 500 whose retry is not dispatched (the route's
      collaborator replaced in the module to raise, as the earlier lease test did:
      the registry's routes inject no collaborator to double). The rejection-path
      tests assert the status and the signature only, as `integration-tests.md`
      asks. Library integration in the
      kit: a trust rule admitting a principal no set lists
      (`test_admission.py::test_a_trust_rule_admits_a_principal_no_configured_set_lists`).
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

      *Done:* publish and update keep `{"body_base64", "request": <record>}` from the
      admission (`listing_routes.publication_evidence`), as `publication` and per field
      in `updates`; `RESERVED_LISTING_FIELDS` holds all four names. Application
      integration (`test_retained_publications.py`, typed client): the publication's
      record, its `query` `?`, validated by `validate_request_record` and verified by
      `verify_request_evidence` with the listing's `publisher_principals`, a forged
      body refused (`invalid_proof`: the verifier computes the digest from the body,
      so the proof fails rather than a separate digest check); an update's record
      naming its listing; each of the four names refused by name at publication; a
      row whose evidence is a version 2 envelope read as stored (inserted as the
      migration leaves it, the migration itself proven in 6.4); an update adding its
      `updates` entry with the publication unchanged (the existing evidence test).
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
      replay table from `replay_table_statements(dialect)`, renames the two columns
      with `ALTER TABLE … RENAME COLUMN`, drops `publisher_replay_reservations`, and on
      SQLite marks the header's `user_version` owed a compaction, as
      `kit/schema-migrations` marks its chains'; `migrate_database` then runs `VACUUM`
      outside any transaction and clears the mark (`db/migrations.py`,
      `_compact_if_owed`); a failing `VACUUM` raises `CompactionFailed` and leaves the
      mark, which no test here forces (it needs a held lock waiting out SQLite's busy
      timeout; the kit's engine proves the same order for the other chains);
      `registry-migrate` logs the compaction. Library integration
      (`test_migrations.py`): the floor fixture adopted through both later revisions,
      equal to a fresh chain; a 0.4.0 database, built from the floor fixture's DDL
      and brought to the 0.4.0 revision, with 2,000 replay rows and version 2
      evidence, compacted to under a quarter of its size, the evidence carried under
      the new names, the table gone and the snapshot equal to a fresh chain's; a rerun
      changing no byte and compacting nothing; `--check` naming the revision and
      dropping and compacting nothing (deployment-state "An operator previews the
      upgrade"); the command reporting the compaction. 23 passed.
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
      operation="registry.descriptor.read")` and reads no key. Both bootstraps drop
      `signer` and `caller_role`, take `allow_insecure_http`, refuse a scheme other
      than `https` before sending, send `build_public_request`, verify the answer's
      binding and signer against the descriptor's principals, and refuse a descriptor
      whose base URL is not the one bootstrapped from; `get_registry_descriptor()`
      sends the same request and verifies against the configured registries
      (`registry_client/client.py`). Application integration
      (`test_registry_descriptor.py`): the typed read; both bootstraps; a signer
      outside the descriptor refused, a descriptor naming another base URL refused,
      and another request's signed answer, replayed by a transport, refused as
      `invalid_proof` (each through the async client); the descriptor read without
      the read key a gated registry requires (the read gate set, the filter-spec read
      refused 401 beside it); a key-less client reading it twice through the typed
      client, which verifies each answer, the replay table empty; a request carrying
      signature fields refused 400, signed over its stated identity; a mistyped path
      and a POST answered 404 and 405 `Allow: GET`, each signed over the stated
      identity. Unit (`core/registry-client/tests/test_auth.py`): `http` and `ftp`
      URLs refused naming the scheme through a transport that fails if called (the
      sync client), `http` by the async one. The signature parity test is a unit test
      in the registry's suite (`tests/unit/test_client_parity.py`), moved there from
      the integration tests.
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

      *Done:* `canonical_query_body` and `_query_body` are gone; the client builds every
      query with `encode_query` and sends exactly the signed suffix
      (`registry_client/auth.py`, `sign_registry_request`). `listing.list` reads
      `filter_spec_etag` (412 when stale) and refuses `If-Match` with a 400 naming it;
      the compiler reserves the parameter's name; `core_buyer`'s orchestrator passes
      the ETag unchanged (`etag=`), so it needed no edit, only its exact client pin.
      Application integration: a stale ETag refused 412 naming the current one and the
      current one passing (`test_listings_filtering.py`, typed client); `If-Match`
      refused naming it (raw, rejection path); a query compiled under a replaced spec
      refused 412, and a read whose `limit` a rewriting transport changed refused 401
      (`test_filter_spec.py`). Unit (`core/registry-client/tests/test_query.py`): both
      clients send `filter_spec_etag`, and no `If-Match`, through a signed mock
      registry; the ETag tests no longer patch the clients' private `_request`.
- [x] 6.7 Answer an applied rotation or retirement first (D27). Rotation answers an
      applied intent with the same nonce and intent hash, to the principal it names,
      before its proof-expiry, primary and overlap checks. Retirement answers an already
      retired rotation, to its replacement, before its primary check. Verify by
      application integration tests through the typed client (registry-discovery "A
      rotation is retried after its intent expired", "A retirement is retried after a
      later rotation", "Rotation is retried"). Each route's double-dispatch case sends
      its retry after the intent's expiry and after a later write, and the completeness
      test covers both.

      *Done:* rotation answers an existing rotation with the same nonce and intent
      hash, after the caller is checked as the intent's current principal and before
      the overlap bound, the proofs' expiry and the primary and overlap checks;
      retirement answers a retired rotation, to its replacement, before the primary
      check (`publisher_routes.py`). Application integration
      (`test_publisher_rotation.py`, typed client, through
      `request_replay.harness.run_double_dispatch`): a rotation's exact retry after a
      later rotation and past its intent's expiry, and a retirement's after a later
      rotation, each changing no table but the replay table and answering what the
      rotation read answers; the existing idempotent-rotation test ("Rotation is
      retried"); `listing.validate`'s case; and the completeness test, reading the
      non-GET `RERUN` routes from the application's route table. An exact retry
      re-sends the same signed intent by passing the first attempt's nonce and
      expiry, both schemes signing deterministically. `change-workflow run
      test-before` on the file: fails at the base at collection, since it imports what
      the change adds (`RouteAdmission`, `request_replay.harness`); that shows the
      cases cannot run before the change, not that the reordered checks fail there.
- [x] 6.8 Move `core/registry-client` to version 3 signing and response verification,
      sending its expected-authority set as the audience, and reading `publication` and
      `updates` in `ListingSummary`. Move the VM storefront's
      `tests/unit/test_registry_client_contract.py` to the version 3 wire. Bump
      `core/registry-client` and `core/registry` once against `dev`. Verify by:
      - the client's unit suite, with its messages from 5a.7's fixture;
      - the contract test;
      - 6.2–6.7's application integration tests.

      *Done:* `core/registry-client` 0.13.0 → 0.14.0 and `core/registry` 0.6.1 →
      0.7.0, each one minor step from the merge base (`dev` has since moved the
      registry to 0.7.0 itself, and `core/buyer` 0.8.1, the bare-metal buyer 0.9.1
      and `e2e-tests` 0.3.2 for other content too, so the merge bumps each of the
      four again). `ListingSummary` reads
      `publication` and `updates` as fields. Retries pass `request_id` and `origin` in
      place of `timestamp`. Every bound on the client moves to 0.14.0, exact pins in
      `core/buyer` and the bare-metal buyer, lower bounds in `core/storefront`, the
      three storefronts and `e2e-tests`; each package was already bumped on the branch.
      The VM storefront's `test_registry_client_contract.py` signs its mock registry's
      answers with `build_signed_response` and verifies the request with
      `verify_market_request`; the bare-metal storefront's `test_registry_bearer.py`
      looks for `Signature`. Suites: `make test-registry-client` 49 passed (unit, its
      messages from 5a.7's fixture); the contract test and the multi-registry test, 35
      passed; `test_registry_bearer.py` 5 passed; 6.2–6.7's application integration
      tests in `make test-registry`.
- [x] 6.9 Add the retention and sweep-interval settings to the registry's settings and
      chart values schema. Verify by the registry's configuration tests and its chart
      render test.

      *Done:* `Settings.authenticated_requests` (`config.py`), read from a profile env
      file as `AUTHENTICATED_REQUESTS__RECORDED_OUTCOME_RETENTION_SECONDS` and
      `…__REPLAY_PRUNE_INTERVAL_SECONDS` (`env_nested_delimiter="__"`), positive
      integers defaulting to 86400, held to the kit's model by `registry_core`. The
      chart renders them from `config.authenticatedRequests` only where stated, and the
      umbrella schema's `registryInstance` refuses anything but a positive integer.
      Unit (`test_config_profiles.py`): defaults, a profile's values, `0`, `-1` and
      `a-day` refused naming the key, for each key. Chart render
      (`helm/charts/registry/tests/test_render.py`, run by `test-render.sh`): the lines
      render only where stated, a stated `0` renders for the registry to refuse; the
      schema refuses `0` and `a-day` for each key, naming it. The rendered lines are
      not parsed with the registry's loader here; the release topology test loads the
      registry's rendered profile without them. The registry chart is 0.2.0 and the
      umbrella 0.6.0.
- [x] 6.10 Verify the section: `make test-registry`, `make test-registry-client`, `make
      -C kit/authenticated-requests test`, the VM storefront's unit suite (via `make
      test-domains`) for its contract test, and `core/buyer`'s suite for the ETag's
      caller.
      End-to-end: `registry`, `multi_registry`, `roles_layer_registry` — evidence once
      section 16 lands. No end-to-end scenario runs the URL bootstrap; none is owed,
      since no deployed role calls it (D24).
      *Done:* `make test-registry` (unit and application integration, 362 passed);
      `make test-registry-client` (unit, 49 passed); `make -C kit/authenticated-requests
      test` (unit and library integration, 283 passed); the VM storefront's contract and
      multi-registry unit tests (35 passed) and the bare-metal storefront's
      `test_registry_bearer.py` (5 passed) run focused; `core/buyer`'s suite (190
      passed). `change-workflow run pre-commit`: passed, its `make validate-local` over
      the tree running `check-packaging` and `make test` (every suite, the domains'
      and the chart render tests included), then the repository's checks.
      End-to-end: confirmed as planned — `registry`, `multi_registry`,
      `roles_layer_registry`, evidence once section 16 lands; none runs the bootstrap.

Notes (section 6):

- **Stopped before 6.1; the change returns to design.** 6.2 replaces
  `publisher_auth.py`, and that file does more than reserve and sign: it keeps the
  publisher's version 2 request envelope as retained evidence. Nothing in the design
  or the delta specifications says what the registry keeps in its place once
  publishers sign version 3. The evidence:
  - `retained_request_evidence` (`core/registry/src/core_registry/api/publisher_auth.py`)
    stores `{"body_base64": …, "request": <the version 2 AuthenticatedRequest>}` in
    `listings.publisher_publication` on publish and in each `publisher_updates` entry
    on update (`listing_routes.py`), and the registry serves both in every listing
    read (`api/utils.py`, `order_to_dict`).
  - Registry-discovery's permanent requirement "Seller publication evidence is
    independently verifiable" requires "the authenticated v2 request envelope
    including its seller proof". The change's registry-discovery delta modifies only
    "Durable replay reservation", so the requirement still names version 2.
  - A consumer verifies that evidence offline, at its own signed time:
    `verified_pricing_publication`
    (`domains/vms/buyer/src/arkhai_vms_buyer/pricing_record.py`) parses
    `publisher_publication["request"]` as a version 2 `AuthenticatedRequest` and calls
    `verify_request`, which binds the VM buyer's accepted pricing to the seller's
    signed terms.
  - D2 says the non-HTTP signed artifacts, "pricing records" among them, keep
    `kit/identity`'s own framing, and D12 keeps version 2 readable for evidence
    already retained. Neither covers new evidence that is itself an authenticated HTTP
    request. A version 3 publication carries no version 2 envelope to keep. What it
    has instead is an RFC 9421 message: the covered `Market-*` fields,
    `Content-Digest`, `Signature-Input` and `Signature`, plus the body bytes.
- Section 9 has the same gap, found while checking this one; it was not started.
  `SignedEndDeliveryReceipt`
  (`kit/deal-lifecycle-contracts/src/market_deal_lifecycle_contracts/models.py`) is a
  wire model carrying a version 2 `AuthenticatedRequest` and `AuthenticatedResponse`.
  Deal-servicing builds it on `end_delivery` (`routes.py`), the deal-lifecycle client
  keeps it (`client.py`, `end_receipt`), and the buyer verifies it offline through
  `verify_end_acknowledgement` (`kit/deal-lifecycle/src/market_deal_lifecycle/acknowledgements.py`,
  called from `kit/deal-lifecycle-buyer/…/ending.py`). Deal-servicing's ingress also
  keeps the buyer's version 2 end envelope as `buyer-end-envelope:` evidence
  (`ingress.py`), and the deal-lifecycle buyer's store captures version 2 envelopes as
  `signed_request` and `signed_response` items (`store.py`). Sections 11 and 15 meet
  it as well: `verify_recovered_pricing` in the same `pricing_record.py` verifies VM
  negotiation evidence items as version 2 envelopes. Sections 7 and 8 use version 2
  envelopes only for live authentication, so this gap does not touch them.
- The decision the design owes, with the recommendation here. Give version 3 one
  evidence form, owned by `kit/identity` beside the profile: a captured request
  (method, the covered field lines, the body bytes) and a captured response (status,
  its field lines, the body bytes, and the request it binds). Add an offline verifier
  that checks the signature and the principal against a trust set at the message's
  own `created`, without freshness, as the version 2 readers do today with
  `max_skew=0`. The registry's publication and update evidence, the end-delivery
  receipt, deal-servicing's end envelope and the buyer's captured items would carry
  that form. Each consumer would verify version 3 evidence and keep the version 2
  reader for records already retained (D12). This needs delta specifications: at
  least registry-discovery's "Seller publication evidence is independently
  verifiable", and the deal-lifecycle requirement that defines the end-delivery
  receipt. It also needs tasks in sections 6, 9, 11 and 15, plus the `kit/identity`
  form, which section 2 did not build. The alternative is for sellers and buyers to
  sign a separate non-HTTP artifact in `kit/identity`'s own framing inside the body,
  as D2 has for pricing records. That changes every publisher's and buyer's payload,
  and the transport signature would still be what the authority checks.
- Nothing of section 6 was implemented, and no task is checked. This commit holds
  only these notes.
- **Stopped again before 6.1 (2026-11-27); the change returns to design.** The
  registry's descriptor read cannot be served under version 3 as designed. The
  evidence:
  - `GET /.well-known/arkhai/registry-descriptor.json` is a trust bootstrap.
    `RegistryClient.bootstrap_registry_descriptor` and `_descriptor_bootstrap_request`
    (`core/registry-client/src/registry_client/client.py`) sign the request knowing no
    registry principal, then verify the signed response against the principal set
    the descriptor itself names. Registry-discovery's permanent "Registry
    self-description is authority-authenticated" requires this ("A bootstrap client
    MUST verify the signed response against the principal set carried in the
    validated descriptor"; scenario "Descriptor is used as a trust bootstrap"). It
    still names version 2, and the change's deltas do not modify it.
  - Under version 3 every request carries `Market-Audience`, "the principals the
    caller would accept the answer from", and "an authority MUST accept a request
    only when its own signing principal is listed" (the marketplace-identity delta;
    D10). `AdmissionCore.admit` answers any other request a signed 421
    `audience_mismatch`. A bootstrap client has no principal to list, so every
    bootstrap is refused, unless the route is served outside the requirement. Neither
    the design nor the deltas mention the descriptor.
  - Today only the registry's own tests call the bootstrap
    (`core/registry/tests/integration/test_registry_descriptor.py`), but it is public
    client API.
- The decision the design owes, with the recommendation here:
  - (a), recommended: the descriptor read is exempt from the audience check, as
    the time-setting operation is exempt from freshness. This is a route declaration
    the core honours. The read is `RERUN` and writes nothing, every other check is
    kept, and the bootstrap client verifies the signed answer against the
    descriptor's principals. It needs a marketplace-identity delta for the exemption,
    and registry-discovery's descriptor requirement restated for version 3.
  - (b) Retire the bootstrap. The descriptor becomes an ordinary audience-bound read
    by a client configured with the registry's principal, and the bootstrap
    scenario and client method go. This is cheaper, but removes a public client
    capability and the requirement's trust bootstrap.
  - (c) The bootstrap request carries an empty audience, learns the principal from
    the signed 421, and re-sends. This makes a refusal part of the protocol.
  - (d) The descriptor route is unauthenticated and its body self-signed under
    `kit/identity`'s own framing. This changes the descriptor's wire.
- Also for the design to confirm while it is open: a read's query values. The
  marketplace-identity delta says "Behavior-affecting query values MUST be
  represented in the signed semantic body", and `Content-Digest` covers the bytes
  sent. So a registry read would send the canonical query document that version 2
  hashed without sending (`_query_body`: the sorted query items, and a normalized
  `If-Match`) as a GET body, and the registry would refuse a read whose body differs
  from its URL's document. A GET with a body is unusual; whether the deployed
  ingress passes it is untested.
- Found while checking, for planning (not design questions):
  - Section 9 cannot pass a functional commit's checks alone. `create_lifecycle_router`
    is composed by the bare-metal storefront (`server.py`) and by the VM storefront's
    integration tests (`tests/recurring_world.py`, `test_spot_notice.py`,
    `test_vm_delivery_path.py`, `test_payment_settlement.py`). 9.2 makes it take the
    admission core, which the storefronts compose only in 10–12, and
    `pre-commit-functional` runs every suite. Either section 9 composes a core where
    those callers build the router, or it moves with 11–12.
  - Section 6 also breaks the VM storefront's
    `tests/unit/test_registry_client_contract.py`, which doubles the registry's
    version 2 wire against the installed client; 6.5 does not name it.
- Choices made reading the code, for the replanned section (nothing implemented):
  - Trust: the registry admits any verified principal; version 2 trusted the
    claimed principal, and the routes check ownership. The core's `trust` is typed
    `TrustedIdentitySet`, so the kit's parameter becomes a protocol of `allows`.
  - Store: the registry's SQLite engine uses `StaticPool`, one shared connection.
    The replay store needs its own engine on the same file, or its transactions
    interleave with the request session's.
  - Rotation and retirement pass D6 as keyed by nonce: a re-run after a later write
    changes nothing. But each reaches an applied rotation only after its proof-expiry
    or primary check, so a late retry is answered 401 or 403 rather than with the
    rotation. The section would answer an existing rotation for the same intent
    first.
  - The singletons with no identifier (descriptor, filter spec, health, stats) have
    no target.
- Nothing of section 6 was implemented by this session, and no task is checked.
  Sections 7–9 were not started: a section stopped for a design question ends the
  session's sections.
- **Implemented (2026-11-27), round 4's first session.** Handoff for the sections
  after it:
  - The registry is composed as `api` (the FastAPI application) wrapped by the core
    as `app`; `uvicorn core_registry.main:app` serves the wrapped one. A test reaching
    FastAPI's own attributes (`dependency_overrides`, `state`, `routes`) uses `api`,
    and one sending requests uses `app`. The registry's signer and replay store are
    bound at startup (`admission.bind`), since the core is built as the routes import
    and the database is opened only after its compatibility check.
  - The registry's integration suite runs each test over a database the migration
    chain built (`registry_database`, a file named `served-registry.db` so it never
    collides with a test's own `registry.db`), each request on its own session as in
    production, and binds the replay store to that file. Its autouse fixture signs a
    test's raw request under version 3 as a seller, over the exact bytes sent, so the
    raw-call tests kept their shape; a request already carrying a request identity,
    or marked `X-Test-Unsigned`, passes as it is. New tests use the typed client.
  - Outside the plan, fixed here: `kit/authenticated-requests`' `dependency.py`
    postponed its annotations, so FastAPI 0.123, which the registry's lock resolves,
    read `RouteAdmission.__call__`'s `request: Request` as a query parameter and
    answered every route 422; the kit's own lock resolves 0.165.0 (beside a 0.162.5
    entry), which resolves them. The
    module now evaluates its annotations as it is defined, with the reason in its
    docstring. Every authority on an older FastAPI meets the same, so sections 7–13
    should not reintroduce the future import there.
  - FastAPI closes a request's yield dependencies before the wrapped application
    returns, so a `RECORDED` route that flushed and then refused has rolled back
    before the core records its outcome: checked with a 403 after a new publisher's
    flush, recorded at once (a probe, not kept as a test).
  - The registry chart is 0.2.0 and the umbrella 0.6.0, for the retention keys.
  - Still version 2, for later sections: `e2e-tests/tests/e2e/roles/scenarios/vms/
    conftest.py`'s `signed_listing_read_headers` signs a raw registry read under
    version 2 (section 15's harness and the end of version 2 signing); the VM buyer's
    `pricing_record.py` reads `publisher_publication` (section 15). No in-process
    suite runs either against the registry.
  - The fresh-context check found, and this section fixed: the registry's bound on
    `kit/schema-migrations` (now `>=0.2.0`, for `CompactionFailed` and the report's
    `compacted`); the registry's README still describing version 2; rejection-path
    tests asserting body fields (now the status and the signature); the key-less
    descriptor read sent raw (now the typed client); the rotation retry needing the
    client's private `_rotation_body` (the `body=` parameter is gone: the same nonce
    and expiry re-sign the same intent); the parity test among the integration tests
    (now `tests/unit/test_client_parity.py`); the 0.4.0 test database not built from
    the floor fixture; no test of `--check` on a 0.4.0 database; the chart dropping a
    stated `0`; the sweep key's refusals untested; a history-worded comment and an
    unwrapped docstring; and notes claiming more than their tests showed.
  - Declined from it: the raw ETag-header read in `test_filter_spec.py`, since the
    typed client exposes no response header and the existing test of the shipped
    spec reads it the same way; the module-level replacement in the recorded-500
    test, since the routes inject no collaborator to double and the test it
    replaces did the same; a test of a failing `VACUUM`, which needs a held lock
    waiting out SQLite's busy timeout (the kit's engine proves that order for the
    other chains); parsing the chart's two new lines with the registry's loader in
    the release topology test, left to whoever next touches that test.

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

      *Declared* (every route matches D6's table as D39, D42 and D43 complete it; no
      route outside it was found). `ProvisioningRouteContract` gains a required
      keyword-only `exact_retry` (refused at construction when not an `ExactRetry`);
      a plain-data declaration names `exact_retry` as `"rerun"` or `"recorded"`,
      refused by route name when absent or unknown; `optional_body_resource` is
      gone on every contract type, since `credits_issue`'s `fulfillment_id` and
      `capacity_release`'s `capacity_reservation_id` are required. An operation has
      a target exactly when its contract binds `path_resource` or `body_resource`
      (`has_target`); one with none resolves to resource `None`. `SiteRouteContract`
      replaces `exact_retry_safe` with the required `exact_retry`, and
      `site_route_contracts` carries it into the provisioning table.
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
      - Unauthenticated, exactly D3's: `/health` and the OpenAPI pages on both
        services (`Unauthenticated.of` adds the pages); on the API-credits service
        also `/api/v1/system/health` and `/api/v1/system/version`.
      - Reads the table names for `RECORDED` routes confirmed in the code: each
        setter's get or list read; the lease read for `retry-release`; the rule list
        for the mock writes. None further lacks one beyond those D6 marks.
      - SQLite check: every `RECORDED` route writes in one transaction and holds
        none near the 30 s lease, but the three cycle routes and `retry-release`
        (several transactions, their provider and storefront calls outside them, as
        D6 says) and
        `capacity_definitions_import` (one transaction under the ledger lock over
        the whole document, D6's row); the process-memory toggles and mock rules
        write no database.

      Unit: `provisioning/compute/service/tests/unit/test_route_declarations.py` holds
      the assembled table (family, hosted site, pools, host import, VM, bare-metal and
      both mock mounts) to D6's table — every operation's declaration and target, and
      the set of operations equal to it; `kit/site/tests/unit/test_route_contract_declarations.py`
      the site's contracts; `domains/apicredits/service/tests/unit/test_route_declarations.py`
      the credits contracts, and its `test_route_contract_coverage.py` the
      unauthenticated marks exactly, over the core's own inventory. Construction and
      declaration refusals: `provisioning/compute/contracts/tests/unit/test_route_table.py`
      (the contracts suite, 187 passed). The read and SQLite checks above rest on
      reading the code, not on tests.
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

      *Done:* `ReserveRequest.placement_key` is a required top-level field (422 when
      absent, empty or null); the ledger recognises a reserve by its key alone, its
      escrow recognition and unkeyed adoption gone, and still refuses a reserve whose
      escrow another held reservation holds (409). `ReleaseRequest` requires
      `capacity_reservation_id` and carries no `deal_ref`; under the core a release
      naming none is refused 400 as an unbound resource before its model runs. The
      keys move as planned: `{nid}:hold`, `{nid}:settlement`, `{fulfillment_id}:issuance`;
      the VM administrator reserve takes `admin:<request_id>` from its middleware's
      `request.state.marketplace_authenticated`, bare metal's from the
      `X-Market-Request-ID` header after its authentication (both until sections 11
      and 12). Outside the plan: the VM failure path (`failure_actions.py`,
      `_release_capacity`) also sent the escrow release form with no reservation ID;
      it now skips the release, as the API-credits fulfillment service does.
      Library integration (`kit/site/tests/integration/test_ledger.py`): a reserve
      retried while held and after its hold expired returns that hold, a committed
      reservation answers its key, distinct keys reserve distinct capacity, a key in
      `deal_ref` is bookkeeping, an escrow released admits another placement, a replay
      changing its request refused. Through the core (`test_capacity_routes.py`,
      rejection paths): a reserve with no key refused 422 admitting nothing, a release
      naming only an escrow refused 400 releasing nothing. The callers' unit suites:
      kit/site-client, kit/capacity-publication, core/storefront, compute delivery, the
      VM (`test_admin_api`), bare-metal (`test_deal_controls`) and API-credits
      storefronts; the VM failure path in `tests/integration/test_failure_release.py`;
      each in `make test`.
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

      *Done:* `RelayCreate.id` is required (the wire field keeps its name `id`,
      matching `RelayResponse.id`); `create_relay` refuses a recorded ID with
      `RelayExistsError` (409) before comparing the endpoint. Activation takes
      `RelayGrantKeyActivate(kid)`, the `kid` the stage route answers, and activates
      only the key staged now; any other key, the already active one included, is
      refused 409 naming its state and the staged key (the delta's "MUST be refused";
      D6's "answers the key's current state" is that refusal's detail). Host
      `capacity` and `diagnostics` submit under `request_operation_id`, moved to the
      VM adapter's `route_binding.py`, which reads the admitted request
      (`request.state.authenticated_request`). `schedule_resource` answers an existing
      assignment before the pool's delivery check, the no-host refusal reading the
      assignment's provider. `rotate` answers a repeat of an applied intent from its
      audit before the active-principal and intent-expiry checks; the audit lacked the
      answer, so it gains `generation` and `current_valid_until` (7.10's migration
      backfills them), and a nonce reused for another intent is refused. Library
      integration: `provisioning/compute/tests/integration/test_relay_administration.py`
      (a create under a recorded ID after a move refused; an activation after a later
      staging leaves it staged; a retired or foreign key activates nothing);
      `kit/fulfillment/tests/integration/test_scheduler.py` (an assignment answered
      after its pool is disabled or withdrawn from the mode); provisioning's
      `tests/integration/test_principal_authority.py` over the migrated database (a
      repeat after the intent expired and the overlap ended answered as applied, the
      audit holding the answer, a reused nonce refused changing nothing). Unit: the
      relay route service's conflicts, the relay models, host operations submitting
      under the request's operation, `test_request_operation_id.py`.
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
      over the container's signer, the principal authority's trust and a SQLAlchemy
      replay store on the service's engine (`authenticated_request_replay_store`),
      each read per request; `main.py` serves `app = install(api, provisioning_core,
      routes=AdmissionRouteTable(...), unauthenticated=Unauthenticated.of("/health"))`
      once the time and mock routers are mounted, and the lifespan runs the sweep.
      `middleware/auth.py` is removed; the rate limiter and the lease and rotation
      routes read the admitted principal. The kit walks routes through
      `fastapi.routing.iter_route_contexts` where FastAPI has it (`served_routes`, used
      by the wrapper and the inventory). Unit, the kit
      (`kit/authenticated-requests/tests/unit/test_inventory.py`; 286 passed): the
      inventory names an undeclared route of an included router by its whole path, a
      middleware-form table binds an included router's routes, and the wrapper
      answers another method on an included route a signed 405 naming its methods;
      `change-workflow run test-before` on the file: those three fail at the base
      (`RouteInventoryError: … *`), the rest pass. Unit, the service
      (`test_route_binding.py`): the core installs over every route the service can
      mount, and refuses an undeclared route inside an included router. Application
      integration through the typed clients: `test_exact_retries.py` (13), every case
      listed, the recorded and re-run 500s by overriding the hosts route service
      through `api.dependency_overrides`, a 410 on `relay_update` past the default
      retention; `test_double_dispatch.py`, one case per non-GET `RERUN` operation of
      the assembled table (30, the mock mounts' dry runs included) and per
      job-submitting GET (`host_capacity`, `host_diagnostics`, `vm_list`,
      `vm_monitor`), the moved-precondition variants for the rotation and the
      scheduling, and the completeness test reading the table; `test_admission.py`
      (24), the refusals through the core, status and signature only. The VM operator
      client's job methods and the mock rules client's `evaluate_job` gained
      `request_id` for these retries. `make test-provisioning`: 692 unit, 668
      integration passed.
- [x] 7.5 Replace `SiteAuthMiddleware` and `InMemoryReplayStore` with the core's
      middleware form. The store is bound to each hosting service's database, and no
      in-memory store remains outside tests (D7). Verify by `kit/site`'s integration
      suite, and application integration tests that a replay inside the skew across a
      restart is refused (marketplace-identity "An authority restarts"), and that the
      API-credits service, starting with its version probe marked, answers
      `/api/v1/system/version` and `/api/v1/system/health` unsigned to a caller holding
      no credential (D41).

      *Done:* `kit/site`'s `SiteAuthMiddleware`, `InMemoryReplayStore`, version 2
      headers and canonical query form are gone; `SiteRouteTable` is the core's table
      over site contracts and `SiteIdentity.trust` its trust (`TrustsNoOne` for an
      unconfigured role, logged). The API-credits service serves `app = install(api,
      credits_core, routes=SiteRouteTable(...), unauthenticated=Unauthenticated.of(
      "/health", "/api/v1/system/health", "/api/v1/system/version"))` with its store on
      the credits database; without an identity it keeps the `X-Admin-Key` gate on
      `api`. kit/site integration, the router under the core over migrated SQLite files
      through the typed clients (`test_site_admission.py`,
      `test_site_reads_and_retries.py`, `test_site_time_setting.py`,
      `test_site_replay_across_restart.py`): the refusals signed, unmatched requests
      answered signed over a stated identity, an altered query refused, a recorded
      retry answered without dispatch, the time-set's exemption only under injected
      time, a signed 500, the replay row on disk and a reused request ID refused across
      a restart; `make -C kit/site test` 401 passed. API-credits application
      integration (`test_service_start.py`): an adjust's exact retry answered recorded
      and a changed reuse refused across a restart; the three probes answered unsigned
      to a caller holding no credential; the service refusing to start on a zero
      setting.
- [x] 7.6 Require `idempotency_key` on consume and consume-batch in the version 3 wire
      models; the Python middleware client mints one where its caller gives none
      (api-credits "Consumption omits its idempotency key"). `keys_service.py:consume`
      answers a recorded idempotency key as a duplicate before the key's status (D36).
      Verify by application integration tests:
      - a consume without the key refused before charging;
      - an exact consume retry re-run, charged once;
      - a consume retried after its key was revoked answered as a duplicate, charging
        nothing (api-credits "A consume is retried after its key was revoked").

      *Done:* `ConsumeRequest` and `ConsumeBatchItem` require `idempotency_key`;
      `consume` answers a recorded key as a duplicate before the key's status. The
      Python middleware client mints a key where its caller gives none; outside the
      plan, so do the TypeScript and Rust clients (`client.ts`, `client.rs`; 0.1.2 and
      0.1.1), whose direct consume the shared models would otherwise refuse 422 (their
      gates already pass keys). Application integration through the typed client
      (`test_consume_retries.py`): a consume without the key refused 422 before
      charging (a rejection path); an exact retry re-run, charged once; a retry after
      revocation answered as a duplicate, charging nothing. Library integration:
      `test_keys_service.py::test_a_recorded_consumption_is_a_duplicate_before_the_keys_status`.
      Unit: key minting in the Python client. The TypeScript and Rust suites and the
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

      *Done:* application integration through `CreditsServiceClient`
      (`test_adjust_retries.py`): the lost outcome answered
      `exact_retry_outcome_unknown`, then a read showing the balance adjusted once; a
      handler held past its lease, renewed on a stepped sleep, its retry in progress
      then answered recorded; adjust raising after its commit, a recorded signed 500
      whose retry adjusts nothing more; an exact retry older than a 600 s retention
      answered a signed 410 `exact_retry_expired`, nothing adjusted; a lost issuance
      answer whose retry rotates the unused key's secret, no secret in the replay
      table. `test_double_dispatch.py`: 13 cases over the 12 non-GET `RERUN`
      operations of both route tables and the consume-after-revocation variant, and
      the completeness test. The credits clients gained `request_id` (a bounded map
      repeating the origin) for these retries. `make -C domains/apicredits/service
      test`: 139 passed.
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

      *Done:* the family client signs through `SigningBase.build` (JSON or multipart
      bytes as sent, `encode_query`, the expected authorities as audience, an exact
      retry repeating its origin from a bounded map of recent request IDs) and
      verifies with `verify_market_response`; `kit/site-client`, the settlement
      credits client and the Python middleware client likewise. The canonical query
      forms, the version 2 header constants and `optional_body_resource` are gone. The
      outbox records each notification's `request_origin` at its first queueing
      (`reserve`, `request_origin`); nothing sends it until section 10 moves
      `core/storefront-client`. Unit: the family client (100 passed: a no-target
      request states no resource, the query sent as signed, a query altered after
      signing refused by the doubled authority, multipart bytes digested, an exact
      retry repeating its origin), kit/site-client (68), the credits clients
      (`test_credits_client_signed.py`, the middleware's `test_client.py`, each with
      the request-ID seam). Integration: the outbox origin (`test_injected_time.py`);
      application integration in the provisioning service (`test_altered_queries.py`,
      typed clients over a transport rewriting one query value): a job-list read whose
      `limit` and a projection read whose `after` changed each refused 401, the same
      reads left as signed answered; kit/site's reservation-list read likewise
      (`test_site_reads_and_retries.py`).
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

      *Done:* moved, each against the installed clients: the VM storefront's
      `fake_site.py` (a changed repeat under a key refused 409), `test_site_trust.py`,
      `test_capacity_reservation_boundary.py` (the real router under the core) and
      `test_lifecycle_ends.py`'s lease-read double; bare metal's `signed_sites.py` with
      `test_site_clients.py`, `test_site_trust.py`, `test_app_composition.py`,
      `test_store_open.py`, and `test_site_reservation.py` (the real router under the
      core); the API-credits service's `test_signed_authority.py`; and, found by the
      checks, the API-credits storefront's `test_startup_seed_quota.py` and
      `test_lifecycle_status.py` and the sample app's `test_time_control.py`. The e2e
      harness's `provisioning_test_client.py` signs version 3; it has no relay create
      or activation. Reserve doubles carrying the key in `deal_ref` moved with 7.2.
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
      the API-credits chain appends the replay table. Since the merge of `dev` on
      2026-11-30, whose event store replaced the callback outbox, the chain appends these
      after the event store's migrations, without `20261129_002_capacity_release_request_origin`. Library integration
      (`test_migration_chain.py`): the floor adopted equal to a fresh chain; a 0.4.0
      database with 2,000 replay rows compacted from 8.7 MB to 340 KB, the table gone;
      a rerun changing nothing; `--check` previewing the drop and changing nothing; the
      outbox origin and the rotation answers backfilled. API-credits
      (`test_migrations.py::TestTheReplayTable`): from the previous head, the table
      added and rows kept.
- [x] 7.11 Add the retention and sweep-interval settings to provisioning's and the
      API-credits service's settings and chart values schemas. Verify by their
      configuration tests and chart render tests.

      *Done:* both services read `authenticated_requests.recorded_outcome_retention_seconds`
      and `…replay_prune_interval_seconds` (`settings.authenticated_requests`), positive
      integers defaulting to 86400, documented in each `settings.toml`; provisioning
      refuses a bad or unknown key at startup naming it (`InvalidSettingError`). Unit:
      provisioning's `test_config.py` and the credits
      `test_authenticated_requests_settings.py` (defaults, values, `0`, `-1`, `a-day`
      refused naming the key); integration: provisioning's startup refusal. The
      provisioning chart passes its `config` through as the service's profile, so the
      keys are `config.authenticated_requests.*` in snake case, rendered only where
      stated (`service-configuration.md` admits no other environment in the pod); the
      chart's and the umbrella's schemas refuse anything but a positive integer; render
      tests in `helm/charts/provisioning/tests/test_render.py`; the provisioning chart
      is 0.2.0 and the umbrella's pin with it (the umbrella is already 0.6.0 on the
      branch). The API-credits service has no chart (`domains/apicredits/compose.yml`
      deploys it), so 7.11's chart half has nothing to apply to there.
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

      *Done:* `change-workflow run pre-commit`: passed — the relock, then
      `make validate-local` (`check-packaging`, then `make test`, every suite, the
      provisioning, kit, domain, e2e-unit and chart render suites and the credits
      middleware's TypeScript and Rust suites and conformance session among them), then
      the repository's checks. Focused runs are in each task's note.
      End-to-end: confirmed as planned — `provisioning`, `provisioning_readonly`,
      `provisioning_security`, `e2e_compute_dynamic_listings`, `e2e_credits_deal`,
      `e2e_credits_payment_deal`, evidence once section 16 lands. No evidence is owed
      by validation: nothing here needs a push to produce.

Notes (section 7):

- **Stopped before 7.1 (2026-11-27); the change returns to planning.** Section 7
  cannot be committed apart from section 8: one typed client, `kit/site-client`,
  signs the requests of both sections' authorities, and the admission core accepts
  version 3 alone. The evidence:
  - The provisioning service hosts the site's capacity and capacity-definition
    routes (`compute_provisioning_service/route_table.py`, `site_route_contracts`
    over `market_site.auth`'s `CAPACITY_ROUTE_CONTRACTS` and
    `CAPACITY_DEFINITION_ROUTE_CONTRACTS`). 7.2 puts every route of the service
    behind the core, the hosted site's included, so they answer only version 3.
  - Provisioning's own suite reaches those routes through `kit/site-client`'s typed
    clients: the integration conftest's `provisioning_clients` builds
    `SiteCapacityClient` and `SiteCapacityAdminClient`, and 11 integration modules
    call them (68 calls; `test_capacity_api.py`, `test_capacity_definitions_api.py`,
    `test_deliverable_hosts_api.py`, `test_relay_drain_api.py`,
    `test_leases_api.py`, `test_fulfillment_api.py`, among others).
    `kit/site-client` signs version 2 until 8.5, so 7.6's `make
    test-compute-provisioning` cannot pass after 7.2 with the typed clients.
  - Moving `kit/site-client` in section 7 breaks the other authority it calls: the
    API-credits service behind `kit/site`'s `SiteAuthMiddleware`, version 2 until
    8.2 (`kit/site`'s integration suite, the API-credits service's suite). A typed
    client never sends version 2 (D9), so no order of 7 and 8 lets either commit
    pass `pre-commit-functional`, which runs every suite.
  - Reaching the hosted site in section 7 through a test-side version 3 signer in
    place of the typed client would be a workaround the plan does not give, and
    7.2 asks for the typed client.
- Also for planning, found while checking (none started):
  - Neither section names the suites outside its packages that double the
    provisioning or site wire against the installed clients, the omission 6.5 had
    for the VM storefront's registry contract test. 7.4 removes
    `canonical_provisioning_request_body`, which
    `domains/vms/storefront/tests/integration/test_site_trust.py`,
    `domains/bare_metal/storefront/tests/signed_sites.py` (used by its
    `test_site_clients.py`, `test_site_trust.py` and `test_app_composition.py`),
    `domains/apicredits/service/tests/integration/test_signed_authority.py` and
    `e2e-tests/src/e2e_harness/provisioning_test_client.py` import; each signs or
    verifies the version 2 wire too, as do `domains/vms/storefront/tests/fake_site.py`
    and `domains/bare_metal/storefront/tests/integration/test_site_reservation.py`
    for the site. Section 15 owns the e2e harness, but `make test-e2e-unit` is in
    `make test`.
  - 7.1 classifies the hosted site's routes, but their declarations live in
    `kit/site`'s `SiteRouteContract`, whose `exact_retry_safe` 8.1 replaces; the
    plan should say which section adds the field the provisioning service reads.
- Recommendation: one section moving together the
  provisioning service and its hosted site, `kit/site`'s middleware and the
  API-credits service, and their clients (`compute_provisioning_client`,
  `kit/site-client`, the settlement credits client, the Python middleware client),
  naming the suites above. That unit is large beside sections 6–7 as planned
  (the provisioning service alone has 47 integration modules); the cadence's
  session for it is planning's to size, since the workflow commits a section
  whole and the owner's direction for this round was one fresh session per
  section.
- Nothing of section 7 was implemented, and no task is checked. This commit holds
  only these notes. Sections 8 and 9 were not given to this session.
- **Stopped at 7.1 (2026-11-27), as replanned; the change returns to design.** 7.1
  classifies every route against D6's criterion and stops the section on a difference
  from D6's table, as 6.1 does. D6's criterion: a route is `RERUN` only where its domain
  recognises the retry as applied, so that a re-run after any later write changes
  nothing and its answer still tells a caller who lost its acknowledgement what
  happened; everything else is `RECORDED`. D6's table names, for provisioning, `POST
  relays`, relay token rotation and grant-key staging, host and pool upserts and
  deletes, the VM job routes but `reset-password`, and the check-leases and convergence
  cycle routes, and says every other route is `RERUN`. Read against the code, the
  criterion makes the routes below `RECORDED` or leaves them undecided, and the table
  names none of them:
  - Absolute setters and toggles on the provisioning service, none a host or pool
    upsert or delete:
    - `PATCH relays/{relay_id}` (`provisioning_relay_update`) replaces each field it
      names (`compute_provisioning/relays/service.py`, `update_relay`), so a delayed
      retry restores an older address, port or window.
    - Relay `enable` and `disable` (`set_enabled`, which calls `update_relay` with
      `enabled`): a delayed disable after a later enable disables the relay again.
    - Relay `grant-keys/activate` (`activate_grant_key`) activates whatever key is
      staged when it runs. A delayed retry after a later staging activates a key whose
      public half the operator may not have added to the relay's plugin yet, the harm
      design review 27 F4 cited for staging.
    - Host `enable` and `disable` (`provisioning_host_enable`, `_disable`).
    - `hosts/{host}/host-keys/capture` with `replace` (`HostAuthority.capture_host_key`)
      re-pins an older key over a newer one; without `replace` the first pin wins.
    - The convergence and lease-watchdog `pause` and `resume` routes
      (`controllers/system_controller.py`): a delayed pause after a later resume pauses
      the worker again. D6's table makes the storefronts' pause and resume `RECORDED`
      and does not name these.
  - The hosted site's routes:
    - `PUT capacity/resources/{resource_id}` (`capacity_resource_put`) replaces the whole
      declaration (`market_site/router.py`, `register_resource`).
    - `POST capacity/definitions/import` (`provisioning_capacity_definitions_import`)
      upserts declarations.
    - `POST capacity/reservations` (`capacity_reserve`) is keyed only when the caller
      sends `deal_ref.placement_key` (`CapacityLedgerService.reserve`). Keyed by
      `escrow_uid` alone, a delayed retry after a release reserves fresh capacity; with
      neither, a retry reserves twice. Outside `kit/site`, only the VM storefront
      (`negotiation_runtime.py`) and `domains/compute/delivery` (`path.py`) name a
      placement key.
    - `POST capacity/releases` (`capacity_release`) by `deal_ref.escrow_uid` releases
      the escrow's held reservation, so a delayed retry after a later reservation for
      that escrow releases the later one. By `capacity_reservation_id` it is keyed.
  - Provisioning's principal rotation (`POST identity/rotations/{role}`,
    `provisioning_identity_rotate`): an applied rotation's exact retry is refused 400,
    "rotation nonce was already used", or "rotation current principal is not active"
    once the overlap ends (`services/principal_authority.py`, `rotate`). As `RERUN`, its
    answer does not tell a caller who lost its acknowledgement what happened. This is
    the registry's case, which D27 settled by answering an applied rotation first; D27
    names only the registry.
  - The mock-profile rule routes (`provisioning_test_rule_add`, `_rule_delete`,
    `_rule_resume`, and bare metal's under its mount): a rule add is keyed by nothing,
    so a retry adds a second rule. They are mounted only under the mock profile.
- Consistent with the table, as read here (no code written): the lease, fulfillment and
  job routes, keyed by the lease, reservation, fulfillment or job they name;
  `truncate-lease`, which only moves a lease's end earlier (`truncate_lease`);
  `activate-lease` and `commit`, keyed by the reservation; every read, `probe`, pool
  `validate` and mock `evaluate`. The API-credits service matches the table:
  `credits_key_adjust` `RECORDED`; consume and consume-batch keyed by their idempotency
  key, issuance re-run as D6 says, revoke monotonic, verify and the reads `RERUN`.
- The decision the design owes, with the recommendations here:
  - The absolute setters and toggles above, and the mock rule routes: `RECORDED`,
    applying the criterion as D6's rule and its table as "the set known at design", its
    own words. Recommended: their answers are small and carry no secret or contact
    (`RelayView` is redacted, as for `POST relays`).
  - `capacity_reserve`: (a) `RERUN`, with `deal_ref.placement_key` required in the
    version 3 wire model, as D6 made consume's `idempotency_key` required; this changes
    the bare-metal and API-credits storefronts' reservations. (b) `RECORDED`, keeping
    every reservation's answer for the retention. Recommended (a) if every caller can
    name a placement, since reserve is on every deal's path.
  - `capacity_release`: (a) `RECORDED`; (b) `RERUN` with release by escrow removed from
    the version 3 wire, every caller naming the reservation. Recommended (a), the
    smaller change.
  - Principal rotation: (a) answer an applied rotation first, as D27 does for the
    registry, keeping it `RERUN`; (b) `RECORDED`. Recommended (a), for the reason D27
    gives.
  - Each `RECORDED` route added also gets the plan's SQLite check (one write
    transaction, none held near the lease); none was run here.
- Nothing of section 7 was implemented by this session, and no task is checked. This
  commit holds only these notes.
- **Stopped at 7.1 a third time (2026-11-29), as replanned against D30–D40; a question
  for the owner.** 7.1 lists every route the provisioning service serves (its assembled
  route table and its application's routes under the mock profile and injected time),
  every hosted-site route, and every API-credits route, and compares each with D6's
  table. Two routes are not in it:
  - `POST /api/v1/fulfillment/validate`, `provisioning_fulfillment_validate`
    (`compute_provisioning_contracts/routes.py`; served by `FulfillmentController.validate`,
    called by `compute_provisioning_client`). It is a dry run:
    `FulfillmentOrchestrator.validate_fulfillment` (`kit/fulfillment/…/fulfillment.py`)
    reads in a read transaction with `acquire=False` and writes nothing. By D6's
    criterion it is `RERUN`, beside `provisioning_pools_validate`; its operation has a
    target, the reservation in its body.
  - The API-credits service's `GET /api/v1/system/version`, served unsigned today beside
    `/api/v1/system/health` (`apicredits_service/main.py`, `_UNSIGNED_PATHS`, "so an
    orchestrator can probe this service without holding a marketplace credential"). D3's
    inventory admits an unauthenticated mark for health, the OpenAPI document and an
    unsigned time route only, and D6's table names no version route, so the core would
    refuse to start over it. Either it keeps its unauthenticated mark, as a probe beside
    health (recommended: no caller signs it, and nothing it answers is secret), or it
    becomes a signed `RERUN` read (`credits_system_version`) with a contract.
  - Read as covered, not stopped on: the `/test/bare-metal` copies of the mock
    `evaluate-job` and rule-list reads, whose originals the table makes `RERUN`; its
    `RECORDED` row names the copies of the rule writes only.
- Found while checking, outside the plan, for this section to fix: FastAPI 0.139, which
  the provisioning service's lock resolves, includes a router lazily as one
  `_IncludedRouter` route with no path, so `kit/authenticated-requests`' inventory and
  wrapper, which read `app.routes` one level deep, would see none of the service's
  routes (`/health` included) and refuse every one. `fastapi.routing.iter_route_contexts`
  flattens them, each with its path, methods, `matches` and `dependant`; the registry
  (0.123) and the site kit's and API-credits' locks (0.136) do not include lazily.
- The owner's answer (2026-11-29): the change returns to design to settle these two
  routes. Nothing of section 7 was implemented by this session, and no task is checked.
  This commit holds only these notes.

- **Implemented (2026-11-29), round 4's first session.** Handoff for the sections
  after it:
  - The provisioning service and the API-credits service are composed as the
    registry is: the FastAPI application is `api`, the core wraps it as `app`
    (`uvicorn …main:app` serves the wrapped one). A test reaching FastAPI's own
    attributes uses `api`, one sending requests uses `app`. Both read their
    signer, trust and replay store per request (`admission.py`), so a test's
    container override reaches the core.
  - FastAPI 0.139 (provisioning's lock) includes routers lazily; the kit's
    `served_routes` walks `iter_route_contexts` where FastAPI has it, so every
    authority on a newer FastAPI sees its included routes. A route matching
    under the framework but bound by no contract (a rotation role outside
    `admin|seller`) is answered the core's signed 404.
  - The admitted request is at `request.state.authenticated_request`
    (`market_authenticated_requests.application.ADMITTED_KEY`); the VM adapter's
    `request_operation_id` and provisioning's `admitted_principal` read it.
    Sections 11 and 12 replace the VM and bare-metal administrator reserve's
    request ID (today their own middleware's and the `X-Market-Request-ID`
    header) with it.
  - The outbox's `request_origin` is recorded and unread: section 10, moving
    `core/storefront-client`, passes it with the request ID on every send of a
    capacity-released notification, and 11.3 proves the resend end to end.
  - The typed clients repeat an exact retry's origin from a bounded map of the
    last 1024 request IDs (family, site, credits and middleware clients); the VM
    operator client's job methods and the mock rules client's `evaluate_job` take
    `request_id`.
  - The integration conftest's autouse signer patches `ASGITransport` to sign raw
    requests under version 3, as the registry's does; it was the suite's existing
    seam for raw calls and is kept for rejection paths and setup.
  - Outside the plan, fixed here: the VM failure path's escrow release (7.2); the
    TypeScript and Rust credits clients minting the now-required idempotency key
    (7.6); the rotation audit keeping its answer (7.3, 7.10); `production-code.md`'s
    statement that unmatched requests are answered unsigned.
  - Recorded for another change: the Rust gate's `idem-<counter>` keys restart at
    0 each process, so a consume after a restart can be answered as a duplicate
    and charge nothing; `sign-multi-language-credits-middleware`'s row now owns it.
  - Known and left: the rate limiter runs inside the core, so a 429 on a
    `RECORDED` route would be recorded as its outcome (the limiter is off by
    default); the permanent `site-capacity` and `compute-delivery` documents still
    describe the placement key inside `deal_ref` (closeout's promotion).
  - The fresh-context check found, and this section fixed: four job-submitting GET
    routes without double-dispatch cases; the TypeScript and Rust consume gap;
    unbounded request-context maps; the VM site double accepting a changed repeat;
    missing floors (`arkhai-kit-identity>=0.6.0` on the middleware's `signed`
    extra, the sample app's and the credits service's dev floors) and undeclared
    dev dependencies; tests building tables with `create_all` or asserting raw
    success bodies; generic transport calls where typed methods could take a
    request ID; a comment describing behaviour not yet built; stale docstrings.
    Declined: the conftest's `ASGITransport` patch (above); exporting `ADMITTED_KEY`
    through the kit's `__all__` (the name is public in its module); the API-credits
    adjust refusals asserting their body code through the typed client, which
    raises `HTTPStatusError` and whose code is the only thing telling a lost
    outcome from one in progress; two storefront tests still patching
    module-imported names where the code offers no seam.
  - The session was large: five subagents implemented 7.2, 7.3 and the test moves
    under this session's direction. The next sections should start in a fresh
    session.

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
part of the storefront cutover passes a functional commit's checks alone. The lifecycle
administrator routes are called through `SellerLifecycleClient`, which sends through the
storefront client; once the core storefront's routes admit version 3 alone, the
storefront client must sign version 3, which every storefront route still under its
version 2 middleware refuses; and the storefronts' suites drive the buyer's negotiation
client and store. So the former sections 9–13 and tasks 15.1 and 15.2 are one section,
as sections 7 and 8 became one (D20 and D29 leave sections and sessions to the plan).
9.1–9.7 are replaced by the tasks below; the tasks of 10–13, 15.1 and 15.2 are marked
moved where they stood, each naming its task here. Each storefront installs the core's
application wrapper, with its fallback and route inventory, over its whole application
in this section, so the lifecycle routes need no wrapper scoped to them, and the seller
lifecycle client keeps sending through the storefront client, which moves to version 3
here. None had started.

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

      *Declared:* `LIFECYCLE_ROUTES` (`kit/deal-lifecycle-contracts`, 0.4.0) gives all five
      routes `exact_retry: RERUN`, and `has_target(operation)` reads the target from the
      route's `path_resource`: `lifecycle_submit`, `lifecycle_seller_read`, `lifecycle_peer`
      and `lifecycle_buyer_read` name their negotiation; `lifecycle_list` names none, its
      filters travelling as the query. `create_lifecycle_router` builds each route's
      `RouteAdmission` from that table. No route outside D6's table. Unit: the contracts
      suite (`tests/unit/test_routes.py`; 57 passed).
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

      *Declared and bound:* no route-contract table for the shared deal-control, lifecycle-loop
      or trading routes exists in `kit/storefront` (its route services carry no operation
      names), so each storefront declares those operations where it binds them, from D6's
      table (9.3–9.5 list them): trading, listing and lifecycle-loop pause and resume,
      force-accept, administrator reserve and release, run-cycle and projection refresh
      `RECORDED`; dry-run, evaluate and the reads `RERUN`. `kit/pool-overrides` (0.4.0)
      declares its four operations in `POOL_OVERRIDE_ROUTES` (`PoolOverrideRoute`: put and
      delete `RECORDED` with the address as target, get `RERUN` with the address, list
      `RERUN` with no target, its filters as the query; every one `admin`); its single read
      and list share `GET /api/v1/admin/pool-overrides`, told apart by the query, so the
      storefronts bind them through the core's new `ContractAdmission`, fed by
      `pool_override_contract(method, query_items, body)` (outside the plan, in
      `kit/authenticated-requests`: a dependency-form admission whose contract binds each
      request's operation and resource; library integration `test_contract_admission.py`,
      the inventory counting it as declared). The stage-event route service is a page read:
      `signed_resource`, `_EVENT_QUERY`, `resume_point`, `stream` and `poll_seconds` are gone,
      and `StageEventRouteService.check_stream(stream)` admits only an absent value or exactly
      `false`, refusing anything else with `DealControlRouteError(400, "event streaming is
      unsupported; poll the page read")`. `docs/configuration.md`'s `emit_event` row drops "and
      its SSE stream". Unit (`kit/storefront` `test_deal_control_routes.py`): `stream=true`,
      `stream=0` and `stream=TRUE` refused 400, absent and `false` answered with the page (a
      log double counting reads; that a refusal reads no page is proven through each
      storefront's handler, 9.12, 9.15, 9.17); `kit/storefront` 148 passed,
      `kit/pool-overrides` 85 passed (declarations, a get binding its address, the list with
      no target, client and contract agreeing). Application integration through the storefront
      client (VM `test_listings_api`): a delayed exact retry of a listing pause after a later
      resume answered with the recorded pause, the listing left resumed.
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

      *Declared:* every route admits through `market_storefront/admission.py`: `admission(...)`
      wraps `RouteAdmission`, `contract_admission(...)` wraps `ContractAdmission` for the pool
      overrides, bound by `pool_override_contract`; the introduction routes take
      `INTRODUCTION_ROUTES`.
      - `RECORDED`, no target: `admin_pause`, `admin_resume`, `admin_pause_lifecycle_loops`,
        `admin_resume_lifecycle_loops`, `admin_refresh_site_projections`,
        `admin_reserve_capacity`, `admin_release_reservations`, `create_listing`.
      - `RECORDED`, with a target: `admin_run_lifecycle_cycle` (the loop),
        `admin_pause_listing`, `admin_resume_listing`, `close_listing`, `refund_listing`,
        `claim_listing`, `arbitrate_listing`, `reclaim_listing` (buyer) (the listing),
        `admin_delete_introduction_payloads` (obligation), `admin_advance_negotiation` and
        `admin_force_accept_negotiation` (`{listing}/{neg}`), `negotiate_new` (the body's
        `listing_id`), `negotiate_continue` (negotiation); the pool-override put and delete
        (the address).
      - `RERUN`, with a target, no body recorded where the answer carries a credential or
        contact: `settle_escrow`, `settle_status`, `refund_settlement`, `deal_heartbeat`,
        `introduction_start` (the body's `obligation_ref`), `introduction_read` (buyer and
        seller), `admin_interrupt_deal`, `admin_rotate_identity` and `admin_retire_identity`
        (the body's `quote(authority)/quote(subject)`), `fulfillment_capacity_released`
        (service; the body's reservation), `lease_ended` (service), `admin_evaluate_negotiation`,
        `admin_verify_settlement`, `admin_evaluate_settlement`, `admin_dry_run_lifecycle_cycle`,
        `admin_list_negotiations` (its listing alone, the buyer filter the query),
        `admin_get_negotiation`, `admin_settle_wait`; the pool-override get; the lifecycle
        routes from the kit.
      - `RERUN`, no target: `admin_time`, `admin_system_status` (admin or service),
        `admin_system_events` (its filters the query, keeping `stream` for the kit's check,
        reading no `Last-Event-ID`), `admin_identity_status`, `lifecycle_list`, the
        pool-override list.
      - Unauthenticated: `/health`, `/api/v1/system/health` (read as 9.4's note reads it), the
        public listing reads and the OpenAPI pages.
      - The lifecycle-loop pause and resume precede the lifecycle router's `/{negotiation_id}`.

      The four middlewares (`seller_auth.py`, `admin_identity.py`, `buyer_auth.py`,
      `service_peer_auth.py`) and `admin_auth.py` are removed. No route outside D6's table.
      Unit (`tests/unit/test_route_declarations.py`): every route of the built application
      against this table, each admitting exactly once, the unauthenticated marks, the route
      order.
- [x] 9.4 Declare every bare-metal storefront route as D6's table gives it, naming
      whether each operation has a target (the plan's preamble), replacing `CREDENTIAL_CAPABLE_ROUTES` and `without_access_material` with
      `RERUN` declarations that record no body. The negotiation list names its listing
      alone and the stage-event read none, their filters (`api.py`'s
      `_negotiation_list_resource` and stage-event resource) travelling as the query
      (D25, D28); the stage-event read gains the `stream` parameter for the kit's
      stream check and stops reading `Last-Event-ID` (D45). The lifecycle-loop `pause`
      and `resume` paths precede the lifecycle router's `/{negotiation_id}` route (D39). Record the declarations in this task's
      note; a route the table does not list stops the section (D39).

      *Declared:* `api.py` holds one route table, `STOREFRONT_ROUTES`, every route added
      through `build_storefront_routers(core, time_route=...)` with its `RouteAdmission`.
      - `RECORDED`: `close_listing` (seller; listing), `admin_pause_listing` and
        `admin_resume_listing` (listing), `negotiate_new` (the body's `listing_id`),
        `negotiate_continue` (negotiation), `admin_force_accept_negotiation`
        (`{listing}/{neg}`), `admin_reserve_capacity`, `admin_pause`, `admin_resume`,
        `admin_pause_lifecycle_loops`, `admin_resume_lifecycle_loops` (no target),
        `admin_run_lifecycle_cycle` (the loop), `admin_delete_introduction_payloads`
        (obligation); the pool-override put and delete.
      - `RERUN`, recording no body where the answer carries a credential or contact
        (replacing `CREDENTIAL_CAPABLE_ROUTES` and `without_access_material`):
        `introduction_start` (buyer; the body's `obligation_ref`), `introduction_read` (buyer
        or seller), `settle_escrow`, `settle_status`, `bare_metal_fulfillment_status`,
        `_access`, `_result` (buyer; negotiation), `refund_settlement` (seller), lease-ready
        evidence (`resolve_bare_metal_lease_ready_evidence`; buyer, seller or admin; its
        digest), `admin_system_status` (admin or service; no target), `admin_system_events`
        (no target; its filters the query, taking `stream`, reading no `Last-Event-ID`),
        `admin_list_negotiations` (its listing alone, filters the query),
        `admin_get_negotiation` (`{listing}/negotiations/{neg}`), `admin_evaluate_negotiation`,
        `admin_verify_settlement`, `admin_evaluate_settlement`, `admin_settle_wait` (escrow),
        `admin_interrupt_deal` (negotiation), `fulfillment_capacity_released` (service; the
        body's reservation), `lease_ended` (service; the path's reservation),
        `admin_rotate_identity` and `admin_retire_identity` (the body's
        `quote(authority)/quote(subject)`), `admin_identity_status` and `admin_time` (no
        target), `admin_dry_run_lifecycle_cycle` (the loop); the pool-override get and list;
        the lifecycle routes from the kit.
      - Unauthenticated: `/health`, `/api/v1/system/health`, the public listing reads
        `/api/v1/listings` and `/api/v1/listings/{listing_id}`, and the OpenAPI pages. The
        storefront's `/api/v1/system/health` is read as D6's "Health … unauthenticated on
        every authority", though D3's list names it only for the API-credits service: the
        review may confirm.
      - The lifecycle-loop pause and resume precede the lifecycle router's submit route.

      No route outside D6's table. Unit (`tests/unit/test_route_declarations.py`, 5): every
      declaration against the table, the pool-override contract routes, the unauthenticated
      set exactly, the time route, and the pause/resume order.
- [x] 9.5 Declare every API-credits storefront route as D6's table gives it, naming
      whether each operation has a target (the plan's preamble); `publish-from-quota` and the shared `RECORDED` routes are `RECORDED`. The
      negotiation list names its listing alone, its buyer filter
      (`admin_auth.py`'s `negotiation_list_resource`) travelling as the query (D25,
      D28); the stage-event read names none, its filters travelling as the query, and
      reads no `Last-Event-ID` (D45). `settle` and `settle_status` are `RERUN` recording no body, their answers
      carrying the buyer's API key (D38). Record the declarations in this task's note; a
      route the table does not list stops the section (D39).

      *Declared:* `apicredits_storefront/admission.py` holds `storefront_core`, the `ROUTES`
      table and `admission(operation)`.
      - `RECORDED`: with no target `create_listing` (publish-from-quota, seller),
        `admin_pause`, `admin_resume`, `admin_pause_lifecycle_loops`,
        `admin_resume_lifecycle_loops`; `admin_pause_listing` and `admin_resume_listing`
        (listing); `negotiate_new` (the body's `listing_id`), `negotiate_continue`
        (negotiation); `admin_advance_negotiation` and `admin_force_accept_negotiation`
        (`{listing}/{neg}`); `admin_run_lifecycle_cycle` (the loop).
      - `RERUN`: `admin_system_status`, `admin_system_events` (filters the query, no
        `Last-Event-ID`) and `admin_time` with no target; `close_listing` (seller; listing);
        `admin_list_negotiations` (its listing alone, its buyer filter the query);
        `admin_get_negotiation`; `settle_escrow` and `settle_status` (buyer; escrow), recording
        no body since their answers carry the buyer's API key; `admin_settle_wait` (escrow, its
        timeout the query); `refund_settlement` (seller; negotiation);
        `admin_dry_run_lifecycle_cycle` (the loop).
      - Unauthenticated: `/health`, `/api/v1/system/health` (read as 9.4's note reads it), the
        public listing reads and the OpenAPI pages.
      - Publish-from-quota names no resource: it signed the seller's principal as a constant
        resource, so `seller_resource` and `ApiCreditListingClient`'s `seller=` argument go.
      - SQLite check, by reading the code: the negotiation rounds and publish-from-quota write
        in several transactions, as D6's table says; listing pause and resume write one, resume
        then calling the registry; the toggles write process memory. Reads named by D6
        confirmed (the listings, the negotiation read).

      No route outside D6's table. Unit (`tests/unit/test_route_declarations.py`): every route,
      the time route included, declared as above or marked, and the core installing over them;
      `test_admin_auth.py` is removed, replaced by it.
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

      *Done:* `core_storefront/admission.py` gives the role constants, `ADMIN_TIME_OPERATION`
      (no target), `STOREFRONT_UNAUTHENTICATED_PATHS`, `AnyVerifiedPrincipal` (the buyer role's
      trust; routes check the principal against the body, the durable owner or the Agreement
      and refuse 403), `SignedOutcomeCaptures` (dispatching the signed outcome by operation,
      refusing a duplicate registration) and `storefront_admission_core(signer, trust,
      database_path, settings, captures)`, whose `sqlite3` replay store opens a connection per
      step on the storefront's own database, its path read lazily. `core_storefront.auth`
      keeps only `AuthError`; its version 2 request authentication, `ReplayStore`, the header
      constants, the SQLite client's replay methods and `tests/unit/test_auth.py` are gone.
      `kit/storefront`'s `StorefrontRouteHooks(routers, admission, unauthenticated=())` has no
      `middleware` hook; `build_composed_storefront_app` returns `install(app, admission,
      unauthenticated=Unauthenticated.of("/health", *extra))` and its lifespan runs
      `admission.sweeping()`. The VM (`market_storefront/admission.py`), bare-metal
      (`arkhai_bare_metal_storefront/admission.py`) and API-credits
      (`apicredits_storefront/admission.py`) storefronts each build their core with it (trust:
      `admin` their active administrators, `seller` their own signer, `service` their sites'
      peers, `buyer` any verified principal) and compose with `admission=core`; every test
      and example building a storefront application moved, a partial application installing
      the core over itself. The storefront's evidence is taken from the admission and the
      signed outcome (9.7, 9.12, 9.15). The storefront OpenAPI document and description name
      the version 3 signature's fields.

      Outside the plan, in `kit/authenticated-requests`: the installed `AuthenticatedApplication`
      reads every public attribute through to the application it wraps (`.wrapped` names it),
      so a composition hands out the wrapper as its application (unit,
      `test_inventory.py`); and the signed-outcome hook runs in a worker thread before the
      answer is sent (`AdmissionCore.capture`, called by the wrapper), since a storefront's
      capture writes SQLite and on the event loop would stall every request while another
      writer holds the lock (library integration, `test_answers.py`, the hook on another
      thread than the loop's and before the answer reached the caller; `test-before` at the
      round's base fails it on the test helper's missing hook parameter, which shows less
      than its assertions would).

      Verify:
      - unit (`core/storefront` `test_admission.py`): dispatch, an unregistered operation not
        captured, a duplicate registration refused, the buyer trust;
      - library integration (`core/storefront` `tests/integration/test_admission.py`, a
        minimal application over a migrated core database, signed through `kit/identity`): a
        recorded route dispatched once, its exact retry answered from the replay row in the
        storefront's database; an untrusted administrator refused with a signed 403; a signed
        500 revealing nothing; `/health` unsigned; an undeclared route refusing install,
        naming it;
      - library integration of the same minimal application, with stand-in routes, sent
        through `StorefrontClient`'s generic `authenticated_request`: a route raising
        after authentication answered with a signed 500 the client verifies
        (`test_a_route_raising_after_authentication_answers_a_500_the_typed_client_verifies`;
        marketplace-identity "A storefront route raises after authentication"); a negotiation
        message captured by `SignedOutcomeCaptures` whose request and response records verify
        through the evidence verifiers
        (`test_a_negotiation_message_sent_through_the_typed_client_is_captured_as_records`;
        the real negotiation route's capture is 9.12's `test_negotiate_controller`);
      - unit (`kit/storefront` `test_composition.py`): the application an
        `AuthenticatedApplication`, the sweep running in the lifespan, an undeclared route
        refusing the build naming it, an extra unauthenticated path served.

      `make -C core/storefront test`: 255 passed.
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

      *Done:* `create_lifecycle_router(services, *, core)` (`kit/deal-servicing` 0.5.0) runs in
      the dependency form under the core its storefront composes; the services callable takes
      no argument and `LifecycleRouteServices` loses `signer` and `administrators` (the core
      signs and holds the trust). The version 2 verification, the routes' own response
      signing and the invented `"unauthenticated"` refusal identity are gone: a request with no
      request identity is answered unsigned by the core. A buyer route refuses a principal
      other than the Agreement's buyer with a signed 403 after admission, its request ID
      reserved. `lifecycle_list` reads its page selector from the query (a duplicate selector
      still 422). Evidence as records, no headers: `lifecycle-request:` from the admission's
      record and body; `buyer-end-envelope:` written by `DeliveryIngress.end_delivery(record,
      *, body)` in its transaction (no signature verification of its own; a principal other
      than the deal's buyer refused; an exact retry keeps the first copy);
      `lifecycle_response` through `lifecycle_outcome_capture(services)`, which the VM and
      bare-metal storefronts register for `LIFECYCLE_OPERATIONS`, keeping an answer only for a
      known deal and a buyer request signed by its buyer, and running `verify_end_acknowledgement`
      over the receipt built from both records on a 200 end_delivery. Built over the core:
      both storefronts' `server.py`, the VM integration tests named here, and the router-only
      applications (`kit/deal-servicing` examples, `examples/payment_smoke.py`,
      `docs/attachments/lifecycle-routes/end_first_use.py`), each installing a core over
      itself.

      Library integration (`kit/deal-servicing` `test_routes.py`, the router under a real core
      over migrated SQLite and an injected time source, through `LifecycleClient` and
      `SellerLifecycleClient` over the version 3 `StorefrontClient`; rejection paths raw,
      status and signature only; a submit other than a notice through the storefront
      client's generic `authenticated_request`, and an exact retry signed raw, since the
      typed lifecycle clients name no other command and take no request ID): a buyer
      read signed by another principal a signed 403 keeping nothing; the administrator role
      refused on the buyer routes; a reused request ID asking anything else refused 409 by its
      reservation; `lifecycle_list` stating no resource admitted, one whose query an
      intermediary changed a signed 401, one stating a resource 400; every evidence item
      verifying through the evidence verifiers with the Agreement's parties; an unknown deal a
      signed 404; a request with no identity answered unsigned. `test_route_double_dispatch.py`:
      a case per `RERUN` mutation (submit, commit, hint, end_delivery), the submit's
      moved-precondition variant, and the completeness test. `make -C kit
      test-deal-servicing`: 149 passed, mypy clean, every first-use example run.

      *Differs from the plan:* "a replayed lifecycle request inside the skew refused by its
      reservation" cannot hold on a `RERUN` route (D5): a copy of the request is its exact
      retry and is dispatched again, harmlessly; what the reservation refuses is a reused
      request ID with changed content, which is the case proven. The double-dispatch snapshot
      leaves out `servicing_evidence_items` beside the replay table, since each retry is a new
      signed message kept as its own record; each case checks the retry added only
      lifecycle-request, lifecycle-response or buyer-end-envelope items.
      `docs/attachments/lifecycle-routes/end_first_use.py`, run by no suite, was already broken
      before this section; it now reaches the end-delivery acknowledgement and then stops on
      `EndDeliveryProgress.contested`, which the buyer kit no longer has (left as found).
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

      *Done:* `SignedEndDeliveryReceipt.request` is `RequestRecord | AuthenticatedRequest` and
      `.response` `ResponseRecord | AuthenticatedResponse`, discriminated by `protocol`, its
      JSON field names unchanged, so a receipt kept under version 2 — in a buyer's end journal
      or as an `end_delivery_receipt` item — still decodes. `verify_end_acknowledgement` checks
      both parts only through the evidence verifiers, with no version branch: the request with
      the Agreement's buyer, role `buyer`, `lifecycle_peer` and the negotiation; the response
      with the seller as the only trusted principal and no role; the response answering that
      request ID with a 2xx. Deal-servicing's self-check calls it from its capture. Unit
      (`kit/deal-lifecycle` `test_acknowledgements.py`, both schemes; 88 passed): a version 3
      receipt verified; a 0.4.0 receipt's JSON decoded and verified; a response another
      principal signed refused (`wrong_principal`); a response spliced from another request
      refused; a 409 refused; a JSON round trip.
- [x] 9.9 Answer a recorded lifecycle submit first (D36): `seller.py:submit` answers an
      `operation_key` already recorded for its negotiation with the same request before
      the Agreement authority's credential availability and the other checks that govern
      a new submission. Verify by `kit/deal-servicing`'s integration suite (deal-lifecycle
      "A dispute submit is retried after its credential was removed"), with the
      moved-precondition variant of the submit's double-dispatch case.

      *Done:* `SellerServicing.submit` answers a command already recorded under its
      `operation_key` with the same digest (`_recorded`, `_resubmit`) before the payee and
      credential checks. A payment command, or a dispute command whose credential is present,
      goes to the adapter's same-key resolution; a dispute command whose credential was removed
      is answered `Pending` ("this operation key's submission is recorded; its outcome is read
      once the Agreement authority credential is restored"), since nothing records the
      authority's own answer locally — the review may judge whether that is "answers the
      recorded submission". Library integration (`kit/deal-servicing` `test_routes.py`):
      `test_a_dispute_submit_retried_after_its_credential_was_removed_is_answered_as_recorded`,
      and a new submission still refused for the missing credential; the double-dispatch
      moved-precondition variant (credential removed before the retry) in
      `test_route_double_dispatch.py`.
- [x] 9.10 Answer an applied identity rotation or retirement first (D36):
      `identity_authority.py:apply_rotation` answers a nonce applied with the same intent
      before proof expiry and the overlap bound, and `complete_rotation` answers "already
      retired" before "replacement still primary". Verify by `core/storefront`'s
      integration suite (marketplace-identity "An applied rotation is retried after its
      proofs expired"), and a retirement retried after a later rotation answered with its
      status.

      *Done:* `apply_rotation` looks up the nonce's applied intent first — the same intent hash
      answered with the subject's status, another refused — before proof verification and the
      overlap bound; `complete_rotation` answers an already-retired identity before
      "replacement is no longer the subject primary". Library integration (`core/storefront`
      `tests/integration/test_identity_authority.py`, over a migrated database): an applied
      rotation retried after its proofs expired and after a later rotation, during that
      rotation's overlap, answered as applied with no second row; a new expired rotation still
      refused; a retirement retried after a later rotation answered with its status.
      `change-workflow run test-before`: the two reorder tests fail at the base, the rest pass.
      Through the storefronts: bare metal's double-dispatch cases for rotate and retire (9.15),
      the VM's (9.12).
- [x] 9.11 Answer an accepted heartbeat first (D36): `heartbeats.py:record_heartbeat`
      answers a heartbeat already stored for the same deal, principals and send time as
      recorded, before the skew and "newer" checks. Verify by `core/storefront`'s unit
      suite and the VM storefront's heartbeat integration test in 9.12
      (settlement-servicing "An accepted heartbeat is retried").

      *Done:* `record_heartbeat` first asks `HeartbeatStore.stored_heartbeat(deal_ref,
      sent_at)`; one stored with the same principals is answered as recorded before the skew
      and "newer" checks (`SQLiteStorefrontClient` implements it through a shared row loader).
      Unit (`core/storefront` `test_heartbeats.py`): an accepted heartbeat sent again after a
      newer one, outside the skew, answered as recorded with nothing stored; the same send
      time under other principals judged anew (403); an older heartbeat still 409.
      `test-before`: the new case fails at the base. The VM's heartbeat send time is the
      request's signed origin, so an exact retry, re-signed with a fresh `created`, keeps it;
      its integration tests are 9.12's.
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

      *Done:* the core is `market_storefront.admission.core`, built by
      `storefront_admission_core` with everything read from the container per request (trust:
      `admin` the active administrators, `initialize_administrator_identities` moved here;
      `seller` the storefront's signer; `service` every configured site's peers; `buyer` any
      verified principal). Every controller's `recorded_outcome` and stripped-body handling is
      gone; ownership checks run in the routes after admission, each a 403 (the signing buyer
      is the body's buyer; refund and reclaim against the durable buyer; the claimant the
      storefront; settle and status the Agreement's buyer; callbacks and lease reports the
      named site's peer). `settle_status` reads `admitted.exact_retry` for `refuse_after_end`;
      the administrator reserve uses `admin:<admitted.record.request_id>`. Negotiation evidence
      is kept as records, no headers (`VmDealLifecycle.capture_negotiation(outcome)`,
      registered on `SignedOutcomeCaptures` beside `lifecycle_outcome_capture`), acceptance
      recorded against the buyer's item. The Alkahest settle stage answers an existing
      settlement job for the escrow and negotiation before its terms, chain and mechanism
      checks. The heartbeat's send time is the request's signed origin. The stage-event read
      calls `check_stream` then `page`; its stream branch and `Last-Event-ID` handling are gone.
      `install_admission(app)` wraps a partial application for harnesses and examples.

      Application integration through the typed clients: the kept buyer request's and seller
      response's records verifying through the evidence verifiers (`test_negotiate_controller`;
      deal-lifecycle "A storefront keeps the buyer's signed opening"); a `negotiate_new` exact
      retry answered from the recorded round, one thread; a negotiation-list read whose buyer
      filter an intermediary changed a signed 401 (`test_negotiations_api`); a `settle_status`
      exact retry after an end refused 410 with no outcome recorded, no replay row holding
      credentials (`test_vm_delivery_path`). Heartbeats (`test_deals_controller`, signed raw
      under version 3, since no typed client sends one): an exact retry answered as recorded; a
      changed reuse 409; a heartbeat retried outside the skew after a newer one answered as
      recorded (settlement-servicing "An accepted heartbeat is retried"). The stage-event read
      (`TestStageEventRead`, replacing
      `test_an_event_read_the_signature_does_not_bind_is_refused`): `stream=true` refused 400
      with a verifying signature and the log not read, and an altered query 401, as raw
      rejection paths; `since_id=40` with `Last-Event-ID: 90` answered from event 41, through
      `get_events` over a transport adding the header; an unknown signed parameter answered,
      through `authenticated_request(..., params=...)`.
      Double dispatch through `request_replay.harness.run_double_dispatch`: `settle_escrow` and
      `refund_settlement` (`test_payment_settlement`), `deal_heartbeat`, `admin_time`
      (`test_time_controls`), `admin_interrupt_deal` (9.14), `fulfillment_capacity_released`
      and `lease_ended` (`test_site_trust`, `test_lifecycle_ends`: the latter's snapshot leaves
      out `servicing_delivery`, since every report re-drives the physical end toward the end
      recorded, comparing the recorded ends and evidence), `admin_rotate_identity` retried
      after its retirement and its proofs' expiry, `admin_retire_identity` after a later
      rotation and expiry (the moved-precondition variants); the completeness test
      reading the built route table, excluding the dry
      runs and, as covered by their kits' suites, `lifecycle_submit`, `lifecycle_peer` and
      `introduction_start` (`tests/unit/test_double_dispatch_completeness.py`). Busy writer
      (`test_lifecycle_database_execution.py`): the negotiation
      capture, driven through `admission.core.capture`, waits off the loop while another writer
      holds SQLite's lock, then keeps both records and the acceptance expiry.

      *Differs from the plan:* a settle retried after the escrow's chain state moved is proven
      at controller level (`tests/unit/test_settlement_start_authority.py::test_a_settle_retried_after_its_chain_left_is_answered_with_its_settlement`:
      an existing settlement job answered at 200 with live credentials, the escrow's chain no
      longer configured, the coordinator never called), not through the typed client: the VM
      suite has no in-process double of an Alkahest mechanism client or chain, and a first
      Alkahest settle verifies the escrow on chain before any job exists. The payments path's
      settle retry is covered through the client.
- [x] 9.13 Sign the service-peer callback's refusals (D15), and prove the resent
      capacity-released notification: provisioning's sender, through the version 3
      storefront client, resends a notification hours later under the same request
      identity and origin, re-signed, and the storefront dispatches it again, converging
      on the released reservation (compute-provisioning-contract "The storefront's
      acknowledgement is lost"; marketplace-identity "A notification is retried after its
      reservation expired"). Verify by application integration tests: a malformed
      callback answered with a signed refusal; the resent notification.

      *Done:* the service-peer callback's refusals are signed by the core. Provisioning's sender
      passes the outbox's recorded origin: `deliver(event, *, origin)`,
      `notify_storefront_capacity_released(…, origin=)`, the container reading
      `capacity_release_outbox.request_origin(...)`. Since the merge of `dev` on 2026-11-30
      the service's event store delivers the callback (`CapacityReleasedDestination`), its
      origin the instant its `site.capacity_released` event was recorded
      (`capacity_release_request_origin`); the outbox is gone. Application integration (VM
      `test_site_trust`): a notification resent four hours later under the same request ID and
      origin, re-signed through the version 3 storefront client, dispatched again and answered
      released (compute-provisioning-contract "The storefront's acknowledgement is lost";
      marketplace-identity "A notification is retried after its reservation expired"); a
      malformed callback refused 422, signed. Provisioning: `test_deal_event_sink` (unit) and
      `test_ledger_lease_lifecycle` (integration) assert the origin sent; the provisioning
      service's unit suite 692 passed, its related integration modules 105.
- [x] 9.14 Key the splitter-escrow interrupt (D40): `admin_controller.py`'s splitter
      branch goes through the same `operation_key` as the hosted branch, so the route is
      `RERUN`. Verify by an application integration test: an interrupt retried after a
      later write truncates nothing again.

      *Done:* the splitter interrupt is recognised by its operation key (the body's, or a
      digest of the request), recorded as a `splitter-interrupt:<key>` evidence item and
      answered from that record before any check, as the hosted branch is; `RERUN`.
      Application integration through `StorefrontClient.admin_interrupt_deal(...,
      operation_key=..., request_id=...)` (`tests/integration/test_interrupt_retries.py`, the
      site doubled at the capacity runtime, recording each lease truncation): an interrupt, a
      later escrow write, then the exact retry: the database unchanged, the answer equal to a
      new request under the same key, the lease truncated once, the later write kept.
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

      *Done:* `response_auth.py` is removed and `api.py`'s authentication (`_principal`,
      `_authorize_introduction_request`, the `X-Market-Request-ID` reads) replaced by the core
      (`admission.py`: `RuntimeSlot`, which the lifespan fills since the routes are declared
      before the runtime exists; `storefront_trust`; `bare_metal_admission_core` registering
      `seller_response_capture` and `lifecycle_outcome_capture`). Ownership checks run in the
      routes after admission (the buyer by the body or the deal, a site peer by the named
      site's trust, the evidence readers). The administrator reserve's placement key is
      `admin:<request_id>` from the admission's record. The `seller-response:` item is a
      record with no headers, its first copy kept on an exact retry; the acceptance capture
      keeps the admitted request's record; `lease_ended` passes the site report without
      transport headers. The stage-event read: `read_events` takes `stream`, calls
      `check_stream` before `page`, and reads no `Last-Event-ID`.

      Application integration through the typed clients: the fulfillment access route retried
      after an end refused, its replay row `rerun` with no outcome (`test_delivery_path.py`);
      both the `seller-response:` record (the seller's principal) and the buyer's opening
      record verifying through the evidence verifiers
      (`test_http_negotiation.py::test_an_acceptance_keeps_both_signed_messages_as_records`).
      The stage-event read (`tests/integration/test_http_events.py`, through `get_events` over
      a transport adding the header or rewriting the query): `stream=true` refused with a
      signed 400, the log not read; `since_id=40` with `Last-Event-ID: 90`
      answered with events 41–45; a query altered after signing refused 401.
      `tests/integration/test_double_dispatch.py` (11): settle, refund, interrupt,
      `lease_ended`, `fulfillment_capacity_released`, `admin_time`; rotate retried after its
      retirement and its proofs' expiry, retire after a later rotation made another principal
      primary and that rotation's expiry (the moved-precondition variants, under injected
      time); `introduction_start` (signed raw, since the buyer's introduction client takes no
      request ID) retried after an operator's payload deletion, answered as a fresh start
      would be, nothing persisted again and the seller told once; and the completeness test,
      which leaves out the dry runs and `LIFECYCLE_OPERATIONS`, proven by
      `kit/deal-servicing`'s suite.

      Outside the plan: the capacity-released hook (`deal_controls.py`) rewrote the lifecycle
      row, bumped the delivery revision and logged a second stage event on every repeat, which
      its double-dispatch case found; a repeat now finds the release recorded and writes
      nothing. An unsigned request is now answered 400 `unsupported_protocol`, unsigned, in
      place of 401 (`test_alkahest_lifecycle.py`, `test_listing_controls.py`,
      `test_http_system.py`).
- [x] 9.16 Answer an applied settle first (D36): the settle answers its settlement's
      status before `physical_terms`, so a listing changed or removed since does not
      refuse it. Verify by an application integration test: a settle retried after its
      listing changed answered with its settlement, and the double-dispatch case's
      moved-precondition variant.

      *Done:* `settle_payment` checks `physical_terms` only when verifying a new receipt, and
      the Alkahest settle answers an adopted escrow before `physical_terms`, without
      re-persisting verified evidence. Application integration (`test_double_dispatch.py`'s
      moved-precondition variant): an Alkahest settle retried after its listing's machine
      changed answered with its settlement, the listing left changed; the snapshot leaves out
      the settlement-servicing progress tables a settle steps on every call. *Left:* a payment
      settle retried after a listing change is still refused by the fulfillment drive's own
      check that the evidence matches the current listing (`fulfillment_service._verified_evidence`),
      a delivery-integrity check rather than the settle precondition D36 names.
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

      *Done:* the four middlewares and `negotiate_controller`'s recorded-outcome handling are
      removed; buyer ownership runs after admission (`_require_buyer`, a wrong principal 403);
      `time_controller` imports `ADMIN_TIME_OPERATION` from `core_storefront.admission`. The
      storefront keeps no evidence of signed messages, so it registers no capture.
      `_prepare_alkahest_settlement` answers from the obligation index the first verification
      recorded in its settlement evidence (`_verified_obligation_index`) before
      `verify_escrow_against_plan`. The stage-event read calls `check_stream` then `page`; its
      `StreamingResponse` branch, `resume_point` and `Last-Event-ID` handling are gone.

      Application integration through the typed client (`test_exact_retries.py`): a
      publish-from-quota retry answered with its recorded outcome, one listing; a settle whose
      answer carried the API key, retried, answering the same credentials from the settlement,
      its replay row holding no status and no body (marketplace-identity "A settlement answer
      carrying credentials is lost"); a double-dispatch case each for `settle_escrow`,
      `refund_settlement`, `close_listing` and `admin_time`, and the completeness test.
      `test_administrator_reach.py`: a negotiation-list read whose buyer filter was altered
      after signing a signed 401. `test_trading_pause_api.py`'s parametrised refusal is
      replaced, through the typed client's `get_events` over a transport adding the header
      or rewriting the query after signing: `stream=true` refused 400 with a verified answer
      and no page read (a counting database double); `since_id=40` with `Last-Event-ID: 90`
      answered with events 41–45; an altered query a signed 401, no page read.

      *Differs from the plan:* "a settle retried after its escrow expired" is library
      integration at the settlement coordinator over the migrated database
      (`tests/integration/test_settlement_retries.py`), not through the typed client: the
      storefront's suites have no Alkahest escrow settle path to drive. It doubles the escrow
      verification and the credits client by name, as its sibling coordinator tests do: the
      coordinator's `prepare` is the domain runtime's partial, which takes neither. `test-before`: that test fails at the base,
      the other 19 of its file pass. A skewed pause, or a skewed time-set under wall time, is
      now 401 rather than 403, and an unsigned request 400 `unsupported_protocol`.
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
      - `core/storefront-client` (0.31.0) signs version 3 as `kit/site-client` does: the query
        built by `encode_query` and sent as `path + suffix`, the body RFC 8785 bytes signed as
        sent, the audience `expected_publishers`, the response checked by
        `verify_market_response` before its status is judged (an unsigned answer raising
        `StorefrontClientError` with its status), an exact retry under a remembered request ID
        (up to 1024) repeating its origin, changed content, origin or signer refused locally.
        Captures pass the response's and the request's records through the seam, no headers.
        The version 2 header constants, `_query_resource` and `ADMIN_TIME_RESOURCE` are gone;
        `build_authenticated_request(*, signer, role, method, operation, audience,
        resource=None, body, query, request_id, origin, created)` and
        `verify_authenticated_response(..., body: bytes) -> ResponseRecord` keep their names.
        `authenticated_request` says how each declaration resolves an exact retry (a recorded
        route answered from its outcome within the retention, a 410 `exact_retry_expired`
        after; a re-run route run again) and that a 503 `admission_unavailable` asks the caller
        to retry the same request. `notify_capacity_released` takes `origin=`. Every operation
        states a resource exactly when it acts on one object (9.3–9.5 list them): run-cycle and
        dry-run keep their loop as target, and `admin_reserve_capacity` has none, its old
        body-derived resource having been empty on some messages. Unit suite (81 passed), every
        storefront double verifying under version 3 (`tests/storefront_double.py`).
      - `LifecycleClient` (`kit/deal-lifecycle-client` 0.3.0) signs version 3 itself, addressed
        to the publishers, repeating a remembered origin, verifies with `verify_market_response`,
        captures both records, and builds the end receipt from the record it sent and the one it
        verified with their exact bytes. `SellerLifecycleClient` and its sync twin keep sending
        through `authenticated_request`, now version 3, `lifecycle_list` with no resource and its
        page selector as the query. Unit suite and example (6 passed), a receipt verifying
        through the evidence verifiers.
      - The callers pass under version 3: the VM storefront's `test_lifecycle_cycle.py`,
        `test_spot_notice.py`, `test_degraded_startup.py`; bare metal's
        `test_lifecycle_dispatch.py`, `test_spot_notice.py`, `test_unserviceable_startup.py` and
        the `deals_cli` tests; `kit/deal-servicing/tests/integration/test_preempt_first_use.py`.
- [x] 9.19 Move `core_buyer`'s negotiation client and every buyer plugin to version 3, the
      audience from `expected_response_principals`. Captures pass records through the seam
      (5a.6). The run log records version 3 request identities for recovery. Any query
      is built through 5d.3's encoding (D25). Verify by the buyer suites, including
      run-log recovery.

      *Done:* `core_buyer`'s one signing path, `_authenticated_json` (`core/buyer` 0.9.0), signs
      with `sign_market_request` addressed to `expected_response_principals`, sends the body as
      signed with no resource for an operation with no target, checks the answer with
      `verify_market_response` before its status, refuses an unsigned or partly signed answer
      naming its status and the missing fields, and captures the response's and the request's
      records with their bodies and no headers; the version 2 header constants and
      `expected_response_role` are gone. `timestamp=` becomes `origin=` on `_authenticated_json`,
      `orchestration._signed_json` and `signed_storefront_json`; `submit_settlement_request`
      repeats one request ID and origin on every attempt; bare metal's
      `BareMetalFulfillmentTransport` remembers the origin of its last 1024 request IDs. The
      run log records no request identity under either version and recovery never re-sends a
      request, so nothing in it was version-specific; no buyer request carries a query. The VM,
      bare-metal and API-credits buyers (0.14.0, 0.10.0, 0.9.0) follow, and their seller
      doubles verify the request and sign the answer under version 3 (core/buyer
      `test_identity_http.py`, `test_settlement_progress_privacy.py`; the VM buyer's
      `identity_helpers.py` and the header assertions of `test_buyer_client.py`,
      `test_buyer_client_resume.py`, `test_aggregation_policy.py`, `test_buy_orchestrator.py`;
      bare metal's `test_run_log_recovery.py`, and a unit test that an exact retry of a
      fulfillment read repeats its origin; API credits' `test_negotiation_flow.py`,
      `test_negotiate_cli.py`). Suites: core/buyer 190, VM buyer 337, bare-metal buyer 88,
      API-credits buyer 35 passed, run-log recovery included.
- [x] 9.20 Keep the buyer's evidence as records (D23). The buyer store captures a record,
      its body and the expected principals, and keeps no headers. Its acceptance lookup
      and case export read version 3 records and stored version 2 items alike. Verify by
      `kit/deal-lifecycle-buyer`'s suites (deal-lifecycle "A buyer accepts", "The buyer's
      transport verifies an acceptance"):
      - a version 3 acceptance captured and found as the commitment's acceptance;
      - a 0.4.0 evidence record's version 2 items still found and exported;
      - a case export's items verifying through the evidence verifiers.

      *Done:* `FileEvidenceStore.capture` (`kit/deal-lifecycle-buyer` 0.4.0) keeps a version 3
      record in the item's context under `request` or `response`, with `expected_principals`,
      `producer` and `digest`, and no headers; version 2 items keep their stored shape. The
      acceptance lookup counts a captured response carrying a `response` record, and version 2
      items with role `seller`; `retained_message(item)` hands the evidence verifiers the record
      or the version 2 envelope. Library integration (`test_export.py`, for both versions): a
      version 3 acceptance captured and found as the commitment's acceptance; a 0.4.0 evidence
      record's version 2 items found and exported; every exported signed item verifying through
      the evidence verifiers. `test_end_recovery.py` runs its receipt for both versions;
      `test_negotiation_capture.py` passes through the version 3 `core_buyer`. Suite: 62 passed.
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
      - the VM storefront: `test_admin_api` (the request builder), `test_deals_controller`,
        `test_time_controls` (the signing time read from `Signature-Input`),
        `test_lifecycle_acceptance`, `test_storefront_client` (now the typed client),
        `test_vm_delivery_path`, `test_site_projection_state`, and every harness that mounted the
        middlewares (`publication_app.py`, `recurring_world.py`, `test_listings_api`,
        `test_negotiate_controller`, `test_negotiations_api`, `test_settle_controller`,
        `test_site_trust`, `test_lifecycle_admin`, `test_lifecycle_ends`,
        `test_introduction_origins`, `test_payment_settlement`, `test_administrator_reach`);
        `test_admin_auth.py`, `test_identity_dispatch.py` and `test_service_peer_identity.py`
        are removed, replaced by the declaration test and the integration cases;
      - the bare-metal storefront: `test_http_negotiation.py`, `test_http_settlement.py`,
        `test_http_system.py`, `test_time_controls.py`, `test_delivery_path.py`,
        `test_deal_controls.py`, through a new `tests/signed_requests.py`;
      - the API-credits storefront: `test_administrator_reach`, `test_credits_buy_selection`,
        `test_credits_negotiate_cli`, `test_exact_selection_api`, `test_force_accept_api`,
        `test_lifecycle_status`, `test_payment_settlement`, `test_time_controls`,
        `test_trading_pause_api`, `test_lifecycle_routes`, `test_listing_publication_client`,
        `test_alkahest_release_conditions`, behind the core through `tests/admission.py`;
        `test_admin_auth.py` removed;
      - the buyer doubles named in 9.19; `core/storefront`'s own (9.6);
      - the end-to-end harness's unit suite: `e2e-tests/tests/unit/test_lane_time.py`'s wire
        storefront verifies and signs under version 3. The harness's smoke and scenario signers
        stay section 15's (15.6): `make test-e2e-unit` does not run them.

      15.3's recovered-pricing check moved here: `pricing_record.verify_recovered_pricing`
      (`domains/vms/buyer`) reads the buyer store's version 2 and version 3 items through the
      evidence verifiers and `retained_message`, which the VM storefront's
      `test_buyer_selection_negotiation` needs; its publication check stays 15.3's. Suites: VM
      storefront 1169 unit (1 skipped) and 671 integration, bare metal 721, API-credits
      storefront 313, the API-credits domain aggregate, the VM buyer 337, `make test-e2e-unit`
      1334 passed.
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
      (`frees_space`); the VM, bare-metal and API-credits chains append it after their own
      later migrations. The lifecycle routes no longer write `_lifecycle_transport` rows;
      `market_deal_servicing` exports `LIFECYCLE_TRANSPORT_NEGOTIATION`,
      `LIFECYCLE_TRANSPORT_ROWS_DELETION` and `delete_lifecycle_transport_rows(conn)`, which the
      VM (`20261129_002_vm_lifecycle_transport_rows_deleted`) and bare-metal
      (`bare-metal-storefront-0022-lifecycle-transport-rows-deleted`) chains append after it,
      `frees_space`. Library integration, each storefront's `test_migration_chain.py`: from
      the floor fixture, a database with 2,000 rows in `auth_replay_reservations` has the table
      dropped, `authenticated_request_replay` added, the file compacted to under a quarter of
      its size, and the chain compatible (VM and bare metal; API credits, which has no floor,
      from its previous head with the same rows); a floor database with 20,000 transport rows,
      another operation row and an evidence item keeps only the latter two, compacted to under
      half its size (deployment-state "A storefront upgrades from marketplace 0.4.0", "A
      storefront upgrades with lifecycle transport rows"). VM 17 and bare metal 13
      migration-chain cases passed.
- [x] 9.23 Add the retention and sweep-interval settings to core storefront's settings,
      through `kit/config`'s values-schema generator into each storefront chart's schema.
      Verify by the configuration tests and the generated-schema test.

      *Done:* each storefront reads `[authenticated_requests]`
      `recorded_outcome_retention_seconds` and `replay_prune_interval_seconds` — keys in any
      letter case, positive whole seconds, 86400 by default, anything else refused naming the
      key — through `core_storefront.admission.authenticated_requests_settings`: the VM's
      `market_storefront.utils.config.authenticated_requests()`, API credits'
      `apicredits_storefront.utils.config.authenticated_requests()`, bare metal's
      `BareMetalStorefrontSettings.authenticated_requests`; each `settings.toml` documents both.
      The VM's and bare metal's generators wrote `helm/charts/storefront/values.schema.json`,
      `helm/values.schema.json` and `helm/charts/bare-metal-storefront/values.schema.json`; API
      credits has no chart. Unit: the VM's `test_config_loader.py` and `test_values_schema.py`,
      bare metal's likewise, API credits' `test_authenticated_requests_settings.py`.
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

- **Stopped before 9.1 (2026-11-29); the change returns to planning.** Section 9 cannot
  pass a functional commit's checks alone, which round 4 asks of it as a session of its
  own (`[[7], [9], [10–14], [15, 16]]`):
  - The lifecycle administrator routes (`lifecycle_list`, `lifecycle_submit`,
    `lifecycle_seller_read`) are called through `SellerLifecycleClient` and
    `SyncSellerLifecycleClient`
    (`kit/deal-lifecycle-client/src/market_deal_lifecycle_client/seller.py`), which sign
    nothing themselves: they send through the storefront client's
    `authenticated_request` (`core/storefront-client/src/storefront_client/client.py`,
    the async method at line 580 and the sync one at 1870), which signs version 2
    (`auth.py`, `sign_request`) until 10.3 moves it. Once 9.2 puts those routes behind
    the core, which admits version 3 alone (D9), every caller is refused:
    - the seller's commands, the VM storefront's `deals` group
      (`domains/vms/storefront/src/market_storefront/groups/deals.py`) and bare metal's
      (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/deals_cli.py`);
    - the integration suites `domains/vms/storefront/tests/integration/`
      `test_lifecycle_cycle.py`, `test_spot_notice.py` and `test_degraded_startup.py`,
      and `domains/bare_metal/storefront/tests/integration/` `test_lifecycle_dispatch.py`,
      `test_spot_notice.py` and `test_unserviceable_startup.py`;
    - `kit/deal-servicing/examples/preempt_first_use.py`, which
      `kit/deal-servicing/tests/integration/test_preempt_first_use.py` runs.

    9.4 moves "the deal-lifecycle client" and its end receipt, which is
    `LifecycleClient`, the buyer's; no task names the seller client or these callers.
    No order of the tasks lets section 9 commit alone: either the seller lifecycle client
    signs version 3 itself, or the storefront client moves first, and moving it (10.3)
    breaks every storefront route still served under version 2 until 11–13.
  - The dependency form needs the core's application wrapper. `RouteAdmission` raises
    when the wrapper has not left the request's body in its state
    (`kit/authenticated-requests/src/market_authenticated_requests/dependency.py`), and
    only the wrapper finishes, records and signs what a route admitted
    (`application.py`, `_dependency_form`). 9.2 says the core's application-level
    fallback, which is that wrapper, is installed over a storefront only once 11 and 12
    extend the core to every route, and does not say how the lifecycle routes are
    wrapped until then:
    - `install` refuses a storefront, its inventory naming every undeclared route;
    - the wrapper built directly over the whole storefront holds every response until
      it is whole (`tools/request-replay/src/request_replay/asgi.py`, `capture`), so the
      VM storefront's stage-event stream
      (`domains/vms/storefront/src/market_storefront/controllers/system_controller.py`,
      its `StreamingResponse`) would never be sent.

    A wrapper scoped to the requests the application routes to a route admitting through
    the core, passing every other request to the application untouched, would serve; it
    is an addition to `kit/authenticated-requests` no task names. Section 11 meets the
    stream again when the wrapper covers every VM storefront route.
  - Read as covered, not stopped on: lifecycle trust is per Agreement (a buyer route
    admits only the Agreement's buyer), while the core's trust is per role
    (`AdmissionCore(trust=...)`, called with the role). The buyer role's trust admits
    every verified principal and the route checks the Agreement's buyer, as the core's
    `Trust` admits. A wrong buyer is then refused by the route after admission, its
    request ID reserved, rather than by the core's 403 before it; planning may confirm.
- Recommendation for planning:
  - (a) Section 9 moves the seller lifecycle client to sign version 3 itself:
    `SellerLifecycleClient` and its sync twin take a base URL, the administrator's signer,
    the storefront's expected principals as audience and a transport, as `LifecycleClient`
    does, building each request from the lifecycle route contract; 9.4 names it and the
    callers above, and 10.3 leaves it. Or (b) section 9 joins the session of sections
    10–14 after 10, so the storefront client moves first, which planning would size,
    since 10 alone moves the storefront client while 11–13's routes stay version 2.
    Recommended (a): round 4's sessions stay as they are, and a capability's typed
    client signing from its own route contract is the repository's pattern
    (`docs/guidance/engineering/implementation.md`, "Route contracts and their HTTP
    binding").
  - Either way, 9.2 names how the lifecycle routes are wrapped before 11 and 12: the
    scoped wrapper above, in `kit/authenticated-requests` with its unit test, or another
    form planning chooses.
- Nothing of section 9 was implemented by this session, and no task is checked. This
  commit holds only these notes.
- **Planning (2026-11-29): replanned as one section, then returned to design.** Neither
  of the recommendations above was taken: section 10 could not commit alone either,
  since its storefront client would sign version 3 for routes 11–13 still verify under
  version 2, and the storefronts' suites drive the buyer's client and store (15.1,
  15.2). So 9–13, 15.1 and 15.2 are this one section, each storefront installs the
  core's wrapper over its whole application, and the seller lifecycle client keeps
  sending through the storefront client; no scoped wrapper is added. The Agreement
  check after admission is planned as read (9.7, a wrong buyer refused with a signed
  403).
  - **A design question planning cannot settle.** The plan removes the storefronts'
    stage-event resource, its filters travelling as the query (D25, D28; 9.3, 9.4). The
    permanent `market-composition` requirement "Storefront deal controls are
    kit-owned route services" says the stage-event read's route service "MUST rebuild the resource the
    canonical client signs and refuse a query parameter that resource does not bind, a
    repeated one, or a stream request" (`openspec/specs/market-composition/spec.md`), and
    no delta of this change restates it, so after the archive the requirement names a
    mechanism the change removes. What the read refuses under version 3 is undecided:
    - an unknown or repeated query parameter, now covered by `@query` and so no longer
      a way to change what is read without changing what was signed;
    - a `Last-Event-ID` header, which `resume_point` reads to move `since_id` and which
      no version 3 signature covers (the VM's `admin_identity.py` refuses it today as
      "not an authenticated query alias");
    - a stream request, which a signed answer cannot carry: the core's wrapper holds
      every answer whole before signing it (`tools/request-replay/src/request_replay/asgi.py`,
      `capture`), so an admitted stream would never be sent
      (`kit/storefront/src/market_storefront_kit/deal_control_routes.py` refuses it today
      with "signed event streaming is unsupported; use authenticated polling").

    A `market-composition` delta restating the requirement, and its scenario, is the
    design's; until it lands, 9.3, 9.4, 9.6 and 9.12 cannot be implemented without
    choosing it.
- **Planning (2026-11-29, after the design settled D45–D48): the stage-event read
  planned.** The question above is settled: the read is a page whose query is admitted
  as every route's, a stream request is refused by the kit's stream check after
  admission, signed, and `Last-Event-ID` is not read (D45, D46); `market-composition`'s
  requirement is restated (D47). 9.2 rebuilds the route service, and 9.3–9.5 and 9.12,
  9.15 and 9.17 move each storefront's read and prove the restated scenarios. Since
  every stream request is refused before the handler, 9.6's whole-application wrapper
  never holds a stream. The design review of D45–D48 was waived (seq 181).
- **Implemented (2026-11-29), round 4's second session, with section 14.** Handoff for
  sections 15 and 16 and the round's review:
  - Every storefront authenticates in the core's dependency form: a route table
    (middleware form) cannot sit beside the lifecycle router's `RouteAdmission`s, so every
    storefront route takes `RouteAdmission`, the pool-override routes `ContractAdmission`
    (one method and path serving the single read and the list, told apart by the query).
    The composition returns the installed `AuthenticatedApplication`, which reads its
    application's attributes through, so tests keep `app.state` and
    `app.dependency_overrides`.
  - The core's signed-outcome hook runs in a worker thread before the answer is sent; a
    hook that raises keeps the answer from being sent. The storefronts' captures
    (negotiation evidence, `seller-response:`, `lifecycle_response`) are synchronous
    SQLite writes relying on that.
  - An unsigned request to a storefront is now answered 400 `unsupported_protocol`,
    unsigned, where version 2 answered 401; a skewed request 401 where some routes
    answered 403.
  - Read as covered, not stopped on: each storefront's `/api/v1/system/health` is marked
    unauthenticated as health (D6's "Health … unauthenticated on every authority"), though
    D3's list names that path only for the API-credits service; the review may confirm.
  - 9.9 answers a dispute submit retried after its credential was removed `Pending`, the
    submission recorded and its outcome read once the credential is restored, since
    nothing records the authority's answer locally.
  - Left for section 15: the end-to-end harness's smoke and scenario signers
    (`e2e-tests/tests/smoke/test_storefront_smoke.py`,
    `e2e-tests/tests/e2e/roles/scenarios/vms/conftest.py`), which `make test-e2e-unit` does
    not run (15.6); `kit/deal-servicing/examples/first_use.py`'s version 2 `sign_request`
    (15.7); `kit/delivery`'s webhook signing (15.4); the VM buyer's publication check
    (15.3's other bullets — its recovered-pricing check moved here, 9.21).
  - For closeout's promotion and citations: `openspec/specs/storefront-publication/spec.md`
    cites `core/storefront/tests/unit/test_auth.py` and the VM's
    `test_service_peer_identity.py` and `test_identity_dispatch.py`, which this section
    removed; `docs/development/DEPLOYMENT_AND_CONFIG.md` still describes the stripped
    bodies of `auth_replay_reservations`, now dropped. No delta touches either.
  - Typed-client gaps the tests work around, recorded in the roadmap: the lifecycle
    clients name no seller command but a notice and take no request ID, so an exact retry
    or another command is sent through the storefront client's generic
    `authenticated_request` or signed raw (`kit/deal-servicing` tests); the buyer's
    introduction client takes no request ID (bare metal's `introduction_start`
    double-dispatch case signs raw); no typed client sends the heartbeat
    (`send_heartbeat` goes through `core_buyer.orchestration._signed_json`, with no
    transport or request-ID seam), so the VM's heartbeat tests sign raw — the roadmap's
    row for production buyers building storefront requests by hand
    (`buyers-use-the-storefront-client`) covers it.
  - The fresh-context check found 27 places; fixed here: the example and comments still
    describing version 2 or the middlewares, tests replacing names their admission modules
    import (each admission module now has its own administrator factory), three copies of a
    body-resource reader (now the kit's `body_resource`), unreachable trust branches,
    happy-path reads sent raw, rejection paths asserting body text, tests at the wrong
    level or reading the wall clock, undeclared dev dependencies, stale lower bounds in the
    buyers, two local imports, bare metal's rotate, retire and introduction cases that
    proved only idempotence, and overstated notes. Declined, besides the nit below: the
    API-credits coordinator's escrow verification and credits client stay doubled by name
    (9.17's note), and the typed-client gaps above stay recorded rather than closed.
  - The fresh-context check's nit on `kit/storefront` importing `core_storefront.admission`
    was declined: the edge is the existing `arkhai-kit-storefront` → `arkhai-core-storefront`
    exception, whose owner (`kit-owned-storefront-auth-and-persistence`) composes this core.
  - `docs/attachments/lifecycle-routes/end_first_use.py`, `docs/attachments/vm-site-report`
    and `vm-admin-interrupt` and `domains/vms/storefront/examples/payment_smoke.py` are run
    by no suite; they were moved onto the core but not run end to end.
- Fix from implementation review 132 F1 (triage of round 4): two comments still described
  the stage-event stream this section removed. The VM storefront's failure-policy comment
  (`domains/vms/storefront/src/market_storefront/settings.toml`) said `emit_event` writes
  to "stage_events/SSE"; it now says the action writes a `stage_events` row, which the
  stage-event page read serves. The `after_id` parameter of `list_stage_events`
  (`core/storefront/src/core_storefront/sqlite_client.py`) was documented as "SSE
  cursor-based tailing"; it is now the cursor a reader polling the page read passes to
  fetch the next page. Comments only: no test applies, and no test level. A tracked-file
  search finds no other reference to SSE, server-sent events or an event stream outside
  changes' records. The fresh-context check found no defect; its one nit, the rewritten
  `settings.toml` comment left unwrapped, was fixed.
  Evidence: `change-workflow run pre-commit` passed. `after-functional-change` passed,
  exit 0. `pre-commit-functional` passed, exit 0: `make validate-local` on tree
  `8573db304` ran `check-packaging` and `make test`, every suite, and both passed.
  `pre-commit` passed, exit 0: every check of `make check-repository`, comment hygiene
  among them, passed. The note's evidence lines were added after that run, so the
  fix commit's tree differs from the local attempt's in this file alone.
  End-to-end: none — comments change no behaviour.
- Fixes from pre-closeout review 144 (its triage, after the merge of `dev`):
  - F2: `send_capacity_released`'s docstring
    (`core/storefront-client/src/storefront_client/client.py`) said provisioning retries
    the callback "from its durable outbox", a sentence `dev` carried after moving delivery
    to the event store; it now says "from its durable event store". The file's other
    "durable outbox", in `_sign`'s docstring, is a generic example of where a caller's
    origin may come from, and stays. A docstring only: no test applies, and no test level.
    The fresh-context check of the triage's diff found no defect; its one nit, the
    rewritten docstring line left unwrapped, was fixed. It also observed that the
    storefront client raises an unverifiable 400, 404 or 409 — a proxy's, say — with its
    status and no code, so the callback consumer abandons it as a refusal; that is
    `dev`'s behaviour, untouched here, and is left as it stands.
  - Evidence: `change-workflow run pre-commit` passed. `after-functional-change` passed,
    exit 0. `pre-commit-functional` passed, exit 0: `make validate-local` on tree
    `b4880351279e` (attempt `20261130T113839.026871Z`) ran `check-packaging` and
    `make test`, every suite, and both passed. `pre-commit` passed, exit 0: every check
    of `make check-repository` passed, the change's strict OpenSpec validation among
    them. These evidence lines were added after that run, so the fix commit's tree
    differs from the local attempt's in this file alone.
    End-to-end: none — a docstring and the change's documents change no behaviour; the
    merged `HEAD`'s validation covers the commit.
  - F1: the physical-provisioning delta now modifies "The capacity-released callback is
    a consumer of the release event", stating that a signed 409 coded
    `request_in_progress` refuses nothing and the callback stays pending, with a scenario,
    so the archive does not merge a requirement abandoning every 409 beside
    compute-provisioning-contract's retry; 17.9 names the four permanent descriptions of
    the callback's refusals that closeout rewrites to match. No code: 9.13's callback
    consumer already retries it (`deal_event_sink.py`, proven by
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

*Amended 2026-11-27* (D36, D39): 10.4 declares from D6's table; 10.5 and 10.6 are added,
and the settings and verification are now 10.7 and 10.8.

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
reorder, and 11.4 is added; the verification is now 11.5.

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

*Amended 2026-11-27* (D36, D39): 12.1 declares from D6's table, and 12.3 is added; the
verification is now 12.4.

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

      *Done:* `introduction_routes.py` (`kit/contact-exchange` 0.6.0) declares
      `INTRODUCTION_ROUTES` (`IntroductionRoute(operation, method, path, roles, exact_retry,
      resource_field, resource_in_body)`): the start `POST /api/v1/introductions`, buyer,
      `RERUN`, its target the body's `obligation_ref`; the read `GET
      /api/v1/introductions/{obligation_ref}`, buyer and seller, `RERUN`; the payload deletion
      `admin_delete_introduction_payloads`, admin, `RECORDED`. The start's recorded-outcome
      path is gone (`AuthorizedIntroductionRequest` carries only `principal`); its failed
      start's 503 still says a new start completes it. *Differs from the plan:* a start whose
      record holds the same buyer payload takes the seller's contact from that record before
      any contact is resolved, but still goes through `persist`, so a deletion committing
      between the read and the persist is still answered 410 (answering straight from the
      record broke the redaction-racing-a-start case). Unit: the declarations, and a completed
      start repeated after the contact changed answered from its record without resolving the
      contact. Library integration (`tests/integration/test_introduction_admission.py`, the
      routes under a real `AdmissionCore` over migrated SQLite, requests signed by
      `kit/identity`, every answer verified): a failed start replayed exactly completes the
      reveal and dispatches the seller's side once, a further replay nothing; a completed start
      replayed dispatches nothing; one replayed after the seller's contact changed answered
      from the stored reveal; the replay row's `outcome_body` NULL throughout.
- [x] 14.2 Verify the section: `kit/contact-exchange` suites (via `make test-kits`) and
      the VM and bare-metal storefronts' introduction integration tests.
      End-to-end: `e2e_vm_introduction`, `e2e_bare_metal_introduction`,
      `e2e_bare_metal_unbacked_introduction` — evidence once section 16 lands.

      *Done:* `make -C kit test-contact-exchange`: 150 passed. The VM and bare-metal storefronts
      bind `INTRODUCTION_ROUTES` (the start's resource from the body's `obligation_ref`, the
      read's from the path) and authorize only the principals the kit names; their introduction
      integration suites pass under version 3 (VM `test_introduction_origins` and its
      introduction tests; bare metal `test_http_introductions.py`, and its double-dispatch case
      for `introduction_start`).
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

      *Done:* `pricing_record.py` (`domains/vms/buyer`, 0.14.0) keeps `publication` and
      `updates` beside `publisher_publication` and `publisher_updates`, and its publication
      check reads `publication`, or `publisher_publication` where a record retained before the
      cutover kept it there, through `verify_request_evidence` with the listing's publisher
      principals, role `seller` and operation `listing.publish`, the resource none or the
      constant `listings` a version 2 publish signed; `verify_request` and its zero-skew
      freshness are gone. The recovered-pricing check already read both versions (9.21).
      The VM buyer's tests are one flat suite (a gap recorded in
      `openspec/changes/README.md`), and the buyer has no application. Unit:
      `test_registry_publication.py`, an acceptance priced from a listing read through
      `SyncRegistryClient.get_listing` over a registry double that verifies the signed read
      and answers it signed, the publication being the record of the seller's version 3
      publish, and that publication re-attributed to another principal refused;
      `test_per_period_acceptance.py`, the acceptance against a version 3 publication and
      against one retained under version 2 with the old key; `test_pricing_record.py`, a
      publication whose body, signing time or audience was altered after signing refused,
      and a version 2 publication under its old key verifying. Library integration, over the
      buyer's SQLite `FileEvidenceStore` (`test_pricing_record.py`'s exchange cases): recovered
      pricing over a version 3 negotiation's evidence and over a version 2 one, each also
      altered after signing and refused, the version 2 items put as the store keeps them
      (`build_v2_evidence_item`, 15.7). `arkhai-core-registry-client` joins the VM buyer's dev
      dependencies for the registry read. The VM storefront's
      `test_buyer_selection_negotiation` builds its registry listing with a version 3
      `publication`. Suite: VM buyer 348 passed. `test-before`, at the round's base, could not
      build the buyer's environment from the checkout's wheels (the base pins
      `arkhai-kit-contact-exchange` 0.5.2); at `HEAD` it fails at collection, the test's
      helpers there lacking the publication builders, which shows less than its assertions.
- [x] 15.4 Bind signed webhook deliveries to their endpoint by covering `@target-uri`
      (D10a). Verify by `kit/delivery`'s suite: a receiver verifies a delivery made for
      its endpoint and refuses one made for another (introduction-delivery "A signed
      delivery is sent to another receiver").

      *Done:* `webhook_sink.py` (`kit/delivery` 0.3.0, a minor bump for the wire change; its
      exact pins in the VM and bare-metal storefronts, `kit/delivery-apprise` and `core/buyer`
      moved) signs a delivery with `sign_market_request(..., target_uri=<the configured
      URL>)`: role `seller`, operation `introduction_delivery`, the obligation as its target,
      the body the same JSON an unsigned instance sends; the version 2 header constants are
      gone. Unit (`kit/delivery` `test_builtin_sinks.py`): a receiver verifying with
      `verify_market_request(..., target_uri=<its endpoint>)` accepts a delivery made for
      it, the signer, role, operation and obligation as sent and no audience; one made for
      another host, path or query is refused `invalid_proof`. `make -C kit test-delivery`: 69
      passed. *Outside the plan:* `openspec/specs/introduction-delivery/configuration.md`
      said a signed webhook carries "a v2 marketplace signature"; it now says version 3,
      covering the URL as its target URI.
- [x] 15.5 Prove a typed client's time advance beyond the skew through the core (D8,
      35 F1): a storefront at 1794822300 accepts a version 3 time-set signed with
      `created` and origin at 1794823200, moves, and answers signed at the new instant,
      while another operation 900 s skewed is refused (marketplace-identity "The harness
      advances past the skew", "Another operation arrives skewed"). Verify as an
      application integration test through the storefront client.

      *Done:* application integration, the VM storefront's
      `test_time_controls.py::test_a_time_set_signed_beyond_the_skew_moves_the_storefront_and_nothing_else_is_admitted`:
      the composed storefront at 1794822300 under injected time; the harness, through
      `StorefrontClient` over a transport that installs the storefront's source while the
      storefront handles a request and the caller's before the client reads the answer (two
      processes' clocks in one), signs `set_time(1794823200)` at its own instant 1794823200
      (`created` and origin); it is admitted, the storefront moves, and the answer is signed
      at 1794823200 and verified by the client. A status read signed at the harness's
      1794823200 is then admitted; with the harness's clock at 1794824100, the same read,
      signed 900 s ahead of the storefront, is refused with a signed 401, so the refusal is
      the skew's, and the storefront stays at 1794823200. The VM time-control module: 6
      passed.
- [x] 15.6 Move the end-to-end harness's signing clients to version 3, building any query
      through 5d.3's encoding (D25); `provisioning_test_client.py` moved in 7.7. Verify by `make test-e2e-unit`.

      *Done:* the two raw signers left: the storefront smoke's status probe
      (`tests/smoke/test_storefront_smoke.py`) signs through `storefront_client`'s
      `build_authenticated_request`, `admin_system_status` with no target, addressed to the
      storefront's principal, kept raw since two checks read a degraded 503's body; the VM
      scenarios' registry listing read (`tests/e2e/roles/scenarios/vms/conftest.py`,
      `signed_listing_read_headers`) signs through `registry_client.auth.sign_registry_request`,
      addressed to the configured registry, kept raw since it asserts 200 against 404.
      Neither read carries a query. Every other harness party already signs through its
      typed client. `make test-e2e-unit`: 1334 passed, 1 skipped; it imports both modules and
      calls the listing-read helper, but runs neither read against a stack: the `storefront`
      and `e2e_deal_buyer_cli` scenarios are their proof, once section 16 lands.
- [x] 15.7 Remove version 2 request signing and acceptance from `kit/identity`, and the
      version 2 form of the capture seam. Keep version 2 verification inside the evidence
      verifiers (D9, D12). Confirm no package outside them imports version 2 request code.
      Verify by the `kit/identity` unit suite, a repository search, and `make test`.

      *Done:* `kit/identity` (0.6.0, already bumped by this change) no longer offers
      `sign_request`, `sign_response` (`v2_signing.py` removed), `verify_request`,
      `verify_response`, `classify_replay`, `ReplayCode`, `ReplayResult`,
      `VerificationResult`, `ReplayIdentity`, `ReplayReservation` or `request_hash`;
      `verification.py` keeps rotation verification alone. `RequestEnvelope`,
      `ResponseEnvelope`, `canonical_request_bytes` and `canonical_response_bytes` stay in
      their modules, unexported, for the evidence verifiers; `AuthenticatedRequest`,
      `AuthenticatedResponse` and the version 2 protocol names stay exported, since stored
      receipts and items decode into them. The capture seam takes a record alone:
      `CapturedEnvelope` has no `headers` and `capture_envelope` no `headers=` or version 2
      branch. Consumers: the buyer store's capture keeps records only, its item identity still
      hashing an empty header map so record items keep their IDs; bare metal's acceptance
      capture and lifecycle record writer pass no headers. *Outside the plan:* tests that
      need version 2 messages draw them from new contract fixtures:
      `market_identity.fixtures.messages.build_v2_request` and `build_v2_response`, which
      reproduce the committed version 2 vectors exactly, and
      `market_deal_lifecycle_buyer.fixtures.evidence.build_v2_evidence_item`, an item laid out
      as the buyer store wrote a version 2 capture, since the seam no longer captures one,
      pinned by `tests/unit/vectors/evidence_item_v2.json`, a seller's acceptance and the
      buyer's request captured by the store's version 2 capture at the section's starting
      commit, which the fixture reproduces exactly (`test_evidence_fixture.py`); the kit's own
      tests of version 2 live verification are replaced by field-mutation tests over the
      evidence verifiers. `kit/deal-servicing/examples/first_use.py` signs version 3 and keeps
      the request's record, no headers (run by `test_first_use_examples`).

      Repository search: no package outside `kit/identity` imports a removed name or
      `market_identity.v2_signing`; outside it, version 2 appears only as evidence read
      through the evidence verifiers, the stored receipt and item models, the admission core's
      test sending an old client's request through `build_v2_request` to prove its unsigned
      `unsupported_protocol`, and `core_buyer.run_log`'s `signature_protocol` field (below).
      Unit (`kit/identity`): 526 passed, among them the fixture against the vectors and a test
      that the package exports none of the removed names nor the version 2 frame and unsigned
      envelopes. `kit/deal-lifecycle-buyer` 64,
      `kit/deal-lifecycle` 88, `kit/authenticated-requests` 306, `kit/deal-servicing` 149
      passed; `make test` passed under the pre-commit functional checks (15.8). Tests in
      `core/buyer` and `core/storefront-client` that asserted a captured message's empty
      `headers` lost that assertion with the field. *Left:* `core_buyer.run_log` stamps every run-log event's
      `signature_protocol` with the version 2 request protocol's name and refuses any other on
      read; it is a run-log format marker that 0.4.0 run logs carry, not signing, and changing
      it needs a run-log migration this section does not plan.
- [x] 15.8 Verify the section: the buyer, `kit/deal-lifecycle-buyer`, `kit/delivery`,
      `core/storefront` and `kit/identity` suites; `make test-e2e-unit`; `make test`.
      End-to-end: `e2e_deal_buyer_cli`, `e2e_buy`, `e2e_vm_payment_purchase`,
      `e2e_bare_metal_payment_deal` — evidence once section 16 lands.

      *Done:* `change-workflow run pre-commit`: passed — the relock, then `make validate-local`
      (`check-packaging`, then `make test`, 512 s: among them the VM buyer 348, bare-metal buyer
      88, API-credits buyer 35, `core/buyer` 190, `kit/deal-lifecycle-buyer` 64, `kit/delivery`
      69, `kit/delivery-apprise` 6, `core/storefront` 255, `core/storefront-client` 81,
      `kit/identity` 526, the VM storefront 1169 unit and 672 integration, the bare-metal
      storefront 721, the API-credits storefront 313, `make test-e2e-unit` 1334), then the
      repository's checks (comment hygiene, citations, history wording, version bumps, local
      imports, capability index, guidance) and the strict OpenSpec validation.
      End-to-end: confirmed as planned — `e2e_deal_buyer_cli`, `e2e_buy`,
      `e2e_vm_payment_purchase`, `e2e_bare_metal_payment_deal`, and `storefront` for the smoke
      probe 15.6 moved — evidence once section 16 lands. No evidence is owed by validation:
      nothing here needs a push to produce.

Notes (section 15):

- **Implemented (2026-11-29), round 4's last session, with section 16.** Handoff for the
  round's review and closeout:
  - Version 2 survives only as evidence: `kit/identity` exports the stored models
    (`AuthenticatedRequest`, `AuthenticatedResponse`) and the protocol names for decoding,
    and keeps the frame and unsigned envelopes in its modules for the evidence verifiers. A
    test that needs a version 2 message takes it from `market_identity.fixtures.messages`
    (`build_v2_request`, `build_v2_response`, pinned to the committed vectors), and one that
    needs a version 2 item in a buyer's store from
    `market_deal_lifecycle_buyer.fixtures.evidence` (pinned to
    `kit/deal-lifecycle-buyer/tests/unit/vectors/evidence_item_v2.json`, generated by running
    the section's starting commit's store capture over fixed development keys).
  - `test-before` cannot build a domain package's environment at the round's base from the
    checkout's wheels (pins moved since, e.g. `arkhai-kit-contact-exchange` 0.5.2); naming
    the wheels to rebuild (`TEST_BEFORE_DIST`) or `--at HEAD` is the way, and a test whose
    helpers this section added still fails there at collection.
  - The pre-commit functional checks pin the worktree's tree: an edit made while they run,
    `tasks.md` included, fails them as "the worktree changed".
  - `kit/delivery` is 0.3.0 here, a minor bump over the merge base's 0.2.2; `dev` has since
    taken 0.3.0 for other content, so the merge with `dev` must take the next minor.
  - The fresh-context check found: an undeclared `httpx` in the VM buyer's tests (declared);
    comments framing code by its history (`pricing_record.py`, `canonical.py`'s "nothing
    signs them", the buyer fixture's docstring, a test docstring; rephrased); the buyer item
    fixture unchecked against its producer (now pinned to the vector); the removed-names test
    covering six names (now every removed name); 15.5 not showing its 401 was the skew's (the
    same read is now admitted within the skew first); notes overstating levels (15.3's
    recovered-pricing cases are library integration over the store) and the smoke proof
    (15.6); `make test` unreported (now 15.8); the edited introduction-delivery configuration
    page not in closeout's promotion list (added to 17.9). Recorded rather than fixed: the VM
    buyer's flat test suite, a row in `openspec/changes/README.md`. Declined: `kit/delivery`'s
    webhook tests patch `urllib.request.urlopen`, a name the sink imports; the patch predates
    this section, the sink offers no transport seam, and adding one is outside the plan.
  - Left as found: `core_buyer.run_log`'s `signature_protocol` marker (15.7).

## 16. The cutover proven end to end

Confirms the atomic cutover across the lanes (D9) and that every authority's route
inventory is complete. Touches no production code unless a lane exposes a defect, which
its fix and test land here.

- [x] 16.1 Run `make test` and `make check-packaging` on the whole tree: every
      authority's application-startup tests construct its admission core over its whole
      route table, so an incomplete route inventory fails them (D3). Verify by the
      commands' results, recorded in this task's note.

      *Done:* `change-workflow run pre-commit` on this section's tree, which holds every
      section through 16 (local evidence attempt `20261129T192222.110439Z`, its notes then
      worded as here but for 16.2's level): `make validate-local` ran `check-packaging`,
      passed, then `make test`, passed — `make test-core`, `make test-kits`, `make test-domains`, `make
      test-e2e-unit`, the provisioning, registry, tools and release-tooling suites. Every
      authority's startup and composition tests passed over its whole route table: the
      registry's, provisioning's and the API-credits service's (sections 6 and 7), each
      storefront's route-declaration test and `kit/storefront`'s composition test refusing
      an undeclared route (9.3–9.6), and the lifecycle router's (9.7). Section 15's commit
      passed the same checks on its tree, the same production code as this one.
- [x] 16.2 Confirm the 0.4.0 upgrade path once more. A storefront, provisioning and
      registry database from the `marketplace-v0.4.0` floor fixtures migrate, the replay
      tables gone and the SQLite files compacted. The registry's version 2 publication
      evidence is carried under `publication` and still verifies, and the storefronts'
      lifecycle transport rows are gone. Verify by the migration-chain tests named in
      6.4, 7.10 and 9.22 run together.

      *Done:* the migration-chain tests run together, library integration against real
      SQLite but for the registry file's one case starting its application on an unmigrated
      database: the registry's `test_migrations.py` 23 passed, provisioning's
      `test_migration_chain.py` 13, the VM storefront's 17, the bare-metal storefront's 13,
      the API-credits storefront's 6 — the floor fixtures adopted, the 0.4.0 replay tables
      dropped and each file compacted, the storefronts' lifecycle transport rows gone with
      every other operation row and evidence item kept. The registry's carried version 2
      publication had a placeholder proof, so it showed the evidence carried under
      `publication` but not that it still verifies: it is now a real version 2 publication
      (`build_v2_request`), and after the migration it verifies as the seller's through
      `verify_request_evidence`. On the buyer's side, a version 2 publication served under
      `publication` verifies through the VM buyer's check
      (`test_pricing_record.py::test_a_version_2_publication_the_registry_carried_under_publication_verifies`,
      unit; the VM buyer's pricing tests 25 passed).
- [x] 16.3 Verify the section: the full local suites through the pre-commit functional
      checks.
      End-to-end: every lane's scenarios — `e2e_deal`, `e2e_buy`, `e2e_deal_buyer_cli`,
      `e2e_credits_deal`, `e2e_credits_payment_deal`, `e2e_bare_metal_deal`,
      `e2e_bare_metal_mock_deal`, `e2e_bare_metal_payment_deal`,
      `e2e_vm_payment_deal`, `e2e_vm_payment_purchase`, `e2e_vm_introduction`,
      `e2e_bare_metal_introduction`, `e2e_compute_dynamic_listings`, `registry`,
      `storefront`, `provisioning`, `provisioning_security`, `multi_registry` — the
      first commit on which they are evidence for the change.

      *Done:* the pre-commit functional checks passed on this section's tree (16.1), and the
      repository's checks after them.
      End-to-end: confirmed as planned — every lane's scenarios listed above; this section's
      commit is the first on which they are evidence for the change. No evidence is owed by
      validation: nothing here needs a push to produce.

Notes (section 16):

- **Implemented (2026-11-29), with section 15, closing round 4.** No production code
  changed: the lanes are not run by an implementation session, so no lane exposed a
  defect here. The two test edits strengthen 16.2's proof (the registry's carried version
  2 publication verifying, and the VM buyer reading one under `publication`).
- What comes next is the round's validation, which runs the lanes and so is the first
  end-to-end evidence for the whole cutover, and its implementation review.

## 17. Closeout

- [ ] 17.1 Comment hygiene: run `make check-comment-hygiene`; any finding, or a comment
      the change added naming a review, decision or change, returns the change to
      implementation.
- [ ] 17.2 Import placement: check the imports the change added (`git diff dev...` over
      `*.py`); a local import that should move returns the change to implementation.
- [ ] 17.3 Documentation compliance: re-check D1–D48 against
      `openspec/README.md`, "Documentation placement", and confirm every permanent
      document this closeout writes describes the current state with no wording relative
      to the change.
- [ ] 17.4 Narrative compression: shorten section 1–16 notes to final behaviour,
      validation evidence, deferred work and destinations; move any rationale not in
      `design.md` there first.
- [ ] 17.5 Roadmap currency: in `docs/development/ROADMAP.md`, Goal 6's gap table,
      remove the row "Recorded responses kept for exact retry … are never bounded",
      now closed; the retention disclosure's scope in `contact-exchange-settlement` is
      unchanged and stays accurate. Record the update in the design-promotion record.
- [ ] 17.6 Campaign index currency: set this change's row in `openspec/changes/README.md`
      to `in closeout`, then `archived` as the archive leaves it; archive
      `retain-authenticated-request-outcomes` as superseded
      (`change-workflow openspec archive retain-authenticated-request-outcomes --skip-specs -y`)
      and move its row to "Archived and superseded" with a line naming D18; update the
      "Service-to-service trust and event delivery" graph; run `make check-change-index`.
      Record the update in the design-promotion record.
- [ ] 17.7 Packaging: run `make check-packaging`; `make check-architecture-change
      CHANGE=redesign-authenticated-requests`, which must find no exception or override
      row this change owns; the change touches no `.agents/`, `.claude/` or `.codex/`
      path, so `make check-agent-skills` is not owed.
- [ ] 17.8 End-to-end pipeline: record the pipeline run the latest passing validation
      gathered, its result, and the scenarios of 16.3 with their lanes, from that
      validation's record.
- [ ] 17.9 Promotion: write and complete the design-promotion record in `design.md`:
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
- [ ] 17.10 Guidance placement: read the new `messaging.md`, the `implementation.md`
      sections (the route contract's declaration and "Idempotent operations") and the
      moved `ARCHITECTURE.md` text against the layer test — the
      engineering text names no market concept and holds with neutral examples, the
      repository's instance stays in `ARCHITECTURE.md` and `marketplace-identity` — and
      run `make check-guidance`.
- [ ] 17.11 Documentation citations: run
      `make check-doc-citations CHANGE=redesign-authenticated-requests` and resolve every
      match; then `change-workflow openspec validate redesign-authenticated-requests
      --strict`.
- [ ] 17.12 Archival: `change-workflow openspec archive redesign-authenticated-requests -y`,
      merging the deltas into `marketplace-identity`, `physical-provisioning`,
      `registry-discovery`, `storefront-publication`, `introduction-delivery`,
      `compute-provisioning-contract`, `api-credits`, `deployment-state`,
      `deal-lifecycle`, `site-capacity`, `settlement-servicing` and
      `market-composition`; no `--skip-specs`,
      since no `spec.md` was edited by hand.
