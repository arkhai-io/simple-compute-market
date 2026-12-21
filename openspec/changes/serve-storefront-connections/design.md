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
answers; the seller signs in through the existing login on the account service's `/connect`
page, sees those details, compares the storefront's principal fingerprint with the one the CLI
printed, and approves or denies there. The account service answers a signed consent record the
service verifies under a dedicated connection-consent signer it pins, a purpose-bound key
distinct from the login issuer keys that sign account certificates, and the service issues
nothing without a record that holds.

```json
{"type": "arkhai.storefront-connection.v1",
 "connection": "sc_3M7QK2W9DZ5H8RTBXJ4NCVP6YA",
 "storefront": {"name": "Example GPU rack", "base_url": "https://storefront.example.test",
                "principal_fingerprint": "E8VG-DJV3-9SSD-QEQD",
                "client_key_digest": "<43 characters>"},
 "case": "paid",
 "registries": ["example-registry"],
 "credentials": [{"credential": "registry-write", "dedication": "dedicated",
                  "registry": "example-registry"},
                 {"credential": "payments", "permissions": ["transactions:read", "…"]}],
 "replaces": null}
```

The consent's account is the connection's approver and its payee. The service keeps the
consent record as evidence beside the connection.

**Two records, two lifetimes (design review 12 N2).** The consent is two records, and only the
first is ever authority to issue:

- **The approval** is short-lived and bounds the original issuance and delivery alone: every
  mint, every transfer of a secret to this service and the first successful poll happen within
  its validity, and no mint authority outlives it. It does not shorten the installation window
  (D8): the first acknowledgement alone may follow its expiry, before the window's own end,
  and gains no secret access, mint or authority by it (design review 16 F4). It is never
  renewed, extended or reused. Its validity runs from the approval instant, and the wire
  states that origin.
- **The standing record** is the seller's approval and its provenance for a storefront that is
  already connected, and carries its withdrawal. It is not a continuing consent to issue: it
  authorizes no later mint, replacement or credential. Credentials already issued stay subject
  to their issuers' own expiry and revocation, to the seller's withdrawal and to disconnect.

No renewal flow, no scope expansion and no replacement exists without a fresh, explicit
approval, which is a new start; no credential lifetime is chosen here.

SCM owns the market-facing wire, as `docs/development/ARCHITECTURE.md` makes the account
service's contract SCM's publication, and decides it here, as these obligations of the account
service, written in `marketplace-identity` and published as reviewed producer vectors through
the identity kit in an early section of round 1 that depends on no other part of this change
(D16), so the account service has a wire to implement against and neither side waits on the
other (design review 12 N1):

- **The request** is the example above, signed by the service as role `connection-service`
  at the account service, an audience dedicated to this service, never the BFF caller and
  never a buyer or account key. It names the storefront's principal fingerprint and the
  digest of the connection's client key, so every later binding can cover both (design review
  16 F1). Every exchange runs over an authenticated, encrypted channel, and every answer is
  signed.
- **The roles are per direction** (design review 16 F3). Each is admitted only by the authority
  that receives the request, never carries a seller authority, and is distinct from every
  existing role: `connection-service` for this service's requests to the account service, and
  `connection-delivery` for the account service's delivery to this service (D2), admitted
  only from the delivery principal this service pins, a key distinct from the consent signer
  and from the login issuer keys. The prohibition on a market role (D7) is of a seller role
  and of any role on this service's answers.
- **The consent record** carries the connection, the storefront's name, base URL and principal
  fingerprint, the payee account, the case, the registries, the credentials and permissions,
  any replacement, its approval validity, with its origin, and the standing record's identity, signed by the
  dedicated connection-consent signer. A record that names anything the request did not is
  refused.
- **The state read** is one authoritative, signed read the service polls (D10): the approval's
  state (`pending`, `approved`, `denied`, `expired`) with the `expiresIn` and `interval` this
  service relays, and the standing record's state (`active`, `withdrawn`). It carries the
  withdrawal; there is no second signal.
- **The paid grant's delivery** is in D2: the account service delivers the key to this
  service, in a request only, to one fixed peer; no answer of the account service carries it.
- **The device code's supersession**: a repeated start is answered with a fresh device code
  that invalidates the old one, and only while the same start is pending; the user code, the
  verification URI and every deadline stay the first start's (D7; design review 16 F6).

The account service owns the behaviour: authorization, scope, custody and the bound on the
consent requests it accepts. The wire puts no account certificate on the storefront and changes
neither the buyer certificate, the account key nor a buyer login or BFF grant, and the account
service keeps no extra copy of a secret for it. The original authenticated seller's express
approval at the account service binds the payee, the storefront and the exact request, and, for
a replacement, the account that owns the replaced connection. The consent adapter still waits
for the account service's own reviewed publication of an implementation that replays those
vectors (D6); the account service's device-code supersession is recorded there as its
dependency.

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
service. The ownership of the wire is the owner's answer to design review 07 F1, taking the
first alternative. The wire's content, the dedicated signer and the two lifetimes are the
owner's answers to design review 12 N1 and N2 (first alternatives, with the stated
constraints), and the paid grant's delivery in a request is the owner's answer to design review
16 F1, all taken as delegated technical dispositions within the original seller approval and
credential custody, not a new authority grant.

