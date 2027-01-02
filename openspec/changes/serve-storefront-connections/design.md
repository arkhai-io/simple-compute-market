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
- **The account service's implementation is coupled to this wire.** It is relied on only
  through its own reviewed publication (D6).
- **An admission core records every answer of a `RECORDED` route**, refusals included
  (`kit/authenticated-requests`, `AdmissionCore.finish`), so a non-final refusal belongs only on
  a `RERUN` route.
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
connection would receive, and relays the user code and verification URI the account service
answers. The seller signs in through the existing login on the account service's `/connect`
page, sees those details, types the last group of the client fingerprint their own CLI shows (D19), and
approves or denies there. The account service answers a signed consent record the service
verifies under a dedicated connection-consent signer it pins, a purpose-bound key distinct
from the login issuer keys that sign account certificates, and the service issues nothing
without a record that holds. The consent's account is the connection's approver and its
payee.

**Two records, two lifetimes.** The consent is two records, and only the first is ever
authority to issue:

- **The approval** is short-lived and bounds the original issuance and delivery alone: every
  mint, every transfer of a secret to this service and the first successful poll happen within
  its validity, and no mint authority outlives it. It does not shorten the installation window
  (D8): the first acknowledgement alone may follow its expiry, before the window's own end,
  and gains no secret access, mint or authority by it. It is never renewed, extended or
  reused. Its validity runs from the approval instant, which the wire states. The account
  service judges both bounds on its own clock, from the approval instant, inclusive, to the end,
  exclusive, and answers a grant before the first `409 consent_not_approved`, recording
  nothing. This service requires the verified record and judges the end alone, earlier by its
  clock tolerance (D8): a lower bound on its clock would refuse a fresh approval for ordinary
  skew and protect nothing, since the account service judges every paid mint.
- **The standing record** is the seller's approval as provenance for a connected storefront,
  and carries its end. It authorizes no later mint, replacement or credential. Credentials
  already issued stay subject to their issuers' own expiry and revocation, to the seller's
  withdrawal and to disconnect.

No renewal flow, scope expansion or replacement exists without a fresh, explicit approval,
which is a new start; no credential lifetime is chosen here.

**SCM owns the wire.** `docs/development/ARCHITECTURE.md` makes the account service's contract
SCM's publication, so the wire is decided here, written in `marketplace-identity` as the
account service's obligations, and published as reviewed producer vectors through the identity
kit in a round of its own that depends on nothing else (D16). It states every point a service
needs before it can implement its side.

**The channel, the roles and the signers.** Every exchange runs over an authenticated,
encrypted channel under the version 3 profile, and every answer is signed. The roles are per
direction, each admitted only by the authority that receives the request, distinct from every
existing role and carrying no seller authority: `connection-service` for this service's
requests to the account service, under an audience dedicated to it, never the BFF caller and
never a buyer or account key; and `connection-delivery` for the account service's requests to
this service (D2). Two keys of the account service sign this wire, distinct from each other,
from the login issuer keys and from its custody signer:

| Signer | Signs | Nothing else |
|---|---|---|
| The consent signer | The account service's answers to `connection-service`, and the consent record | No delivery, status read or fence |
| The transfer signer | The delivery, the fence and the custody-status read (D2) | No consent, login, custody or answer |

The dedicated transfer signer is the owner's choice over reusing the consent signer, relayed by
the coordinator.
The owner creates its key only through later approved provisioning; this change creates none.

**The operations the account service serves**, each a `POST` under its private
`/connections/` prefix, signed and bound to the resource it names:

| Route | Operation | Resource | Exact retry |
|---|---|---|---|
| `consents` | `consent_request` | the connection | `RERUN`: while pending, the same user code, verification URI and expiry; afterwards the state, with no code; another body is `409 consent_mismatch` |
| `{connection}/state` | `consent_state` | the connection | `RERUN`: a read |
| `{connection}/grant` | `grant` | the connection | `RERUN`: recognised by the attempt's record, it answers that record and never calls the key provider again |
| `{connection}/grant/{attempt}` | `grant_state` | the attempt | `RERUN`: closing an unrecorded attempt is one-way (D2) |
| `{connection}/acknowledge` | `acknowledge` | the connection | `RERUN`: recognised by the recorded kind (D17) |
| `{connection}/withdraw` | `withdraw` | the connection | `RECORDED` |
| `{connection}/payout-readiness` | `payout_readiness` | the connection | `RERUN`: a read (D3) |

A `RECORDED` route's every answer is its recorded outcome, a refusal included, so no answer
on one can be "not recorded". The operations with a non-final answer are therefore `RERUN`,
and the common retry rule is unchanged. An exact retry while the first attempt runs is the
profile's `request_in_progress`. `503 attempt_pending`, `503 delivery_unresolved`, `503
storefront_connections_off` and `503 paid_connections_unavailable` are non-final: they mean ask
again, and prove nothing.

**The other request and answer bodies.** Their member layout is fixed by the identity kit's
published vectors; D2 shows a delivery. Each is exact: an undefined member is `422
malformed_request`. `standing` is `{id, state, cause}` as in the state read, `cause` being left
out, never `null`, while the record is `active`. A connection, an attempt, an approval and a
standing record are each named by an identifier of 1 to 128 ASCII characters, the first a letter
or digit and the rest letters, digits, `_`, `.`, `:` or `-`; another spelling is `422
malformed_request`. A refusal's whole body is `{"code": "<the code>"}`, the profile's own
refusals keeping the profile's form.

| Operation | Request body | Answer |
|---|---|---|
| `consent_request` | the typed details below | the consent answer |
| `consent_state` | `{connection}` | the state read |
| `grant` | the binding of D2 without a key id, and `details_digest` | `{attempt, state: "minted", key_id}` |
| `grant_state` | `{connection, attempt}` | `{attempt, state, key_id}`, `state` one of `minted`, `revoking`, `revoked`, `not_minted`; `key_id` null exactly for `not_minted` |
| `acknowledge` | `{connection, standing_record, details_digest, kind, recorded_at}` | `{recorded, standing}` |
| `withdraw` | `{connection, standing_record, details_digest, cause}` | `{standing}` |
| `payout_readiness` | `{connection}` | `{connection, readiness}`, Payments' signed answer as its exact bytes in unpadded base64url |
| delivery (D2) | the binding with `key_id`, and `secret` | the custody status |
| fence (D2) | the binding with `key_id` | the custody status |
| custody status read (D2) | none | the custody status |

**The refusals** of the account service's operations, beside the profile's own:

| Case | Answer |
|---|---|
| A body, detail, permission list or `retained` value outside its one form | `422 malformed_request` |
| A withdrawal cause the connection service may not state | `422 malformed_request` |
| Other details or another binding than the consent's | `409 consent_mismatch` |
| Paid connections not offered, at a consent request, or at a first grant that nothing earlier in D2's order refuses | `409 paid_connections_not_offered` |
| Switched off for storefront connections, at a consent request or a first grant (D18) | `503 storefront_connections_off`, not final |
| A dependency paid connections need is failing, at a consent request or a first grant that nothing in D2's order refuses; nothing recorded | `503 paid_connections_unavailable`, not final |
| A prerequisite key issued whose secret the account service does not hold (D2) | `503 issuance_unresolved` |
| Pending consent requests at their cap | `429 consent_requests_limited` |
| A pending code that can no longer be opened, until the request expires | `503 consent_code_unavailable` |
| A pending consent read too soon; apart from the cap on pending requests | `400 slow_down` |
| Another attempt on the connection while one is outstanding, uncertain, or once a key exists | `409 grant_in_progress`, `503 issuance_unresolved`, `409 grant_exists` |
| A first grant while the account's paid issuance is held | `503 issuance_unresolved` |
| The key provider definitively issues nothing, for the paid key or for its prerequisite (D2) | `502 grant_refused` |
| The prerequisite's outcome is unknown (D2) | `503 issuance_unresolved` |
| A first grant at or after the approval's end | `410 consent_lapsed` |
| A first grant at or after the window's end, the approval still holding | `410 grant_window_lapsed` |
| A grant after the standing record has begun to end | `410 connection_withdrawn` |
| A grant under an attempt already closed, or for a connection closed to grants | `409 grant_closed` |
| A grant on a consent not approved | `409 consent_not_approved` |
| A new consent request committing more than 600 seconds after its origin | `410 consent_request_lapsed` |
| A connection the account service holds nothing for | `404 connection_not_found` |
| An unknown mint outcome | `503 attempt_pending`, not final |
| A report for an active paid connection whose delivery is not yet proven | `503 delivery_unresolved`, not final |
| A report for a paid connection definitely issued no key | `409 grant_missing` |
| Readiness that cannot be relayed | `503 payout_readiness_unavailable` |

`503 delivery_unresolved` is non-final (D17). `503 issuance_unresolved` states that something is
unresolved and not what: its three cases look the same to this service, which infers nothing from
it and settles the attempt by its key state (D2, D8). A refusal this table and the profile do not give
for an operation proves nothing, and an attempt is still closed only on the key state (D2).
`grant_missing` is final (D17). Toward the storefront this service answers
`consent_requests_limited` as `429 starts_limited`, and `consent_code_unavailable` or `payout_readiness_unavailable` as `503
storefront_connection_unavailable`, an earlier device code standing; it answers a consent
request refused `storefront_connections_off` or `paid_connections_unavailable` the same way, and
takes either refusal at a grant as proving nothing (D8).

**A consent request commits only in time.** The account service creates a consent only while
the committing transaction's instant is no later than the request's `Market-Request-Origin`
plus 600 seconds, and otherwise refuses `410 consent_request_lapsed` and records nothing. The
bound is on the origin, which every re-signing of an exact retry keeps, so it covers a request
already admitted. This service sends one consent request per connection, under one request id
and origin, and repeats only that; a start repeated after the bound, with no consent committed,
is answered `503 storefront_connection_unavailable`, and connecting takes a new start. A
consent the account service has accepted stays readable: it is never answered `connection_not_found`.

**What `connection_not_found` shows.** By itself, nothing. It shows that there is no standing
record only as a verified, signed answer to a state read, where this service has never held any
answer showing that the account service holds the connection (a consent answer, a state, a
record or an attempt), and the read was made after the consent request can no longer commit:
its origin plus 600 seconds, later by this service's configured clock tolerance. It never
negates a standing record, a mint or an unresolved attempt already known, and on any other
operation, or otherwise, it is silence.

**The typed details.** The request carries exactly this and no account:

```json
{"type": "arkhai.storefront-connection.v1",
 "connection": "sc_3M7QK2W9DZ5H8RTBXJ4NCVP6YA",
 "storefront": {"name": "Example GPU rack", "base_url": "https://storefront.example.test",
                "principal": "ed25519:<43 characters>",
                "client_key_digest": "iD2nlmYt9ULEK0Z02QxDpcjNZ0cNYayzxkIdFfp3uG0"},
 "case": "paid",
 "registries": ["example-registry"],
 "credentials": [{"credential": "registry-write", "dedication": "dedicated",
                  "registry": "example-registry"},
                 {"credential": "payments", "permissions": ["transactions:read", "…"]}],
 "retained": ["<the payee-only readiness permission>"],
 "replaces": null}
```

- **Identities are bound whole.** `principal` is the storefront's complete principal and
  `client_key_digest` the full digest of the connection's client key (D19). No fingerprint is
  on the wire: each side computes one for display.
- **One spelling.** `registries` is in ascending order without duplicates; `credentials` holds
  one `registry-write` per registry in that order, then `payments` in a paid request; the
  permissions are D2's nine in D2's order. `name` and `base_url` are the exact strings of the
  signed start. Any other spelling, or an undefined member, is `422 malformed_request`.
- **`retained`** names what the account service holds for the connection and never delivers. A
  paid request names exactly the payee-only readiness permission of Arkhai payments' reviewed
  publication, equal to the name both sides are configured with; an introductions request
  carries `[]`. The seller sees it apart from the delivered permissions, and this service never
  receives that key (D3). A `retained` permission that is also among the delivered ones is `422
  malformed_request`: one detail cannot say a permission is both delivered and never delivered.
- **The details digest** is the SHA-256 of the whole details as RFC 8785 canonical JSON (the
  identity kit's `canonical_json`), in unpadded base64url, as every digest of this wire is. The
  grant, the acknowledgement report and the withdrawal name it, so a request about other
  details is refused `409 consent_mismatch`.

**The consent answer** is `{user_code, verification_uri, expires_at, interval}`. The account
service issues no device code: it authenticates this service by its signature and would never
check one, so this service issues the storefront's (D7). The account service answers the
original user code again only to the same authenticated pending request, extends no deadline,
and bounds its life and the attempts to enter it. Because it must answer it again, it keeps the
code recoverable while pending under its established storage protection, never as durable
plaintext, and in no log, audit or replay record. This service keeps no user code: a repeat of
a start repeats the consent request. A user code alone grants nothing: approving needs the
seller's sign-in, the fingerprint match and the explicit decision.

**The consent record** is a compact JWS, `alg` `EdDSA`, `typ`
`arkhai-storefront-consent+jws`, `kid` the consent signer's principal:

```json
{"format": "arkhai.storefront-connection-consent.v1",
 "audience": "ed25519:<the connection service>",
 "account": "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
 "approval": "ap_5K1D…", "standing_record": "sr_9T4C…",
 "details": {"type": "arkhai.storefront-connection.v1", "…": "the request's details, whole"},
 "approved_at": "2026-12-22T09:59:30Z", "valid_until": "2026-12-22T10:09:30Z"}
