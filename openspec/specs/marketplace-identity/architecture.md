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
exact-retry declaration vocabulary, rotation intents, and the verification of account
certificates ([Account certificates](#account-certificates)). It depends on the RFC 9421
and structured-field libraries and a JOSE library, `joserfc`, but on no HTTP framework, database, role composition,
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
`Market-Audience`, `Market-Request-ID`, `Market-Request-Origin`, and `Market-Account`
where the signer authenticates an account, and the content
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
- **The account is a covered field where the signer authenticates one.**
  `Market-Account` carries the signer's account certificate, a compact JWT
  ([Account certificates](#account-certificates)), covered after
  `market-request-origin` and before `content-digest`. Whether a signer authenticates
  an account is part of the request's kind, as its principal's scheme is, and the
  covered list declares it before any field is read: a request addressed by
  `Market-Audience` uses one of four covered lists — with or without
  `market-resource`, and with or without `market-account` — and the field's presence
  never depends on the route, the authority's configuration or another field's value
  ([`messaging.md`, "A message's kind fixes which fields it carries"](../../../docs/guidance/engineering/messaging.md#a-messages-kind-fixes-which-fields-it-carries)).
  Leaving it out skips no check protecting the receiver: a grant to an account is then
  not made, which costs only the sender
  ([`adversarial-design.md`, "A party lies to gain, never to lose"](../../../docs/guidance/engineering/adversarial-design.md#a-party-lies-to-gain-never-to-lose)).
  A signed delivery covering `@target-uri` is sent by an authority and never carries
  it, a public operation's request carrying it is malformed as one carrying any
  signed-only field is, and no response covers it. The certificate is covered but
  left out of the request's hash ([Exact-retry resolution](#exact-retry-resolution)).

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
a response therefore has two coverage lists, with and without the resource, which the
operation fixes, and a request has those two, each with or without the account. A caller verifies the proof, the body, the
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
`admission_unavailable`, `account_certificate_refused`), and the field names of the
evidence record. Every client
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
than the source's is refused. On a signed administrator surface, an advance across the
skew goes through this exemption alone: no caller signs at one instant and verifies at another with a per-call clock of
its own, no harness advances in steps within the skew, and no signed administrator
surface takes a bearer control token.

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

The core authenticates the signer's account on every route alike
([Every authority authenticates the signer's account in its admission core](spec.md#requirement-every-authority-authenticates-the-signers-account-in-its-admission-core)).
`AdmissionCore` takes the authority's `account_issuers` — `market_identity.AccountIssuer`
entries, or a callable giving them that the core reads at each admission, as the
registry binds its issuers at startup — empty by default. After the role and trust
checks and before the replay reservation, it verifies a present `Market-Account` with
`verify_account_certificate` at its own clock
([Account certificates](#account-certificates)), and either refuses the request or
adds the verified account to the admitted request as `Admitted.account`, `None` when
the request carried no certificate. An authority trusting no issuer refuses every
certificate, since a receiver that checks a message whole cannot ignore a credential
it was handed
([`adversarial-design.md`, "A message has one meaning, and is recognised whole before it is acted on"](../../../docs/guidance/engineering/adversarial-design.md#a-message-has-one-meaning-and-is-recognised-whole-before-it-is-acted-on)).
The registry passes the issuers it pins
([registry discovery configuration, "Account issuers"](../registry-discovery/configuration.md#account-issuers));
the storefronts, the provisioning service and the API-credits service pass none. The
certificate states no grant: who signed is authenticated here, for every route and
service alike, and what an authenticated account may do is each route's policy, as the
registry's write rule decides it
([`messaging.md`, "Who signed is authenticated apart from what a signer may do"](../../../docs/guidance/engineering/messaging.md#who-signed-is-authenticated-apart-from-what-a-signer-may-do);
[registry discovery, "Write admission"](../registry-discovery/architecture.md#write-admission)).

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
| The account certificate fails a check | 401 | `account_certificate_refused`, its `check` naming the first that failed |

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
  `/admin/api-keys`, `/admin/api-keys/{key_id}`,
  `/admin/api-keys/issuances/{issuance_id}`, `/admin/status`,
  `/admin/lifecycle/{loop}/pause`, `/resume`, `/run-cycle` and `/preview`,
  `/admin/introductions/{introduction_id}`, `/admin/rfqs/{rfq_id}` and its
  `/takedown`, and its injected time route, `/admin/time`, which that key, not a
  signature, guards.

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
principal), `account` (the account certificate) exactly when the request carried
`Market-Account`, and `proof` (the signature value alone, its scheme the principal's). A
response record holds `protocol`, `principal`, `status`, `timestamp`, `proof`, and the
method, operation, resource where present, and request ID of the request it answers.
No digest is kept, since a verifier computes it from the body. The record reads as
data, naming who signed what and when without parsing RFC 9421, and the profile's one
accepted spelling lets the identity kit rebuild the exact signature base from it.
Signing and verifying produce the record: the admission core's admission and signed
outcome carry it, and the identity kit's client-side capture seam takes a record, its
body and the principals it verified against, and verifies the record against the body
before its sink runs.

A certificate is no secret — it is useless without the key it binds — so a record
keeps it among the covered values and the evidence verifiers rebuild the signature
base with it. It names its account, so evidence of a request carrying one discloses
that account to whoever the evidence is shown to.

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

The request hash an authority reserves a request under leaves `Market-Account` out, as
it leaves out the audience, which says where a request is addressed and may change
between attempts. The principal is already in the hash and the account is a fact about
that principal, so the certificate adds nothing to what the request asks. An exact
retry is re-signed with whatever certificate the caller holds then — refreshed, the
same, or none — and the core verifies what each arrival carries against its own
instant before it resolves the retry
([`adversarial-design.md`, "A decision about time is made on its authority's clock"](../../../docs/guidance/engineering/adversarial-design.md#a-decision-about-time-is-made-on-its-authoritys-clock)):
a `RECORDED` route's retry is answered from its recorded outcome for the whole
retention, and a `RERUN` route's decides again under the current authentication
([`adversarial-design.md`, "A retry is the same request"](../../../docs/guidance/engineering/adversarial-design.md#a-retry-is-the-same-request)).
The evidence record keeps the certificate each attempt carried. A certificate in the
hash would cut a recorded write's retention to its certificate's remaining life, and
verifying a retry's certificate at its origin, the sender's claim, would let a
backdated origin revive an expired certificate.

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

Core buyer orchestration resolves a `ResolvedBuyerIdentity` once, at the command boundary, from the profiles and credential providers this kit holds, and every buyer plugin receives only the signer and safe profile context ([buyer orchestration, "Core owns profile selection and signer injection"](../buyer-orchestration/spec.md#requirement-core-owns-profile-selection-and-signer-injection)). Fresh work uses the selected profile's primary principal; recovery uses the profile UUID and canonical principal already reserved in run-log version 3. Rotation therefore changes the signer for new work without mutating accepted operation ownership. Retention blockers are computed across recoverable runs and retained authority bindings before retirement or deletion.

Profile-store and run-log migration is one recoverable commit protocol: all candidates are staged and validated, originals are retained behind a durable manifest, and a pre-activation failure restores every replacement. An unresolved manifest blocks runtime rather than admitting mixed legacy/profile identity.

The profile store is at `schema_version` 2. A profile bound to an account carries
`account`: the account service's issuer, the account's subject, and `session`, the
credential reference of the login session's refresh token through the key's own
provider, or `null` when no session is live. A profile login never wrote carries no
`account` member. The account's key is the profile's ordinary primary key, and its
refresh token a second credential reference, never metadata, so commands still
resolve one identity from the selected profile and its provider, and an account-bound
profile only adds the certificate its requests carry
([Account login and the account service](#account-login-and-the-account-service)).
Keeping the binding in the profile, rather than in a side file or a store of the
account's own, keeps one profile in one validated, atomic document and the account's
key visible to run recovery and retention.

The first command that loads a version 1 store migrates it once, under the store's
lock, through the same staged, validated, atomic replacement, each profile gaining no
`account`; `ProfileRepository.load()` and every mutation finding version 1 migrate
first. The runtime reads only version 2 and only the migration reads version 1, with
the parser every version is read with. A failed migration leaves the version 1 store
as it was — said so only after re-reading the file — and every load and mutation
refuses buyer work until a later run migrates. The migration is a compatibility path,
retiring as its row of the release handbook's
["Compatibility to retire"](../../../docs/release-handbook.md#compatibility-to-retire)
states.

The keyring and secret-file providers `store` exactly a key or a refresh token the
configured account service delivered at login, under the profile's exact reference,
with generation's owner, mode and no-follow checks: exclusively, or, for a refreshed
session, replacing an owner-only regular file by renaming a staged owner-only file
over it. The environment provider, which cannot store, refuses. The keyring locator's
entry may hold `/`-separated segments, so login's references are
`arkhai-market/<profile UUID>/key` and `.../session`, or a secret file `PATH` and
`PATH.session`.

`principal_holder` in `market_identity.profiles` is the one rule for which profile holds
a principal: the active profile with it among its non-retired principals, primary or
retained, which is the invariant the store's validation holds — an active principal
belongs to at most one profile. Login asks it through
`BuyerProfileService.profile_holding` to refuse a held key in its own words;
`create_account_profile` checks it against the very store it replaces, so a profile
another process gave the key since login looked is refused before anything is stored;
and rotation's check that a replacement principal belongs to no other profile calls it.
A store candidate that breaks an invariant, whether a store function built it or it was
passed to `ProfileRepository.replace` or `update`, is refused as `ProfileStoreError`,
naming each invariant from the validation's messages and never quoting the candidate's
metadata, so any path that would break one reaches the CLI's account handler as a
refusal rather than a traceback.

A profile mutation that stores a secret and then fails — creating a profile with a
generated key, a rotation's replacement key, creating an account profile, and renewing
a session that had ended — deletes only the secrets the store does not name. The
repository's replacement can fail after its rename made the new store visible, its
`chmod` or directory fsync failing, with that store already naming the secret, so once
the replacement was attempted the service reads the store again and deletes only the
references it does not name; when the store cannot be read, it deletes nothing, since a
leftover secret is harmless and a profile naming a deleted one is not. The original
failure propagates unchanged: one after a rename stays an untyped `OSError`, which the
CLI reports as a traceback, not a refusal. A provider removes a secret it created but
fails to report stored: the secret-file provider's exclusive create attempts to remove
the file when the directory fsync after it fails, and a removal that fails leaves an
orphan secret no profile names. A keyring backend may write an entry and then raise, so
the keyring provider reads the entry back when its write raises: holding the value
written, the store took effect and returns; holding anything else, nothing was replaced
and it raises `CredentialProviderError`; and when the read-back fails too, the outcome is
unknown and the backend's exception propagates untyped.

## Account login and the account service

The **account service** signs a person up, holds their **Arkhai account** — the
account's identity, a UUID — and vouches, in account certificates, that a key belongs
to that account. It is outside this repository, which consumes it through a contract
it publishes as the account service's obligations: the requirements of the
[normative contract](spec.md) and the test vectors beside them, under
`kit/identity/src/market_identity/fixtures/` (`account_certificates/vectors.json`,
`account_service/vectors.json`), which the contract holds the hosted account service to
and the lanes' double mirrors ([`TESTING.md`, "Private Service Dependencies"](../../../docs/development/TESTING.md#private-service-dependencies)).
How the account service signs a person in upstream is its own concern.

`market login` is an OAuth 2.0 public client of the account service its configuration
names (`[Account]`, [`configuration.md`, "Account login"](configuration.md#account-login);
[The buyer CLI logs in to its configured account service over verified TLS](spec.md#requirement-the-buyer-cli-logs-in-to-its-configured-account-service-over-verified-tls)).
It reads the issuer's RFC 8414 metadata and signs in by the authorization code grant
with PKCE on a loopback redirect, the CLI's own listener on an ephemeral `127.0.0.1`
port, or with `--device` by the device authorization grant. With the one refresh token
login yields it asks for access tokens by resource indicator: one for the metadata's
`arkhai_key_writeback_endpoint`, whose URL is its resource, and one for the market,
`urn:arkhai:market`, which is the account certificate. `core_buyer.account_login`
holds the client (`AccountServiceClient`) and the login and logout (`AccountLogin`):
Authlib runs the code grant, refresh and revocation, and the device grant's two
standard requests sit beside it. Authlib's httpx integration warns on import that it
is deprecated, so the client imports it only when it talks to the account service, and
no other `market` command prints the warning.

Every exchange is over verified TLS: the configured issuer is an `https` URL, the
metadata's `issuer` equals it exactly, and every endpoint the metadata names —
authorization, token, device authorization, revocation and writeback — is `https`,
verified against the system's default roots or `[Account] ca_bundle_path` in their
place; login refuses before sending anything when one fails, naming the setting or
endpoint. No setting admits plain HTTP, since login receives a refresh token and a
private key, and an opt-in in the buyer's configuration is one a real configuration
would copy; the loopback redirect is the one exemption. The CLI never takes its issuer
from a registry: a registry's descriptor names the issuers it trusts, but a CLI that
logged in wherever a registry pointed would send its user's sign-in to an issuer a
hostile registry chose, and then sign with a key that issuer wrote back and knows.

Each Arkhai account has exactly one current Ed25519 key, so one account acts on the
same records from the CLI and from any other client of the account service. Until
buyers hold their own keys the account service holds that key, and **writeback** — the
one exchange of the contract no standard defines — delivers it to the CLI
([The account service writes back an account's one key](spec.md#requirement-the-account-service-writes-back-an-accounts-one-key)):
a `GET` with the writeback token and no query, answered `no-store` with exactly the
`arkhai.account-key-writeback.v1` body of the account's subject and private JWK. The
request carries no selector and the answer one key, because the token already names
the account and `cnf.jkt` binds exactly one key; the `format` tag versions the body.
Before writing any profile state, login reconciles the key with the market certificate
it obtained over that verified channel from its own configured issuer: the writeback
`sub` equals the certificate's `sub`, the key's thumbprint its `cnf.jkt`, and on a
repeat login the key's principal the bound profile's primary; a mismatch refuses login,
naming both values, and stores nothing. The CLI reads the certificate's claims without
verifying its signature, since it pins no issuer key and the certificate came over
that channel.

Login writes an account-bound profile and never replaces a key
([Login writes the account key into an account-bound profile](spec.md#requirement-login-writes-the-account-key-into-an-account-bound-profile)):
with no profile bound to the issuer and account it creates one, named by `--profile`
or `account`, and selects it only when none is selected; with an active one bound, it
stores the new refresh token at the same session reference and changes nothing else.
Before creating a profile, and before its name check, login looks for the profile
holding the key — an active profile with the key's principal among its non-retired
principals, the store's own rule ("Local buyer profile boundary" above) — and refuses
when one does, storing nothing and naming the key, that profile and its binding (to
this account at another issuer, to another account, or to none), with the remedy of
retiring it (`market profile retire`) and logging in again: under another name, or
after deleting the retired profile, when the new profile would take its name. The
holder is checked first, so the name check finds a profile under the name only when it
holds another key, refused naming both principals, since a profile's history ties runs
and payer bindings to its principal, or is retired, refused in its own words with the
remedies of another name or deleting it.

A profile's account binding is fixed once bound, so a profile bound to the account
under another issuer is retired, never rebound. Under the configured issuer it can
refresh no certificate and log out only locally, so retiring it gives up only its UUID
and its name, which deleting the retired profile frees; and the CLI cannot tell an
earlier issuer that is gone from a live alias of the same service, between which a
binding moved on each login would flip, dropping its session each time. A retired
profile bound to the account is refused at both binding lookups, never renewed: no
command can use a retired profile, retirement is final, and creation's binding check
counts retired profiles, so deleting it is the way back. A failure after either secret
is stored deletes only what the store, read again after the failure, does not name
("Local buyer profile boundary" above).

A login refused after sign-in revokes the session it obtained (RFC 7009), best effort,
as logout does: a refresh token left live fetches the account's key by writeback until
it lapses, and a buyer working through a refusal's remedy logs in more than once. Login
holds the newest refresh token — the sign-in's, then the writeback refresh's rotated
one as soon as the refresh answers, a refused answer's included, which the client
raises as `RefreshAnswerRefused` carrying it — since a service may answer a superseded
token's revocation `200` without ending the session. The refusals revoked on are the
failures the CLI's account handler reports (`ACCOUNT_FAILURES`: `AccountLoginError`,
`ProfileServiceError`, `ProfileStoreError` and `CredentialProviderError`), each raised
before the write it refuses takes effect, so a refused login has kept no session. A
failure whose write may have taken effect — an `OSError` after a rename, or a keyring
write whose read-back fails ("Local buyer profile boundary" above) — is untyped and
revokes nothing, nor does an interrupt. The refusal says the session was revoked, or,
when the revocation fails, names the issuer and the failure and says the session is not
kept on this machine and lapses at the account service; the refusal and its exit status
stay its own. The refusals' wording is `_held_key_refusal`, `_refuse_retired` and
`_LoginRefusal` in `core_buyer.account_login`.

Once the session is stored, login caches the sign-in
grant's market certificate in the profile's certificate cache ("Account certificates"
below), holding the profile's session lock, which a first login takes before it
publishes the profile, so no command that finds the new profile can refresh and cache a
newer certificate before login caches its own. The write is best effort: a login whose
cache write fails still succeeds, and a later command obtains a certificate from the
stored session. The certificate never reaches the CLI's output or the profile's
metadata. `market logout` revokes the refresh token at the
issuer first (RFC 7009) and, once the issuer answers `200`, nulls the session in the
store and then deletes the cached certificate and the token, so a deletion that fails
leaves an unreferenced secret rather than a profile naming a deleted one; a failed
revocation changes nothing and names both remedies, running it again — revoking is
safe to repeat — or `market logout --local`, which makes the same deletion without
revoking and warns that the issuer has not confirmed it. A deletion that fails leaves
the refresh token stored with no command to delete it, an unowned gap recorded in the
[change index](../../changes/README.md). `market profile rotate` refuses an
account-bound profile, which would move it to a key no certificate binds.

The account's other clients sign with that one key without holding it. The hosted web
client signs a person's version 3 requests through the account service's custody; it
obtains no account certificate, so its requests carry no `Market-Account` and are
admitted under their principal alone. That its requests verify under the principal the
CLI's written-back key holds, for the account the CLI's certificate names, is an
observation of the account login's live verification
([`TESTING.md`, "Live verification"](../../../docs/development/TESTING.md#live-verification)).

The account service is relied on to keep each account's one key in custody it can
destroy per key, recording which keys it has held; to bind in a certificate only the
key that belongs to the account it names; to sign certificates only with the keys
registries pin; to deliver an account's key only to that account's own login; and to
serve its metadata and every endpoint over `https`. It is not relied on for any
authority's decision beyond a certificate's lifetime, nor for any request granted
without an account: if it stops, grants to accounts stop when the caller's cached
certificate expires, and the CLI signs without one. If it lies, it can sign as any
buyer whose key it holds, and until buyers hold their own keys its operators can: that
is the stated limit of this design, an open gap of the
[roadmap](../../../docs/development/ROADMAP.md)'s Goal 9. Signing in again recovers the
key on a new machine. The move to keys each device generates and holds needs nothing
undone: the certificate binds the account from the start, the written-back key is an
ordinary profile key nothing in the CLI ties to the service, the CLI never asks the
service to sign, and the cutover destroys the service's copies, leaving each CLI's copy
its user's own key. Keeping only ciphertext under factors the user holds, a key per
device from the start, remote signing by the service, and bending a standard endpoint
to deliver a private key were each weighed against this and rejected.

## Account certificates

An account certificate is a JWT access token (RFC 9068) the account service issues for
the market's resource, stating that a key belongs to an Arkhai account until an expiry
([An account certificate binds an Ed25519 key to an Arkhai account](spec.md#requirement-an-account-certificate-binds-an-ed25519-key-to-an-arkhai-account)):

```json
{"typ": "at+jwt", "alg": "EdDSA", "kid": "2026-12-a"}
{
  "iss": "https://accounts.example.net",
  "sub": "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
  "aud": "urn:arkhai:market",
  "client_id": "arkhai-market-cli",
  "iat": 1795000000,
  "exp": 1795001800,
  "jti": "01JEXAMPLE7Q8R9S",
  "cnf": {"jkt": "0ZcOCORZNYy-DWpqq30jZyJGHTN0d2HglBV3uiguA4I"}
}
```

`sub` is the account's UUID, and `cnf.jkt` (RFC 7800) the RFC 7638 thumbprint of the
key's JWK, `{"crv":"Ed25519","kty":"OKP","x":<the principal's identifier>}`, which the
identity kit derives from an Ed25519 principal, whose identifier is already the key's
unpadded base64url; an EIP-191 principal is an address, from which no thumbprint can
be derived, so it is never bound. Refresh is the standard refresh token grant. Once
devices hold their own keys, a device proves possession at the token endpoint with
DPoP and the service binds that key instead, and nothing an authority checks changes.
The certificate states no roles: it is a fact about the signer, and claims it does not
need — roles, an organization — would be additions a verifier ignores until it reads
them. One audience serves the whole market rather than one per authority, since the
key binding and the signed `Market-Audience` already stop anyone but the key holder
reusing a certificate elsewhere.

`market_identity.accounts` holds the verifier: `account_thumbprint`, `AccountIssuer`
(an `https` issuer, its audience, its Ed25519 JWKs each with a `kid`, and its
`max_lifetime_seconds`), `AccountView` (issuer, subject, principal and expiry) and
`verify_account_certificate(token, *, principal, issuers, now)`. It accepts a
certificate only when its `typ` is `at+jwt`, its `alg` `EdDSA`, its issuer one it
trusts, its signature valid under one of that issuer's pinned keys, its `aud` the
issuer's audience, its `exp` such that `now < exp <= now + max_lifetime_seconds` with
no leeway, its `iat` and `sub` present, and its `cnf.jkt` the thumbprint of the
request's signing principal, and it refuses with the first check that fails, in this
order:

| `check` | When |
|---|---|
| `malformed` | Not a compact JWS, another `typ` or `alg`, or a required claim missing or mistyped |
| `principal_scheme` | The signer's principal is not Ed25519 |
| `issuer_not_trusted` | The issuer is not among the authority's, which an authority trusting none answers to every certificate |
| `signature` | No pinned key of the issuer verifies it, a missing or unknown `kid` included |
| `audience` | `aud` is not the issuer's configured audience |
| `expired` | `exp` is at or before the authority's instant |
| `lifetime` | `exp` is later than the authority's instant plus `max_lifetime_seconds` |
| `not_bound` | `cnf.jkt` is not the thumbprint of the signing principal |

The admission core answers a refusal with a signed 401 whose body names the check,
`{"code": "account_certificate_refused", "check": "expired"}`, disclosing the
authority's expectation and never a secret. `joserfc` checks the signature and derives
the thumbprint; the claims are read by hand, since that order and a bound from the
verifier's instant are not what the library's claims registry checks. `joserfc` warns
that RFC 9864 deprecates `EdDSA`; the contract fixes `EdDSA` with Ed25519-only pinned
keys, so the curve ambiguity that deprecation retires cannot arise, and the module
installs one process-wide filter for exactly that warning.

`iat` is required, as RFC 9068 requires it, but not compared: a bound on `exp` from the
verifier's instant needs no tolerance, while a check of `iat` would refuse every fresh
certificate from an issuer whose clock runs ahead, and bounding `exp - iat` would pass
a certificate dated in the future for as long as its issuer liked. The account service
issues certificates for 30 minutes, which bounds how long a revoked account can still
be granted anything. An authority checks `exp` against its own time source with no
leeway, since the party that depends on two clocks agreeing covers their difference
([`adversarial-design.md`, "Where two clocks must agree, the party that depends on it covers the difference"](../../../docs/guidance/engineering/adversarial-design.md#where-two-clocks-must-agree-the-party-that-depends-on-it-covers-the-difference)),
and refuses an `exp` more than its issuer's `max_lifetime_seconds` — 3600 when unstated
— after its instant, since the delay before a revocation takes effect is a cost the
authority bears. The bound is at least 2100: the 30-minute issuance plus the market's
default 300-second request skew for an issuer whose clock runs ahead; a lower bound
would refuse every fresh certificate while the descriptor still listed the issuer. The
bound cannot bring a revocation in sooner than issuance does; it is a ceiling against
an issuer, or a stolen issuer key, minting longer certificates, and a tighter cap is
shorter issuance, designed with the CLI's refresh margin.

The CLI attaches its certificate wherever a registry trusts its issuer
([The CLI attaches its certificate wherever a registry trusts its issuer](spec.md#requirement-the-cli-attaches-its-certificate-wherever-a-registry-trusts-its-issuer)).
Each `market` command installs a fresh `RegistryAttachment`
(`core_buyer.account_certificates`), as it installs its time source, and puts the
previous one back when the command ends, since every domain's buyer commands reach
registries through the orchestrator without knowing of accounts. At a command's first
registry client it resolves the selected profile's certificate source; it reads each
registry's descriptor once, by a public read of its own, before the first signed
request there, carries nothing across commands — a copy of the authority's statement
decides nothing
([`adversarial-design.md`, "A copy of another party's rule only avoids a refusal"](../../../docs/guidance/engineering/adversarial-design.md#a-copy-of-another-partys-rule-only-avoids-a-refusal))
— and gives the registry client the source only where the profile is account-bound and
the descriptor's `accountIssuers` lists its issuer; an unreadable descriptor lists
nothing. No other authority publishes a descriptor, so none receives a certificate.
The source, `AccountCertificateSource`, implements the registry client's
`CertificateSource`: asked before every signed request, an exact retry's included, it
answers the certificate cached owner-only at
`$XDG_STATE_HOME/arkhai/buyer/certificates/<profile UUID>.jwt` while at least twice
the request skew — 600 seconds at the default — remains before its `exp`, so a first
attempt signed late in its window still arrives before the certificate expires, and
otherwise refreshes it through the profile's session, keeping a rotated refresh token.
It reads the cache only while the profile has a session.

The account service rotates the refresh token on every refresh and detects its reuse
([The account service rotates refresh tokens and the CLI keeps the newest](spec.md#requirement-the-account-service-rotates-refresh-tokens-and-the-cli-keeps-the-newest);
RFC 9700's rotation for a public client): a refresh's answer carries a new refresh token
beside the certificate, and a token a newer one superseded is refused `invalid_grant` at
any time. Presented past a reuse grace the service fixes, which runs from the refresh
that superseded it, a superseded token revokes the session's refresh token and every
access token the service checks itself, the writeback token among them (RFC 9700
§4.14.2); within the grace the service may take the reuse for a benign race and revoke
nothing, as the hosted account service does. A certificate the session already issued
lives to its `exp`, since a verifier checks it offline and consults no revocation, so
reuse detection ends the session, not the certificates it issued, which live at most 30
minutes. The contract fixes no grace: its length is the service's.

The CLI serializes its refreshes per profile, since two `market` processes refreshing
at once would otherwise present one token, and the refused one would send without a
certificate and tell a buyer whose session is live to run `market login`. The source
takes an exclusive `flock` on the profile's session lock, an owner-only regular file,
`.<profile UUID>.session.lock`, beside the profile store in an owner-controlled
directory. It is not the store's own lock, so a refresh holding it never blocks another
profile's work or the store's commits. Holding it, the source reads the session and the
certificate cache again, answers a certificate another process cached meanwhile while
the refresh margin remains, and otherwise refreshes with the token it read under the
lock and stores the rotated token and the certificate before releasing it. Login's
writeback refresh, a repeat login's renewal, logout and account deletion hold the same
lock across their session mutation. When the token a refresh returned cannot be stored,
the command still sends the certificate that refresh returned and warns, naming the
issuer, that the refreshed session was not kept and `market login` is needed: the only
copy of the current token is the process's, and the superseded token left in the store
is refused at the next refresh.

Attachment is best effort. When the source cannot obtain a fresh certificate — the
issuer unreachable, the refresh token expired or revoked, no session, or `[Account]`
naming another issuer — it answers `NoCertificate` with the reason, the request is
signed without `Market-Account`, and the CLI warns once per command naming the issuer,
the reason and `market login`, asking the issuer nothing more within the command. The
request then authenticates as its principal alone and the route's policy decides: a
read proceeds, and a gated write needing a grant is refused `admission_required`,
which the registry client raises as `AdmissionRequiredError` with the route's
`accepts`, whether a certificate was sent and the source's reason, and the CLI words
from that with the issuer and the remedy, never reading the client's internals. The
account service's silence is read as neither a grant nor a refusal; the CLI only
proves less of who it is
([`adversarial-design.md`, "An authority that cannot be reached has said nothing"](../../../docs/guidance/engineering/adversarial-design.md#an-authority-that-cannot-be-reached-has-said-nothing)),
and work needing no account does not wait on that service. A refused write's outcome
is recorded under its request ID, so a replacement goes under a new one. Leaving the
certificate out costs only the sender, but for one case: a banned account could
present as its bare principal, and since each account holds exactly one key, a deny of
the account denies that principal too. The client neither fails every request when
no certificate can be had, nor fails only the operations it marks as granted to
accounts, nor attaches a certificate only on such operations: the first would stop
reads with the account service, and the others would put a copy of each authority's
route policy in the client or make authenticating who signed route-specific.

## Protocol ownership

Marketplace requests and payments-service calls have distinct authentication contracts. The marketplace uses the selected profile signer; Arkhai payment calls use the owner's WorkOS API key. Receipt verification uses the service's Ed25519 identity and `arkhai.payments.receipt.v1` framing through the identity kit. An Arkhai account's UUID is an explicit payment resource there, and an account certificate's `sub` here; it is never a marketplace principal or a profile credential, and a certificate binds a principal to it.

Account login and account authentication use published standards wherever one exists:
the OAuth grants and metadata (RFC 6749, 7636, 8252, 8628, 8707, 7009, 8414) and bearer
use (RFC 6750); the JWT access token (RFC 9068), its `cnf` claim (RFC 7800), and JWKs
with their thumbprints (RFC 7517, 8037, 7638); and HTTP Message Signatures (RFC 9421).
Three surfaces are the market's own: the writeback exchange, `Market-Account` and its
covered position, and the refusal codes `account_certificate_refused` and the
registry's `admission_required`. Every standard part runs on an existing library —
Authlib for the OAuth client, `joserfc` for EdDSA, JWK thumbprints and the JWS — and
nothing is a cryptographic construction of the market's own; the account service has
no issuance protocol of its own, since the double and the hosted service would share
one as the market's invention.

## Related contracts

- [Market composition](../market-composition/spec.md)
- [Registry discovery](../registry-discovery/spec.md)
- [Negotiation protocol](../negotiation-protocol/spec.md)
- [Storefront publication](../storefront-publication/spec.md)
- [Settlement servicing](../settlement-servicing/spec.md)
- [Deployment and state](../deployment-state/spec.md)
