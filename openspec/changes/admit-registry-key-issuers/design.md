# Design: admit-registry-key-issuers

## Context

A storefront connection service sets up a seller's storefront on registries it does
not operate, and needs a dedicated write key on each. The only way a registry mints or
revokes a key today is its administrator key, `REGISTRY_ADMIN_API_KEY`, checked by
`require_admin_api_key` on every `/admin` route
(`core/registry/src/core_registry/api/admin_routes.py`); those routes carry the
admission core's unauthenticated mark (`core/registry/src/core_registry/main.py`) and
answer unsigned. A service holding that key would hold every administrator power of
every registry it serves.

`recover-registry-key-issuance`, the producer this change builds on, adds the
recovery operations behind the administrator key: an idempotent issuance
`PUT /admin/api-keys/issuances/{issuance_id}`, its withdrawal `DELETE` on the same
path, and a conditional exact-key `DELETE /admin/api-keys/{key_id}`, persisted in
`api_key_issuances` and recorded in versioned contract artifacts. Its design is
settled and its first implementation round is reviewed; its contract artifacts are
its second round, not yet written, and it has not landed on `dev`.

Facts the design rests on:

- The registry's admission core verifies the version 3 request profile, refuses a
  request whose `Market-Audience` does not name the registry's own signing principal
  with a signed `421 audience_mismatch` before admission, and signs every answer to a
  request carrying a request identity
  (`kit/authenticated-requests/src/market_authenticated_requests/core.py`).
- Its trust admits every verified principal in every role (`AnyVerifiedPrincipal`,
  `core/registry/src/core_registry/api/admission.py`); the core asks the trust per
  role, and the provisioning site's per-role pinned sets
  (`resolve_trusted_principals`, `kit/site/src/market_site/identity.py`) are the
  precedent for a pinned role.
- The identity specification requires authorization to resolve a principal to a
  stable subject and an explicit role, a valid credential never granting an
  unassigned role, and a change of credential never changing the subject, its
  ownership history or its durable operation identities
  ([marketplace identity](../../specs/marketplace-identity/spec.md)).
- A route resolves an exact retry by `RERUN`, dispatching the handler again and
  recording no body, or `RECORDED`, keeping the answer in the replay store
  (`kit/identity/src/market_identity/exact_retry.py`); an exact duplicate in flight
  is answered by the core's `409 request_in_progress`.
- The producer's issuance namespace, `api_key_issuances.issuance_id`, is one shared by
  every holder of the administrator key.
- An older registry image refuses at startup a database a later revision wrote
  ([`migrations-at-startup.md`](../../../docs/guidance/repository/migrations-at-startup.md)).
- `marketplace-v0.5.0`, the release the producer's design read as the latest,
  carries none of the producer's forms and none of this change's.

## Goals / Non-Goals

**Goals.** A configured key issuer, signing under the version 3 profile in a role of
its own, issues write-scoped keys under its own issuance ids, withdraws them, and
revokes by exact id only the keys it issued, with the producer's recovery and refusal
semantics, in a namespace no other issuer and no administrator reaches, bounded by a
live-key limit the operator sets; the contract is recorded in versioned artifacts the
connection service pins.

**Non-goals.** No administrator access for an issuer: no manual mint, list, read,
other delete, other scope or administrator issuance. No change to the administrator
routes, their answers, or the keys and issuance rows already stored. No fallback from
an issuer route to the administrator key. No change to any other role's trust, to
write admission or its attribution, or to the served SQLite engine. No signer binding
of keys (`bind-registry-write-keys-to-principals`). No Webapp component, deployment,
live credential or live issuance.

## Decisions

### D1 — The issuer has three signed routes of its own

An issuer calls exactly three operations, each a route admitted through the
registry's admission core under the version 3 profile, resource-bound, its exact
retry `RERUN` (D7):

| Route | Operation | Resource |
|---|---|---|
| `PUT /key-issuer/api-keys/issuances/{issuance_id}` | `api_key.issuance.issue` | the issuance id |
| `DELETE /key-issuer/api-keys/issuances/{issuance_id}` | `api_key.issuance.withdraw` | the issuance id |
| `DELETE /key-issuer/api-keys/{key_id}` | `api_key.revoke` | the key id |

