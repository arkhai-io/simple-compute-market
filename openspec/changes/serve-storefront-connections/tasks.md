# Tasks

The service is the compute family's composition
`domains/compute/storefront-connection-service` (distribution
`arkhai-compute-storefront-connection-service`, import
`compute_storefront_connection_service`): an executable, because its last path word is
`service`, scoped to the compute family it serves, as `package-layers.md`, "Kind", reads
the path, and composing the Arkhai payments readiness adapter in section 9. Every value in a
test, vector or example is synthetic, and no section performs a live account, payment,
registry or credential operation (D15).

Sections 1–7 depend on no prerequisite. Sections 8 and 9 each start only once the
producer publications they consume are reviewed, and each opens with an alignment task that
stops for design on any difference (D6, D13).

## 1. The account service's consent and paid-grant obligations, with producer vectors

Delivers SCM's publication of the wire the account service implements: consent request and
record, consent-state read, device-code supersession, the paid grant's mint request and its
delivery in a request, the key-state and custody-state reads, with synthetic producer vectors
the identity kit's tests replay (D1, D2, D16; `marketplace-identity` ADDED requirements:
"The account service's storefront-connection consent request and record are decided by SCM",
"The account service answers one signed consent-state read", "The account service supersedes
a pending start's device code only", "The account service mints a restricted paid grant once
per attempt, bound to the exact grant", "The account service delivers the paid key in a
request to one fixed peer"). Touches `kit/identity` only.

- [ ] 1.1 Add the wire models to `kit/identity/src/market_identity/storefront_connection_consent.py`:
  the `arkhai.storefront-connection.v1` authorization detail (D1's example, with the
  principal fingerprint and client-key digest), the consent record with its approval
  validity and origin and the standing record's identity, the consent-state read
  (`pending`/`approved`/`denied`/`expired`; `active`/`withdrawn`), the mint request and its
  secretless answer, the delivery request and its secretless receipt, the key-state read
  (`not_minted`/`minted`/`revoking`/`revoked`) and the custody-state read
  (`awaiting`/`sealed`/`fenced`/`acknowledged`/`withdrawn`), and the roles
  `connection-service` and `connection-delivery`. Each model forbids unknown fields and
  refuses a record naming anything its request did not. Verify with unit tests of each
  model's refusals.
- [ ] 1.2 Write the synthetic producer vectors under
  `kit/identity/src/market_identity/fixtures/storefront_connection_consent/vectors.json`,
  as `fixtures/account_service/vectors.json` is written: a consent request and its record,
  a record naming more than the request, a replacement approved by another account, a
  record signed by a login issuer key, the state read with a withdrawal, a pending start's
  supersession leaving the user code, URI and deadlines unchanged, a mint request repeated
  under the same attempt id, a mint outside the approval or the window, a delivery and its
  exact repeat, a delivery addressed elsewhere, a lost delivery memory revoked by exact id,
  a crashed first delivery resent only on a confirmed `awaiting` custody state, and a lost
  mint answer whose key id is taken from the key-state read. Verify with unit tests in
  `kit/identity/tests/` that replay every vector, verify every signature under its
  synthetic signer, the consent signer distinct from the login issuer keys and the delivery
  principal distinct from both, and refuse each refused case.
- [ ] 1.3 Verify the section: 1.1–1.2's suites pass (unit), and `change-workflow run
  pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none; no lane runs the account service's consent, and none is owed (D15).

## 2. The service package, its configuration, database and credential files

Delivers the executable, its settings, its own database with a forward-only migration chain
run at startup, its signing credential and `keyset-aead` keyset read from files its
configuration names, and the global bounds' settings (D11, D14; `marketplace-identity`
MODIFIED "A signing service reads its credential from a file its configuration names";
`storefront-connection-service` "Starts are bounded globally"). Touches
`domains/compute/storefront-connection-service`, `docs/development/ARCHITECTURE.toml`
only if the check needs a row, and the workspace locks.

