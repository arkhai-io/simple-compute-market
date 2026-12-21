# Design: serve-storefront-connections

## Context

Today a self-hosted compute seller obtains a registry write key only from staff, through a
registry's shared administrator secret, and nothing issues a storefront a Payments or
Mediation key; the seller quickstarts have the seller paste keys into
`storefront.secrets.toml`. The seller CLI change, `connect-compute-storefront-cli`, designs
the storefront's side of a connection: a flow in the shape of the device authorization
grant, started by the storefront, approved by the seller, and redeemed once by the original
client. It consumes a connection service through six signed routes and a signed
seller-services document, and holds its client to the producer's reviewed publication. This
change is that producer: an SCM service, standing alone, with no dependency on any web
application's runtime or code.

The responsibilities this design keeps, as the owner allocated them:

| Party | Owns |
|---|---|
| SCM | The marketplace protocols, the seller CLI, storefront provisioning, publication, delivery and lifecycle: here, the connection service, its wire, its discovery document and its delivery of issued credentials |
| The account service | The seller's verified identity, scoped authorization (the exact consent), and the custody and recovery of credentials |
| Arkhai payments | Fee quote authority, settlement, refunds and seller proceeds: here, the seller's payout readiness |
| The dispute authority | Case evidence, dispute protection and rulings |

Facts the design rests on:

- **The account service authenticates; today it authorizes nothing.** An account certificate
  binds an Ed25519 principal's key to an Arkhai account and "states who signed, never what
  the signer may do" (`docs/development/ARCHITECTURE.md`, "Terms"). Its login admits only
  the market CLI as a client and refuses any scope, and it records no consent. So the
  seller's exact-scope consent is an obligation the account service takes on in a
  prerequisite of its own, through its existing login (D1).
- **Payments and Mediation keys today are minted only by a broad authority.** Arkhai
  payments validates the keys a seller presents and does not mint them; the credential
  that mints them can mint for any account. Payout state is readable only by the seller's
  own key with a permission that also starts onboarding, and is answered unsigned with no
  validity. The restricted paid grant (D2) and a signed read-only readiness answer (D3)
  are therefore prerequisites at their owners.
- **The registry's issuance recovery is reviewed and not yet published.** The change
  `recover-registry-key-issuance` gives a registry an idempotent issuance route under an
  issuance id, a withdrawal, an exact-key conditional revoke and an
  `Expected-Registry-Authority` precondition, recorded as versioned artifacts the registry
  holds itself to; it runs behind the registry's shared administrator secret, every power
  of which a holder would gain. A narrowly scoped issuer principal is the SCM change
  `admit-registry-key-issuers` (D4).
- **The CLI's consumed contract.** Six routes, every request signed by the storefront's
  principal under the version 3 profile as `Market-Role: seller` with the service's
  principal as audience, every answer signed by the service principal under the version 3
  response profile and saying nothing after its `validUntil`; a fresh Ed25519 client key per
  connection, vouched for in the signed start, whose proof `Storefront-Client-Proof` over
  `arkhai.storefront-client-proof.v1`, the operation, the request id and the body digest
  rides on redeem and acknowledge; the 10-minute window for the `installed` acknowledgement;
  and discovery through a signed, pinned `arkhai.seller-services.v1` document. The CLI's
  design names a web application as its producer; it returns to its own design to name this
  service once this change's publication is reviewed (D6).
- **No configured anchor exists in SCM.** SCM reads no registry directory and no
  seller-services document today, so the discovery document's signing trust is new (D5).
- **The last release, `marketplace-v0.5.0`, carries no connection.** Every form here is new
  against it.

## Goals / Non-Goals

Goals: a seller connects a storefront without staff; the exact scope is consented at the
account service through its existing login; the service delivers only that scope, once, to
the original proven client, all or nothing; every lost reply, issuer answer or restart
resolves without a second grant; installation, verification, replacement, recovery and
disconnect follow the CLI's consumed contract; discovery is signed, versioned, expiring and
pinned; the producer publication is versioned, with examples and refusal vectors held by the
producer's own tests.

