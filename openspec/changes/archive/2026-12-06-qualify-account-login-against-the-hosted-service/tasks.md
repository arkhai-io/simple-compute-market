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
development value ([`repository-content.md`, "In a public repository"](../../../../docs/guidance/engineering/repository-content.md#in-a-public-repository)).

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

- Final behaviour: the double keeps one refresh session per code or device grant, and a
  refresh makes a new current token; revocation and past-grace reuse end the session's
  writeback tokens. The published vectors are unchanged; the contract-vector test's
  fixture adapter supplies the required grace. The double's wheel is 0.2.0 for the
  incompatible fixture change, and the buyer integration suite requires it. The
  in-process double takes an explicit fixture, so a concurrency test sets a grace of 0.
- Evidence: `make -C tools/account-lane-double test` (strict mypy; 145 unit and HTTP
  application integration) and `make -C core/buyer test` (280) passed; against the
  section's starting commit the writeback refresh's replacement-token assertion failed.
- Outside the plan: two timing-dependent fixtures the local gate exposed — the VM
  storefront's exact-retry test sets its escrow expiry once for both calls, and the
  harness wait test joins its worker before checking its exit.
- End-to-end: `e2e_account_login` (VM lane).
- Correction (amended plan after design review 30): the reviewed design (D3, D16)
  replaces task 1.2's acceptance of a superseded token within the grace with its
  refusal at any time, nothing revoked within the grace and the session's refresh and
  writeback tokens revoked past it (implementation review 19 F1). Section 4a carries the
  correction, with the README's "Deviation from its producer" (D17); 1.2's other work —
  rotation, the session's tokens, the controls and revocation over a rotated session —
  stands.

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

- Final behaviour: an owner-only per-profile session lock beside the store, distinct from
  the store's lock (design.md, "Implementation record"); sources reread the session and
  cache under it and share a fresh certificate another process cached. Repeat writeback,
  logout and account deletion hold it too. The identity kit is unchanged; the buyer is
  0.10.1 and the bare-metal buyer 0.10.2 with a floor on it.
- Evidence: `make -C core/buyer test` passed 291, among them real filesystem probes and a
  simultaneous two-caller case against the rotating double with zero grace, which shared
  one certificate and stored the issuer's replacement token; against the starting tree
  that case made two issuer requests and failed.
- End-to-end: `e2e_account_login` (VM lane); the concurrent case is the buyer
  integration suite's alone.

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

- Final behaviour: the shared assertion compares the profile, the exact claims and their
  relations, and verifies the certificate with the registry's verifier and the pinned
  issuer, reporting a disagreement's field and values, never the compact certificate.
  The browser command reaches the issuer through the runner's proxy environment and the
  CLI's loopback directly, bounding redirects and network calls; the harness wheel is
  0.4.0 for it.
- Evidence: `make -C e2e-tests test-unit` passed 1,636 (one skip).
- End-to-end: section 4's `e2e_account_login` (VM lane).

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

- Final behaviour: a successful login caches its exact sign-in certificate owner-only,
  after reconciliation and session storage, under the session lock; an unusable cache
  leaves a login that refreshes in memory and still removes its token on logout. The
  device and rotation stages clear the disposable cache first.
- Evidence: `make -C core/buyer test` passed 294; `make -C e2e-tests test-unit` 1,640
  (one skip); the isolated VM Compose lane passed all 12 `e2e_account_login` tests on the
  candidate's images. The VM plugin's fan-in can exit 0 after a registry refusal, so the
  lane checks for that error explicitly.
- End-to-end: `e2e_account_login` (VM lane), on mock provisioning.
- Correction (amended plan after design review 30): the reviewed design (D3, D11) has the
  superseded-token probe of 4.2 also present the session's current token and assert it
  refused, the session revoked, and reach the instant past the grace plus the clock
  bound `ACCOUNT.CLOCK_BOUND_SECONDS`. Section 4c carries the correction; 4.2's other
  stages stand.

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
      Done: unit (`test_service.py`) and HTTP application integration (`test_oauth.py`,
      `test_controls.py`) as planned, the controls counting each session's current token;
      `change-workflow run test-before` against the round's base failed the within-grace
      refusals and the count.
- [x] 4a.2 Correct the fixture's comment in `fixtures/service.toml` (the grace is how
      long a superseded token's reuse revokes nothing, not how long it is accepted), and
      version the double for its changed behaviour as
      [`package-versions.md`](../../../../docs/guidance/repository/package-versions.md)
      asks, with the buyer integration suite's requirement on it following (D16).
      Verify: `make check-packaging` passes.
      Done: the comment corrected; no new version — section 1's 0.2.0 is this change's one
      step (design.md, "Implementation record"). `make check-packaging` and `make
      check-version-bumps` pass.
- [x] 4a.3 Re-run the buyer CLI's suites against the corrected double in process: the
      local-logout case in `core/buyer/tests/integration/test_account_login.py` (its
      lines 609–612) expects `ended == 1` and its comment says the issuer holds only
      the writeback refresh's current token; the concurrent-refresh case in
      `test_certificate_cache.py` passes unchanged, its grace of 0 now revoking on any
      reuse (D3, D16). Verify: `make -C core/buyer test` (unit; integration against the
      double in process) passes.
      Done: `ended == 1`; `make -C core/buyer test` passed 294.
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
      Done: the double's suite (148) and `make -C core/buyer test` (294) passed;
      `change-workflow run pre-commit` passed. End-to-end: `e2e_account_login` (VM lane).

### Notes

- Final behaviour: the double refuses a superseded token before any other check (design.md,
  "Implementation record"); the fixture's field comment matches the fixture's.
- The promotion of `TESTING.md`'s "The VM lane's account service" is closeout's (8.9, D17).
- End-to-end: `e2e_account_login` (VM lane).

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
      Done: the warning reads "the refreshed session for <issuer> was not kept (<reason>);
      `market login` is needed"; the unit case covers each store failure the source catches
      (`CredentialProviderError`, `ProfileServiceError`, `ProfileStoreError`), each failing
      against the round's base. The buyer stays 0.10.1.
- [x] 4b.2 Verification point: `make -C core/buyer test` (unit; integration) passes;
      `change-workflow run pre-commit qualify-account-login-against-the-hosted-service`
      reports no failure.
      End-to-end: none; no lane stage makes the session store fail, and the unit case
      proves the behaviour at the lowest level that can.
      Done: `make -C core/buyer test` passed 295; `change-workflow run pre-commit` passed.
      End-to-end: none.

### Notes

- End-to-end: none; the unit case proves the warning.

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
      Done: `grace_end(issued_at, grace, clock_bound)` and a shared `whole_seconds` reader
      refusing a missing, negative or non-integer value naming the setting; unit cases in
      `test_account_login_stages.py` and `test_account_lane_settings.py`.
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
      Done: the stages take their profile service and client through the constructor.
      Unit, over stand-ins: the instant `iat` + grace + bound + 1, the order of
      presentation, a current token answered failing "did not revoke the session", the
      other failure orders, and an issuer failure named without its URL. Against the
      round's base the module fails at collection; the lane's stage 02c is the probe's
      evidence.
- [x] 4c.3 Update `test_account_login.py`'s docstring and stage 02c's name, and the
      `e2e_account_login` marker's description in `e2e-tests/pyproject.toml`, to the
      probe's revocation (D3). Verify: the module collects under `e2e_account_login`
      and the description names the revocation.
      Done: stage 02c is `test_02c_reuse_past_the_grace_is_refused_and_revokes_the_session`;
      12 tests collect under `-m e2e_account_login`.
- [x] 4c.4 Verification point: `make -C e2e-tests test-unit` (unit) and `make -C
      e2e-tests test-e2e-vm` (system, the VM lane) pass; `change-workflow run
      pre-commit qualify-account-login-against-the-hosted-service` reports no failure.
      End-to-end: `e2e_account_login` (VM lane).
      Done: `make -C e2e-tests test-unit` passed (1,649, one skip); the VM lane, on this
      change's images (design.md, "Implementation record"), passed all 12, stage 02c
      presenting the code grant's token and then the second rotation's, by fingerprint;
      `change-workflow run pre-commit` passed.

### Notes

- End-to-end: `e2e_account_login` (VM lane), stage 02c.

## 4d. The harness package has an integration level

Delivers the `e2e-tests` package's integration level, run wherever its unit tests run,
and moves the harness browser's real-server tests to it. Carries section 3's task 3.5.
Implements D18 (implementation review 19 F2); repository obligations
[`test-levels.md`](../../../../docs/guidance/engineering/test-levels.md) and
[`test-targets.md`, "CI runs `make test`'s targets"](../../../../docs/guidance/repository/test-targets.md#ci-runs-make-tests-targets).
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
      Done: `e2e-tests/tests/integration/` and `test-integration` beside `test-unit`; the
      root `test-e2e-unit` runs both. `make test-e2e-unit` passed (1,647 unit, one skip; 8
      integration); `test_tests_workflow.py` passed 3.
- [x] 4d.2 Move the cases of `test_account_browser.py` that bind a real loopback socket or
      drive `httpx` through a real HTTP or TLS server to the integration level, keeping in
      `unit/` only cases that run without a socket (D18). Verify: the moved tests pass
      under `make -C e2e-tests test-integration`; `make -C e2e-tests test-unit` collects
      none of them.
      Done: the six loopback-server cases (eight with parameters) moved with `git mv`; the
      two `httpx.MockTransport` cases stay in `unit/`, which collects no other browser
      case.
- [x] 4d.3 Name the level in `docs/guidance/repository/test-placement.md`, "Test file
      layout" (the `e2e-tests` package split into `unit/`, `integration/`, `smoke/` and
      `e2e/`), and `docs/development/TESTING.md`, "Four-Level Hierarchy" (D18). Verify:
      `make check-guidance` and `make check-doc-citations
      CHANGE=qualify-account-login-against-the-hosted-service` pass.
      Done: both pass. Outside the plan: the validation runbook's harness commands gain
      `pytest tests/integration/`.
- [x] 4d.4 Verification point: `make -C e2e-tests test-unit` (unit) and `make -C
      e2e-tests test-integration` (integration, real loopback servers) pass, and `make
      test-e2e-unit` runs both; `change-workflow run pre-commit
      qualify-account-login-against-the-hosted-service` reports no failure.
      End-to-end: none; the level holds the harness's own helper tests, which no
      deployed scenario exercises beyond section 4's use of the browser command.
      Done: as above; `change-workflow run pre-commit` passed, its `make test` running both
      levels. End-to-end: none.

### Notes

- `unit/` and `integration/` are packages, so the two `test_account_browser.py` modules
  import apart. The Tests workflow needed no edit. End-to-end: none.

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
      Done: `web_client_evidence.py` (`read_web_client_evidence`,
      `verify_web_client_evidence`), each record parsed as the kit's version 3 record;
      24 unit cases over kit-signed records, as planned and for malformed records.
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
      Done: `account_live_settings` and `account_provenance` in `live_verification.py`,
      the grace and bound read through `whole_seconds`; an unset `WEB_CLIENT_EVIDENCE` is
      5.1's skip. `require_reuse_wait` checks the wait's bound exceeds grace + bound + 1 s.
      26 unit cases in `test_account_live_settings.py`.
- [x] 5.3 Verification point: `make -C e2e-tests test-unit` (unit) passes;
      `change-workflow run pre-commit qualify-account-login-against-the-hosted-service`
      reports no failure.
      End-to-end: none in a lane; section 6's module uses both.
      Done: the section's 50 unit cases passed; `change-workflow run pre-commit` passed.
      End-to-end: none in a lane.

### Notes

- End-to-end: none in a lane; section 6's `e2e_account_login_live` reads both helpers.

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
      Done: `tests/e2e/roles/scenarios/account/test_account_login_live.py`, outside `vms/`:
      prerequisite fixtures first, a wall `LaneTime` of its own, a fresh buyer home holding
      only `[Account]`, and stages l00, 01a, 02a–c, 03a–b, 04a and 05a, each declaring its
      observation; a missing prerequisite skips, leaving its observation unproven. The
      shared logins take a `bound` and raise `LoginUnapproved`, which the module turns
      into the approval policy's blocked skip, for the code grant as for the device grant
      (design.md, "Implementation record"); the device grant's checks are the shared
      `assert_new_session`, which the twin's 03c calls too; `PROXY_URL` reaches the
      buyer's processes as `HTTPS_PROXY` through the shared `proxy_environment`. Unit:
      `test_account_login_live_wiring.py` (10), with new cases in
      `test_account_login_stages.py` and `test_account_browser.py`. 9 tests collect under
      `-m e2e_account_login_live`; with no `ACCOUNT` section every stage errors naming
      `ACCOUNT.ISSUER`, and with no provenance all 9 skip naming it.
- [x] 6.2 Register the marker `e2e_account_login_live` in `e2e-tests/pyproject.toml`
      as live evidence in no lane, and add it beside the other no-lane markers in
      `e2e-tests/Makefile`'s comment and lane selections, so no lane selects it.
      Verify: `scripts/tests/` and `e2e-tests/tests/unit/` cases holding the markers
      and lane selections pass; no lane target collects the module.
      Done: the marker and the Makefile's comment as planned; no lane selection changed,
      and `-m e2e_account_login` still collects 12. `scripts/tests/test_validate_slice.py`
      (147) and the harness's marker and lane cases pass.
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
      Done: a subsection of "Live verification" after the dispute modules': the run
      command, the five observations, the skips, and the topology's requirements as
      listed; the section's opening now confines VM host registration to
      `scenarios/vms/live/`. `make check-doc-citations` passes.
- [x] 6.4 Add Goal 9's open-gap row in `docs/development/ROADMAP.md` — the login is
      unqualified against the hosted account service, owned by this change — and word
      its "Done when" to name this change's live evidence in place of "blocked on that
      service" (D14). Verify: the row links this change's directory.
      Done: as planned. (Closeout removes the row, 8.5.)
- [x] 6.5 Verification point: `make -C e2e-tests test-unit` (unit) passes; the module
      collects; `change-workflow run pre-commit
      qualify-account-login-against-the-hosted-service` reports no failure.
      End-to-end: `e2e_account_login_live`, in no lane: run by the coordinator against
      the topology it prepares (section 7), not by the pipeline. Nothing is owed to
      validation.
      Done: `make -C e2e-tests test-unit` (1,730, one skip) and `test-integration` (8)
      passed; 21 tests collect across both markers; `change-workflow run pre-commit`
      passed.

### Notes

- The module's tests import what the section adds, so against the round's base they fail
  at collection.
- `market login` waits up to five minutes for its loopback callback whatever the browser
  command does; which failure it was is read from the browser's printed line, whose
  format `account_browser` owns beside its reader.
- Declined from the fresh-context check, and the rehearsal against a standalone double
  (implementation review 39 F1): design.md, "Implementation record".
- Fixes from the triage of implementation review 39: a code-grant login whose browser
  step printed no outcome fails naming the browser step (39 F2); a failed `market`
  login or logout names `market`'s last error line without the deployment; D5's example
  and the evidence fixture name `listing.list` with `?limit=1` (44 F1). Evidence: `make
  -C e2e-tests test-unit` (1,739, one skip) and `test-integration` (8) passed; against
  the round's base the 11 new cases failed; `change-workflow run pre-commit` passed.
- For the coordinator, beside the README: pytest exits 0 when observations are blocked
  skips, so the summary is the qualification helper's "Observation" lines;
  `MARKET_CLI_BIN` names the `market` built from SOURCE_REVISION; an `SSL_CERT_FILE` or
  `SSL_CERT_DIR` in the runner replaces the system roots for every process the module
  starts.
- End-to-end: `e2e_account_login_live`, in no lane, the coordinator's (section 7); the
  lane twin's changed shared stages run in `e2e_account_login` (VM lane). No `Owed by
  validation:` line.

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
      Done: `docs/attachments/qualify-account-login-against-the-hosted-service/live-verification.md`,
      the coordinator's commit `ecdc60516` on `4e43ccb93`, replacing through an approved
      force push a first version that named account identifiers (design.md,
      "Implementation record"). It holds each observation's outcome as the relation its
      comparison proved, the four provenance values — the two build labels truncated
      SHA-256 digests of the revisions, as it states — and the run settings (grace 60 s,
      clock bound 5 s, poll bound 120 s); it names no subject, principal, hostname,
      private repository, token or raw log. The source revision `4e43ccb93`, this
      branch's merge of `dev`, is the branch's code at the run; the services ran
      `9755d0778`, as the owner ruled (D2). `scripts/check_public_content.py` and
      `scripts/check_secrets.py` pass on the summary's commit, and `change-workflow run
      pre-commit` passes.
- [x] 7.2 Confirm every observation made (D2). An unproven observation holds the change
      here for the deployment to meet the requirement it names; a failed comparison is
      reported to the producer and returns the change to design with the evidence; no
      fallback is written in advance. Verify: the summary states each of the five made.
      Done: the summary states all five made and all nine stages passed, and each
      observation's description agrees with what its stage asserts (D3, D5, D8). What no
      stage asserts rests on the deployment's word: stage 05a's operation and exact
      status, which it logs; the system roots alone; the issuer entry the registries pin;
      the web client's request and answer as a pair; and the corpus's and `market`'s
      sources. The services ran `9755d0778`, not the source revision: the owner admitted
      it (workflow log seq 68), and D2 records the ruling, its basis — no differing path
      is code a deployed service runs — and the topology requirement kept one revision
      (triage of review 56, F1). Nothing is unproven or failed.
- [x] 7.3 Verification point: 7.1 and 7.2 hold.
      End-to-end: `e2e_account_login_live`, run by the coordinator, not by the
      pipeline. Nothing is owed to validation.
      Done: 7.1 and 7.2 hold. End-to-end: `e2e_account_login_live`, the coordinator's run;
      validation's pipeline is evidence for the lane twin only. Nothing is owed to
      validation.

### Notes

- Section 7 wrote no code; the summary is the coordinator's own commit.
- Outside the plan: the index check failed on an unowned-gap row from the `dev` merge
  whose `git grep -E` pattern held unescaped `|` in a code span; it now uses three `-e`
  options.
- The first summary, its exposure and the owner's acceptance without a purge (review 61
  F1), and the login crash left unowned (review 61 F2): design.md, "Implementation
  record".
- The deployment's first run stopped at collection for want of a base `config.yml` in
  its config directory, the deployment's setup, which `e2e-tests/README.md` already
  states.

## 8. Closeout

- [x] 8.1 Comment hygiene: run `change-workflow check change-names
      qualify-account-login-against-the-hosted-service`, `change-workflow check
      task-references qualify-account-login-against-the-hosted-service` and `make
      check-comment-hygiene`; confirm the comments and docstrings the change added in
      `tools/account-lane-double/`, `core/buyer/` and `e2e-tests/` describe the current
      system. Anything to fix returns the change to implementation.
      Done: `change-workflow check change-names` and `check task-references` (base
      `dev`) and `make check-comment-hygiene` report nothing. The comments the change
      added in `tools/account-lane-double/`, `core/buyer/` and `e2e-tests/` describe
      current locking, rotation, cache and stage behaviour and name no change, review or
      task.
- [x] 8.2 Import placement: confirm the imports the change added are at module level,
      but where a module defers one on purpose (Authlib's in `core_buyer.account_login`)
      as its comment says. One to move returns the change to implementation.
      Done: no import the change added is indented below module level; Authlib's
      deferred import in `core_buyer.account_login` predates the change and keeps its
      comment.
- [x] 8.3 Documentation compliance: re-check D1–D18 against the placement rules and
      `openspec/README.md`, "Documentation placement"; confirm every permanent document
      written describes the current state.
      Done: every decision's destination is a placement the table admits: contracts in
      the capabilities' specs by the archive, their description in the identity
      companion, the tests' description in `TESTING.md`, the topology prose in
      `e2e-tests/README.md`, rules in `docs/guidance/`, the double's basis in its
      README, the roadmap and the index. The permanent documents written — those 8.5,
      8.6 and 8.9 name, and section 4a's, 4d's and 6.3's — describe the current state
      with no wording relative to the change; `TESTING.md`'s account-service paragraph,
      which still said no producer exists and described a device-only login, is
      rewritten (8.9).
- [x] 8.4 Narrative compression: shorten the completed task notes to final behaviour,
      material evidence, deferred work and destinations, moving any rationale into
      `design.md` first.
      Done: the notes of sections 1–7 shortened to final behaviour, evidence, deferrals
      and destinations; the rationale they held — the lock's placement, the double's
      ordering and version, the unapproved code grant's classification, the live
      module's rehearsal, the declined items, the first summary's exposure and its
      acceptance, the login crash left unowned, running the lane on one change's images
      — moved first to design.md, "Implementation record". Task statements and
      correction notes are unchanged.
- [x] 8.5 Roadmap currency: in `docs/development/ROADMAP.md`, Goal 9, remove this
      change's open-gap row (6.4), absorb the live qualification into the current
      state — the login qualified against the hosted account service and the web
      client's signature under the same key, citing section 7's summary — and word
      "Done when" for what remains; name the update in the design-promotion record.
      Done: Goal 9's current state gains rotation, the serialized refresh and the
      login's live qualification, citing the summary and `TESTING.md`, "Live
      verification"; the open-gap row is removed, and "Done when" names only the RFQ
      lane that remains. Named in the design-promotion record.
- [x] 8.6 Campaign index currency: set this change's row in
      `openspec/changes/README.md` to `in closeout`, its Notes saying what it
      delivered and citing the summary; the campaign's graph is unchanged, since the
      change lands only at archive cleanup, which releases `add-buyer-compute-rfqs`;
      run `make check-change-index`; name the update in the design-promotion record.
      Done: the row is `in closeout`, its Notes saying what the change delivered and
      linking the summary; the graph and every other row are unchanged. `change-workflow
      check index` and `make check-change-index` pass. Named in the design-promotion
      record.
- [x] 8.7 Packaging: run `make check-packaging`, then `make check-architecture-change
      CHANGE=qualify-account-login-against-the-hosted-service`, and resolve every
      failure; `make check-agent-skills` only if the change touched `.agents/`,
      `.claude/` or `.codex/`.
      Done: `change-workflow run pre-archive` ran `make check-packaging` (every lock,
      install, build and layer rule OK) and `make check-architecture-change` ("owns no
      architecture row"): passed, exit 0. The change touched no `.agents/`, `.claude/`
      or `.codex/`, so `make check-agent-skills` is not owed; it runs among `run
      pre-commit`'s defaults.
- [x] 8.8 End-to-end pipeline: record the pipeline run the latest passing validation
      gathered and its result, with `e2e_account_login` in the VM lane, from that
      validation's record; and record that `e2e_account_login_live` is the
      coordinator's run, in section 7's summary, not the pipeline's. Cite the run by
      its number, not the commit it ran on, which is the replaced first summary's
      (section 7's notes, review 61 F1).
      Done: the latest validation that ran the pipeline, validation 51, gathered run
      47583243895 of `e2e.yml`, conclusion success: the VM lane 1246 passed with
      `e2e_account_login` in its marker expression, the bare-metal lane and the native
      Ansible gate success, API credits 4 passed; local and Helm passed, Helm not
      serving `e2e_account_login`. Validation 55 passed for the later head under the
      owner's waiver (workflow log seq 75), whose condition — only `docs/` and
      `openspec/` changed since — the record checked; seq 84 waived again for the head
      review 61 read, and since then only `openspec/` and, at closeout, `docs/` changed,
      so the run describes the code the closeout commit carries.
      `e2e_account_login_live` is the coordinator's run, in section 7's summary, not the
      pipeline's. No section owes validation an observation.
- [x] 8.9 Promotion: write the permanent documents and complete the design-promotion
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
      Done: written: `marketplace-identity/architecture.md`, "Account login and the
      account service" (login's best-effort cache write under the session lock; the
      hosted web client signing through custody) and "Account certificates" (rotation,
      refusal and revocation past the grace, certificates living to `exp`, the
      serialized refresh and its warning); `TESTING.md`, "Live verification" (the
      account login's module and its observations; a live run's one source revision and
      no release candidate) and "Private Service Dependencies" (the double's basis and
      rotation, both grants, the browser command, rotation, logout and the shared
      stages, the lane's settings); `system-tests.md`, "Locally verifiable and
      external-topology scenarios" (the live verification form by default, with a
      neutral example); `lane-doubles.md`, "A double mirrors its producer" (D17). D4,
      D5, D9, D11, D16, D17's README half and D18 were written in their sections and
      confirmed as built. The two specs' deltas merge at the archive (8.12). The
      design-promotion record in design.md names every decision's location. `make
      check-spec-index` passes.
- [x] 8.10 Guidance placement: read the principle promoted to `system-tests.md` against
      the layer test — it holds without the workflow, so it is engineering, with a
      neutral example and no link upward — and run `make check-guidance`.
      Done: the promoted principle holds without the workflow, so it is engineering; its
      example is a hosted identity provider, naming nothing of this repository, and it
      links no higher layer. `lane-doubles.md`'s rewrite stays repository guidance
      spanning the lanes. `change-workflow check guidance` and `make check-guidance`
      pass.
- [x] 8.11 Documentation citations: run `make check-doc-citations
      CHANGE=qualify-account-login-against-the-hosted-service` and resolve every
      match; then `change-workflow openspec validate
      qualify-account-login-against-the-hosted-service --strict`.
      Done: `make check-doc-citations` passes (every cited path resolves, and no
      specification, guidance, architecture or handbook names a change);
      `change-workflow openspec validate --strict`: valid. The citations to the identity
      spec's new requirement resolve once the archive merges it (8.12).
- [x] 8.12 Archival: `change-workflow openspec archive
      qualify-account-login-against-the-hosted-service -y`, merging the deltas into
      `openspec/specs/marketplace-identity/spec.md` and
      `openspec/specs/test-compatibility/spec.md`; the index row then links the
      archived directory.
      Done: `change-workflow openspec archive -y` merged the deltas —
      `marketplace-identity` one added and one modified requirement,
      `test-compatibility` two added and one modified — and moved the change to
      `openspec/changes/archive/2026-12-06-qualify-account-login-against-the-hosted-service/`.
      Each requirement appears once in its spec, as its delta stated it, and nothing
      else changed. The index row links the archived directory.