```http
PUT /key-issuer/api-keys/issuances/conn-4b1e9f-r1-01
Content-Type: application/json
Content-Digest: sha-256=:<digest>:
Market-Role: key-issuer
Market-Operation: api_key.issuance.issue
Market-Resource: conn-4b1e9f-r1-01
Market-Audience: ("ed25519:<synthetic registry>")
Market-Request-ID: 01JF6Q0S7Z3K
Market-Request-Origin: <origin>
Signature-Input: sig=(...);created=1766343000;keyid="ed25519:<synthetic issuer>";tag="arkhai.market-request-signature.v3"
Signature: sig=:<signature>:

{"name": "storefront-acme-eu", "scope": "write"}
```

They run on the producer's issuance machinery — its mint, withdrawal, serialization,
pool, busy answers and conditional revoke — parameterized by namespace (D3), never a
second copy of it. The routes never read `Authorization` and no administrator key
opens them; the administrator routes are unchanged and never admit a signed issuer.
A registry built before this change serves no such path, and refuses the request
before any handler runs, so an issuer facing it cannot mint.

Rejected: accepting a signed issuer on the producer's `/admin` paths, which changes
the administrator path, mixes signed and unsigned admission on one path and needs a
precedence rule between two credentials, which is a fallback; an unsigned bearer
credential of a new `issue` scope, which is a second shared secret, unsigned and
replayable, and not the signed principal the owner chose; deferring, which leaves
self-service setup to operators issuing keys by hand.

Decided by the owner as recommended, a technical disposition under the owner's
standing delegation, within the provider design's D3 (b), a narrowly scoped signed
registry issuer principal with no administrator access, which the owner chose
(decided by the owner, relayed by the coordinator).

### D2 — An issuer is a stable subject with pinned principals, in the role `key-issuer`

Each configured issuer has a **subject**, a stable name such as
`storefront-connections`, and one or more pinned principals (D9). The registry's
trust becomes a rule per role: the role `key-issuer` admits only the configured
principals, answering any other with the core's signed `403` "Request principal is
not trusted"; every other role keeps admitting any verified principal, so no
publisher or reader sees a difference. The issuer's routes admit the role
`key-issuer` alone, and no other route admits it.

The subject, never the principal, owns the issuer's issuance records and keys, so a
rotation of the principal keeps both (D11). A subject matches
`^[a-z0-9][a-z0-9-]{0,62}$`, so no subject is the administrator's reserved empty
namespace (D3).

Rejected: keying records by principal, which a rotation would strand, against the
identity specification's stable-subject rule; reusing `seller` or `service`, which
would give an existing role a power it lacks.

### D3 — Every issuer has its own namespace on the producer's issuance record

One forward revision adds a non-null `namespace` column to the producer's
`api_key_issuances` and makes its primary key `(namespace, issuance_id)`; `key_id`
stays unique. Every row the producer wrote, and every row its administrator routes
write, is in the reserved namespace `''`; an issuer's rows are in its subject. The
namespace comes from the authenticated subject, never from the request, so an issuer
cannot name another's ids, and the same issuance id in two namespaces is two
independent issuances. The administrator routes pass `''` and answer exactly as
before.

The revision also creates the durable issuer identity record (D11):
`api_key_issuers` (`subject` primary key, `created_at`) and
`api_key_issuer_principals` (`principal` primary key, `subject` referencing
`api_key_issuers`, `first_admitted_at`). On SQLite it rebuilds the issuance table in
batch mode; existing rows need no backfill but the column's default. Its downgrade
refuses, naming the backup to restore, as the producer's revision does: dropping the
namespace would merge namespaces and let one issuer's id answer for another's.

Rejected: a separate issuance table for issuers, which is a second record and a
second serialization path for the same semantics; encoding the subject into the
producer's `issuance_id` (`<subject>/<id>`), which encodes identity in a string and
widens the column.