### D2 — A paid connection's Payments and Mediation key is the account service's restricted grant

For a `paid` connection only, the account service mints, on a consent that holds, the
approving account's own key with exactly the consented permissions, and delivers it once to
this service for delivery to the storefront. The consented set is the narrowest a storefront's
settlement and dispute work needs:

| Granted | Withheld |
|---|---|
| `transactions:read`, `transactions:attach`, `events:start`, `events:stop`, `events:reverse`, `balances:read`, `cases:read`, `cases:file`, `cases:append` | buyer spending (`transactions:approve`, top-ups, auto-recharge, faucet), cash administration (withdrawals, onboarding), webhooks, and the dispute authority's own event kinds |

An empty permission list is never requested, since an empty list grants full access at
Arkhai payments. The key acts for the account it belongs to, so every surface calls it
restricted by permission, never limited to one storefront.

**The delivery carries the secret in a request, never in an answer** (design review 16 F1,
the owner's option (a)). `marketplace-identity` refuses a secret-bearing route whose secret a
re-run can neither answer again nor supersede, and expressly admits a secret carried only in
the request, which is never recorded and does not constrain the route's declaration. So no
answer of the account service carries the key. The wire, as the account service's obligations
(D1):

1. **The mint request.** This service records an attempt id, the window's start (D8) and the
   grant's exact binding before it calls, then asks the account service, as role
   `connection-service`, to mint for that attempt. The binding is the connection, the
   approval's identity, the payee, the permission set's digest, the storefront's principal
   fingerprint and the digest of the connection's client key, which the account service
   treats as one typed binding to the exact authoritative grant it mints. The account service
   records the attempt id before it mints, mints at most once per attempt id, mints only
   after this request and only while both the approval holds and the window (D8) runs, never
   mints again for an attempt, and answers the request without a secret, stating the key's id
   once it has minted.
2. **The delivery.** The account service delivers the key in one signed request, as role
   `connection-delivery`, only to the one preconfigured peer, this service's fixed endpoint,
   over an authenticated, encrypted channel, never to a callback a caller supplies. The request
   names the attempt, the connection, the approval, the key's id, the permission digest, the
   payee, the storefront's fingerprint and the client-key digest, covers its body by digest,
   and carries the secret in its body alone. This service refuses it unless every binding
   equals its own record, the attempt is `awaiting` and the window is open; it then seals the
   secret (D9) in the same transaction that moves the attempt to `sealed`, and answers a
   receipt without a secret. An exact repeat answers the same receipt and seals nothing again;
   the same attempt with another body is refused. The account service keeps the secret only in
   the memory of the one request it is sending, retries it only there and never after the
   window, and keeps it in no queue, log or store. Losing that memory loses the secret.
   The key's id the service compares is the one the mint answer stated; where that answer was
   lost, it is the id the account service's own key-state read states for the attempt, taken
   before the delivery is compared, so a delivery never fails on an id the service could not
   know (design review 20 F4). Where a delivery's first attempt crashed and an exact repeat is
   answered `exact_retry_outcome_unknown`, the account service reads this service's custody
   state before it does anything else: `sealed` or `acknowledged` ends the matter, and only an
   attempt confirmed `awaiting`, within the window, is delivered again, the same exact payload
   from the original memory under a new request id and the same attempt; with no authoritative
   state, or with no memory, it sends nothing and the key is revoked by exact id. No retry, mint
   or delivery happens outside both the approval's and the window's bounds.
3. **A late or out-of-state delivery is fenced.** After the window ends, or once the attempt
   is `fenced` or `withdrawn` by a terminal transition, a delivery is refused `409
   delivery_fenced` and its secret is neither sealed nor kept. Each terminal transition writes
   the fence in the same transaction as the move, so a delivery and a terminal transition
   either seal and are then destroyed with the set, or are fenced and refused, and both end in
   a key revoked by exact id.
4. **Reconciliation is secretless and each authority answers for its own facts.** The account
   service answers an attempt's key state: `not_minted`, `minted` with the key's id, `revoking`
   or `revoked`; `not_minted` is authoritative only when the account service also withdrew the
   attempt, so no later mint is possible. This service answers an attempt's custody state to the
   delivery principal: `awaiting`, `sealed`, `fenced`, `acknowledged` or `withdrawn`. A lost
   mint request is repeated under the same attempt id and answers the attempt's state. A lost
   acknowledgement of a delivery is recovered by the exact repeat from memory while it lasts,
   and by the two reads after it; the account service's lost memory is recovered by revoking the
   key by exact id, and a replacement needs a new start and a new approval.
5. **No mint follows an uncertain outcome.** An attempt whose outcome is unknown holds only its
   connection, `issuance_uncertain`, and issues nothing new; it is resolved only by the account
   service's authoritative state (a key revoked and confirmed, or `not_minted` with the attempt
   withdrawn), never by a timer, a name, an empty answer or a list.
