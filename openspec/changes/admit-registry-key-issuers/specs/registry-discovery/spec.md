## ADDED Requirements

### Requirement: A key issuer is admitted only to its own write-key operations

The registry MUST admit a key issuer, a principal `REGISTRY_KEY_ISSUERS` pins under a subject, only to three operations, each admitted through its admission core under the version 3 profile in the role `key-issuer`, resource-bound: `PUT /key-issuer/api-keys/issuances/{issuance_id}` (`api_key.issuance.issue`), `DELETE /key-issuer/api-keys/issuances/{issuance_id}` (`api_key.issuance.withdraw`) and `DELETE /key-issuer/api-keys/{key_id}` (`api_key.revoke`). The issuance MUST resolve an exact retry by re-running its handler, and the withdrawal and the revoke MUST record their outcome and answer an exact retry with it, so that a caller repeats a busy or otherwise uncertain delete under a new request ID. The role `key-issuer` MUST admit only principals `REGISTRY_KEY_ISSUERS` pins, refusing any other with the admission core's signed `403`, and no other route MUST admit it; every other role's trust MUST be unchanged. These routes MUST NOT read `Authorization` or accept the administrator key, and the administrator routes MUST NOT admit a signed issuer, so neither path falls back to the other. A request whose `Market-Audience` does not name the registry's own principal MUST be refused with the signed `421` `audience_mismatch` before admission, reading and writing nothing. The issuance MUST accept only the body `{"name", "scope"}`, `name` of 1 to 128 characters after stripping and `scope` exactly `write`, refusing any other scope, a missing one, an unknown field or a malformed issuance id with `422` before any database work, save that an id no signature can carry is refused `400`, naming the field, before admission. The operations MUST run on the same issuance, withdrawal, serialization and conditional revocation the administrator's key issuance runs on, within the issuer's own namespace, with its answers and refusals: the `201` carrying the secret answering only the request that minted, every repeat answering the `200` receipt that has no secret field, `409` `issuance_conflict` and `issuance_withdrawn`, and `503` `issuance_busy` and `revocation_busy` with `Retry-After`. Every answer MUST be signed by the registry, and the replay store MUST NOT record any issuance answer's body, nor any key secret. The registry's specification MUST declare every answer each operation can give. The administrator's key routes, their answers and the rows they wrote MUST be unchanged. With `REGISTRY_KEY_ISSUERS` absent or empty, every request to these routes MUST be refused as not trusted.

#### Scenario: An issuer mints a write key and recovers a lost reply

- **WHEN** a pinned issuer signs `PUT /key-issuer/api-keys/issuances/conn-01` with `{"name": "storefront-a", "scope": "write"}`, loses the `201`, and repeats the request under the same request id and again under a new one
- **THEN** the registry mints one write key, answers the first request `201` with its secret, answers both repeats `200` with a receipt naming the same key and carrying no secret field, and records no answer body in the replay store

#### Scenario: A busy revoke is repeated

- **WHEN** a pinned issuer's revoke is answered `503` `revocation_busy` and the issuer sends it again under the same request ID, and then under a new one
- **THEN** the same request ID is answered with the recorded `503` without running the handler, and the new one revokes the key, keeping its first revocation time

#### Scenario: An issuer asks for a read key

- **WHEN** a pinned issuer signs an issuance with `"scope": "read"`
- **THEN** the registry refuses it `422`, mints nothing, and leaves the issuance id unbound

#### Scenario: An unpinned principal or the administrator key reaches an issuer route

- **WHEN** a principal `REGISTRY_KEY_ISSUERS` does not pin signs an issuer operation, or a request carries the administrator key and no signature
- **THEN** the registry refuses it, the first with its signed `403`, and mints, withdraws and revokes nothing

#### Scenario: An issuer's request is meant for another registry

- **WHEN** a pinned issuer's request names another registry's principal in `Market-Audience`
- **THEN** the registry refuses it with the signed `421` `audience_mismatch` before admission, reading and writing nothing

#### Scenario: A signed issuer reaches an administrator route