### D4 — An issuer revokes only a key its own namespace minted; any other is unknown to it

`DELETE /key-issuer/api-keys/{key_id}` revokes a key only when an issuance row in the
issuer's namespace names it, through the producer's conditional revoke, so its first
revocation time is kept. Any other key id — one minted manually, the bootstrap seed,
an administrator issuance's, another issuer's, or none — is answered `404`, the same
answer after the same one query as an unknown id, changing nothing. An issuer thus
learns nothing of a key outside its namespace, nor of another namespace's issuance
ids or their outcomes.

Rejected: a `403` for a key the issuer does not own, which confirms the key exists.

### D5 — An issuer mints write-scoped keys only

The issuer's request model is the producer's strict model — `name` of 1 to 128
characters after stripping, unknown fields forbidden — with `scope` required and
narrowed to `"write"`. Any other scope, `read` included, is refused `422` before any
database work, as any malformed request is.

### D6 — The signed audience is the expected authority

An issuer's request states the registry it is meant for in `Market-Audience`, which
its signature covers; a registry of another authority refuses it with the signed
`421 audience_mismatch` before admission, reading and writing nothing. Every answer
is signed by the registry under the version 3 response profile, and carries the
producer's `registry_authority` where its body does (D8); the issuer verifies the
signature against the registry principal it bound from the verified descriptor
before using any key or key id an answer returns. The issuer routes take no
`Expected-Registry-Authority` header; the producer's routes keep theirs.

Rejected: also requiring the header, which is redundant with the signed audience and
gives one request two statements of its authority that could disagree.

### D7 — A retry resolves from the issuance record, never from a recorded body

All three operations declare `ExactRetry.RERUN`, so the replay store records no
answer and never holds a secret. An exact retry under the same request id re-runs
the handler, which answers from the issuance record: the `201` carrying the secret
answers only the request that minted, and every repeat answers the `200` receipt,
whose type has no secret field. A new request id under the same issuance id resolves
the same way, as the record holds permanently. An exact duplicate in flight is
answered by the core's `409 request_in_progress`, an uncertain outcome its caller
repeats. The producer's caller rules R1 to R4 hold for an issuer; R5's binding is to
the registry's verified descriptor and principal, which become the request's
audience (D6).

Rejected: `RECORDED`, which would keep the one-time secret in the replay store,
against hash-only storage.

### D8 — The answers and refusals are the producer's, signed

The issuance's `201` `IssuedApiKey`, its `200` `ApiKeyIssuanceReceipt`, the
withdrawal's `200`, and the revoke's bodyless `204` or its `404`, have exactly the
producer's version 1 bodies, `registry_authority` included and no issuer field, and
are signed. The refusals are, in the order a request meets them:

1. the core's signed refusals of admission: `401` for a failed signature, `421
   audience_mismatch`, `403` for a role or principal not admitted, `409
   request_in_progress`, `503 admission_unavailable`;
2. `422` for a malformed issuance id, key id or body, scope included (D5);
3. `403 issuer_identity_conflict` for an identity D11 refuses;
4. the producer's `409 issuance_conflict` and `409 issuance_withdrawn` within the
   issuer's namespace, after an exact repeat is recognised;
5. `409 issuer_key_limit` for a first issuance beyond the bound (D12);
6. the producer's `503 issuance_busy` and `503 revocation_busy` with `Retry-After`,
   uncertain outcomes repeated as the same request.

The producer's `412 authority_mismatch` has no place here (D6). A consumer branches
on the status and `code`, never on `detail`.

### D9 — `REGISTRY_KEY_ISSUERS` pins the issuers, and is empty by default

The registry reads `REGISTRY_KEY_ISSUERS` as a JSON list, public configuration
carried in its profile and chart values, never in a Secret, as
`REGISTRY_ACCOUNT_ISSUERS` is:

```json
[{"subject": "storefront-connections",
  "principals": ["ed25519:<synthetic issuer>"],
  "max_live_keys": 200}]