6. **Deletion of the sealed copy has two causes and two meanings.** `acknowledged` records a
   copy destroyed on the first successful acknowledgement; the key is live under the
   connection and nothing is revoked by that destruction, nor by the later deletion of a
   receipt or status record on retention. `withdrawn` records a copy destroyed on a failure, a
   lapse, an expiry or a disconnect; the key is revoked by exact id, confirmed by the account
   service, and counts only on that confirmation. No name alone revokes.
7. **A lost reply between this service and the storefront** is recovered only by D8's
   same-outcome delivery, from the sealed set, to the original proven recipient within the
   window.

The delivery's route is `RECORDED`: its answer is a receipt without a secret, and the replay
state holds the request's hash, never its body (D7). The common retry rule is unchanged. This
service holds no credential that can mint for another account. A revocation at Arkhai payments
takes effect within its stated validation cache, and the service reports the connection
`revoking` until the account service confirms it. The account service's implementation of
these obligations is its own reviewed publication (D6).

An `introductions` connection receives no Payments or Mediation key.

Rejected: this service holding the credential that mints keys for any account, which is broad
payment authority; an introductions-only milestone, against the stated scope; a hand-off
answered by the account service, whose lost answer it cannot answer again or supersede; and a
MODIFIED identity requirement admitting such an answer, which the delivery request makes
unnecessary.

Decided by the owner, relayed by the coordinator (workflow log seq 11–12), as the second part
of the account service's consent prerequisite; the delivery's direction is the owner's answer to
design review 16 F1 (option (a), with the client-key digest in every binding, one fixed peer
and the two kinds of deletion distinguished).

### D3 — Payout readiness is Arkhai payments' signed read-only answer, and paid access stays closed until it is verified

The `payout-status` route answers a current, paid connection from a readiness answer Arkhai
payments signs for the connection's payee: read only, account only, stating its state, the
instant it was read (`readAt`) and its validity (`validUntil`), which Payments' proposed
publication sets to 60 seconds from before its evidence read. The service verifies that answer
under the Payments signer it pins and refuses a stale one, and answers the storefront signed,
carrying the state and `read_at`, with a `valid_until` never later than Payments' own: it never
extends upstream validity. It holds no key that can start onboarding. Only Payments' own
signed state is relayed as a state, under the names Payments' own reviewed publication gives
(this design names none but `ready`, the one state a paid connection acts on; design review
12 N7). An
answer it cannot verify, a stale one, an unreachable Payments or an absent readiness
publication is answered with a signed refusal, `503 storefront_connection_unavailable`, never
as a state, so the storefront's payout hold stays closed and the CLI classes the answer as
`reachability`, holding a listing on its last-published terms as its design settled, while a
signed state other than `ready` remains Payments' verdict: a paid connection is never treated as
ready on anything but a verified `ready`. Nothing is recorded, so a retry reads afresh. The
readiness credential, where the publication needs one, is held as the account service's
custody and that publication give it, and the adapter waits for the reviewed publication, not
the proposal.

Rejected: a key holding onboarding power kept for the read, which is broader than readiness;
relaying an unsigned read, which gives the storefront no answer it can bound in time; and
answering an outage as a signed `error`, which presents silence as Payments' verdict and
closes and reopens every paid listing around each outage (design review 07 F5, alternative 1
chosen over having the CLI reclassify `error`).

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
     "verificationUri": "https://accounts.example.test/connect",
     "principals": [{"scheme": "ed25519", "identifier": "<43 characters>"}]},
   "payments": {
     "environment": "prod",
     "paymentsOrigin": "https://payments.example.test",
     "mediationOrigin": "https://mediation.example.test"}},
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

Option A was chosen by the owner's answer, relayed by the coordinator (workflow log seq 17–20).
Controlled overlap as the one rotation, with no signed trust update, was selected by the
coordinator under the owner's delegation of routine technical decisions as the simplest path
the owner's choice permits; it is not a direct reply of the owner, who offered a signed trust
update in option A and did not say to drop it (design review 07 F10). A later change may add
one (Open Questions).

The `payments` entry gives the Payments and Mediation origins per environment, because the
CLI refuses a paid connect while the document names none. A reader's persisted sequence is a
duty on the CLI and on the storefront's payout probe, which read the same document, and is
carried in the CLI's return to design (D6).