```

`details` equals the request's or the record is refused, so a record can widen nothing and one
comparison shows it. `approval` and `standing_record` are the two records' identities.
`valid_until` is `approved_at` plus 600 seconds, exclusive. The service keeps the exact record
as evidence beside the connection.

**The state read** is the one authoritative, signed read of a consent for its whole life:

```json
{"connection": "sc_3M7QK2W9DZ5H8RTBXJ4NCVP6YA",
 "approval": {"state": "expired", "expires_at": "2026-12-22T10:08:00Z",
              "valid_until": "2026-12-22T10:09:30Z"},
 "standing": {"id": "sr_9T4C…", "state": "ended", "cause": "failed"},
 "record": "<the consent record>",
 "read_at": "2026-12-22T10:12:00Z", "valid_until": "2026-12-22T10:13:00Z"}
```

`approval.state` is `pending`, `approved`, `denied` or `expired`; `standing` and `record` are
null until approval. `approved` is answered only while the approval holds. From its
`valid_until` on the read answers `expired`, with that `valid_until`, the consent record and the
standing record kept, so an `expired` approval with a record was given and has ended, and one
without was never given. The approval's end alone changes nothing of the standing record; only
the lapse of a never-used paid approval does (D2), and nothing is minted again. `standing.state`
is `active`, `revoking` or `ended`, and carries a `cause` — `withdrawn`, `disconnected`,
`replaced`, `lapsed` or `failed` — exactly when it is not `active`. A record that has begun to
end reads `revoking` while any revocation the account service owes is unconfirmed, a lapsed one
included, and `ended` once every one is confirmed. Its cause is the first recorded and never
changes (D17). A read of a pending consent sooner than `interval` is refused `400 slow_down`,
which this service treats as no answer (D10). There is no second read and no second signal.

**The withdrawal** is the one way this service ends a connection at the account service. It
names the connection, the standing record, the details digest and a cause this service may
state: `disconnected`, `lapsed` or `failed`. `withdrawn` is the seller's and `replaced` follows
from a recorded `verified` report (D17). One that finds the record already ending is answered
with the standing record as it is, its first cause included, and changes neither. It revokes
every key the account service holds for the
connection by exact id, ends only that connection, and adds no power to the withdrawal the
account service already grants this caller.

The account service owns the behaviour: authorization, scope, custody and the bound on the
consent requests it accepts. The wire puts no account certificate on the storefront, changes
neither the buyer certificate, the account key nor a buyer login or BFF grant, and gives the
account service no extra copy of a secret. The consent adapter still waits for the account
service's own reviewed publication of an implementation that replays the vectors (D6).

Rejected:

- **The seller approving in the CLI with an account-key signature, SCM keeping the scope
  record**: it moves scoped authorization to SCM, which the allocation gives the account
  service.
- **Widening the existing login**: scopes on every market certificate, or admitting this
  service as the web client's custody caller, which may sign as any account.
- **An approval page hosted by SCM**: it needs the account service to register a client that
  redirects to it, the same prerequisite with a browser surface added.
- **Deferring the service** until consent exists elsewhere.
- **A device code issued by the account service**: a second secret on the wire that its issuer
  never checks.
- **A poll before approval and a separate status after it**: two answers about one consent to
  reconcile.
- **A record that copies the details flat with their digest**: a comparison per member, and a
  digest this service can compute itself.
- **Leaving `retained` out of the details or their digest**: the digest would not cover all the
  seller was shown.
- **`RECORDED` grant and acknowledgement routes, retried under fresh request ids**: a non-final
  refusal would be replayed to every exact retry.

Decided by the owner, relayed by the coordinator (workflow log seq 9–10), as the narrow
consent prerequisite through the existing login. The ownership of the wire, its two lifetimes
and the delivery's direction follow the owner's answers to design reviews 07, 12 and 16. The
wire's exact forms are technical dispositions under the owner's standing delegation within the
existing seller authorization, not new owner quotes and no new authority grant.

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
restricted by permission, never limited to one storefront. An `introductions` connection
receives no Payments or Mediation key and has no grant, delivery or custody status.

**The delivery carries the secret in a request, never in an answer.** `marketplace-identity`
refuses a secret-bearing answer that a re-run can neither answer again nor supersede, and
admits a secret carried only in the request, which is never recorded. So no answer of the
account service carries the key.

**The binding.** Every message about an attempt names the same members, compared whole: the
attempt, the connection, the approval, the payee, the permission digest (over the ordered
permissions, as D1's details digest is taken), the recipient — the storefront's complete
principal and the client-key digest — and the window's start and end; and, once a key exists,
its id. The recipient is the original proven client and never changes, and the window is the
attempt's original one and never moves.

1. **The mint request.** This service records an attempt id, the window's start (D8) and the
   binding before it calls, then asks as `connection-service`. The account service refuses a
   binding that is not its own record, records the attempt before it calls its key provider,
   mints at most once per attempt, admits one attempt per connection not proven to have issued
   nothing, and mints only while both the approval and the window hold, judging the window on
   its own clock as the earlier of the stated start and the request's arrival, plus 600
   seconds. It answers once the key is minted, with the key's id and no secret, and states no
   delivery. A repeat under the same attempt answers the attempt's record: `minted` with the
   key id, the refusal that closed it, or `503 attempt_pending`. From the attempt's recording
   until it is closed or the paid call's outcome is known, the prerequisite's issuance in flight
   included, a repeat and a key-state read answer `503 attempt_pending`. Another attempt is refused `409
   grant_in_progress` while one is outstanding, `503 issuance_unresolved` while one is
   uncertain and `409 grant_exists` once a key exists. No repeat mints.

   **Order and closing.** After admission, a recorded attempt answers its record, and one named
   under another binding is `409 consent_mismatch` and changes nothing. A first grant under an
   attempt not recorded is judged in one transaction, in this order, and the first case that
   holds is the answer. An account service switched off for storefront connections refuses it
   `503 storefront_connections_off` before this order, recording nothing (D18); a recorded
   attempt still answers its record.

   | Order | Case | Answer | The attempt |
   |---|---|---|---|
   | 1 | The consent's own checks: `connection_not_found`, `consent_mismatch`, `consent_not_approved` | as D1 gives | not recorded |
   | 2 | The standing record has begun to end, other than by the lapse of an eligible never-used paid approval | `410 connection_withdrawn` | closed |
   | 3 | At or after the approval's end | `410 consent_lapsed` | closed |
   | 4 | At or after the window's end | `410 grant_window_lapsed` | closed |
   | 5 | The connection is closed to grants | `409 grant_closed` | not recorded |
   | 6 | Another attempt on this connection: outstanding, of unknown outcome, or with a key issued | `409 grant_in_progress`, `503 issuance_unresolved`, `409 grant_exists` | not recorded |
   | 7 | The account's paid issuance is held | `503 issuance_unresolved` | not recorded |
   | 8 | The paid gate is shut | `409 paid_connections_not_offered` | closed |

   *Closed* means recorded, in the refusing transaction, as closed with nothing minted: a repeat
   answers the same refusal whatever has changed since, the gate's reopening included, never
   reaches the key provider, and the key state is `not_minted`. *Not recorded* means the refusal
   leaves no trace: a repeat under the same attempt is judged afresh, and a key-state read closes
   the attempt (item 8), after which a grant under it is `409 grant_closed`.

   **The paid gate** is an authoritative decision: whether the account service's configuration and
   its operator's state offer paid connections. Missing required configuration shuts it, and so
   does switching the service off for storefront connections.

   **A passing outage is not the gate.** A dependency that paid connections need and that is
   failing for the moment is unavailability, which decides nothing and closes nothing:

   - At a first grant it is judged only where none of cases 1–8 holds, so the order stands. The
     answer is `503 paid_connections_unavailable`, non-final: nothing is recorded and no call is
     made. A consent request is answered the same, nothing recorded.
   - The connection service may repeat the grant under the same attempt id while every
     create-capable gate holds, never under another attempt. A key-state read closes the
     unrecorded attempt as for any refusal that records nothing, after which a grant under it is
     `409 grant_closed`.
   - Once the attempt is recorded and before its paid call is marked, no call is made while the
     dependency fails. Repeats and reads answer `503 attempt_pending`; the account service makes
     the one call when the dependency returns and every gate holds, and otherwise closes the
     attempt at its bound (below).
   - A failure during a marked call is an unknown outcome, never a refusal.

   **The paid call is marked before it is made.** The account service durably marks the attempt's
   call in one transaction that judges cases 2, 3, 4 and 8 again, and only then calls. The mark
   and the attempt's closure exclude each other, so a closed attempt is never called for.

   - **Unmarked** means no paid call was made. The account service must close a recorded,
     unmarked attempt no later than the first of the approval's end, the window's end and the
     standing record's end, or as soon as it recovers if it was not running then. On recovering
     before those it either closes the attempt or, only while every gate holds and no
     prerequisite has failed or is unknown, marks and makes the one call. Where a prerequisite
     has failed or is unknown it closes the attempt. No recovery issues under an expired or
     withdrawn authority. A closed attempt answers the prerequisite's answer where that failed or
     is unknown, else the refusal of the case that holds, else `409 grant_closed`, and its key
     state is `not_minted`.
   - **Marked** means the call may have started. It is never made again, for the paid key or the
     prerequisite, which carries a mark of its own: the outcome is settled only by reads that
     create nothing, and by revocation.

   Closing an attempt clears only that attempt's own hold. A prerequisite's hold, another
   attempt's and every revocation owed stay.

   **The lapse of a never-used paid approval.** A paid approval is eligible where no paid key was
   ever minted under it and, at its `valid_until`, no issuance under it, paid or prerequisite, is
   outstanding or of unknown outcome. An eligible approval's standing record lapses, cause
   `lapsed`, at the instant `valid_until`, whenever the account service's own work records it: it
   reads `revoking` until the retained key's revocation is confirmed, then `ended`.
   Only an explicit end accepted before that instant supersedes the lapse, one sent with the cause
   `lapsed` included. An end arriving at or after it finds the record already ending and changes
   neither the cause nor the answer to a grant, so a first grant is judged at case 3, `410
   consent_lapsed`. An explicit end of a connection whose approval is not eligible still wins at
   case 2. A recorded attempt keeps its answer, and the lapse moves no deadline and permits no
   issuance.

   The account service makes no call that could create a key once the standing record has begun to
   end, at or after either bound, or with the paid gate shut. It judges cases 2, 3, 4 and 8 again
   in the transaction that marks the one paid call; one that holds then closes the attempt with
   its refusal, no paid call having been made. A key a call yields after a withdrawal is revoked
   by exact id. Neither bound moves, and no refusal creates authority to replace.

   **The prerequisite of a paid grant.** The account service must hold the consent's `retained`
   readiness key (D3) before it asks for the paid key. Where issuing it definitively fails, the
   grant is `502 grant_refused`; where its outcome is unknown, `503 issuance_unresolved`. Either
   closes the attempt with that answer before any paid call is made, so a repeat answers the same,
   and the paid key's state is `not_minted`, for that attempt alone. `503 attempt_pending` stays
   the answer for the paid call's own unknown outcome. The prerequisite's issuance is the account
   service's own obligation, recorded, held and reconciled apart from the attempt:

   - **A key without its secret is never held.** The connection holds a prerequisite key only
     where the account service has its secret: not where the reply that carried it was lost, nor
     where it was answered and could not be kept. The account service then owes that exact key's
     revocation at once and holds the account until it is confirmed. A grant still being answered
     is `503 issuance_unresolved`, closing the attempt with no paid call, the paid key
     `not_minted`. An answer already given is not rewritten, and nothing is issued again. The
     account service assumes no provider will state a secret twice.
   - **A hold is cleared only by its own evidence.** The table under "The account's paid hold"
     gives each. A `not_minted`, a definite failure or a confirmed revocation settles the one
     issuance it names and no other.
   - **An unknown outcome stays unknown.** Silence, elapsed time and a closed attempt never make
     it a failure, and reconciling it later changes no answer already recorded for the attempt.
   - **A cancellation frees nothing.** A withdrawal of the connection clears no hold, so a grant
     for a new connection of that account is still refused at case 7. The withdrawn connection's
     standing record stays `revoking` until the prerequisite is settled; a key found issued is
     revoked by exact id, and nothing revives the standing record, a revoked key or the attempt.

   **The account's paid hold.** The account's paid issuance is held, without a gap, from the
   transaction that records an attempt until that attempt is settled, and while a prerequisite's
   issuance is in flight or unknown. Each hold is its own obligation, cleared by its own proof:

   | What holds the account | What alone clears it |
   |---|---|
   | A recorded attempt with no paid key issued | The account service's own record that none was and none can be: the attempt closed before any paid call, or the key provider's definitive refusal of the one made |
   | A paid key whose mint was answered and which was never sent | The account service's own record that the attempt carries no send mark, closed in the same transaction to any later send. The key's revocation is still owed |
   | A paid key that may have been sent: its attempt is marked | This service's verified `acknowledged` status for that binding, or the confirmed revocation of that exact key |
   | A paid call of unknown outcome | The definitive proof that nothing was issued or, where a key is found issued, the confirmed revocation of that exact key: its secret is lost, so it is never sent |
   | A prerequisite in flight or of unknown outcome | The definitive proof that nothing was issued, or the finding of the key it issued with its secret, which the connection then holds; for a key whose secret the account service does not hold, or an unknown one found issued after the connection had begun to end, the confirmed revocation of that exact key |

   A verified `sealed` clears nothing: the copy may still be withdrawn. A key the account service
   knows and has only to revoke, a retained key at an ordinary end among them, is no uncertain
   issuance and holds no account by itself; its revocation is owed, and its standing record reads
   `revoking`, until confirmed.

   A hold refuses only the first grant of another attempt (case 7). It never delays the attempt it
   comes from: that attempt's one paid call, its delivery, its sealing, the redemption and the
   acknowledgement go on under their own gates, and the pre-call judgement does not read it.

   This service does not see the prerequisite and needs no form for it. D8 states what it does
   with each answer.

   **The vector cases.** Round 1's sequence vectors (D16) hold each case below, all synthetic. A
   case naming several conditions has them all true at once, which is what shows the order. No
   case makes a paid call but the one that says so.

   | Case | Answer | Afterwards |
   |---|---|---|
   | Consent not approved; gate shut | `409 consent_not_approved` | not recorded |
   | Standing record ending by an explicit end accepted before any lapse; approval and window ended; gate shut | `410 connection_withdrawn` | closed, `not_minted` |
   | Approval and window ended; account held | `410 consent_lapsed` | closed, `not_minted` |
   | Window ended, approval holding; connection closed to grants | `410 grant_window_lapsed` | closed, `not_minted` |
   | Connection closed to grants; account held; gate shut | `409 grant_closed` | not recorded |
   | Another attempt outstanding; account held; gate shut | `409 grant_in_progress` | not recorded |
   | Another attempt of unknown outcome; gate shut | `503 issuance_unresolved` | not recorded |
   | Another attempt with a key issued; account held; gate shut | `409 grant_exists` | not recorded |
   | Account held through another connection; gate shut | `503 issuance_unresolved` | not recorded |
   | The same attempt again, that hold cleared by its own evidence, gate open, both bounds holding | `minted` | one paid call |
   | A held refusal, then a key-state read, then the same attempt again | `503 issuance_unresolved`, `not_minted`, `409 grant_closed` | closed by the read |
   | Gate shut alone | `409 paid_connections_not_offered` | closed, `not_minted` |
   | The same attempt again once the gate is open | `409 paid_connections_not_offered` | unchanged |
   | Switched off; consent not approved | `503 storefront_connections_off` | not recorded |
   | The same attempt again once switched on, both bounds holding, nothing else refusing | `minted` | one paid call |
   | Switched off after the attempt is recorded and before the paid call | `409 paid_connections_not_offered` | closed, `not_minted` |
   | Eligible never-used paid approval past `valid_until`, its lapse recorded; window ended; account held | `410 consent_lapsed` | closed, `not_minted` |
   | The same, an explicit end with cause `lapsed` accepted before `valid_until` | `410 connection_withdrawn` | closed, `not_minted` |
   | The same, an explicit end arriving after `valid_until`, before or after the lapse is recorded | `410 consent_lapsed` | closed, `not_minted`; cause `lapsed` |
   | Approval not eligible (an issuance outstanding at `valid_until`), an explicit end accepted afterwards | `410 connection_withdrawn` | a new attempt closed, `not_minted` |
   | A repeat, or a key-state read, while the prerequisite or the paid call is in flight | `503 attempt_pending` | unchanged |
   | A grant for another connection of the account while an issuance is in flight | `503 issuance_unresolved` | not recorded |
   | Gate shut, or the standing record ending, after the prerequisite is held and before the paid call | the refusal of case 8, or of case 2 | closed, `not_minted` |
   | Prerequisite definitively fails; repeated | `502 grant_refused` both times | closed, `not_minted` |
   | Prerequisite's outcome unknown; repeated after a long silence | `503 issuance_unresolved` both times | closed, `not_minted`; account held |
   | The same attempt again once the prerequisite is settled, either way | `503 issuance_unresolved` | unchanged; that hold alone cleared |
   | A grant for another connection of the account, after the attempt's `not_minted` is read and the prerequisite is still unknown | `503 issuance_unresolved` | not recorded; account held |
   | The connection withdrawn while its prerequisite is unknown, then a grant for a new connection of the account | standing `revoking`, never `ended`; `503 issuance_unresolved` | account held |
   | That prerequisite is found issued | standing `revoking`, then `ended` once that exact key's revocation is confirmed | account held until that confirmation; nothing minted for the closed attempt |
   | A grant for another connection of the account while a minted key is not yet marked, is `awaiting`, or is verified `sealed` | `503 issuance_unresolved` each time | not recorded |
   | The same, once the verified status is `acknowledged`, or once the exact key's revocation is confirmed | `minted` | one paid call for the new attempt |
   | A minted key never sent, its attempt closed to sending | the other connection's grant is judged with that hold cleared | the unsent key's revocation still owed, its standing record `revoking` |
   | An ordinary end with a known retained key's revocation unconfirmed, then a grant for another connection | judged with no hold from that key | the first connection's standing record `revoking` |
   | A recorded attempt named under another binding | `409 consent_mismatch` | unchanged |
   | A paid dependency failing; nothing else refusing | `503 paid_connections_unavailable` | not recorded; no call |
   | The same attempt again once the dependency returns, every gate holding | `minted` | one paid call |
   | A paid dependency failing; account held | `503 issuance_unresolved` | not recorded |
   | A paid dependency failing; gate shut | `409 paid_connections_not_offered` | closed, `not_minted` |
   | The dependency refusal, then a key-state read, then the same attempt | `503 paid_connections_unavailable`, `not_minted`, `409 grant_closed` | closed by the read |
   | A dependency fails after the attempt is recorded and before the mark; repeated and read | `503 attempt_pending` | no call while it fails; one call once it returns inside the bounds, or closed at the bound |
   | Recovery of an unmarked attempt after a bound | that bound's refusal | closed, `not_minted`; no paid call |
   | Recovery of an unmarked attempt inside the bounds with its prerequisite unknown | `503 issuance_unresolved` | closed, `not_minted`; prerequisite hold stands |
   | Recovery of a marked attempt with no outcome | `503 attempt_pending` | no second call; held |
   | A closure and a mark race | the winner's | never both |
   | Prerequisite answered with no secret the account service can hold; repeated | `503 issuance_unresolved` both times | closed, `not_minted`; exact revocation owed; account held until confirmed |
   | A prerequisite of unknown outcome later found issued with no secret held | `503 issuance_unresolved`, unchanged | exact revocation owed; held until confirmed; nothing issued again |

2. **The delivery.** The account service sends the key in one signed request, as
   `connection-delivery` under the transfer signer, only to this service's one preconfigured
   endpoint, over an authenticated, encrypted channel whose certificate it verifies first,
   following no redirect and never to an address a request names. The body is the binding and
   the secret. This service seals it (D9) in the transaction that moves the attempt from
   `awaiting` to `sealed`, only while every member equals its own record and the approval and
   the window hold, and answers the attempt's status as the receipt. The account service is the
   authority for key ids, and the delivery may arrive before the mint answer is processed: where
   this service holds no id for the attempt, it takes the one in the first delivery or fence that
   is fully authenticated (the pinned transfer signer, its role, this audience) and whose every
   other member equals its record for that connection and attempt. It records that id once. A
   later message, mint answer or key-state answer naming another id is a mismatch and changes
   nothing, and a refused message establishes no id. Taking an id moves no deadline and mints
   nothing.

   A delivery's body nests `recipient` and `window` as the status form does, with the secret
   beside the binding:

```json
{"attempt": "ga_7Q2M…", "connection": "sc_3M7QK2W9DZ5H8RTBXJ4NCVP6YA",
 "approval": "ap_5K1D…", "payee": "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
 "permissions_digest": "iSGxSNo_ESaBqwrtF929yshCT5zJqI1Vn3F6zQvAGV8",
 "recipient": {"principal": "ed25519:<43 characters>",
               "client_key_digest": "iD2nlmYt9ULEK0Z02QxDpcjNZ0cNYayzxkIdFfp3uG0"},
 "window": {"starts_at": "2026-12-22T10:00:00Z", "ends_at": "2026-12-22T10:10:00Z"},
 "key_id": "key_01JF…", "secret": "<the key>"}