- **WHEN** a pinned issuer signs a request to `GET /admin/api-keys`, `POST /admin/api-keys` or `PUT /admin/api-keys/issuances/{issuance_id}` without the administrator key
- **THEN** the registry refuses it `401` as it refuses any request without the administrator key, and the administrator route is otherwise unchanged

### Requirement: A key issuer's issuances are isolated in its own namespace

The registry MUST hold every issuer's issuance ids in a namespace of the issuer's subject, taken from its authenticated identity and never from the request, and every administrator issuance, with every issuance row written before this change, in a reserved namespace no subject can name. One issuance id in two namespaces MUST be two independent issuances. An issuer's withdrawal and repeat MUST reach only its own namespace. An issuer's exact-key revoke MUST revoke a key only when an issuance in its namespace minted it, keeping its first revocation time, and MUST answer any other key id — a manually minted key, the bootstrap seed, an administrator issuance's key, another issuer's key, or no key — with the same `404` an unknown id gets, after the same one query, changing nothing. The revision adding the namespace MUST keep every existing issuance's id, key and withdrawal in the reserved namespace, and its downgrade MUST refuse, naming the backup to restore.

#### Scenario: Two issuers use one issuance id

- **WHEN** issuer A mints under `conn-01`, then issuer B issues under `conn-01` with other input, and the administrator issues under `conn-01`
- **THEN** B and the administrator each mint their own key, none is answered `issuance_conflict`, and none learns anything of another's issuance

#### Scenario: An issuer revokes a key it did not issue

- **WHEN** an issuer revokes the id of a manually minted key, of an administrator issuance's key, or of another issuer's key
- **THEN** the registry answers `404` exactly as for an unknown id, and the key stays as it was

#### Scenario: Existing issuances survive the upgrade

- **WHEN** a registry holding administrator issuances, one withdrawn with no key, upgrades through the revision
- **THEN** every repeat and withdrawal of those ids answers as before, and the withdrawn id still mints nothing

### Requirement: A key issuer's live keys are bounded by its configured limit

The registry MUST refuse an issuer's first issuance that would leave its namespace holding more unrevoked keys than the entry's `max_live_keys` with `409` `issuer_key_limit`, writing nothing and leaving the issuance id unbound. It MUST recognise an exact repeat of an issuance that minted before judging the bound, answering its receipt; it MUST NOT refuse a withdrawal or an exact-key revoke for the bound; and revoked keys MUST NOT count. The count and the mint MUST be serialized per issuer, so that concurrent first issuances never leave more unrevoked keys than the bound: on SQLite by the issuance's bounded write lock, on PostgreSQL by locking the issuer's identity row, bound at startup, before counting and always before the issuance row, a wait beyond its bound answered `503` `issuance_busy`.

#### Scenario: Two first issuances race for the last place

- **WHEN** an issuer one key below its bound sends two first issuances under different ids concurrently
- **THEN** exactly one mints, the other is refused `409` `issuer_key_limit` and mints nothing, on SQLite and on PostgreSQL

#### Scenario: An issuer's first two issuances race

- **WHEN** a newly configured issuer with `max_live_keys` 1 that has never acted sends two first issuances under different ids concurrently
- **THEN** exactly one mints and the other is refused `409` `issuer_key_limit`, on SQLite and on PostgreSQL

#### Scenario: A lost secret is replaced at the bound

- **WHEN** an issuer at its bound lost the secret of one key, repeats its issuance, revokes the key the receipt names, and issues under a new id
- **THEN** the repeat answers its receipt, the revoke answers `204`, and the new issuance mints, never exceeding the bound

### Requirement: A key issuer's identity holds through rotation, removal and name reuse

The registry MUST treat an issuer subject as a stable owned subject whose principals change only by the identity capability's two-proof rotation, and MUST NOT provide another operation, an administrator fallback or an automatic key revocation for it. At startup, before serving, in one all-or-nothing transaction, it MUST apply the configured rotations, in subject and nonce order, and then check each configured subject's principals against its record.