### D6 — Order of work with the prerequisites and the CLI

This design is independent of its prerequisites' implementations: every part coupled to
another's wire waits for that wire's reviewed publication (D13), and the rest goes ahead
(D16). The external gates are:

| Gate | Owner | Waits on it |
|---|---|---|
| The consent, its device-code supersession and the restricted paid grant's delivery, status, fence and revocation (D1, D2) | The account service | The consent and paid-grant adapters |
| The signed read-only payout readiness (D3) | Arkhai payments | The readiness adapter |
| The registry issuance recovery's reviewed publication | `recover-registry-key-issuance` | The registry issuer adapter |
| The scoped registry issuer principal (D4) | `admit-registry-key-issuers` | The registry issuer adapter |

The consent and paid-grant wire is not one of these gates: SCM owns and publishes it in round 1
(D1, D16); the gate is the account service's own reviewed publication of an implementation
that replays it. Payments' proposed readiness publication, with `readAt` and `validUntil`, and
the registry issuer's publication are consumed only once reviewed; a gate is never resolved by
a timer or by an absence from an issuer list.

The CLI's round 2 waits on this change's reviewed publication, never on an unreviewed one.
When it returns to its own design it takes: this service as its producer; the sequence rule
and where a storefront persists the highest sequence it accepted; the offline signer in place
of the registry directory key; the `payments` entry; a state read both after
`exact_retry_expired` and whenever a recorded answer arrives past its `validUntil` (D7; design
review 12 N4); a repeated start answered with the same connection and a fresh device code, no
longer refused, the user code, URI and deadlines unchanged (D7; N3, 16 F6); a start answer
whose `verificationUri` differs from the signed document's refused, the document naming the
exact `/connect` page (D5; 16 F5); the first acknowledgement possibly following the approval's
expiry, before the window's end, and `installed` advancing to `verified` later, still preceded by
its own verification of the running storefront's signed status and every credential's checks
(D7, D8; 16 F4, 20 F1); the mapping of Payments' published payout states to its own
vocabulary, `pending`, `incomplete` and `error` today (D3; N7); `expired_token` for a set that
could not complete; and `reachability` for a `503 storefront_connection_unavailable` payout
answer. It is a named, reviewed return to design that resolves these before any coupling, and
this service's publication is not vendored by the CLI until it has.
The prerequisites are coordinated outside this change; this change records no dependency
on a change its branch's index does not list, and claims none landed.

Decided by the owner's answer settling the design, under the owner's delegation of routine
technical decisions, and amended by design review 07 F1, F4 and F5.

### D7 — The wire is the CLI's consumed contract

| Route | Operation | Client proof | Exact retry (`marketplace-identity`) |
|---|---|---|---|
| `POST /v1/storefront-connections` | `storefront-connection.start` | no | `RERUN`: the connection's stored request id recognises the repeat; while that start is pending the re-run supersedes the device code (below), and otherwise answers the connection as applied, without a code |
| `POST /v1/storefront-connections/token` | `storefront-connection.poll` | yes | `RERUN`: within the window the re-run answers the connection's sealed set again; the sealed set is a domain record, never a recorded outcome |
| `POST /v1/storefront-connections/{c}/installation` | `storefront-connection.acknowledge` | yes | `RECORDED`, standard retention |
| `PUT /v1/storefront-connections/{c}/checks` | `storefront-connection.checks` | no | `RECORDED`, standard retention |
| `POST /v1/storefront-connections/{c}/payout-status` | `storefront-connection.payout-status` | no | `RERUN`: a read, answered afresh |
| `DELETE /v1/storefront-connections/{c}` | `storefront-connection.disconnect` | no | `RECORDED`, standard retention |
| `PUT /v1/storefront-connection-deliveries/{a}` | `storefront-connection.deliver` | no | `RECORDED`, standard retention: the answer is a receipt without a secret, and the request's secret is never recorded (D2) |
| `GET /v1/storefront-connection-deliveries/{a}` | `storefront-connection.delivery-status` | no | `RERUN`: a read of the attempt's custody state, answered afresh |

The last two routes are not storefront routes and are not in the CLI's consumed contract:
they are admitted only signed by the account service's delivery principal this service pins,
as role `connection-delivery` with this service's principal in the audience (D1, D2).

`RECORDED` outcomes and replay reservations are bounded as the identity specification bounds
them, 24 hours by default and operator-configurable, and hold no secret. A late exact retry
past retention is answered `410 exact_retry_expired`. The connection's rows and the issuers'
attempt identities are the service's durable domain records and are not replay state (D11).
Current-state recovery is a non-secret answer from those records: an acknowledgement or
disconnect sent under a new request id whose body names what the connection already is, is
answered signed with the recorded state and a fresh `validUntil`, never with a secret and never
a second change; one naming something else is `409 connection_moved`. The CLI therefore reads
the connection's state by sending the same body anew after `exact_retry_expired`, and also when
a recorded answer arrives past its `validUntil`, since a recorded outcome keeps the
`validUntil` it first carried and is refused by a client past it (design review 12 N4). This recovery
is a requirement on the CLI's named return to design (D6): it confirms the form in its reviewed
design before coupling, or the form changes here first.