```

3. **The custody status.** The receipt, the status read and the fence's answer have one form:

```json
{"format": "arkhai.storefront-connection-delivery-status.v1",
 "attempt": "ga_7Q2M…", "connection": "sc_3M7QK2W9DZ5H8RTBXJ4NCVP6YA",
 "approval": "ap_5K1D…", "key_id": "key_01JF…",
 "payee": "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
 "permissions_digest": "iSGxSNo_ESaBqwrtF929yshCT5zJqI1Vn3F6zQvAGV8",
 "recipient": {"principal": "ed25519:<43 characters>",
               "client_key_digest": "iD2nlmYt9ULEK0Z02QxDpcjNZ0cNYayzxkIdFfp3uG0"},
 "window": {"starts_at": "2026-12-22T10:00:00Z", "ends_at": "2026-12-22T10:10:00Z"},
 "state": "acknowledged",
 "first_acknowledgement": {"kind": "installed", "at": "2026-12-22T10:04:12Z"}}
```

   `key_id` is null only while this service has not learned it, in `awaiting` or `fenced`, and
   never in `sealed`, `acknowledged` or `withdrawn`, each of which had a key. A null one is
   compared on the rest of the binding, an attempt having at most one key; any other must be the
   attempt's. `first_acknowledgement` is present exactly in `acknowledged`. An answer that does
   not verify, or whose binding differs, is evidence of nothing. So is a terminal status that
   contradicts another already verified for the attempt or an acknowledgement already recorded:
   the account service acts on neither side of it, keeps what it holds and raises it to its
   operator.

```text
awaiting -> sealed | fenced            fenced:    never sealed, and never can be
sealed   -> acknowledged | withdrawn   withdrawn: the copy was destroyed without an acknowledgement
```

   `fenced`, `acknowledged` and `withdrawn` are terminal. `awaiting` and `sealed` are not final
   and decide nothing. `acknowledged` records a copy destroyed on the first acknowledgement: the
   key is live, and neither that destruction, a later disconnect nor the deletion of a record on
   retention changes the state.
4. **The fence.** The account service may ask this service to fence one exact attempt, signed
   by the transfer signer as `connection-delivery` and naming the whole binding, key id
   included, which this service takes as item 2 does where it holds none. In one conditional write the attempt moves from `awaiting` to `fenced`; in any
   other state nothing changes; either way the current status is the answer. A delivery and a
   fence contend for the same row, so exactly one wins, and a delivery already in flight when
   the fence wins is refused. A repeat answers the state again and does nothing more. A binding
   that differs is `409 delivery_mismatch` and an unknown attempt `404 attempt_not_found`, each
   changing nothing. The fence reaches only an existing attempt of the named connection and
   approval: it mints nothing, reads no secret, ends no other attempt, key or connection, and
   can only refuse a transfer.
5. **A delivery that cannot be sealed.** At or after either bound, or while the service is
   switched off (D18), a delivery for an `awaiting` attempt fences it in the transaction that
   refuses it `409 delivery_fenced`; so does one for a `fenced` or `withdrawn` attempt, changing
   nothing. One for a `sealed` or `acknowledged` attempt under a new request id is `409
   delivery_concluded`. A differing binding is `409 delivery_mismatch` and leaves the attempt as
   it was. No refused secret is kept, and no refusal of a delivery or a fence, `422
   malformed_request` included, is evidence of the attempt's state: the account service reads the
   status. That is a property of the two operations and not of a code, since `malformed_request`
   is also a refusal of the account service's own.
6. **When a key may be revoked.** The account service durably marks an attempt before its first
   send. With no mark nothing is in flight, and it revokes the key at once by exact id. With a
   mark, a lost receipt, a refusal, a restart or a passed bound leaves the outcome unknown, and
   it revokes only on this service's authenticated `fenced` or `withdrawn` for that binding, or
   because the connection was withdrawn. Silence, `awaiting`, `sealed`, an unverifiable answer
   and elapsed time revoke nothing and clear no hold. It learns `fenced` by asking for the
   fence, so a lost delivery is settled as soon as this service answers. Until a marked attempt
   has a verified `acknowledged`, `fenced` or `withdrawn` status, or its exact key's revocation is
   confirmed, the account service reconciles it by reading the signed status, at the latest when a
   report for it arrives, and repeats at a bounded interval with backoff for as long as the
   obligation stands. A verified `sealed` proves delivery for a report (D17) and does not end the
   reads: they go on to the `acknowledged` that clears the hold, or the `withdrawn` that revokes.
   A read sends, mints and renews nothing. It reads and
   does not fence while it may still send, since a fence refuses a delivery in flight. A spent
   retry budget or silence clears nothing. In an ending connection, a
   confirmed, authoritative revocation of the exact key ends the read and fence duties for that
   key alone. It discharges no other issuance, cleanup, standing or reporting obligation, and
   silence discharges none. A `sealed` attempt past
   the window is still this service's to settle: its lapse (D8) makes it `withdrawn`.
7. **The one resend.** The exact repeat of a delivery is answered its recorded receipt. Where it
   is answered `exact_retry_outcome_unknown`, the account service reads the status, and only on
   an authenticated `awaiting`, within both bounds and with the connection not withdrawn, sends
   the same payload from the same memory under a new request id and the same attempt to the same
   peer. It keeps the secret nowhere but the memory of the request it is sending. Without that
   memory it fences.
8. **The key state** is the account service's to answer: `minted` with the key's id,
   `revoking`, `revoked`, or `not_minted`, answered only for an attempt it has closed so that no
   later mint is possible, one closed on its prerequisite included; a read of an attempt it never
   recorded closes it in the same transaction. This read is also how this service learns the id it needs to close an attempt
   that no delivery or fence reached. An unknown outcome of the paid call is `503 attempt_pending`, never `not_minted`. This
   service therefore reads it only once it will not send that mint request again, or to confirm
   a revocation.
9. **Closing a failed attempt.** This service ends a connection that failed, lapsed, expired or
   was disconnected by the withdrawal (D1), and counts it closed only when the key state is
   `revoked` for the exact key id, or `not_minted`. Until then it stays `revoking`, or
   `issuance_uncertain` where the mint's outcome is unknown, holds its own replacement binding
   and issues nothing new. No timer, name, empty answer or list closes it. A replacement for a
   lost key needs a new start and a new approval: nothing is minted again.
10. **A lost reply between this service and the storefront** is recovered only by D8's
    same-outcome delivery, from the sealed set, to the original proven recipient within the
    window.

This service holds no credential that can mint for another account. A revocation at Arkhai
payments takes effect within its stated validation cache, and the service reports the
connection `revoking` until the account service confirms it.

Rejected:

- **This service holding the credential that mints keys for any account**: broad payment
  authority.
- **An introductions-only milestone**: against the stated scope.
- **A hand-off answered by the account service**, whose lost answer it cannot answer again or
  supersede, or a MODIFIED identity requirement admitting one.
- **A status read that fences**: the first read would rule out the one resend, and a read would
  change state.
- **Revoking when there is no authoritative state**: a delivery this service sealed would have
  its key revoked under a connection the seller approved.
- **A status of one bare word**: it does not show which delivery it speaks for.
- **Judging the paid gate first**: it would answer an ended or lapsed connection, or one with an
  unresolved attempt, as merely not offered.
- **Leaving an attempt open at a shut gate**: a repeat could mint once the gate reopened, after
  this service had ended the connection.
- **`attempt_pending` for an unknown prerequisite**: it would say the paid key may exist, and hold
  the attempt open on an issuance it does not name.
- **Clearing the hold on `sealed`**: a sealed copy can still be withdrawn, and the hold would open
  while the key's fate is undecided.
- **Leaving the hold open between the mint and the send mark**: another connection's grant could
  mint in the gap.
- **Holding the account for every revocation owed**: a known key awaiting its revocation is no
  uncertain issuance, and one slow confirmation would stop every paid connection of the account.
- **A code of its own for the prerequisite**: it would put the account service's internal issuance
  on the wire, for no different action by this service.

The costs are stated. While this service is silent, a possibly delivered key stays live and the
account service's hold on that account's paid issuance stands until this service answers or, the
seller having withdrawn, the exact key's revocation is confirmed. And an account connects one paid
storefront at a time: a second paid grant waits for the first storefront's acknowledgement.

Decided by the owner, relayed by the coordinator (workflow log seq 11–12), as the second part
of the account service's consent prerequisite; the delivery's direction is the owner's answer to
design review 16 F1. The fence, the bound status and the revocation rule are technical
dispositions under the owner's standing delegation, not new owner quotes and no new authority. So
are the order of a first grant's checks, the closing of an attempt at a shut paid gate and the
answers for its prerequisite, which add no operation, code or authority. The switched-off
refusal, which adds one code, the paid gate's definition, the never-used approval's lapse, the
reads while an issuance is in flight, the end of the read and fence duties, the proofs that clear
each hold and the reads that go on past `sealed` are technical dispositions under the same
delegation, adding no operation or authority.

The paid call's mark and the duty to close, the prerequisite whose secret is not held, and
unavailability apart from the paid gate, which adds one code, were settled at design review 55's
triage, by the owner's answer under existing delegated technical authority. They add no operation
or authority.

### D3 — Payout readiness is Arkhai payments' signed read-only answer, and paid access stays closed until it is verified

The `payout-status` route answers a current, paid connection from a readiness answer Arkhai
payments signs for the connection's payee: read only, account only, stating its state, the
instant it was read (`readAt`) and its validity (`validUntil`), 60 seconds from before its
evidence read. Three parties each do one part:

- **The account service holds the key.** The payee-only readiness key is the `retained`
  permission of the consent (D1). It reads Payments' answer with it and relays that answer
  verbatim in its own signed answer to `payout_readiness`. It never delivers the key, and this
  service holds no readiness credential and calls Payments directly for nothing.
- **This service verifies Payments' own signature** inside the relay, under the Payments signer
  it pins, that the answer is for the connection's payee and its environment, and that it is
  current on trusted clock evidence, below. The account service's signature alone is never
  readiness.
- **The answer to the storefront** carries the state and `read_at`, with a `valid_until` never
  later than Payments' own: no relay extends upstream validity.

**An answer is current only where the clocks prove it.** `readAt` and `validUntil` are instants
on Payments' clock, and this service reads its own. A plain comparison would trust the two to
agree, so each use rests on two pieces of evidence, neither of them on the wire:

- **The local interval.** The present instant is the reading, `r`, of the process's one time
  source, and of nothing else. A clock-evidence port supplies error widths for that same reading:
  metadata about the installed source, never an instant of its own. `earliest` is `r` less the
  width before it; `latest` is `r` plus the width after it, which includes the part of a second
  the source's whole-second reading drops. Both widths include drift over the evidence sample's
  age, time suspended included.
- **The producer's bound, `P`.** The proven greatest error of the signed `readAt` against UTC at
  the moment Payments captured it, in either direction, as a reviewed qualification states it
  from evidence independent of the signer's own word, with the period it holds for. `readAt` and
  `validUntil` are one fixed signed pair, so `P` bounds both ends for the whole signed lifetime,
  and nothing the signer's running clock does later alters them; the service never asks the
  signer for its clock. The evidence's period must cover that lifetime. Payments owns the bound
  and its evidence. Payments states both endpoints rounded down, so `P` bounds the signed,
  rounded value and includes what rounding drops. The bound is the one the pinned reviewed
  publication states, and the service takes `P` only from a matching activation record, below. It
  has no default, and its absence is not zero.

**An activation record says an environment may rely on the bound.** Payments' operator owns one
record for each environment and hands it to every holder, each a party relying on the bound, after
the deployment is qualified. It names the environment, the signing service's identity, the
evidence's revision, the contract's version and digests, and `P`, and it survives only changes
that do not affect the evidence. Here the holder is this service's operator, who configures the
record; the account service relays answers and holds none. The service counts a record as present
only where its environment, signing identity, contract version and digests are the ones the
deployment pins, and its `P` equals the bound of the pinned reviewed publication. A record
overrides and widens nothing: any mismatch is no record. A change to the evidence, the record or
the bound is another qualification.

- **Before a planned change** that affects the evidence, or a rollback, Payments' operator
  withdraws the record and waits for every holder's confirmation that its paid readiness is
  closed. Without every confirmation the change is not made.
- **On finding a precondition false,** Payments' operator withdraws the record at once, and each
  holder closes and contains without waiting for earlier answers to expire.
- **A holder confirms** only after removing the record and verifying every instance: none still
  holds it, and no request begun under it is still in flight. Closing the account service's paid
  gate (D2) or switching this service off (D18) does not do this, since each leaves payout status
  answering. A withdrawn record is never restored, which is the holder's duty: the service keeps
  no memory of withdrawn records.
- **A replacement** takes fresh evidence and an independent review of the new activation and its
  qualification before it is configured. That review is apart from the local clock evidence's
  review (D16), which a withdrawal also reopens.

The answer is used only where all of these hold, on the exact signed values, with nothing rounded
and no leeway:

```text
earliest - P >= readAt        equality is admitted
latest   + P <  validUntil    equality is refused
```

**The widths belong to the reading.** The adapter reads the evidence, reads `r`, and reads the
evidence again, and uses the widths only where both evidence reads name one sample generation
and state qualified coverage that holds. The generation covers the installed wall source and the
clock it reads. A generation that does not match, a step, a replaced source, an injected source,
a real and an injected part mixed, or a suspension since the sample gives no interval. The
sample's age is measured as a duration that counts suspended time, and a width is used only
inside the coverage its qualification states. No instant is carried over or extrapolated. Where
an evidence interface returns instants of its own, none is taken as the present instant, and it
qualifies only if its widths are shown to apply to the source's reading in the same generation.
An injected instant has no qualified evidence, so the production adapter gives no interval for
it: the process starts and runs as any injected process does, and only paid readiness stays
closed.

The upper comparison keeps the answer's age, from the moment `readAt` was captured, under its
signed lifetime. The lower one is this design's requirement: an answer is not acted on until its
`readAt` is provably past. `r` lies in the interval by construction and `P` is never negative, so
the process's own reading is inside the signed validity too. The storefront's own checks of the
answer stay its own.

**A contradiction is refused at once.** While `P` holds, no `readAt` is later than `latest + P`.
An answer stating one contradicts the qualification: it is refused immediately, with no wait, and
orders nothing.

**What closes it.** Evidence that is missing, stale, unsynchronized, out of its coverage or of
another generation; a clock step, or a reading of the source earlier than one it already gave;
no `P`, or one whose period does not cover the lifetime; and either comparison failing: each is
answered `503 storefront_connection_unavailable`. One offset measurement, of either clock and
however good, is a probe: it shows the offset at one moment and bounds nothing after it, so it
is neither the source of the widths nor evidence for `P`. Uncertainty ends no connection and
revokes nothing, and an introductions connection reads none of this.

**A fast reply may arrive before it can be proven.** A fresh, authentic answer can fail the lower
comparison alone, its `readAt` at or before `latest + P`: an overlap, not a contradiction. The
service may then wait on that same answer, inside the same request:

- It waits only where every other check passed, and only for `readAt + P - earliest`, on the
  monotonic clock.
- One deadline bounds the whole request. It is fixed when the request arrives and leaves a stated
  reserve for the checks, the signing and the return. The service does not begin a wait that would
  pass the deadline, or one after which the upper comparison could no longer hold.
- After a wait it takes a fresh interval and judges everything again: both comparisons, the
  contradiction, `P`'s period, the later negative below, and that the connection is still
  current. A comparison still short by the interval's
  growth may wait again inside the same deadline, and at the deadline the answer is the refusal.
- The answer lives in that request's memory alone, never cached, recorded, shared with another
  request or used again. A wait holds no lock and no database transaction. It fetches nothing, and
  neither `readAt` nor `validUntil` moves, so it makes no new lifetime.

**A later negative is not undone.** Two requests may hold answers at once, and a `ready` read
earlier can be the one that finishes waiting. A negative answer is one whose Payments signature
verifies for exactly that payee and environment, over `readAt` and `validUntil`, and which states
anything but `ready`. For each payee and environment the service durably keeps one record from
negative answers:

- **the upper bound:** an instant no capture of a recorded negative is later than, as far as the
  record is certified;
- **the unjudged mark:** set by a negative that no reviewed bound covered when it was recorded;
- **the greatest `readAt`** of any negative;
- **the certifying qualification:** the one under which the upper bound was last certified.

A negative is recorded before its request is answered, whether or not it is proven current, and
with or without clock evidence. One judged to contradict the bound records nothing; one that
cannot be judged is recorded. It is covered only where, on widths taken after it was received,
the qualification's period holds from its `readAt` through `latest`: it then raises the upper
bound to at least `readAt + P`, and a record it creates takes that qualification as certifying;
no recording changes an existing record's certification. Any other sets the unjudged mark. Every recording advances the record's revision, one that
changes no value included. The upper bound and the greatest `readAt` never fall.

A `ready` answer is used only where no record stands for its payee and environment, or the
record has no unjudged mark, its certifying qualification is the configured one, and the
answer's `readAt` less `P` is strictly after the upper bound; otherwise it is answered
`503 storefront_connection_unavailable`, with no wait, since no wait moves `readAt`. The record
is read in the final judgement, after any wait. No answer is kept or served from it.

**Certification is causal, and needs no history.** A recorded negative was captured before it was
received, so before any instant observed after the record that holds it was read, however slow
the signer's clock was. Where the final judgement of a `ready` answer finds the unjudged mark, or
a certifying qualification other than the configured one, the service reads the record, then
takes a fresh reading and widths, and writes, only if the revision is unchanged: the upper bound
raised to the greatest of itself, that `latest` and the greatest `readAt + P`; the mark cleared;
and the configured qualification as certifying. A negative recorded meanwhile changes the
revision, so the write fails and the service reads and samples again within the request's
deadline; a sample taken before the read is never used. Without widths and a composed
qualification nothing is written. The answer that prompted it is not used: passing would need a
`readAt` after `latest + P`, which contradicts the bound. A later call, with an answer captured
late enough, can pass.

**A corrected or withdrawn qualification lowers nothing.** A corrected bound, or a replacement
after a withdrawal, is another qualification, so every record of negative answers is certified
afresh before a `ready` is used under it, those whose negatives were covered before included. A
withdrawal also reopens the review gate (D16): paid readiness is composed again only under a
reviewed replacement that has passed that gate.

**When this can work.** Let `w` be `latest - earliest` at its widest in the request, `V` the signed
lifetime `validUntil - readAt`, and `B` the time from Payments' read to the last instant at which
this service can still verify, sign and return inside its deadline. The two comparisons can hold
together only if

```text
w + 2P < V        some instant proves the answer current
w + 2P <= B       the worst case reaches that instant inside the request
```

In the second, `readAt` may be stated up to `P` ahead, the comparison asks `P` more, and `earliest` may
trail true time by `w`; the time the answer took to arrive counts toward it. The storefront's
client currently allows about 10 seconds for the whole request and Payments' validity is 60, so
the request is the tighter limit. The service's deadline must be shorter than that client's by the
transit both ways. No value of `P`, `w` or the reserve is assumed here. The qualification gate
(D16) computes both inequalities from the reviewed `P`, the qualified local source and
the measured times. Where the first fails, paid readiness is not composed. Where only the second
fails, some honest answers would be refused, so it is not composed either: the way out is a tighter
qualification or a reviewed change of the client's budget, never a weaker comparison.

**The port is this service's own and gives no time.** It returns the widths for one reading of
the installed source, or a typed reason there are none, and the time component is unchanged.
"One time source per process" (`implementation.md`) holds with no exception: every instant the
service reads, stores, signs, sends or compares comes from that source. A test double, named as
one and refused outside tests, supplies stated widths and faults for the installed source, so
setting or holding that source moves the interval. A production adapter is composed only once it
is qualified (D16).

**The answer must stand alone.** The adapter needs a Payments answer that is self-contained: a
signed artifact verifiable without the request that fetched it, naming the payee, the
environment, the state, `readAt` and `validUntil`. An answer bound to the account service's own
request could not be verified here. The Payments gate (D6) is not met without it.

**The publication the adapter waits for** is reviewed, and states what `readAt` and `validUntil`
are, what `P` bounds and on what evidence, the two comparisons, the immediate refusal of
`readAt > latest + P`, a wait only on the original answer, that a `ready` answer's `readAt` is
fixed before its evidence read and any other answer's after its last evidence read, without which
two `readAt`s order no evidence, that every verdict, `ready` or not, is signed with both
endpoints, each rounded down, that an error without them is no verdict, the bound `P`, that each
environment's use needs the activation record above, with its ownership, contents, withdrawal
before a change and the holders' confirmations, and how an incompatible change is made
unverifiable here: a new version identifier that this verifier refuses, as it refuses any form it
does not know. Until then none of this is a promise by Payments; it is what this design requires.

Only Payments' own signed state is relayed as a state, under the names Payments' reviewed
publication gives (this design names none but `ready`, the one state a paid connection acts
on). An answer it cannot verify, a stale one, an unreachable Payments or account service, or an
absent readiness publication, like one the clocks do not prove current, is answered with a signed
refusal, `503 storefront_connection_unavailable`, never as a state, so the storefront's payout
hold stays
closed and the CLI classes the answer as `reachability`, holding a listing on its last-published
terms as its design settled, while a signed state other than `ready` remains Payments' verdict.
No answer is recorded or cached, so a retry reads afresh.

**Readiness is independent of the grant.** A paid start is accepted only where the consent, the
paid grant and readiness are all composed, readiness including a qualified clock-evidence adapter
and a `P` whose period has not ended, and is otherwise refused `payments_not_issuable`, as
is one the account service refuses `paid_connections_not_offered`. From the delivery on,
`installed` and `verified` alike, payout status depends on readiness alone, so withdrawing the
grant's configuration closes no existing connection's readiness. An introductions connection
depends on none of the three but the consent, and nothing of Payments.

The adapter waits for the account service's and Payments' reviewed publications, not their
proposals.

Rejected: a key holding onboarding power kept for the read, which is broader than readiness;
relaying an unsigned read, which gives the storefront no answer it can bound in time; comparing
Payments' instants with this service's clock alone, which trusts an agreement nothing shows; a
clock tolerance on `validUntil`, which uses an answer past its end; dropping the lower comparison,
which would keep the same age bound under an accurate `P` and need no wait, but would act on an
answer whose `readAt` is not yet provably past; an interval read from a second source under a
declared exception to the one-source rule, which carries a second notion of the present;
waiting on a `readAt` past `latest + P`, which the qualification says cannot be; keeping an answer for the next request, a cache
that spends a lifetime its reader cannot see; clearing an unjudged negative on a qualification's
past coverage, which would have to start at an instant no publication states, or, run only from
the least to the greatest unjudged `readAt`, misses a capture by a slow clock after that range;
discarding or resetting a recorded negative, or filtering it on the unqualified local reading,
either of which can lose a real one; asking again until an answer passes, since each new
one starts as short; new wire members for either party's uncertainty, since a signer's word about
its own clock is not independent evidence; and answering an outage
as a signed `error`, which presents silence as Payments' verdict and
closes and reopens every paid listing around each outage (design review 07 F5, alternative 1
chosen over having the CLI reclassify `error`).

Decided by the owner, relayed by the coordinator (workflow log seq 13–14), as Arkhai payments'
prerequisite. The account service's custody of the readiness key and
its verbatim relay are technical dispositions under the owner's standing delegation, not new
owner quotes. So are the clock evidence and the bounded wait, which add no wire member, no
authority of Payments or the account service, and no lifetime.

The meaning of `P`, the contradiction refusal, the later-negative order and the publication's
terms were settled at design review 55's triage, by the owner's answer under existing delegated
technical authority. Design review 59's triage, by the owner's answer under the same delegation,
replaced that triage's declared time exception with widths about the one source's reading, set
three kept values and what clears or never lowers them, and added the anchoring of each `readAt`
to the publication's terms. Design review 63's triage, by the owner's answer under the same
delegation, replaced coverage of past read instants with causal certification, and required
signed endpoints of every verdict.

The activation record, its check against the pinned publication, the closure a holder confirms and
the separate review of a replacement were settled at design review 67's triage, by the owner's
answer under existing delegated technical authority. They add no authority and no wire member.

### D4 — Registry keys are minted through a narrowly scoped, signed issuer principal

The service holds no registry administrator secret. It mints a dedicated write key per
connection per requested registry through the issuance operations of the registry's reviewed
publication (D6), admitted as an issuer principal that `admit-registry-key-issuers` gives each
registry: signed requests, admitted only to issuance, its withdrawal and the exact-key revoke,
for write-scoped keys, and for keys that principal issued. The service keeps the caller rules of
issuance recovery: each issuance id is bound to one verified registry authority, its origin and
its credential, stated as that publication states it; a lost reply is resolved only under the
same issuance id, and by withdrawal once the approval lapses (D8 bounds every send); a receipt is never
delivered, and its key is revoked by exact id before another attempt; no call falls back to the
manual route.

**Which registry is which** is configuration: each issuable registry is pinned by name, origin,
authority and principal. A consented registry name resolves only through its pin, and every
answer is verified under the pinned principal; a rotation is an operator's update.

**A limit is not an outcome.** Where the registry refuses a first issuance because the issuer's
live keys are at its bound, nothing was minted: polls answer `503 issuance_unavailable`, the
same issuance id may be retried within the window, and a set still incomplete at the window's
end ends as D8 states.

The issuer change currently designs routes of its own under `/key-issuer/`, an authority bound
by the signed `Market-Audience` with no `Expected-Registry-Authority` header, and `409
issuer_key_limit`. Round 3 aligns to whatever form its reviewed publication gives.

A key is "dedicated", revocable alone and attributed in the registry's logs, never "bound":
any signer holding it can use it until `bind-registry-write-keys-to-principals` lands. A
start naming a registry the service has no pin for is refused `registry_not_issuable`.

Rejected: reading each registry's descriptor under a configured anchor, which follows rotation
but adds a second trust chain; the service holding each registry's administrator secret, every
power on that registry; and registry operators minting by hand, which is not self-service.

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
| The consent, its state read, the restricted paid grant, its key state and revocation, the delivery client and its use of the fence, the acknowledgement reports and the readiness relay (D1–D3, D17) | The account service | The consent, paid-grant and readiness adapters |
| The signed, self-contained read-only payout readiness and its verification vectors (D3) | Arkhai payments | The readiness adapter |
| `P`: a reviewed qualification of the greatest error of the signed `readAt` at capture, from evidence independent of the signer, with its period (D3) | Arkhai payments, outside this change | Paid readiness composition, paid starts and closeout |
| Qualified error widths for the installed time source's reading, proven for this service's process and deployments (D3, D16) | The connection service, in this change | Paid readiness composition, paid starts and closeout |
| The registry issuance recovery's reviewed publication | `recover-registry-key-issuance` | The registry issuer adapter |
| The scoped registry issuer principal (D4) | `admit-registry-key-issuers` | The registry issuer adapter |

The consent and paid-grant wire is not one of these gates: SCM owns and publishes it in round 1,
which is that wire alone (D1, D16); the gate is the account service's own reviewed publication
of an implementation that replays it. Payments' readiness publication, with `readAt`
and `validUntil`, and the registry issuer's publication are consumed only once reviewed; a gate
is never resolved by a timer or by an absence from an issuer list.

The CLI's round 2 waits on this change's reviewed publication, never on an unreviewed one. When
it returns to its own design it takes: this service as its producer; the sequence rule and where
a storefront persists the highest sequence it accepted; the offline signer in place of the
registry directory key; the `payments` entry; a state read both after `exact_retry_expired` and
whenever a recorded answer arrives past its `validUntil` (D7; design review 12 N4); a repeated
start answered with the same connection and a fresh device code, no longer refused, the user
code, URI and deadlines unchanged, its `expiresIn` the seconds then remaining (D7; N3, 16 F6);
showing the seller both fingerprints of D19, computed from its own keys and never taken from an
answer; a `verified` acknowledgement answered before the connection it replaces is retired,
which waits for the account service (D17); a switched-off service's `503` on starting and
polling (D18); a start answer whose `verificationUri` differs from the signed document's
refused, the document naming the exact `/connect` page (D5; 16 F5); the first acknowledgement
possibly following the approval's expiry, before the window's end, and `installed` advancing to
`verified` later, still preceded by its own verification of the running storefront's signed
status and every credential's checks (D7, D8; 16 F4, 20 F1); the mapping of Payments' published
payout states to its own vocabulary, `pending`, `incomplete` and `error` today (D3; N7);
`expired_token` for a set that could not complete; `reachability` for a `503
storefront_connection_unavailable` payout answer; and its own checks of a payout answer's
instants, with its time budget for that request, which this service's deadline must fit inside
(D3). It is a named, reviewed return to design that
resolves these before any coupling, and this service's publication is not vendored by the CLI
until it has. The account service's implementation is coupled to this wire: it implements
nothing the wire decides before the wire's reviewed publication, how the pending user code is
kept (D1) and when a connection may be ended (D17) included. The prerequisites are
coordinated outside this change; this change records no dependency on a change its branch's
index does not list, and claims none landed.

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
| `GET /v1/storefront-connection-deliveries/{a}` | `storefront-connection.delivery-status` | no | `RERUN`: a read of the attempt's custody status, answered afresh |
| `POST /v1/storefront-connection-deliveries/{a}/fence` | `storefront-connection.fence-delivery` | no | `RERUN`: a one-way move on an attempt id never reused, recognised by the state it left; a re-run after any later move answers that state and changes nothing (D2) |

The last three routes are not storefront routes and are not in the CLI's consumed contract: they
are admitted only signed by the account service's transfer signer, the delivery principal this
service pins, as role `connection-delivery` with this service's principal in the audience (D1,
D2).

`RECORDED` outcomes and replay reservations are bounded as the identity specification bounds
them, 24 hours by default and operator-configurable, and hold no secret. A late exact retry past
retention is answered `410 exact_retry_expired`. The connection's rows and the issuers' attempt
identities are the service's durable domain records and are not replay state (D11).
Current-state recovery is a non-secret answer from those records: an acknowledgement or
disconnect sent under a new request id whose body names what the connection already is, is
answered signed with the recorded state and a fresh `validUntil`, never with a secret and never
a second change; one naming something else is `409 connection_moved`. The CLI therefore reads
the connection's state by sending the same body anew after `exact_retry_expired`, and also when
a recorded answer arrives past its `validUntil`, since a recorded outcome keeps the `validUntil`
it first carried and is refused by a client past it (design review 12 N4). This recovery is a
requirement on the CLI's named return to design (D6): it confirms the form in its reviewed
design before coupling, or the form changes here first.

Every storefront request is admitted only signed by the storefront principal its connection
names, under the version 3 profile, as `Market-Role: seller` (the requester's role), with the
service's principal in its audience. Every answer, refusals of an identified request included, is
signed by the service's principal under the version 3 response profile, bound to its
request, carries `validUntil`, and is sent `no-store`; the service is assigned no seller role
and no role on its answers, and its own requests to the account service sign as
`connection-service` (D1).

- **Start.** `{case, clientKey, principal, registries (1–8), replaces?, storefront{name,
  baseUrl}}`, signed by the principal it names. Answered `201 {connection, deviceCode, userCode,
  verificationUri, expiresIn, interval, validUntil}`, the user code, verification URI and
  `interval` being the account service's consent's (D1), relayed and never fixed here, and
  `expiresIn` the whole seconds left to the consent's `expires_at`; the device code is this
  service's own, random, kept only as a hash and checked here on each poll; the verification URI
  is the one page the signed seller-services document names, `/connect`; the service relays no
  consent answer naming another, answering `503 storefront_connection_unavailable`, and the CLI
  refuses an answer that differs (16 F5, 20 F3). The user code is relayed and never stored or
  logged here. **A repeated start** by the same principal under the same request id and body,
  while that connection is still pending, is the only supersession: the re-run repeats the
  consent request exactly, which answers the first start's user code and verification URI, and
  then answers the same connection with a fresh device code, invalidating the earlier one in one
  write. Where the account service does not answer, the repeat is `503
  storefront_connection_unavailable` and the earlier device code stands. A device code is never
  recorded as a replay outcome, and a repeat never restores a permission a denial, an expiry or
  a lapse took away. It restarts no deadline (the consent's `expires_at` and the approval's
  validity stay the first start's), and it touches no approval, no grant issued and no
  `verified` connection. Once the start is no longer pending, the repeat is answered as applied
  from the connection's record, without a device code; `start_repeated` is no refusal (design
  review 12 N3).
- **Poll.** `{connection, deviceCode}` with both proofs; RFC 8628's `authorization_pending`,
  `slow_down`, `access_denied` and `expired_token` while no set is delivered, `expired_token`
  also answering a connection that ended `expired` because its set could not complete; the first
  approved poll delivers the whole set (D8) as `200 {connection, credentials, payee,
  validUntil}`, `validUntil` being the window's start plus 600 seconds (D8).
- **Acknowledge.** Names exactly the delivered credentials, each `installed` or `verified`; all
  `verified` moves the connection to `verified`, otherwise `installed`, and the first move
  destroys the sealed values. The first acknowledgement alone is bounded by the window; a later
  acknowledgement moving `installed` to `verified`, which needs no secret, has no deadline here,
  and a `verified` one may arrive first. The service verifies the acknowledgement's two bound
  proofs, the storefront principal's signature and the connection's client key's, and records
  the storefront's attestation as its claim; it never claims to have observed the storefront
  running, and the claim gates nothing but the move. The CLI's contract is not relaxed by this:
  it still verifies the running storefront's signed status naming this connection and every
  credential's checks before it sends `verified` (D6; design review 20 F1). An acknowledgement
  naming what the connection already is is current-state recovery and moves nothing; one naming
  a later state than it holds is a move. A `verified` replacement retires the connection it
  replaces once the account service has recorded it (D10, D17).
- **Checks.** `arkhai.storefront-connection-checks.v1`, kept as the storefront's claim, gating
  nothing.
- **Payout status.** D3. A request may be held for D3's bounded wait and is answered, or refused,
  inside its one deadline.
- **Disconnect.** Answers `revoking` or `disconnected` with the instant it was recorded.

A request id once used is bound to its operation, resource and body digest: an exact repeat
within retention is recognised before the freshness check and answered as its route's retry
resolution says, a recorded outcome keeping the `validUntil` it first carried; another body
under it is `409 request_identity_reused`. The refusal vocabulary is the CLI's consumed one,
with the identity specification's `request_in_progress`, `exact_retry_expired` and
`exact_retry_outcome_unknown`: `malformed_request`, `starts_limited`, `connection_not_found`
(also for a wrong principal, a foreign connection or a wrong device code, consuming nothing),
`request_stale`, `request_identity_reused`, `delivery_fenced`, `delivery_concluded`,
`delivery_mismatch`, `attempt_not_found` (the four of the delivery routes),
`registry_not_issuable`, `registry_unavailable`, `payments_not_issuable`, `issuance_unresolved`,
`issuance_unavailable`, `redemption_closed`, `connection_not_issued`,
`redemption_window_lapsed`, `acknowledgement_mismatch`, `connection_not_current`,
`payout_status_not_applicable`, `connection_moved` and `storefront_connection_unavailable`.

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
- **Each attempt is recorded before its call.** Under an issuer-owned identity — the registry's
  issuance id, the account service's grant attempt — written before the issuer is called. A lost
  or failed reply is an unknown outcome, resolved only by an authoritative receipt and exact
  revocation (design review 16 F2). A registry's repeat of its issuance answers a receipt that
  carries no secret, so a lost `201` loses its key: the receipt states the key's id, the service
  revokes it by exact id, confirmed, and a new issuance under a new issuance id follows only
  while the approval holds and the window runs, and otherwise after a fresh start and approval.
  A registry attempt whose approval lapses is resolved by withdrawal. The paid grant is never
  repeated for its secret: its delivery is D2's, and a receipt never carries a secret, so its
  key is revoked by exact id, confirmed, before another attempt for that credential. No outcome
  is ever inferred from a timer, a list of keys, a name or an empty answer.
- **No duplicate grant.** At most one live key exists per consented credential: a new attempt
  starts only after the earlier one resolved to nothing minted, terminal non-issuance, or a key
  whose revocation its issuer confirmed, and only while the authority is valid. An unresolved
  attempt holds only its own connection, `issuance_uncertain`, answered `503
  issuance_unresolved`, and mints nothing new. Absence from an issuer's key list and the
  passing of a timer never resolve an uncertain operation.
- **Nothing widens the grant or the window.** Issuance happens only while the approval's
  validity holds (D1); recovering or completing an issuance issues nothing the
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
- **Each instant has one authority.** The account service's clock decides the consent's expiry,
  the approval's validity, every paid mint and every send. This service's clock decides the
  window, every sealing, the redemption and the first acknowledgement. Each bound is exclusive,
  so an instant equal to it is late, and is a whole UTC second. Neither side applies leeway in
  its own favour: where this service relies on the approval's expiry, it stops earlier by its
  configured clock tolerance; the account service's own bound on the window is the earlier of
  the stated start and the request's arrival, plus 600 seconds, which a skewed start can only
  shorten for its sends, and it never moves this service's window.
- **Delivery in the window.** A paid grant's delivery (D2) is sealed only while the attempt is
  `awaiting` and the approval and the window hold. The window's lapse, an expiry, a disconnect or
  a withdrawal moves an `awaiting` attempt to `fenced` and a `sealed` one to `withdrawn`, in the
  transaction that ends the connection and destroys its copies.
- **Lapse.** With no acknowledgement within the window, the service destroys every copy of the
  sealed values, revokes every delivered key by exact id, and ends the connection
  `install_unconfirmed` once each issuer confirms, releasing any replacement binding only then;
  the boundary lapses at 600 seconds. The lapse and the first acknowledgement contend for the
  connection's one row, so one wins and the account service is told that one (D17).
- **Restarts.** Every state is durable before the reply that depends on it, so a restart
  between an issuer's answer and the storefront's poll resumes from the recorded attempts.
- **Every create-capable send is gated.** A registry issuance, new or repeated, and a mint
  request are sent only while the approval and the window hold, the service is on, and a fresh
  verified state read shows the standing record `active`. Otherwise an unknown outcome is
  resolved by withdrawal and revocation alone. A withdrawal can still land while a call is in
  flight, and the key it yields is revoked.
- **A grant that cannot succeed ends the connection at once.** `grant_refused`,
  `consent_lapsed`, `grant_window_lapsed` and `paid_connections_not_offered` at a grant end it
  with no further attempt: every other key is revoked and the withdrawal's cause is `failed`.
  Polls answer `503 issuance_unresolved` until the revocations are confirmed, then
  `expired_token`. An attempt the account service's fence moved to `fenced` while the connection is
  still live here ends it in the same way, since that attempt can never deliver: the fence changes
  the attempt alone, and this service's next poll or recovery step ends the connection, cause
  `failed`. A seller's withdrawal before delivery ends it with polls answering
  `access_denied` once confirmed.
- **A grant answered `issuance_unresolved` ends nothing and starts nothing.** Polls answer `503
  issuance_unresolved`. This service may repeat the grant under the same attempt while every
  create-capable gate holds, and never opens another attempt because of it. Once it will not
  send again, it reads the key state, and the set ends as one incomplete at the window's end. The
  same holds for `storefront_connections_off`, for `paid_connections_unavailable`, for
  `consent_not_approved`, for `consent_mismatch`, which a recorded attempt named under another
  binding answers while its key may stand, and for
  `grant_in_progress`, `grant_exists` and `grant_closed`, which one attempt per
  connection does not meet in order. Where the cause is a prerequisite the repeat cannot
  succeed, and the seller waits for the window's end: this service cannot tell the cases apart,
  and ending early on an answer that proves nothing would treat it as a refusal.

A routine technical decision under the owner's delegation, a consequence of
`adversarial-design.md`'s "A retry is the same request" and "An unknown outcome is neither
success nor failure", and of the registry issuance recovery's caller rules.

### D9 — Same-outcome delivery is sealed for ten minutes, for the original client only

The set, from its first mint to its delivery, is sealed under `keyset-aead` for the window
alone, with the record bound into the envelope, so only the exact repeat of D8 opens it. It is
destroyed at the first acknowledgement that moves the connection, at a disconnect, or at the
window's lapse, in the same transaction as the move, every copy with it. A destruction on the
first acknowledgement leaves the keys live and records the attempt `acknowledged`; a destruction
on any other cause records it `withdrawn` and revokes the keys by exact id (D2). A secret
delivered in a request (D2) is sealed as a minted one is, and a refused one is not kept. This is
delivery, not custody: lasting custody and recovery of a credential stays with the account
service and with each credential's issuer, and outside the window no copy of a secret exists
here.

Decided by the owner, relayed by the coordinator (workflow log seq 21–22), and held to the
window by design review 07 F3: no custody is extended.

### D10 — Replacement, disconnect and isolation

- **Replacement.** A start's `replaces` is a request; the consent names it, and approval binds
  it only to a current, `installed` or `verified` connection of the consenting account that no
  other replacement holds, by one compare-and-set recording a hold on both rows; the
  replacement needs its own fresh, explicit approval. The prior connection stays active until
  the replacement is `verified`, which is its running verification, apart from `installed`. The
  binding is released only on authoritative terminal evidence that the replacement will not be
  `verified`: it is denied, expired, ended `install_unconfirmed`, disconnected, withdrawn or
  itself replaced, each counted only once its own revocations are confirmed; while the
  replacement is `revoking` or `issuance_uncertain`, is `installed` and has none of these
  ends, or has a `verified` report not yet answered, the hold stands. A seller frees it by disconnecting the replacement, once its revocations are confirmed and no `verified` report is outstanding. None of this
  revokes the predecessor: it keeps its keys (design review 20 F2). Only the account service's
  record of the replacement's `verified` acknowledgement, shown as D17 states, retires the
  replaced connection: `revoking`, each key revoked by exact id, then `replaced` once every
  issuer confirms and the account service states its standing record `ended`. An interrupted
  retirement resumes from `revoking`.
- **Disconnect.** A storefront-signed disconnect moves an `issued`, `installed` or `verified`
  connection to `revoking`, then `disconnected` once every issuer confirms; an exact repeat
  answers the recorded outcome and revokes nothing; a new one resumes any revocation left. The
  service learns of a withdrawal by asking the account service for the consent's state (D1) on
  each storefront poll and on its recovery duty's interval, accepting that interval as the
  detection lag (design review 07 F9, alternative 1); a connection whose standing record is
  `revoking` or `ended`, `verified` ones included, is ended the same way, each key revoked by
  exact id and counted only on confirmation. A connection that has already begun to end here
  keeps the end it recorded, whatever cause the standing record states. One still live here ends
  by the cause: `replaced` as `replaced`; `failed` or `lapsed`
  before its set was delivered as `expired`, polls answering `expired_token`; and otherwise
  `disconnected`. The stated cause is kept beside the end. An approval's expiry after the set
  was delivered
  ends nothing. An account service that does not answer has said nothing: silence grants nothing
  and never revokes by itself, so the last verified state stands, while delivery and issuance
  wait for a fresh verified one (design review 12 N8).
- **Delayed revocation.** A revocation counts only on its issuer's confirmation; until then
  the connection stays `revoking` and a recovery duty repeats it.
- **Isolation.** Every read and write is keyed by the connection's principal, and every
  approval by the consent's account; another's connection is answered as an unknown one.

A routine technical decision under the owner's delegation, following the CLI's consumed
contract.

### D11 — Bounds, and records kept without a retention assumption

User-code entry, its attempt limits and the bound on consent requests are the account service's
(D1); the service bounds what it controls: pending connections per principal and, beside it, a
global, operator-configured cap on pending connections and rate of starts, refused `429
starts_limited`, since a principal is chosen freely by the caller and bounds no start traffic
toward the account service (design review 07 F8, alternative 1); a start's registries (at most
8), its body (16 KiB), and the poll interval through `slow_down`. Two kinds of record are kept
apart. The domain records, the connection rows and the issuers' attempt identities, are kept for
the life of the service's records, as the registry keeps its issuance ids, so an attempt's
identity is never reused and a repeat is judged against what it repeats; they hold no secret
beyond the window. The replay reservations and recorded outcomes are protocol state,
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
schema — `storefront-connection.v1`, covering the six storefront routes and the three delivery
routes, their bodies, answers and refusals, the client proof and the seller-services document —
with examples and refusal vectors: signed requests and answers, client-proof vectors, every
refusal code, the retry kinds, a lost redeem reply recovered within the window and refused after
it, a same-sequence and a lower-sequence document refused, the fingerprint vectors, and the paid
grant's delivery: a delivery, its exact repeat answering the same receipt, a late delivery
fenced, a binding mismatch (connection, approval, key id, permission digest, payee, storefront
principal, client-key digest, window) refused, an unknown attempt, a delivery from another
signer or under another role, a lost mint request, a delivery and a fence that arrive before the mint answer, each
giving the key id once, a later message naming another id refused, a crashed first delivery attempt repeated only after the custody read
confirms `awaiting`, a fence winning over a late delivery and losing to a sealed one, a repeated
fence, a fence naming another binding, both states' reads, a report repeated after an end, each step of a report's order, each case of D2's grant order with its repeat and a grant whose prerequisite failed or is unknown, the switched-off refusal, the lapse of a never-used paid approval, the reads while an issuance is in flight, a consent request past its commit bound, a lost receipt reconciled by a status read, and a start answer whose verification
URI differs from the document's, refused. The consent, grant, delivery, fence and status forms
have one definition, the identity kit's (D1, D16): the service's schema refers to it and its
tests replay the kit's delivery vectors rather than state them again. Every value is synthetic.
The service's tests replay every vector against the served service and fail when its served
forms differ from the committed ones, independent of the CLI. The package declares the version
it serves; a later breaking version adds its own files and paths beside v1. A publication is
called reviewed only once its review is recorded; the CLI vendors it then.

Its own adapters consume each prerequisite through that producer's reviewed publication,
vendored under `contract_data/` with its recorded revision and digest; no test frames or signs
another producer's message of its own making (`contract-fixtures.md`).

A convention, following the registry issuance recovery's recorded artifacts and the
Payments and Mediation kits' vendored contracts.

### D14 — Placement, persistence and compatibility

The service is a new runtime service of its own, in the layer `package-layers.md` gives a
service, with its own database (`service-databases.md`), a forward-only migration chain run at
startup, a chart and a Compose entry; its answer-signing credential is read from a file mounted
from a Secret, as the repository's exception for service signing credentials states once this
change names the service in it and in `marketplace-identity`'s requirement for that file (a
MODIFIED requirement in this change's delta, and the `AGENTS.md` exception row a promotion
destination); the `keyset-aead` keyset is read from a file its configuration names, in the same
way. Every state transition is a compare-and-set from the state it read. Planning names the
package. Every form is new against `marketplace-v0.5.0`, so no migration or compatibility path
is owed.

A convention and a consequence, under the owner's delegation.

### D15 — Test levels

Provisional, for planning and review to confirm:

- **Unit:** the state machine and every transition, the request-identity rule, the client
  proof, the bounds, the seller-services verifier's sequence, expiry and environment
  refusals, and D3's comparisons at each boundary: equality at `readAt` admitted and at
  `validUntil` refused, `P` applied to both sides, and a missing `P` or period refused.
- **Integration, on SQLite and PostgreSQL:** each route against doubles of the issuers built
  from their vectors — one redemption, the exact repeat within and after the window, a repeated
  start superseding a pending device code and answered as applied after it, all or nothing with
  one issuer unresolved, a lost reply resolved by repeat and after a consent lapse by
  withdrawal, a receipt revoked before another attempt, a restart between an issuer's answer and
  the poll, lapse at 600 seconds, replacement and its release, disconnect with a revocation
  unconfirmed, seller isolation, payout status failing closed, and concurrent polls minting
  once, a late exact retry of an acknowledgement and a disconnect past retention answered
  `exact_retry_expired` and recovered by current state, a pending credential never held past the
  window across a long uncertain attempt, a lost registry reply answered by a receipt, its key
  revoked by exact id and replaced under a new issuance id, a paid grant's delivery sealed,
  repeated exactly, fenced late and refused on a mismatch, a lost delivery or lost memory of it
  revoked by exact id after the account service's authoritative state, destruction on the first
  acknowledgement leaving the keys live against destruction on a failure revoking them, a first
  acknowledgement after the approval's expiry before the window's end and one after it lapsing,
  `installed` advancing to `verified`, a repeated start leaving the user code and deadlines
  unchanged, a delivery overtaking its mint answer, and a later differing key id refused, a registry at the issuer's key limit, a crashed delivery
  attempt resent only on a confirmed `awaiting` custody state, an `installed` replacement's
  binding released only by an authoritative terminal end, a silent account service revoking
  nothing, an approval that lapses after delivery ending nothing, a recorded answer arriving
  past its `validUntil` read as current state, a global start cap and rate, a consent withdrawn
  or lapsed after completion, a payout answer refused as stale, each kind of missing, stale,
  stepped or contradictory clock evidence, a generation mismatch and an injected or mixed
  source closing payout status and nothing else, a negative recorded without clock evidence, an
  unjudged negative and a replaced qualification each certified on a sample taken after the
  record was read, the prompting `ready` refused and a later one admitted, a negative recorded
  during certification kept on both engines, a corrected bound lowering nothing, an error without
  signed endpoints recording nothing, an activation record that differs from the pins or from
  the publication's bound, in either direction, counting as none, a fast answer
  admitted after a bounded wait on fresh evidence, a wait refused where the deadline or
  `validUntil` would pass first, evidence lost or a connection ended during a wait refusing the
  answer, no answer used by a second request, a connection already ended here keeping its end
  under any standing cause, a live undelivered one ended `expired` on a standing cause `failed`,
  an attempt fenced by the account service ending its live connection, a withdrawal answered with
  another first cause taken as final, a fence and a delivery racing on
  one attempt with one winner, a repeated fence changing nothing, a fence for an unknown or
  mismatched attempt changing nothing, a `verified` replacement whose predecessor is retired
  only on the account service's recorded answer or its own `replaced` standing, a lost report
  answer followed by the replacement's withdrawal still retiring it once, a withdrawal ordered
  before that report leaving the predecessor working, both for paid and introductions, an unanswered report repeated and
  nothing ended by it, a failed attempt closed only on `revoked` for its exact key id or
  `not_minted`, a start counted never approved only on authoritative evidence, a grant that cannot succeed ending its connection, a repeated start sending the one consent request under its first request id and origin, one answered `issuance_unresolved` repeated under the same attempt alone and closed on its key state, no create-capable send outside its gate, and a switched-off service refusing each new effect while serving each ending
  one.
- **Contract:** the producer vectors replayed against the served service (D13), and the consent
  and paid-grant vectors, the fingerprint and digest vectors among them, replayed by the identity
  kit's own tests (D16).

Waits and deadlines are driven on injected monotonic time through the clock-evidence double,
never slept. The double proves this service's handling and qualifies no clock.

No live account, payment, registry or credential operation.

### D16 — Implementation cadence

Three rounds, each reviewed before the next:

1. **Round 1, one session: the wire alone, coupled to nothing.** The account service's
   obligations written in `marketplace-identity` (D1–D3, D17–D19) and their synthetic producer
   vectors through the identity kit: the details and their digest, the consent answer and record,
   the state read, the grant and key state, the delivery, status and fence, the acknowledgement
   report, the withdrawal, the readiness relay's envelope with Payments' answer carried as opaque
   bytes, and the digest and fingerprint functions. No round 1 vector signs or verifies a
   Payments message: those come from Payments' own publication. Its first session's vectors were
   reviewed and returned the round to design; one correction session, planned against this design,
   settles every reading they marked provisional or unstated, and the round's review is of the
   corrected whole. That review is the reviewed publication the account service's coupled work waits
   for, so that service does not wait for this one to be built.
2. **Round 2, one session: the service against ports**, with no adapter composed: its database
   and record, the six storefront routes, the three delivery routes and their admission, the
   state machine and its recovery duty, the reports, the sealed delivery, the off switch, the
   seller-services signer, verifier and serving, the clock-evidence port with its double, D3's
   comparisons, bounded wait and later-negative order, and its producer publication with its
   vectors.
3. **Round 3, two sessions, each starting only once its producer's reviewed publication is
   vendored.** First, the registry issuer adapter (D4). Second, the account service's consent,
   paid-grant and readiness adapters (D1–D3), then the chart, Compose entry and the operator
   documents. The readiness adapter's verification of Payments' answer and its tests against the
   double wait only for the reviewed publications. Composing paid readiness, so accepting a paid
   start, and closeout wait for the clock evidence's qualification below.

**Paid setup is a required outcome**, so the change keeps actual paid readiness composition. The
connection service owns its clock-evidence adapter and that adapter's qualification, in a plan
section of its own before the readiness adapter's:

- **Candidates.** Existing tools may be evaluated, one that qualifies independently for a
  storefront's clock checks among them, whose qualification effort may be reused. The evaluation
  may run early, on disposable Compose and
  Kubernetes installations, before the work that depends on it. A tool qualified elsewhere is only
  a candidate: the connection service verifies its own process and deployments. It waits on no
  consumer's work, since consumers wait on this service's publication.
- **Qualification gate.** For a named tool and version in named deployments: each reading of the
  installed wall source gets widths from current evidence of one sample generation, read before
  and after it; the widths include truncation, drift and suspended time within stated coverage,
  with no instant cached or extrapolated; the evidence shows the derived interval contains UTC;
  loss of synchronization, a stale state, a generation mismatch, a clock step, a restart and a
  suspension are each detected and give no interval; and the widest `w` and the measured request
  times satisfy D3's two inequalities with the reviewed `P`.
- **Review gate.** The evidence is recorded and independently reviewed before paid readiness is
  composed. A change of tool, version, deployment kind or bound reopens it, and so does a
  withdrawal of Payments' activation record (D3): the review then judges D3's two inequalities
  with the replacement's `P` and that the local evidence still holds. It does not stand for the
  review of the replacement activation.
- **If none qualifies,** the change returns to design before any new source is implemented.

No source, metric or number is chosen here, and nothing is operated in production.

Rejected: the wire and the service in one round, one review fewer, which leaves the account
service waiting for the whole service's review.

The cadence is a technical decision under the owner's delegation. Planning fixes the section
numbers.

Keeping paid readiness composition in the change, with this service owning its clock evidence's
qualification, was settled at design review 55's triage, by the owner's answer under existing
delegated technical authority.

### D17 — Acknowledgements and ends are reported to the account service, which orders them against a withdrawal

This service is the authority on installation: only it sees the storefront's acknowledgement
and only its clock judges the window. The account service is the authority on the standing
record, and orders a withdrawal against everything reported to it. Neither decides the other's
fact from silence.

- **The report.** Once a first or later acknowledgement is recorded, this service sends
  `acknowledge` with the connection, the standing record, the details digest, the kind
  (`installed` or `verified`) and the instant recorded, for paid and introductions connections
  alike. It is answered `{recorded, standing}`, `standing` being the standing record now and
  `recorded` the furthest kind ever recorded, `installed` then `verified`, or null. The report
  is durable: the recovery duty repeats it, with backoff, until it has a signed, final answer.
- **The order a report is judged in.** In one transaction, ordered against any withdrawal,
  after admission, the body, `connection_not_found` and `consent_mismatch`:
  1. A paid connection definitely issued no key, no attempt holding a key, revoked or live, or
     an unknown outcome: `409 grant_missing`, final. The same transaction closes the connection
     to later grants, so none is issued afterwards. An unknown outcome is not this case.
  2. Otherwise a standing record that has begun to end: `{recorded, standing}` with what was
     already recorded, nothing new.
  3. Otherwise an active paid connection whose delivery is not proven: `503
     delivery_unresolved`, non-final, nothing recorded.
  4. Otherwise it records forward only; a late `installed` after `verified` changes nothing.
- **What an answer does not show.** A report's answer shows the acknowledgement's record alone:
  it confirms no revocation, closes no attempt and discharges no cleanup. A withdrawal or
  revocation still owed stays owed, on each side, until confirmed.
- **The end.** A failure, a lapse, an expiry or a disconnect of a connection that has a
  standing record is sent as the withdrawal with its cause (D1), repeated in the same way until
  answered: `lapsed` where the window passed without a first acknowledgement, `disconnected` for
  the storefront's disconnect, and `failed` for every other failure or expiry. A start that was
  never approved has no standing record, and nothing is sent for it. This service counts a start
  as never approved only on a verified state read showing no standing record with the approval
  `denied` or `expired`, or on `connection_not_found` under D1's conditions. Until then it keeps
  reading, and a standing record that appears is withdrawn as `failed`.
- **An end by custody status.** A verified status for the exact attempt stating `fenced` or
  `withdrawn`, for a connection with no recorded acknowledgement, makes the account service, in
  one transaction, begin the standing record's end if it has not begun and owe the revocation of
  the exact key. The record reads `ended` only once every revocation owed is confirmed. The cause
  is the one already recorded, and `failed` where none is: a status says that the attempt is dead
  and not why, so the account service never infers `withdrawn`, `disconnected` or `lapsed` from
  it, from silence or from its own clock, the lapse of a never-used approval (D2) apart.
- **One cause, the first recorded.** The account service orders every end of a standing record —
  the seller's withdrawal, this service's, a replacement's retirement, a status, a never-used
  approval's lapse — in one sequence, the lapse at its own instant. The first gives the cause and
  no later one changes it, moves the record back or cancels a revocation. A later end is still
  accepted: it adds any revocation not yet owed, each by exact id and once, and is answered with
  the record as it stands.
- **Two records, each with one authority.** This service and the account service may end one
  connection for one event and record different words for it. After a disconnect or a window's
  lapse, a status read can reach the account service before this service's withdrawal does; the
  standing record then says `failed`, and this service's connection says `disconnected` or
  `install_unconfirmed`. Neither is corrected from the other: the standing cause states which end
  the account service recorded first, `failed` meaning one shown to it with no cause stated, and
  the reason a connection ended here is this service's own record, the one a storefront is
  answered from. No issuance, revocation or retirement turns on the difference: only `replaced`
  retires a predecessor, and no status or withdrawal of this service states it. This service
  writes the withdrawal, with its actual cause, in the transaction that ends the connection and
  sends it without waiting for a status read, so the difference arises only when that message is
  overtaken or lost, and it takes the signed standing record as the withdrawal's final answer
  whatever cause that names.
- **No lapse from loss of contact.** The account service ends an unacknowledged connection only
  on this service's stated end, this service's `withdrawn` or `fenced` status (D2), or a
  withdrawal. It never ends an introductions connection, or a paid one whose key may have been
  delivered, on its own timer. Its own cleanup of a paid approval that expired with no key
  minted and no attempt outstanding stands, since nothing can then have been delivered; for an
  eligible one it takes effect at `valid_until` (D2).
- **Retirement waits for the record.** A replacement's `verified` report and a withdrawal of
  that replacement are ordered by the account service in one transaction, which on `verified`
  also begins the predecessor's retirement there. This service retires the predecessor on either
  of two pieces of positive, authenticated evidence: the signed answer for that replacement
  whose `recorded` is `verified`, whatever its standing, since it proves the retirement began;
  or the predecessor's own verified state read showing its standing record ending with the cause
  `replaced`. Both act through one compare-and-set, so the predecessor is retired once, ends
  `replaced`, and nothing is revived. While a `verified` report is unanswered, the replacement's
  hold on the predecessor stands. Where the withdrawal came first, the answer's `recorded` is
  not `verified`: the replacement ends, its hold is released once its revocations are
  confirmed, and the predecessor keeps its keys and its state. While the account service is
  silent the predecessor keeps working and the retirement waits. This holds for introductions as
  for paid.

The storefront's `verified` acknowledgement is answered when this service records it and does
not wait for the report.

Round 1's sequence vectors (D16) show an end by status before the withdrawal, after it, and with
the withdrawal repeated, each with the standing record's cause, the key's state and the hold after
every step, and a status contradicting a recorded acknowledgement.

Rejected:

- **Retiring on the acknowledgement alone**: a concurrent withdrawal of the replacement leaves
  the seller with neither connection.
- **The account service lapsing an introductions connection by a timer**: a lost report would
  end a working connection there, and its keys here with it.
- **A later explicit cause replacing `failed`**: the standing record would then say two things
  about one end over time, its reader could not tell a correction from a contradiction, and
  nothing acts on the better word.
- **Answering no status until the withdrawal is answered**: it would delay the revocation of a
  dead key for a label.
- **A cause in the custody status**: a second way to state an end, beside the withdrawal.
- **The account service reading a connection-level status first**: another route, and a
  dependency of introductions on the paid delivery's configuration.

A technical disposition under the owner's standing delegation, not a new owner quote; a
consequence of `adversarial-design.md`'s "One party decides each thing" and "An authority that
cannot be reached has said nothing".

### D18 — Switched off, the service begins nothing and still ends what it holds

An operator switches the service off with one setting, keeping the rest of its configuration:

| Off, refused | Off, still served |
|---|---|
| A start; a poll, a repeat of a redemption included, so no sealed credential is read; the checks: each `503 storefront_connection_unavailable`. Every mint and consent request of its own. A delivery, which fences its attempt (D2) | Acknowledgement, disconnect and payout status, for connections already delivered; the custody-status read and the fence; the recovery duty: the lapse, the reports, the withdrawals, the revocations and the state reads; the configured seller-services bytes |

Nothing served while off issues, transfers or reads a secret, or extends a deadline: a set not
yet redeemed lapses at its window's end and is revoked. The checks route is `RECORDED`, so its
refusal is too, and a storefront sends its checks again under a new request id once the service
is on. The seller-services document stays served, unchanged, because a storefront finds the
service through it to disconnect; serving it signs and trusts nothing new.

**The account service switched off** shuts its paid gate (D2), refuses a consent request and a
first grant `503 storefront_connections_off`, recording nothing, and keeps, beside the withdrawal by the seller and by this
service, the state read, the key-state read and the acknowledgement report for connections it
already holds. Each is authenticated to the one pinned caller and carries no secret, and without
them a seller's withdrawal would leave this service's registry keys live, and no failed attempt
could be closed. It accepts no consent request, approval or new grant, a recorded attempt answering its
record, sends no delivery and relays
no readiness, so payout status fails closed while it is off. An answer this service cannot
verify, an unserved route's included, is silence and never a withdrawal.

Rejected: no switch, which leaves an operator only the choice of stopping the cleanup too; and
the account service serving the withdrawal alone, which delays a seller's withdrawal reaching
this service until it is switched on.

A technical disposition under the owner's standing delegation, not a new owner quote, following
`implementation.md`, "Operator lifecycle controls".

### D19 — Fingerprints are for people, and authorization binds whole identities

- **The digests.** The client-key digest is the SHA-256 of the identity kit's `frame_fields` over
  `arkhai.storefront-client-key.v1`, the key's scheme and its identifier. A principal's display
  digest is the same over `arkhai.storefront-principal.v1`.
- **The fingerprint** is a digest's first 80 bits in Crockford base 32, as four groups of four:
  the client-key digest `iD2nlmYt9ULEK0Z02QxDpcjNZ0cNYayzxkIdFfp3uG0` shows as
  `H0YT-F5K6-5QTM-5H1B`. One function in the identity kit computes both, held by vectors.
- **It decides nothing by itself.** No message carries a fingerprint and no comparison of
  messages uses one: every binding is the complete principal and the full client-key digest.
- **The person's match.** The CLI shows the storefront's fingerprint and the client's, computed
  from its own keys. `/connect` computes both from the request and shows the storefront's whole
  fingerprint and only the first three groups of the client's: the last group appears nowhere on
  the page. The page tells the seller to read that group from the CLI that started the
  connection, and approval needs it typed. A wrong or absent entry refuses the approval, changes
  nothing and counts against the entry attempt limit (D1). This stops a seller who follows the
  page from approving a request their own CLI did not start; it cannot stop a requester who also
  persuades the seller to type a group the requester supplies. The CLI's display is on its named
  return to design (D6), and approval is enabled only once that is reviewed.
- **The pins.** This service pins the consent signer, the transfer signer and the Payments
  signer, each for its one use, with the account service's endpoint and trust anchor, and each
  issuable registry's name, origin, authority and principal (D4), and
  refuses to start where any two of them, or one of them and its own principal, are the same
  key, or a registry's entry is incomplete or repeats a name. The account service pins this service's one principal, as the caller it admits, the
  audience it addresses and the signer of every status, at one fixed endpoint.

Rejected: a fingerprint as a wire member or a binding, which would rest authorization on 80
bits and give the receiver a value it can derive.

A technical disposition under the owner's standing delegation, not a new owner quote.

## Questions a design answers

| Decision | Authority | Others hold | If it lies or stops |
|---|---|---|---|
| Who the seller is | The account service | The consent's account | No consent, no issuance |
| Whether a mint happened, and whether its key is revoked | The account service, by exact key id | This service's attempt record | Unknown stays unknown: the connection stays uncertain and issues nothing (D2) |
| Whether a delivered key was sealed, fenced or acknowledged, and whether the window passed | This service | The account service's send mark and the bound status it verified | The key is not revoked and the hold stands until this service answers, or the seller withdraws and the key's revocation is confirmed (D2, D17) |
| Whether a withdrawal came before a verification | The account service, in one transaction | This service's recorded acknowledgement | The predecessor keeps working (D17) |
| What the storefront may receive | The account service's consent, on the wire SCM publishes | The service's copy of the record | Nothing outside it is issued; a lapsed consent delivers nothing (D8) |
| Which keys are valid | Their issuers | The sealed set, for ten minutes | A revocation counts only on its issuer's confirmation (D10) |
| Where the service is | The offline-signed seller-services document | The service serves its bytes | An unverifiable, older or expired document is refused (D5) |
| Whether payouts are ready | Arkhai payments' signed answer | The service's relay | Anything unverified is a signed refusal, never a state, so paid access stays closed (D3) |
| Whether an environment may rely on `P` | Payments' operator, by the activation record | The holder's configured copy | A mismatched record is none; a withdrawal not acted on leaves `ready` answers accepted (Risks) |
| Whether a readiness answer is still current | This service, for its own use, on its local interval and the reviewed `P` | Payments' signed instants, as its claim | Without evidence the answer is refused, and no connection ends (D3) |
| Why a standing record ended | The account service, by the first end it recorded | This service's own record of why its connection ended | The two may differ in name, and nothing is issued, revoked or retired on the difference (D17) |

## Risks / Trade-offs

- A connection waits on three prerequisites at their owners and on the registry recovery's
  publication; round 2 proves the service against ports only.
- A paid key acts for the whole account its permissions cover, not one storefront (D2).
- A dedicated write key is usable by any signer holding it until signer binding lands (D4).
- A stale seller-services document stays acceptable until its `validUntil` (D5).
- Domain records are kept without a purge; replay state is bounded (D11).
- While this service does not answer, a possibly delivered paid key stays live and its account's
  paid issuance stays held; the seller's withdrawal, once the key's revocation is confirmed, is
  the way out (D2).
- An account connects one paid storefront at a time, each waiting for the last one's
  acknowledgement or its key's confirmed revocation (D2).
- Paid readiness depends on two clock qualifications nobody has yet given. If they are too wide for
  the request's budget, payout status stays closed until one is tightened or the budget is changed
  under review (D3).
- The change cannot close until the clock evidence is qualified and Payments' bound reviewed; if
  no tool qualifies it returns to design. Introductions are not held by either in deployment
  (D16).
- After a negative no reviewed bound covered, or under a new qualification, a payee's `ready`
  returns only on a later call, once certified and captured late enough; with no widths or no
  composed qualification it stays closed (D3).
- A signed `readAt` far in the future, recorded because no evidence could judge it, keeps that
  payee's `ready` closed until real time passes it; nothing resets it (D3).
- An error without valid signed endpoints is no verdict: it fails its own request and records
  nothing, so a `ready` read before it can still be used within its validity (D3).
- After a negative answer, `ready` returns only once a capture is proven later, at least the two
  bounds apart (D3).
- Between a precondition of `P` becoming false and the holder removing the activation record, the
  service can still answer `ready`, and nothing recalls an answer a storefront already holds.
  Containing what relied on either is the operators', with no recall protocol (D3).
- A held payout request occupies the service for up to its deadline (D3).
- The account service may record `failed` for a connection this service ended as disconnected or
  lapsed (D17).
- Where the key provider can never prove an uncertain mint's outcome, that connection never
  closes and holds any connection it was to replace, which keeps working (D2, D10).
- One unresolved issuance holds every paid grant of its account, and a seller whose prerequisite
  is unknown waits out the window before the connection ends (D2, D8).
- A replaced connection's keys stay live until the account service answers the `verified` report
  (D17).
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
