# Marketplace Identity Architecture

The [normative contract](spec.md) defines principals, proof verification, replay behavior, rotation, and credential separation. This document explains why marketplace identity is a foundation capability rather than a wallet, role, domain, or settlement feature.

## Identity capability layering

Marketplace identity lives below role and domain composition:

```text
composition root
    └── resolves public identity + secret credential
            ↓ constructs and injects Signer
registry / buyer / storefront / service clients
            ↓ version 3 signed requests and responses (kit/identity)
authority admission core (kit/authenticated-requests)
            ↓ verifier registry, audience, trust
replay state (tools/request-replay), bound to the authority's own database
```

The identity kit owns principal normalization, signer and verifier protocols, the
Ed25519 and EIP-191 implementations, the version 3 request profile and its wire names,
the records of signed messages retained as evidence and their verifiers, the
exact-retry declaration vocabulary, and rotation intents. It depends on the RFC 9421
and structured-field libraries but on no HTTP framework, database, role composition,
domain, settlement mechanism, hosted provider, or chain runtime, so every client and
contracts package may use it. Composition roots select credentials and inject signers;
core roles and adapters see only a public principal and a signing operation. What an
authority does with a verified request — admitting it, reserving it, resolving its
exact retry and signing every answer — is the admission core's
([The admission core](#the-admission-core)).

This direction keeps cryptographic dispatch reusable and prevents a generic credential model with a `private_key` field from leaking scheme-specific material into orchestration, serialization, diagnostics, or persistence.

## Scheme-tagged principals and stable subjects

A principal is a cryptographic credential identity, represented and compared as the complete `{scheme, identifier}` pair. The scheme is part of the authorization namespace: equal identifier text under different schemes does not imply equal ownership. Ed25519 identifiers encode the exact public key, while EIP-191 identifiers are normalized EVM addresses; generic callers do not interpret either form.

Publishers, storefronts, listings, negotiations, settlement plans, accounts, and service peers remain stable subjects. An authority resolves an active complete principal to a subject and an explicit role rather than treating a bare address, provider identifier, payment account reference, or resource identifier as a credential. This separation permits credential rotation without changing commercial or operation identity.

Using one principal across several marketplace roles is a configuration choice, not an authorization shortcut. Authorities still grant roles explicitly, and deployments may use separate principals to reduce credential blast radius without changing the subject model.

## The version 3 request profile

Every authenticated request is signed under `arkhai.market-request-signature.v3`, a
profile of RFC 9421 HTTP Message Signatures with an RFC 9530 `Content-Digest` over the
body bytes sent
([Body-bound authenticated request and response version](spec.md#requirement-body-bound-authenticated-request-and-response-version)).
The signature covers the method, RFC 9421's `@query`, the fields `Market-Role`,
`Market-Operation`, `Market-Resource` where the operation has a target object,
`Market-Audience`, `Market-Request-ID` and `Market-Request-Origin`, and the content
digest ([`adversarial-design.md`, "A signed record is its signer's claim"](../../../docs/guidance/engineering/adversarial-design.md#a-signed-record-is-its-signers-claim)). Its `keyid` is the complete principal, `created` the signing instant, and
`tag` the profile; `alg` is omitted, so the principal's scheme selects the
cryptography through the verifier registry every marketplace proof dispatches on.
Ed25519 signs the signature base directly and EIP-191 personal-signs the same bytes;
dispatch changes the cryptographic operation, not what is covered.

```http
POST /api/v1/capacity/reservations HTTP/1.1
Content-Digest: sha-256=:X48E9qOokqqrvdts8nOJRJN3OWDUoyWxBf7kbu9DBPE=:
Market-Role: storefront
Market-Operation: capacity_reserve
Market-Resource: pool-gpu-a100
Market-Audience: ed25519:Hq7kZp0TnR4vW9xYcB2dLmS8eJ5fQ1gA6uIoN3hK7rE
Market-Request-ID: 0f6c2b1e7d4a4c1e9a523e8b6d0f1a77
Market-Request-Origin: 1795000000
Signature-Input: market=("@method" "@query" "market-role" "market-operation" "market-resource" "market-audience" "market-request-id" "market-request-origin" "content-digest");created=1795000000;keyid="ed25519:9mQ3vX2kq8sJdLr0aYbWcZtNeHf1uGpRiOxTyEwKjVs";tag="arkhai.market-request-signature.v3"
Signature: market=:3q2-7w...:
```

A standard form lets callers in other languages sign without reimplementing a bespoke
frame, and binds a response to its request in the standard way; JWS and DPoP bind no
HTTP response to its request and carry no EIP-191. The non-HTTP signed artifacts,
rotation intents and payment receipts, keep the identity kit's own framing.

Each covered field answers one question an authority would otherwise take on trust:

- **The audience is the caller's expected-authority set.** `Market-Audience` lists the
  principals the caller would accept the answer from — the trust set it already
  verifies the response against — and an authority admits a request only when its own
  signing principal is listed, refusing any other with a signed 421
  `audience_mismatch`. A request captured for one authority fails at every other.
  Rotation needs no step: during an overlap the caller's set holds the old and the
  replacement principal, and whichever the authority signs with is listed. Two
  authorities sharing one principal are one trust domain, as they are for response
  verification.
- **The operation is stated and checked.** The authority routes by method and path,
  and the route derives the operation and resource independently of proxy path
  spelling; a stated operation or resource that differs is a signed 400
  `operation_mismatch` naming both. `Market-Resource` is present only where the
  operation acts on one object — a listing, a negotiation, a reservation — and names
  that object; an operation with no target, such as `listing.publish`, a collection
  read or a singleton read like the registry's descriptor, carries none. The route,
  not the request, says which kind an operation is, so a field's presence is fixed by
  the kind of message and never by the values in one message.
- **The origin is signed.** `Market-Request-Origin` is the request's first signing
  instant, unchanged on every retry under its request ID while each re-signing carries
  a fresh `created`. It is covered and part of the request's hash, so a changed origin
  is changed reuse, and it may be no later than the authority's instant plus the skew.
  It lets an authority bound every replay row from the request alone
  ([The bounds of replay state](#the-bounds-of-replay-state)).
- **The request ID is a covered field**, not RFC 9421's `nonce`, because an exact retry
  reuses it, re-signed. It keys the replay reservation, binds a response to its
  request, and pairs a signed answer with the request it answers.
- **Every request covers `@query`**: the query string exactly as sent with its leading
  `?`, or `?` alone where there is none, so a read's filters and paging are signed on
  every authority and a changed query under one request ID is changed reuse. The
  authority verifies against the raw query string it received, never a re-encoding,
  so a proxy that re-encodes a query fails closed; a typed client builds both the
  signed value and the URL from the identity kit's one query encoding
  (`encode_query`).

The profile accepts one spelling of everything it signs: the covered components in
the profile's order, the signature parameters `created`, `keyid`, `tag` in that order,
the audience in its canonical list serialization, and one `sha-256` `Content-Digest`.
Any other spelling is refused as malformed, though RFC 9421 would verify it, so that a
record of the signed values rebuilds the exact signature base
([Signed messages retained as evidence](#signed-messages-retained-as-evidence)).
`Content-Digest` hashes the bytes sent, not a canonical JSON form.

A response is signed under `arkhai.market-response-signature.v3`. It covers `@status`
and `content-digest` and binds its request through RFC 9421's `req` flag over the
request's method, operation, resource where the request carries one, and request ID;
a request and a response therefore each have two coverage lists, with and without the
resource, and the operation fixes which. A caller verifies the proof, the body, the
request binding and the exact expected authority principal before trusting any of
them. Every answer to a request carrying a request identity is signed, refusals
included ([The admission core](#the-admission-core)); an answer is unsigned only when
the request carried none, and no identity is invented to sign it.

A signed delivery to an endpoint that is not a marketplace authority — the delivery
kit's webhook sink, which knows its endpoint only by its URL — covers RFC 9421's
`@target-uri` in place of `Market-Audience`, and the receiver checks it against its own
endpoint, so a delivery sent to one endpoint fails at another.

`kit/identity` owns the wire names (`market_identity.wire`): every version 3 field
name, the two profile tags, the refusal and exact-retry codes (`operation_not_served`,
`operation_mismatch`, `audience_mismatch`, `unsupported_protocol`,
`request_in_progress`, `exact_retry_outcome_unknown`, `exact_retry_expired`,
`admission_unavailable`), and the field names of the evidence record. Every client
and authority imports them, so a field's spelling or a refusal's code has one
definition the signer, the verifier and every reader share.

Freshness is the caller's to judge: `created` must lie within the configured skew of
the verifier's instant either way, and the origin no later than that instant plus the
skew. The skew is 300 seconds by default: the admission core's
`DEFAULT_MAX_SKEW_SECONDS`, and the default of each typed client's check of a response.
Signers and verifiers read their timestamps and their freshness reference from
their process's one time source, so two parties set to one injected instant agree
within the skew ([injected time](../injected-time/architecture.md#one-source-per-process)).
One operation is exempt from freshness
([The time-setting operation is exempt from request freshness](spec.md#requirement-the-time-setting-operation-is-exempt-from-request-freshness)):
the time-setting operation of a signed administrator surface, mounted only on an
instance configured for injected time, exempt from both the `created` bound and the
origin bound. An advance of more than the skew would otherwise cross every signed
hop — a caller that moves itself first signs at an instant the service still refuses,
and one that moves itself last cannot verify an answer signed at the instant it set —
so the caller moves its own source first and signs each setting at the instant it
sets, its origin as far ahead as its `created`. Everything else about that request is
verified as for every request, its request-ID reservation included; under frozen,
forward-only time an exact retry runs again under the route's `RERUN` declaration and
changes nothing once its instant is reached, and a setting naming an instant earlier
than the source's is refused. Signing at one instant and verifying at another with a
per-call clock in the caller, advancing in steps within the skew, and a bearer control
token on a signed administrator surface were rejected.

Version 2 — `arkhai.market-request-signature.v2` and its response profile, a
domain-separated, length-delimited canonical byte sequence over a canonical JSON body
hash — is an evidence format only. An authority refuses a version 2 request with a
400 `unsupported_protocol` listing the version 3 profile, unsigned, since a version 2
request carries none of the version 3 fields a signed answer binds. Version 2 signed
messages kept as evidence stay verifiable for as long as they are kept
([`persistence.md`, "A retained record stays readable"](../../../docs/guidance/engineering/persistence.md#a-retained-record-stays-readable)),
through the same evidence verifiers that read version 3 records.

## The admission core

Every authority admits its authenticated requests through one admission core,
`kit/authenticated-requests` (distribution `arkhai-kit-authenticated-requests`), over
the standalone replay component under `tools/request-replay`, whose
[README](../../../tools/request-replay/README.md) is its interface. The component is
generic infrastructure with no internal dependency: replay refusal, exact-retry
resolution and in-flight leasing over an opaque key and request hash, its `sqlite3`
and SQLAlchemy stores and their DDL, ASGI helpers, and the double-dispatch harness.
The core is the market layer over it: version 3 verification through `kit/identity`,
the audience, freshness, roles and trust, the binding of the `Market-*` fields to the
route, every signed answer, the signed-outcome hook, the unmatched-request fallback,
the route inventory, and the sweep. Each authority — the registry, the provisioning
service, the API-credits service, and the VM, bare-metal and API-credit storefronts
with the kits' route services they compose — builds one `AdmissionCore` over its
signer, its trust in each role, a replay store bound to its own database, and its
settings, and wraps its application with `install`. Each keeps its own wiring: which
roles and principals each route admits, and where its trust comes from. On a
service-to-service call the keys a verifier trusts are the public service principals
and roles its operator configured for that connection, and the authority bindings an
owning authority keeps.

The core has two forms over one implementation:

- **The middleware form**, for authorities that route by a contract table — the
  provisioning service through its own, the API-credits service through the site
  kit's — binds a request through the table and admits it before the application
  runs.
- **The request-dependency form**, for authorities that authenticate inside the route
  — the registry and the storefronts — admits a request through the route's
  dependency (`RouteAdmission`, `ContractAdmission` for a route serving several
  operations, `PublicAdmission` for a public operation), and the wrapper finishes what
  the route admitted.

In both, the wrapper reads the request's whole body, which the digest covers, hands
the application the same bytes, and holds the handler's response until it is recorded
and signed.

Whichever form an authority uses, the wrapper is installed around the whole
application, because in the dependency form no route's admission ever runs for a
request no route serves. A request carrying a request identity that reaches a path or
method no route serves is answered with a signed 404, or 405 with `Allow`, whose body
code is `operation_not_served`, bound over the operation, resource and request ID it
states. One carrying signature fields is verified first, so a later profile's tag is
still `unsupported_protocol` and a forged signature still a 401; one stating a
request identity and carrying no signature field — a public request's shape — is
answered with that refusal over its stated identity without verification, at every
authority, since the fallback cannot know which authority the caller meant. A request
carrying no request identity reaches the application and is answered unsigned.

| Refusal | Status | Body code |
|---|---|---|
| No route serves the path or method | 404, or 405 with `Allow` | `operation_not_served` |
| The route binds another operation or resource | 400 | `operation_mismatch` |
| The audience does not list the authority | 421 | `audience_mismatch` |
| An unsupported protocol tag | 400 | `unsupported_protocol`, unsigned for a version 2 request |
| An exact retry while the first attempt holds its lease | 409 | `request_in_progress` |
| A recorded attempt that ended without an outcome | 409 | `exact_retry_outcome_unknown` |
| A recorded retry past its retention, or whose row is gone | 410 | `exact_retry_expired` |
| The replay store fails while admitting | 503 | `admission_unavailable` |

A changed reuse of a request ID is a signed 409, a proof outside the skew a signed
401, and a role or principal the route does not admit a signed 403. A refusal body
names what the caller sent and the authority's expectation, and never lists the
operations an authority serves.

The route inventory is checked when `install` wraps the application: it reads the
application's own route table, through any lazily included router, and the authority
refuses to start, naming each route, unless every route carries an exact-retry
declaration — its own, or its contract's for each request — the public mark, or the
unauthenticated mark
([Each route declares how an exact retry is resolved](spec.md#requirement-each-route-declares-how-an-exact-retry-is-resolved)).
In the middleware form every unmarked route must be bound by the table, and a route
that also admits through a dependency is refused, since it would be admitted twice.
The unauthenticated mark carries these routes, and no others:

- the OpenAPI pages, `/docs`, `/docs/oauth2-redirect`, `/openapi.json` and `/redoc`,
  at every authority, which the core marks by default;
- health: `/health` at every authority, and `/api/v1/system/health` at the API-credits
  service and the three storefronts;
- the API-credits service's version probe, `/api/v1/system/version`, so that an
  orchestrator holding no marketplace credential can learn which version runs;
- the storefronts' own listing reads, `/api/v1/listings` and
  `/api/v1/listings/{listing_id}`;
- the registry's administrator routes behind its administrator API key,
  `/admin/api-keys`, `/admin/api-keys/{key_id}` and `/admin/status`, and its injected
  time route, `/admin/time`, which that key, not a signature, guards.

A time-setting route its authority signs — a storefront's `POST /api/v1/admin/time`,
the API-credits service's `POST /api/v1/system/time` — carries a `RERUN` declaration,
since a time-set only moves forward, and the core exempts its operation from both
freshness bounds only while the installed time source is settable.

The public mark carries the one public operation, the registry's descriptor read,
`GET /.well-known/arkhai/registry-descriptor.json`
([A public operation is answered signed without request authentication](spec.md#requirement-a-public-operation-is-answered-signed-without-request-authentication)).
Its request carries a request identity — `Market-Operation: registry.descriptor.read`
and a fresh `Market-Request-ID` — and no signature, audience, origin or digest, and the
registry answers it under a version 3 response signature bound over that identity,
reserving nothing: a public read changes nothing and has nothing to replay. A request
to it carrying signature fields is refused as malformed, and one stating another
operation or a resource as `operation_mismatch`. The descriptor is a trust bootstrap:
a client adding a registry by its URL knows no principal to name in an audience, and
what it relies on is the registry's signature bound to its own fresh request ID —
proof that whoever answered holds the named key, and no replay of an older descriptor
— resting first contact on TLS
([`registry-discovery`'s "Registry self-description is authority-authenticated"](../registry-discovery/spec.md#requirement-registry-self-description-is-authority-authenticated)).

A request that fails after it is authenticated — a route raising an unexpected error —
is answered with a signed 500 whose fixed detail reveals nothing of the error, and the
error is logged. On a `RECORDED` route the 500 is the request's recorded outcome, so
its exact retry receives the same signed answer and is never dispatched; on a `RERUN`
route nothing is recorded. The 500 does not mean nothing applied: the core sees the
error, not where the handler committed, so a write may have applied before it, and the
caller reads current state before sending a replacement
([Exact-retry resolution](#exact-retry-resolution)). A request failing before its
admission outside the replay store — the authority's own trust or signer raising — is
answered with the same signed 500 over the identity it states, nothing dispatched.

A failure of the replay store while it reserves, resolves or concludes a request — the
store refusing, timing out on a lock, or losing its connection — is never that 500. It
is a signed 503 whose body code is `admission_unavailable`, on either route kind, and
it concludes nothing about the request: the caller retries the same request rather
than reading state and sending a replacement, since an earlier attempt may still be
running.

The core hands the records of the messages it verifies and signs to evidence capture,
so no party builds one by hand. An admission carries the verified request's record and
exact body, so a handler that keeps the request — the registry's publish and update,
deal-servicing's end-delivery ingress — stores it before it answers. Every signed
answer to a verified request carries a signed outcome, the request's record and body
and the response's record and body, which the core hands to the authority's
signed-outcome hook in a worker thread before the answer is sent; a hook that raises
keeps the answer from being sent, so a failed durable capture never reaches the
caller as an acknowledgement.

## Signed messages retained as evidence

Several parties keep a signed message as evidence that a third party verifies offline
against a trusted principal, long after its signing
([A signed message retained as evidence verifies offline as a record](spec.md#requirement-a-signed-message-retained-as-evidence-verifies-offline-as-a-record)):
the registry keeps each publisher's publish and update requests and serves them in
every listing read as `publication` and `updates`, which the VM buyer verifies to bind
accepted pricing to the seller's own signature; each buyer keeps its counterparties'
signed negotiation messages and the end-delivery receipt, verified against the
Agreement alone; each storefront keeps its counterparties' messages
([`adversarial-design.md`, "Evidence is kept as the exact bytes received, apart from current state"](../../../docs/guidance/engineering/adversarial-design.md#evidence-is-kept-as-the-exact-bytes-received-apart-from-current-state); [`adversarial-design.md`, "The party a record protects keeps it"](../../../docs/guidance/engineering/adversarial-design.md#the-party-a-record-protects-keeps-it)).

A version 3 message is kept as a **record of its signed values** beside its exact body
bytes, and no header. A request record holds `protocol` (the signature's tag),
`principal` (the complete principal as one string, as `keyid` writes it), `role`,
`method`, `query` (the covered `@query`, `?` where the request had no query),
`operation`, `resource` exactly when the request carried one, `request_id`,
`timestamp` (the signature's `created`), `origin`, `audience` (each member a complete
principal) and `proof` (the signature value alone, its scheme the principal's). A
response record holds `protocol`, `principal`, `status`, `timestamp`, `proof`, and the
method, operation, resource where present, and request ID of the request it answers.
No digest is kept, since a verifier computes it from the body. The record reads as
data, naming who signed what and when without parsing RFC 9421, and the profile's one
accepted spelling lets the identity kit rebuild the exact signature base from it.
Signing and verifying produce the record: the admission core's admission and signed
outcome carry it, and the identity kit's client-side capture seam takes a record, its
body and the principals it verified against, and verifies the record against the body
before its sink runs.

The record is for a message bound to an authority: a version 3 request carrying
`Market-Audience`, and the response answering one. A delivery bound by `@target-uri`
has no record, since its signature covers its endpoint's URL, which a record does not
hold.

A version 2 message kept as evidence keeps its stored shape, the version 2 envelope,
and its `protocol` — `arkhai.market-request-signature.v2` or its response
counterpart — tells a reader which verifier applies.

`kit/identity` offers two evidence verifiers, `verify_request_evidence` and
`verify_response_evidence`, each reading either version by the record's `protocol`.
Each takes the retained record, the exact body bytes, the principals trusted for it —
kept with the evidence, such as a listing's publisher principals or an Agreement's
parties — and the expected operation and resource where the caller knows them; the
request verifier also checks an expected role the caller gives. A version 3 response
signs no role, so the response verifier takes none: the exact trusted principals bind
its signer, as the Agreement's seller alone binds an end acknowledgement's, and a
version 2 response envelope's signed role is not checked. Each rebuilds the signature
base, computes the digest from the body, checks the proof under the principal's scheme
and the principal against the trusted set, and returns one view for both versions:
principal, timestamp, operation, resource, request ID, and the role for a request or
the status for a response. Neither applies freshness, since a retained message is not
a live request, nor audience membership, which concerned only the authority that
admitted the request. A consumer verifies retained evidence through these two, which
keep the choice of version inside the identity kit.

## Exact-retry resolution

Each route's contract carries a required `exact_retry` declaration from the identity
kit's vocabulary (`market_identity.ExactRetry`), with no default
([Each route declares how an exact retry is resolved](spec.md#requirement-each-route-declares-how-an-exact-retry-is-resolved)):

- `RERUN` — an exact retry runs the handler again, the admission telling the handler
  it serves a retry, and no response body is recorded;
- `RECORDED` — the outcome is kept for the authority's retention, and an exact retry
  is answered with it under a fresh response signature; the request is never
  dispatched twice.

A route binding refuses to construct without a declaration, and the inventory refuses
to start an authority over an undeclared route, so a forgotten declaration fails at
startup rather than as a runtime refusal. Leasing applies to both kinds: an exact
retry while the first attempt holds its lease is a signed 409 `request_in_progress`,
and on a `RERUN` route one retry may reclaim an ended lease.

A route is `RERUN` only where its domain recognises a repeat as already applied, so
that a re-run after any later write to the same resource changes nothing and its
answer still tells a caller who lost its acknowledgement what happened. That holds for
keyed and monotonic operations: a credits consume carries its idempotency key, a
terminate or the capacity-released notification names the lease it acts on, a
heartbeat or a time-set only moves forward. Idempotence against itself is not enough:
an absolute setter or a delete applied again after a later write re-asserts an older
value over a newer one, so it is never `RERUN`. Every other route is `RECORDED`, and
the replay layer remembers what its domain cannot recognise.

How a `RERUN` route answers follows from what recognises the repeat. A repeat
recognised by a record the first request left — a stored key, a nonce's audit, a stored
heartbeat, a settlement's job, an introduction's record — is answered as applied, from
that record, before any check that governs only whether a fresh request may apply: an
expiry, a body timestamp's freshness, configuration, credential availability, or
another system's state. A repeat recognised only by the state it produced — a
reservation committed or released, a lease ended, an instant reached — is answered as
a first request would be answered in the current state, which is what the caller must
act on. Recognising a repeat before judging it again, and answering it from a record or
from current state, is the engineering idempotency principle
([`implementation.md`, "Idempotent operations"](../../../docs/guidance/engineering/implementation.md#idempotent-operations));
the exact retry, keeping a first outcome for the routes no domain record recognises,
and the double-dispatch proof are its replay-specific part, kept here.

A secret is never recorded for replay
([A secret is never recorded for replay](spec.md#requirement-a-secret-is-never-recorded-for-replay)).
A response carrying a secret — access material, an API-key secret, a password, a
private or staged key, a token — is never `RECORDED`: its route is `RERUN` where a
re-run answers the secret again, as the credential reads re-read theirs, or supersedes
it, as credits issuance rotates an unused key's secret, and a route that can do
neither is not served. A secret carried only in the request constrains nothing, since
the replay state holds the request's hash, never its body.

A caller answered `exact_retry_outcome_unknown`, or a recorded signed 500, learns what
applied by reading current state before it sends a replacement write under another
request ID, on every route that has a read, whatever its write: the read shows a write
another caller made since, which a blind replacement could undo. Every `RECORDED`
route whose write is not itself idempotent — a create keyed by nothing, a relative
write, a round that moves a thread on — has such a read, an operator's included, so
that sending the write again cannot apply it twice; the buyer's `negotiate_new` and
`negotiate_continue` have none, which is accepted, since an orphaned negotiation thread
is inert and a duplicate capacity hold lapses at its expiry. A `RECORDED` route whose
write is itself idempotent — an absolute setter, a toggle, a delete by name, an
import — need not have one; where it has none, a replacement sent on it is
last-writer-wins over any write made since, the exposure two callers writing one
resource concurrently already have. How each `RERUN` declaration is proven is
[`testing.md`, "Marketplace Identity Verification"](testing.md#marketplace-identity-verification).

## The bounds of replay state

Every replay row carries an `expires_at` on the authority's process time source,
computed from the request alone and floored by its lease
([Replay state is bounded by the request](spec.md#requirement-replay-state-is-bounded-by-the-request)):

- `RERUN`: origin + 2 × skew. A request signed at T stays fresh until T + skew, and T
  may be as late as its arrival + skew, so a row refusing a captured copy must outlive
  the origin by twice the skew;
- `RECORDED`: origin + max(retention + skew, 2 × skew), since a retry signed at the
  retention's end may arrive a skew later.

The expiry is the later of that bound and the attempt's lease deadline, raised
whenever the lease is reclaimed or renewed. The lease floor keeps the row of an attempt
still running whose bound has already passed — a `RERUN` request with an old origin,
such as a provisioner resending a capacity-released notification hours later under its
first request identity; without it a sweep could delete the row mid-attempt, and a
concurrent exact retry, finding no row, would dispatch a second time. A first use with
a fresh origin is unaffected, its bound lying beyond any lease.

A `RECORDED` attempt is dispatched once, so its lease must outlive its handler. While
the handler runs, the core renews the attempt's lease every third of its period, in
either form, and stops when the handler returns or raises; an attempt shorter than a
third of its lease writes nothing more. A live attempt therefore keeps its lease
however long it runs while its store can be written, and a lease ends under a live
handler only when renewal cannot write for a whole lease period — a handler blocking
the event loop that long, or a store refusing every renewal that long — which renewal
logs as an error naming the request; the handler is not stopped.

An exact retry that finds a `RECORDED` row with no outcome after its lease has ended
first concludes the attempt by one conditional write in the store, and only then is
answered with a signed 409 `exact_retry_outcome_unknown`; it is never dispatched. The
concluding write takes the store's write lock and keeps the attempt's owner, so the
attempt's outcome is still recorded when its handler returns and a later exact retry
receives it. On the authority's own SQLite database the write waits for SQLite's one
write lock, so the answer never precedes the end of a transaction the handler still
holds, under either store: a caller's read after the answer shows whatever that
transaction wrote, and a replacement it then sends is not overwritten by the first
attempt. A database with finer locks, PostgreSQL among them, gives the concluding
write no such order, and none is promised there. A handler writing across several
transactions, a later one committing after the conclusion, stays outside the ordering.

An expired row affects no answer: it is treated as absent, refusing and answering
nothing, and a reservation under its key takes its place, so a row awaiting the sweep
never refuses a request that should be served. On a `RERUN` route an exact retry that
finds no row is dispatched as its declaration allows, while `created` within the skew
still refuses a captured copy. On a `RECORDED` route a first use needs an origin within
the skew of the authority's instant, and an exact retry whose origin is older than the
retention, or whose row is gone within it, is answered with a signed `410 Gone` whose
body code is `exact_retry_expired`, distinct from the 409s of an attempt in progress,
an outcome unknown, or a changed reuse.

Expired rows are deleted by a periodic sweep the core owns: each authority's lifespan
enters the core's `sweeping()`, which sweeps once at startup and then every
`authenticated_requests.replay_prune_interval_seconds`, each sweep in a worker thread,
deleting expired rows through the index on `expires_at` in bounded batches, each its
own transaction, so a backlog never holds SQLite's write lock for long. Replicas or
workers sweeping concurrently is harmless, and each expired row is deleted within one
interval of its expiry. Replay state is durable across a restart: every authority binds
its store to its own database, and an in-memory store is a test double only. The
retention and the interval are each authority's settings
([`configuration.md`](configuration.md#signed-request-admission-settings)).

## Rotation across authorities

Rotation binds one canonical intent to the current principal, replacement principal, stable subject, authority, nonce, requested overlap, and expiry. Both principals sign the same bytes. Each authority applies the intent idempotently and records primary, bounded active overlap, disabled, and retired history.

There is no cross-service database transaction. A coordinator applies the intent to every required authority, verifies convergence, promotes the replacement, and retires the old principal last. Bounded overlap makes partial progress recoverable: an unavailable authority does not strand the subject, and replaying the same intent does not create a second ownership transition. Administrative disablement can stop a compromised credential, but neither an administrator nor an address-shaped fallback can manufacture replacement ownership without both proofs.

## Wallet and secret boundaries

Marketplace credentials and chain wallets are orthogonal configuration. Ed25519 is the wallet-free default for marketplace proofs. EIP-191 is an explicit supported identity scheme, and an EVM adapter may separately require a wallet, RPC endpoint, chain ID, or contract address when the selected effect needs them. Generic discovery, negotiation, payment settlement, status, and recovery never infer those values from a marketplace principal. An explicitly configured EIP-191 role may reuse underlying key material for a chain wallet, but identity never requires implicit derivation or cross-role reuse.

Ordinary configuration carries only public principals and trust pins. Private credential material enters through an approved secret boundary and is consumed only while constructing a signer. Public carriers and durable state may record the canonical principal, request and operation identity, signature version, and audit history; they never record the signer secret.

## Local buyer profile boundary

The XDG profile repository is public local metadata, not an identity authority or secret store. Its stable UUID groups canonical principal history, exact credential references, lifecycle, selection, and authority-scoped opaque payer bindings. Provider backends alone read or write signing material. Keyring, strict file, and environment references are explicit alternatives with no precedence chain.

Two modules of `kit/identity` hold it. `market_identity.profiles` stores the versioned public XDG metadata: stable random profile UUIDs, canonical principal history, redacted provider references, selection and lifecycle, and opaque authority bindings. `market_identity.credentials` is the closed keyring, strict-file and environment provider registry. Neither depends upward into buyer core or a domain.

Core buyer orchestration resolves a `ResolvedBuyerIdentity` once. Fresh work uses the selected profile's primary principal; recovery uses the profile UUID and canonical principal already reserved in run-log version 3. Rotation therefore changes the signer for new work without mutating accepted operation ownership. Retention blockers are computed across recoverable runs and retained authority bindings before retirement or deletion.

Profile-store and run-log migration is one recoverable commit protocol: all candidates are staged and validated, originals are retained behind a durable manifest, and a pre-activation failure restores every replacement. An unresolved manifest blocks runtime rather than admitting mixed legacy/profile identity.

## Protocol ownership

Marketplace requests and payments-service calls have distinct authentication contracts. The marketplace uses the selected profile signer; Arkhai payment calls use the owner's WorkOS API key. Receipt verification uses the service's Ed25519 identity and `arkhai.payments.receipt.v1` framing through the identity kit. An Arkhai account UUID is an explicit payment resource, not a marketplace principal or profile credential.

## Related contracts

- [Market composition](../market-composition/spec.md)
- [Registry discovery](../registry-discovery/spec.md)
- [Negotiation protocol](../negotiation-protocol/spec.md)
- [Storefront publication](../storefront-publication/spec.md)
- [Settlement servicing](../settlement-servicing/spec.md)
- [Deployment and state](../deployment-state/spec.md)