Non-goals:

- The CLI and the storefront's install, checks and payout hold, which are
  `connect-compute-storefront-cli`'s.
- The account service's consent and restricted grant, Arkhai payments' signed readiness, and
  the registry's issuer principal and issuance recovery: each is its owner's change, consumed
  here only through its reviewed publication.
- Any new login, buyer key on a storefront, staff gate, display of a secret in a browser, web
  application dependency, publication of a listing, enabling paid acceptance, signer binding
  of a write key, live credential, provider operation, production activation or release.

## Decisions

### D1 — The exact consent is the account service's, through its existing login

A connection's scope is approved only at the account service. At a start the service asks
the account service for consent to a typed authorization detail naming exactly what the
connection would receive, and relays the code and verification URI the account service
answers; the seller signs in through the existing login, sees those details and approves or
denies there. The account service answers a signed consent record the service verifies under
the account issuer keys it pins, and the service issues nothing without one that holds.

```json
{"type": "arkhai.storefront-connection.v1",
 "connection": "sc_3M7QK2W9DZ5H8RTBXJ4NCVP6YA",
 "storefront": {"name": "Example GPU rack", "base_url": "https://storefront.example.test",
                "principal_fingerprint": "E8VG-DJV3-9SSD-QEQD"},
 "case": "paid",
 "registries": ["example-registry"],
 "credentials": [{"credential": "registry-write", "dedication": "dedicated",
                  "registry": "example-registry"},
                 {"credential": "payments", "permissions": ["transactions:read", "…"]}],
 "replaces": null}
```

The consent's account is the connection's approver and its payee. The service keeps the
consent record as evidence beside the connection, and the consent's validity bounds every
issuance under it (D8). The fields above are this change's request; their final form, the
consent record's format, and how a seller withdraws a consent are the account service's
publication, which this service consumes as published (D13), and every part coupled to it
waits for that review (D16).

Rejected:

- **The seller approving in the CLI with an account-key signature, SCM keeping the scope
  record**: it moves scoped authorization to SCM, which the allocation gives the account
  service.
- **Widening the existing login**: scopes on every market certificate, or admitting this
  service as the web client's custody caller, which may sign as any account.
- **An approval page hosted by SCM**: it needs the account service to register a client that
  redirects to it, the same prerequisite with a browser surface added.
- **Deferring the service** until consent exists elsewhere.

Decided by the owner, relayed by the coordinator (workflow log seq 9–10), as the narrow
consent prerequisite through the existing login, which the coordinator opens at the account
service.

### D2 — A paid connection's Payments and Mediation key is the account service's restricted grant

For a `paid` connection only, the account service mints, on a consent that holds, the
approving account's own key with exactly the consented permissions, and hands it once to this
service for delivery. The consented set is the narrowest a storefront's settlement and dispute
work needs:

| Granted | Withheld |
|---|---|
| `transactions:read`, `transactions:attach`, `events:start`, `events:stop`, `events:reverse`, `balances:read`, `cases:read`, `cases:file`, `cases:append` | buyer spending (`transactions:approve`, top-ups, auto-recharge, faucet), cash administration (withdrawals, onboarding), webhooks, and the dispute authority's own event kinds |

An empty permission list is never requested, since an empty list grants full access at
Arkhai payments. The key acts for the account it belongs to, so every surface calls it
restricted by permission, never limited to one storefront. The grant's attempt identity,
recovery of a lost reply, withdrawal and exact revocation are the account service's
publication; this service holds no credential that can mint for another account. A
revocation at Arkhai payments takes effect within its stated validation cache, and the
service reports the connection `revoking` until the account service confirms it.

An `introductions` connection receives no Payments or Mediation key.

Rejected: this service holding the credential that mints keys for any account, which is broad
payment authority; and an introductions-only milestone, against the stated scope.

Decided by the owner, relayed by the coordinator (workflow log seq 11–12), as the second part
of the account service's consent prerequisite.