Startup MUST refuse, naming the entry and writing nothing, only what the configuration and the registry's clock alone show to be wrong. Whatever only the record contradicts MUST hold the subject instead: the registry MUST refuse every request of a held subject with `403` `issuer_identity_conflict`, MUST serve every other subject and route, and MUST NOT rebind or overwrite durable state to reconcile. A hold MUST be judged afresh at each startup, ending where the configuration agrees with the record or a valid rotation applies.

A subject with no record MUST be bound only when it is configured with exactly one principal and no rotation names it, that principal becoming its primary; with more than one principal, or a rotation naming it, it MUST be held, and no rotation MUST resume it. A subject with a record MUST be held unless its primary is pinned, each other pinned principal is bound under it, in overlap or retired, and no configured rotation contradicts the record. A principal bound under one subject MUST NOT be bound or admitted under another, and a subject pinning it, or naming it as a replacement, MUST be held. A subject absent from the configuration MUST NOT be held or reported, unless an unapplied rotation names it, which MUST NOT be applied.

The registry MUST admit an issuer request only for a subject not held and a principal both pinned in the current configuration and, at the request's time, primary or in an overlap that has not reached its end, never judged by stored state alone, refusing any other pinned principal with `403` `issuer_identity_conflict` after the request is validated and before any other database read, writing nothing; an exact retry of a recorded delete, answered from the replay store without running its handler, is not admitted anew. Removing a pin or a subject from the configuration MUST refuse its later requests, MUST NOT revoke its keys or free the principal for another subject, and MUST let re-pinning a principal that is still primary or in overlap resume its records. A retired principal MUST NOT be admitted even when pinned, and its pin beside the primary MUST NOT hold the subject.

A rotation MUST be delivered as a rotation request in `REGISTRY_KEY_ISSUER_ROTATIONS`, verified with both proofs over one intent whose subject is exactly `key-issuer:<subject>` and whose authority is this registry's `REGISTRY_AUTHORITY_ID`, with an overlap of at most 86 400 seconds and an expiry at most 86 400 seconds ahead of the registry's clock; startup MUST refuse one that is malformed, lacks a valid proof, names another authority or form of subject, or exceeds a bound. It MUST apply only when its current principal is the subject's recorded primary, its replacement is bound under no subject, and no overlap is open; otherwise neither it nor a later rotation of the subject MUST be applied, those applied before it standing, and the subject MUST be held. One unapplied past its expiry MUST be skipped and logged, never applied, and MUST hold the subject while the record holds its current principal primary or in overlap. An applied rotation MUST make the replacement the primary and record the current principal as an overlap until the earlier of the application time plus the overlap and the rotation's expiry, and then as retired permanently. A rotation already recorded by subject, nonce and intent hash MUST be a no-op at every later startup, whatever its expiry or presence in the configuration, and MUST NOT reopen authority or rebind a retired or removed principal; a different intent under a recorded nonce MUST hold the subject. Concurrent startups MUST serialize, the later changing nothing.

#### Scenario: An issuer rotates with both proofs

- **WHEN** the operator delivers a rotation request signed by an issuer's active principal and its replacement, and pins the replacement
- **THEN** startup applies it once, logs it, the replacement serves the issuer's issuances and keys, and the current principal retires after the overlap

#### Scenario: A rotation and its replacement arrive in one restart

- **WHEN** the operator pins the replacement and delivers its valid artifact in one restart
- **THEN** startup applies the rotation before checking the pins, reconciles the subject, and the replacement serves

#### Scenario: A stale or restored artifact

- **WHEN** the registry starts with a valid artifact past its expiry that the record never applied, or after a restore that left the record holding its current principal active
- **THEN** the artifact is skipped and logged, the subject is held and refused, every other route and subject serves, and nothing is rebound or overwritten

#### Scenario: A retired principal is still pinned

- **WHEN** a retired principal remains pinned beside a reconciled primary
- **THEN** startup accepts, the retired principal is refused by request, and the primary serves

#### Scenario: A lost record is not first provisioning

- **WHEN** a restore leaves no record for a subject whose configuration shows a rotation
- **THEN** the subject is held, not bound again, and never resumed by an artifact, its keys retired through the administrator routes, and a new party provisioned only under a new subject name by explicit configuration

#### Scenario: A new principal is pinned without a rotation