Every storefront request is admitted only signed by the storefront principal its connection
names, under the version 3 profile, as `Market-Role: seller` (the requester's role), with the
service's principal in its audience. Every answer, refusals of an identified request included, is
signed by the service's principal under the version 3 response profile, bound to its
request, carries `validUntil`, and is sent `no-store`; the service is assigned no seller role
and no role on its answers, and its own requests to the account service sign as
`connection-service` (D1).

- **Start.** `{case, clientKey, principal, registries (1–8), replaces?, storefront{name,
  baseUrl}}`, signed by the principal it names. Answered `201 {connection, deviceCode,
  userCode, verificationUri, expiresIn, interval, validUntil}`, the user code, verification
  URI, `expiresIn` and `interval` being the account service's consent's (D1), relayed and never
  fixed here; the verification URI is the one page the signed seller-services document names, `/connect`; the service relays no consent answer naming another, answering `503 storefront_connection_unavailable`, and the CLI refuses an answer that differs (16 F5, 20 F3). Codes are kept only as hashes. **A repeated start** by the same principal under the
same request id and body, while that connection is still pending, is the only supersession: the
re-run answers the same connection with a fresh device code and invalidates the earlier one,
asking the account service to supersede its own device code only; the user code and the
verification URI are the first start's and unchanged. A device code is never recorded as a
replay outcome, and a repeat never restores a permission a denial, an expiry or a lapse took
away. It restarts no deadline (`expiresIn`, the
approval's validity and `validUntil` stay the first start's), and it touches no approval, no
grant issued and no `verified` connection. Once the start is no longer pending, the repeat is
answered as applied from the connection's record, without a device code. The account service's
supersession is recorded as its dependency (D1, D6) and `start_repeated` is no longer a refusal
(design review 12 N3).
- **Poll.** `{connection, deviceCode}` with both proofs; RFC 8628's `authorization_pending`,
  `slow_down`, `access_denied` and `expired_token` while no set is delivered, `expired_token`
also answering a connection that ended `expired` because its set could not complete; the first
  approved poll delivers the whole set (D8) as `200 {connection, credentials, payee,
  validUntil}`, `validUntil` being the window's start plus 600 seconds (D8).
- **Acknowledge.** Names exactly the delivered credentials, each `installed` or `verified`;
  all `verified` moves the connection to `verified`, otherwise `installed`, and the first move
  destroys the sealed values. The first acknowledgement alone is bounded by the window; a later
  acknowledgement moving `installed` to `verified`, which needs no secret, has no deadline
  here, and a `verified` one may arrive first. The service verifies the acknowledgement's two
  bound proofs, the storefront principal's signature and the connection's client key's, and
  records the storefront's attestation as its claim; it never claims to have observed the
  storefront running, and the claim gates nothing but the move. The CLI's contract is not
  relaxed by this: it still verifies the running storefront's signed status naming this
  connection and every credential's checks before it sends `verified` (D6; design review 20
  F1).
  An acknowledgement naming what the connection already is is current-state recovery and moves
  nothing; one naming a later state than it holds is a move. A `verified` replacement retires the connection it replaces
  (D10).
- **Checks.** `arkhai.storefront-connection-checks.v1`, kept as the storefront's claim, gating
  nothing.
- **Payout status.** D3.
- **Disconnect.** Answers `revoking` or `disconnected` with the instant it was recorded.

A request id once used is bound to its operation, resource and body digest: an exact repeat
within retention is recognised before the freshness check and answered as its route's retry
resolution says, a recorded outcome keeping the `validUntil` it first carried; another body
under it is `409 request_identity_reused`. The refusal vocabulary is the CLI's consumed one,
with the identity specification's `request_in_progress`, `exact_retry_expired` and
`exact_retry_outcome_unknown`: `malformed_request`, `starts_limited`, `connection_not_found` (also for a
wrong principal, a foreign connection or a wrong device code, consuming nothing),
`request_stale`, `request_identity_reused`, `delivery_fenced`, `delivery_mismatch`, `attempt_not_found` (the three of the delivery routes), `registry_not_issuable`, `registry_unavailable`,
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
  No secret is held beyond the window: the window (below) starts at the earliest possible
  mint, so a credential minted while another is pending is destroyed or revoked by the window's
  end, never kept pending past it (design review 07 F3, alternative 2 with alternative 3's
  ordering; no extension of custody). The set is minted in one short sequence with the paid
  grant last, after a probe of every issuer. The probe can only delay minting and guarantees
  nothing, since reachability cannot be known before a call. A set that is not complete within
  the window has every partial grant revoked by exact id, each confirmed by its issuer, and
  no sealed copy kept. Until every revocation is confirmed the connection stays `revoking`
  (or `issuance_uncertain` for an operation whose outcome is unknown), polls answering `503
  issuance_unresolved`; once each is confirmed it ends `expired`, a terminal state, and polls
  answer `expired_token`. A replacement needs a fresh start and a fresh approval (design
  review 12 N5).