### D3 — Payout readiness is Arkhai payments' signed read-only answer, and paid access stays closed until it is verified

The `payout-status` route answers a current, paid connection from a readiness answer Arkhai
payments signs for the connection's payee: read only, stating its state, the instant it was
read and how long it is valid. The service verifies that answer under the Payments signer
it pins, and answers the storefront signed, carrying the state and `read_at`, with a
`valid_until` never later than Payments' own. It holds no key that can start onboarding. Any
answer it cannot verify, an unreachable Payments, or an absent readiness publication is
answered `error`, so the storefront's payout hold stays closed: a paid connection is never
treated as ready on anything but a verified `ready`. Nothing is recorded, so a retry reads
afresh. The readiness credential, where the publication needs one, is held as the account
service's custody and that publication give it.

Rejected: a key holding onboarding power kept for the read, which is broader than readiness;
and relaying an unsigned read, which gives the storefront no answer it can bound in time.

Decided by the owner, relayed by the coordinator (workflow log seq 13–14), as Arkhai payments'
prerequisite, opened by the coordinator.

### D4 — Registry keys are minted through a narrowly scoped, signed issuer principal

The service holds no registry administrator secret. It mints a dedicated write key per
connection per requested registry through the issuance routes of
`recover-registry-key-issuance`, admitted as an issuer principal that `admit-registry-key-issuers`
gives each registry: signed requests, admitted only to the issuance `PUT`, its withdrawal and
the exact-key revoke, for write-scoped keys, and for keys that principal issued. The service
keeps that change's caller rules: each issuance id is bound to one registry, its verified
descriptor's authority, its origin and its credential, and stated in
`Expected-Registry-Authority`; a lost reply is resolved only under the same issuance id while
consent holds, and by withdrawal once it lapses; a receipt is never delivered, and its key is
revoked by exact id before another attempt; no call falls back to the manual route.

A key is "dedicated", revocable alone and attributed in the registry's logs, never "bound":
any signer holding it can use it until `bind-registry-write-keys-to-principals` lands. A
start naming a registry the service has no issuer for is refused `registry_not_issuable`.

Rejected: the service holding each registry's administrator secret, every power on that
registry; and registry operators minting by hand, which is not self-service.

Decided by the owner, relayed by the coordinator (workflow log seq 15–16), as the SCM change
`admit-registry-key-issuers`, opened by the coordinator.

### D5 — Discovery is one signed, versioned, expiring document under dedicated offline trust

The service is found through `arkhai.seller-services.v1`, served by the service at
`/.well-known/arkhai/seller-services.json` as the exact signed bytes it was configured with:

```json
{"version": "arkhai.seller-services.v1",
 "sequence": 7,
 "generatedAt": "2026-12-21T00:00:00Z",
 "validUntil": "2027-03-21T00:00:00Z",
 "services": {
   "storefront-connection": {
     "environment": "prod",
     "origin": "https://connections.example.test",
     "verificationUri": "https://accounts.example.test/device",
     "principals": [{"scheme": "ed25519", "identifier": "<43 characters>"}]}},
 "signature": {"key": {"keyId": "seller-services-2026", "principal": {"scheme": "ed25519",
               "identifier": "<43 characters>"}}, "protocol": "arkhai.seller-services-signature.v1",
               "proof": "<86 characters>"}}
```

- **Signing.** The document is signed offline, through an SCM signing command, by a dedicated
  seller-services key the marketplace operator holds apart from every service; the service
  never holds it, and holds only its own answer-signing credential. Signing and verification
  use `market_identity`, as every service message does.
- **Trust.** A reader trusts only the one or two principals its configuration pins. Its trust
  is bootstrapped only from operator-supplied configuration or an explicitly selected Arkhai
  installation profile, a configuration file the operator chooses, never a default built into
  code; nothing is trusted on first use.
