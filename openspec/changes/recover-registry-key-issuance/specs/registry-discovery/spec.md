## ADDED Requirements

### Requirement: Administrator keys are issued, listed and revoked behind the administrator key

The registry MUST serve its key routes only to a request carrying `Authorization: Bearer` with its administrator key, `REGISTRY_ADMIN_API_KEY`, as its other `/admin` routes are, refusing any other with `401` and changing nothing, and answering them unsigned; a request whose body is read as JSON, sent with a JSON content type or with none, and does not parse is refused `422` before the key is checked, the framework parsing such a body ahead of its dependencies, and changes nothing. `POST /admin/api-keys` MUST mint a key from `{"name", "scope"}`, `scope` `read` or `write` and `read` when absent, and answer `201` with the key's id, name, scope, creation time and its secret, `key`. A key's secret MUST be returned only in the answer to the request that minted it, and the registry MUST store only its SHA-256 hash, never the secret. `GET /admin/api-keys` MUST list every key, revoked ones included, by id, name, scope, creation and revocation time, never its secret or hash. `DELETE /admin/api-keys/{key_id}` MUST revoke exactly that key by setting its revocation time only while it has none, in one conditional write in a transaction of its own — on SQLite a bounded `BEGIN IMMEDIATE` on the issuance route's connections over the registry's database, never a connection another session shares — keeping the row, and answer `204` with no body, so that concurrent and repeated revocations of a key answer `204` and keep its first revocation time; it MUST answer `404` for an unknown id. A revocation whose wait for that lock, or for a connection of those the route holds of its own, exceeds its bound MUST roll back only its own transaction, change no row, and be answered `503` with code `revocation_busy` and `Retry-After`, an uncertain outcome its caller resolves by repeating the same revocation. A revocation carrying `Expected-Registry-Authority` that differs from the registry's own authority principal MUST be refused `412` with code `authority_mismatch` and `registry_authority` before any database work, revoking nothing; one without the header MUST be answered as above. Minting MUST log the key's id and name, and only the revocation that set a key's revocation time MUST log its id and name, never a secret or hash.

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

- **WHEN** a request to any key route carries no bearer key or a wrong one
- **THEN** it is refused `401` and no key is minted, revoked, issued or withdrawn

#### Scenario: A key route is called with a JSON body that does not parse

- **WHEN** a request to a key route that takes a JSON body carries, with a JSON content type or with none, a body that does not parse as JSON, with or without the administrator key
- **THEN** it is refused `422` and nothing is minted, revoked, issued or withdrawn

### Requirement: A key issuance is recovered by its issuance id without a second key

The registry MUST serve `PUT /admin/api-keys/issuances/{issuance_id}` behind the administrator key, taking `{"name", "scope"}` with `scope` required, `read` or `write`, `name` of 1 to 128 characters after its surrounding whitespace is stripped, and no other field. An issuance id MUST match `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$` and MUST be compared exactly; a request whose issuance id or body is not admitted, or which carries no `Expected-Registry-Authority` header, MUST be refused `422` before any database work. A request whose `Expected-Registry-Authority` differs from the registry's own authority principal MUST be refused `412` with code `authority_mismatch` and `registry_authority` after it is admitted and before any database work, minting and reading nothing; no other form of the header MUST proceed. A request whose issuance id has no record MUST mint one key, persisting the key and its issuance record in one transaction, and answer `201` with `registry_authority`, `issuance_id`, the key's `id`, `name`, `scope`, `created_at` and `revoked_at`, and its secret, `key`. A request whose issuance id minted a key whose name and scope equal its normalized input MUST be answered `200` with that key's receipt — the same fields without `key`, its current `revoked_at` included — whatever has happened to the key since, its revocation and the issuance's withdrawal included; one whose input differs MUST be answered `409` with code `issuance_conflict`; and one whose issuance id was withdrawn with no key MUST be answered `409` with code `issuance_withdrawn`; none of these MUST mint or change anything. The `201`, the `200` receipt and the `412` refusal MUST carry `registry_authority`, the authority principal the registry's signed descriptor names, derived from the same configured signer; the `401`, `409`, `422` and `503` answers MUST NOT carry it, keeping their shapes. Concurrent requests under one issuance id MUST serialize on that id through the database's own lock — on SQLite a bounded `BEGIN IMMEDIATE` on connections of the route's own over the registry's database, never a connection another session shares — so at most one key is ever minted under it and each other request waits and is answered from the committed record as above, never refused for being in flight. A request whose wait for that lock, or for one of those connections, exceeds its bound MUST roll back only its own transaction and be answered `503` with code `issuance_busy` and `Retry-After`, an uncertain outcome its caller resolves only by repeating it under the same issuance id. A request whose issuance id or body is not admitted MUST be refused `422` before a repeat is recognised, and a repeat MUST be recognised before a conflict is judged. An issuance id MUST stay bound to what it recorded for the life of the registry's records. The issuance record MUST hold no key secret or hash and no copy of the request. The route MUST NOT answer `404` itself. The registry MUST log, never a secret or hash, `[API_KEY] minted key id=… name=… scope=… issuance=…` for a mint, `[API_KEY] issuance repeated issuance=… key id=…` for a receipt, and `[API_KEY] issuance refused issuance=… reason=conflict`, `reason=withdrawn` or `reason=busy` for a refusal.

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