- **WHEN** the operator pins a principal the record does not bind for a subject with bound principals, with no rotation request, including after the old key is lost
- **THEN** the subject is held and its requests refused, and its records are untouched

#### Scenario: A rotation lacks a proof

- **WHEN** a configured rotation request lacks a valid proof of either principal
- **THEN** startup refuses, naming the entry, and nothing is written

#### Scenario: A rotation's expiry is too far ahead

- **WHEN** an unapplied artifact's expiry is more than 86 400 seconds ahead of the registry's clock at startup
- **THEN** startup refuses, naming the entry, and an applied artifact's overlap ends no later than its expiry

#### Scenario: A rotation is authorized only by the primary

- **WHEN** a subject with a record receives a valid unexpired two-proof artifact whose current principal is an overlap or retired principal
- **THEN** the artifact is not applied, no overlap is promoted or opened, and the subject is held

#### Scenario: A restored record does not know a rotation's current principal

- **WHEN** a subject rotated from A to B, a valid unexpired artifact rotates B to C, and the registry starts on a restored record that holds A alone
- **THEN** the registry starts, the subject is held and its requests refused, nothing is rebound, and every other subject and route serves

#### Scenario: A second rotation arrives during an overlap

- **WHEN** a valid artifact over the subject's primary is delivered while an earlier rotation's overlap is open
- **THEN** it is not applied and the subject is held, until a restart after the artifact is removed or the overlap has ended

#### Scenario: A new issuer is configured with two principals

- **WHEN** a subject with no record is configured with two principals
- **THEN** neither is bound, the subject is held, and every other subject and route serves

#### Scenario: A rotation names its subject in another form

- **WHEN** a configured rotation's intent, signed by both principals, names the subject `storefront-connections` rather than `key-issuer:storefront-connections`
- **THEN** startup refuses, naming the entry, and nothing is written

#### Scenario: No primary is pinned

- **WHEN** the pinned principals of a subject with a record include no recorded primary
- **THEN** the subject is held and its requests refused

#### Scenario: Startup repeats

- **WHEN** the registry restarts with a rotation request it already applied, whether the request is still configured, expired, or removed
- **THEN** nothing is applied again and no retired or removed principal is rebound

#### Scenario: A nonce is reused

- **WHEN** a valid artifact carries a nonce the subject's record holds with a different intent
- **THEN** it is not applied, and the subject is held

#### Scenario: Registries start concurrently

- **WHEN** two replicas start together against one database with the same rotation request
- **THEN** one applies it and the other finds it applied and changes nothing

#### Scenario: A subject's name is reused by a new party

- **WHEN** a subject with bound principals is configured with only principals it never bound
- **THEN** the subject is held and refused, and the former issuer's ids and keys are untouched

#### Scenario: A principal is moved to another subject

- **WHEN** a principal bound under one subject is pinned under another
- **THEN** the registry starts, the second subject is held and its requests refused `403` `issuer_identity_conflict`, neither subject's records are reached through it, and every other subject and route serves

#### Scenario: A pin is removed and re-pinned

- **WHEN** an issuer's pin is removed and later pinned again under the same subject
- **THEN** requests are refused while it is absent, and the principal resumes the subject's records once re-pinned

#### Scenario: An issuer is removed from the configuration

- **WHEN** an issuer with a record is removed from the configuration and no unapplied artifact names it
- **THEN** its requests are refused as not trusted, its keys and records are unchanged, and it is not reported as held

### Requirement: A held key issuer is reported to the operator

At every startup the registry MUST log each subject it holds at `WARNING`, `[API_KEY] issuer unreconciled issuer=… cause=…`, and MUST list each in the required field `held_key_issuers` of `GET /admin/status`, behind the administrator key, as its `subject`, its `cause` and a readable `detail`, the list empty when none is held. The cause MUST be the first that holds, in this order: `no_principal_pinned`, an unapplied rotation naming a subject the configuration does not; `record_missing`, no record while more than one principal is pinned or a rotation names the subject; `rotation_nonce_reused`; `rotation_expired`; `rotation_current_not_primary`; `rotation_overlap_open`; `rotation_replacement_bound`, a replacement already bound under the same subject; `principal_bound_elsewhere`, a pinned or replacement principal bound under another subject; `principal_not_bound`, a pinned principal bound under no subject; and `no_primary_pinned`. The line and the entry MUST name no secret. No other administrator route MUST read an issuer's identity record.