- [ ] 2.1 Create the project — `pyproject.toml`, `src/compute_storefront_connection_service/`,
  `tests/unit/`, `tests/integration/`, `Dockerfile`, `Makefile` — modelled on
  `domains/apicredits/service`, depending on `kit/identity`, `kit/authenticated-requests` and
  `tools/keyset-aead`, and add it to the workspace and locks (`make lock`). Verify `make
  check-architecture` reads it as a compute composition executable with no override row,
  and `make check-packaging` passes.
- [ ] 2.2 Settings over the repository's profile loader (`service-configuration.md`): the
  service's principal and `credential_file`, the keyset file, the pinned account-service
  consent signer and delivery principal, the account service's origin, the pinned Payments
  signer, the seller-services document file and its pins, the pending-connection caps per
  principal and globally, the start rate, the recovery duty's interval, and replay
  retention (24 hours by default). Startup refuses an unreadable credential file or keyset
  file, naming the setting and never the value. Verify with unit tests of each refusal and
  of the scenario "The connection service's keyset is unreadable".
- [ ] 2.3 The database and its first Alembic revision: the connection rows (state, principal,
  client key, storefront, case, registries, `replaces` and fence, consent record, the
  window's start, end state), the issuer attempts (credential, issuer-owned identity, state,
  key id), the sealed-set envelope column, and the admission core's replay tables, migrated
  at startup as `migrations-at-startup.md` gives it, on SQLite and PostgreSQL. Its
  downgrade refuses, as the registry's revisions do. Verify with integration tests on both
  engines that a fresh database migrates and a second start finds it current.
- [ ] 2.4 Verify the section: 2.1–2.3's suites pass (unit; integration on SQLite and
  PostgreSQL), and `change-workflow run pre-commit serve-storefront-connections` reports no
  failure.
  End-to-end: none; no lane runs the service, and none is owed (D15).

## 3. The connection record, its state machine and the issuer ports

Delivers the domain model: every state and transition as a compare-and-set from the state it
read, the window counted from its one recorded start, all-or-nothing completion, attempt
recording before every call, and the ports through which every issuer is reached (D8, D10,
D11; `storefront-connection-service` "A connection's set is delivered once, all or nothing",
"Issuance is recovered without a duplicate grant", "An unconfirmed revocation leaves the
connection revoking"). Touches `src/compute_storefront_connection_service/` only.

- [ ] 3.1 The states (`pending`, `approved`, `denied`, `expired`, `issued`,
  `issuance_uncertain`, `install_unconfirmed`, `installed`, `verified`, `revoking`,
  `replaced`, `disconnected`) and the attempts' states, with each transition a
  compare-and-set; the window's start recorded before the first issuance call; issuance only
  while the approval holds, less the clock tolerance; a new attempt only after the earlier
  one resolved to nothing minted, terminal non-issuance, or a confirmed revocation; no
  outcome inferred from a timer, list, name or empty answer. Verify with unit tests of
  every transition and refusal, among them a lapse at 600 seconds and not at 599, and a
  pending credential never held past the window across a long uncertain attempt.
- [ ] 3.2 The ports: the registry issuer (issue under an issuance id, withdraw, revoke by
  exact id, with `Expected-Registry-Authority`), the account service's consent (request,
  state read, device-code supersession), the paid grant (mint request, key-state read,
  exact revoke) and the payout readiness read, each returning typed outcomes with "unknown"
  distinct from success and failure. Round 1 composes no adapter; in-process fakes of the
  ports serve the tests, and none frames or signs a message of another producer. Verify
  with unit tests driving the state machine through each port's outcomes.
- [ ] 3.3 Replacement binding with its fence on both rows, released only on authoritative
  terminal evidence that the replacement will not verify, and retirement of the predecessor
  only on the replacement's `verified` acknowledgement, resumable from `revoking` (D10).
  Verify with unit tests of the binding, each release, a held binding while `installed` or
  `issuance_uncertain`, and an interrupted retirement.
- [ ] 3.4 Verify the section: 3.1–3.3's suites pass (unit), and `change-workflow run
  pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 4. The six storefront routes and their admission