- **Each attempt is recorded before its call.** Under an issuer-owned identity — the
  registry's issuance id, the account service's grant attempt — written before the issuer is
  called. A lost or failed reply is an unknown outcome, resolved only by an authoritative
  receipt and exact revocation (design review 16 F2). A registry's repeat of its issuance
  answers a receipt that carries no secret, so a lost `201` loses its key: the receipt states
  the key's id, the service revokes it by exact id, confirmed, and a new issuance under a new
  issuance id follows only while the approval holds and the window runs, and otherwise after a
  fresh start and approval. A registry attempt whose approval lapses is resolved by
  withdrawal. The paid grant is never repeated for its secret: its delivery is D2's, and a
  receipt never carries a secret, so its key is revoked by exact id, confirmed, before another
  attempt for that credential. No outcome is ever inferred from a timer, a list of keys, a name or an empty
  answer.
- **No duplicate grant.** At most one live key exists per consented credential: a new attempt
  starts only after the earlier one resolved to nothing minted, terminal non-issuance, or a key
  whose revocation its issuer confirmed, and only while the authority is valid. An unresolved
  attempt holds only its own connection, `issuance_uncertain`, answered `503
  issuance_unresolved`, and mints nothing new. Absence from an issuer's key list and the
  passing of a timer never resolve an uncertain operation.
- **Nothing widens the grant or the window.** Issuance happens only while the approval's
  validity holds (D1), judged against the account service's stated expiry less the clock
  tolerance the service covers; recovering or completing an issuance issues nothing the
  consent does not name, and no mint authority outlives the approval. The 10-minute window is
  counted from one instant, the window's start, recorded before the first issuance attempt's
  call as the earliest possible mint. The approval bounds every mint, every transfer of a
  secret to this service and the first successful poll; it does not end the window. The first
  acknowledgement alone may follow the approval's expiry, and must arrive before the window's
  start plus 600 seconds; that gives no secret access, mint, remint or authority and extends
  nothing (design review 16 F4). Every deadline, the poll's `validUntil` and the
  acknowledgement's lapse among them, counts from that instant. It is
  never restarted by a recovery, a repeat or a later issuance, and no fresh mint or delayed
  grant happens beyond it. After it ends, a new attempt needs proof that the earlier one's
  revocation is confirmed or that nothing was issued, a valid authority and, once the approval
  has expired, a fresh start with a fresh approval: retrying never opens a new window. An
  approval that lapses before the set completes delivers nothing: the service withdraws every
  open attempt, revokes every minted key by exact id, and ends the connection `expired` once
  each issuer confirms. Delivery needs the approval to hold at the first successful poll; a set
  completed while it held but first polled after it lapsed is revoked in the same way.
- **Delivery in the window.** A paid grant's delivery (D2) is sealed only while the attempt is
  `awaiting` and the window is open; after the window or a terminal move it is fenced, and the
  fence and the move are one transaction. The window's lapse, an expiry, a disconnect or a
  withdrawal moves an `awaiting` attempt to `withdrawn` in the transaction that destroys its
  copies.
- **Lapse.** With no acknowledgement within the window, the service destroys every copy of the
  sealed values, revokes every delivered key, and ends the connection `install_unconfirmed`,
  releasing any replacement binding; the boundary lapses at 600 seconds.
- **Restarts.** Every state is durable before the reply that depends on it, so a restart
  between an issuer's answer and the storefront's poll resumes from the recorded attempts.

A routine technical decision under the owner's delegation, a consequence of
`adversarial-design.md`'s "A retry is the same request" and "An unknown outcome is neither
success nor failure", and of the registry issuance recovery's caller rules.

### D9 — Same-outcome delivery is sealed for ten minutes, for the original client only

The set, from its first mint to its delivery, is sealed under `keyset-aead` for the window
alone, with the record bound
into the envelope, so only the exact repeat of D8 opens it. It is destroyed at the first
acknowledgement that moves the connection, at a disconnect, or at the window's lapse, in the
same transaction as the move, every copy with it. A destruction on the first acknowledgement
leaves the keys live and records the attempt `acknowledged`; a destruction on any other cause
records it `withdrawn` and revokes the keys by exact id (D2). A secret delivered in a request
(D2) is sealed as a minted one is, and a refused one is not kept. This is delivery, not custody: lasting custody and recovery of
a credential stays with the account service and with each credential's issuer, and outside
the window no copy of a secret exists here.