#### Scenario: An operator looks for held issuers

- **WHEN** startup held one subject because its rotation's current principal is not the recorded primary, and an operator reads `GET /admin/status`
- **THEN** `held_key_issuers` holds that subject alone, with the cause `rotation_current_not_primary` and a detail, and the log of that startup holds one warning naming the same subject and cause

#### Scenario: No issuer is held

- **WHEN** startup reconciled every configured subject
- **THEN** `held_key_issuers` is an empty list and no such warning is logged

### Requirement: Key issuers are configured as public settings

The registry MUST read `REGISTRY_KEY_ISSUERS` as a JSON list of entries, each naming a `subject` matching `^[a-z0-9][a-z0-9-]{0,62}$`, its pinned `principals` as complete principals, and an integer `max_live_keys` of at least 1 with no default, and MUST treat it as public configuration carried in its profile and chart values, never in a Secret. The registry MUST read `REGISTRY_KEY_ISSUER_ROTATIONS` as a JSON list of rotation requests, also public configuration. Startup MUST refuse, naming the entry, a malformed entry or an unknown member, a subject not matching the pattern, a duplicate subject, an empty or malformed principal list, a principal under two subjects, a missing or invalid `max_live_keys`, a rotation configured while `REGISTRY_AUTHORITY_ID` is unset, and a defect in the configured values that the identity requirement refuses.

#### Scenario: An entry has no bound

- **WHEN** the registry starts with an entry naming a subject and principals but no `max_live_keys`
- **THEN** startup refuses, naming the entry, and the registry does not serve

### Requirement: The key issuer contract is recorded in versioned artifacts

The registry's specification, which the `service-api-contracts` capability governs, MUST state the three issuer operations with their admission declarations, bodies and every answer. The registry package MUST carry `api-key-issuer.v1.cases.json`, recorded cases replayed over HTTP, each signed step naming its signer as a binding the replayer supplies, every principal a named binding, and no secret or signature recorded; no separate issuer document and no list of served versions is kept. The registry's tests MUST replay every case on SQLite and PostgreSQL, signing as the case names, failing for a case whose operation the specification does not declare and holding each answer to the specification. A change that breaks the contract MUST add a new version on a path of its own beside v1, with a cases file of its own.

#### Scenario: The served contract drifts

- **WHEN** a change makes an issuer route answer a status or a body the registry's specification does not state for it
- **THEN** the replay of the recorded cases fails, naming the operation and the difference

## MODIFIED Requirements

### Requirement: Administrator keys are issued, listed and revoked behind the administrator key

The registry MUST serve its administrator key routes, those under `/admin/api-keys`, only to a request carrying `Authorization: Bearer` with its administrator key, `REGISTRY_ADMIN_API_KEY`, as its other `/admin` routes are, never to a key issuer's signature, refusing any other with `401` and changing nothing, and answering them unsigned; a request whose body is read as JSON, sent with a JSON content type or with none, and does not parse is refused `422` before the key is checked, the framework parsing such a body ahead of its dependencies, and changes nothing. `POST /admin/api-keys` MUST mint a key from `{"name", "scope"}`, `scope` `read` or `write` and `read` when absent, and answer `201` with the key's id, name, scope, creation time and its secret, `key`. A key's secret MUST be returned only in the answer to the request that minted it, and the registry MUST store only its SHA-256 hash, never the secret. `GET /admin/api-keys` MUST list every key, revoked ones and those a key issuer minted included, by id, name, scope, creation and revocation time, never its secret or hash. `DELETE /admin/api-keys/{key_id}` MUST revoke exactly that key, whichever route minted it, by setting its revocation time only while it has none, in one conditional write in a transaction of its own — on SQLite a bounded `BEGIN IMMEDIATE` on the issuance route's connections over the registry's database, never a connection another session shares — keeping the row, and answer `204` with no body, so that concurrent and repeated revocations of a key answer `204` and keep its first revocation time; it MUST answer `404` for an unknown id. A revocation whose wait for that lock, or for a connection of those the route holds of its own, exceeds its bound MUST roll back only its own transaction, change no row, and be answered `503` with code `revocation_busy` and `Retry-After`, an uncertain outcome its caller resolves by repeating the same revocation. A revocation carrying `Expected-Registry-Authority` that differs from the registry's own authority principal MUST be refused `412` with code `authority_mismatch` and `registry_authority` before any database work, revoking nothing; one without the header MUST be answered as above. Minting MUST log the key's id and name, and only the revocation that set a key's revocation time MUST log its id and name, never a secret or hash.

