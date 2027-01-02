# Design: admit-registry-key-issuers

## Context

A storefront connection service sets up a seller's storefront on registries it does
not operate, and needs a dedicated write key on each. The only way a registry mints or
revokes a key today is its administrator key, `REGISTRY_ADMIN_API_KEY`, checked by
`require_admin_api_key` on every `/admin` route
(`core/registry/src/core_registry/api/admin_routes.py`); the registry's
specification, `core/registry/src/core_registry/openapi.json`, declares them
`access: unsigned`, and they answer unsigned. A service holding that key would hold every administrator power of
every registry it serves.

`recover-registry-key-issuance`, the producer this change builds on, adds the
recovery operations behind the administrator key: an idempotent issuance
`PUT /admin/api-keys/issuances/{issuance_id}`, its withdrawal `DELETE` on the same
path, and a conditional exact-key `DELETE /admin/api-keys/{key_id}`, persisted in
`api_key_issuances`, stated in the registry's specification and recorded in versioned
cases. It is implemented,
reviewed, validated and on `dev`, archived at
`openspec/changes/archive/2026-12-22-recover-registry-key-issuance/`, and this
change's branch holds it (D15).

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
- The registry ships one OpenAPI specification, builds its routes from it and refuses
  to start where the two disagree
  ([service API contracts](../../specs/service-api-contracts/spec.md)).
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
retry resolved as D7 says:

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
`api_key_issuers` (`subject` primary key, `created_at`),
`api_key_issuer_principals` (`principal` primary key, `subject` referencing
`api_key_issuers`, `state` of primary, overlap or retired, `bound_at`, `retire_at`), and
`api_key_issuer_rotations` (`subject`, `nonce`, `intent_hash`, `applied_at`; unique
on `subject` and `nonce`). On SQLite it rebuilds the issuance table in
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

### D7 — Issuance reruns, the two deletes are recorded, and no secret is ever recorded

The issuance declares `ExactRetry.RERUN`, so the replay store records no answer of
it and never holds a secret. An exact retry under the same request id re-runs the
handler, which answers from the issuance record: the `201` carrying the secret
answers only the request that minted, and every repeat answers the `200` receipt,
whose type has no secret field. A new request id under the same issuance id resolves
the same way, as the record holds permanently.

The withdrawal and the revoke declare `ExactRetry.RECORDED`, since the identity
specification forbids `RERUN` for a delete. Neither answer holds a secret: the
withdrawal's is a receipt and the revoke has no body. An exact retry under the same
request id is answered with the recorded outcome without running the handler, a
recorded refusal, busy answer or `500` included. The caller therefore repeats a busy
withdrawal or revoke under a **new** request id, which is safe because a withdrawal
is permanent and a revoke keeps its first time. A recorded answer is a replay of what
the same request was already told: a principal that has since retired and is still
pinned may receive it again while the record is retained, and it changes nothing.

An exact duplicate in flight is answered by the core's `409 request_in_progress`, an
uncertain outcome its caller repeats. The producer's caller rules R1 to R4 hold for
an issuer; R5's binding is to the registry's verified descriptor and principal, which
become the request's audience (D6).

Rejected: `RECORDED` for the issuance, which would keep the one-time secret in the
replay store, against hash-only storage; `RERUN` for the deletes with a change to the
identity specification to admit them, which widens a rule that covers every service.

### D8 — The answers and refusals are the producer's, signed

The issuance's `201` `IssuedApiKey`, its `200` `ApiKeyIssuanceReceipt`, the
withdrawal's `200`, and the revoke's bodyless `204` or its `404`, have exactly the
producer's version 1 bodies, `registry_authority` included and no issuer field, and
are signed. Each operation declares in the registry's
specification every answer it can give. The refusals are, in the order a request
meets them, which is the admission core's own order:

1. the core's signed refusals before the handler: `400` for an unsupported request profile,
   `operation_mismatch`, or a resource the operation's template cannot fill, naming
   the field, so that an id no signature can carry is refused here; `421
   audience_mismatch`; `401` for a failed signature or freshness; `403` for a role or
   principal not admitted; `409 request_in_progress`; on the withdrawal and the
   revoke alone, `409 exact_retry_outcome_unknown` and `410 exact_retry_expired`; and
   `503 admission_unavailable`;