Delivers the storefront-facing wire: admission under the version 3 profile as `Market-Role:
seller`, signed answers, the exact-retry resolution of each route, the start and its
supersession, the poll and its one redemption from the sealed set, acknowledge, checks,
payout status and disconnect, and the bounds (D3, D7, D8, D9, D10, D11, D12;
`storefront-connection-service` "Every connection request and answer is signed", "A
connection issues only what the account service's consent names", "A connection's set is
delivered once, all or nothing", "Payout status fails closed on anything but a verified
ready answer", "Installation, replacement and disconnect follow the consumed contract", "The
delivered set is sealed only for the window", "Connecting never publishes", "Each route
declares its exact-retry resolution and holds no secret for replay", "Starts are bounded
globally", "The checks route is a claim that gates nothing"). Touches the service's routes,
admission and sealing modules.

- [ ] 4.1 Admission through `kit/authenticated-requests`: every storefront route admitted
  only signed by the connection's principal as `seller` with the service in the audience,
  every answer and refusal of an identified request signed under the version 3 response
  profile, bound to its request, with `validUntil` and `no-store`; each route declared
  `RERUN` or `RECORDED` as D7's table gives it, replay state holding no secret. Verify with
  integration tests of another principal answered `404 connection_not_found`, a reused
  request id with another body `409 request_identity_reused`, and a recorded answer's
  exact repeat keeping its first `validUntil`.
- [ ] 4.2 Start and poll: the start's body and its refusals (`registry_not_issuable`,
  `starts_limited`, 16 KiB, at most 8 registries), the consent requested through its port,
  the user code, URI, `expiresIn` and `interval` relayed and never fixed here, a start
  answer refused `503 storefront_connection_unavailable` when the consent names another
  verification URI than the signed document's; a repeated pending start superseding the
  device code and leaving the user code and every deadline unchanged, and answered as
  applied once no longer pending; the poll's RFC 8628 answers, and the first approved poll
  with both proofs delivering the whole set, an exact repeat within the window reopening the
  sealed set (`keyset-aead`, record bound into the envelope) and every other poll after
  delivery `410 redemption_closed`. Verify with integration tests on SQLite and PostgreSQL
  of each case, concurrent polls minting once, all or nothing with one issuer unresolved
  (`503 issuance_unresolved`), a lapsed approval delivering nothing and ending `expired`,
  and a restart between an issuer's answer and the poll minting nothing again.
- [ ] 4.3 Acknowledge, checks, payout status and disconnect: an acknowledgement naming
  exactly the delivered credentials, the first move destroying the sealed set in its
  transaction, the first acknowledgement bounded by the window and allowed after the
  approval's expiry, `installed` advancing to `verified` later, current-state recovery
  under a new request id; checks kept as a claim gating nothing; payout status answering
  only a verified `ready` or Payments' signed state, a stale, unverifiable or unreachable
  answer refused `503 storefront_connection_unavailable`, an introductions connection `409
  payout_status_not_applicable`, nothing recorded; disconnect answering `revoking` until
  every issuer confirms, then `disconnected`. No route writes a listing. Verify with
  integration tests on both engines of each, a late exact retry past retention answered
  `410 exact_retry_expired` and recovered by current state, seller isolation, and a payout
  answer refused as stale.
- [ ] 4.4 Verify the section: 4.1–4.3's suites pass (unit; integration on SQLite and
  PostgreSQL), including at least one application-integration case per route through an
  HTTP client signing as a storefront, and `change-workflow run pre-commit
  serve-storefront-connections` reports no failure.
  End-to-end: none; no lane runs the service, and none is owed (D15).

## 5. The delivery routes and the recovery duty

