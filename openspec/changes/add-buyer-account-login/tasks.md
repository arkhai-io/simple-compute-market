# Tasks

Each section bumps the version of every package whose contents it changes, as
[`package-versions.md`, "A version changes when its contents change"](../../../docs/guidance/repository/package-versions.md#a-version-changes-when-its-contents-change)
requires, refreshes the locks its dependency changes need (`make lock`, the
after-functional-change hook), and places the imports it adds at module level
([`dependencies-python.md`, "Imports go at module level"](../../../docs/guidance/engineering/dependencies-python.md#imports-go-at-module-level)).

## 1. The identity kit: account certificates, `Market-Account`, evidence, and the providers' `store`

Delivers the pure pieces every authority and client shares: the thumbprint, certificate
verification, `Market-Account` in the version 3 profile, the evidence record's
`account`, the refusal code, and the providers' `store` (D3, D7, D8's bound, D13, D16;
"An account certificate binds an Ed25519 key to an Arkhai account", "Body-bound
authenticated request and response version", "A signed message retained as evidence
verifies offline as a record", "Buyer credential providers are exact and closed").
Touches `kit/identity` only: `src/market_identity/` (`wire.py`, `http_profile.py`,
`records.py`, `evidence.py`, `credentials.py`, a new `accounts.py`, `__init__.py`),
its packaged `fixtures/`, `pyproject.toml`, and `tests/unit/`.

- [ ] 1.1 Add `joserfc` to `kit/identity`'s dependencies and its `allowed-dependencies`, and add a new `market_identity/accounts.py` holding `account_thumbprint(principal)` — the RFC 7638 thumbprint of `{"crv":"Ed25519","kty":"OKP","x":<identifier>}`, refusing an EIP-191 principal — `AccountIssuer` (issuer, audience, Ed25519 JWKs with `kid`, `max_lifetime_seconds`), `AccountView` (issuer, subject, principal, `expires_at`), and `verify_account_certificate(token, *, principal, issuers, now)` returning an `AccountView` or a refusal naming the first failed check in D7's order (`malformed`, `principal_scheme`, `issuer_not_trusted`, `signature`, `audience`, `expired`, `lifetime`, `not_bound`), accepting only `typ` `at+jwt`, `alg` `EdDSA`, `now < exp <= now + max_lifetime_seconds`, `iat` and `sub` present and `iat` not compared, and ignoring unread claims (D3, D8, D13); export them from `market_identity`. Verify with a new unit suite `tests/unit/test_account_certificates.py` covering every scenario of "An account certificate binds an Ed25519 key to an Arkhai account": a bound certificate's view, another key's `not_bound`, `exp` equal to `now` as `expired`, an untrusted issuer and an unlisted `kid`, `exp` 7200 s ahead under a 3600 bound as `lifetime`, a future `iat` with a 30-minute `exp` refused, a fresh certificate from an issuer 300 s ahead accepted at a 2100 bound, an ignored `roles` claim, and an EIP-191 signer as `principal_scheme`.
- [ ] 1.2 Publish the certificate vectors the verifier and the hosted account service share — signed with a committed, labelled development key, one per check and one valid — under `kit/identity/src/market_identity/fixtures/account_certificates/`, and drive 1.1's suite from them (D2's "requirements and test vectors", D12). Verify that `tests/unit/test_fixtures.py` loads every vector and that each vector's expected result is the verifier's.
- [ ] 1.3 Add `MARKET_ACCOUNT` to `wire.py`, `ACCOUNT_CERTIFICATE_REFUSED` (`account_certificate_refused`) to `RefusalCode`, and `ACCOUNT` to `RecordField`; in `http_profile.py`, cover `market-account` after `market-request-origin` and before `content-digest`, give a request addressed by `Market-Audience` exactly four covered lists (resource × account) while a `@target-uri` delivery keeps its two and responses are unchanged, add `account: str | None` to `sign_market_request`, return the covered value on `VerifiedRequest`, add `Market-Account` to the signed-only fields a public request may not carry, and leave it out of `request_hash` (D7, D16; "Body-bound authenticated request and response version"). Verify in `tests/unit/test_http_profile.py` and `tests/unit/test_wire.py`: a request carrying `Market-Account` verifies under its list and fails when the value is replaced; `market-account` after `content-digest` is malformed; a delivery carrying it is malformed; `is_public_request` refuses it; and two requests differing only in their certificate, or in carrying one, share a request hash.
- [ ] 1.4 Add `account` to the request record exactly when the request carried `Market-Account`, rebuild the signature base with it in `_rebuild_request_headers`, and verify it through the evidence operation (D7; "A signed message retained as evidence verifies offline as a record"). Verify in `tests/unit/test_records.py` and `tests/unit/test_evidence.py` that a record keeping `account` verifies, the same record without it fails, and a record of a request without one carries no `account` member.
- [ ] 1.5 Give the keyring and secret-file providers a `store` operation for a key or a refresh token delivered at login, under the profile's exact reference with generation's owner, mode and no-follow checks, and make the environment provider refuse it (D9; "Buyer credential providers are exact and closed"). Verify in `tests/unit/test_credentials.py`: a stored secret file is owner-only, not created through a symlink, and loads the same principal; a keyring store round-trips; the environment provider refuses and writes nothing.
- [ ] 1.6 Verification point: `make -C kit/identity test` passes (unit), and `change-workflow run pre-commit add-buyer-account-login` reports no failure. End-to-end: none exercises this section alone; the account-login lane scenario of section 10 (`e2e_account_login`) carries a certificate end to end once deployed.

## 2. The admission core authenticates the signer's account at every authority

Delivers account authentication in `AdmissionCore`, with the refusal and the admitted
account, so every authority verifies a present certificate or refuses it (D7, D16;
"Every authority authenticates the signer's account in its admission core"). Touches
`kit/authenticated-requests` (`src/market_authenticated_requests/core.py`,
`__init__.py`, `pyproject.toml`, `tests/integration/`) and adds a test in
`core/storefront/tests/integration/`; the storefront core, compute provisioning and the
API-credits service pass no issuers and change no code.

- [ ] 2.1 Give `AdmissionCore` an `account_issuers: Sequence[AccountIssuer] = ()` argument; in `admit`, after the role and trust checks and before the replay reservation, verify a present `Market-Account` with `verify_account_certificate` at the core's clock, refuse a failure with a signed 401 `{"code": "account_certificate_refused", "check": <check>}` bound to the route, and carry the verified `AccountView` on `Admitted.account` (`None` with no certificate); add `kit/identity`'s floor for the new names to the kit's dependencies (D7). Verify with a library-integration suite `tests/integration/test_account_authentication.py` over the stepping harness: a bound certificate admitted with its account; each check refused signed with its `check`, before any replay row is written; an authority with no issuers refusing a valid certificate as `issuer_not_trusted`; a request with no certificate admitted with `account` `None`.
- [ ] 2.2 Prove D16 at the core: a `RECORDED` route's exact retry re-signed with a refreshed certificate after the first one expired is answered from its recorded outcome, and one re-signed with no certificate likewise, neither as changed reuse; a `RERUN` route's retry is verified again (D16; the scenario "An exact retry carries a refreshed certificate"). Verify in `tests/integration/test_account_authentication.py`.
- [ ] 2.3 Prove an authority trusting no issuer at application level: a request to the composed storefront carrying a valid certificate is refused with a signed 401 `account_certificate_refused`, `issuer_not_trusted`, that its typed client verifies, and no handler runs (D7, D14; the scenario "An authority trusting no issuer receives a certificate"). Verify with a new case in `core/storefront/tests/integration/test_admission.py` (application integration through the typed client).
- [ ] 2.4 Verification point: `make -C kit/authenticated-requests test` (unit and library integration) and `make -C core/storefront test` pass, and `change-workflow run pre-commit add-buyer-account-login` reports no failure. End-to-end: no existing scenario carries a certificate; `e2e_account_login` (section 10) exercises the registry's authentication once deployed, and no scenario is owed for the storefront's refusal, which no deployed client provokes.

## 3. The registry's account issuers and its write rule

Delivers `REGISTRY_ACCOUNT_ISSUERS` passed to the registry's admission core, and
`admit_write` deciding every write by D4's table (D4, D5, D10, D11; "Registry writes are
admitted by a fixed rule over write keys and authenticated accounts", "A registry pins
the keys of the account issuers it trusts"). Touches `core/registry`
(`src/core_registry/config.py`, `api/admission.py`, `api/api_key_auth.py`,
`api/listing_routes.py`, `api/publisher_routes.py`, `tests/unit/`,
`tests/integration/`) and the registry's lane and local profiles.

- [ ] 3.1 Add `account_issuers` to the registry's settings, read from `REGISTRY_ACCOUNT_ISSUERS` as a JSON list of D5's entries, refusing at startup, naming the entry, a malformed entry, a duplicate issuer, a non-`https` issuer, a non-Ed25519 key, a `kid` repeated within an entry, and a `max_lifetime_seconds` that is not an integer of at least 2100 (3600 when absent); pass the issuers to `registry_core` as its `account_issuers` (D5, D11; "A registry pins the keys of the account issuers it trusts"). Verify in `tests/unit/test_config_profiles.py`: each refusal, including 2099 refused, and a valid two-key entry parsed.
- [ ] 3.2 Replace `require_write_access` with `admit_write(admitted, request, db, *, accounts: bool) -> WriteAdmission` (`granted_by` of `open`, `write_key` or `account`, and the authenticated `account`), implementing D4's table: the open gate admits every write ignoring any key; a valid write-scoped key grants whatever account is present; an invalid or revoked key is today's signed 401 and a read-scoped key today's 403, never falling back to an account; no key grants to an authenticated account only where `accounts` is true; otherwise a signed 403 `admission_required` whose `accepts` is `["write_key"]` or `["write_key", "account"]`; add `admission_required` to the registry's refusal codes (D4, D10). Call it with `accounts=False` from the five write routes — listing publication, update and deletion, publisher rotation and retirement (D4).
- [ ] 3.3 Prove the write rule at application level through the typed client, on the composed registry with a route the tests mount that calls `admit_write(..., accounts=True)`, and on the real listing routes: every scenario of "Registry writes are admitted by a fixed rule over write keys and authenticated accounts" — open admission, an account admitted with its subject returned, a listing publication carrying an account and no key refused `accepts: ["write_key"]` and nothing published, a gated write with no grant refused `accepts: ["write_key", "account"]`, a revoked key beside an account refused 401, a valid key with an account returned as `write_key` with the account — and the startup and verification scenarios of "A registry pins the keys of the account issuers it trusts": rotation by overlap, a plain-HTTP issuer refusing startup, an unlisted issuer key refused, 2099 refused, and a fresh certificate from an issuer 300 s ahead accepted at 2100 (D4, D5, D14). Verify with a new integration suite `tests/integration/test_write_admission.py`, and update `tests/integration/test_api_keys.py` for the gated no-key refusal's new 403 `admission_required`.
- [ ] 3.4 Verification point: `make -C core/registry test` (unit and application integration) passes, and `change-workflow run pre-commit add-buyer-account-login` reports no failure. End-to-end: `e2e_account_login` (section 10) authenticates an account at the lane's registry; no scenario exercises a gated write granted to an account until `add-buyer-compute-rfqs`' posting lane, and none is owed here (D14).

## 4. The descriptor's `accountIssuers` and `writeAdmission`, and the chart

Delivers the descriptor's two statements and the chart value that configures the issuers
(D6, D11; "Registry self-description is authority-authenticated"). Touches
`core/src/market_core/registry_descriptor.py`,
`core/registry/src/core_registry/registry_descriptor.py`, their tests, and
`helm/charts/registry/` (`values.yaml`, `templates/configmap.yaml`, the schema) with
`helm/values.schema.json` and the chart render tests.

- [ ] 4.1 Add `account_issuers` (`accountIssuers`, a list of `https` issuer URLs) and `write_admission` (`writeAdmission`, `{"gated": bool}`) to the strict `RegistryDescriptor`, both always present, and build them from the registry's `account_issuers` and `require_write_api_key` (D6). Verify in `core/tests/unit` for the carrier and in `core/registry/tests/unit/test_registry_descriptor.py` and `tests/integration/test_registry_descriptor.py`: a gated registry trusting an issuer declares it and `gated` true; a registry trusting none declares `[]` and `gated` false; the signed descriptor still verifies by its bootstrap client.
- [ ] 4.2 Render `REGISTRY_ACCOUNT_ISSUERS` in the registry chart's ConfigMap from `config.accountIssuers` (default `[]`), public configuration and never a Secret, with its schema (D5, D11). Verify with the registry chart's render tests under `helm/tests/` (as [`chart-render-tests.md`](../../../docs/guidance/repository/chart-render-tests.md) places them): the default renders `[]`, an issuer list renders as given in the ConfigMap, and no Secret carries it.
- [ ] 4.3 Verification point: `make -C core/registry test`, the core carriers' suite and the chart render tests pass, and `change-workflow run pre-commit add-buyer-account-login` reports no failure. End-to-end: `e2e_account_login` (section 10) reads the lane registry's descriptor to decide attachment; the `helm` kind serves no account scenario and reports it as not run against Helm.

## 5. The typed registry client carries a certificate

Delivers the client side of `Market-Account`: a certificate source the client asks
before each signed request (D7, D8; "Every authority authenticates the signer's account
in its admission core", "The CLI attaches its certificate wherever a registry trusts its
issuer"). Touches `core/registry-client` (`src/registry_client/auth.py`, `client.py`,
`tests/`).

- [ ] 5.1 Give `SyncRegistryClient` and its async twin an optional certificate source — an object answering, before each signed request, either a certificate or the reason it has none — and pass a certificate to `sign_market_request(account=...)`; report on an `admission_required` refusal whether the request was sent without a certificate and the source's reason, so the CLI explains it without reading the client's internals (D8). Verify in `core/registry-client/tests/test_auth.py`: a request signed with the source's certificate covers `Market-Account`; a source with none signs without it and the refusal carries the reason; no source signs as today.
- [ ] 5.2 Verification point: `make -C core/registry-client test` (unit) passes, and an application-integration case in `core/registry/tests/integration/test_write_admission.py` sends a certificate through the typed client to the composed registry and reads the account the mounted route returns; `change-workflow run pre-commit add-buyer-account-login` reports no failure. End-to-end: `e2e_account_login` (section 10).

## 6. The account service's double, its controls, and the contract's vectors

Delivers `tools/account-lane-double` serving the account service's contract, its lane
controls, and the account-service contract vectors the double and the hosted service
conform to (D1, D2, D3, D12; "The buyer CLI logs in to its configured account service
over verified TLS", "The account service writes back an account's one key"). Touches
`tools/account-lane-double/` (new), `tools/lane-double-controls/`,
`kit/identity/src/market_identity/fixtures/account_service/` (data only), the VM lane's
compose file `compose.vms-lane.yml`, and the image build and lane compose tests under
`scripts/tests/`.

- [ ] 6.1 Publish the account-service contract vectors as data under `kit/identity/src/market_identity/fixtures/account_service/`: metadata with `arkhai_key_writeback_endpoint`, a valid writeback answer, and answers each refused by the CLI (a missing member, an extra member, another `format`, a non-Ed25519 key, an `x` not of `d`), a query refused with `400`, and the RFC 6750 errors (D2). Verify that the identity kit's fixture test loads them.
- [ ] 6.2 Build `tools/account-lane-double`, depending on no internal package: RFC 8414 metadata at `https://account-double:8443` under the committed lane CA naming every endpoint over `https`; the authorization code grant with PKCE, its browser step answered for the programmed account; the device authorization grant; the token endpoint with refresh and resource indicators (`urn:arkhai:market` and the writeback endpoint); writeback exactly as D2's obligations, one key per account, a query refused `400`, `no-store`; RFC 7009 revocation answering `200` for an invalid token; and 30-minute certificates signed with a committed, labelled development key, `cnf.jkt` derived with `joserfc` itself; its clock is lane time; its README states the deviation from [`test-doubles.md`, "A double mirrors its producer"](../../../docs/guidance/engineering/test-doubles.md#a-double-mirrors-its-producer) (D2, D3, D12). Verify with the double's unit suite, which runs every vector of 6.1 and 1.2 against it (the double's certificates verify under the identity kit's verifier in a test that imports the kit only from the test environment).
- [ ] 6.3 Add the double's controls to `tools/lane-double-controls`, each a deterministic step: program the account that signs in, approve a pending device code, expire a refresh token, revoke a refresh token, and make the double unreachable for revocation (D12). Verify in `tools/lane-double-controls/tests/`.
- [ ] 6.4 Add the double's image and its service to the VM lane's compose file, pinned like the payments and mediation doubles, with its Dockerfile and the release-image and lane-compose tests updated (D12). Verify with `scripts/tests/test_lane_compose.py` and `scripts/tests/test_release_images.py` through `make test-release-tooling TESTS=...`.
- [ ] 6.5 Verification point: the double's and the controls' suites pass (`make -C tools/account-lane-double test`, `make -C tools/lane-double-controls test`), the scripts' tests named above pass, and `change-workflow run pre-commit add-buyer-account-login` reports no failure. End-to-end: `e2e_account_login` (section 10) runs against the double in the VM lane.

## 7. The profile store's version 2

Delivers the account binding in the profile store and its one-time migration (D9;
"Durable local buyer profiles separate metadata from credentials"). Touches
`kit/identity/src/market_identity/profiles.py` and `kit/identity/tests/unit/test_profiles.py`.

- [ ] 7.1 Move the profile store to `schema_version` 2: a profile's optional `account` of `{issuer, subject, session}`, `session` a credential reference of the key's shape or `null`, absent on a profile login never wrote, all three members required when present; validate the complete candidate as today; migrate a version 1 store once through the staged, validated, atomic replacement, each profile gaining no `account`, a failed migration leaving version 1 unchanged and refusing buyer work; the runtime reads only version 2 (D9). Verify in `tests/unit/test_profiles.py`: D9's example store validates; a migrated two-profile store keeps every UUID, principal, history entry, reference, selection and payer binding with no `account`; an interrupted migration leaves version 1 and refuses; an `account` without `session` is malformed and the last valid store unchanged.
- [ ] 7.2 Verification point: `make -C kit/identity test` (unit) passes, and `change-workflow run pre-commit add-buyer-account-login` reports no failure. End-to-end: `e2e_account_login` (section 10) writes an account-bound profile.

## 8. `market login`, `market logout`, and the account-bound profile commands

Delivers the CLI's OAuth login over verified TLS, writeback with its reconciliation,
the account-bound profile, logout with `--local`, and the profile commands' account
rules (D1, D2, D9; "The buyer CLI logs in to its configured account service over verified
TLS", "The account service writes back an account's one key", "Login writes the account
key into an account-bound profile", "Profile rotation retains recoverable principals").
Touches `core/buyer` (`src/core_buyer/buyer_config.py`, `cli.py`, `profile_service.py`, a
new `account_login.py`, `pyproject.toml`, `tests/unit/`, `tests/integration/`).

- [ ] 8.1 Add `[Account]` (`issuer`, `client_id`, `ca_bundle_path`) to the buyer configuration and an OAuth public client on Authlib in a new `core_buyer/account_login.py`: read RFC 8414 metadata and require the configured issuer `https`, the metadata `issuer` equal to it, and every endpoint it names `https` and verified against the system roots or `ca_bundle_path`, refusing before any request otherwise, the loopback redirect exempt; sign in by the authorization code grant with PKCE on a loopback redirect, or the device grant under `--device`; request the writeback and market (`urn:arkhai:market`) access tokens by resource indicator (D1). Verify in a new application-integration suite `tests/integration/test_account_login.py` against the double through an `https` test transport: both grants; a missing issuer, a plain-HTTP issuer, a metadata issuer mismatch and a plain-HTTP endpoint each refused before sending, naming the value.
- [ ] 8.2 Fetch the key by D2's writeback exchange, refuse an answer with a missing or extra member, another `format`, a non-Ed25519 key or an `x` not of `d`, report an error status naming the issuer, and reconcile before writing anything: writeback `sub` equal to the certificate's `sub`, the key's thumbprint to its `cnf.jkt`, and on a repeat login the key's principal to the bound profile's primary, a mismatch naming both values and storing nothing (D2, D9). Verify in `tests/integration/test_account_login.py` with the double's controls and 6.1's vectors.
- [ ] 8.3 Implement `market login [--profile NAME] [--device] [--credential keyring | --credential-file PATH]` as D9's steps — create and select only when none is selected, refresh the session at the same reference on a repeat login, refuse a `--profile` holding another key naming both principals, refuse the environment provider — storing the key and refresh token through the provider's `store`; `market logout [--profile NAME] [--local]` revoking first and, on `200`, deleting the token and cached certificate and nulling the session, on failure changing nothing and exiting non-zero naming the issuer, the failure and both remedies, `--local` deleting without revoking and warning; `market profile delete` deleting the session secret; `market profile rotate` refusing an account-bound profile (D9; "Login writes the account key into an account-bound profile", "Profile rotation retains recoverable principals"). Verify in `tests/integration/test_account_login.py` against the double: a first login into a keyring and into a secret file, a repeated login, a repeated login receiving another key, `--profile` naming another key's profile, the environment provider refused, logout, logout with the issuer unreachable and answering `503`, `logout --local`; and in `tests/unit/test_profile_service.py`: rotate refused, delete removing the session.
- [ ] 8.4 Verification point: `make -C core/buyer test` (unit and application integration) passes, and `change-workflow run pre-commit add-buyer-account-login` reports no failure. End-to-end: `e2e_account_login` (section 10) logs in through the double by the code grant.

## 9. The CLI attaches its certificate, best effort

Delivers the certificate cache and refresh, attachment wherever a registry's descriptor
lists the profile's issuer, and the explained refusal (D8; "The CLI attaches its
certificate wherever a registry trusts its issuer"). Touches `core/buyer`
(`src/core_buyer/registry_config.py`, a certificate source beside `account_login.py`,
`cli.py`, `tests/`).

- [ ] 9.1 Add the certificate source: cache the market certificate owner-only in the XDG state directory, refresh it through the profile's session when less than twice the request skew remains, and answer a certificate or the reason it has none (issuer unreachable, refresh token expired or revoked, no session); read each registry's descriptor once per command before its first signed request there, carry nothing across commands, and give the registry client the source only where the profile is account-bound and `accountIssuers` lists its issuer (D8). Verify in `tests/unit/` for the cache's mode and refresh threshold (500 s left under a 300 s skew refreshes).
- [ ] 9.2 Send without `Market-Account` when the source has none, warning with the issuer and `market login`; report an `admission_required` refusal of such a request with the issuer and the remedy; send any replacement under a new request ID (D8). Verify in a new application-integration suite `tests/integration/test_certificate_attachment.py` against the double and the composed registry: a read at a trusting registry carries the certificate and the registry reports its account; with the issuer unreachable and the certificate expired a read is sent without it and succeeds with the warning; a gated write on a mounted route granting to accounts, sent without it, is refused and explained; a registry listing no issuer receives no certificate.
- [ ] 9.3 Verification point: `make -C core/buyer test` (unit and application integration) passes, and `change-workflow run pre-commit add-buyer-account-login` reports no failure. End-to-end: `e2e_account_login` (section 10) makes a signed read carrying the certificate.

## 10. The account-login lane scenario

Delivers the end-to-end proof of the login: a buyer logs in through the double, the key
lands in an account-bound profile, and a signed read carrying the certificate succeeds at
the lane registry (D11, D12, D14). Touches the VM lane's registry profile and buyer
configuration (`compose.vms-lane.yml`, `e2e-tests/config/config-vms-lane.yml`, the lane
registry's profile), `e2e-tests/pyproject.toml` and a new scenario under
`e2e-tests/tests/e2e/`.

- [ ] 10.1 Pin the double's development key in the VM lane registry's `REGISTRY_ACCOUNT_ISSUERS` and name the double as the lane buyer's `[Account] issuer` with the lane CA as its `ca_bundle_path` (D11). Verify with `scripts/tests/test_lane_compose.py` and `scripts/tests/test_committed_stack_values.py` through `make test-release-tooling TESTS=...`.
- [ ] 10.2 Add the `e2e_account_login` marker to `e2e-tests/pyproject.toml` and its scenario: the lane double's controls program an account; the buyer's `market login` completes through the double; the account-bound profile holds the written-back key with its issuer and subject; the lane registry's descriptor lists the double's issuer; a signed listing read through `market` carries `Market-Account` and succeeds (D14). Verify that the scenario passes locally against the VM lane stack, run as [`VALIDATION_RUNBOOK.md`, "12. System Integration / E2E Tests"](../../../docs/development/VALIDATION_RUNBOOK.md#12-system-integration--e2e-tests) runs a scenario (`make test-module MODULE=e2e_account_login` with the VM lane's profile).
- [ ] 10.3 Verification point: the scenario passes against the local VM lane, the scripts' tests named above pass, and `change-workflow run pre-commit add-buyer-account-login` reports no failure. End-to-end: `e2e_account_login` in the VM lane, gathered by validation's `pipeline` kind on every commit; the `helm` kind does not serve it and reports it not run against Helm.

## 11. Closeout

- [ ] 11.1 Comment hygiene: run `make check-comment-hygiene` and confirm the comments the change added describe the current system and name no change, task or change document; anything to rewrite returns the change to implementation.
- [ ] 11.2 Import placement: confirm the imports the change added in `kit/identity`, `kit/authenticated-requests`, `core/registry`, `core/registry-client`, `core/src/market_core`, `core/buyer`, `tools/account-lane-double` and `tools/lane-double-controls` are at module level; one that should move returns the change to implementation.
- [ ] 11.3 Documentation compliance: re-check D1–D16 against the workflow's placement rules and the repository's placement table (`AGENTS.md`, "Documentation placement"; `openspec/README.md`, "Documentation placement"), and confirm each permanent document written below describes the current state with no wording relative to the change.
- [ ] 11.4 Narrative compression: shorten completed-task notes in this file to final behaviour, material validation evidence, deferred work and destinations, moving any rationale not already in `design.md` there first.
- [ ] 11.5 Roadmap currency: in `docs/development/ROADMAP.md`, "Goal 9 — Let buyers request compute and be introduced to sellers who can supply it", update the current state (a person signs in through the account service and the CLI holds the written-back key; every authority authenticates an account; the registry grants to accounts on routes that say so), remove `add-buyer-account-login`'s open-gap row, add the custody limit as an unowned gap row (the account service holds each account's key until keys each device holds), add sellers authenticated by account — at a registry, a storefront or a site, their publication evidence then carrying the account subject — to the goal's `| Item | Status |` table as unowned under the role and enterprise goal, and rename "buyer account service" to "account service" in the goal's text (D15); name the update in the design-promotion record.
- [ ] 11.6 Campaign index currency: set the row of `add-buyer-account-login` in `openspec/changes/README.md` to its closeout state and its Notes to what it delivered, leave other rows' `Depends on` for archive cleanup, run `make check-change-index`, and name the update in the design-promotion record.
- [ ] 11.7 Packaging: run `make check-packaging` and resolve every failure; run `make check-architecture-change CHANGE=add-buyer-account-login` and confirm the change owns no architecture exception or override row (the new `joserfc` allowlist entries in `kit/identity` are declarations, not exceptions); the change touches no `.agents/`, `.claude/` or `.codex/`.
- [ ] 11.8 End-to-end pipeline: record the run the latest passing validation gathered, its result, and `e2e_account_login`'s result in the VM lane, from that validation's record; dispatch no run.
- [ ] 11.9 Promotion: write the permanent documents and complete the design-promotion record:
  - `openspec/specs/marketplace-identity/spec.md` and `openspec/specs/registry-discovery/spec.md` by the archive's merge of the deltas (D1–D9, D16), named in the record;
  - `openspec/specs/marketplace-identity/architecture.md`: a new "## Account login and the account service" (D1, D2: custody, what the account service is relied on for, the stated limit, writeback as its obligations), a new "## Account certificates" (D3, D8: verification, lifetime, the bound's minimum, refresh, best-effort attachment), "## The version 3 request profile" (D7: `Market-Account`, its four lists and presence), "## The admission core" (D7: account authentication, the refusal, `Admitted.account`), "## Signed messages retained as evidence" (D7: `account`), "## Exact-retry resolution" (D16), "## Local buyer profile boundary" (D9), "## Protocol ownership" (D13: which surfaces are standards and which the market's own);
  - `openspec/specs/marketplace-identity/configuration.md`: a new "## Account login" (D1: `[Account]`);
  - `openspec/specs/registry-discovery/architecture.md`: a new "## Write admission" (D4's rule and table, D10's uncovered key as a stated limit) and "## Self-description boundary" (D6);
  - `openspec/specs/registry-discovery/configuration.md`: a new "## Account issuers" (D5, D11: `REGISTRY_ACCOUNT_ISSUERS`, `config.accountIssuers`, the bound's minimum, rotation by overlap);
  - `docs/operator-handbook.md`: a new "## Registry account issuers" (D5: pinning, rotation by overlap, removing a compromised key);
  - `docs/development/DEPLOYMENT_AND_CONFIG.md`, "## Kubernetes: ConfigMap and Secret mounting" (D11: the issuers as public ConfigMap configuration);
  - `docs/buyer-quickstart.md`, "## 2. Configure" (D1, D9: `[Account]`, `market login`, `market logout`);
  - `docs/development/TESTING.md`, "## Private Service Dependencies" (D12: the account double, its controls, `e2e_account_login`), and `docs/guidance/repository/lane-doubles.md`, "## A double mirrors its producer" (D12: the double mirrors the published contract);
  - `docs/development/ARCHITECTURE.md`, "### Terms" (D15) and "### Marketplace identity" (the owner's principle as applied here: account authentication in the admission core, grants in each route);
  - `docs/guidance/engineering/messaging.md`: a new section stating that who signed is authenticated apart from what a signer may do, and that authenticating who signed is specific to no route and no service, with a neutral example;
  - `docs/guidance/repository/package-versions.md`, "## Before 1.0.0" (the owner's principle that no interface owes backward compatibility and state owes roll-forward migration only);
  - D14: no permanent destination, as the proposal records.
  Run `make check-spec-index CHANGE=add-buyer-account-login`.
- [ ] 11.10 Guidance placement: read the guidance this change added or rewrote — the new section of `messaging.md`, `package-versions.md`'s "Before 1.0.0", `lane-doubles.md` — against the layer test, adjacency and exception placement, move anything misplaced and re-point its citations within the inert paths, and run `make check-guidance`.
- [ ] 11.11 Documentation citations: run `make check-doc-citations CHANGE=add-buyer-account-login` and resolve every match, then `change-workflow openspec validate add-buyer-account-login --strict`.
- [ ] 11.12 Archival: `change-workflow openspec archive add-buyer-account-login -y`, merging the deltas into `openspec/specs/marketplace-identity/spec.md` and `openspec/specs/registry-discovery/spec.md`, as the last step.