#### Scenario: A key is minted manually

- **WHEN** an operator posts `{"name": "ops-laptop"}` to `POST /admin/api-keys` with the administrator key
- **THEN** the registry answers `201` with a read-scoped key and its secret, stores only the secret's hash, and no later answer carries that secret

#### Scenario: A key is revoked by its id

- **WHEN** an operator deletes `/admin/api-keys/{key_id}` for a key that exists, and then again
- **THEN** both answer `204`, the key keeps its first revocation time, and the list shows it revoked

#### Scenario: Two revocations of one key overlap

- **WHEN** two requests delete `/admin/api-keys/{key_id}` for one unrevoked key, the second arriving while the first has written and not committed, or a revocation whose answer was lost is repeated
- **THEN** each answers `204`, the key's revocation time is the first one written, every later read shows that time, and one revocation is logged, on SQLite through the registry's served engine and session wiring and on PostgreSQL

#### Scenario: A first revocation rolls back

- **WHEN** a revocation waits while another of the same key has written and not committed, and the first rolls back
- **THEN** the waiting revocation sets the key's revocation time, logs the one revocation line and answers `204`

#### Scenario: A revocation's lock wait expires

- **WHEN** a revocation waits beyond its bound for the lock another revocation of the same key holds
- **THEN** it is answered `503` `revocation_busy`, changes no row, and a repeat after the first commits answers `204` with the first revocation time kept

#### Scenario: A key route is called without the administrator key

- **WHEN** a request to any administrator key route carries no bearer key or a wrong one
- **THEN** it is refused `401` and no key is minted, revoked, issued or withdrawn

#### Scenario: A key route is called with a JSON body that does not parse

- **WHEN** a request to an administrator key route that takes a JSON body carries, with a JSON content type or with none, a body that does not parse as JSON, with or without the administrator key
- **THEN** it is refused `422` and nothing is minted, revoked, issued or withdrawn

### Requirement: A key issuance is recovered by its issuance id without a second key

