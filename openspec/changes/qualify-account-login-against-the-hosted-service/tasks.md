# Tasks

The sections follow the design's implementation cadence (D15): sections 1–4 are its
first round, the contract, the double, the CLI and the lane twin; sections 5–6 its
second, the live module; section 7 is the pause D2 and D15 name before pre-closeout,
receiving and evaluating the coordinator's evidence; section 8 is the closeout.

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
- [ ] 3.5 Give the harness package an integration level (implementation review 19
      F2, the owner's disposition): `e2e-tests/tests/integration/` for tests of the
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

## 5. The web client's evidence and the live run's settings

Delivers the parts of the live module a unit test can prove: reading and verifying the
web client's evidence file, and the module's `ACCOUNT` and `LIVE` settings with their
skips and failures. Implements D5, D11; requirement "The account login is verified live
against a prepared topology" (`test-compatibility`, added). Touches
`e2e-tests/tests/e2e/roles/helpers/` (a web-client evidence helper and
`live_verification.py`) and `e2e-tests/tests/unit/`.

- [ ] 5.1 Add the web-client evidence helper (D5): it reads the file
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
- [ ] 5.2 Read the live module's settings (D11): `ACCOUNT` `ISSUER`, `CLIENT_ID`,
      `SUBJECT`, `REFRESH_REUSE_GRACE_SECONDS`, `ISSUER_ENTRY` (parsed with the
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
- [ ] 5.3 Verification point: `make -C e2e-tests test-unit` (unit) passes;
      `change-workflow run pre-commit qualify-account-login-against-the-hosted-service`
      reports no failure.
      End-to-end: none in a lane; section 6's module uses both.

## 6. The live module and its topology requirements

Delivers `e2e_account_login_live`, in no lane, its topology requirements in prose, and
the roadmap's gap row. Implements D1, D2, D4, D5, D6, D9, D12, D14; requirement "The
account login is verified live against a prepared topology" (`test-compatibility`,
added). Touches a scenarios directory of its own under `e2e-tests/tests/e2e/roles/scenarios/`
outside `vms/`, so the VM lane's autouse host registration does not run for it;
`e2e-tests/pyproject.toml`; `e2e-tests/Makefile`; `e2e-tests/README.md`; and
`docs/development/ROADMAP.md`.

- [ ] 6.1 Write `e2e_account_login_live` (D1, D4, D6, D10): its prerequisites first —
      5.2's settings and provenance — then section 4's shared stages in the twin's
      order against the hosted issuer, the buyer's `[Account]` naming no CA bundle: the
      code-grant login, rotation and the superseded-token probe on its session, the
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
- [ ] 6.2 Register the marker `e2e_account_login_live` in `e2e-tests/pyproject.toml`
      as live evidence in no lane, and add it beside the other no-lane markers in
      `e2e-tests/Makefile`'s comment and lane selections, so no lane selects it.
      Verify: `scripts/tests/` and `e2e-tests/tests/unit/` cases holding the markers
      and lane selections pass; no lane target collects the module.
- [ ] 6.3 State the module's topology requirements in `e2e-tests/README.md`, "Live
      verification", beside its description, naming no infrastructure (D2, D4, D5,
      D6, D9, D11, D12): what it proves and its five observations; the hosted account
      service; the approval policy for a dedicated test client, registered in the
      development environment only, signing the test account in by both grants
      through the approval path a person's sign-in reaches, within the run's bound,
      and no other client; the issuer entry the deployment's registries pin; the test
      account, signed up and used through the hosted web client; the reuse grace; the
      web client's evidence file, the authority it addresses, and the pairing of its
      answer with its request; one SCM revision across the deployed services, the CLI
      under test and the web client's corpus; the run settings and provenance; and
      what the caller owes between runs — nothing reset at the account, sessions a
      failed run leaves which it may revoke. Verify: `make check-doc-citations
      CHANGE=qualify-account-login-against-the-hosted-service` and the public-content
      checks in `change-workflow run pre-commit` pass.
- [ ] 6.4 Add Goal 9's open-gap row in `docs/development/ROADMAP.md` — the login is
      unqualified against the hosted account service, owned by this change — and word
      its "Done when" to name this change's live evidence in place of "blocked on that
      service" (D14). Verify: the row links this change's directory.
- [ ] 6.5 Verification point: `make -C e2e-tests test-unit` (unit) passes; the module
      collects; `change-workflow run pre-commit
      qualify-account-login-against-the-hosted-service` reports no failure.
      End-to-end: `e2e_account_login_live`, in no lane: run by the coordinator against
      the topology it prepares (section 7), not by the pipeline. Nothing is owed to
      validation.

## 7. Live verification evidence

Delivers the coordinator's sanitized live verification summary in the change, and the
check that every observation is made. Implements D2, D13; requirement "The account
login is verified live against a prepared topology" (`test-compatibility`, added). This
section waits for the coordinator: it reads the requirements section 6 wrote, deploys
the hosted account service, the hosted web client and this repository's services
together in the development environment on one SCM revision, runs
`e2e_account_login_live` at the branch's code, and commits its summary. Touches the
change's directory under `docs/attachments/`.

- [ ] 7.1 Receive the coordinator's summary under `docs/attachments/`, in a directory
      named for this change: per observation — the code-grant login, the device-grant
      login, rotation, logout, the web client — made, failed or unproven naming what a
      skipped stage lacked; the provenance `SOURCE_REVISION`, `TARGET_ALIAS`,
      `ACCOUNT_SERVICE_REVISION` and `WEB_CLIENT_REVISION`, the last two opaque labels;
      the identifiers the stages logged; no hostname, private repository, private
      commit, token, credential or raw log (D13; `system-tests.md`, "Locally
      verifiable and external-topology scenarios";
      `repository-content.md`). Verify: the public-content checks pass in
      `change-workflow run pre-commit`, and the source revision is the branch's code at
      the run.
- [ ] 7.2 Confirm every observation made (D2). An unproven observation holds the change
      here for the deployment to meet the requirement it names; a failed comparison is
      reported to the producer and returns the change to design with the evidence; no
      fallback is written in advance. Verify: the summary states each of the five made.
- [ ] 7.3 Verification point: 7.1 and 7.2 hold.
      End-to-end: `e2e_account_login_live`, run by the coordinator, not by the
      pipeline. Nothing is owed to validation.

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
- [ ] 8.3 Documentation compliance: re-check D1–D15 against the placement rules and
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
      coordinator's run, in section 7's summary, not the pipeline's.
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
        (rotation, the grace, the CLI's serialized refresh); the double's rotation in
        `docs/development/TESTING.md`, "Private Service Dependencies" ("The VM lane's
        account service"), beside section 1's README.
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
