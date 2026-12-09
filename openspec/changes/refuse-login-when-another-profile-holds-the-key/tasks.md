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
      does; `rotate_profile`'s other-profile check now calls it. Unit
      (`test_profiles.py`): holder for a primary and a retained principal, `None` for an
      unknown principal, a retired principal, a retired profile, and a retired profile
      keeping a retained principal (built through the model, which admits it though no
      store function writes it) — passed. Differs from the plan: rotation's check had no
      test, so `test_rotation_refuses_a_replacement_another_profile_holds` is added; and
      for that last state, which only a hand-written store holds, rotation's check now
      follows the store's rule (a retired profile holds nothing) where the old loop
      refused, the one behaviour change.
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
      Done: one private `_validated_store` wraps the validation at all three sites
      (`_next_store`, `replace`, `update`), raising `ProfileStoreError("profile store
      candidate is invalid: <each error's message>")` chained to the `ValidationError`,
      never quoting the candidate's input. Unit (`test_profiles.py`, `add_profile`) and
      library integration (`test_profile_repository.py`, `replace` and `update` with an
      unvalidated `model_construct` candidate, store bytes unchanged) — passed;
      `change-workflow run test-before` shows the integration test failing at the base
      with pydantic's `ValidationError`. Existing `ValidationError` tests build the
      models directly and are unaffected.
- [x] 1.3 Bump `arkhai-kit-identity` from 0.7.0 to 0.8.0, a minor bump for the new public
      function (`docs/guidance/engineering/versioning.md`, "Semantic versioning" and "One
      bump per unit of work"; `docs/guidance/repository/package-versions.md`, "A version
      changes when its contents change"); move every exact `arkhai-kit-identity==0.7.0`
      pin to `==0.8.0`, `core/buyer`'s among them, and relock with `make lock`
      (`docs/guidance/repository/locks.md`). Verify: `make check-version-bumps` passes and
      `git grep -n 'arkhai-kit-identity==0.7.0' -- '*.toml'` prints nothing.
      Done: 0.8.0, 25 exact pins moved, `make lock` rewrote 56 locks, each diff only
      the identity version. `make check-version-bumps` passed; the grep prints nothing.
      The packages whose pin moved take no bump of their own: each is already bumped
      since the last release tag, so the pin changes only unreleased versions.
- [x] 1.4 Verification point. `make dist`, then `make -C kit/identity test` (unit and
      library integration) passes; `change-workflow run pre-commit
      refuse-login-when-another-profile-holds-the-key` reports no failure.
      End-to-end: none exercises `principal_holder` or the typed refusal directly, and
      none is owed: no lane drives a store into a broken invariant, and the unit and
      integration levels prove both.
      Done: `make dist` and `make -C kit/identity test` (704 passed); `change-workflow
      run pre-commit` passed — `make validate-local` (packaging, every suite: `make
      test` passed in 709s) and `make check-repository`. End-to-end confirmed: none.
      Handoff: `_validated_store` is the one place a store candidate is validated
      outside `_parse_store`; a later store path should go through it.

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
      Done. Unit (`test_profile_service.py`, real store file, secret-file provider):
      the account profile's name, state and binding, `None` for an unknown key and once
      retired — passed.
- [x] 2.2 In `create_account_profile`, before storing any secret, check
      `principal_holder` against the very store it replaces, beside its name and binding
      checks, and refuse with a `ProfileServiceError` naming the holding profile (D4).
      Verify: a unit test calls `create_account_profile` with a principal another active
      profile holds and shows the `ProfileServiceError`, no secret stored at either
      reference, and the store unchanged.
      Done: refuses "key <principal> is already held by profile '<name>'". Unit: the
      refusal, the provider's `store` never called (the registry wrapped in a
      `MagicMock`), neither secret file present, the store equal to before — passed;
      `test-before` at section 1's commit fails it (the store's refusal arrives only
      after both secrets are stored).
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
      Done: `_discard_stored(references, replacing=...)`; each site sets `replacing`
      immediately before `replace`, so a failure before it deletes what was stored
      without reading the store. Unit, a `ProfileRepository` subclass injected through
      the constructor whose next `replace` fails before or after writing the real file
      and whose loads can be capped: at each of the four sites, a failure after the
      write keeps every stored secret and the visible store names them; one before it
      deletes them; one before it with the reload refused keeps them; each re-raises
      its own `OSError` unchanged (12 cases); and a failure before `replace` with the
      store unreadable still deletes the generated secret — passed. `test-before` at
      section 1's commit fails the 8 keep cases, as it should, and passes the delete
      cases. The two named existing tests pass. Not proven: a store naming only some of
      the stored references, which no site produces.