Delivers the account service's delivery of the paid key in a request, the custody-state read,
the fence, and the duty that lapses windows, repeats unconfirmed revocations, reads consent
state and ends withdrawn connections (D2, D8, D9, D10; `storefront-connection-service` "Only
a paid connection receives the restricted payments grant, delivered in a request", "The
custody state, the mint request and the delivery principal are decided and read", "Consent
state ends or refuses a connection", "An unconfirmed revocation leaves the connection
revoking"). Touches the service's delivery routes and its duty.

- [ ] 5.1 `PUT /v1/storefront-connection-deliveries/{a}` (`RECORDED`) and `GET
  /v1/storefront-connection-deliveries/{a}` (`RERUN`), admitted only from the pinned
  delivery principal as `connection-delivery`: every binding compared with the attempt's
  record (the key id from the mint answer or the key-state read), sealed in the
  transaction moving the attempt to `sealed` only while `awaiting` and in the window, a
  secretless receipt, an exact repeat answering the same receipt, another body under the
  same attempt refused, `409 delivery_fenced` after the window or a terminal move,
  `delivery_mismatch`, `attempt_not_found`; the request's secret never recorded. Verify
  with integration tests on both engines of each case and of a delivery from another
  signer or role refused.
- [ ] 5.2 The recovery duty, a lifecycle loop with pause and explicit step stepped by an
  injected clock: lapse at the window's end (sealed copies destroyed, delivered keys revoked
  by exact id, `install_unconfirmed`, replacement binding released), unconfirmed revocations
  repeated until each issuer confirms, the consent-state read on its interval ending a
  withdrawn connection, `verified` ones included, a silent account service revoking nothing,
  and an approval's expiry after delivery ending nothing; destruction on the first
  acknowledgement recorded `acknowledged` with keys live, any other destruction `withdrawn`
  with keys revoked. Verify with integration tests on both engines stepping the duty.
- [ ] 5.3 Verify the section: 5.1–5.2's suites pass (integration on SQLite and PostgreSQL,
  application integration through an HTTP client signing as the delivery principal), and
  `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 6. The seller-services document: signer, verifier and serving

Delivers the offline signing command, the verifier the producer's vectors hold, and the
service serving the configured signed bytes (D5; `storefront-connection-service` "The
seller-services document is signed, sequenced and expiring"). Touches the service's
`seller_services` module and its command-line entry.

- [ ] 6.1 The document's model — `version`, a required increasing `sequence`, `generatedAt`,
  a required `validUntil`, the `storefront-connection` and `payments` entries — and the
  offline signing command, signing through `market_identity` with a key file the operator
  names, never a key the service holds. Verify with unit tests that the signed bytes
  verify, and that a document without `sequence` or `validUntil` is refused.
- [ ] 6.2 The verifier: only configured pins, environment binding, expiry, the highest
  accepted sequence persisted per environment and pins, a lower sequence or the same
  sequence with other content refused; rotation only by overlapping pins, an update signed
  by one stale key changing nothing. Verify with unit tests of each refusal.
- [ ] 6.3 Serving at `/.well-known/arkhai/seller-services.json` the exact configured bytes,
  and `503` with no body for a document that does not verify under the service's pins.
  Verify with an application-integration test of both.
- [ ] 6.4 Verify the section: 6.1–6.3's suites pass (unit; application integration), and
  `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 7. The producer publication and its replay

Delivers `storefront-connection.v1` under the service's `contract_data/`: the schema of the
six storefront and two delivery routes, the client proof and the seller-services document,
with synthetic examples and refusal vectors the service's own tests replay (D13;
`storefront-connection-service` "The connection contract is published and held by the
producer's tests"). Touches
`domains/compute/storefront-connection-service/src/compute_storefront_connection_service/contract_data/`
and its contract tests.

- [ ] 7.1 Write `contract_data/storefront-connection.v1.schema.json` and
  `contract_data/storefront-connection.v1.vectors.json`, and declare the served version
  beside them: signed requests and answers, client-proof vectors, every refusal code of
  D7, the retry kinds, a lost redeem reply recovered within the window and refused after
  it, a same-sequence and a lower-sequence document refused, the fingerprint vectors, and
  every delivery case D13 lists. Verify by a contract test that replays every vector
  against the served service and fails when a served form differs from the committed one,
  among them the scenario "A served form drifts".