2. `422` for a malformed issuance id, key id or body, scope included (D5), before
   any database work;
3. `403 issuer_identity_conflict` for an identity D11 refuses, before any other
   database read;
4. the producer's `409 issuance_conflict` and `409 issuance_withdrawn` within the
   issuer's namespace, after an exact repeat is recognised;
5. `409 issuer_key_limit` for a first issuance beyond the bound (D12);
6. the producer's `503 issuance_busy` and `503 revocation_busy` with `Retry-After`,
   uncertain outcomes.

A `500` may answer any of the three, an uncertain outcome.

What the caller does after an uncertain outcome (D7):

- `409 request_in_progress` and `503 admission_unavailable`: send the same request
  again.
- On the issuance, `503 issuance_busy` or `500`: repeat under the same issuance id,
  under the same request id or a new one.
- On the withdrawal or the revoke, `503 issuance_busy` or `revocation_busy`, `500`,
  `409 exact_retry_outcome_unknown` or `410 exact_retry_expired`: send a new request
  id. The same request id would be answered with the recorded outcome or the same
  refusal. The issuer has no read, and needs none: both deletes are safe to repeat.
  A recorded `403 issuer_identity_conflict` is likewise repeated under a new request
  id once the subject is reconciled.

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
A rotation (D11) is delivered by a second public setting,
`REGISTRY_KEY_ISSUER_ROTATIONS`, a JSON list of the identity kit's rotation requests
(an intent and its two proofs), carried in the profile and chart values beside it;
absent or empty, no rotation is applied. It holds signatures only, no secret.
Startup refuses, naming the entry, a malformed entry or unknown member, a subject
not matching D2's pattern, a duplicate subject, an empty or malformed principal
list, a principal under two subjects, and a missing `max_live_keys` or one that is
not an integer of at least 1, a rotation configured while `REGISTRY_AUTHORITY_ID` is unset, and the refusals of D11's binding and rotation that are defects in the configured values. The configuration grants nothing beyond the three
operations, and the number in it is the operator's.

### D10 — The administrator surface is unchanged

The manual mint, the list, the administrator issuance routes and the exact-key
revoke answer as they do, in the reserved namespace. The administrator list shows
the keys an issuer minted, and the administrator may revoke them, as it may any key:
that is the operator's existing power, and the remedy for an issuer that is lost or
removed. Nothing on the administrator surface reads or writes an issuer's namespace
or identity record.

### D11 — An issuer's identity holds through rotation, removal and name reuse

An issuer subject is a stable owned subject, so the identity specification's
"Two-proof principal rotation" applies to it unchanged: this change grants no
exception for operator-pinned subjects, adds no fourth operation, and the registry
never replaces a subject's principal on the operator's word alone.

At startup, in one transaction, the registry binds each configured subject and
principal, and applies each rotation artifact, before it serves (below). The
durable record is D3's: the subject, each principal bound to it with a state, and
each applied rotation. The rules:

- A subject's first principals are bound from `REGISTRY_KEY_ISSUERS` the first
  time the subject is configured, as `primary`. After that the configuration alone
  never adds a principal to a subject with bound principals: a configured
  principal the record does not hold under that subject is never admitted and never
  bound by the configuration, and holds the subject unreconciled (below) unless an
  applied or pending valid rotation (below) binds it in this startup.
- A principal bound under one subject is never admitted under another, whatever the
  configuration says; configuring it under another subject is a startup refusal.
- A request is admitted only for a principal that is both pinned in the current
  configuration for the subject and bound under it as `primary`, or as `overlap`
  with `retire_at` still ahead of the registry's clock at the request, never judged
  by the stored state alone; otherwise `403
  issuer_identity_conflict`, writing nothing. An exact retry of a recorded delete is
  answered from the replay store without dispatch (D7). A subject name reused with only
  principals it never bound is therefore held unreconciled and refused by request, and a fresh
  independent issuer never inherits another subject's records by name.
