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
([`adversarial-design.md`, "A retry is the same request"](../../../../docs/guidance/engineering/adversarial-design.md#a-retry-is-the-same-request);
["An unknown outcome is neither success nor failure"](../../../../docs/guidance/engineering/adversarial-design.md#an-unknown-outcome-is-neither-success-nor-failure);
[`implementation.md`, "Idempotent operations"](../../../../docs/guidance/engineering/implementation.md#idempotent-operations)),
and the registry already applies it to publisher rotation, whose nonce and intent
hash answer an exact repeat from the applied rotation and refuse a changed intent with
409 (`core/registry/src/core_registry/api/publisher_routes.py`).

Facts the design rests on:

- Every `/admin` route is authenticated by one shared bearer secret,
  `REGISTRY_ADMIN_API_KEY` (`require_admin_api_key`), and answered unsigned. The
  routes carry the admission core's unauthenticated mark (`core_registry.main`), and
  have no caller to attribute
  ([registry discovery, "Attribution in the logs"](../../../specs/registry-discovery/architecture.md#attribution-in-the-logs)).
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
  ([marketplace identity, "Every authority authenticates …"](../../../specs/marketplace-identity/spec.md)).
- The release record's latest tag is `marketplace-v0.5.0`
  (`git log --tags --no-walk`). It ships the manual route and the `api_keys` table as
  they are on `dev`; no release has carried any form this change adds.
- The registry's integration suite runs each test on SQLite and on PostgreSQL, the
  latter through `make test-registry-postgres`, which cannot pass on a skip
  (`core/registry/tests/integration/conftest.py`). SQLite is the registry chart's
  default database.
- The registry's served SQLite engine shares one connection between every session
  (`StaticPool`, `core_registry.db.database`), and its synchronous handlers run on a
  thread pool, so two requests' transactions can interleave on that connection; the
  replay store takes an engine of its own for that reason (`core_registry.main`).
  The integration suite binds each session its own connection, so it never meets the
  shared one. Publisher rotation serializes on SQLite with `BEGIN IMMEDIATE`
  (`core_registry.api.publisher_routes`).
- `revoke_api_key` reads a key, and sets its revocation time when it finds none, in
  two statements (`core_registry.api.api_key_auth`).
- Every registry serves a signed descriptor naming its authority principal, and
  startup refuses to run without one (`core_registry.main`); its administrator
  routes answer unsigned.
- Publisher rotation compares the authority its request states with the registry's
  own configured authority before it applies or recovers a rotation
  (`core_registry.api.publisher_routes`): the registry already refuses a write meant
  for another authority at the point of effect.

One limit stands whatever the design: while only the hash is stored and the secret is
handed over once, a secret whose reply was lost is gone. Recovery gives the caller the
exact key id to retire, never the secret.

## Goals / Non-Goals

**Goals.** A caller that names its issuance resolves a lost, failed or concurrent
attempt to the one key it minted, without a second usable key; a caller that may no
longer complete an issuance closes it decisively without minting; the registry's
key routes are specified, the existing ones as they are; the contract is recorded in
versioned artifacts an external HTTP consumer pins.

**Non-goals.** No change to the manual `POST /admin/api-keys`, the list, scopes,
hashing, the bootstrap seed, write admission or its attribution; no change to the
revoke route's answers to a request that states no expected authority but the busy
answer of its bounded lock wait (its write becomes conditional on the issuance's
SQLite pool, D11); no change to the served SQLite engine the other routes share (an
unowned gap in the change index); no signer binding
(`bind-registry-write-keys-to-principals`); no new authorization on the
administrator routes; no registry-client call; no deployment and no live issuance.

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
- **R5.** A caller binds each issuance to one registry. Before its first `PUT` under
  an issuance id it reads and verifies the registry's signed descriptor, and
  persists with the issuance id the authority principal the descriptor names, the
  registry's canonical origin, and the credential context it uses — an
  administrator key that registry alone accepts, since no two registries share one.
  Every `PUT`, withdrawal and exact-key revoke for that issuance goes only through
  that bound origin and credential context, follows no redirect, and states the bound
  principal in `Expected-Registry-Authority`, so a registry of another authority
  refuses it before it takes effect. It verifies a typed answer, and that its
  `registry_authority` (D2) equals the bound principal, before using any key it
  returns, and it revokes only a key id taken from such an answer. A registry's
  issuance ids and key ids mean nothing in another: two registries may both hold key
  42 (09 F3).

A recovery request states the registry authority it is meant for, and the registry
refuses it before effect when it is another's (18 F2). The issuance `PUT` and the
withdrawal require the header `Expected-Registry-Authority: <scheme>:<identifier>`; a
request without it is not admitted (422). The exact-key `DELETE /admin/api-keys/{key_id}`
accepts it, R5 requiring the recovery caller to send it, and answers a request without
it as it does today, so the manual tools using the route are unchanged. After the
administrator key is checked and the request admitted, and before any database work,
the registry compares the header with its own authority principal, the one its signed
descriptor names and `registry_authority` answers (D2); a mismatch is refused
`412 {"code": "authority_mismatch", "detail": …, "registry_authority": "<its own>"}`,
reading and writing nothing. The check fails closed: no form of the header but an
exact match proceeds. Publisher rotation's authority check is the precedent; its
field and encoding are not reused.

The descriptor check alone was rejected as the guard: it and the mutation are
separate requests, so a routing change at the bound origin between them sends the
mutation to another registry, and an answer's `registry_authority` reveals that only
after the effect — the revoke's bodyless 204 not at all. Pinning preflight and
mutation to one transport connection was rejected: an L7 proxy or HTTP/2 routes each
request on its own, and the registry cannot prove it. Narrowing R5 to drift detection
guarded only by distinct administrator keys was rejected as a guarantee the registry
cannot enforce; it is kept as R5's credential rule beside the precondition. One limit
stays: a registry built before this change ignores the header, so a `DELETE` misrouted
to such a registry that accepts the same administrator key would revoke there. It
serves no issuance routes, so the `PUT` and the withdrawal are refused there before
any handler runs; R5's credential rule is the exact-key revoke's only guard against it.
A second limit: the registry's authority principal comes from its configured signing
credential, so replacing that credential changes it, and every open issuance's repeat,
withdrawal and authority-stating revoke is then refused `412 authority_mismatch`
naming the new principal. A caller re-verifies the new descriptor before it rebinds an
issuance. An operator replacing the credential has callers withdraw or retire their open
issuances first where it can. The record holds no authority, so an issuance whose 201
was lost is still resolved by its id: once the intended registry is confirmed to be the
same one, with only its credential replaced, a withdrawal by someone authorized to close
the id, stating the verified new principal, names the key it minted, and only that key
is revoked. Nothing repeats the `PUT`, which would mint had the first never arrived.
Searching the list by name and creation time was rejected: names are not unique. The
registry honours no former principal.

The registry cannot see a caller's approval or its configuration; it states the
behaviour that makes R1 to R5 sufficient, and the rules are stated for callers where
the route is documented.

### D2 — A typed 201 carries the secret once; a repeat answers a typed receipt with no secret field

The request that mints answers `201` with `IssuedApiKey`, the only answer that ever
carries `key`. Every repeat answers `200` with `ApiKeyIssuanceReceipt`, a model that
has no secret field:

```http
PUT /admin/api-keys/issuances/setup-7f3c9a2e-01   → 201 Created
{"registry_authority": "ed25519:<synthetic>", "issuance_id": "setup-7f3c9a2e-01", "id": 42,
 "name": "storefront-acme-eu", "scope": "write",
 "created_at": "2026-12-17T16:50:02Z", "revoked_at": null, "key": "<43 characters>"}

PUT /admin/api-keys/issuances/setup-7f3c9a2e-01   → 200 OK
{"registry_authority": "ed25519:<synthetic>", "issuance_id": "setup-7f3c9a2e-01", "id": 42,
 "name": "storefront-acme-eu", "scope": "write",
 "created_at": "2026-12-17T16:50:02Z", "revoked_at": "2026-12-17T17:05:11Z"}
```

The status says whether the caller holds the only copy of the secret; the receipt
names the exact key to revoke and whether it has been revoked. R3 holds by the type,
not by a value.

`registry_authority`, the authority principal the registry's signed descriptor
names, derived from the same configured signer the descriptor is built from, never
configured apart from it, is carried by exactly four answers: the 201, the receipt,
the withdrawal's 200 (D13) and the `412 authority_mismatch` refusal (D1). Every other
answer keeps its shape: the 409 and 503 refusals their `{"code", "detail", …}`
bodies, and the 401 and 422, emitted before any handler runs, the shapes the
administrator dependency and the framework give them (18 F3). The field lets a caller
verify, before using a key id an answer returns, that the answer came from its bound
registry; a refusal returns no key, and the precondition, not the field, refuses a
request meant for another registry before effect (R5). Carrying it on every status
was rejected: it needs handlers of the 401 and 422 that the manual routes share, for
answers that name no key. The administrator routes answer unsigned, so the field
exposes a request that reached the wrong registry, and the signed descriptor is the
proof the caller binds to (R5). Leaving the binding to the caller alone was
rejected: a receipt would then name a key id that means something only inside a
registry nothing in it identifies. A revoke bound to the issuance was rejected as a
second path to revocation (D11) (09 F3). One model with `key` null on a repeat was rejected: a nullable secret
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

### D5 — Concurrent attempts serialize on the issuance id by each engine's own lock, and resolve to the original

A `PUT` reads the issuance id first and answers from a record it finds. Finding none,
it inserts the issuance row, then the key, in one transaction. A concurrent writer of
the same id waits for the first to commit, then answers from the committed record: a
minted issuance with the same input a 200 receipt, with other input a 409
`issuance_conflict`, an id withdrawn with no key a 409 `issuance_withdrawn`. A
withdrawal serializes the same way. Each engine serializes with the lock it supports
(09 F1):

- **PostgreSQL.** The second writer blocks on the issuance row's primary key until the
  first commits, and on its unique violation rolls back only its own transaction,
  rereads the committed record and answers from it.
- **SQLite.** The issuance and withdrawal, and the exact-key revoke (D11), run on a
  pool of their own over the registry's same database file — never a new in-memory database, and never the
  application's shared `StaticPool` connection — each session holding its own
  connection, and open their transaction with a bounded `BEGIN IMMEDIATE` before
  reading the id, as publisher rotation does. The second writer waits for the
  database's write lock and then reads the committed record; it never reaches a
  unique violation, nor shares another request's transaction.

The issuance engine's pool holds at most five connections on either engine, with no
overflow, and a request that finds none within the same bound is answered as a lock
wait that expires is; a replica's recovery requests never hold more than five
connections, beside the application's own pool.

A lock wait that exceeds its bound — SQLite's busy timeout, a lock timeout on
PostgreSQL, or the wait for a pooled connection — rolls back only its own transaction and is answered
`503 {"code": "issuance_busy", "detail": …, "issuance_id": …}` with `Retry-After`. The
caller treats it as an uncertain outcome for that issuance id, as it treats a lost
reply: it resolves it only by repeating the same request under the same id (R1, R4),
and never issues another key under another id because of it. A duplicate in flight
waits and is answered from the committed record; only an expired lock wait is
answered busy. Answering an in-flight duplicate with 409 was rejected: it turns a
concurrent lost reply back into an unknown outcome. A retry loop inside the handler
was rejected: it still needs the lock, and hides the wait. Restricting issuance to
PostgreSQL was rejected: SQLite is the chart's default. Giving the whole served
SQLite engine a connection per session was rejected here as a registry-wide change
of every route's database access, kept separate as an unowned gap.

Proven on both engines, through the configured engine with distinct connections —
on SQLite the issuance's own pool over the test's database file — never a shared
`StaticPool` connection, with independent sessions and a test-only subclass pausing
the narrow persistence step after its insert while it holds the lock, the second
shown not taking the lock within a bounded wait
([`concurrency-tests.md`](../../../../docs/guidance/engineering/concurrency-tests.md)):
two `PUT`s of one id, one of them losing its reply and recovered by the same
attempt's repeat; a `PUT` in flight then a withdrawal; a withdrawal in flight then a
`PUT`; and a lock wait that expires, answered `503 issuance_busy` over HTTP, after
which an exact repeat answers from the one minted row. On both, a malformed request
is refused 422 before a repeat is recognised, and a repeat recognised before a
conflict is judged (D6). PostgreSQL's deadlock and rollback boundaries — the loser's
unique violation rolling back only its own transaction — are proven in the checked
target.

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
`[API_KEY] issuance refused issuance=… reason=conflict`, `reason=withdrawn` or
`reason=busy`; and only a revocation that set a key's revocation time logs its line
(D11). The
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
existing `DELETE /admin/api-keys/{id}`, stating its bound registry's principal in
`Expected-Registry-Authority` (D1), and treats it as retired only on that route's
204 or a later receipt showing `revoked_at`. Before revoking it checks its bound
registry (R5) and the authoritative key row: a key id taken from a verified receipt or
withdrawal answer of that registry. A replacement is a new issuance under a new id,
sent only while the caller's approval holds. An atomic replace was rejected: it would
give revocation a second path.

The revocation time a caller reads back is definitive: once set, it never changes
(09 F5). The route revokes through the issuance service, whose write,
`set_revocation_time`, is one conditional update,
`UPDATE api_keys SET revoked_at = :now WHERE id = :id AND revoked_at IS NULL`; only the
request whose update changed the row logs the revocation, and one whose update
changed none answers 204 when the key exists and 404 when it does not. No other path
revokes a key, and the route keeps its
minimal answers, a bodyless 204 or a 404, beside the precondition's 412 (D1) and the
busy answer below.

The conditional write holds only in a transaction of its own (18 F1). On SQLite the
route's session would otherwise share the served engine's one `StaticPool`
connection, where a second revocation sees the first's uncommitted time, answers 204
having changed nothing, and its session's close rolls back the first's write: both
answered 204, one revocation logged, and the key still usable. On SQLite the
exact-key revoke therefore runs on the issuance's own pool over the registry's
database file (D5), its transaction opened with the same bounded `BEGIN IMMEDIATE`
before its update; on PostgreSQL each session already holds its own connection, and a
second update waits on the first's row lock. A lock wait that exceeds its bound rolls
back only its own transaction and is answered
`503 {"code": "revocation_busy", "detail": …, "key_id": …}` with `Retry-After`, an
uncertain outcome the caller resolves by repeating the same revoke, which the
conditional write makes safe. Leaving a lock wait that expires to an undocumented 500
was rejected: a consumer cannot branch on it. Changing the served SQLite engine for
every key route was rejected here as the registry-wide change the unowned gap owns.

Proven on both engines, the first paused after its update and before its commit, on
SQLite through the served application's own engine and session wiring over HTTP,
never the integration suite's per-session connections alone: two overlapping
revocations, and a revocation whose answer was lost and which is repeated, each
answering 204, the first time read back by every later receipt and list, and one
revocation line logged; a first revocation that rolls back, after which the waiting
one sets the time and logs the line; and a lock wait that expires, answered
`503 revocation_busy` and changing no row, after which a repeat answers 204.
Narrowing the requirement to revocations made one after another was rejected: D11
would then rest on a time a concurrent retry can move.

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
{"registry_authority": "ed25519:<synthetic>", "issuance_id": "setup-7f3c9a2e-01",
 "withdrawn_at": "2026-12-17T17:20:00Z", "key": null}

DELETE /admin/api-keys/issuances/setup-7f3c9a2e-02   → 200   (a key was minted)
{"registry_authority": "ed25519:<synthetic>", "issuance_id": "setup-7f3c9a2e-02",
 "withdrawn_at": "2026-12-17T17:20:00Z",
 "key": {"id": 43, "name": "storefront-acme-eu", "scope": "write",
         "created_at": "2026-12-17T16:58:40Z", "revoked_at": null}}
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
                 "headers": {"Authorization": "Bearer $admin_key",
                             "Expected-Registry-Authority": "$registry_authority"},
                 "body": {"name": "storefront-a", "scope": "write"}},
     "response": "lost"},
    {"request": {"method": "PUT", "path": "/admin/api-keys/issuances/case-lost-01",
                 "headers": {"Authorization": "Bearer $admin_key",
                             "Expected-Registry-Authority": "$registry_authority"},
                 "body": {"name": "storefront-a", "scope": "write"}},
     "expect": {"status": 200, "schema": "ApiKeyIssuanceReceipt",
                "same_key_as_step": 0, "absent": ["key"]}}]}]}