- [x] 2.4 Bump `arkhai-core-buyer` from 0.10.1 to 0.11.0, a minor bump for the new
      public query (`versioning.md`, "Semantic versioning"), once for the change, so
      section 3 adds none; relock the projects installing it with `make lock`. Verify:
      `make check-version-bumps` passes.
      Done: 0.11.0; no exact pins exist on it, so `make lock` changed 10 locks, each
      only its version. `make check-version-bumps` passed.
- [x] 2.5 Verification point. `make dist`, then `make -C core/buyer test` (unit and
      integration) passes; `change-workflow run pre-commit
      refuse-login-when-another-profile-holds-the-key` reports no failure.
      End-to-end: `e2e_account_login` (VM lane) creates its account profile through
      `create_account_profile` and renews it through `renew_account_session`, so its pass
      is evidence that the success paths through the guard and the helper are unchanged;
      no scenario injects a failing replacement, and none is owed: the unit level proves
      the rule at each site.
      Done: `make dist` and `make -C core/buyer test` (310 passed); `change-workflow
      run pre-commit` passed — `make validate-local` (packaging, every suite: `make
      test` passed in 615s) and `make check-repository`. End-to-end confirmed as
      planned: `e2e_account_login`'s pass covers the success paths only.
      Handoff: `profile_holding` is what login's holder check calls; the guard in
      `create_account_profile` names the holder only by name, as a race backstop, so
      login composes the buyer-facing message itself.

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
      Done: `_writeback` takes a mutable `_HeldSession` and replaces its token as soon
      as `access_token` answers with a rotated one, before `write_back`. Application
      integration against the account double (`test_account_login.py`): the named
      existing test passes, and `test_a_failed_key_request_revokes_the_rotated_token`
      shows the revocation request carries the writeback refresh's rotated token, not
      the sign-in's — passed.