- [ ] 7.2 Verify the section: 7.1's suite passes (contract, through the served application),
  and `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  The publication is not called reviewed until the implementation review of this round
  records it (D13).
  End-to-end: none, and none is owed (D15).

## 8. The registry issuer adapter

Delivers the adapter of section 3's registry port over the registry's issuance routes, as the
scoped issuer principal (D4; `storefront-connection-service` "Registry keys are minted only
through a scoped issuer principal", "Issuance is recovered without a duplicate grant"). Waits
for the reviewed publications of `recover-registry-key-issuance` and
`admit-registry-key-issuers`.

- [ ] 8.1 Alignment: identify both producers' reviewed publications — version and the
  revision each was reviewed at — and vendor their artifacts under the service's
  `contract_data/` with a record of revision and digest. Where either differs from D4 or
  D8 on a route, a field, an answer, the issuer's admission or a recovery rule, stop: it is
  a design question. Verify by a contract test holding the vendored files to their digests.
- [ ] 8.2 The adapter: signed as the issuer principal, each issuance id bound to one
  verified registry descriptor's authority, origin and credential, `Expected-Registry-Authority`
  on every call, no redirect, a `201`'s key taken once, a receipt never delivered and its key
  revoked by exact id before a new issuance id, withdrawal once the approval lapses, `503`
  busy answers treated as unknown, no manual mint. Verify with integration tests against a
  double whose every message comes from the vendored cases, among them a lost `201`
  answered by a receipt and replaced under a new issuance id, and a cross-registry
  `412 authority_mismatch`.
- [ ] 8.3 Verify the section: 8.1–8.2's suites pass (contract; integration on SQLite and
  PostgreSQL), and `change-workflow run pre-commit serve-storefront-connections` reports no
  failure.
  End-to-end: none, and none is owed (D15).

## 9. The account service's consent and paid-grant adapters, and the payout readiness adapter

Delivers the adapters of section 3's consent, paid-grant and readiness ports (D1, D2, D3;
`storefront-connection-service` "A connection issues only what the account service's consent
names", "Only a paid connection receives the restricted payments grant, delivered in a
request", "Payout status fails closed on anything but a verified ready answer"). Waits for the
account service's reviewed publication of an implementation that replays section 1's vectors,
and for Arkhai payments' reviewed signed read-only readiness publication.

- [ ] 9.1 Alignment: identify the account service's reviewed publication and Arkhai payments'
  reviewed readiness publication — version and revision — and vendor them under the
  service's `contract_data/` with their revisions and digests. Where the account service's
  differs from section 1's vectors, or the readiness answer from D3 (account only, `readAt`,
  `validUntil`, its signer), stop: it is a design question. Verify by a contract test
  holding the vendored files to their digests.
- [ ] 9.2 The consent and paid-grant adapters, signed as `connection-service`, verifying the
  consent record under the pinned consent signer, and the mint request recorded before its
  call with its exact binding. Verify with integration tests against doubles whose every
  message comes from the vendored publication: a consent naming more than the request
  refused, a lost mint request repeated under the same attempt, a mint outside a bound
  refused, and a lost delivery revoked by exact id.
- [ ] 9.3 The readiness adapter: Payments' signed answer verified under its pinned signer,
  refused when stale, relayed with a `valid_until` never later than Payments' own, only
  Payments' published state names relayed. Verify with integration tests against a double
  from the vendored vectors, among them an unreachable Payments refused `503
  storefront_connection_unavailable`.
- [ ] 9.4 Verify the section: 9.1–9.3's suites pass (contract; integration on SQLite and
  PostgreSQL), and `change-workflow run pre-commit serve-storefront-connections` reports no
  failure.
  End-to-end: none, and none is owed (D15).

## 10. The chart, the Compose entry and the operator documents

Delivers the service's deployment and its operator procedures (D5, D14). Touches
`helm/charts/storefront-connection-service/`, `compose/storefront-connection.yml` and
`docs/operator-handbook.md`.

- [ ] 10.1 A chart of its own, `helm/charts/storefront-connection-service/`, not added to the
  umbrella release's dependencies: configuration mounted from files, the credential and
  keyset from Secrets read-only, pod labels, a `Recreate` strategy where its database is a
  single-writer store (`service-databases.md`), as `helm-charts.md` gives it. Verify with its
  render tests (`chart-render-tests.md`), and that the umbrella chart renders unchanged.
- [ ] 10.2 A Compose entry, `compose/storefront-connection.yml`, from committed files with a
  `.example` for its secret inputs and no fallback, as `compose-stacks.md` gives it. Verify
  with a static configuration test (`static-configuration-tests.md`) that the stack parses
  and names only its files.
- [ ] 10.3 Operator procedures in `docs/operator-handbook.md`, a new section "The storefront
  connection service": configuring its pins, signing and publishing a seller-services
  document with an increased `sequence`, rotating the seller-services key by overlapping
  pins, rotating its keyset, and reading a connection's state. Verify the documented commands
  run as written against the Compose entry with synthetic keys.
- [ ] 10.4 Verify the section: 10.1–10.3's suites pass (static; chart render), and
  `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none; no lane deploys the service, and none is owed (D15).