```

Absent or empty, no issuer is admitted and every issuer route refuses every signer.
Startup refuses, naming the entry, a malformed entry or unknown member, a subject
not matching D2's pattern, a duplicate subject, an empty or malformed principal
list, a principal under two subjects, and a missing `max_live_keys` or one that is
not an integer of at least 1. The configuration grants nothing beyond the three
operations, and the number in it is the operator's.

### D10 — The administrator surface is unchanged

The manual mint, the list, the administrator issuance routes and the exact-key
revoke answer as they do, in the reserved namespace. The administrator list shows
the keys an issuer minted, and the administrator may revoke them, as it may any key:
that is the operator's existing power, and the remedy for an issuer that is lost or
removed. Nothing on the administrator surface reads or writes an issuer's namespace
or identity record.

### D11 — An issuer's identity holds through rotation, removal and name reuse

The registry records, in the same transaction as each issuer operation's effect,
the subject and the principal that signed it (D3's identity record), and judges
each issuer request against it before any other judgement of the handler:

- a principal recorded under one subject is never admitted under another, whatever
  the configuration says, so a principal moved to another subject reaches none of
  either's records;
- a subject with recorded principals is admitted only while at least one of them is
  still configured for it; a subject name reused with only principals it never
  recorded is refused, so a new party given a former issuer's name reaches none of
  its records.

Both refusals are `403 issuer_identity_conflict`, writing nothing. A rotation is done
in two configuration steps — the new principal pinned beside the old, then the old
removed — and the new principal is recorded at its first operation while the old is
still configured. A subject whose every recorded principal is lost cannot be
resumed: the operator configures a new subject and retires the old one's keys
through the administrator routes. A refusal transaction records nothing.

Removing a subject from the configuration refuses its later requests and revokes
nothing; its keys stay usable until the operator revokes them, and its records stay,
so a later configuration with one of its recorded principals resumes them.
Rejected: revoking an issuer's keys on its removal, a new effect of configuration
the owner has not approved; trusting the configuration alone, which lets a reused
name or a moved principal take over another issuer's ids and keys.

### D12 — Each issuer's live keys are bounded by the operator's number

A first issuance that would leave the issuer's namespace holding more unrevoked keys
than its `max_live_keys` is refused `409 issuer_key_limit` and writes nothing; its
issuance id stays unbound, so a later request under it may mint once the issuer is
below the bound. The bound is judged only for a first issuance: an exact repeat of an
issuance that minted is recognised first and answers its receipt, a withdrawal never
mints and is never refused for the bound, and a revoke frees a place, so a lost
secret is retired and replaced under a new id without exceeding the bound. Revoked
keys do not count. Lowering the bound below the live count refuses new issuances
until revocations bring the count under it, and touches no existing key.

The count and the insert serialize per issuer: on SQLite the producer's bounded
`BEGIN IMMEDIATE` already serializes every writer; on PostgreSQL the transaction
locks the issuer's `api_key_issuers` row (`SELECT … FOR UPDATE`) before it counts, so
two concurrent first issuances under different ids at one place below the bound mint
one key and refuse the other. A lock wait beyond its bound is the producer's `503
issuance_busy`.

Rejected: no bound, which lets a compromised issuer flood a gated registry with
write keys only the operator could retire; a default number built into the registry,
which would be policy the owner has not set.

### D13 — The issuer contract is recorded in versioned artifacts

The registry package carries, under `core_registry/contract_data/`,
`api-key-issuer.v1.openapi.json`, the three operations' OpenAPI with `info.version`
`"1"`, their version 3 signed security, bodies and every refusal of D8, and
`api-key-issuer.v1.cases.json`, recorded cases a consumer replays, its signer, the
registry's principal and the issuer's principals as named bindings, never recorded,
the secret checked by pattern and never recorded; and it declares the version it
serves in the producer's served-version declaration, in the form that declaration's
reviewed publication gives it. A registry integration test on both dialects fails
when the served application's OpenAPI for these operations differs from the
committed document, and replays every case over HTTP.

The cases are: first issue; exact replay under the same request id and under a new
one; a lost response; a conflict; withdrawn absence; minted then withdrawn; a `read`
scope refused `422`; a principal not admitted refused `403`; another registry's
audience refused `421`; one issuance id under two issuers, independent; an issuer
revoking a manual key, an administrator issuance's key and another issuer's key,
each `404` as an unknown id; a moved principal and a reused subject refused `403
issuer_identity_conflict`; `issuer_key_limit`, and a repeat at the bound answering
its receipt; a revoke and its repeat keeping the first `revoked_at`; and a key
retired and replaced at the bound. Versioning follows the producer's: a breaking
version adds its files and its own path beside v1. The artifacts are written only
from the producer's reviewed publication.

### D14 — The issuer's log lines are the producer's, naming the subject

The issuer operations log the producer's `[API_KEY]` lines on its logger, each with
`issuer=<subject>`, and an identity refusal as `[API_KEY] issuer refused issuer=…
reason=identity_conflict` and the bound's as `reason=key_limit`, never a secret or
hash. Write attribution is unchanged: a key an issuer minted is attributed by its id
and name, as any key is.

### D15 — Planning waits for the producer's reviewed publication on `dev`

This design goes to its design review now. Planning does not start until
`recover-registry-key-issuance` has landed on `dev`, its contract artifacts reviewed,
and `dev` has been merged into this change; then the index row records
`` `recover-registry-key-issuance` (planning) `` in `Depends on`, which this branch's
index cannot name until the producer's row reaches it. Until then the gate is stated
in the row's Notes and here. No operation is implemented against an unreviewed
publication, and the live registry prerequisite stays gated.

Rejected: planning now against files only the producer's branch holds, which may
still change in its second round; ending the design blocked without its review.

### D16 — Implementation cadence: two rounds

The change's implementation cadence is two rounds, one session each, then closeout.

- **Round 1 — the authorization.** The role and its per-role trust,
  `REGISTRY_KEY_ISSUERS` and its startup refusals, the revision of D3, the three
  signed routes on the producer's machinery parameterized by namespace, the identity
  record and its refusals, the ownership `404`, the bound and its serialization, the
  logging, and the integration and race tests on SQLite and PostgreSQL.
- **Round 2 — the frozen contract.** The issuer contract artifacts and their
  served-version entry, the drift and replay test, and the documentation: registry
  discovery's architecture and configuration reference, marketplace identity's
  roles, and the operator handbook.

The authorization semantics get an independent review before the artifacts freeze
them for the connection service.

### Test levels and evidence

Provisionally, as [`test-levels.md`](../../../docs/guidance/engineering/test-levels.md)
gives them: unit tests of the configuration's refusals and the trust rule; registry
integration tests over HTTP on SQLite and PostgreSQL of every operation, refusal,
isolation case and the migration of the producer's rows into the reserved namespace;
race tests on both engines, as
[`concurrency-tests.md`](../../../docs/guidance/engineering/concurrency-tests.md)
says, of two first issuances at one place below the bound, an issuance against a
concurrent revoke at the bound, and the producer's concurrent issuance and revoke
under an issuer's namespace; and the contract replay. Planning and review confirm or
move them.

## Risks / Trade-offs

- An issuer's keys outlive its removal from configuration until the operator revokes
  them (D11); revocation on removal is not approved.
- A subject whose every recorded principal is lost is retired, not resumed (D11).
- Mixed versions. `marketplace-v0.5.0` holds neither table, and an older image refuses
  at startup a database this revision wrote. If the producer is released before this
  change, a replica of that release still running while the revision applies reads
  issuance rows by id alone; the operator handbook has every such replica stopped
  before any issuer is configured, and no issuer row exists before then.
- The connection service relies on the registry for exactly the three operations,
  the isolation of its namespace, the bound and the signed answers; its approval to
  create a key and the custody of the keys it receives stay its own.

## Migration Plan

Upgrade applies the one revision at startup's migration step after the producer's;
existing keys and issuances keep their meaning in the reserved namespace, and no
issuer is admitted until `REGISTRY_KEY_ISSUERS` names one. Rollback restores the
pre-upgrade backup (D3).

## Open Questions

None.