- Removing a pin, or a subject, from the configuration refuses its later requests
  and revokes nothing; the keys it issued are revoked through the administrator
  routes. The principal stays bound to its subject, so re-pinning it under the same
  subject resumes the subject's records while the record holds it `primary` or
  `overlap`, never once it is `retired`, and under any other subject is refused.
  Removal never frees a principal for reassignment. Where a replacement exists,
  rotation is the remedy for a compromised principal; removing the pin is the
  operator's cut-off when none does, taking effect at the next restart, and the
  subject then has no admitted principal until a fresh two-proof artifact. It is
  not a disablement record, and it never lets a replacement take over without both
  proofs.
- A rotation is an operator-delivered artifact, `REGISTRY_KEY_ISSUER_ROTATIONS`
  (D9): the identity kit's rotation request, one intent naming the subject, its
  current principal, the replacement principal and this registry as the authority,
  with a nonce, a requested overlap and an expiry, signed by both principals. The
  registry verifies it with the kit's `verify_rotation`. The intent's authority is
  `REGISTRY_AUTHORITY_ID`, as publisher rotation's is; the overlap is bounded by the
  same 86 400 seconds; at most one overlap is active per subject; and the current
  principal must be the subject's `primary`. An artifact without both valid proofs,
  naming another authority, over a current principal that is not the subject's
  primary, over a replacement bound under any subject, beyond the overlap bound, with an expiry more than 86 400 seconds ahead of the
  registry's clock when it would apply, or with a second overlap open, is a defect in the configured value and a startup
  refusal naming it. An unapplied artifact past its expiry is not a refusal: it is
  skipped, logged (D14) and never applied. Applied, the replacement is bound as
  `primary` and the current principal becomes `overlap` until its
  `retire_at`, the earlier of the application time plus the overlap and the
  artifact's expiry, then `retired`. A retired principal never serves, even if re-pinned,
  but its pin alone does not disable a reconciled replacement: startup accepts it
  and the request refuses it, so removing it is housekeeping. `disabled` is not a
  state here; disabling is the wider authority below.
- Without both proofs rotation is unavailable, a lost old key included. A subject
  whose every active principal is lost is unusable, not resumed: no name, operator
  configuration or administrator fallback reassigns it, and the operator retires
  its keys through the administrator routes. Disabling a compromised principal
  without a replacement, or recovering a lost subject, is wider authority than this
  change grants; it is a future decision for the owner, not built here.

Order. In the one startup transaction the registry applies the valid rotations
first, in subject and nonce order, then checks each configured principal against
the record, so the operator's normal rotation, the replacement pinned and its
artifact delivered in one restart, reconciles in one step.