## 11. Closeout

- [ ] 11.1 Comment hygiene: run `make check-comment-hygiene` over the change's diff and remove
  any comment that narrates the change or names a task, section or decision.
- [ ] 11.2 Import placement: confirm every import the change added is at module level, or
  name the reason for each that is not.
- [ ] 11.3 Documentation compliance: re-check D1–D16 against `openspec/README.md`'s
  "Documentation placement" and each destination below.
- [ ] 11.4 Narrative compression: shorten the completed tasks' notes to final behaviour.
- [ ] 11.5 Roadmap currency: no goal or gap row of `docs/development/ROADMAP.md` names this
  change; confirm none should, or record what it closes.
- [ ] 11.6 Campaign index currency: update this change's row in `openspec/changes/README.md`
  (no campaign) to the closeout's state, and run `make check-change-index`.
- [ ] 11.7 Packaging (`openspec/README.md`, "Packaging"): run `make check-packaging` and
  resolve every failure, then `make check-architecture-change
  CHANGE=serve-storefront-connections`, which must find no exception row this change owns.
- [ ] 11.8 End-to-end pipeline (`openspec/README.md`, "End-to-end pipeline"): record the
  pipeline run the latest passing validation gathered and its result; no section names a
  scenario, since no lane runs the service.
- [ ] 11.9 Promotion: write the design-promotion record and promote each decision to its
  destination, then run `make check-spec-index CHANGE=serve-storefront-connections`:
  - D2, D3, D4, D7, D8, D9, D10, D11, D12: `openspec/specs/storefront-connection-service/spec.md`,
    written by the archive from the delta.
  - D1, D4, D5, D8, D13: the capability's new companion, an `architecture.md` beside that
    `spec.md` — the consent's two
    records, the issuer recovery, the seller-services trust and its scope against TUF, the
    window and all-or-nothing delivery, and the producer publication; and
    `openspec/specs/README.md` gains the capability's row, naming its spec and companion.
  - D5, D11, D14: a new `configuration.md` beside that `spec.md`, every
    setting of 2.2 with its default and refusal.
  - D15: a new `testing.md` beside that `spec.md`, the levels and doubles;
    `docs/development/TESTING.md`, "Private Service Dependencies", the service's doubles.
  - D1, D2: `openspec/specs/marketplace-identity/spec.md` (the archive) and its
    `architecture.md`, "Account login and the account service", the account service's
    consent and paid-grant obligations.
  - D14: `docs/development/ARCHITECTURE.md`, "Runtime service map", the service;
    `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack composition", its chart and
    Compose entry; `AGENTS.md`, "Exceptions to shared guidance", the service added to the
    signing-credential row.
  - The allocation and D1–D3: `docs/development/ARCHITECTURE.md`, "Authority boundaries", rows
    for the exact consent and credential custody (the account service), connection delivery
    (SCM) and payout readiness (Arkhai payments).
  - D5's procedures are in the operator handbook (10.3).
  - D6, D16: no permanent destination.
- [ ] 11.10 Guidance placement: the change adds no guidance; run `make check-guidance`.
- [ ] 11.11 Documentation citations: run `make check-doc-citations
  CHANGE=serve-storefront-connections` and resolve every citation it reports.
- [ ] 11.12 Archival: `change-workflow openspec archive serve-storefront-connections`, merging
  the `storefront-connection-service` and `marketplace-identity` deltas, and confirm strict
  validation passes.