Decided by the owner, relayed by the coordinator (workflow log seq 21–22), and held to the
window by design review 07 F3: no custody is extended.

### D10 — Replacement, disconnect and isolation

- **Replacement.** A start's `replaces` is a request; the consent names it, and approval binds
  it only to a current, `installed` or `verified` connection of the consenting account that
  no other replacement holds, by one compare-and-set recording a fence on both rows; the
  replacement needs its own fresh, explicit approval. The prior connection stays active until
  the replacement is `verified`, which is its running verification, apart from `installed`. The
  binding is released only on authoritative terminal evidence that the replacement will not be
  `verified`: it is denied, expired, ended `install_unconfirmed`, disconnected, withdrawn or
  itself replaced, each counted only once its own revocations are confirmed; while the
  replacement is `revoking` or `issuance_uncertain`, or is `installed` and has none of these
  ends, the hold stands, and a seller frees it by disconnecting the replacement. None of this
  revokes the predecessor: it keeps its keys (design review 20 F2). Only the replacement's `verified` acknowledgement,
  rechecking the binding and fence, retires the replaced connection: `revoking`, each key
  revoked by exact id, then `replaced`. An interrupted retirement resumes from `revoking`.
- **Disconnect.** A storefront-signed disconnect moves an `issued`, `installed` or `verified`
  connection to `revoking`, then `disconnected` once every issuer confirms; an exact repeat
  answers the recorded outcome and revokes nothing; a new one resumes any revocation left.
  The service learns of a withdrawal by asking the account service for the consent's state
  (D1) on each storefront poll and on its recovery duty's interval, accepting that interval
  as the detection lag (design review 07 F9, alternative 1); a connection whose standing
  record is withdrawn, `verified` ones included, is ended the same way, each key revoked by
  exact id and counted only on confirmation. An approval's expiry after the set was delivered
  ends nothing. An account service that does not answer has said nothing: silence grants
  nothing and never revokes by itself, so the last verified state stands, while delivery and
  issuance wait for a fresh verified one (design review 12 N8).
- **Delayed revocation.** A revocation counts only on its issuer's confirmation; until then
  the connection stays `revoking` and a recovery duty repeats it.
- **Isolation.** Every read and write is keyed by the connection's principal, and every
  approval by the consent's account; another's connection is answered as an unknown one.

A routine technical decision under the owner's delegation, following the CLI's consumed
contract.

### D11 — Bounds, and records kept without a retention assumption

User-code entry and the bound on consent requests are the account service's (D1); the service
bounds what it controls: pending connections per principal and, beside it, a global,
operator-configured cap on pending connections and rate of starts, refused `429
starts_limited`, since a principal is chosen freely by the caller and bounds no start traffic
toward the account service (design review 07 F8, alternative 1); a start's registries (at most
8), its body (16 KiB), and the poll interval through `slow_down`. Two kinds of record are kept
apart. The domain records, the connection rows and the issuers' attempt identities, are kept
for the life of the service's records, as the registry keeps its issuance ids, so an
attempt's identity is never reused and a repeat is judged against what it repeats; they hold no
secret beyond the window. The replay reservations and recorded outcomes are protocol state,
time-limited as the identity specification requires, 24 hours by default; they never hold a
secret. No purge of the domain records is designed (Open Questions).

A routine technical decision under the owner's delegation.

### D12 — Connecting is not publishing, and dedicated is not bound

No route of this service writes a listing, approves an offer, or enables paid acceptance:
publication stays the storefront's and the publication approval's, and paid acceptance the
storefront's payout hold's. Every surface says a registry key is "dedicated" (D4), and the
paid key "restricted by permission" (D2).

A consequence of the allocation, and of `connect-compute-storefront-cli`'s D13.

### D13 — The producer publication, held by the producer's own tests