Reconciliation and restore. The record is the authority for what a subject has
bound, and the configuration for what is pinned now; neither alone admits, and
startup overwrites no durable state to make them agree. After the order above, each
subject is either reconciled or held unreconciled. It is reconciled when its pinned
principals are each bound and unretired under it, or a retired one is pinned
beside a reconciled `primary`, and nothing in the configuration contradicts the
record. Anything else is ambiguous, and the subject fails closed: all its requests
are refused `403 issuer_identity_conflict`, each startup logs the subject and the
cause (D14), and other subjects and every other route serve. Ambiguous are, among
others: a configured principal the record does not bind under the subject; a
subject with recorded principals and none pinned; no recorded `primary` among
pinned principals; a configured artifact valid, unapplied and expired whose
current principal the record still holds `primary` or `overlap`, which is what a
restored older record or a stale artifact looks like; and an absent record for a
subject that the configuration shows already rotated, such as an artifact naming a
current principal that is not pinned. Absent restored state is never treated as
first provisioning for such a subject: first binding applies only to a subject the
configuration shows with its original principals and no artifact, and the
operator's handbook says to keep applied artifacts configured until a later
rotation supersedes them, so the configuration holds the evidence. A subject with no record is
never resumed: two proofs show only that someone holds both keys, and the
registry cannot verify that the current principal was ever the subject's, so
resuming it would be the name-reuse takeover this decision refuses. Its keys are
retired through the administrator routes, and a new party is provisioned under a
new subject name by the operator's explicit configuration, never implicitly. A
held subject with a record resumes only through a valid unexpired two-proof
artifact, under the rotation's own rules: the current principal is bound under the
subject and is its `primary`, never a stale `overlap` principal, so no overlap
promotes itself and at most one overlap stays open. Never by startup rebinding or
overwriting. A backup cannot prove its
own freshness, so after a restore the operator's handbook requires, before issuer
traffic is allowed, the check of the independent current pins and the retained
applied-rotation records against the restored record, and the log lines of every
subject reconciled. That a restore can drop a recorded retirement while
configuration and retained artifacts agree with the older state is a limit no
startup mechanism can close, since nothing independent says which state is newer;
the handbook states it and the restore gate is the operator's. The artifact bound
above limits what a restore can do and cannot prevent it: a restored record plus
an unexpired artifact it never applied applies again, and nothing at startup says
the record is older, so the operator's gate, before issuer traffic, removes from
the pins and the configured artifacts every principal a trusted current record,
independent of the restored database, shows retired, and delivers an artifact
again only when that record shows it unapplied; an issuer not so reconciled stays
held, by removing its pins, and resumes only through a fresh two-proof artifact
with a new expiry. Startup opens no new or restarted overlap that the operator's
gate has not cleared. The registry adds no restore marker or mechanism for this.

Repeated startup. An artifact is identified by its subject, nonce and intent hash.
One already recorded is a no-op at every later startup, whatever its expiry, and
whether or not the configuration still carries it: applying is idempotent and
never reopens authority, undoes the rotation, or rebinds a retired or removed
principal. A different intent under a recorded nonce is a startup refusal. An
expired artifact applies only if it was applied before its expiry; an unapplied
one past its expiry is skipped as above.
Removing an applied artifact from the configuration, before or after its expiry,
changes nothing; the operator keeps it until a later rotation supersedes it, since the configuration holds the evidence reconciliation reads (above). An
unapplied artifact removed before its expiry is simply never applied.

Concurrent startup and restart. The whole binding and rotation step is one
all-or-nothing transaction, in subject order: on SQLite `BEGIN IMMEDIATE`; on
PostgreSQL each subject's `api_key_issuers` row is inserted if absent and then
locked with `SELECT … FOR UPDATE`, in subject order. Replicas starting together
serialize; the later one re-reads the record, finds each artifact applied and each
binding present, and changes nothing. A replica whose configuration holds a defect in its values refuses to start and
writes nothing, so a restart or a rolling start
never leaves a half-applied rotation. A subject held unreconciled does not refuse
startup, and a conflicting replica writes nothing. The configuration is read at startup only; a
change takes effect at the next restart.

Each binding and each applied rotation is logged (D14), so the operator checks a
rotation from the log. Since binding is at startup, no state-changing request is
ever needed to enrol a principal, and a request refused for identity writes nothing.

