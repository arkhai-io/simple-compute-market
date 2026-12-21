## ADDED Requirements

### Requirement: A key issuer is admitted only to its own write-key operations

The registry MUST admit a key issuer, a principal `REGISTRY_KEY_ISSUERS` pins under a subject, only to three operations, each admitted through its admission core under the version 3 profile in the role `key-issuer`, resource-bound and resolving an exact retry by re-running its handler: `PUT /key-issuer/api-keys/issuances/{issuance_id}` (`api_key.issuance.issue`), `DELETE /key-issuer/api-keys/issuances/{issuance_id}` (`api_key.issuance.withdraw`) and `DELETE /key-issuer/api-keys/{key_id}` (`api_key.revoke`). The role `key-issuer` MUST admit only principals `REGISTRY_KEY_ISSUERS` pins, refusing any other with the admission core's signed `403`, and no other route MUST admit it; every other role's trust MUST be unchanged. These routes MUST NOT read `Authorization` or accept the administrator key, and the administrator routes MUST NOT admit a signed issuer, so neither path falls back to the other. A request whose `Market-Audience` does not name the registry's own principal MUST be refused with the signed `421` `audience_mismatch` before admission, reading and writing nothing. The issuance MUST accept only the body `{"name", "scope"}`, `name` of 1 to 128 characters after stripping and `scope` exactly `write`, refusing any other scope, a missing one, an unknown field or a malformed issuance id with `422` before any database work. The operations MUST run on the same issuance, withdrawal, serialization and conditional revocation the administrator's key issuance runs on, within the issuer's own namespace, with its answers and refusals: the `201` carrying the secret answering only the request that minted, every repeat answering the `200` receipt that has no secret field, `409` `issuance_conflict` and `issuance_withdrawn`, and `503` `issuance_busy` and `revocation_busy` with `Retry-After`. Every answer MUST be signed by the registry, and the replay store MUST NOT record any of their bodies. The administrator's key routes, their answers and the rows they wrote MUST be unchanged. With `REGISTRY_KEY_ISSUERS` absent or empty, every request to these routes MUST be refused as not trusted.

#### Scenario: An issuer mints a write key and recovers a lost reply

- **WHEN** a pinned issuer signs `PUT /key-issuer/api-keys/issuances/conn-01` with `{"name": "storefront-a", "scope": "write"}`, loses the `201`, and repeats the request under the same request id and again under a new one
- **THEN** the registry mints one write key, answers the first request `201` with its secret, answers both repeats `200` with a receipt naming the same key and carrying no secret field, and records no answer body in the replay store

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

The registry MUST treat an issuer subject as a stable owned subject whose principals change only by the identity capability's two-proof rotation. At startup, in one all-or-nothing transaction, it MUST apply each valid rotation first, in subject and nonce order, then bind each configured subject's principals as primary the first time the subject is configured, MUST refuse at startup, naming the entry, a principal bound under another subject and any other defect in the configured values, and MUST hold a subject unreconciled, refusing all its requests and logging its cause at every startup while serving every other subject and route, unless it is reconciled, which it is only when each pinned principal is bound under it and unretired, or retired beside a reconciled primary, and nothing in the configuration contradicts the record; every other subject with a record or a configured artifact is held, among them a configured principal the record does not bind, a subject with recorded principals and none pinned, no recorded primary among the pinned principals, and a valid unapplied expired artifact whose current principal the record still holds; it MUST NOT overwrite durable state to reconcile, MUST NOT treat absent restored state as first provisioning, MUST NOT resume a subject with no record, and MUST resume a held subject with a record only through a valid unexpired two-proof rotation whose current principal the record binds under it as primary, never through an overlap principal, leaving at most one overlap open. It MUST admit an issuer request only for a principal both pinned in the current configuration and, at the request's time, primary or in an overlap that has not reached its end, never judged by stored state alone, refusing any other with `403` `issuer_identity_conflict` after the request is validated and before any other database read, writing nothing. Removing a pin or a subject from the configuration MUST refuse its later requests, MUST NOT revoke its keys or free the principal for another subject, and MUST let re-pinning a principal that is still primary or in overlap resume its records, and MUST NOT admit a retired principal even when pinned, although its pin alone MUST NOT disable a reconciled replacement. A rotation MUST be delivered as a rotation request in `REGISTRY_KEY_ISSUER_ROTATIONS`, verified with both proofs over one intent naming the subject, its active current principal, a replacement bound nowhere, and this registry's `REGISTRY_AUTHORITY_ID` as the authority, with an overlap of at most 86 400 seconds, no other overlap open, and an expiry at most 86 400 seconds ahead of the registry's clock when it would apply; one without both valid proofs, naming another authority, or beyond those bounds MUST be refused at startup, naming it, and one unapplied past its expiry MUST be skipped and logged, never applied. An applied rotation MUST record the current principal as an overlap until the earlier of the application time plus the overlap and the artifact's expiry, and then as retired permanently. An artifact already recorded by subject, nonce and intent hash MUST be a no-op at every later startup, whatever its expiry or presence in the configuration, MUST NOT reopen authority or rebind a retired or removed principal, and a different intent under a recorded nonce MUST be refused. Concurrent startups MUST serialize, the later changing nothing. The registry MUST NOT provide another operation, an administrator fallback or an automatic key revocation for rotation.

