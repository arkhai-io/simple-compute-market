# Qualify account login against the hosted account service

## Why

`add-buyer-account-login` closed out against the account service's double. Its Q1,
qualification against the hosted account service, was left blocked on that service
existing, and no change owned it. The lane's `e2e_account_login` proves the CLI and the
registry against a double that mirrors the published contract. It cannot prove that the
hosted service keeps that contract, nor that the account the CLI signs in to is the same
account, with the same one key, that the account's other clients sign with.

Two paths stay unproven at system level. The double does not rotate refresh tokens, so
the CLI storing a rotated token at its session reference is proven at unit level only,
while the hosted service rotates on every refresh and detects reuse. And the account
service holds each account's one key, so a hosted web client of the same account signs
through the service's custody rather than holding the key; that its signatures verify as
the CLI's written-back key, under one account, rests on no observation.

The owner's direction: the goal's MVP does not proceed until live evidence shows the CLI's
login, the hosted account service and a hosted web client of the same account working
together. `add-buyer-compute-rfqs` builds its account-granted writes on this login, so it
waits on this change.

## What Changes

- **A live verification scenario** (design D1), `e2e_account_login_live`, extends
  `e2e_account_login` in the live verification form: it gives the hosted account service
  the inputs the lane gives the double, through the CLI's own code, and compares the
  outputs through assertions the two modules share. Its observations:
  - **Code-grant login** (D6) and **device-grant login** (D4): `market login` against the
    hosted issuer with no CA bundle; the account-bound profile, its key reconciling with
    the actual grant certificate's `sub` and `cnf.jkt`, `sub` the test account, and the
    certificate verifying against the issuer entry the deployment's registries pin.
    The second login of the same account replaces the refresh token and cached
    certificate while preserving the profile metadata and key.
  - **Rotation** (D3): a refresh stores a new refresh token, the next refresh succeeds
    with it, and once the service's grace and the bound by which its clock may trail the
    runner's, both read from the topology, have passed, the superseded token is refused `invalid_grant` and then the session's current token is
    refused too, the reuse having revoked the session.
  - **Logout** (D8): `market logout` revokes the session, and the revoked token is refused.
  - **The web client** (D5): a version 3 request the hosted web client signed for the test
    account verifies under the CLI's written-back principal, carrying no certificate, and
    the authority the run names answered it 2xx, in a signed answer the topology pairs
    with it.
- **The account service rotates refresh tokens** (D3, D16): the contract obliges rotation
  on every refresh, refusal of a superseded token at any time, and revocation of the
  session's refresh and access tokens when one is presented past a grace the service fixes,
  a market certificate already issued staying valid until its `exp`. The account double mirrors
  the hosted service: it refuses a superseded token, revokes nothing within its configured
  grace, and revokes the session past it. The CLI serializes its refreshes per profile, so
  two processes refreshing at once share one refresh rather than one being refused; a
  rotated token it cannot store leaves the command its certificate and a warning that
  `market login` is needed.
- **Login caches the grant certificate** (D1, D3): after reconciling the written-back key
  and storing the session, the CLI writes the sign-in grant's exact market certificate
  to the existing owner-only cache on a best-effort basis. Both modules read the
  certificate directly from this cache for their login assertions.
- **The lane twin gains stages** shared with the live module (D3, D6, D8, D10): the code
  grant through a harness browser command, rotation, and logout; its approval through the
  double's control becomes a stage of the lane's alone.
- **Live verification is a pause before pre-closeout** (D2): an external coordinator
  deploys the hosted account service, the hosted web client and this repository's services
  together in the development environment, on one SCM revision, runs the module, and
  commits a sanitized summary to this change (D13). Every observation is required. No
  release candidate or release is named.
- **Topology requirements, built outside this repository** (D4, D5, D9, D12): an approval
  policy signing the test account in for a dedicated test client by both grants, the
  issuer entry the registries pin, the test account and the account the web client acts
  for, the reuse grace and the clock bound, the web client's evidence file and its answer's pairing, and one
  SCM revision across the services, the CLI and the web client's corpus. This repository
  states what the scenario needs; the deployment builds it.
- **The double's stated basis** (D17): its README and `lane-doubles.md` say it mirrors
  the contract and, where the contract leaves a choice the hosted account service has
  made, that service's choice.
- **The harness gains an integration level** (D18): a tests directory `integration/` in
  `e2e-tests`, run wherever the harness's unit tests run, holding the harness browser's
  real-server tests.
- **Roadmap and index** (D14): Goal 9's open gaps and "Done when" name this change as the
  qualification the MVP waits on.

## Non-goals

- A registry stage against the hosted issuer, or a refusal of an unpinned issuer live
  (D1, D7): both are the market's own code, proven in the lane.
- Account certificates for the hosted web client. Its requests are admitted under their
  principal; whether it should ever make writes a route grants to accounts, such as an RFQ
  posted from the web, is an owner decision outside this change.
