## ADDED Requirements

### Requirement: Administrator keys are issued, listed and revoked behind the administrator key

The registry MUST serve its key routes only to a request carrying `Authorization: Bearer` with its administrator key, `REGISTRY_ADMIN_API_KEY`, as its other `/admin` routes are, refusing any other with `401` and changing nothing, and answering them unsigned. `POST /admin/api-keys` MUST mint a key from `{"name", "scope"}`, `scope` `read` or `write` and `read` when absent, and answer `201` with the key's id, name, scope, creation time and its secret, `key`. A key's secret MUST be returned only in the answer to the request that minted it, and the registry MUST store only its SHA-256 hash, never the secret. `GET /admin/api-keys` MUST list every key, revoked ones included, by id, name, scope, creation and revocation time, never its secret or hash. `DELETE /admin/api-keys/{key_id}` MUST revoke exactly that key by setting its revocation time, keeping the row, answer `204`, leave an already-revoked key's revocation time as it is, and answer `404` for an unknown id. Minting and revoking MUST log the key's id and name, never its secret or hash.

#### Scenario: A key is minted manually

- **WHEN** an operator posts `{"name": "ops-laptop"}` to `POST /admin/api-keys` with the administrator key
- **THEN** the registry answers `201` with a read-scoped key and its secret, stores only the secret's hash, and no later answer carries that secret

#### Scenario: A key is revoked by its id

- **WHEN** an operator deletes `/admin/api-keys/{key_id}` for a key that exists, and then again
- **THEN** both answer `204`, the key keeps its first revocation time, and the list shows it revoked

#### Scenario: A key route is called without the administrator key

- **WHEN** a request to any key route carries no bearer key or a wrong one
- **THEN** it is refused `401` and no key is minted, revoked, issued or withdrawn

### Requirement: A key issuance is recovered by its issuance id without a second key

The registry MUST serve `PUT /admin/api-keys/issuances/{issuance_id}` behind the administrator key, taking `{"name", "scope"}` with `scope` required, `read` or `write`, `name` of 1 to 128 characters after its surrounding whitespace is stripped, and no other field. An issuance id MUST match `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$` and MUST be compared exactly; a request whose issuance id or body is not admitted MUST be refused `422` before any database work. A request whose issuance id has no record MUST mint one key, persisting the key and its issuance record in one transaction, and answer `201` with `issuance_id`, the key's `id`, `name`, `scope`, `created_at` and `revoked_at`, and its secret, `key`. A request whose issuance id minted a key whose name and scope equal its normalized input MUST be answered `200` with that key's receipt — the same fields without `key`, its current `revoked_at` included — whatever has happened to the key since, its revocation and the issuance's withdrawal included; one whose input differs MUST be answered `409` with code `issuance_conflict`; and one whose issuance id was withdrawn with no key MUST be answered `409` with code `issuance_withdrawn`; none of these MUST mint or change anything. Concurrent requests under one issuance id MUST serialize on that id, so at most one key is ever minted under it and each other request is answered from the committed record as above, never with a refusal for being concurrent. An issuance id MUST stay bound to what it recorded for the life of the registry's records. The issuance record MUST hold no key secret or hash and no copy of the request. The route MUST NOT answer `404` itself. The registry MUST log, never a secret or hash, `[API_KEY] minted key id=… name=… scope=… issuance=…` for a mint, `[API_KEY] issuance repeated issuance=… key id=…` for a receipt, and `[API_KEY] issuance refused issuance=… reason=conflict` or `reason=withdrawn` for a refusal.

#### Scenario: An issuance mints once

- **WHEN** a caller puts `{"name": "storefront-a", "scope": "write"}` under issuance id `case-first-01`
- **THEN** the registry answers `201` with a write-scoped key, its id and its secret, and stores one key and one issuance record

#### Scenario: A lost reply is recovered without the secret

- **WHEN** the `201` of an issuance is lost and the caller repeats the same request under the same issuance id
- **THEN** the registry answers `200` with the receipt of the key the first request minted, with no `key` field, and no second key exists

#### Scenario: Concurrent requests resolve to one key

- **WHEN** two requests under one issuance id with the same input reach the registry while the first has inserted and not committed
- **THEN** exactly one key is minted, one request is answered `201` with its secret and the other `200` with its receipt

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

The registry MUST serve `DELETE /admin/api-keys/issuances/{issuance_id}` behind the administrator key, admitting the issuance id as the issuance route does. It MUST NOT mint and MUST NOT revoke. It MUST serialize against an issuance under the same id. Where the id minted a key, it MUST record the withdrawal's time once and answer `200` with `issuance_id`, `withdrawn_at` and `key`, the key's exact original id, name, scope and creation time with its current `revoked_at`, leaving the key as it is. Where the id has no record, it MUST record the id withdrawn with no key and answer `200` with `key` null, and every later issuance request under that id MUST be refused `409` `issuance_withdrawn`. A repeated withdrawal MUST answer the same record. The route MUST NOT answer `404` itself. The registry MUST log `[API_KEY] issuance withdrawn issuance=… key id=…`, or `key none`, never a secret or hash.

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

The registry package MUST carry `api-key-issuance.v1.openapi.json`, the OpenAPI document of the issuance and withdrawal routes with `info.version` `"1"`, and `api-key-issuance.v1.cases.json`, recorded cases of requests each with its expected answer or a lost response, covering a first issue, an exact replay, a conflict, a withdrawn id with no key, an issuance minted then withdrawn, and a lost response. Every value in them MUST be synthetic. The registry's tests MUST fail when the OpenAPI the registry serves for these routes differs from the committed document, and MUST replay every case against the registry on SQLite and PostgreSQL, checking generated values by type and pattern. A change that breaks the contract MUST add a new version beside the earlier one rather than change it.

#### Scenario: The served contract drifts

- **WHEN** a change alters the issuance routes' served OpenAPI without changing the committed document
- **THEN** the registry's tests fail naming the difference

#### Scenario: The recorded cases replay

- **WHEN** the registry's tests replay `api-key-issuance.v1.cases.json`
- **THEN** every step answers as recorded, a lost response's repeat answering the receipt of the key its first step minted