Alternatives considered, as the design review (05 F1) laid them out: keeping
rotation by configuration with a MODIFIED `marketplace-identity` requirement that
exempts operator-pinned subjects, rejected by the owner because it widens a
cross-cutting rule; a fourth, signed rotation operation on the issuer surface,
rejected because only three operations are approved and it needs a live key; and
dropping the durable record and trusting the configuration alone, rejected because
a reused name or a moved principal would take over another issuer's ids and keys.
Rejected also: revoking an issuer's keys on its removal, a new effect of
configuration the owner has not approved.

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
locks the issuer's `api_key_issuers` row (`SELECT … FOR UPDATE`) before it counts.
That row exists for every configured issuer, bound at startup (D11), so the lock
target is never absent. Every issuer operation takes locks in one order, the issuer
row and then the issuance row, so an issuance, a withdrawal and a revoke of one id
never deadlock. Two concurrent first issuances under different ids at one place below the bound mint
one key and refuse the other. A lock wait beyond its bound is the producer's `503
issuance_busy`.

Rejected: no bound, which lets a compromised issuer flood a gated registry with
write keys only the operator could retire; a default number built into the registry,
which would be policy the owner has not set.

### D13 — The issuer contract is part of the registry's specification, with recorded cases

The three operations are stated in the registry's `openapi.json` with their admission
declarations, signed in the role `key-issuer`, their bodies and every answer of D8,
and the registry builds their routes and its generated client from it. No separate
issuer document and no list of served versions is kept.

The registry package carries `core_registry/contract_data/api-key-issuer.v1.cases.json`,
recorded cases a consumer replays. A step names its signer as a binding the replayer
supplies, and the replayer signs it; the signer, the registry's principal and the
issuer's principals are named bindings, never recorded, no signature is recorded, and
the secret is checked by pattern and never recorded. The registry's replay test, on
both dialects, learns to sign such a step, fails for a case whose operation the
specification does not declare, and holds each answer to the specification, which is
what catches a served contract drifting.

"v1" names this cases file and the paths as first published. The specification keeps
its own `info.version`, and adding operations is no incompatible difference. A
breaking change to the issuer contract adds operations on a path of its own beside
v1, with its own cases file.

The cases are: first issue; exact replay under the same request id and under a new
one; an exact replay of a withdrawal and of a revoke, each answered with its recorded
outcome; a lost response; a conflict; withdrawn absence; minted then withdrawn; a
`read` scope refused `422`; a principal not admitted refused `403`; another
registry's audience refused `421`; one issuance id under two issuers, independent; an
issuer revoking a manual key, an administrator issuance's key and another issuer's
key, each `404` as an unknown id; a moved principal and a reused subject refused `403
issuer_identity_conflict`; `issuer_key_limit`, and a repeat at the bound answering
its receipt; a revoke and its repeat keeping the first `revoked_at`; and a key
retired and replaced at the bound.

Rejected: a separate issuer OpenAPI document and served-version list, which the
service API contracts specification rules out and would need changed for one
consumer.

### D14 — The issuer's log lines are the producer's, naming the subject and the signer

The issuer operations log the producer's `[API_KEY]` lines on its logger, each with
`issuer=<subject>` and `principal=<scheme>:<identifier>`, the principal that signed
the request, so that after a rotation or a compromise the operator can tell which
pinned key acted. An identity refusal is `[API_KEY] issuer refused issuer=…
principal=… reason=identity_conflict` and the bound's `reason=key_limit`, never a
secret or hash. Startup logs each binding as `[API_KEY] issuer principal bound
issuer=… principal=…`, each applied rotation as `[API_KEY] issuer rotation applied
issuer=… current=… replacement=… nonce=…`, and each artifact already recorded as
`… rotation already applied …`, an unapplied artifact past its expiry as `[API_KEY] issuer rotation expired not applied issuer=… nonce=…`, and a subject held unreconciled as `[API_KEY] issuer unreconciled issuer=… cause=…`, repeated at every startup until it is reconciled. Write attribution is unchanged: a key an issuer
minted is attributed by its id and name, as any key is.

### D15 — Planning waits for the producer's reviewed publication on `dev`

This design goes to its design review now. Planning does not start until
`recover-registry-key-issuance` has landed on `dev`, its contract artifacts reviewed,
and `dev` has been merged into this change; then the index row records
`` `recover-registry-key-issuance` (planning) `` in `Depends on`, which this branch's
index cannot name until the producer's row reaches it. Until then the gate is stated
in the row's Notes and here. No operation is implemented against an unreviewed
publication, and the live registry prerequisite stays gated.

After `dev` is merged, planning also amends the delta with MODIFIED forms of the
producer's two requirements this change's namespace qualifies: "Administrator keys
are issued, listed and revoked behind the administrator key", scoped to the
administrator's routes, and "A key issuance is recovered by its issuance id without a
second key", qualified by namespace. The index row's Notes say so. The producer's
publication is reverified against this design at that merge, and a second design
review of this design, taken after its trust and startup mechanism changed (05 F1),
precedes planning too. The consumer, `serve-storefront-connections`, is already in
its own design review with its own gate; it re-verifies its D4 against D1, D2, D6
and D11 and pins D13's artifacts, a note the coordinator relays, and this change
edits none of its files.

The gate as met. The producer landed on `dev` at
`813a6d17130ded3cdd7baf134863ce1709ee407c`, its contract artifacts reviewed and its
archived task list recording its passing validation. `dev` at
`c82f8c2f44e0fe6088652f8cc33a10cb6794bc61` is merged into this change, and there the
producer's publication is its operations in the registry's `openapi.json` and
`api-key-issuance.v1.cases.json`. Against
`5964fc4ca2b0b5c07641343217e02d8e296b6d28`, where its routes, record, bodies, refusal
codes, locking and logger were compared with this design and found to contradict no
decision, its issuance service is unchanged and its cases differ in schema names and
one description. The producer is archived, and the change index's `Depends on` lists
no archived change, so the row names none and its Notes say the gate is met. The
delta carries the two MODIFIED forms above.

Rejected: planning now against files only the producer's branch holds, which may
still change in its second round; ending the design blocked without its review.

### D16 — Implementation cadence: three rounds

The change's implementation cadence is three rounds, one session each, then
closeout.

- **Round 1 — the identity and the setting.** The role and its per-role trust,
  `REGISTRY_KEY_ISSUERS` and `REGISTRY_KEY_ISSUER_ROTATIONS` with their startup
  refusals, binding and rotation verification (D11), the revision of D3, and the
  registry chart's `keyIssuers` value keyed by subject and `keyIssuerRotations` keyed
  by subject and then nonce, rendered into the two JSON lists as `accountIssuers`
  is, so an overlay states one entry and null removes one, its ConfigMap rendering,
  values schema and render test; and the reconciliation and its held-subject
  refusal.
- **Round 2 — the authorization.** The three operations' entries in `openapi.json`,
  their class mapping and the generated client; the three signed routes on the
  producer's machinery parameterized by namespace, the ownership `404`, the bound and
  its lock order, the logging, and the integration and race tests on SQLite and
  PostgreSQL, through the generated client, including two concurrent first issuances,
  concurrent startup, and the combined restart of a rotation with its replacement
  pinned.
- **Round 3 — the recorded contract.** The issuer cases file, the replay's signed
  steps, and the documentation: registry discovery's architecture and configuration
  reference, marketplace identity's companion, and the operator handbook.

The authorization semantics get an independent review after round 2, before round 3
records cases against them. The specification's entries may still change after that
review, since nothing reaches `dev` or a release until the change lands.

### Test levels and evidence

Provisionally, as [`test-levels.md`](../../../docs/guidance/engineering/test-levels.md)
gives them: unit tests of the configuration's refusals and the trust rule; registry
integration tests over HTTP on SQLite and PostgreSQL of every operation, refusal,
isolation case and the migration of the producer's rows into the reserved namespace;
race tests on both engines, as
[`concurrency-tests.md`](../../../docs/guidance/engineering/concurrency-tests.md)
says, of two first issuances at one place below the bound, an issuance against a
concurrent revoke at the bound, and the producer's concurrent issuance and revoke
under an issuer's namespace; and the replay of the recorded cases. Planning and review confirm or
move them.

## Risks / Trade-offs

- An issuer's keys outlive its removal from configuration until the operator revokes
  them (D11); revocation on removal is not approved.
- A subject whose every admitted principal is lost, or removed from the
  configuration, is unusable until both proofs of a rotation exist (D11); its keys
  are retired through the administrator routes. Recovering it without a replacement
  is a wider remedy and a future decision for the owner.
- A restore of an older record cannot prove its own freshness. Startup holds an
  ambiguous subject unreconciled and fails closed, but a restore whose record,
  pins and retained artifacts agree with older state is undetectable by any startup
  mechanism; the operator's restore gate (Migration Plan) is the control.
- Mixed versions. The old version stops before the new one migrates, as the
  registry chart's `Recreate` strategy enforces and the migration guidance requires
  (no two versions share a database), so no replica reads issuance rows by id alone
  while the revision applies.
- The connection service relies on the registry for exactly the three operations,
  the isolation of its namespace, the bound and the signed answers; its approval to
  create a key and the custody of the keys it receives stay its own.

## Migration Plan

Upgrade applies the one revision at startup's migration step after the producer's;
existing keys and issuances keep their meaning in the reserved namespace, and no
issuer is admitted until `REGISTRY_KEY_ISSUERS` names one. Rollback restores the
pre-upgrade backup (D3), which drops the identity record, so issuer traffic stays
off: after any restore, and before issuer traffic is allowed, the handbook's gate
checks the independent current pins and the retained applied-rotation records
against the restored record and the startup log shows every subject reconciled
(D11); a subject held unreconciled stays refused, and nothing treats absent restored
state as first provisioning.

## Open Questions

Planning found these in the settled text and stopped on them. Each is the design's to
settle; no task answers any of them, and no task list is written yet.

### Q1 — Does an artifact the record contradicts stop the registry, or hold its subject?

D11 and the delta answer this both ways, for a valid, unexpired, unapplied artifact
whose current principal is not the subject's recorded `primary`:

- D11's rotation rule calls it "a defect in the configured value and a startup
  refusal", beside a second open overlap and a replacement already bound under any
  subject. No route of the registry then serves.
- The delta's scenario "A held subject resumes only through its primary" says of the
  same artifact that the subject "stays held", and a held subject is refused while
  every other subject and route serves.

None of those three conditions can be read from the configured value: each depends on
what the record holds. A restore reaches the first with a correct configuration. A
subject rotated from A to B, and B to C is delivered with an unexpired artifact; the
registry is restored from a backup that holds A alone. The artifact's current
principal, B, is not recorded, so D11's rule stops the whole registry, which is the
outage the reconciliation rule exists to prevent, while the same rule's list of
ambiguous cases holds a subject whose pinned principal the record does not bind.

Options:

1. Hold the subject, log the cause and apply nothing where the record contradicts an
   otherwise valid artifact: its current principal is not the subject's `primary`, an
   overlap is open, or its replacement is already bound under the same subject. Keep the
   startup refusal for what is wrong whatever the subject's state: a malformed entry, a bad
   proof, another authority, a bound exceeded, a recorded nonce with another intent,
   and a principal, a replacement included, bound under another subject.
2. Refuse startup in all of them, and reword the delta's scenario to a refusal. One
   restored record or mistimed artifact then stops every route.

Recommended: option 1. It keeps one issuer's state from stopping the registry, and
grants nothing, since a held subject is refused. Its cost is that an operator who
delivers a second rotation during an open overlap learns it from a log line, and the
subject's requests are refused until the artifact is removed or the overlap ends and
the registry restarts.

### Q2 — What does the contract's "moved principal" case record?

D13 lists a recorded HTTP case of "a moved principal" refused `403
issuer_identity_conflict`. D11 and the delta's scenario "A principal is moved to
another subject" make that configuration a startup refusal, so no served registry can
answer the case.

Options: drop the case from the recorded cases and prove the startup refusal in the
registry's own tests, the reused subject staying as the recorded
`issuer_identity_conflict`; or hold the second subject instead, which reverses D11.

Recommended: drop the case.

### Q3 — What exact text does a rotation intent's `subject` carry?

D11 says the intent names the subject and does not give the text both keys sign. The
registry's publisher rotation signs `publisher:<publisher id>`, a prefixed form
(`core/registry/src/core_registry/api/publisher_routes.py`). The issuer's operator and
the connection service sign this text, so it is part of the interface.

Options: the configured subject exactly, such as `storefront-connections`; or a
prefixed form, such as `key-issuer:storefront-connections`.

Recommended: the prefixed form. Both rotations of one registry share an authority, and
the prefix says in the signed text which kind of subject rotates, as the publisher's
does. The bare form would also be unambiguous today, since D2's pattern admits no `:`.