- Any test control or approval route in the account service's published contract (D4).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `marketplace-identity`: the account service rotates refresh tokens, refuses a
  superseded one at any time, and revokes the session on its reuse past its grace. The CLI serializes its refreshes per profile and
  caches the sign-in grant certificate on successful login.
- `test-compatibility`: the lane account login with its new stages, the reuse probe's
  revocation and the double's handling of a superseded token, and the live verification of
  the account login.

## Impact

- **Buyer CLI** (`core/buyer`): a per-profile lock around the session's refresh, in the
  certificate source and login, a shared certificate cache populated at login
  and refresh, and a reworded warning when a rotated token cannot be stored.
- **Account double** (`tools/account-lane-double`): rotation, a configured reuse grace,
  a superseded token refused at any time, and the session revoked on its reuse past the
  grace.
- **e2e harness**: a shared stage module, the shared login assertion, a harness browser
  command, the lane twin's new stages, the live module, the `ACCOUNT` and `LIVE`
  settings (D11), and an integration level with its Make target (D18).
- **Docs**: `e2e-tests/README.md`'s "Live verification", `TESTING.md`, the double's README,
  `docs/guidance/repository/lane-doubles.md` and `test-placement.md`, Goal 9 in
  `ROADMAP.md`, and the change index.
- **Dependencies outside this repository**: the hosted account service, the hosted web
  client, and the deployment's topology for them. Until they exist the change can be
  designed and its scenario built, but not run.

## Permanent documentation impact

- [ ] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: the hosted account login's live verification and its observations to
  `openspec/specs/test-compatibility/spec.md` (archive) and
  `docs/development/TESTING.md`, "Live verification". Login's use of the cache to
  `openspec/specs/marketplace-identity/spec.md` (archive) and its `architecture.md`,
  "Account login and the account service". The owner's principle choosing the
  live verification form by default — it proves only that external parties behave as
  their doubles did and re-proves none of the lanes' glue, the complete form chosen where
  one run is cheaper than several — to `docs/guidance/engineering/system-tests.md`,
  "Locally verifiable and external-topology scenarios".
- D2: live verification as a pause before pre-closeout needs no permanent home beyond
  this design; that a live run may use any revision the deployment puts in the
  development environment, labelled as its source revision, with no release candidate, to
  `docs/development/TESTING.md`, "Live verification".
- D3: the rotation obligation — a superseded token refused at any time, the session
  revoked on its reuse past the grace — and the CLI's serialized refresh to
  `openspec/specs/marketplace-identity/spec.md` (archive) and its `architecture.md`,
  "Account certificates"; the double's rotation and grace to
  `tools/account-lane-double/README.md` and `docs/development/TESTING.md`, "Private Service
  Dependencies"; the lane's rotation stages and the reuse probe's revocation to
  `test-compatibility/spec.md` (archive).
- D4: the approval policy as a topology requirement to `e2e-tests/README.md`, "Live
  verification", and `test-compatibility/spec.md` (archive).
- D5: the web client's evidence file and its offline verification to
  `e2e-tests/README.md`, "Live verification", and `test-compatibility/spec.md` (archive);
  the hosted web client signing through custody, beside what the account service is
  relied on for, to `marketplace-identity/architecture.md`, "Account login and the
  account service".
- D6: the code grant observed through a harness browser command to
  `docs/development/TESTING.md`, "Private Service Dependencies", and
  `test-compatibility/spec.md` (archive).
- D7: no permanent destination — it observes nothing; the reason is D1's principle,
  promoted there.
- D8: logout and the revoked token's refusal in both modules to
  `test-compatibility/spec.md` (archive) and `docs/development/TESTING.md`.
- D9: the test account and what the caller owes between runs to `e2e-tests/README.md`,
  "Live verification".
- D10: the shared stages and assertion to `docs/development/TESTING.md`, "Private Service
  Dependencies", and the stage module's own docstring.
- D11: the run settings and provenance to `e2e-tests/README.md`, "Live verification".
- D12: no permanent destination — it places the other decisions' requirements.
- D13: the summary under `docs/attachments/`, in a directory named for this change, cited from `docs/development/ROADMAP.md`, Goal 9.
- D14: `docs/development/ROADMAP.md`, Goal 9, and the change index.
- D15: no permanent destination — it orders this change's implementation.
- D16: the double's refusal of a superseded token and revocation past its grace to
  `tools/account-lane-double/README.md` and `test-compatibility/spec.md` (archive).
- D17: the double's basis to `tools/account-lane-double/README.md`, "Deviation from its
  producer", and `docs/guidance/repository/lane-doubles.md`, "A double mirrors its
  producer".
- D18: the harness's integration level to `docs/guidance/repository/test-placement.md`,
  "Test file layout", and `docs/development/TESTING.md`, "Four-Level Hierarchy".
