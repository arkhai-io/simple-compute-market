# Design: recover-registry-key-issuance

## Context

A registry mints a key through `POST /admin/api-keys`
(`core/registry/src/core_registry/api/admin_routes.py`). `mint_api_key`
(`core/registry/src/core_registry/api/api_key_auth.py`) generates a secret, stores
only its SHA-256 hash with a name, a scope and a creation time, commits, and returns
the secret once, in the route's 201. Nothing records who asked or why, and `name` has
no unique constraint (`core/registry/src/core_registry/db/models.py`, `ApiKey`).

An automated caller setting up a storefront that loses that 201 has no safe way on:
listing the keys after a timeout cannot rule out a mint still in flight, cannot even
tell which row is its own, and minting again can leave two usable write keys. The
engineering guidance prescribes the remedy
([`adversarial-design.md`, "A retry is the same request"](../../../docs/guidance/engineering/adversarial-design.md#a-retry-is-the-same-request);
["An unknown outcome is neither success nor failure"](../../../docs/guidance/engineering/adversarial-design.md#an-unknown-outcome-is-neither-success-nor-failure);
[`implementation.md`, "Idempotent operations"](../../../docs/guidance/engineering/implementation.md#idempotent-operations)),
and the registry already applies it to publisher rotation, whose nonce and intent
hash answer an exact repeat from the applied rotation and refuse a changed intent with
409 (`core/registry/src/core_registry/api/publisher_routes.py`).

Facts the design rests on:

- Every `/admin` route is authenticated by one shared bearer secret,
  `REGISTRY_ADMIN_API_KEY` (`require_admin_api_key`), and answered unsigned. The
  routes carry the admission core's unauthenticated mark (`core_registry.main`), and
  have no caller to attribute
  ([registry discovery, "Attribution in the logs"](../../specs/registry-discovery/architecture.md#attribution-in-the-logs)).
  An identity on these routes is therefore scoped to one registry's records, shared
  by every holder of the administrator key, and a receipt cannot be signed without
  going beyond that authorization.
- No requirement of `registry-discovery` states the key routes — minting, listing,
  revoking, hash-only storage, the one-time secret — although the specification
  states the other `/admin` routes. Preserving them needs a requirement that states
  them.
- A path the registry serves no route for is refused before any handler runs: a 404,
  or the admission core's signed `operation_not_served` refusal where the request
  states a request identity
  ([marketplace identity, "Every authority authenticates …"](../../specs/marketplace-identity/spec.md)).
- The release record's latest tag is `marketplace-v0.5.0`
  (`git log --tags --no-walk`). It ships the manual route and the `api_keys` table as
  they are on `dev`; no release has carried any form this change adds.
- The registry's integration suite runs each test on SQLite and on PostgreSQL, the
  latter through `make test-registry-postgres`, which cannot pass on a skip
  (`core/registry/tests/integration/conftest.py`).

One limit stands whatever the design: while only the hash is stored and the secret is
handed over once, a secret whose reply was lost is gone. Recovery gives the caller the
exact key id to retire, never the secret.

## Goals / Non-Goals

**Goals.** A caller that names its issuance resolves a lost, failed or concurrent
attempt to the one key it minted, without a second usable key; a caller that may no
longer complete an issuance closes it decisively without minting; the registry's
key routes are specified, the existing ones as they are; the contract is recorded in
versioned artifacts an external HTTP consumer pins.

**Non-goals.** No change to the manual `POST /admin/api-keys`, the list, the revoke
route, scopes, hashing, the bootstrap seed, write admission or its attribution; no
signer binding (`bind-registry-write-keys-to-principals`); no new authorization on
the administrator routes; no registry-client call; no deployment.

## Decisions

### D1 — An issuance has its own idempotent route, beside the untouched manual route

A caller mints under an identity of its choosing, its **issuance id**, through
`PUT /admin/api-keys/issuances/{issuance_id}` with the body `{"name", "scope"}`,
behind the same `require_admin_api_key` dependency as every key route. The manual
`POST /admin/api-keys` is left byte for byte as it is, and the tools using it are
unchanged. The new routes never answer 404 themselves, so a 404 means only that the
registry serves no issuance.

A distinct route is the one form an older registry refuses before any handler runs,
so a caller facing `marketplace-v0.5.0` cannot silently mint an unprotected key: the
same identity carried as a body field, or as an `Idempotency-Key` header, is ignored
by that registry, and a retry after a lost reply would mint a second key whose
predecessor the caller could never name. The header was also rejected because its
IETF draft answers an in-flight duplicate with 409, contrary to D5, and because the
repository's own request-identity header carries signed-replay semantics these routes
do not have. Doing nothing, or making `name` unique, was rejected: the first leaves
the defect, the second changes manual issuance and breaks deployments holding
duplicate names.

The public term is **issuance id**: "operation" already names a signed request's
`Market-Operation` and the `operation` field of the registry's `[WRITE]` lines.

The caller's rules the registry's behaviour is built for:

- **R1.** A caller whose issuance outcome is uncertain resolves it only under the same
  issuance id, never by falling back to the manual route.
- **R2.** A repeat is bound to the exact issuance id and to its normalized input; other
  input under the same id is a conflict (D6).
- **R3.** A repeat returns non-secret recovery evidence only (D2).
- **R4.** An exact repeat may resolve an issuance only while the caller still holds the
  approval to create that key. Once it lapses, the caller sends no `PUT` that might
  mint, and closes the issuance by withdrawal (D13). A late error or an absent answer
  never justifies another issuance.

The registry cannot see a caller's approval; it states the behaviour that makes R1 to
R4 sufficient, and the rules are stated for callers where the route is documented.

### D2 — A typed 201 carries the secret once; a repeat answers a typed receipt with no secret field

The request that mints answers `201` with `IssuedApiKey`, the only answer that ever
carries `key`. Every repeat answers `200` with `ApiKeyIssuanceReceipt`, a model that
has no secret field:

```http
PUT /admin/api-keys/issuances/setup-7f3c9a2e-01   → 201 Created
{"issuance_id": "setup-7f3c9a2e-01", "id": 42, "name": "storefront-acme-eu", "scope": "write",
 "created_at": "2026-12-17T16:50:02+00:00", "revoked_at": null, "key": "<43 characters>"}

PUT /admin/api-keys/issuances/setup-7f3c9a2e-01   → 200 OK
{"issuance_id": "setup-7f3c9a2e-01", "id": 42, "name": "storefront-acme-eu", "scope": "write",
 "created_at": "2026-12-17T16:50:02+00:00", "revoked_at": "2026-12-17T17:05:11+00:00"}
```

The status says whether the caller holds the only copy of the secret; the receipt
names the exact key to revoke and whether it has been revoked. R3 holds by the type,
not by a value. One model with `key` null on a repeat was rejected: a nullable secret
field in every client invites reading `null` as "no key". A 409 carrying the receipt
was rejected: a repeat of an applied request is answered as applied.

No read route is added. A read answering "no key" cannot rule out a `PUT` in flight,
so it would resolve nothing; while the caller holds approval the repeated `PUT`
resolves an issuance, and once approval lapses the withdrawal does (D13). A read is
added only when another validated reader needs one.

### D3 — The issuance record is its own minimal table

`api_key_issuances` holds `issuance_id` (primary key), `key_id` (nullable, unique,
referencing `api_keys.id`), `created_at`, and `withdrawn_at` (nullable). It holds no
secret, hash or copy of the request. A mint inserts the key row and its issuance row
in one transaction; a withdrawal finding nothing inserts the issuance row with no key.

A repeat's input is compared with the key row's own `name` and `scope`, which no route
changes, so the comparison has one source of truth and no digest. The issuance
request model requires `scope` with no default, requires `name` of 1 to 128
characters after stripping, and forbids unknown fields, so normalized input hides no
default and a field this registry does not know is refused with 422 rather than
ignored.

A column on `api_keys` was rejected, as it cannot hold a withdrawal with no key;
copying the name and scope, or a request digest, onto the issuance row was rejected
as a second source of truth.

### D4 — An issuance id holds permanently

An issuance id stays bound to what it recorded — its key, revoked or not, or its
withdrawal — for the life of the registry's records. Expiry was rejected: an expired
id would let a late `PUT` mint again, which R4 and D13 forbid.

### D5 — Concurrent attempts serialize on the issuance id and resolve to the original

A `PUT` reads the issuance id first and answers from a record it finds. Finding none,
it inserts; a concurrent writer of the same id blocks on the primary key until the
first commits, and on its unique violation rolls back, rereads the committed record
and answers from it: a minted issuance with the same input a 200 receipt, with other
input a 409 `issuance_conflict`, an id withdrawn with no key a 409
`issuance_withdrawn`. A withdrawal serializes the same way. Answering an in-flight
duplicate with 409 was rejected: it turns a concurrent lost reply back into an unknown
outcome.

Proven on PostgreSQL in the checked target, with independent sessions and a test-only
subclass pausing the narrow persistence step after its insert
([`concurrency-tests.md`](../../../docs/guidance/engineering/concurrency-tests.md)):
two `PUT`s of one id, one of them losing its reply; a `PUT` in flight then a
withdrawal; a withdrawal in flight then a `PUT`.

### D6 — Other input under an issuance id is a conflict that writes nothing

A `PUT` whose input differs from the key its id minted answers
`409 {"code": "issuance_conflict", "detail": …, "issuance_id": …}` and writes
nothing. Wire validation (422) comes first, since a malformed request cannot be the
same request; nothing else is judged before the repeat is recognised. The body follows
the administrator routes' `{"code", "detail"}` refusals; the refusal follows the
rotation nonce's.

### D7 — An issuance id is a bounded, path-safe token compared exactly

An issuance id matches `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`, as the payments kit's
nonce does within the 128-character bound of the identity kit's request ids; any
other is refused with 422 before any database work. It is compared exactly, case
included. The route says that every holder of the administrator key shares one
namespace, so a caller's ids must be unguessable and its own.

### D8 — One forward revision; rollback restores a backup

One Alembic revision creates `api_key_issuances`. Existing keys, manual and bootstrap
ones included, have no issuance record and need no backfill. Its downgrade refuses,
naming the backup to restore, as every registry revision since the RFQ schema does:
dropping the table would let a withdrawn id mint again. No compatibility path is owed:
`marketplace-v0.5.0` carried none of these forms. Whichever of this change and
`bind-registry-write-keys-to-principals` lands second re-points its revision's
`down_revision`.

### D9 — The issuance routes log on the key lines' logger

On `core_registry.api.api_key_auth`, at INFO, never a secret or hash: a mint through
the issuance route logs `[API_KEY] minted key id=… name=… scope=… issuance=…`; a
repeat `[API_KEY] issuance repeated issuance=… key id=…`; a withdrawal
`[API_KEY] issuance withdrawn issuance=… key id=…` or `key none`; a refusal
`[API_KEY] issuance refused issuance=… reason=conflict` or `reason=withdrawn`. The
manual route's line is unchanged, and nothing is logged on `core_registry.writes`,
since the administrator routes have no caller to attribute.

### D10 — The producer's HTTP contract alone; no client call

`registry-client` gains no issuance call. The approved consumer is an external HTTP
consumer, not Python, and no Python consumer needs a published client API; the
route's OpenAPI, the specification and the committed artifacts (D14) are its
interface, and the registry's tests drive the routes over HTTP. Typed calls were
rejected for now, as a released package's public surface with no consumer; a change
bringing a Python consumer adds them without changing the contract.

### D11 — A lost secret is retired by its exact key, and replaced under a new issuance id

A caller holding a receipt for a key whose secret it lost revokes it through the
existing `DELETE /admin/api-keys/{id}`, and treats it as retired only on that route's
204 or a later receipt showing `revoked_at`. A replacement is a new issuance under a
new id, sent only while the caller's approval holds. An atomic replace was rejected:
it would give revocation a second path.

### D12 — Signer binding stays its own change

No dependency runs either way. The manual route and signer binding stay separate. If
`bind-registry-write-keys-to-principals` binds a key at issuance, it adds the binding
to the issuance request model explicitly — the model forbids unknown fields, so an
earlier registry refuses it — and its column on `api_keys` joins the compared input.

### D13 — A withdrawal closes an issuance id without minting

`DELETE /admin/api-keys/issuances/{issuance_id}`, behind the same administrator
authorization, closes an issuance id. It never mints and never revokes, and it
serializes against a mint under the same id (D5). Where a key was minted, it answers
the key's exact original metadata and records `withdrawn_at` once, leaving the key as
it is; where none was, it records the id withdrawn with no key, and every later `PUT`
under it answers `409 issuance_withdrawn` and mints nothing. It is idempotent: a
repeat answers the same record. A `PUT` repeating an issuance that minted and was
later withdrawn still answers its 200 receipt, as the repeat is recognised first.

```http
DELETE /admin/api-keys/issuances/setup-7f3c9a2e-01   → 200   (nothing was minted)
{"issuance_id": "setup-7f3c9a2e-01", "withdrawn_at": "2026-12-17T17:20:00+00:00", "key": null}

DELETE /admin/api-keys/issuances/setup-7f3c9a2e-02   → 200   (a key was minted)
{"issuance_id": "setup-7f3c9a2e-02", "withdrawn_at": "2026-12-17T17:20:00+00:00",
 "key": {"id": 43, "name": "storefront-acme-eu", "scope": "write",
         "created_at": "2026-12-17T16:58:40+00:00", "revoked_at": null}}
```

A caller whose approval lapsed thus reaches a certain answer without a `PUT`, and
retires a reported key through the exact-key route (D11). Alternatives rejected:
showing the issuance id in the list, which never decides, since absence may be a
`PUT` in flight, and changes the list; a mint-before deadline in the request, which
still needs a marker written under the id to serialize against a mint already past
its check, and couples the registry to the caller's approval lifetime and clocks;
nothing, which leaves an orphan usable write key possible.

### D14 — The contract is recorded in versioned, synthetic artifacts the registry holds itself to

The registry package carries, under `core_registry/contract_data/`,
`api-key-issuance.v1.openapi.json`, the issuance routes' OpenAPI with `info.version`
`"1"`, and `api-key-issuance.v1.cases.json`, recorded cases of steps a consumer
replays, each a request and either its expected answer or `"response": "lost"`:

```json
{"contract": "api-key-issuance.v1",
 "cases": [
  {"name": "lost_response",
   "steps": [
    {"request": {"method": "PUT", "path": "/admin/api-keys/issuances/case-lost-01",
                 "body": {"name": "storefront-a", "scope": "write"}},
     "response": "lost"},
    {"request": {"method": "PUT", "path": "/admin/api-keys/issuances/case-lost-01",
                 "body": {"name": "storefront-a", "scope": "write"}},
     "expect": {"status": 200, "schema": "ApiKeyIssuanceReceipt",
                "same_key_as_step": 0, "absent": ["key"]}}]}]}
```

The cases are first issue, exact replay, conflict, withdrawn absence, minted then
withdrawn, and lost response; every value in them is synthetic. A registry
integration test, on both dialects, fails when the served application's OpenAPI for
these routes differs from the committed document, and replays every case, checking
generated values by type and pattern, never equality
([`contract-fixtures.md`](../../../docs/guidance/engineering/contract-fixtures.md)).
Concurrent lost replies are D5's PostgreSQL tests, not sequential cases. A breaking
revision adds `v2` beside `v1`; the consumer pins the files by revision and digest.
The precedents are the mediation kit's `contract_data` schema and vectors, shipped in
its package, and the API-credits middleware's recorded `conformance/session.json`,
replayed by implementations in other languages. A top-level `contracts/` directory
was rejected as unprecedented and absent from the wheel and its bill of materials;
an OpenAPI document alone, as leaving the lost-response and withdrawal semantics in
prose.

### D15 — Implementation cadence: two rounds

The change's implementation cadence is two rounds, one session each, then closeout.

- **Round 1 — the issuance semantics.** The revision and model, the issuance and
  withdrawal routes on one mint function, their unauthenticated-route entries, the
  logging, the integration tests on both dialects, and the PostgreSQL race tests of
  D5 in the checked target.
- **Round 2 — the frozen contract.** The `contract_data` OpenAPI document and cases,
  the drift and replay test, and the documentation: registry discovery's architecture,
  marketplace identity's list of unauthenticated routes, and the operator handbook.

The race and authorization semantics get an independent review before the artifacts
freeze them and they are handed to the external consumer. Decided by the owner over a
recommended single round of two sessions.

## Risks / Trade-offs

- A secret whose reply was lost stays lost; the caller retires the key and replaces it
  (D11). This is the price of hash-only storage and the one-time handoff, kept on
  purpose.
- Every holder of the administrator key shares one issuance namespace; a caller
  choosing guessable ids could collide with another's and receive a conflict or a
  withdrawal refusal, never another's secret (D7).
- A caller that ignores R1 or R4 can still mint a second key through the manual
  route; the registry cannot see a caller's approval, so these rules are the
  caller's.

## Migration Plan

Upgrade applies the one revision at startup's migration step; existing keys work
unchanged. Rollback restores the pre-upgrade backup (D8).

## Open Questions

None.