- **Validity.** `sequence` is required and increases with every signed document; `validUntil`
  is required. A reader persists the highest sequence it accepted for its environment and
  pinned principals, and refuses a document with a lower sequence, or the same sequence with
  other content, or one past its validity. The service refuses to serve a document that does
  not verify under its own configured pins, answering `503` with no body.
- **Rotation.** A key rotates only through controlled overlap: the operator pins the new
  principal beside the old one, publishes documents signed by the new key, then removes the
  old pin. No signed trust update and no automatic replacement under one key exists; an
  update signed by a single stale key changes nothing.

**Its scope against TUF.** `python-tuf`'s `Updater`, fetching one target, loads a trusted
root, walks each newer root version, each verified under both the previous root's and its own
signing threshold (the specification's section 6.1), then verifies the timestamp, snapshot
and targets roles in turn against their thresholds and versions, refuses rollback and
expired metadata at each, and checks the target's length and hashes. This design keeps, for
one document: a pinned signer, a required expiry, a persisted monotonic sequence refusing
rollback and same-sequence changes, and environment binding. It does not have TUF's
separation of roles, its signing thresholds, its signed root rotation, or the freshness a
short-lived timestamp role gives: a stale document stays acceptable until its `validUntil`,
so a document's validity is the longest an outdated directory can be served. It claims no
equivalence to TUF's protections.

Rejected:

- **TUF through `python-tuf`**: four roles to operate, a timestamp signing duty and two new
  dependencies, for one target.
- **The registry directory's authority key**: its tooling and serving are another
  application's, against the service's standing alone.
- **The document without a sequence**: no rollback protection within its validity.
- **A signed trust update chain now**: controlled overlap meets the need; a later change that
  adds one verifies prior and new authorized signers, role and environment binding,
  persisted monotonic versions and expiry, refusal of same-version changes and chain
  continuity (Open Questions).

Decided by the owner, relayed by the coordinator (workflow log seq 17–20), and by the owner's
answer settling the design: option A, with controlled overlap as the one rotation.

### D6 — Order of work with the prerequisites and the CLI

This design is independent of its prerequisites' implementations: every part coupled to
another's wire waits for that wire's reviewed publication (D13), and the rest goes ahead
(D16). The external gates are:

| Gate | Owner | Waits on it |
|---|---|---|
| The consent and restricted paid grant (D1, D2) | The account service | The consent and paid-grant adapters |
| The signed read-only payout readiness (D3) | Arkhai payments | The readiness adapter |
| The registry issuance recovery's reviewed publication | `recover-registry-key-issuance` | The registry issuer adapter |
| The scoped registry issuer principal (D4) | `admit-registry-key-issuers` | The registry issuer adapter |

The CLI's round 2 waits on this change's reviewed publication, never on an unreviewed one.
The prerequisites are coordinated outside this change; this change records no dependency
on a change its branch's index does not list, and claims none landed.

Decided by the owner's answer settling the design, under the owner's delegation of routine
technical decisions.

### D7 — The wire is the CLI's consumed contract

| Route | Operation | Client proof | Exact retry |
|---|---|---|---|
| `POST /v1/storefront-connections` | `storefront-connection.start` | no | refused (`409 start_repeated`) |
| `POST /v1/storefront-connections/token` | `storefront-connection.poll` | yes | sealed within the window |
| `POST /v1/storefront-connections/{c}/installation` | `storefront-connection.acknowledge` | yes | recorded outcome |
| `PUT /v1/storefront-connections/{c}/checks` | `storefront-connection.checks` | no | recorded outcome |
| `POST /v1/storefront-connections/{c}/payout-status` | `storefront-connection.payout-status` | no | read again |
| `DELETE /v1/storefront-connections/{c}` | `storefront-connection.disconnect` | no | recorded outcome |

Every request is admitted only signed by the storefront principal its connection names, under
the version 3 profile, as `Market-Role: seller` (the requester's role), with the service's
principal in its audience. Every answer, refusals of an identified request included, is
signed by the service's principal under the version 3 response profile, bound to its
request, carries `validUntil`, and is sent `no-store`; the service is assigned no market role.

- **Start.** `{case, clientKey, principal, registries (1–8), replaces?, storefront{name,
  baseUrl}}`, signed by the principal it names. Answered `201 {connection, deviceCode,
  userCode, verificationUri, expiresIn: 600, interval: 5, validUntil}`, the user code and
  verification URI being the account service's consent's (D1). Codes are kept only as hashes.
- **Poll.** `{connection, deviceCode}` with both proofs; RFC 8628's `authorization_pending`,
  `slow_down`, `access_denied` and `expired_token` while no set is delivered; the first
  approved poll delivers the whole set (D8) as `200 {connection, credentials, payee,
  validUntil}`, `validUntil` being the issue instant plus 600 seconds.
- **Acknowledge.** Names exactly the delivered credentials, each `installed` or `verified`;
  all `verified` moves the connection to `verified`, otherwise `installed`, and the move
  destroys the sealed values. A `verified` replacement retires the connection it replaces
  (D10).
- **Checks.** `arkhai.storefront-connection-checks.v1`, kept as the storefront's claim, gating
  nothing.
- **Payout status.** D3.
- **Disconnect.** Answers `revoking` or `disconnected` with the instant it was recorded.

A request id once used is bound to its operation, resource and body digest: an exact repeat
is recognised before the freshness check and answered as recorded, with the `validUntil` it
first carried; another body under it is `409 request_identity_reused`. The refusal
vocabulary is the CLI's consumed one: `malformed_request`, `connection_not_found` (also for a
wrong principal, a foreign connection or a wrong device code, consuming nothing),
`request_stale`, `request_identity_reused`, `registry_not_issuable`, `registry_unavailable`,
`payments_not_issuable`, `issuance_unresolved`, `issuance_unavailable`, `redemption_closed`,
`connection_not_issued`, `redemption_window_lapsed`, `acknowledgement_mismatch`,
`connection_not_current`, `payout_status_not_applicable`, `connection_moved` and
`storefront_connection_unavailable`.

A routine technical decision under the owner's delegation, following the contract the CLI's
design consumes.

### D8 — One redemption, all or nothing, and no grant widened by recovery

- **One successful redemption.** A connection's set is delivered by exactly one redemption:
  the first poll, with both proofs, after the set is complete. Only an exact repeat of that
  poll — the same principal, request id and body, with both proofs — before the window ends
  and before an acknowledgement moves the connection, recovers the same sealed outcome. Every
  other poll after delivery is `410 redemption_closed`.
- **All or nothing.** A redeem answer carries every credential the consent names, or none.
  Credentials already minted while another is still pending stay undelivered and recorded;
  only a part still missing is issued, under a new attempt, and only once the earlier attempt
  for it is resolved.
- **Each attempt is recorded before its call.** Under an issuer-owned identity — the
  registry's issuance id, the account service's grant attempt — written before the issuer is
  called. A lost or failed reply is an unknown outcome: while the consent holds, it is
  resolved by the identical repeat; once it lapses, by withdrawal. A receipt never carries a
  secret, so its key is revoked by exact id, confirmed, before another attempt for that
  credential. No outcome is ever inferred from a timer or a list of keys.
- **No duplicate grant.** At most one live key exists per consented credential: a new attempt
  starts only after the earlier one resolved to nothing minted, or to a key whose revocation
  its issuer confirmed. An unresolved attempt holds only its own connection,
  `issuance_uncertain`, answered `503 issuance_unresolved`, and mints nothing new.
- **Nothing widens the grant or the window.** Issuance happens only while the consent's
  validity holds, judged against the account service's stated expiry less the clock
  tolerance the service covers; recovering or completing an issuance issues nothing the
  consent does not name. The 10-minute window runs from the issue instant the service
  recorded when the set completed, and is never restarted by a recovery, a repeat or a later
  issuance. A consent that lapses before the set completes delivers nothing: the service
  withdraws every open attempt, revokes every minted key by exact id, and ends the
  connection `expired` once each issuer confirms.
- **Lapse.** With no acknowledgement within the window, the service destroys the sealed
  values, revokes every delivered key, and ends the connection `install_unconfirmed`,
  releasing any replacement binding; the boundary lapses at 600 seconds.
- **Restarts.** Every state is durable before the reply that depends on it, so a restart
  between an issuer's answer and the storefront's poll resumes from the recorded attempts.

A routine technical decision under the owner's delegation, a consequence of
`adversarial-design.md`'s "A retry is the same request" and "An unknown outcome is neither
success nor failure", and of the registry issuance recovery's caller rules.

### D9 — Same-outcome delivery is sealed for ten minutes, for the original client only

The delivered set is sealed under `keyset-aead` for the window alone, with the record bound
into the envelope, so only the exact repeat of D8 opens it. It is destroyed at the first
acknowledgement that moves the connection, at a disconnect, or at the window's lapse, in the
same transaction as the move. This is delivery, not custody: lasting custody and recovery of
a credential stays with the account service and with each credential's issuer, and outside
the window no copy of a secret exists here.

Decided by the owner, relayed by the coordinator (workflow log seq 21–22).

### D10 — Replacement, disconnect and isolation

- **Replacement.** A start's `replaces` is a request; the consent names it, and approval binds
  it only to a current, `installed` or `verified` connection of the consenting account that
  no other replacement holds, by one compare-and-set recording a fence on both rows. A
  replacement denied, expired or ended `install_unconfirmed` releases the binding, and the
  replaced connection keeps its keys. Only the replacement's `verified` acknowledgement,
  rechecking the binding and fence, retires the replaced connection: `revoking`, each key
  revoked by exact id, then `replaced`. An interrupted retirement resumes from `revoking`.
- **Disconnect.** A storefront-signed disconnect moves an `issued`, `installed` or `verified`
  connection to `revoking`, then `disconnected` once every issuer confirms; an exact repeat
  answers the recorded outcome and revokes nothing; a new one resumes any revocation left.
  A connection the account service reports its consent withdrawn for is ended the same way.
- **Delayed revocation.** A revocation counts only on its issuer's confirmation; until then
  the connection stays `revoking` and a recovery duty repeats it.
- **Isolation.** Every read and write is keyed by the connection's principal, and every
  approval by the consent's account; another's connection is answered as an unknown one.

A routine technical decision under the owner's delegation, following the CLI's consumed
contract.

### D11 — Bounds, and records kept without a retention assumption

User-code entry is the account service's; the service bounds what it controls: pending
connections per principal, a start's registries (at most 8), its body (16 KiB), and the poll
interval through `slow_down`. Connection rows, request records and attempt identities are kept
for the life of the service's records, as the registry keeps its issuance ids, so a late
repeat is always judged against what it repeats; no purge is designed (Open Questions).

A routine technical decision under the owner's delegation.

### D12 — Connecting is not publishing, and dedicated is not bound

No route of this service writes a listing, approves an offer, or enables paid acceptance:
publication stays the storefront's and the publication approval's, and paid acceptance the
storefront's payout hold's. Every surface says a registry key is "dedicated" (D4), and the
paid key "restricted by permission" (D2).

A consequence of the allocation, and of `connect-compute-storefront-cli`'s D13.

### D13 — The producer publication, held by the producer's own tests

The service's package carries, under its `contract_data/`, the connection contract's versioned
schema — `storefront-connection.v1`, covering the six routes, their bodies, answers and
refusals, the client proof and the seller-services document — with examples and refusal
vectors: signed requests and answers, client-proof vectors, every refusal code, the
retry kinds, a lost redeem reply recovered within the window and refused after it, a
same-sequence and a lower-sequence document refused, and the fingerprint vectors. Every value
is synthetic. The service's tests replay every vector against the served service and fail
when its served forms differ from the committed ones, independent of the CLI. The package
declares the version it serves; a later breaking version adds its own files and paths beside
v1. A publication is called reviewed only once its review is recorded; the CLI vendors it then.

Its own adapters consume each prerequisite through that producer's reviewed publication,
vendored under `contract_data/` with its recorded revision and digest; no test frames or signs
another producer's message of its own making (`contract-fixtures.md`).

A convention, following the registry issuance recovery's recorded artifacts and the
Payments and Mediation kits' vendored contracts.

### D14 — Placement, persistence and compatibility

The service is a new runtime service of its own, in the layer `package-layers.md` gives a
service, with its own database (`service-databases.md`), a forward-only migration chain run
at startup, a chart and a Compose entry; its answer-signing credential is read from a file
mounted from a Secret, as the repository's exception for service signing credentials states.
Every state transition is a compare-and-set from the state it read. Planning names the
package. Every form is new against `marketplace-v0.5.0`, so no migration or compatibility path
is owed.

A convention and a consequence, under the owner's delegation.

### D15 — Test levels

Provisional, for planning and review to confirm:

- **Unit:** the state machine and every transition, the request-identity rule, the client
  proof, the bounds, the seller-services verifier's sequence, expiry and environment
  refusals.
- **Integration, on SQLite and PostgreSQL:** each route against doubles of the issuers built
  from their vectors — one redemption, the exact repeat within and after the window, all or
  nothing with one issuer unresolved, a lost reply resolved by repeat and after a consent
  lapse by withdrawal, a receipt revoked before another attempt, a restart between an
  issuer's answer and the poll, lapse at 600 seconds, replacement and its release, disconnect
  with a revocation unconfirmed, seller isolation, payout status failing closed, and
  concurrent polls minting once.
- **Contract:** the producer vectors replayed against the served service (D13).

No live account, payment, registry or credential operation.

### D16 — Implementation cadence

Two rounds, each reviewed before the next:

1. **Round 1, one session, coupled to no prerequisite.** The service, its database and
   record, the six routes and their admission, the state machine and its recovery duty, the
   sealed delivery, the seller-services signer, verifier and serving, and the producer
   publication with its vectors, issuing against ports with no adapter composed.
2. **Round 2, two sessions, each starting only once its producer's reviewed publication is
   vendored.** First, the registry issuer adapter (D4). Second, the account service's consent
   and paid-grant adapters and Arkhai payments' readiness adapter (D1–D3), then the chart,
   Compose entry and the operator documents.

Decided by the owner's answer settling the design.

## Questions a design answers

| Decision | Authority | Others hold | If it lies or stops |
|---|---|---|---|
| Who the seller is | The account service | The consent's account | No consent, no issuance |
| What the storefront may receive | The account service's consent | The service's copy of the record | Nothing outside it is issued; a lapsed consent delivers nothing (D8) |
| Which keys are valid | Their issuers | The sealed set, for ten minutes | A revocation counts only on its issuer's confirmation (D10) |
| Where the service is | The offline-signed seller-services document | The service serves its bytes | An unverifiable, older or expired document is refused (D5) |
| Whether payouts are ready | Arkhai payments' signed answer | The service's relay | Anything unverified is `error`, so paid access stays closed (D3) |

## Risks / Trade-offs

- A connection waits on three prerequisites at their owners and on the registry recovery's
  publication; round 1 proves the service against ports only.
- A paid key acts for the whole account its permissions cover, not one storefront (D2).
- A dedicated write key is usable by any signer holding it until signer binding lands (D4).
- A stale seller-services document stays acceptable until its `validUntil` (D5).
- Records are kept without a purge (D11).

## Migration Plan

None: every form is new (D14). Rollback is removing the service; issued keys are revoked by
their issuers' own routes.

## Open Questions

- **Purging records.** Revisit when the service's records' size needs it, in a change the owner
  approves, with a retention bounded by the longest replay that must still be judged (D11).
- **A signed trust update for the seller-services key.** Revisit if controlled overlap cannot
  meet an operator's rotation, with the checks D5's rejection names (D5).