#### Scenario: An issuer rotates with both proofs

- **WHEN** the operator delivers a rotation request signed by an issuer's active principal and its replacement, and pins the replacement
- **THEN** startup applies it once, logs it, the replacement serves the issuer's issuances and keys, and the current principal retires after the overlap

#### Scenario: A rotation and its replacement arrive in one restart

- **WHEN** the operator pins the replacement and delivers its valid artifact in one restart
- **THEN** startup applies the rotation before checking the pins, reconciles the subject, and the replacement serves

#### Scenario: A stale or restored artifact

- **WHEN** the registry starts with a valid artifact past its expiry that the record never applied, or after a restore that left the record holding its current principal active
- **THEN** the artifact is skipped and logged, the subject is held unreconciled and refused, every other route and subject serves, and nothing is rebound or overwritten

#### Scenario: A retired principal is still pinned

- **WHEN** a retired principal remains pinned beside a reconciled primary
- **THEN** startup accepts, the retired principal is refused by request, and the primary serves

#### Scenario: A lost record is not first provisioning

- **WHEN** a restore leaves no record for a subject whose configuration shows a rotation
- **THEN** the subject is held unreconciled, not bound again, and never resumed by an artifact, its keys retired through the administrator routes, and a new party provisioned only under a new subject name by explicit configuration

#### Scenario: A new principal is pinned without a rotation

- **WHEN** the operator pins a principal the record does not bind for a subject with bound principals, with no rotation request, including after the old key is lost
- **THEN** the subject is held unreconciled and its requests refused, naming the entry in the log, and its records are untouched

#### Scenario: A rotation lacks a proof

- **WHEN** a configured rotation request lacks a valid proof of either principal
- **THEN** startup refuses, naming the entry, and nothing is written

#### Scenario: A rotation's expiry is too far ahead

- **WHEN** an unapplied artifact's expiry is more than 86 400 seconds ahead of the registry's clock at startup
- **THEN** startup refuses, naming the entry, and an applied artifact's overlap ends no later than its expiry

#### Scenario: A held subject resumes only through its primary

- **WHEN** a held subject with a record receives a valid unexpired two-proof artifact whose current principal is an overlap or retired principal
- **THEN** it is not resumed, no overlap is promoted or opened, and it stays held

#### Scenario: No primary is pinned

- **WHEN** the pinned principals of a subject with a record include no recorded primary
- **THEN** the subject is held unreconciled and its requests refused

#### Scenario: Startup repeats

- **WHEN** the registry restarts with a rotation request it already applied, whether the request is still configured, expired, or removed
- **THEN** nothing is applied again, no retired or removed principal is rebound, and a different intent under the same nonce is refused

#### Scenario: Registries start concurrently

- **WHEN** two replicas start together against one database with the same rotation request
- **THEN** one applies it and the other finds it applied and changes nothing

#### Scenario: A subject's name is reused by a new party

- **WHEN** a subject with bound principals is configured with only principals it never bound
- **THEN** the subject is held unreconciled and refused and the former issuer's ids and keys are untouched

#### Scenario: A principal is moved to another subject

- **WHEN** a principal bound under one subject is pinned under another
- **THEN** startup refuses, and neither subject's records are reached

#### Scenario: A pin is removed and re-pinned

- **WHEN** an issuer's pin is removed and later pinned again under the same subject
- **THEN** requests are refused while it is absent, and the principal resumes the subject's records once re-pinned, and under another subject it is refused

### Requirement: Key issuers are configured as public settings

The registry MUST read `REGISTRY_KEY_ISSUERS` as a JSON list of entries, each naming a `subject` matching `^[a-z0-9][a-z0-9-]{0,62}$`, its pinned `principals` as complete principals, and an integer `max_live_keys` of at least 1 with no default, and MUST treat it as public configuration carried in its profile and chart values, never in a Secret. The registry MUST read `REGISTRY_KEY_ISSUER_ROTATIONS` as a JSON list of rotation requests, also public configuration. Startup MUST refuse, naming the entry, a malformed entry or an unknown member, a subject not matching the pattern, a duplicate subject, an empty or malformed principal list, a principal under two subjects, a missing or invalid `max_live_keys`, a rotation configured while `REGISTRY_AUTHORITY_ID` is unset, and a defect in the configured values that the identity requirement refuses.

#### Scenario: An entry has no bound

- **WHEN** the registry starts with an entry naming a subject and principals but no `max_live_keys`
- **THEN** startup refuses, naming the entry, and the registry does not serve

### Requirement: The key issuer contract is recorded in versioned artifacts

The registry package MUST carry `core_registry/contract_data/api-key-issuer.v1.openapi.json`, the three issuer operations' OpenAPI with `info.version` `"1"`, their signed security, bodies and every refusal, and `api-key-issuer.v1.cases.json`, recorded cases replayed over HTTP with every principal and signer a named binding and no secret recorded, and MUST declare the version it serves. A registry test on both dialects MUST fail when the served OpenAPI of these operations differs from the committed document, and MUST replay every case against the served registry. A breaking version MUST add its own files and its own path beside v1.

#### Scenario: The served contract drifts

- **WHEN** an issuer route's answer schema changes without the committed document changing
- **THEN** the contract test fails, naming the difference