The service's package carries, under its `contract_data/`, the connection contract's versioned
schema — `storefront-connection.v1`, covering the six storefront routes and the two delivery routes, their bodies, answers and
refusals, the client proof and the seller-services document — with examples and refusal
vectors: signed requests and answers, client-proof vectors, every refusal code, the
retry kinds, a lost redeem reply recovered within the window and refused after it, a
same-sequence and a lower-sequence document refused, the fingerprint vectors, and the
paid grant's delivery: a delivery, its exact repeat answering the same receipt, a late delivery
fenced, a binding mismatch (connection, approval, key id, permission digest, payee,
fingerprint, client-key digest) refused, an unknown attempt, a delivery from another signer or
under another role, a lost mint request, a lost mint answer whose key id is taken from the
key-state read, a crashed first delivery attempt repeated only after the custody read confirms
`awaiting`, both states' reads, and a start answer whose verification URI differs from the
document's, refused. Every value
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
mounted from a Secret, as the repository's exception for service signing credentials states
once this change names the service in it and in `marketplace-identity`'s requirement for
that file (a MODIFIED requirement in this change's delta, and the `AGENTS.md` exception row a
promotion destination); the `keyset-aead` keyset is read from a file its configuration names,
in the same way.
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
  from their vectors — one redemption, the exact repeat within and after the window, a repeated start superseding a pending device code and answered as applied after it, all or
  nothing with one issuer unresolved, a lost reply resolved by repeat and after a consent
  lapse by withdrawal, a receipt revoked before another attempt, a restart between an
  issuer's answer and the poll, lapse at 600 seconds, replacement and its release, disconnect
  with a revocation unconfirmed, seller isolation, payout status failing closed, and
  concurrent polls minting once, a late exact retry of an acknowledgement and a disconnect
  past retention answered `exact_retry_expired` and recovered by current state, a pending
  credential never held past the window across a long uncertain attempt, a lost registry reply answered by a receipt, its key revoked by exact id and replaced under a new issuance id, a paid grant's delivery sealed, repeated exactly, fenced late and refused on a mismatch, a lost delivery or lost memory of it revoked by exact id after the account service's authoritative state, destruction on the first acknowledgement leaving the keys live against destruction on a failure revoking them, a first acknowledgement after the approval's expiry before the window's end and one after it lapsing, `installed` advancing to `verified`, a repeated start leaving the user code and deadlines unchanged, a lost mint answer's key id taken from the key-state read, a crashed delivery attempt resent only on a confirmed `awaiting` custody state, an `installed` replacement's binding released only by an authoritative terminal end, a silent account service revoking nothing, an approval that lapses after delivery ending nothing, a recorded answer arriving past its `validUntil` read as current state, a global start cap
  and rate, a consent withdrawn or lapsed after completion, and a payout answer refused as
  stale.
- **Contract:** the producer vectors replayed against the served service (D13), and the consent
  and paid-grant vectors replayed by the identity kit's own tests (D16).

No live account, payment, registry or credential operation.

### D16 — Implementation cadence

Two rounds, each reviewed before the next:

1. **Round 1, two sessions, coupled to no prerequisite.** First, an early, independent
   section: the account service's consent and paid-grant obligations written in
   `marketplace-identity` (D1) with their synthetic producer vectors through the identity kit,
   owned by SCM so that no side waits on the other. Second, the service, its database and
   record, the six storefront routes, the two delivery routes and their admission, the state machine and its recovery duty, the
   sealed delivery, the seller-services signer, verifier and serving, and the producer
   publication with its vectors, issuing against ports with no adapter composed.
2. **Round 2, two sessions, each starting only once its producer's reviewed publication is
   vendored.** First, the registry issuer adapter (D4). Second, the account service's consent
   and paid-grant adapters and Arkhai payments' readiness adapter (D1–D3), then the chart,
   Compose entry and the operator documents.

Decided by the owner's answer settling the design, amended by design review 07 F1; the cadence
is a technical decision under the owner's delegation. Planning fixes the section numbers.

## Questions a design answers

| Decision | Authority | Others hold | If it lies or stops |
|---|---|---|---|
| Who the seller is | The account service | The consent's account | No consent, no issuance |
| What the storefront may receive | The account service's consent, on the wire SCM publishes | The service's copy of the record | Nothing outside it is issued; a lapsed consent delivers nothing (D8) |
| Which keys are valid | Their issuers | The sealed set, for ten minutes | A revocation counts only on its issuer's confirmation (D10) |
| Where the service is | The offline-signed seller-services document | The service serves its bytes | An unverifiable, older or expired document is refused (D5) |
| Whether payouts are ready | Arkhai payments' signed answer | The service's relay | Anything unverified is a signed refusal, never a state, so paid access stays closed (D3) |

## Risks / Trade-offs

- A connection waits on three prerequisites at their owners and on the registry recovery's
  publication; round 1 proves the service against ports only.
- A paid key acts for the whole account its permissions cover, not one storefront (D2).
- A dedicated write key is usable by any signer holding it until signer binding lands (D4).
- A stale seller-services document stays acceptable until its `validUntil` (D5).
- Domain records are kept without a purge; replay state is bounded (D11).
- The paid key lives in the account service's memory between its mint and the delivery, so a
  restart there costs the key, which is revoked by exact id, and needs a new start and a new
  approval (D2).

## Migration Plan

None: every form is new (D14). Rollback is removing the service; issued keys are revoked by
their issuers' own routes.

## Open Questions

- **Purging records.** Revisit when the service's records' size needs it, in a change the owner
  approves, with a retention bounded by the longest replay that must still be judged (D11).
- **A signed trust update for the seller-services key.** Revisit if controlled overlap cannot
  meet an operator's rotation, with the checks D5's rejection names (D5).