### Requirement: An issuance id is withdrawn without minting

The registry MUST serve `DELETE /admin/api-keys/issuances/{issuance_id}` behind the administrator key, admitting the issuance id and refusing a missing or mismatched `Expected-Registry-Authority` as the issuance route does. It MUST NOT mint and MUST NOT revoke. It MUST serialize against an issuance under the same id as the issuance route does, and a wait beyond its bound, for that lock or for one of the issuance route's connections, MUST be answered `503` `issuance_busy`. Where the id minted a key, it MUST record the withdrawal's time once and answer `200` with `registry_authority`, `issuance_id`, `withdrawn_at` and `key`, the key's exact original id, name, scope and creation time with its current `revoked_at`, leaving the key as it is. Where the id has no record, it MUST record the id withdrawn with no key and answer `200` with `registry_authority`, `issuance_id`, `withdrawn_at` and `key` null, and every later issuance request under that id MUST be refused `409` `issuance_withdrawn`. A repeated withdrawal MUST answer the same record. The route MUST NOT answer `404` itself. The registry MUST log `[API_KEY] issuance withdrawn issuance=… key id=…`, or `key none`, never a secret or hash.

#### Scenario: A withdrawal closes an id with no key

- **WHEN** a caller withdraws an issuance id nothing was minted under, and an issuance request under that id arrives afterwards
- **THEN** the withdrawal answers `200` with `key` null, and the later request is refused `409` `issuance_withdrawn` and mints nothing

#### Scenario: A withdrawal reports a key an earlier issuance minted

- **WHEN** a caller withdraws an issuance id that minted a key
- **THEN** the registry answers `200` with that key's original metadata, the key stays usable until revoked through `DELETE /admin/api-keys/{key_id}`, and a repeat of the original issuance is answered `200` with its receipt

#### Scenario: A withdrawal races an issuance in flight

- **WHEN** a withdrawal arrives while an issuance under the same id has inserted and not committed
- **THEN** the withdrawal waits for it and answers with the key it minted

#### Scenario: An issuance races a withdrawal in flight

- **WHEN** an issuance request arrives while a withdrawal of the same id with no key has inserted and not committed
- **THEN** the issuance is refused `409` `issuance_withdrawn` and no key is minted

### Requirement: The key issuance contract is recorded in versioned artifacts

The registry package MUST carry `api-key-issuance.v1.openapi.json`, the OpenAPI document of the external consumer's recovery operations — the issuance route, the withdrawal route and `DELETE /admin/api-keys/{key_id}` — with `info.version` `"1"`, stating each operation's bearer authorization, its `Expected-Registry-Authority` header, and every answer with its schema, the `401`, `409`, `412`, `422` and `503` refusals and the revocation's bodyless `204` and its `404` included, `registry_authority` on the `201`, the `200` answers and the `412` alone, and no other route; and `api-key-issuance.v1.cases.json`, recorded cases of requests each with its expected answer or a lost response, covering a first issue, an exact replay, a conflict, a withdrawn id with no key, an issuance minted then withdrawn, a lost response, an unauthorized request on each operation, a malformed issuance id, a malformed request under an id that minted, a revocation and its repeat after a lost answer, a revocation of an unknown key, a request without the authority header on each operation, and two registries holding the same key id, each operation stating the other's authority refused `412`. Each recorded request MUST state its headers, `Expected-Registry-Authority` included wherever its operation requires it; a value the replayer supplies — the administrator key, and the authority principal of the registry under test or of the other registry — MUST be a named binding the replayer resolves, never a recorded value. Every value in them MUST be synthetic, and no secret or real administrator credential MUST be recorded. The package MUST declare the exact contract versions the registry serves. The registry's tests MUST fail when the OpenAPI the registry serves for a served version's operations differs from that version's committed document, and MUST replay every served version's cases over HTTP against the registry on SQLite and PostgreSQL, checking generated values by type and pattern, and checking that no repeat answer carries a secret field. A change that breaks the contract MUST add a new version on a path of its own beside the earlier one rather than change it, and the earlier version's routes and behaviour MUST stay served while it is supported.

#### Scenario: The served contract drifts

- **WHEN** a change alters the issuance routes' served OpenAPI without changing the committed document
- **THEN** the registry's tests fail naming the difference

#### Scenario: The recorded cases replay

- **WHEN** the registry's tests replay `api-key-issuance.v1.cases.json`
- **THEN** every step answers as recorded, a lost response's repeat answering the receipt of the key its first step minted

#### Scenario: A breaking version is added

- **WHEN** a change breaks the issuance contract
- **THEN** it adds a new version's documents and path beside v1, the package declares both served, and the tests hold each served version to its own documents
