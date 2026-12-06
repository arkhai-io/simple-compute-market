# Tasks

The sections follow the design's implementation cadence (D15): sections 1–4 are its
first round, the contract, the double, the CLI and the lane twin, implemented and
reviewed; sections 4a–4d and 5–6 its second: first the work implementation review 19
and design review 30 returned — the double's handling of a superseded token, the CLI's
warning on a token it cannot store, the reuse probe's revocation, and the harness's
integration level — then the live module. Section 7 is the pause D2 and D15 name before
pre-closeout, receiving and evaluating the coordinator's evidence; section 8 is the
closeout. The plan was amended against the reviewed design after design review 30;
sections 1, 3 and 4 keep their completed tasks, with correction notes naming the
sections that carry what the design changed.

No dependency gates implementation. Nothing here names a hosted host, a private
repository or a private commit: the hosted account service and the hosted web client
are named only as such, and every value a test or profile holds is a public
development value ([`repository-content.md`, "In a public repository"](../../../docs/guidance/engineering/repository-content.md#in-a-public-repository)).

## 1. The account double rotates refresh tokens

Delivers the account service contract's rotation in the double: every refresh grant
issues a new refresh token; a superseded token is accepted within the reuse grace its
fixture states and, past it, refused `invalid_grant` with every token of the session
revoked. Implements D3; requirements "The account service rotates refresh tokens and
the CLI keeps the newest" (`marketplace-identity`, added, the account service's half)
and "The account login runs in the VM lane against the account double"
(`test-compatibility`, added, the double's half). Touches `tools/account-lane-double/`
and, through its in-process use, `core/buyer/tests/integration/`.

- [x] 1.1 Add `refresh_reuse_grace_seconds` to the double's fixture: a whole number of
      seconds, at least 0, in `tools/account-lane-double/fixtures/service.toml` (10, a
      public development value) and read by `account_lane_double.fixture`, which
      refuses a missing, negative or non-integer value naming it (D3, D11). Verify:
      `tools/account-lane-double/tests/unit/test_fixture.py` cases for the value read
      and each refusal.
- [x] 1.2 Rotate in `account_lane_double.service`: the refresh grant issues a new
      refresh token beside the access token, for the same account, resources and
      session, and records the presented token as superseded at the double's instant;
      a superseded token presented no later than its supersession plus the grace is
      answered as a refresh of the session (issuing a new token in turn), and past it
      is refused `invalid_grant` and revokes every refresh token of the session and the
      writeback tokens issued under them (D3). The refresh token controls (expire,
      revoke) and revocation (`POST /revoke`) end rotated tokens of the session too, and
      a code redeemed again revokes the session's current token, not only the first.
      The double's instant is its time source, so lane time moves the grace. Verify:
      unit cases in `tools/account-lane-double/tests/unit/test_service.py` for the
      rotated answer, a superseded token within and past the grace, the session revoked
      on reuse, and the controls and revocation over a rotated session; application
      integration over HTTP in `tests/integration/test_oauth.py` for a refresh's
      answer carrying `refresh_token`, the next refresh with it succeeding, and the
      superseded one refused `invalid_grant` once the double's injected time passes the
      grace.
- [x] 1.3 Keep the contract vectors as they are: they cover the market's own surfaces
      (metadata, writeback, reconciliation), and rotation is the standard refresh
      grant's (RFC 6749, RFC 9700), held by the double's suite and the requirement
      (D3; `marketplace-identity/architecture.md`, "Protocol ownership"). Verify:
      `tests/integration/test_contract_vectors.py` passes unchanged.
- [x] 1.4 Run the buyer CLI's login suites against the rotating double, in process
      (`core/buyer/tests/integration/account_double.py`): login's writeback refresh now
      rotates, so `test_account_login.py` asserts the session holds the token the
      writeback refresh returned, not the sign-in's, which was proven at unit level
      only (D3). Verify: `core/buyer` integration suites pass; the new assertion fails
      on the commit before this section (`change-workflow run test-before`).
- [x] 1.5 Document the rotation, the grace and the revocation on reuse in
      `tools/account-lane-double/README.md`, "What it serves" (the token endpoint) and
      "Controls and time" (the grace on lane time) (D3, D12). Verify: the README states
      the fixture value's name and the `invalid_grant` refusal.
- [x] 1.6 Verification point: `make -C tools/account-lane-double test` (type check;
      unit; application integration over HTTP) and `make -C core/buyer test`
      (integration against the double in process) pass; `change-workflow run
      pre-commit qualify-account-login-against-the-hosted-service` reports no failure.
      End-to-end: `e2e_account_login` (VM lane), whose login now runs the double's
      rotating writeback refresh; its new stages are section 4's.

### Notes

- The account double uses one refresh session for each code or device grant. A
  refresh makes a new current token. An allowed retry can supersede the current
  token without changing the earlier token's grace. Past-grace reuse and
  revocation end the session's writeback tokens, including after refresh expiry.
  The expire and revoke controls still count individual live refresh tokens.
- The published vectors and their assertions are unchanged. The contract-vector
  test's fixture adapter now supplies the required grace setting. The double's
  wheel moves to 0.2.0 for that incompatible fixture change, and the buyer
  integration suite requires that version.
- `make -C tools/account-lane-double test` passed strict mypy and 145 tests
  across unit and HTTP application integration. `make -C core/buyer test` passed
  280 unit and integration tests, including login against the rotating double
  in process. The regression check against the section's starting commit
  with its original account-double wheel failed at the assertion that the
  writeback grant returns a replacement token. A fresh compliance check found
  that reuse after expiry still needs revocation and that the controls' count
  must include superseded tokens still in grace. Both cases are covered and the
  updated diff had no remaining findings.
- The in-process double accepts an explicit fixture, so concurrency tests can
  choose zero grace without changing a global.
- The local gate exposed two existing fixtures that depended on timing. The VM
  storefront's exact-retry test now sets the escrow expiry once for its two
  calls. On the starting commit, advancing the injected time by one second
  reproduced the changed signed-body refusal, and setting the expiry once made
  that test pass under the same clock advance. The harness wait test now joins
  its worker before checking the thread's exit: its earlier assertion saw
  `ended=True` and a successful result while the worker was still exiting.
- End-to-end: `e2e_account_login` (VM lane) exercises the rotating writeback
  refresh as part of login. Section 4 adds the rotation and logout stages.
- Returned to design by implementation review 19 F1. The hosted account
  service refuses a superseded refresh token `invalid_grant` within its reuse
  grace (60 seconds; exactly 60 is still inside) and revokes nothing, and past
  the grace refuses it and revokes the whole session. Its coordinator stated
  this, and the owner routed it to the triage. The double instead accepts a
  superseded token within the grace as a retry. That makes it more lenient
  than its producer, so D3's premise that this was "the strict reading" is
  wrong, and a second lane refresh that reused the first token would pass.
  The owner agreed that the double mirrors the producer: within the grace it
  refuses without revoking, and past the grace it revokes. D3 and the
  `test-compatibility` delta's requirement for the double are revised in
  design. That also decides whether the shared superseded-token probe asserts
  the session's revocation, since a refusal alone no longer shows that the
  grace has passed. Planning then amends this section and section 4.
- Correction (amended plan after design review 30): the reviewed design (D3, D16)
  replaces task 1.2's acceptance of a superseded token within the grace with its
  refusal at any time, nothing revoked within the grace and the session's refresh and
  writeback tokens revoked past it. Section 4a carries the correction, with the
  README's "Deviation from its producer" (D17); 1.2's other work — rotation, the
  session's tokens, the controls and revocation over a rotated session — stands.

## 2. The CLI serializes its refreshes per profile

Delivers the CLI half of the rotation: an exclusive per-profile lock across reading the
session's refresh token, refreshing and storing what the refresh returned, with the
session and the cached certificate read again once the lock is held. Implements D3;
requirement "The account service rotates refresh tokens and the CLI keeps the newest"
(`marketplace-identity`, added, the CLI's half). Touches `core/buyer/src/core_buyer/`
(`profile_service.py`, `account_certificates.py` and `account_login.py`).

- [x] 2.1 Give the profile service a per-profile session lock: an exclusive `flock` on a
      lock file named for the profile's UUID beside the profile store, owner-only, as
      `ProfileRepository._locked` takes the store's own lock, held as a context manager
      and released on every exit (D3). It is not the store's lock, so a refresh holding
      it never blocks another profile's work or the store's own commits. Verify: library
      integration in `core/buyer/tests/integration/test_account_profiles.py` for
      lock file placement, mode and release after an exception, through the OS.
      It also refuses a symlink and a directory writable by other users.
- [x] 2.2 Refresh under the lock in `AccountCertificateSource._refresh`: take the lock,
      read the session and the certificate cache again, answer a cached certificate
      another process stored meanwhile while it has the refresh margin left, and
      otherwise refresh with the token read under the lock and store the rotated token
      and the certificate before releasing it (D3). Login's repeat-login renewal
      (`renew_account_session`) and its writeback refresh store under the same lock.
      Verify: unit cases in `core/buyer/tests/unit/test_account_certificates.py` for
      the re-read answering the other process's certificate and for the token read
      under the lock being the one presented.
- [x] 2.3 Prove two refreshes at once: two certificate sources of one profile, each
      with its own lock descriptor, refreshing concurrently against the double in
      process with rotation and a grace of 0, leave the session holding the newest
      token the double issued, both answer a valid certificate, and the double records
      no reuse (D3; scenario "Two commands refresh at once"). Integration, in
      `core/buyer/tests/integration/test_certificate_cache.py` or a new
      `test_concurrent_refresh.py` beside it. Verify: the test passes, and fails on the
      commit before this section (`change-workflow run test-before`).
- [x] 2.4 Verification point: `make -C core/buyer test` (unit; integration against the
      double in process) and, where 2.1 touched it, the identity kit's suite pass;
      `change-workflow run pre-commit qualify-account-login-against-the-hosted-service`
      reports no failure.
      End-to-end: `e2e_account_login` (VM lane), its refreshes through `market`; the
      concurrent case is the integration test's alone, since no lane stage runs two
      processes at once.

### Notes

- The buyer profile service uses an owner-only lock named for the profile UUID
  beside the store. The store-wide lock cannot protect this operation since
  refresh can write profile metadata while it holds the session lock. The
  identity kit remains unchanged. The buyer package moves to 0.10.1, and the
  bare-metal buyer moves to 0.10.2 with a lower bound on the fixed buyer package.
- Sources reread both the session and the cache under the lock. If there is
  still a live session and another process kept a fresh certificate, the source
  shares it without another request. Repeat writeback, logout and account
  deletion also hold the lock through the session mutation. The repeated
  login rechecks bindings after first writeback, where a concurrent sign-in
  can have created one.
- `make -C core/buyer test` passed 291 unit and integration tests, including
  real filesystem probes and a simultaneous two-caller case against the
  rotating double with zero grace. The latter returned one shared certificate
  and left the issuer's replacement token in the local store. Against the
  section's starting tree, the same case made two issuer requests and failed
  its one-refresh assertion. Fresh compliance checks led to the final lock
  path, ownership checks, deletion and repeat-login protection, bounded
  concurrency probes, and wire probes that check the lock during rotation,
  writeback and revocation.
- End-to-end: `e2e_account_login` (VM lane) uses the serialized refresh. The
  concurrent case is exercised by the buyer integration suite only.

## 3. The shared login assertion, the harness browser and the lane's account settings

Delivers what both modules share below their stages: the login assertion, the browser
command the code grant's step runs through, and the `ACCOUNT` settings the lane states.
Implements D1 (the certificate's comparison), D6 (the browser command), D10 (the shared
assertion), D11 (the lane's settings); requirement "The account login runs in the VM
lane against the account double" (`test-compatibility`, added). Touches
`e2e-tests/tests/e2e/roles/helpers/producer_assertions.py`, the harness browser command
in the `e2e-tests` package, `e2e-tests/config/config-vms-lane.yml`, and
`e2e-tests/tests/unit/`.

- [x] 3.1 Add the shared login assertion to `producer_assertions.py`, stating which
      fields it compares exactly, by relation and not at all, as its neighbours do
      (D1, D10): the account-bound profile bound to the configured issuer and the
      subject, its key's principal the profile's primary; the certificate's `typ`
      `at+jwt`, `alg` `EdDSA`, `iss` the configured issuer, `aud` `urn:arkhai:market`
      and `sub` the subject, exactly; `cnf.jkt` the written-back key's thumbprint
      (`market_identity.accounts.account_thumbprint`) and `exp − iat` 1800, by
      relation; `kid`, `jti` and `client_id` ignored; and the certificate verifying
      with `verify_account_certificate` against the issuer entry at the harness's
      instant. A different value fails naming the field and both values. Verify: unit
      cases in `e2e-tests/tests/unit/test_producer_assertions.py` — the assertion holds
      on a certificate the double's fixture key signs; each exact field altered, a
      thumbprint of another key, an `exp − iat` of 1200, and a certificate no pinned key
      verifies each fail naming the field and both values.
- [x] 3.2 Add the harness browser command (D6): an executable in the `e2e-tests`
      package that `BROWSER` names as `<command> %s`, which requests the URL and follows
      its redirects, trusting the CA bundle the run names or the system roots, until a
      redirect names an IP loopback URI, which it requests once and exits 0; any other
      answer, a redirect loop past ten, or no loopback redirect exits non-zero naming
      the last URL's origin and status, never its query. Verify: unit cases in
      `e2e-tests/tests/unit/` against a local stand-in redirecting to a loopback
      listener the test runs, and for each failure.
- [x] 3.3 State the lane's account settings in `config-vms-lane.yml`'s `account`
      section (D11): `refresh_reuse_grace_seconds`, restating the double's fixture, and
      `issuer_entry`, restating `dev-env/registry/config-account-lane.env`'s
      `REGISTRY_ACCOUNT_ISSUERS` entry; and hold every value the section restates —
      issuer, client, grace, issuer entry — to the fixture and the registry profile in a
      new unit test, `test_account_lane_settings`, in `e2e-tests/tests/unit/`, which the section's
      comment has claimed and no test held. Verify: the test passes, and fails naming
      the value when either side is altered.
- [x] 3.4 Verification point: `make -C e2e-tests test-unit` (unit) passes;
      `change-workflow run pre-commit qualify-account-login-against-the-hosted-service`
      reports no failure.
      End-to-end: none yet; section 4's `e2e_account_login` stages use all three.
- [x] 3.5 (Moved to section 4d.) Give the harness package an integration level (implementation review 19
      F2, the owner's disposition): an `integration/` directory beside `e2e-tests/tests/unit/` for tests of the
      harness's own helpers across a real boundary, with no stack; a
      `test-integration` target in `e2e-tests/Makefile`, run wherever the repository
      runs the harness's unit tests (the root `Makefile`'s `test-e2e-unit` step and
      the local validation that calls it); and the level named in
      `docs/guidance/repository/test-placement.md`, "Test file layout", and
      `docs/development/TESTING.md`, "Four-Level Hierarchy". Move the real
      loopback HTTP and TLS cases of `e2e-tests/tests/unit/test_account_browser.py`
      there, keeping in `unit/` only cases that run without a socket. Verify: the
      moved tests pass under `make -C e2e-tests test-integration`; `make -C
      e2e-tests test-unit` collects none of them; the root target runs both.

### Notes

- The shared assertion compares the profile, exact claims and their relations
  and verifies the certificate using the registry verifier and pinned issuer.
  Its tests use the identity kit's signing fixture and prove that disagreements
  report the field and values instead of disclosing the compact certificate.
- The browser entry point sends the HTTPS issuer request using the runner's
  proxy environment and reaches the CLI's IP loopback directly. It bounds
  both skipping redirects and network calls. The shipped harness wheel moves
  to 0.4.0 for the new command.
- `make -C e2e-tests test-unit` passed 1,636 tests with one skip in preparation.
  Final focused checks passed 60 tests, including signed-claim comparisons,
  custom CA trust, direct loopback callbacks, proxy routing, error redaction
  and both sources of lane-setting drift. Local network stand-ins prove
  the browser's HTTP exchanges and TLS configuration. Fresh compliance
  checks led to the shared signing fixture, explicit profile mismatch cases,
  proxy isolation and exercised CA trust.
- End-to-end: Section 4 adds these helpers to `e2e_account_login` in the VM
  lane. This section alone exercises them only within the harness suite.

## 4. The lane twin's shared stages: code grant, rotation, device grant and logout

Delivers `e2e_account_login` restructured onto shared stages: a code-grant login whose
session carries rotation and the superseded-token probe, then a device-grant login
opening a fresh session, the lane's own registry reads, and logout on the device-grant
session. Implements D1 (reading the actual grant certificate), D3 (the rotation
stages and their order), D6, D8, D10. Requirements "Login writes the account key into
an account-bound profile" (`marketplace-identity`, modified) and "The account login
runs in the VM lane against the account double" (`test-compatibility`, added).
Touches the buyer CLI and its integration tests in `core/buyer/`,
a new stage module, `account_login_stages`, in `e2e-tests/tests/e2e/roles/helpers/`,
`e2e-tests/tests/e2e/roles/scenarios/vms/test_account_login.py`, and
`e2e-tests/pyproject.toml`.

- [x] 4.1 After reconciliation and session storage, cache the exact sign-in grant's
      market certificate in the existing owner-only XDG cache under the profile's
      session lock (D1, D3, D6). Take the lock before publishing the profile on first
      login. A cache write failure leaves the login successful. Keep certificate
      bytes out of CLI output and profile metadata. Verify: buyer integration cases
      for the exact certificate from both grants, the owner-only mode, the lock at
      first profile publication, a refused login, a failed cache write, and logout
      deletion. The concurrent-refresh fixture clears the login cache before
      exercising rotation.
- [x] 4.2 Create the shared stage module `account_login_stages.py` beside the other
      stage helpers, its bodies touching no double control (D10; `test-doubles.md`,
      "Shared stages never depend on a double"): the code-grant login, running `market
      login` with `BROWSER` naming 3.2's command; the device-grant login, running
      `market login --device`, reading and logging the user code before waiting for
      the CLI within a bound. Between those steps the lane approves through its own
      control, while the live deployment approves independently (D4).
      Each login starts without a cached certificate
      and applies 3.1's assertion to the certificate that login cached. Add the
      rotation stages, refreshing in the harness's process through the CLI's own
      `AccountCertificateSource` pointed at the buyer's home (D10), clearing the
      disposable cache before each refresh. Show a refresh storing a
      new token, the next refresh succeeding with it — and the superseded-token probe,
      reaching the `iat` of the certificate the rotating refresh issued plus the grace
      plus one second through `LaneTime.reach(..., recorded_by_authority=True)` and
      presenting the superseded token through `AccountServiceClient.access_token`,
      refused `invalid_grant` (D3); and logout, copying the session's stored token,
      running `market logout`, asserting exit 0, a `null` session, the key and binding
      kept, and the copied token refused `invalid_grant` through the same client (D8).
      Each stage logs the identifiers it reads — the subject, the principal, each
      token's fingerprint, never a token. Verify: unit cases in `e2e-tests/tests/unit/`
      for the pure parts — the instant computed from a certificate's `iat` and the
      grace, and the fingerprint logged in place of a token.
- [x] 4.3 Restructure `test_account_login.py` onto the stages, in D3's order: the
      double programs a fresh account and the registry's descriptor lists its issuer
      (lane-only); the code-grant login; rotation and the superseded-token probe on its
      session; the device-grant login, approving through `approve_device` in a stage of
      the lane's alone, and its assertion that the session's token is replaced while
      profile metadata and the key are unchanged; the
      lane's registry reads with the broken certificate refused (lane-only, as today);
      logout on the device-grant session (D3, D6, D8, D10). Its docstring states the
      stages and which are the lane's alone. Verify: the module collects under
      `e2e_account_login`, and `make -C e2e-tests test-e2e-vm` passes it.
- [x] 4.4 Correct the `e2e_account_login` marker's description in
      `e2e-tests/pyproject.toml`, which names the code grant alone and no rotation or
      logout, to the stages 4.3 runs. Verify: the description names both grants,
      rotation and logout.
- [x] 4.5 Verification point: `make -C core/buyer test` (unit and integration against
      the double in process), `make -C e2e-tests test-unit` (unit), and `make -C
      e2e-tests test-e2e-vm` (system, the VM lane) pass.
      `change-workflow run pre-commit qualify-account-login-against-the-hosted-service`
      reports no failure.
      End-to-end: `e2e_account_login` (VM lane).

### Notes

- Successful login keeps its exact sign-in certificate in the owner-only XDG
  cache after reconciliation and session storage, under the same session lock.
  The profile and key remain unchanged on repeat login. The CLI does not print
  the certificate. Both grant responses are checked against the cached bytes.
  An unusable cache leaves a login that can refresh in memory and still remove
  its token on logout. The buyer suite passed 294 unit and integration tests.
- The device stage clears the prior disposable certificate before launching the
  grant, and the rotation stages clear it before each forced refresh. They
  prove stored replacement tokens, verified certificate issue time, and
  invalid_grant on reuse after grace. Separate device login and logout show a
  fresh session and revocation of the token actually held at logout.
- The harness suite passed 1,640 tests with one skip during preparation.
  The isolated VM Compose lane collected and passed all 12
  `e2e_account_login` tests against the account double and registry. Its runner
  used the candidate's wheelhouse digest. The last rerun kept the same
  service and runner images and mounted the corrected test scenario. The VM
  plugin presents listings as a human view, while a fan-in can still exit
  successfully after a registry refusal. The lane checks for that error
  explicitly and exercises the authenticated refusal for a broken signature.
- End-to-end: `e2e_account_login` (VM lane). The account scenario uses mock
  provisioning and proves no hosted account-service behavior.
- Correction (amended plan after design review 30): the reviewed design (D3, D11)
  has the superseded-token probe of 4.2 also present the session's current token and
  assert it refused, the session revoked, and reach the instant past the grace plus
  the clock bound `ACCOUNT.CLOCK_BOUND_SECONDS`. Section 4c carries the correction;
  4.2's other stages stand.

## 4a. The account double mirrors the hosted service's handling of a superseded token

Delivers the double's refusal of a superseded refresh token at any time, with nothing
revoked within the grace and the session's refresh and writeback tokens revoked past it,
and the double's stated basis. Amended plan after implementation review 19 and design
review 30: it corrects section 1's task 1.2, whose acceptance of a superseded token
within the grace the reviewed design superseded. Implements D3 (the contract's
refusal and revocation), D16, D17 (the README's half); requirements "The account
service rotates refresh tokens and the CLI keeps the newest" (`marketplace-identity`,
added, the account service's half: scenarios "A superseded token is presented within the
grace" and "… after the grace") and "The account login runs in the VM lane against the
account double" (`test-compatibility`, added, the double's half). Touches
`tools/account-lane-double/` (`src/account_lane_double/service.py`,
`fixtures/service.toml`, `README.md`, `pyproject.toml`, its unit and integration tests)
and `core/buyer/tests/integration/` with the buyer's test dependency on the double.

- [x] 4a.1 Refuse a superseded token in `account_lane_double.service` (D16): the refresh
      grant answers `400 invalid_grant` for a superseded token at any instant. Within
      the grace — no later than its supersession plus the fixture's
      `refresh_reuse_grace_seconds`, the end included — it changes nothing; past it, it
      revokes the session's refresh token and the writeback access tokens issued under
      it, as `_end(..., revoke=True)` does, and no market certificate, which the double
      does not track (D3). No refresh is accepted on a superseded token, so the "accepted
      retry" path in `_grant` goes and a token's `superseded_at` is set once, when a
      refresh replaces it. `end_refresh_tokens` ends each live session's current token
      and answers how many it ended; a superseded token is never counted. Verify: unit
      cases in `tools/account-lane-double/tests/unit/test_service.py` replacing
      `test_retry_during_the_grace_rotates_without_extending_it` and the counts at its
      lines 224 and 250 — a superseded token refused within the grace and at its exact
      end with the session's current token still refreshing; refused past it with the
      current token then refused and the writeback token refused `invalid_token`; the
      controls counting current tokens only; and application integration over HTTP in
      `tests/integration/test_oauth.py` — a superseded token refused `invalid_grant`
      before the double's injected time passes the grace, the current one refreshing
      after it; and past the grace the superseded token refused and then the current
      one refused.
      Done: unit (`test_service.py`) — a superseded token refused at once and at the
      grace's exact end with the writeback token still accepted and the current token
      refreshing; past the grace refused, then the current token refused and the
      writeback token `invalid_token`, and, after the control expired the session,
      the writeback token refused `invalid_token` once the superseded token is
      reused; the controls counting each session's current token (2 over two
      sessions, then 0). The test helper `writeback_token` now answers the rotated
      current token, which `test_revoking_a_writeback_token_ends_it_alone` refreshes.
      Application integration over HTTP (`test_oauth.py`) as planned; the controls'
      HTTP case in `test_controls.py` now counts 1 for a rotated session.
      `change-workflow run test-before` against the round's base: the refusal within
      the grace (both offsets) and the current-token count fail at their assertions
      in `test_service.py`, and the within-grace refusal in `test_oauth.py` fails
      (`DID NOT RAISE`).
- [x] 4a.2 Correct the fixture's comment in `fixtures/service.toml` (the grace is how
      long a superseded token's reuse revokes nothing, not how long it is accepted), and
      version the double for its changed behaviour as
      [`package-versions.md`](../../../docs/guidance/repository/package-versions.md)
      asks, with the buyer integration suite's requirement on it following (D16).
      Verify: `make check-packaging` passes.
      Done: the comment now says a superseded token is refused at any time and its
      reuse within the grace revokes nothing. No new version: the double is already at
      0.2.0 against `dev`'s 0.1.0 from section 1, and `make check-version-bumps` allows
      one step per change, so the buyer's `account-lane-double>=0.2.0` stands. `make
      check-packaging` and `make check-version-bumps` pass.
- [x] 4a.3 Re-run the buyer CLI's suites against the corrected double in process: the
      local-logout case in `core/buyer/tests/integration/test_account_login.py` (its
      lines 609–612) expects `ended == 1` and its comment says the issuer holds only
      the writeback refresh's current token; the concurrent-refresh case in
      `test_certificate_cache.py` passes unchanged, its grace of 0 now revoking on any
      reuse (D3, D16). Verify: `make -C core/buyer test` (unit; integration against the
      double in process) passes.
      Done: the local-logout case expects `ended == 1`; the concurrent-refresh case
      is unchanged. `make -C core/buyer test` passed 294 (unit; library and
      application integration against the rebuilt double wheel in process).
- [x] 4a.4 Document the double in `tools/account-lane-double/README.md` (D16, D17):
      "What it serves" — the token endpoint refusing a superseded token at any time,
      revoking nothing within the grace and the session's refresh and writeback tokens
      past it, a certificate already issued lasting its thirty minutes; "Controls and
      time" — the refresh token controls ending each session's current token, and the
      grace's meaning; "Deviation from its producer" — the double mirrors the account
      service contract, and, where the contract leaves the service a choice the hosted
      account service has made, such as its handling of a superseded token within its
      grace, that service's choice, naming no private repository and not the hosted
      service's grace. Verify: the README states each; the public-content checks in
      `change-workflow run pre-commit` pass.
      Done: as planned; the fixture section is unchanged.
- [x] 4a.5 Verification point: `make -C tools/account-lane-double test` (type check;
      unit; application integration over HTTP) and `make -C core/buyer test` (unit;
      library and integration against the double in process) pass; `change-workflow
      run pre-commit qualify-account-login-against-the-hosted-service` reports no
      failure.
      End-to-end: `e2e_account_login` (VM lane), whose second rotation stage now fails
      on a refresh made with a superseded token; its probe of the revocation is section
      4c's.
      Done: `make -C tools/account-lane-double test` passed (mypy strict; 148 unit and
      HTTP application integration); `make -C core/buyer test` passed 294;
      `change-workflow run pre-commit` passed (`make lock`, `validate-local` with
      `check-packaging` and `make test`, the workflow's checks and `check-repository`).
      End-to-end confirmed: `e2e_account_login` (VM lane); the lane did not run in
      this session.

### Notes

- The double refuses a superseded token before any other check, so a superseded
  token of an expired session still revokes past the grace. Only the current token
  refreshes, so `_grant` sets `superseded_at` once. `end_refresh_tokens` counts
  live sessions, each holding exactly one current token.
- Outside the plan: `account_lane_double.fixture`'s field comment for the grace
  said a superseded token "may still be used"; it now matches the fixture's.
- For closeout's promotion (8.9, D17): `docs/development/TESTING.md`, "The VM
  lane's account service", still says no producer exists to mirror and that the
  README states that deviation, as `lane-doubles.md` does; the README now names the
  hosted account service as the producer, so both sentences are rewritten there.
- End-to-end: `e2e_account_login` (VM lane) runs the corrected double: its second
  rotation stage presents the stored replacement, which the double refreshes only
  if it is current. Section 4c adds the probe's revocation.

## 4b. The CLI's warning when a rotated refresh token cannot be stored

Delivers the CLI's handling of a refresh whose replacement token cannot be stored: the
command still sends the certificate, and the warning says the session was not kept and
`market login` is needed. Implements D3 (design review 30 F3); requirement "The account
service rotates refresh tokens and the CLI keeps the newest" (`marketplace-identity`,
added, scenario "A rotated token cannot be stored"). Touches
`core/buyer/src/core_buyer/account_certificates.py` and
`core/buyer/tests/unit/test_account_certificates.py`.

- [x] 4b.1 Reword the warning in `AccountCertificateSource._refresh_session` (its lines
      157–166), today to run `market login` "if later commands send no account
      certificate": it names the issuer and says that the refreshed session was not kept
      and `market login` is needed. The command still sends the certificate the refresh
      returned, and nothing else in the source changes (D3). Verify: unit cases in
      `test_account_certificates.py` —
      `test_a_rotated_refresh_token_that_cannot_be_kept_warns_and_the_certificate_is_sent`
      asserts the issuer, that the session was not kept, and `market login`, for both
      store failures, and the certificate sent.
      Done: the warning reads "the refreshed session for <issuer> was not kept
      (<reason>); `market login` is needed", with a comment saying why the session is
      lost whatever the command does. Unit: the named case asserts the issuer in that
      sentence and "`market login` is needed", and the certificate sent, for each
      store failure the source catches: a `CredentialProviderError` (the keyring or
      secret file refusing the write), a `ProfileServiceError` and a
      `ProfileStoreError`; against the round's base each case fails at the warning's
      assertion (`change-workflow run test-before`). The buyer's version stays 0.10.1,
      this change's one step from `dev`'s 0.10.0.
- [x] 4b.2 Verification point: `make -C core/buyer test` (unit; integration) passes;
      `change-workflow run pre-commit qualify-account-login-against-the-hosted-service`
      reports no failure.
      End-to-end: none; no lane stage makes the session store fail, and the unit case
      proves the behaviour at the lowest level that can.
      Done: `make -C core/buyer test` passed 295 (unit; library and application
      integration); `change-workflow run pre-commit` passed (`make lock`,
      `validate-local` with `check-packaging` and `make test`, the workflow's checks and
      `check-repository`). End-to-end confirmed: none.

### Notes

- The change's index row is now `in implementation`.
- The fresh-context check found the store's own failure, `CredentialProviderError`
  from the keyring or secret file, untested; it is the third case of the unit test.

## 4c. The reuse probe observes the session's revocation past the clock bound

Delivers the shared reuse probe as the reviewed design states it: past the grace and the
clock bound, the superseded token and then the session's current token refused. Amended
plan after design review 30: it corrects section 4's task 4.2, whose probe observed only
the superseded token and waited no clock bound. Implements D3 (the probe, its instant and
the clock bound), D11 (`CLOCK_BOUND_SECONDS`, the lane's 0); requirements "A run uses one
time source throughout" (`test-compatibility`, modified, scenario "The issuer records the
instant from which the reuse grace runs") and "The account login runs in the VM lane
against the account double" (`test-compatibility`, added, scenarios "The lane rotates on
one session and logs out on another" and "A second refresh presents the superseded
token"). Touches `e2e-tests/tests/e2e/roles/helpers/account_login_stages.py`,
`e2e-tests/tests/e2e/roles/scenarios/vms/test_account_login.py`,
`e2e-tests/config/config-vms-lane.yml`, `e2e-tests/pyproject.toml` and
`e2e-tests/tests/unit/`.

- [x] 4c.1 Give the stages the clock bound (D3, D11): `AccountLoginStages` takes a
      `clock_bound_seconds`, and `grace_end` returns the certificate's `iat` plus the
      grace plus the clock bound plus one second. The lane states
      `clock_bound_seconds: 0` in `config-vms-lane.yml`'s `account` section, with a
      comment that the double runs on lane time, and the lane's `account_stages`
      fixture reads `ACCOUNT.CLOCK_BOUND_SECONDS`, failing on a missing, negative or
      non-integer value naming it, as it reads the grace. Verify: unit cases in
      `e2e-tests/tests/unit/` for `grace_end` with a nonzero bound, and in
      `test_account_lane_settings` for the lane's bound being 0.
      Done: `grace_end(issued_at, grace, clock_bound)`, and a shared
      `whole_seconds(name, value)` refusing a missing, negative or non-integer value
      (a bool among them) naming the setting, which the lane's fixture now uses for the
      grace and the bound alike, failing the module with its message; section 5.2's
      live settings can read the bound through it. Unit
      (`test_account_login_stages.py`): `grace_end` with bounds 0 and 5, and
      `whole_seconds`' value and each refusal; `test_the_lane_clock_bound_is_zero` in
      `test_account_lane_settings.py`.
- [x] 4c.2 Probe the revocation in `prove_reuse_refused` (D3): having reached the
      instant, present the superseded token through `AccountServiceClient.access_token`
      and assert `invalid_grant`; then read the session's current token from the
      profile — the one the second rotation stored — present it the same way, and assert
      `invalid_grant`, failing naming the session as not revoked when it is answered.
      The superseded token is always presented first. Each token is logged by its
      fingerprint. The stage's signature is unchanged for its callers, the lane's stage
      02c and the live module's. Verify: unit cases in `e2e-tests/tests/unit/` over the
      stage with a stand-in client — the order of presentation, and a current token
      answered failing naming the session.
      Done: the stages take `profiles` and `client` through the constructor,
      defaulting to the buyer home's profile service and `AccountServiceClient`, and
      the rotation stage refreshes through the same client factory. Unit, over a
      stand-in profile service, client and clock: the clock reached at `iat` + 60 + 5
      + 1, then the superseded token and then the current token presented; a current
      token answered fails "did not revoke the session"; a superseded token answered
      fails before the current one is presented; a current token refused with
      another error fails naming it; a session still holding the superseded token
      fails before the second presentation, whose refusal would show nothing; and an
      issuer failing without an OAuth refusal, at the metadata read or the refresh,
      fails the stage without the client's message, which names the issuer's URL (the
      unit case fails the metadata read). `change-workflow run test-before` against the
      round's base fails at collection, on importing `whole_seconds`, which only this
      section adds, so it shows the module is new rather than each case failing; the
      lane's stage 02c is the probe's evidence beside it.
- [x] 4c.3 Update `test_account_login.py`'s docstring and stage 02c's name, and the
      `e2e_account_login` marker's description in `e2e-tests/pyproject.toml`, to the
      probe's revocation (D3). Verify: the module collects under `e2e_account_login`
      and the description names the revocation.
      Done: stage 02c is `test_02c_reuse_past_the_grace_is_refused_and_revokes_the_session`;
      the docstring also names which stages are the lane's alone. The module collects
      its 12 tests under `-m e2e_account_login`.
- [x] 4c.4 Verification point: `make -C e2e-tests test-unit` (unit) and `make -C
      e2e-tests test-e2e-vm` (system, the VM lane) pass; `change-workflow run
      pre-commit qualify-account-login-against-the-hosted-service` reports no failure.
      End-to-end: `e2e_account_login` (VM lane).
      Done: `make -C e2e-tests test-unit` passed (1,649 and one skip before the review
      fixes, and again in the pre-commit hook's `make test` on the final tree). System, the VM lane: the stack built
      from this tree by `make -C e2e-tests test-e2e-vm PROVISIONING_MODE=mock
      E2E_MODULE=e2e_account_login IMAGE_SUFFIX=-qalogin` under the project
      `qalogin-4c`, then, since the lane's Compose files and the runner name the bare
      tags for the doubles, the chain and the runner, brought up with an override
      naming the `-qalogin` images and run through `make -C e2e-tests
      test-buyer-machine IMAGE_TAG=e2e-tests-qalogin BUYER_MODULE=e2e_account_login`
      with the review fixes mounted: 12 passed. Stage 02c presented the code grant's
      token and then the second rotation's, by fingerprint. The stack was taken down.
      `change-workflow run pre-commit` passed.

### Notes

- The stages take their profile service and account service client through the
  constructor; the lane passes neither, and the live module need not either.
- `whole_seconds` is the shared reader for a setting of whole seconds; section 5.2
  reads `ACCOUNT.CLOCK_BOUND_SECONDS` and the grace through it.
- Running the VM lane in isolation: `test-e2e-vm` with `IMAGE_SUFFIX` builds
  suffixed images but brings the stack up with the bare tags `compose.vms-lane.yml`,
  `compose.payments-double.yml` and `compose.dev.yml` name, which another checkout
  may own; a Compose override naming the suffixed images and `test-buyer-machine`
  with `IMAGE_TAG` run the module on this change's images alone.
- End-to-end confirmed: `e2e_account_login` (VM lane), stage 02c.

## 4d. The harness package has an integration level

Delivers the `e2e-tests` package's integration level, run wherever its unit tests run,
and moves the harness browser's real-server tests to it. Carries section 3's task 3.5.
Implements D18 (implementation review 19 F2); repository obligations
[`test-levels.md`](../../../docs/guidance/engineering/test-levels.md) and
[`test-targets.md`, "CI runs `make test`'s targets"](../../../docs/guidance/repository/test-targets.md#ci-runs-make-tests-targets).
Touches `e2e-tests/Makefile`, the root `Makefile`, a new `integration/` directory
beside `e2e-tests/tests/unit/`, `e2e-tests/tests/unit/test_account_browser.py`,
`docs/guidance/repository/test-placement.md` and `docs/development/TESTING.md`.

- [x] 4d.1 Add the level (D18): an `integration/` directory beside `e2e-tests/tests/unit/`
      for tests of the harness's own helpers across a real boundary, with no stack; a
      `test-integration` target in `e2e-tests/Makefile`, beside `test-unit`; and the
      root `Makefile`'s `test-e2e-unit` running both, so `make test` and the Tests
      workflow's `test-e2e-unit` job run it with no workflow change
      (`scripts/tests/test_tests_workflow.py` holds the matrix to `make test`'s
      targets). Verify: `make test-e2e-unit` runs both levels;
      `scripts/tests/test_tests_workflow.py` passes through `make test-release-tooling
      TESTS=scripts/tests/test_tests_workflow.py`.
      Done: `e2e-tests/tests/integration/` (a package, as `unit/` is) and the
      `test-integration` target beside `test-unit`, sharing its `reinit`; the root
      `test-e2e-unit` runs `test-unit test-integration`, with a comment naming both
      levels. `make test-e2e-unit` passed 1,647 unit tests with one skip, then 8
      integration tests; `make test-release-tooling TESTS=scripts/tests/test_tests_workflow.py`
      passed 3.
- [x] 4d.2 Move the cases of `test_account_browser.py` that bind a real loopback socket or
      drive `httpx` through a real HTTP or TLS server to the integration level, keeping in
      `unit/` only cases that run without a socket (D18). Verify: the moved tests pass
      under `make -C e2e-tests test-integration`; `make -C e2e-tests test-unit` collects
      none of them.
      Done: `git mv` to `tests/integration/test_account_browser.py`, keeping the six
      cases (eight with parameters) that start loopback HTTP or TLS servers; a new
      `tests/unit/test_account_browser.py` keeps the two over `httpx.MockTransport`,
      the redirect bound and a transport error's redaction; the fixture ignoring an
      ambient proxy stays with the servers, since httpx reads no proxy variable for a
      client given a transport. The servers now poll every 10 ms, so each stops at
      once. `make test-e2e-unit` ran `pytest tests/unit`, as `test-unit` does, and
      `pytest tests/integration`, as `test-integration` does; `pytest tests/unit
      --collect-only` lists only the two kept browser cases.
- [x] 4d.3 Name the level in `docs/guidance/repository/test-placement.md`, "Test file
      layout" (the `e2e-tests` package split into `unit/`, `integration/`, `smoke/` and
      `e2e/`), and `docs/development/TESTING.md`, "Four-Level Hierarchy" (D18). Verify:
      `make check-guidance` and `make check-doc-citations
      CHANGE=qualify-account-login-against-the-hosted-service` pass.
      Done: as planned, both pass. Outside the plan: the validation runbook's harness
      test commands gain `pytest tests/integration/`.
- [x] 4d.4 Verification point: `make -C e2e-tests test-unit` (unit) and `make -C
      e2e-tests test-integration` (integration, real loopback servers) pass, and `make
      test-e2e-unit` runs both; `change-workflow run pre-commit
      qualify-account-login-against-the-hosted-service` reports no failure.
      End-to-end: none; the level holds the harness's own helper tests, which no
      deployed scenario exercises beyond section 4's use of the browser command.
      Done: `make test-e2e-unit` passed both levels (above);
      `change-workflow run pre-commit` passed, its `make test` running `cd e2e-tests &&
      make test-unit test-integration`, the integration level 8 passed. End-to-end
      confirmed: none.

### Notes

- Two modules named `test_account_browser.py` sit in `unit/` and `integration/`;
  both directories are packages, so pytest imports them apart.
- The Tests workflow needed no edit: its `test-e2e-unit` job runs the root target.
- End-to-end: none.

## 5. The web client's evidence and the live run's settings

Replanned against the reviewed design after design review 30: 5.2 reads the clock bound.

Delivers the parts of the live module a unit test can prove: reading and verifying the
web client's evidence file, and the module's `ACCOUNT` and `LIVE` settings with their
skips and failures. Implements D5, D11; requirement "The account login is verified live
against a prepared topology" (`test-compatibility`, added). Touches
`e2e-tests/tests/e2e/roles/helpers/` (a web-client evidence helper and
`live_verification.py`) and `e2e-tests/tests/unit/`.

- [x] 5.1 Add the web-client evidence helper (D5): it reads the file
      `ACCOUNT.WEB_CLIENT_EVIDENCE` names, refusing a missing or unreadable file, or a
      `format` other than `arkhai.e2e.web-client-request.v1`, as a blocked skip naming
      the requirement; verifies the request with `verify_request_evidence`, trusting
      exactly the CLI's written-back principal, expecting role `buyer`, and requiring
      its record to carry no `account`; and verifies the answer with
      `verify_response_evidence`, trusting exactly `ACCOUNT.WEB_CLIENT_AUTHORITY`, which
      must be among the request's audience, requiring a 2xx status and the request's
      request ID, method and operation. Any other disagreement fails naming it. Verify:
      unit cases in `e2e-tests/tests/unit/` over records the test signs with the
      identity kit — one passing file; a request signed by another key; one carrying an
      `account`; an answer signed by another authority, an authority not in the
      audience, a non-2xx status, another request ID; and each skip.
      Done: `tests/e2e/roles/helpers/web_client_evidence.py`,
      `read_web_client_evidence` (the skips; no file named is a skip too) and
      `verify_web_client_evidence`. Each record is parsed as the kit's version 3
      `RequestRecord` or `ResponseRecord`, so a record naming another protocol or
      missing a field fails naming the field, and a body that is not base64 fails;
      the answer's method is read from its signed record, since the kit's
      `ResponseEvidence` carries none. Unit (`test_web_client_evidence.py`, 24 cases,
      records signed with the kit's `sign_market_request` and `sign_market_response`):
      as planned, plus a request of another role, an altered request, an answer to
      another method or operation, a request or response record naming version 2's
      protocol, a record missing its proof, a request or response body that is not
      base64, a file that is not UTF-8, and no file named.
- [x] 5.2 Read the live module's settings (D11): `ACCOUNT` `ISSUER`, `CLIENT_ID`,
      `SUBJECT`, `REFRESH_REUSE_GRACE_SECONDS`, `CLOCK_BOUND_SECONDS` (a whole number of
      seconds, at least 0, as section 4c's lane fixture reads it), `ISSUER_ENTRY` (parsed with the
      identity kit's `AccountIssuer`), `WEB_CLIENT_EVIDENCE`, `WEB_CLIENT_AUTHORITY`
      and an optional `PROXY_URL`, reached as `MEDIATION.PROXY_URL` is; a live run
      setting `CA_BUNDLE_PATH` or `CONTROL_TOKEN` fails naming it, since the module
      trusts the system roots and calls no control; and the module's provenance in
      `live_verification.py` — `SOURCE_REVISION`, `TARGET_ALIAS`,
      `ACCOUNT_SERVICE_REVISION`, `WEB_CLIENT_REVISION` — each missing one a blocked
      skip naming it, without the payments modules' `PAYMENTS_REVISION`. A missing
      required setting fails naming it. Verify: unit cases in
      `e2e-tests/tests/unit/test_live_verification.py` and beside it for each skip and
      failure.
      Done: in `live_verification.py`, `account_live_settings` (`AccountLiveSettings`)
      and `account_provenance` (`AccountProvenance`), the latter sharing the payments
      modules' provenance skip, which no longer asks a payments revision of it. The
      grace and the clock bound are read through section 4c's `whole_seconds`;
      `ISSUER_ENTRY` is a mapping or, from an environment variable, its JSON, and must
      name `ISSUER`; `SUBJECT` must be a UUID; `WEB_CLIENT_AUTHORITY` a complete
      principal. An unset `WEB_CLIENT_EVIDENCE` is left to 5.1's skip rather than
      failing, since the spec makes a missing evidence file a blocked skip.
      `PROXY_URL` is read here; how it is applied is the module's (6.1). Also
      `require_reuse_wait`, the check 6.1 makes before its first stage that the wait's
      bound exceeds grace + clock bound + 1 s, failing naming both. Unit, beside
      `test_live_verification.py` in `test_account_live_settings.py` (26 cases): the
      settings read whole, the entry as JSON, each missing required setting and no
      `ACCOUNT` section failing naming it, a CA bundle or control token failing, each
      malformed value, the provenance read whole and its skip naming each missing
      setting, and the wait check, passing one second inside the bound and failing at
      it.
- [x] 5.3 Verification point: `make -C e2e-tests test-unit` (unit) passes;
      `change-workflow run pre-commit qualify-account-login-against-the-hosted-service`
      reports no failure.
      End-to-end: none in a lane; section 6's module uses both.
      Done: the section's unit cases (50) and `test_live_verification.py` passed;
      `change-workflow run pre-commit` passed (`make lock`, `validate-local` with
      `check-packaging` and the full `make test`, whose harness unit level ran these
      cases, the workflow's checks and `check-repository`). End-to-end confirmed: none.

### Notes

- Section 5's tests all import what the section adds, so against the round's base
  they fail at collection rather than at an assertion.
- `live_verification.py` takes `whole_seconds` from `account_login_stages`, so it
  reads the grace and the clock bound as the lane fixture does (a whole number,
  0 allowed), beside the payments terms' own parser (positive, decimal text
  allowed).
- End-to-end confirmed: none in a lane; section 6's `e2e_account_login_live` is
  to read both helpers.

## 6. The live module and its topology requirements

Replanned against the reviewed design after design review 30: 6.1's rotation
observation includes the revocation and its wait the clock bound, and 6.3 states the
clock bound among the topology requirements.

Delivers `e2e_account_login_live`, in no lane, its topology requirements in prose, and
the roadmap's gap row. Implements D1, D2, D4, D5, D6, D9, D12, D14; requirement "The
account login is verified live against a prepared topology" (`test-compatibility`,
added). Touches a scenarios directory of its own under `e2e-tests/tests/e2e/roles/scenarios/`
outside `vms/`, so the VM lane's autouse host registration does not run for it;
`e2e-tests/pyproject.toml`; `e2e-tests/Makefile`; `e2e-tests/README.md`; and
`docs/development/ROADMAP.md`.

- [x] 6.1 Write `e2e_account_login_live` (D1, D4, D6, D10): its prerequisites first —
      5.2's settings and provenance — then section 4's shared stages in the twin's
      order against the hosted issuer, the buyer's `[Account]` naming no CA bundle: the
      code-grant login, rotation and the superseded-token probe on its session — the
      superseded token and then the session's current token refused once the grace and
      the clock bound have passed (D3), through a wall-clock wait whose bound exceeds
      `REFRESH_REUSE_GRACE_SECONDS` plus `CLOCK_BOUND_SECONDS` plus one second, which the
      module checks before its first stage, failing naming both — the
      device-grant login with no approval of its own (a login unapproved within
      `LIVE.POLL_BOUND_SECONDS` is a blocked skip naming the approval policy), and
      logout; then the web-client stage, the module's alone, through 5.1's helper
      (D5). It runs no registry stage and calls no endpoint outside the published
      contract. Its observations are declared to the qualification helper
      (`tests/e2e/roles/helpers/qualification.py`) — the code-grant login, the
      device-grant login, rotation, logout, the web client — each logged made, failed
      or unproven at the module's end, and its first stage logs the live-evidence label
      with its provenance. Verify: the module collects under `e2e_account_login_live`;
      `e2e-tests/tests/unit/test_qualification_modules.py` (or its neighbour) holds its
      declared observations and stages; run with no `ACCOUNT` section it fails naming
      the setting, and with no provenance it is a blocked skip naming it.
      Done: `tests/e2e/roles/scenarios/account/test_account_login_live.py`, a package of
      its own outside `vms/`. Its prerequisite fixtures are declared first
      (`account_live`, `account_provenance`, `reuse_wait_fits`, the last checking the
      reuse wait against the lane-time helper's own two-minute bound). It runs on a wall
      `LaneTime` of its own, with no party, waiting through `wait_until`, and fails on a
      profile naming a `lane_time` section, as the README requires. The buyer is
      a fresh home whose configuration holds only `[Account]` (issuer, client, no CA
      bundle): login needs no registry and the module runs none, so no placeholder
      registry or marketplace key is written. Stages, each declaring its own
      observation, the label stage all five: l00 (label and provenance), 01a code
      grant, 02a–c rotation and the reuse probe, 03a–b device grant, 04a logout, 05a
      web client. The device grant and the web client need the code grant's profile,
      and logout the device grant's session, so a missing prerequisite skips and
      leaves its observation unproven rather than failed. Of `LIVE` it reads
      `POLL_BOUND_SECONDS`, through a new `poll_bound_seconds`, which `live_settings`
      now shares, beside the four provenance settings. Outside the plan, in the shared stages and the
      browser command: `code_login` and `finish_device_login` take a `bound` (60 s by
      default, the lane's wait) and raise `LoginUnapproved`, an `AssertionError` the
      lane does not catch, when `market` has not exited within it, or has exited 2
      giving up on its own wait — the code grant's loopback listener reached by no
      browser within its five minutes, or a device code that expired (`market`'s
      deadline, or the token endpoint's `expired_token`) — for the code grant only
      where its browser step ended on a page awaiting a person, as below; the live module
      turns it into the blocked skip naming the approval policy, for the code grant
      as for the device grant, since the spec makes any login the policy does not
      approve in time a skip. A code-grant login left without its callback is classified by
      what the browser command printed into `market`'s error output, read back
      without its origin by `e2e_harness.account_browser.printed_failures`: a page
      answered 2xx, awaiting a person, is unapproved; nothing printed fails naming
      the browser step (implementation review 39 F2, in the notes); any other
      failure — an error page, no answer — fails naming reason and status, so the
      service's refusal of the code grant fails the observation rather than leaving
      it unproven; a refusal the service shows as a 2xx page cannot be told from a page
      awaiting a person, so it reads as unapproved, the skip naming the page's status.
      The device grant's checks — the profile kept, a session of its own
      — are now the shared `assert_new_session`, which the lane twin's 03c calls too,
      comparing against every token the code-grant session held rather than the last
      alone; `written_back_principal` is public, for the web client stage. `PROXY_URL`
      is applied as `MEDIATION.PROXY_URL` is: the buyer's processes, and the browser
      command `market login` starts, receive it as `HTTPS_PROXY` with loopback
      excluded, through `buyer_cli.proxy_environment`, now shared with
      `mediation.buyer_mediation_environment`; the harness's own client reaches the
      issuer through an `httpx` transport with that proxy, verifying under the system
      roots as the CLI does. Unit: `test_account_login_live_wiring.py` (10 cases) holds
      the marker, no lane selecting it, the module outside `vms/`, the README's run
      command, the prerequisites declared first, the five observations, the shared
      stages called in the order the twin calls them (read from both modules'
      sources), each stage's observations, the outcomes a skipped device
      stage and logout leave (from the declarations), and the module's own stages
      01a, 03b and 04a run over stand-in stages whose logins are unapproved: each a
      blocked skip naming the policy, and logout then skipping for want of the
      session. `test_account_login_stages.py` gains the bounded device login, a device code
      expired unapproved (2 cases) and refused, and the code-grant classification over
      a stand-in buyer, at the bound and after `market` gave up (9 cases), and
      `assert_new_session` (4 cases); `test_account_browser.py` the failure reader
      (3 cases). The module collects 9 tests under `-m e2e_account_login_live`. Run
      with `make -C e2e-tests test-module MODULE=e2e_account_login_live` against no
      topology: with no `ACCOUNT` section every stage errors at setup with
      "ACCOUNT.ISSUER is required"; with the `ACCOUNT` settings and no provenance all
      9 skip naming the four `LIVE` settings, and the five observations are logged
      unproven.
- [x] 6.2 Register the marker `e2e_account_login_live` in `e2e-tests/pyproject.toml`
      as live evidence in no lane, and add it beside the other no-lane markers in
      `e2e-tests/Makefile`'s comment and lane selections, so no lane selects it.
      Verify: `scripts/tests/` and `e2e-tests/tests/unit/` cases holding the markers
      and lane selections pass; no lane target collects the module.
      Done: the marker's description names both grants, rotation with the
      revocation, logout, the web client, no registry stage and no lane. The Makefile's
      comment names it beside the other no-lane markers; no lane selection changes,
      since none names a no-lane marker, and `e2e_account_login` in `E2E_MODULE`
      selects the lane twin alone, a marker expression naming whole markers (`-m
      e2e_account_login` still collects 12). `scripts/tests/test_validate_slice.py`
      (147 passed) and the harness unit cases holding markers and lanes
      (`test_qualification_modules.py`, `test_scenario_lane_holds.py`,
      `test_scenario_cleanup_order.py`, the new wiring test) pass.
- [x] 6.3 State the module's topology requirements in `e2e-tests/README.md`, "Live
      verification", beside its description, naming no infrastructure (D2, D4, D5,
      D6, D9, D11, D12): what it proves and its five observations; the hosted account
      service; the approval policy for a dedicated test client, registered in the
      development environment only, signing the test account in by both grants
      through the approval path a person's sign-in reaches, within the run's bound,
      and no other client; the issuer entry the deployment's registries pin; the test
      account, signed up and used through the hosted web client; the reuse grace, running
      from the refresh that superseded a token; how far the account service's clock may
      trail the runner's (D3); the
      web client's evidence file, the authority it addresses, and the pairing of its
      answer with its request; one SCM revision across the deployed services, the CLI
      under test and the web client's corpus; the run settings and provenance; and
      what the caller owes between runs — nothing reset at the account, sessions a
      failed run leaves which it may revoke. Verify: `make check-doc-citations
      CHANGE=qualify-account-login-against-the-hosted-service` and the public-content
      checks in `change-workflow run pre-commit` pass.
      Done: a subsection after the dispute modules' in "Live verification": the run
      command, what the module proves, a table of the five observations (input and
      output compared), which stages skip on a missing prerequisite, and the
      topology's requirements as listed, with the evidence file's shape, the
      two-minute bound on the reuse wait, which logins are unapproved — a device code
      that expired and a code-grant login `market` gave up on among them, and a
      refusal shown as a 2xx page, its status named — and which refused, and no
      `lane_time` section, which fails the module. The section's opening paragraphs now confine the VM host
      registration to the modules under `scenarios/vms/live/`.
      `make check-doc-citations` passes; the public-content checks' result is 6.5's.
- [x] 6.4 Add Goal 9's open-gap row in `docs/development/ROADMAP.md` — the login is
      unqualified against the hosted account service, owned by this change — and word
      its "Done when" to name this change's live evidence in place of "blocked on that
      service" (D14). Verify: the row links this change's directory.
      Done: the row links `openspec/changes/qualify-account-login-against-the-hosted-service/`;
      "Done when" names this change's live evidence in place of "blocked on that
      service".
- [x] 6.5 Verification point: `make -C e2e-tests test-unit` (unit) passes; the module
      collects; `change-workflow run pre-commit
      qualify-account-login-against-the-hosted-service` reports no failure.
      End-to-end: `e2e_account_login_live`, in no lane: run by the coordinator against
      the topology it prepares (section 7), not by the pipeline. Nothing is owed to
      validation.
      Done: `make -C e2e-tests test-unit` (unit, 1730 passed, 1 skipped, an
      existing VM dispatch case) and `test-integration` (library integration, 8
      passed); 21 tests collect under `-m "e2e_account_login or
      e2e_account_login_live"`, 12 the lane twin's and 9 the module's.
      `change-workflow run pre-commit` passed: `make lock`, `make validate-local`
      (dist-clean, check-packaging, the repository's `make test`), the workflow's
      checks, `openspec validate --strict` and `make check-repository`. The
      public-content checks and the secret scan run in the commit's Git hooks and
      passed as it was made. See the section's notes.

### Notes

- Handoff for section 7 and validation: the module has not run against a hosted
  account service; only its settings, skips and wiring are exercised, at unit level
  and by the runs against no topology recorded in 6.1. The section changed what
  the VM lane runs: the shared stages' bounded logins (the lane keeps its 60-second
  waits, a timeout now `LoginUnapproved`, still a failure there), the shared
  `assert_new_session` in the twin's 03c, the renamed `written_back_principal`, and
  `buyer_mediation_environment` built on `proxy_environment`. The VM lane did not
  run in this session, so validation's pipeline run of `e2e_account_login` is the
  system evidence for them.
- The module's tests import what the section adds (`LoginUnapproved`, the live
  module), so against the round's base they fail at collection.
- `market login` waits up to five minutes for its loopback callback whatever the
  browser command does, so a code-grant browser step that fails reaches the bound,
  or, with a bound past five minutes, `market`'s own exit; which failure it was is
  read from the browser's own printed line, whose format `account_browser` owns
  beside its reader, and `market`'s giving up is read from its own printed error,
  as a device code's expiry is.
- A judgement for triage: D6 asks that the code grant not stay unproven, and the
  plan gave the blocked skip to the device grant; the spec delta's requirement
  makes any login not approved within the run's bound a blocked skip, and the
  module follows the spec, skipping an unapproved code grant too, while every
  refusal it can tell apart fails. A refusal the service shows as a 2xx page is
  the one it cannot tell from a page awaiting a person.
- End-to-end confirmed: `e2e_account_login_live`, in no lane, which the
  coordinator is to run (section 7); not yet run. `e2e_account_login` (VM lane)
  runs the changed shared stages. The section has no `Owed by validation:` line: no
  evidence of it needs a push to produce; validation's own run of the VM lane, the
  first note's system evidence, is the lane run it makes in any case.
- Declined from the fresh-context check: injecting the proxy through
  `AccountServiceClient`'s `transport`, documented for in-process tests, stays,
  since the CLI's client offers no proxy parameter and the harness does not set
  its own process's proxy environment for one target; the live buyer's home is
  laid out in the module rather than through a new shared factory, having one
  use; `live_verification.py` keeps importing `whole_seconds` from the stage
  module, as it already takes its constants from three other capability stage
  modules (`compute_deal_stages`, `rate_servicing_stages`,
  `recurring_purchase_stages`), and moving the reader into it would make the
  shared stage module and the lane twin import the live helper (implementation
  review 39 F3, declined by the owner); the marker's description in
  `pyproject.toml` stays one line past 100 characters, as each neighbouring
  marker's is.
- Fixes from the triage of implementation review 39 (round 2), against `899b8d79`:
  - 39 F2: a code-grant login whose browser step printed no outcome — the
    command never ran, crashed, or printed a line its reader cannot read — now
    fails naming the browser step (`_undelivered_code_login`), where it was the
    approval policy's skip; `LoginUnapproved` is left to a printed 2xx page with no
    loopback redirect. The browser's two failures that had no origin, an invalid
    sign-in URL and trust roots it cannot load, print in the form its reader reads,
    origin and status unavailable, so they fail naming their reason.
    `e2e-tests/README.md`'s account subsection says a browser step reporting no
    outcome fails.
  - 39 F1: the module was rehearsed once against a standalone account double on
    wall time, at `899b8d79` with this round's fixes in the working tree: the
    double's TLS root trusted through `SSL_CERT_FILE` alone (no CA bundle setting;
    `market`, the browser command and the harness's client all inherit it and read
    it through `ssl.create_default_context()`), a grace of 3 seconds and a clock
    bound of 0, a watcher approving the device code through the double's control
    and writing a kit-signed `listing.list` evidence file once the code-grant login
    wrote back its key, every setting through `ARKHAI_ACCOUNT__` and `ARKHAI_LIVE__`
    variables, and the README's `make -C e2e-tests test-module
    MODULE=e2e_account_login_live`. All 9 tests passed and the five observations
    were logged made. Two negative controls: without `SSL_CERT_FILE`, 01a failed and
    the other four observations were unproven; with no device approval and
    `POLL_BOUND_SECONDS` 12, 03b was a blocked skip naming the approval policy,
    the device grant and logout unproven, the other three made. No seam was added
    to the module. The rehearsal found one defect, fixed here: a failed `market`
    login or logout was reported by its exit status alone, so a TLS failure, an
    `invalid_client` or a wrong issuer read alike; the stages now name the last line
    `market` printed to its error output, naming no deployment: the issuer becomes
    `<issuer>`, its host `<issuer host>`, and any other URL, a sign-in request
    carrying its state among them, `<url>`. For the coordinator, beside the README: pytest
    exits 0 when observations are blocked skips, so the summary is the
    qualification helper's "Observation" lines; `MARKET_CLI_BIN` names the `market`
    built from SOURCE_REVISION; and an `SSL_CERT_FILE` or `SSL_CERT_DIR` set in the
    runner replaces the system roots for every process the module starts.
  - 44 F1 (accepted by default): D5's example and the web-client evidence unit
    fixture name the registry's listing query as it admits it, `listing.list`, with
    the query `?limit=1` the hosted web client will send.
  - Evidence: `make -C e2e-tests test-unit` (unit, 1739 passed, 1 skipped) and
    `test-integration` (library integration, 8 passed); the focused suites
    `test_account_browser.py`, `test_account_login_stages.py`,
    `test_account_login_live_wiring.py`, `test_web_client_evidence.py` (unit, 82
    passed). Against `899b8d79`'s sources the new cases fail (11 failed): the two
    origin-less browser failures read back, the three code-grant logins with no
    browser outcome at the bound and the one `market` gave up on, and the device,
    code-grant and logout failures naming `market`'s last line, the logout's with
    a hostname mismatch and a sign-in prompt named without the deployment.
    `change-workflow run pre-commit`: "after-functional-change at 899b8d79…: passed,
    exit 0", "pre-commit-functional at 899b8d79…: passed, exit 0", "pre-commit at
    899b8d79…: passed, exit 0"; nothing restaged.
  - Fresh-context check of the fix diff: it found the first version of the last
    line's redaction replaced only the issuer's exact URL, so a hostname mismatch
    or a sign-in prompt could still carry the host or the request's state, and the
    logout case used text `market` never prints; both fixed (the host and every
    other URL replaced, the case on `market logout`'s own failure text, a hostname
    mismatch and a sign-in prompt added: the focused suites then 82 passed). Its
    wording nits — `LoginUnapproved`'s and the live module's docstrings, the
    README's attribution of a missing outcome, 6.1's sentence above — were taken.

## 7. Live verification evidence

Delivers the coordinator's sanitized live verification summary in the change, and the
check that every observation is made. Implements D2, D13; requirement "The account
login is verified live against a prepared topology" (`test-compatibility`, added). This
section waits for the coordinator: it reads the requirements section 6 wrote, deploys
the hosted account service, the hosted web client and this repository's services
together in the development environment on one SCM revision, runs
`e2e_account_login_live` at the branch's code, and commits its summary. Touches the
change's directory under `docs/attachments/`.

- [x] 7.1 Receive the coordinator's summary under `docs/attachments/`, in a directory
      named for this change: per observation — the code-grant login, the device-grant
      login, rotation, logout, the web client — made, failed or unproven naming what a
      skipped stage lacked; the provenance `SOURCE_REVISION`, `TARGET_ALIAS`,
      `ACCOUNT_SERVICE_REVISION` and `WEB_CLIENT_REVISION`, the last two opaque labels;
      each observation stated as the relation its comparison proved, naming no account
      identifier — no subject, account principal or authority principal; no hostname,
      private repository, private commit, token, credential or raw log (D13;
      `system-tests.md`, "Locally verifiable and external-topology scenarios";
      `repository-content.md`). Verify: the public-content checks pass in
      `change-workflow run pre-commit`, and the source revision is the branch's code at
      the run.
      Corrected: the task first asked for "the identifiers the stages logged", which
      put the account's subject and principals in a public document against
      `repository-content.md`; the owner chose relations instead, and D13 says so.
      Done: the summary is
      `docs/attachments/qualify-account-login-against-the-hosted-service/live-verification.md`,
      the coordinator's commit `ecdc60516` on `4e43ccb93`. It replaced, through a
      force push the owner approved, a first version that named account identifiers
      (see the notes). It holds each observation's outcome, the four provenance
      values, and the run settings (grace 60 s, clock bound 5 s, poll bound 120 s).
      Each observation is stated as the relation its comparison proved: the subject
      is `ACCOUNT.SUBJECT`, the certificate verifies under `ACCOUNT.ISSUER_ENTRY`,
      the request verifies under exactly the CLI's written-back principal, and the
      answer verifies under exactly `WEB_CLIENT_AUTHORITY`. It names no subject, no
      principal, no hostname, private repository, token or raw log; a grep for
      `ed25519:`, a UUID or a fingerprint finds none. The two build labels are, as
      the summary states, the first 16 hex characters of the SHA-256 of each build's
      full revision, not commit prefixes; the owner accepted that. The source
      revision `4e43ccb93` is this branch's merge of `dev`, the parent of `HEAD`,
      which adds only the summary, so it is the branch's code at the run. The
      services ran `9755d0778`, as the owner ruled (log seq 68; see 7.2).
      `scripts/check_public_content.py --base 4e43ccb93` and
      `scripts/check_secrets.py --base 4e43ccb93` pass on the summary's commit;
      `change-workflow run pre-commit`, whose own public-content checks scan the
      staged edits, passes.
- [x] 7.2 Confirm every observation made (D2). An unproven observation holds the change
      here for the deployment to meet the requirement it names; a failed comparison is
      reported to the producer and returns the change to design with the evidence; no
      fallback is written in advance. Verify: the summary states each of the five made.
      Done: the summary states all five made: the code-grant login, rotation, the
      device-grant login, logout and the web client. It also says all nine of the
      module's tests passed (`l00`, `01a`, `02a`–`02c`, `03a`, `03b`, `04a`, `05a`).
      Each observation's description agrees with what its stage asserts:
      - Rotation (`prove_reuse_refused`): two new tokens stored, then the superseded
        token refused `invalid_grant` past the grace and the clock bound, then the
        current token too (D3).
      - The device grant (`assert_new_session`): a new session on the same profile,
        subject and principal.
      - Logout: the key and binding kept, the token refused (D8).
      - The web client: a request with role `buyer` and no account, verified under
        exactly the CLI's principal, answered by the named authority with a 2xx
        carrying the request's ID, method and operation (D5).
      What no stage asserts rests on the summary, and so on the deployment's word.
      Some of it is a topology requirement the module cannot check (D2, D5,
      `e2e-tests/README.md`):
      - Stage 05a logs the operation `listing.list` and the exact status 200, but
        asserts neither.
      - The run trusted the system roots alone, with no `SSL_CERT_FILE` or
        `SSL_CERT_DIR`; the module only leaves out `CA_BUNDLE_PATH` (D1, D11).
      - `ACCOUNT.ISSUER_ENTRY` is the entry the deployment's registries pin.
      - The web client's request and answer are a pair.
      - The corpus came from the revision's kit wheels, and `market` was installed
        from the source revision's wheels.
      One SCM revision (D2): the deployed services ran `9755d0778`, not the source
      revision `4e43ccb93`. The owner admitted that difference (log seq 68),
      describing it as only `core/buyer` and lockfiles. The actual difference, as
      the summary's topology note lists it, also covers the bare-metal buyer's
      version and `arkhai-core-buyer` floor, one VM storefront integration test, and
      the root Makefile's e2e target. None of these is code a deployed service runs,
      so the ruling's basis holds, and the requirement counts as met under it.
      D2 records the ruling and keeps the topology requirement one revision
      (triage of review 56, F1).
      No observation is unproven or failed, so nothing is reported to the producer
      and nothing returns to design.
- [x] 7.3 Verification point: 7.1 and 7.2 hold.
      End-to-end: `e2e_account_login_live`, run by the coordinator, not by the
      pipeline. Nothing is owed to validation.
      Done: 7.1 and 7.2 hold. End-to-end confirmed: the coordinator ran
      `e2e_account_login_live` against the development environment (the summary). No
      pipeline lane runs it, so validation's pipeline result is evidence for the
      lane twin `e2e_account_login` only. Nothing is owed to validation.

### Notes

- What the section changed: 7.1's and D13's correction, these notes, and the fix
  to the index row below. The coordinator's summary is its own commit; this
  section did not edit it. Section 7 wrote no code.
- A fix outside the plan: the index check (`change-workflow check index`) failed on
  `openspec/changes/README.md`, reporting 4 cells under a header of 2. The cause was
  an unowned-gap row that came in with the `dev` merge (`9755d0778`). Its
  `git grep -E` pattern had unescaped `|` inside a code span, and each `|` split
  the table cell. Escaping them as `\|` would render correctly but break the
  command when copied from the raw file, so the pattern is now three `-e` options
  with no pipe. It still finds the row's 39 lines, and the check passes.
- The first summary named the test account's subject, the account's
  principal and the registry's principal, as D13 and 7.1 then asked ("the
  identifiers the stages logged"). That conflicted with `repository-content.md`,
  "In a public repository", which refuses account identifiers, and no exception
  admits them; the account is the one a person also signs in on. Its build labels
  had the shape of commit prefixes, and its topology note said `kit/` was
  unchanged though `kit/deal-lifecycle-buyer/uv.lock` differs. The public-content
  checker matches only private paths and plan names, and gitleaks only
  credentials, so neither could catch any of this; the fresh-context check did.
  The owner chose relations in place of identifiers and approved the
  coordinator's force push. `ecdc60516` replaced the first summary on the remote
  branch, but not on the remote itself: a commit pushed once stays fetchable by
  its id, so those identifiers remain readable unless the remote purges it.
  These notes deliberately do not give that id. The labels are stated as truncated SHA-256 digests of the revisions,
  and the `kit/` sentence names the lockfile. D13 and 7.1 now ask for relations.
  The stage module still logs subjects and principals, which is right: logs stay
  in the coordinator's storage, and the summary is where they are sanitized.
- The deployment's first run stopped at collection because its config directory
  had no base `config.yml`. That was the deployment's setup, not a repository
  defect: `e2e-tests/README.md` already says `CONFIG_DIRECTORY` holds
  `config.yml`.
- Handoff for closeout (section 8): 8.5, 8.6, 8.8 and 8.9 cite the summary at
  `ecdc60516`. The index row's Notes still say the run waits on the
  topology; 8.6 rewrites them.
- Round 3's triage (review 56, F1): the accepted run did not meet D2's one SCM
  revision, and nothing in the design said so. The owner chose to record the
  seq-68 ruling in D2 and keep the topology requirement one revision, leaving the
  delta and `e2e-tests/README.md` unchanged. D2 now names the two revisions, which
  of the services, the CLI and the corpus each supplied, the paths that differ and
  why none is code a deployed service runs; 7.2's note points to it. Checks: no
  code changed, so no suite ran; `change-workflow run pre-commit` passed on the
  final edits ("every check of qualify-account-login-against-the-hosted-service
  passed", then "pre-commit at `cb1be6640`: passed, exit 0"). The
  fresh-context check of the diff against `cb1be6640` confirmed the list of
  differences, the unchanged identity kits and the link, and found two faults,
  both fixed: the first wording credited the corpus to `4e43ccb93` where the
  summary attests wheels byte-identical to `9755d0778`'s builds, and it named the
  workflow log "change log".
- The pre-closeout triage (review 61, F1): the replaced first summary stays
  public. On 2026-12-06 the remote still served its commit by id, though no
  branch holds it. What it exposes is the test account's subject, the account's
  principal and the development registry's principal, which are public keys; it
  holds no credential. The owner accepted that exposure and requested no purge
  from the host. Closeout cites validation 51's pipeline run without that
  commit's id (8.8).
- The pre-closeout triage (review 61, F2): the `market login` crash on a key
  another profile holds stays the unowned row the owner recorded in
  `openspec/changes/README.md`, under the work `add-buyer-account-login` found,
  on the owner's word; this change does not fix it.

## 8. Closeout

- [ ] 8.1 Comment hygiene: run `change-workflow check change-names
      qualify-account-login-against-the-hosted-service`, `change-workflow check
      task-references qualify-account-login-against-the-hosted-service` and `make
      check-comment-hygiene`; confirm the comments and docstrings the change added in
      `tools/account-lane-double/`, `core/buyer/` and `e2e-tests/` describe the current
      system. Anything to fix returns the change to implementation.
- [ ] 8.2 Import placement: confirm the imports the change added are at module level,
      but where a module defers one on purpose (Authlib's in `core_buyer.account_login`)
      as its comment says. One to move returns the change to implementation.
- [ ] 8.3 Documentation compliance: re-check D1–D18 against the placement rules and
      `openspec/README.md`, "Documentation placement"; confirm every permanent document
      written describes the current state.
- [ ] 8.4 Narrative compression: shorten the completed task notes to final behaviour,
      material evidence, deferred work and destinations, moving any rationale into
      `design.md` first.
- [ ] 8.5 Roadmap currency: in `docs/development/ROADMAP.md`, Goal 9, remove this
      change's open-gap row (6.4), absorb the live qualification into the current
      state — the login qualified against the hosted account service and the web
      client's signature under the same key, citing section 7's summary — and word
      "Done when" for what remains; name the update in the design-promotion record.
- [ ] 8.6 Campaign index currency: set this change's row in
      `openspec/changes/README.md` to `in closeout`, its Notes saying what it
      delivered and citing the summary; the campaign's graph is unchanged, since the
      change lands only at archive cleanup, which releases `add-buyer-compute-rfqs`;
      run `make check-change-index`; name the update in the design-promotion record.
- [ ] 8.7 Packaging: run `make check-packaging`, then `make check-architecture-change
      CHANGE=qualify-account-login-against-the-hosted-service`, and resolve every
      failure; `make check-agent-skills` only if the change touched `.agents/`,
      `.claude/` or `.codex/`.
- [ ] 8.8 End-to-end pipeline: record the pipeline run the latest passing validation
      gathered and its result, with `e2e_account_login` in the VM lane, from that
      validation's record; and record that `e2e_account_login_live` is the
      coordinator's run, in section 7's summary, not the pipeline's. Cite the run by
      its number, not the commit it ran on, which is the replaced first summary's
      (section 7's notes, review 61 F1).
- [ ] 8.9 Promotion: write the permanent documents and complete the design-promotion
      record in `design.md`:
      - D1: `docs/development/TESTING.md`, "Live verification" (the account login's
        live verification and its observations), and `test-compatibility/spec.md`
        by the archive's merge. Promote the account login's use of the disposable
        cache to `marketplace-identity/spec.md` by the archive's merge and
        `marketplace-identity/architecture.md`, "Account login and the account
        service". Promote the owner's principle choosing the live verification form
        by default to `docs/guidance/engineering/system-tests.md`, "Locally
        verifiable and external-topology scenarios", stated with a neutral example.
      - D2: `docs/development/TESTING.md`, "Live verification" — a live run uses any
        revision the deployment puts in the development environment, labelled as its
        source revision, with no release candidate.
      - D3: `openspec/specs/marketplace-identity/spec.md` by the archive's merge;
        `openspec/specs/marketplace-identity/architecture.md`, "Account certificates"
        (rotation; a superseded token refused at any time and the session's refresh
        and server-checked tokens revoked on its reuse past the grace, an issued
        certificate living to its `exp`; the CLI's serialized refresh and its warning
        on a token it cannot store); the double's rotation in
        `docs/development/TESTING.md`, "Private Service Dependencies" ("The VM lane's
        account service"), beside section 4a's README; the lane's rotation stages, the
        reuse probe's revocation and the clock bound to `test-compatibility/spec.md` by
        the archive's merge.
      - D4, D9, D11: `e2e-tests/README.md`, "Live verification" (section 6.3).
      - D5: `e2e-tests/README.md`, "Live verification"; the hosted web client signing
        through custody, beside what the account service is relied on for, to
        `marketplace-identity/architecture.md`, "Account login and the account
        service".
      - D6, D8, D10: `docs/development/TESTING.md`, "Private Service Dependencies" ("The
        VM lane's account service"): both grants, the browser command, rotation and
        logout, the shared stages; `test-compatibility/spec.md` by the archive's merge.
      - D7, D12, D15: no permanent destination, as the proposal records.
      - D13: section 7's summary, cited from `docs/development/ROADMAP.md`, Goal 9.
      - D14: `docs/development/ROADMAP.md`, Goal 9, and the change index (8.5, 8.6).
      - D16: the double's refusal of a superseded token and revocation past its grace
        in `tools/account-lane-double/README.md` (section 4a) and
        `test-compatibility/spec.md` by the archive's merge.
      - D17: `tools/account-lane-double/README.md`, "Deviation from its producer"
        (section 4a), and `docs/guidance/repository/lane-doubles.md`, "A double
        mirrors its producer": the account double mirrors the contract and, where it
        leaves a choice the hosted account service has made, that service's choice.
      - D18: `docs/guidance/repository/test-placement.md`, "Test file layout", and
        `docs/development/TESTING.md`, "Four-Level Hierarchy" (section 4d); confirm
        they describe the level as built.
      Neither capability has an `index.md`, so no index entries are written; run `make
      check-spec-index CHANGE=qualify-account-login-against-the-hosted-service`.
- [ ] 8.10 Guidance placement: read the principle promoted to `system-tests.md` against
      the layer test — it holds without the workflow, so it is engineering, with a
      neutral example and no link upward — and run `make check-guidance`.
- [ ] 8.11 Documentation citations: run `make check-doc-citations
      CHANGE=qualify-account-login-against-the-hosted-service` and resolve every
      match; then `change-workflow openspec validate
      qualify-account-login-against-the-hosted-service --strict`.
- [ ] 8.12 Archival: `change-workflow openspec archive
      qualify-account-login-against-the-hosted-service -y`, merging the deltas into
      `openspec/specs/marketplace-identity/spec.md` and
      `openspec/specs/test-compatibility/spec.md`; the index row then links the
      archived directory.