- [x] 3.2 Refuse a retired profile bound to the issuer and subject at both binding
      lookups, before the writeback and after `reconcile`, naming it, its binding, its
      retirement and the remedy of deleting it and logging in again, as D1's example
      gives the message (D1; scenario "The profile bound to the account is retired").
      Verify: an integration test in `test_account_login.py` logs in, retires the bound
      profile, logs in again, and shows the refusal, the session secret and store
      unchanged, and no certificate cached.
      Done: `_refuse_retired`, called inside the session lock after `bound_profile`
      reloads the binding, on both paths, so the first refuses before the writeback.
      Application integration: `test_a_retired_profile_bound_to_the_account_is_refused_not_renewed`
      (the exact message, no `/writeback` request, a `/revoke` sent, keyring, store and
      the first login's cached certificate unchanged) and
      `test_a_binding_retired_during_first_writeback_is_refused`, which retires the
      binding another login made during the first writeback, for the second lookup
      (the refusal, only the other login's two secrets stored, one revocation sent) —
      passed. The remedy's commands quote the profile name with `shlex.quote`, since a
      name may hold spaces.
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
      name check, and the name check refuses a retired profile in its own words.
      Application integration: under an earlier issuer with the default name taken
      (the full message and remedy, the name check's wording absent), bound to another
      account, bound to no account under another name, and the retired name (exact
      message), each with keyring and store unchanged; the named existing test passes
      — passed. Differs from D1's example: the retired name's refusal takes the
      composed layout every refusal of this check shares — "…is retired; nothing was
      stored, and <the session sentence>." with the remedy on its own line — since D3
      requires the session sentence in it.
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
      Done: `login` runs everything after `sign_in` in `_keep`, inside one
      `except ACCOUNT_FAILURES`; `_revoke_refused` revokes the held token and adds the
      outcome to the refusal, which is re-raised as the same object — a composed
      refusal (`_LoginRefusal`) places the sentence between what was refused and the
      remedy, any other refusal gets it appended to its message (`args` replaced, type
      and attributes kept). `ACCOUNT_FAILURES` moved from `cli.py` into
      `account_login`, so the CLI and login catch one tuple (outside the plan's file
      list; `cli.py` drops four imports only that tuple used). Application
      integration: the holder refusal's revocation (the rotated token revoked, the
      double holding no live session for the account), the rotated token after a
      failed key request, a revocation answered `503` stated in the composed holder
      refusal between what was refused and the remedy, the same failure appended to a
      `CredentialProviderError` the secret-file provider raised below login, which
      stays that exact type with its attributes, and the repeat login receiving
      another key revoking its session (only the first login's session left live) —
      passed. The composed refusals' wording is tested at integration level only, as
      the design's verification placed it. Not tested: that an
      interrupt or an untyped `OSError` revokes nothing, which follows from the
      `except` clause naming the four types only.
- [x] 3.5 Prove the refusal at the CLI. Verify: a `CliRunner` test in
      `test_account_login.py`, beside `test_market_login_and_logout`, runs `market login`
      with the default name held by a profile holding the account's key under another
      issuer and shows exit status 2, the refusal and its remedy on standard error, and
      no traceback.
      Done: `test_market_login_onto_a_key_held_under_an_earlier_issuer_refuses_without_a_traceback`,
      through the command module's factories as its neighbours are: exit 2, the
      refusal and `market profile retire account` on standard error, no traceback, the
      store unchanged — passed.
- [x] 3.6 Verification point. `make dist`, then `make -C core/buyer test` (unit and
      integration, the login cases against the account double, the CLI case through
      `CliRunner`) passes; `change-workflow run pre-commit
      refuse-login-when-another-profile-holds-the-key` reports no failure.
      End-to-end: `e2e_account_login` (VM lane) runs the code-grant and device-grant
      logins, rotation and logout through the changed login, so its pass is evidence that
      the success paths are unchanged; no scenario drives a refusal, and none is owed:
      the integration level against the account double proves each refusal and the
      revocation, as `marketplace-identity`'s login tests are placed.
      Done: `make dist` and `make -C core/buyer test` (320 passed); `change-workflow
      run pre-commit` passed — `make validate-local` (packaging, every suite: `make
      test` passed in 623s) and `make check-repository`. End-to-end confirmed as
      planned: `e2e_account_login`'s pass covers the success paths only.
      Handoff for closeout's promotion: the architecture's sentence "A failure after
      either secret is stored deletes what was stored" and its `--profile` sentence
      are now stale (4.9 names both); the refusal's wording lives in
      `_held_key_refusal`, `_refuse_retired` and `_LoginRefusal` in
      `account_login.py`.
      Fix, implementation round 1 (review 16, F1 and F2): F1, `access_token` now
      raises `RefreshAnswerRefused`, a new `AccountLoginError` subclass in
      `account_login`'s `__all__` carrying the rotated token, when a refresh answer
      holds no usable access token. `_writeback` holds that token before the refusal
      propagates, so the refused login revokes the newest token (D3 edited to say so).
      The new integration test
      `test_a_refresh_answer_without_an_access_token_revokes_the_token_it_rotated`
      substitutes the double's own refresh answer with the access token removed and
      asserts that the revocation carries the rotated token and that the token is in
      neither the message nor the repr. F2 (outside this section's plan, in
      `kit/identity`): the secret-file provider's exclusive create (`store` without
      `replace`, and `generate`) removes the file it created when the directory fsync
      after it fails, and re-raises the `OSError` unchanged (D6 edited). The new unit
      test `test_a_failed_directory_fsync_after_a_create_removes_the_created_secret`
      covers both operations. No further version bump: 0.8.0 and 0.11.0 are this
      change's unreleased bumps. The certificate refresh drops a refused answer's
      rotated token the same way. That predates this change, and the owner accepted
      leaving it, so it is recorded as an unowned row in `openspec/changes/README.md`.
      Evidence: unit (kit) `tests/unit/test_credentials.py`, 31 passed; integration
      (core/buyer) `test_account_login.py` with the unit suite, 292 passed.
      `change-workflow run test-before --at 525aa2a94` failed both new kit cases (the
      file remains) and the new login test (the revocation carried the sign-in token),
      as expected. `change-workflow run pre-commit` passed: after-functional-change
      (`make lock`, no lock changed), `make validate-local
      TREE=84d6c067262089ae3f35c7ad391ad4d24abdef6b` (dist-clean, check-packaging,
      `make test` passed in 645s), and `make check-repository`. An earlier run failed
      comment hygiene and task-references on a test comment that cited the RFC's
      section number; the comment was reworded. Fresh-context check: no breach. Taken:
      the redaction assertion, D6's sentence and 4.9's item for the provider rollback,
      and the test module's docstring naming every substituted answer. Declined: fixing
      the certificate refresh here (recorded as unowned, above).
      Fix, pre-closeout review 24 (F1 and F2; outside this section's plan, in
      `kit/identity`): F1, `KeyringCredentialProvider.store` reads the entry back when
      `set_password` raises an `Exception`. Holding the value written, the store
      returns; holding anything else, it raises `CredentialProviderError` chained to
      the backend's exception; when the read-back fails too, it re-raises the
      backend's exception unchanged, untyped, so login's handler does not revoke a
      token that may be stored. An interrupt from `set_password` is wrapped as before.
      D3, the design's verification and 4.9 now say so. F2, `_create_exclusive`'s
      docstring and D6 say only that removing the file is attempted, and that a
      removal that fails leaves an orphan secret no profile names; the code is
      unchanged. No further version bump: 0.8.0 is this change's unreleased bump of
      `arkhai-kit-identity`, and `core/buyer` changes only a test.
      Evidence: unit (kit) `tests/unit/test_credentials.py` — a write that raises
      after writing is stored, one that raises without writing is a
      `CredentialProviderError` with the old token kept, one whose read-back fails
      raises the backend's exception with no cause or context added — and `make -C
      kit/identity test`, 709 passed; integration (core/buyer)
      `test_a_repeated_login_whose_keyring_raises_after_writing_keeps_the_new_session`
      — the new token stored, no `/revoke` sent, both logins' sessions live at the
      double — and `make -C core/buyer test`, 322 passed. `change-workflow run
      test-before --at 0553cc2c1` failed the stored and untyped kit cases and the
      integration test (the login refused and revoked), and passed the
      provider-error case, which keeps the behaviour the fix preserves.
      `change-workflow run pre-commit` passed: after-functional-change, `make
      validate-local TREE=f985293562925abbfc4d19d4bd006a0f4327a00c` (dist-clean,
      check-packaging, `make test` passed in 639s), and `make check-repository`. An
      earlier run failed only because the tree changed under it. Fresh-context check:
      taken, `raise exc from None` replaced by a bare `raise`, which kept the
      backend's chain the docstring calls unchanged, and the verification paragraph
      no longer implying a delta scenario for the read-back. Declined: an interrupt
      raised inside `set_password` stays wrapped as `CredentialProviderError`, which
      predates this change and lies outside the decision.

## 4. Closeout

- [ ] 4.1 Comment hygiene: run `change-workflow check change-names
      refuse-login-when-another-profile-holds-the-key`, `change-workflow check
      task-references refuse-login-when-another-profile-holds-the-key` and `make
      check-comment-hygiene`, and confirm the comments the change added in
      `kit/identity/src/market_identity/profiles.py`,
      `core/buyer/src/core_buyer/profile_service.py` and
      `core/buyer/src/core_buyer/account_login.py` describe the current system; any
      finding returns the change to implementation.
- [ ] 4.2 Import placement: confirm the imports the change added in those files and its
      tests are at module level, or carry a comment giving their reason; `make
      check-local-imports` passes. One that should move returns the change to
      implementation.
- [ ] 4.3 Documentation compliance: re-check D1–D6 against `openspec/README.md`,
      "Documentation placement", and `AGENTS.md`, "Documentation placement"; confirm each
      permanent document 4.9 writes describes the current state with no wording relative
      to the change.
- [ ] 4.4 Narrative compression: shorten this list's notes to final behaviour, material
      validation evidence, deferred work and destinations, moving any rationale not
      already in `design.md` there first.
- [ ] 4.5 Roadmap currency: the change closes no gap row of `docs/development/ROADMAP.md`
      and changes no goal's state — Goal 9's account login paragraph states no refusal
      this change adds or removes; record that disposition in `design.md`'s promotion
      record.
- [ ] 4.6 Campaign index currency: update this change's row in
      `openspec/changes/README.md` to closeout's status and compress its notes; its
      campaign graph line (`add-buyer-account-login (archived) ──►
      refuse-login-when-another-profile-holds-the-key`) and the campaign's paragraph
      naming it stay; `make check-change-index` passes; record the update in the
      promotion record.
- [ ] 4.7 Packaging: run `make check-packaging` and resolve every failure; `make
      check-architecture-change CHANGE=refuse-login-when-another-profile-holds-the-key`
      passes. The change touches no `.agents/`, `.claude/` or `.codex/`, so `make
      check-agent-skills` is not owed.
- [ ] 4.8 End-to-end pipeline: record the pipeline run the latest passing validation
      gathered, with its result, and the scenario exercising the change's behaviour,
      `e2e_account_login` in the VM lane, from that validation's record; dispatch no run.
- [ ] 4.9 Promotion: write the permanent documents and complete `design.md`'s promotion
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
- [ ] 4.10 Guidance placement: the change adds or moves no guidance file; confirm the
      promoted text holds no rule belonging to another layer, and `make check-guidance`
      passes.
- [ ] 4.11 Documentation citations: run `make check-doc-citations
      CHANGE=refuse-login-when-another-profile-holds-the-key` and resolve every match,
      then `change-workflow openspec validate
      refuse-login-when-another-profile-holds-the-key --strict`.
- [ ] 4.12 Archival: `change-workflow openspec archive
      refuse-login-when-another-profile-holds-the-key -y`, merging the
      `marketplace-identity` delta into `openspec/specs/marketplace-identity/spec.md`;
      the index row then links to the archived directory.
