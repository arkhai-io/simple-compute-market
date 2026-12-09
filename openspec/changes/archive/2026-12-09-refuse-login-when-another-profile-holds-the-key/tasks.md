# Tasks

## 1. The kit finds a principal's holder and types the store's refusals

Delivers `principal_holder` and the store's invariant failing as `ProfileStoreError`
(D4), for "Durable local buyer profiles separate metadata from credentials" (scenario "A
mutation would give one active principal to two profiles"). Touches `kit/identity`
only: `src/market_identity/profiles.py`, `src/market_identity/__init__.py`, its unit and
integration tests, its `pyproject.toml`, and the exact pins on it.

- [x] 1.1 Add `principal_holder(store, principal)` to `market_identity.profiles` and
      export it from `market_identity`: the active profile holding `principal` among its
      non-retired principals (primary or retained), or `None`, the rule
      `ProfileStore.validate_store` applies; it takes a validated `ProfileStore` and
      `Identity` and checks no argument types at runtime (D4). As D4 allows,
      `rotate_profile`'s check that the replacement principal belongs to no other profile
      may call it, its behaviour and tests unchanged. Verify: unit tests in
      `kit/identity/tests/unit/test_profiles.py` show it returns the holder for a primary
      and for a retained principal, `None` for a retired principal and for any principal
      of a retired profile, and `None` for a principal no profile holds.
      Done: `principal_holder` compares by scheme and identifier, as `validate_store`
      does; `rotate_profile`'s other-profile check calls it, with the one behaviour
      change D4 records. Unit (`test_profiles.py`), passed: the holder for a primary
      and a retained principal; `None` for an unknown principal, a retired principal,
      a retired profile, and a retired profile keeping a retained principal; and
      `test_rotation_refuses_a_replacement_another_profile_holds`, added since
      rotation's check had no test.
- [x] 1.2 Raise the store's validation failures as `ProfileStoreError` (D4): the
      `ProfileStore` that `_next_store` builds, and the validation in
      `ProfileRepository.replace` and `update`, each chaining the validation error as
      `_parse_store` does, naming the invariant the candidate broke. Verify: a unit test in
      `test_profiles.py` shows `add_profile` of a profile holding another active
      profile's principal raises `ProfileStoreError` naming "an active principal may
      belong to only one profile"; an integration test in
      `kit/identity/tests/integration/test_profile_repository.py` shows `replace` and
      `update` with such a candidate raise `ProfileStoreError` and leave the store file's
      bytes unchanged; existing tests expecting `ValueError` still pass, since
      `ProfileStoreError` subclasses it.
      Done: one private `_validated_store` validates at `_next_store`, `replace` and
      `update`, raising `ProfileStoreError("profile store candidate is invalid: <each
      error's message>")` chained to the `ValidationError`, never quoting the
      candidate. Unit (`add_profile`) and library integration (`replace` and `update`,
      store bytes unchanged) — passed; `test-before` fails the integration test at the
      base.
- [x] 1.3 Bump `arkhai-kit-identity` from 0.7.0 to 0.8.0, a minor bump for the new public
      function (`docs/guidance/engineering/versioning.md`, "Semantic versioning" and "One
      bump per unit of work"; `docs/guidance/repository/package-versions.md`, "A version
      changes when its contents change"); move every exact `arkhai-kit-identity==0.7.0`
      pin to `==0.8.0`, `core/buyer`'s among them, and relock with `make lock`
      (`docs/guidance/repository/locks.md`). Verify: `make check-version-bumps` passes and
      `git grep -n 'arkhai-kit-identity==0.7.0' -- '*.toml'` prints nothing.
      Done: 0.8.0; 25 exact pins moved and 56 locks relocked, each diff only the
      identity version; `make check-version-bumps` passed and the grep prints nothing.
      The packages whose pin moved are already bumped since the last release tag, so
      they take no bump of their own.
- [x] 1.4 Verification point. `make dist`, then `make -C kit/identity test` (unit and
      library integration) passes; `change-workflow run pre-commit
      refuse-login-when-another-profile-holds-the-key` reports no failure.
      End-to-end: none exercises `principal_holder` or the typed refusal directly, and
      none is owed: no lane drives a store into a broken invariant, and the unit and
      integration levels prove both.
      Done: `make -C kit/identity test`, 704 passed; `change-workflow run pre-commit`
      passed. End-to-end: none, as planned. Handoff: `_validated_store` is the one
      place a store candidate is validated outside `_parse_store`.

## 2. The profile service answers the holder, guards the write, and keeps visible secrets

Delivers `BuyerProfileService.profile_holding`, the race guard in
`create_account_profile` (D4), and the cleanup rule at its four sites (D6), for
"Durable local buyer profiles separate metadata from credentials" (scenario "A store
replacement fails after it became visible"). Touches `core/buyer`:
`src/core_buyer/profile_service.py`, `tests/unit/test_profile_service.py`, its
`pyproject.toml` and the locks installing it.

- [x] 2.1 Add `BuyerProfileService.profile_holding(principal)`, `principal_holder` over
      a fresh load, beside `account_profile` and `profile_named` (D4). Verify: a unit test
      in `core/buyer/tests/unit/test_profile_service.py` shows it returns the active
      holder with its name, state and account binding, and `None` once that profile is
      retired.
      Done. Unit (real store file, secret-file provider): the holder's name, state and
      binding, and `None` for an unknown key and once retired — passed.
- [x] 2.2 In `create_account_profile`, before storing any secret, check
      `principal_holder` against the very store it replaces, beside its name and binding
      checks, and refuse with a `ProfileServiceError` naming the holding profile (D4).
      Verify: a unit test calls `create_account_profile` with a principal another active
      profile holds and shows the `ProfileServiceError`, no secret stored at either
      reference, and the store unchanged.
      Done: refuses "key <principal> is already held by profile '<name>'". Unit: the
      refusal, the provider's `store` never called, neither secret file present, the
      store unchanged — passed; `test-before` at section 1's commit fails it.
- [x] 2.3 Add one private service helper applying D6's rule after `replace` raises:
      reload the store and delete only the references it stored that the reloaded store
      does not name (as `profile_credential_references` lists them), deleting nothing
      when the reload fails, and re-raise the original exception unchanged. Use it at
      the four sites — `create` with a generated key, `rotate`'s replacement key,
      `create_account_profile`, and `renew_account_session` when the session had ended
      (D6). Verify: unit tests in `test_profile_service.py`, at each of the four sites,
      show a `replace` that writes the store and then raises `OSError` keeping every
      secret the visible store names and re-raising that `OSError`; one that raises
      before writing deleting the secrets it stored; and a failing reload deleting
      nothing. The existing `test_generated_file_secret_is_cleaned_when_metadata_commit_fails`
      and `test_cleanup_failure_returns_only_bounded_reference` still pass.
      Done: `_discard_stored(references, replacing=...)`, `replacing` set immediately
      before `replace`, so a failure before it deletes what was stored without reading
      the store. Unit, at each of the four sites through an injected
      `ProfileRepository` subclass: a failure after the write keeps every stored
      secret, the visible store naming them; one before it deletes them; one before it
      with the reload refused keeps them; each re-raises its own `OSError` (12 cases);
      and a failure before `replace` with the store unreadable deletes the generated
      secret — passed; `test-before` fails the 8 keep cases. The two named existing
      tests pass. Not proven: a store naming only some of the stored references, which
      no site produces.
- [x] 2.4 Bump `arkhai-core-buyer` from 0.10.1 to 0.11.0, a minor bump for the new
      public query (`versioning.md`, "Semantic versioning"), once for the change, so
      section 3 adds none; relock the projects installing it with `make lock`. Verify:
      `make check-version-bumps` passes.
      Done: 0.11.0; no exact pins exist on it, so 10 locks changed, each only its
      version; `make check-version-bumps` passed.
- [x] 2.5 Verification point. `make dist`, then `make -C core/buyer test` (unit and
      integration) passes; `change-workflow run pre-commit
      refuse-login-when-another-profile-holds-the-key` reports no failure.
      End-to-end: `e2e_account_login` (VM lane) creates its account profile through
      `create_account_profile` and renews it through `renew_account_session`, so its pass
      is evidence that the success paths through the guard and the helper are unchanged;
      no scenario injects a failing replacement, and none is owed: the unit level proves
      the rule at each site.
      Done: `make -C core/buyer test`, 310 passed; `change-workflow run pre-commit`
      passed. End-to-end: `e2e_account_login`'s pass covers the success paths only, as
      planned.

## 3. Login refuses a held key or a retired binding and revokes its session

Delivers the holder refusal, the retired bound profile's refusal and the name refusal's
rewording (D1, D2), the revocation of a refused login's session, with the rotated token
held as soon as the refresh answers (D3), and login's use of `profile_holding` (D4), for
"Login writes the account key into an account-bound profile". Touches `core/buyer`:
`src/core_buyer/account_login.py`, and `tests/integration/test_account_login.py`.

- [x] 3.1 Split `_writeback` into its two steps in `login`: request the writeback
      token, holding the rotated refresh token as soon as the refresh answers, then fetch
      the key, `AccountServiceClient`'s interface unchanged (D3). Verify: the existing
      `test_login_stores_the_refresh_token_returned_by_the_writeback_grant` passes; 3.4's
      test shows the rotated token is the one revoked after a failed key request.
      Done: `_writeback` holds a mutable `_HeldSession`, replacing its token as soon
      as `access_token` answers with a rotated one, before `write_back`. Integration
      against the account double: the named test passes, and
      `test_a_failed_key_request_revokes_the_rotated_token` shows the revocation
      carrying the rotated token — passed.
- [x] 3.2 Refuse a retired profile bound to the issuer and subject at both binding
      lookups, before the writeback and after `reconcile`, naming it, its binding, its
      retirement and the remedy of deleting it and logging in again, as D1's example
      gives the message (D1; scenario "The profile bound to the account is retired").
      Verify: an integration test in `test_account_login.py` logs in, retires the bound
      profile, logs in again, and shows the refusal, the session secret and store
      unchanged, and no certificate cached.
      Done: `_refuse_retired`, inside the session lock after `bound_profile` reloads
      the binding, on both paths. Integration:
      `test_a_retired_profile_bound_to_the_account_is_refused_not_renewed` (the exact
      message, no `/writeback`, a `/revoke` sent, keyring, store and cached
      certificate unchanged) and
      `test_a_binding_retired_during_first_writeback_is_refused` (the second lookup) —
      passed.
- [x] 3.3 On the first-login path, after `reconcile` and the second binding lookup and
      before the name check, refuse when `profile_holding` finds a holder, with D1's one
      message: the key, the holder and its binding ("bound to this account at
      <issuer>", "bound to account <subject> at <issuer>", or "bound to no account"),
      "nothing was stored", D3's sentence, and the remedy — retire the holder, then
      `market login --profile <another name>` or delete the retired holder to reuse its
      name when the name the new profile would take is the holder's, or else retire it
      and run `market login` again (D1, D2). Reword the name check for a retired profile
      under that name, as D1's example gives it, keeping its wording for an active one.
      Verify: integration tests show the refusal for a holder bound to the same account
      under another issuer with the default name taken (scenario "A profile bound to the
      account under an earlier issuer holds the key"), for one bound to another account,
      and for one bound to no account under another name (scenario "A profile bound to
      no account holds the key"), each with its message and remedy, the holder unchanged
      and nothing stored at any new reference; the retired name's refusal (scenario
      "Login would take a retired profile's name"); and the existing
      `test_login_naming_a_profile_holding_another_key_refuses` still passing.
      Done: `_held_key_refusal` composes the message; the holder check precedes the
      name check, which refuses a retired profile in its own words, in the layout D1
      records. Integration: under an earlier issuer with the default name taken, bound
      to another account, bound to no account under another name, and the retired
      name, each with its message and keyring and store unchanged; the named existing
      test passes — passed.
- [x] 3.4 Run everything `login` does after `sign_in` returns inside one handler that,
      on an `AccountLoginError`, `ProfileServiceError`, `ProfileStoreError` or
      `CredentialProviderError`, revokes the newest refresh token login holds through
      `AccountServiceClient.revoke` and raises the refusal, saying the session was
      revoked; a revocation that fails adds one sentence naming the issuer and the
      failure and that the session is not kept here and lapses at the account service,
      the refusal and its type unchanged; an interrupt and an untyped `OSError` revoke
      nothing (D3). Verify: integration tests show the holder refusal's revocation at the
      double; a key request failing after the refresh rotated the token sending the
      rotated token, not the sign-in's, in its revocation request, asserted on the token
      the transport records; a revocation answered `503` reported after the refusal
      (scenario "A refused login's session cannot be revoked"); and the repeat login
      receiving another key revoking its session (scenario "A repeated login receives
      another key").
      Done: `login` runs everything after `sign_in` in `_keep`, inside one `except
      ACCOUNT_FAILURES`; `_revoke_refused` revokes the held token and adds the outcome
      to the refusal, re-raised as the same object (D3). `ACCOUNT_FAILURES` moved from
      `cli.py` into `account_login`, outside the planned files. Integration: the
      holder refusal's revocation, the rotated token after a failed key request, a
      revocation answered `503` stated in the composed refusal, the same failure
      appended to a `CredentialProviderError` that keeps its type and attributes, and
      the repeat login receiving another key revoking its session — passed. Not
      tested: that an interrupt or an untyped `OSError` revokes nothing, which follows
      from the `except` clause naming the four types only.
- [x] 3.5 Prove the refusal at the CLI. Verify: a `CliRunner` test in
      `test_account_login.py`, beside `test_market_login_and_logout`, runs `market login`
      with the default name held by a profile holding the account's key under another
      issuer and shows exit status 2, the refusal and its remedy on standard error, and
      no traceback.
      Done:
      `test_market_login_onto_a_key_held_under_an_earlier_issuer_refuses_without_a_traceback`:
      exit 2, the refusal and `market profile retire account` on standard error, no
      traceback, the store unchanged — passed.
- [x] 3.6 Verification point. `make dist`, then `make -C core/buyer test` (unit and
      integration, the login cases against the account double, the CLI case through
      `CliRunner`) passes; `change-workflow run pre-commit
      refuse-login-when-another-profile-holds-the-key` reports no failure.
      End-to-end: `e2e_account_login` (VM lane) runs the code-grant and device-grant
      logins, rotation and logout through the changed login, so its pass is evidence that
      the success paths are unchanged; no scenario drives a refusal, and none is owed:
      the integration level against the account double proves each refusal and the
      revocation, as `marketplace-identity`'s login tests are placed.
      Done: `make -C core/buyer test`, 320 passed; `change-workflow run pre-commit`
      passed. End-to-end: `e2e_account_login`'s pass covers the success paths only, as
      planned.
      Fix, implementation round 1 (review 16, F1 and F2): `access_token` raises
      `RefreshAnswerRefused`, carrying the rotated token, for a refresh answer with no
      usable access token, and `_writeback` holds that token before the refusal
      propagates (D3); outside this section's plan, the secret-file provider's
      exclusive create attempts to remove the file it created when the directory fsync
      after it fails (D6). Evidence:
      `test_a_refresh_answer_without_an_access_token_revokes_the_token_it_rotated` and
      `test_a_failed_directory_fsync_after_a_create_removes_the_created_secret` pass,
      and fail under `test-before --at 525aa2a94`; `change-workflow run pre-commit`
      passed. Deferred: the certificate refresh's dropped rotated token, an unowned
      row in `openspec/changes/README.md` (D3).
      Fix, pre-closeout review 24 (F1 and F2; outside this section's plan, in
      `kit/identity`): `KeyringCredentialProvider.store` reads the entry back when
      `set_password` raises, as D3 records; `_create_exclusive`'s docstring and D6 say
      removal is attempted. Evidence: three kit unit cases in `test_credentials.py`
      (`make -C kit/identity test`, 709 passed) and
      `test_a_repeated_login_whose_keyring_raises_after_writing_keeps_the_new_session`
      (`make -C core/buyer test`, 322 passed), each failing as expected under
      `test-before --at 0553cc2c1`; `change-workflow run pre-commit` passed. No
      further version bump: 0.8.0 and 0.11.0 are this change's unreleased bumps.

## 4. Closeout

- [x] 4.1 Comment hygiene: run `change-workflow check change-names
      refuse-login-when-another-profile-holds-the-key`, `change-workflow check
      task-references refuse-login-when-another-profile-holds-the-key` and `make
      check-comment-hygiene`, and confirm the comments the change added in
      `kit/identity/src/market_identity/profiles.py`,
      `core/buyer/src/core_buyer/profile_service.py` and
      `core/buyer/src/core_buyer/account_login.py` describe the current system; any
      finding returns the change to implementation.
      Done: `change-workflow check change-names` and `check task-references` passed,
      and `make check-comment-hygiene` passed. The comments and docstrings the change
      added in those files, in `kit/identity/src/market_identity/credentials.py` and
      in `core/buyer/src/core_buyer/cli.py` describe the current system; none names a
      change, review or task, or records history.
- [x] 4.2 Import placement: confirm the imports the change added in those files and its
      tests are at module level, or carry a comment giving their reason; `make
      check-local-imports` passes. One that should move returns the change to
      implementation.
      Done: every import the change added, in source and tests, is at module level;
      `make check-local-imports` passed.
- [x] 4.3 Documentation compliance: re-check D1–D6 against `openspec/README.md`,
      "Documentation placement", and `AGENTS.md`, "Documentation placement"; confirm each
      permanent document 4.9 writes describes the current state with no wording relative
      to the change.
      Done: D1–D6 sit where the placement tables put them — behaviour in
      `marketplace-identity/spec.md` by the archive, rationale and boundaries in its
      `architecture.md`, D5 nowhere permanent. The paragraphs 4.9 writes describe the
      current state with no wording relative to the change;
      `docs/buyer-quickstart.md`'s login paragraph stays true and is unchanged.
- [x] 4.4 Narrative compression: shorten this list's notes to final behaviour, material
      validation evidence, deferred work and destinations, moving any rationale not
      already in `design.md` there first.
      Done: sections 1–3's notes shortened to behaviour, evidence, deferrals and
      handoffs. Moved to `design.md` first: rotation's one behaviour change (D4); the
      retired name's refusal layout and the quoting of names (D1); `ACCOUNT_FAILURES`
      shared with the CLI, the refusal's message composition, the interrupt left
      wrapped and the deferred certificate refresh defect (D3).
- [x] 4.5 Roadmap currency: the change closes no gap row of `docs/development/ROADMAP.md`
      and changes no goal's state — Goal 9's account login paragraph states no refusal
      this change adds or removes; record that disposition in `design.md`'s promotion
      record.
      Done: no goal is affected; Goal 9's account-login paragraph states no refusal
      this change adds or removes, and no gap row is closed. Recorded in the promotion
      record.
- [x] 4.6 Campaign index currency: update this change's row in
      `openspec/changes/README.md` to closeout's status and compress its notes; its
      campaign graph line (`add-buyer-account-login (archived) ──►
      refuse-login-when-another-profile-holds-the-key`) and the campaign's paragraph
      naming it stay; `make check-change-index` passes; record the update in the
      promotion record.
      Done: the row is `in closeout` with compressed notes naming the promotion; the
      graph line and the campaign's paragraph stay; `change-workflow check index` and
      `make check-change-index` passed. The link to the archived directory is set at
      4.12. Recorded in the promotion record.
- [x] 4.7 Packaging: run `make check-packaging` and resolve every failure; `make
      check-architecture-change CHANGE=refuse-login-when-another-profile-holds-the-key`
      passes. The change touches no `.agents/`, `.claude/` or `.codex/`, so `make
      check-agent-skills` is not owed.
      Done: `change-workflow run pre-archive` passed at 575039945: `make
      check-packaging` (every check OK) and `make check-architecture-change
      CHANGE=refuse-login-when-another-profile-holds-the-key` (owns no architecture
      row). No `.agents/`, `.claude/` or `.codex/` path touched, so `make
      check-agent-skills` is not owed.
- [x] 4.8 End-to-end pipeline: record the pipeline run the latest passing validation
      gathered, with its result, and the scenario exercising the change's behaviour,
      `e2e_account_login` in the VM lane, from that validation's record; dispatch no run.
      Done, from `reviews/34-validation.md` (passed, at 575039945, the pre-closeout
      fix commit, which this closeout's commit carries unchanged in code): pipeline
      run 48375968064, workflow `e2e.yml`, success — e2e-vm 1246 passed,
      `e2e_account_login` stages 00–03 passed; e2e-apicredits 4 passed; bare-metal and
      the native Ansible gate passed. Local (`make test`) and helm passed;
      `e2e_account_login` is not served by the Helm charts, so it ran in the VM lane
      only. No section names an `Owed by validation:` line, so no observation is owed.
- [x] 4.9 Promotion: write the permanent documents and complete `design.md`'s promotion
      record:
      - `openspec/specs/marketplace-identity/architecture.md`, "Account login and the
        account service": login refuses a key another profile holds, before its name
        check, naming the holder and the remedy of retiring it (D1); a retired bound
        profile is refused, never renewed, and deleting it is the way back (D1); a
        profile bound under another issuer is retired rather than rebound, and an account
        binding is fixed once bound (D2); a refused login revokes the session it obtained,
        best effort, holding the rotated token from the refresh's answer, a refused
        answer's included through `RefreshAnswerRefused` (D3), and never on a write
        whose outcome is unknown, the keyring provider reading its entry back when a
        write raises (D3); the
        sentence "A failure after either secret is stored deletes what was stored" and the
        `--profile` sentence revised to the new rules (D1, D6).
      - `openspec/specs/marketplace-identity/architecture.md`, "Local buyer profile
        boundary": `principal_holder` as the one rule for a principal's holder, used by
        login, the profile service's guard and the store, and the store's invariant
        failing as `ProfileStoreError` (D4); a failed mutation deleting only the secrets
        the store as it stands does not name, and the secret-file provider attempting to
        remove a file it created exclusively when the directory fsync after it fails
        (D6); the keyring provider's read-back after a write that raises (D3).
      - `openspec/specs/marketplace-identity/spec.md`, "Durable local buyer profiles
        separate metadata from credentials" (D4, D6) and "Login writes the account key
        into an account-bound profile" (D1, D3), written by the archive's merge.
      - D5: no permanent destination. `docs/buyer-quickstart.md` gains nothing, as the
        proposal records (D2). `marketplace-identity` has no `index.md`, so no index
        entry is written; `make check-spec-index
        CHANGE=refuse-login-when-another-profile-holds-the-key` passes.
      Done: `marketplace-identity/architecture.md`, "Account login and the account
      service": the holder refusal before the name check and its remedy, the name
      check's two refusals, a binding fixed once bound and the earlier issuer's
      profile retired rather than rebound, the retired bound profile refused at both
      lookups, the cleanup rule, and the revocation of a refused login's session with
      `RefreshAnswerRefused` and the untyped failures it does not revoke on; the stale
      `--profile` and cleanup sentences replaced. "Local buyer profile boundary":
      `principal_holder` and its three callers, the store's invariant failing as
      `ProfileStoreError`, the cleanup rule, the secret-file provider's attempted
      removal and the keyring provider's read-back. `spec.md` by the archive's merge
      (4.12). The promotion record is complete, with anchors. `make check-spec-index
      CHANGE=refuse-login-when-another-profile-holds-the-key` passed.
- [x] 4.10 Guidance placement: the change adds or moves no guidance file; confirm the
      promoted text holds no rule belonging to another layer, and `make check-guidance`
      passes.
      Done: the change touched no guidance file; the promoted text is the capability's
      companion, a description, holding no rule of another layer. `change-workflow
      check guidance` and `make check-guidance` passed.
- [x] 4.11 Documentation citations: run `make check-doc-citations
      CHANGE=refuse-login-when-another-profile-holds-the-key` and resolve every match,
      then `change-workflow openspec validate
      refuse-login-when-another-profile-holds-the-key --strict`.
      Done: `change-workflow check citations` and `make check-doc-citations
      CHANGE=refuse-login-when-another-profile-holds-the-key` passed; `change-workflow
      openspec validate refuse-login-when-another-profile-holds-the-key --strict`:
      valid.
- [x] 4.12 Archival: `change-workflow openspec archive
      refuse-login-when-another-profile-holds-the-key -y`, merging the
      `marketplace-identity` delta into `openspec/specs/marketplace-identity/spec.md`;
      the index row then links to the archived directory.
      Done: `change-workflow openspec archive
      refuse-login-when-another-profile-holds-the-key -y` merged the delta (2
      requirements modified) and moved the change to
      `openspec/changes/archive/2026-12-09-refuse-login-when-another-profile-holds-the-key/`;
      each modified requirement appears once in `marketplace-identity/spec.md`, word
      for word as the delta states it, and nothing else changed. The index row links
      the archived directory.