The registry MUST serve `PUT /admin/api-keys/issuances/{issuance_id}` behind the administrator key, taking `{"name", "scope"}` with `scope` required, `read` or `write`, `name` of 1 to 128 characters after its surrounding whitespace is stripped, and no other field. An issuance id MUST match `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$` and MUST be compared exactly. Every issuance id this route takes, and every one its withdrawal takes, MUST be read and recorded in the administrator's reserved namespace alone, so an id a key issuer recorded in its own namespace is no record here and changes none of these answers. A request whose issuance id or body is not admitted, or which carries no `Expected-Registry-Authority` header, MUST be refused `422` before any database work. An id holding an encoded `/` (`%2F`) names a path no route serves, and is answered `404` with nothing changed. A request whose `Expected-Registry-Authority` differs from the registry's own authority principal MUST be refused `412` with code `authority_mismatch` and `registry_authority` after it is admitted and before any database work, minting and reading nothing; no other form of the header MUST proceed. A request whose issuance id has no record in that namespace MUST mint one key, persisting the key and its issuance record in one transaction, and answer `201` with `registry_authority`, `issuance_id`, the key's `id`, `name`, `scope`, `created_at` and `revoked_at`, and its secret, `key`. A request whose issuance id minted a key whose name and scope equal its normalized input MUST be answered `200` with that key's receipt — the same fields without `key`, its current `revoked_at` included — whatever has happened to the key since, its revocation and the issuance's withdrawal included; one whose input differs MUST be answered `409` with code `issuance_conflict`; and one whose issuance id was withdrawn with no key MUST be answered `409` with code `issuance_withdrawn`; none of these MUST mint or change anything. The `201`, the `200` receipt and the `412` refusal MUST carry `registry_authority`, the authority principal the registry's signed descriptor names, derived from the same configured signer; the `401`, `409`, `422` and `503` answers MUST NOT carry it, keeping their shapes. Concurrent requests under one issuance id of that namespace MUST serialize on that id through the database's own lock — on SQLite a bounded `BEGIN IMMEDIATE` on connections of the route's own over the registry's database, never a connection another session shares — so at most one key is ever minted under it and each other request waits and is answered from the committed record as above, never refused for being in flight. A request whose wait for that lock, or for one of those connections, exceeds its bound MUST roll back only its own transaction and be answered `503` with code `issuance_busy` and `Retry-After`, an uncertain outcome its caller resolves only by repeating it under the same issuance id. A request whose issuance id or body is not admitted MUST be refused `422` before a repeat is recognised, and a repeat MUST be recognised before a conflict is judged. An issuance id MUST stay bound to what it recorded for the life of the registry's records. The issuance record MUST hold no key secret or hash and no copy of the request. The route MUST NOT answer `404` itself. The registry MUST log, never a secret or hash, `[API_KEY] minted key id=… name=… scope=… issuance=…` for a mint, `[API_KEY] issuance repeated issuance=… key id=…` for a receipt, and `[API_KEY] issuance refused issuance=… reason=conflict`, `reason=withdrawn` or `reason=busy` for a refusal.

#### Scenario: An issuance mints once

- **WHEN** a caller puts `{"name": "storefront-a", "scope": "write"}` under issuance id `case-first-01`
- **THEN** the registry answers `201` with a write-scoped key, its id and its secret, and stores one key and one issuance record

#### Scenario: A lost reply is recovered without the secret

- **WHEN** the `201` of an issuance is lost and the caller repeats the same request under the same issuance id
- **THEN** the registry answers `200` with the receipt of the key the first request minted, with no `key` field, and no second key exists

#### Scenario: Concurrent requests resolve to one key

- **WHEN** two requests under one issuance id with the same input reach the registry while the first has inserted and not committed
- **THEN** exactly one key is minted, one request is answered `201` with its secret and the other `200` with its receipt, on SQLite and on PostgreSQL

#### Scenario: A lock wait expires

- **WHEN** an issuance request waits for the lock of an issuance in flight under the same id beyond its bound
- **THEN** it is answered `503` `issuance_busy` and mints nothing, and an exact repeat after the first commits is answered from the one key minted

#### Scenario: An issuance answer names its registry

- **WHEN** two registries of distinct authorities each answer an issuance
- **THEN** each answer's `registry_authority` is the authority principal that registry's signed descriptor names

#### Scenario: A request meant for another registry is refused before effect

- **WHEN** two registries of distinct authorities each hold key 42, and an issuance, a withdrawal and a revocation of key 42 reach one of them stating the other's authority in `Expected-Registry-Authority`
- **THEN** each is refused `412` `authority_mismatch` naming the answering registry's own authority, and no key is minted, no issuance withdrawn and no key revoked

#### Scenario: A repeat after revocation reports it

- **WHEN** the key an issuance minted has been revoked through `DELETE /admin/api-keys/{key_id}` and the issuance is repeated
- **THEN** the registry answers `200` with the receipt carrying the key's `revoked_at`, and mints nothing

#### Scenario: Other input under an issuance id is refused

- **WHEN** a caller repeats an issuance id with a scope or name other than the one it minted
- **THEN** the registry answers `409` `issuance_conflict` and writes nothing

#### Scenario: An issuance request omits its scope

- **WHEN** a caller puts `{"name": "storefront-a"}` under an issuance id
- **THEN** the registry answers `422` and writes nothing

#### Scenario: A repeat after a restart

- **WHEN** the registry restarts between an issuance and its repeat
- **THEN** the repeat is answered `200` with the receipt of the original key