```

Each step's request states its headers, as every request the operation requires
them on carries them (25 F1). A value the replayer supplies is a named binding, never
recorded: `$admin_key`, the administrator key of the registry under test, from the
replayer's own configuration; `$registry_authority`, that registry's authority
principal, which the replayer binds from its verified descriptor as R5's caller does;
and `$other_registry_authority`, the second registry's, in the cross-registry case.
An unauthorized case states a wrong or absent `Authorization`, and the case without
the authority header omits `Expected-Registry-Authority`. The registry's tests thus
replay the cases against any signer, and a consumer against its double with whatever
principal it gives it. A literal synthetic principal, replayed under a fixed synthetic
test signer, was rejected: it ties every replay to that one signer, the cross-registry
case to a second, and still needs a binding for the administrator key, which no case
may record.

The artifact covers the external consumer's recovery operations and nothing else (09 F2): the
issuance `PUT`, the withdrawal `DELETE`, and the exact-key conditional revoke,
`DELETE /admin/api-keys/{key_id}` (D11); the manual mint and the list stay out of it.
Its OpenAPI states each operation's bearer security, its `Expected-Registry-Authority`
header — required on the issuance and the withdrawal, optional on the revoke (D1) —
and every answer with its schema: the 201 `IssuedApiKey`, the 200
`ApiKeyIssuanceReceipt` and the withdrawal's 200, each carrying `registry_authority`;
the revoke's bodyless 204 and its 404; the 412
`{"code": "authority_mismatch", "detail", "registry_authority"}` on all three; the 409
`{"code": "issuance_conflict" | "issuance_withdrawn", "detail", "issuance_id"}`; the
503 `issuance_busy`, documented as an uncertain outcome to repeat under the same id
(D5), and the revoke's 503 `revocation_busy`, an uncertain outcome to repeat as the
same revoke (D11); and the 401 and 422 in the shapes the routes emit, without
`registry_authority` (D2). A consumer branches on the status and `code`, never on
`detail`.

The cases are first issue, exact replay, conflict, withdrawn absence, minted then
withdrawn, lost response, an unauthorized request on each operation, a malformed
issuance id, a missing scope under an id that minted (422 judged before the
conflict), the withdrawn 409's body, a revoke answering 204 and its repeat after a lost
answer, both read back by a receipt showing the same first `revoked_at`, a revoke of
an unknown key answering 404, a request on each operation without the authority
header, refused 422 on the issuance and the withdrawal and answered as today on the
revoke, and a cross-registry collision: two registries of distinct authorities each
holding key 42, whose answers name different `registry_authority`, and to which an
issuance, a withdrawal and a revoke of key 42 stating the other's authority are each
refused `412 authority_mismatch` naming the answering registry's own, minting,
withdrawing and revoking nothing (R5, 18 F2). Every value in them is synthetic: the secret is checked by pattern and
never recorded, and no host, environment or real identifier appears. A registry
integration test, on both dialects, fails when the served application's OpenAPI for
these operations differs from the committed document, and replays every case over
HTTP against the served registry, checking generated values by type and pattern,
never equality
([`contract-fixtures.md`](../../../../docs/guidance/engineering/contract-fixtures.md)).
Tests on the real wire hold that no repeat answer carries a secret field, and cover
the unauthorized statuses, the authority precondition's order — 401, then 422, then
412, before any database work, a body read as JSON (sent with a JSON content type or
none) that does not parse being refused 422 before the administrator key is checked, as
the framework parses such a body ahead of its dependencies — and its cross-registry refusal on all three
operations, and the malformed and busy answers; the busy answers, which no sequential
step produces, are D5's and D11's paused-writer tests over HTTP.

The package declares the exact contract version it serves, and the schema of each
required recovery operation, beside the files (09 F4); today that is v1 alone. The
drift test and the replay run for every served version. v1's route and its behaviour
are preserved while v1 is supported. A later breaking version adds its own files and
its own path, one a registry serving only v1 refuses before any handler runs, served
explicitly beside v1, which stays served and tested so that v1 issuances can still be
repeated and withdrawn. Retiring v1 is a separate decision, by a later change as
[`retiring-compatibility.md`](../../../../docs/guidance/engineering/retiring-compatibility.md)
describes: its files stay unchanged and marked retired, and its paths answer 404,
from which a v1 caller resolves nothing and falls back to nothing (R1). A single
active version with earlier ones kept as history was rejected: it strands a v1
issuance whose outcome is uncertain at the upgrade. Versioned paths from v1 on were
rejected as changing every path now for a v2 that may never come. A separate contract
for the manual key routes was rejected: the recovery sequence would span two pinned
artifacts. The consumer pins the files by revision and digest.
The precedents are the mediation kit's `contract_data` schema and vectors, shipped in
its package, and the API-credits middleware's recorded `conformance/session.json`,
replayed by implementations in other languages. A top-level `contracts/` directory
was rejected as unprecedented and absent from the wheel and its bill of materials;
an OpenAPI document alone, as leaving the lost-response and withdrawal semantics in
prose.

### D15 — Implementation cadence: two rounds

The change's implementation cadence is two rounds, one session each, then closeout.

- **Round 1 — the issuance semantics.** The revision and model, the issuance and
  withdrawal routes on one mint function, their SQLite pool and bounded
  `BEGIN IMMEDIATE`, the busy answers, `registry_authority` in their answers, the
  `Expected-Registry-Authority` precondition and its 412 on the issuance, the
  withdrawal and the exact-key revoke, their unauthenticated-route entries, the
  logging, the conditional revoke on the issuance's SQLite pool, the integration
  tests on both dialects, the cross-registry refusal on two registries, and D5's and
  D11's race tests on both engines, D11's on SQLite through the served wiring over
  HTTP, PostgreSQL's in the checked target.
- **Round 2 — the frozen contract.** The `contract_data` OpenAPI document and cases
  of the recovery operations, the served-version declaration, the drift and replay
  test and the wire tests, and the documentation: registry discovery's architecture,
  marketplace identity's list of unauthenticated routes, and the operator handbook,
  with R1 to R5.

The race and authorization semantics get an independent review before the artifacts
freeze them and they are handed to the external consumer. Decided by the owner over a
recommended single round of two sessions.

## Implementation findings

- **Framework-free records (D5, D11).** The key secret, its hash, the scope type, the
  revocation write and the key lines' logger are in `key_records.py`, so the issuance
  service imports nothing from the HTTP layer. The service, not the routes, judges the
  authority precondition and builds every refusal. `revoke_api_key` was removed: its own
  commit left no seam to pause a revocation before it, and the route was its one
  production caller.
- **Observing the second writer (D5).** An engine `begin` listener added by a test cannot
  be ordered before the engine's own, so it sees a second SQLite writer only once it holds
  the lock. The race tests observe arrival at the pool's `checkout` on SQLite and in
  `pg_stat_activity` on PostgreSQL.
- **The published security scheme (D14).** A route's `openapi_extra` can name a security
  scheme but not define it, so `core_registry.main` adds `AdminBearer` to the components.
- **The framework's 422 (D14).** The committed 422 schema omits the `input` and `ctx` the
  framework's answers carry. It is the framework's own declaration, shared with the manual
  routes, and no consumer branches on those fields, so it stays as declared.
- **Replayed times (D14).** A replay's clock is the wall clock in whole seconds, so a case
  cannot tell a revocation time rewritten within a second from the first; the service
  tests move an injected clock between revocations and prove it.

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
- The exact-key revoke's bodyless 204 cannot name its registry; the
  `Expected-Registry-Authority` precondition refuses it before effect at any registry
  this change built (D1). A registry built before this change ignores the header, so
  a revoke misrouted to one that accepts the same administrator key would revoke its
  key 42; R5's rule that no two registries share an administrator key is the only
  guard against that, and the operator handbook states it.
- Every route but the issuance routes and the exact-key revoke still shares the
  served SQLite engine's one connection; that is an unowned gap in the change index,
  not this change's.

## Migration Plan

Upgrade applies the one revision at startup's migration step; existing keys work
unchanged. Rollback restores the pre-upgrade backup (D8).

## Open Questions

None.

## Design promotion record

`RD` is `openspec/specs/registry-discovery`, `handbook` is `docs/operator-handbook.md`.

| Accepted decision | Permanent location |
|---|---|
| D1: the issuance route beside the manual one, "issuance id", no 404, R1–R5, the authority precondition and its limits | `RD/spec.md#requirement-a-key-issuance-is-recovered-by-its-issuance-id-without-a-second-key`; `RD/architecture.md#recovering-a-key-issuance`; handbook, "Issuing a registry key by its issuance id" |
| D2: typed 201, secret-free receipt, `registry_authority`, no read route | the same requirement; `RD/architecture.md#the-answers` |
| D3: the minimal record and the strict request | the same requirement; `RD/architecture.md#the-record`, `#the-request` |
| D4: an id bound permanently | the same requirement; `RD/architecture.md#the-record` |
| D5: serialization and the busy answer | the same requirement; `RD/architecture.md#serialization` |
| D6: `issuance_conflict` writes nothing | the same requirement; `RD/architecture.md#the-answers` |
| D7: the id's form and the shared namespace | the same requirement; handbook section |
| D8: the revision and its refused downgrade | `RD/architecture.md#schema`; the ordering against signer binding is the change index's |
| D9: the log lines | the requirements; `RD/architecture.md#attribution-in-the-logs` |
| D10: no client call | none; D14's artifacts are the interface |
| D11: the conditional revoke, `revocation_busy`, retiring a lost secret | `RD/spec.md#requirement-administrator-keys-are-issued-listed-and-revoked-behind-the-administrator-key`; `RD/architecture.md#revocation-and-withdrawal`; handbook section |
| D12: signer binding stays separate | none; the change index's row for `bind-registry-write-keys-to-principals` |
| D13: withdrawal | `RD/spec.md#requirement-an-issuance-id-is-withdrawn-without-minting`; `RD/architecture.md#revocation-and-withdrawal`; handbook section; `openspec/specs/marketplace-identity/architecture.md`, "The admission core" |
| D14: the versioned artifacts and their tests | `RD/spec.md#requirement-the-key-issuance-contract-is-recorded-in-versioned-artifacts`; `RD/architecture.md#the-recorded-contract`; a consumer's use of the files, handbook section |
| D15: implementation cadence | none; the change's plan |

- **Tests.** `RD/spec.md`, "Evidence".
- **Roadmap.** `docs/development/ROADMAP.md` is unchanged: no goal or gap names registry key issuance.
- **Campaign index.** `openspec/changes/README.md`: this change's row under "Lesser goal — Registry productionization" says it is in closeout; the campaign diagram's line and the unowned rows stay.
- **Repository architecture and capability index.** Unchanged: the decisions stay within `registry-discovery` but for the identity companion's route list.
- **Guidance.** The change adds, moves and rewrites no guidance.
- **Candidates for the engineering guidance, for the owner to place** (none edited here):
  a retry resolves an operation only while the caller holds the authority that justified
  it, and afterwards a non-acting operation closes its identity
  (`adversarial-design.md`); a secret is delivered once, and a recovery path returns
  evidence whose type has no field for it (`adversarial-design.md`); a new idempotent
  form gets a route an older server refuses, not a field it ignores
  (`boundary-changes.md`); an identity once bound or closed never acts again
  (`implementation.md`, "Idempotent operations").
