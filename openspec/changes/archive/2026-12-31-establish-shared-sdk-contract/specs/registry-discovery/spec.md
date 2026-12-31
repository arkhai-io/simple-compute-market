## ADDED Requirements

### Requirement: Discovery's behaviour is recorded in examples

The registry package MUST carry, beside its specification, examples of what the specification cannot express about reading listings, each stating the exact request a client sends and the verified answer or refusal it receives. They MUST cover an omitted and an empty status, an empty filter value, an unknown filter and a `strict.` override of one, a filter-specification ETag, a page shorter than its total, one listing ID at two registries and at two addresses of one registry, and inputs refused before signing. Every value in them MUST be synthetic. The registry's tests MUST replay them through its client.

#### Scenario: A search omits its status, then empties it

- **WHEN** the examples search with `status` omitted and then with `status=`
- **THEN** the first answer holds open listings alone and the second holds listings of every status

#### Scenario: A filter the registry does not know

- **WHEN** an example sends a filter, or a `strict.` override of one, that the registry's filter specification does not name
- **THEN** the answer is a verified 400

#### Scenario: Two registries hold one listing ID

- **WHEN** two registries of different authorities answer with the same listing ID
- **THEN** the example expects both publications, each with the authority that signed it and the address it was read from

#### Scenario: An input cannot form the request

- **WHEN** an example supplies a publisher scheme with no identifier, or a listing ID that is not one path segment
- **THEN** the expected outcome is a refusal before anything is signed or sent

### Requirement: The filter specification's ETag is its body's

The registry's answer to a filter-specification read MUST carry an `ETag` header whose value is the body's `etag`.

#### Scenario: A client caches the filter specification

- **WHEN** a client reads the filter specification
- **THEN** the `ETag` header and the body's `etag` name the same version, which a search sent under it accepts

## MODIFIED Requirements

### Requirement: The key issuance contract is recorded in versioned artifacts

The registry's specification, which [service-api-contracts](../service-api-contracts/spec.md) governs, MUST state for the recovery operations — the issuance route, the withdrawal route and `DELETE /admin/api-keys/{key_id}` — each operation's bearer authorization, its `Expected-Registry-Authority` header, and every answer with its schema, the `401`, `409`, `412`, `422` and `503` refusals and the revocation's bodyless `204` and its `404` included, `registry_authority` on the `201`, the `200` answers and the `412` alone. The registry package MUST carry `api-key-issuance.v1.cases.json`, recorded cases of requests each with its expected answer or a lost response, covering a first issue, an exact replay, a conflict, a withdrawn id with no key, an issuance minted then withdrawn, a lost response, an unauthorized request on each operation, a malformed issuance id, a malformed request under an id that minted, a revocation and its repeat after a lost answer, a revocation of an unknown key, a request without the authority header on each operation, and two registries holding the same key id, each operation stating the other's authority refused `412`. Each recorded request MUST state its headers, `Expected-Registry-Authority` included wherever its operation requires it; a value the replayer supplies — the administrator key, and the authority principal of the registry under test or of the other registry — MUST be a named binding the replayer resolves, never a recorded value. Every value in them MUST be synthetic, and no secret or real administrator credential MUST be recorded. Each version the registry serves MUST have a cases file of its own, named by its version, and no separate list of versions is kept. The registry's tests MUST replay every cases file the package carries over HTTP against the registry on SQLite and PostgreSQL, failing for a case whose operation the specification does not declare, holding each answer to the specification, checking generated values by type and pattern, and checking that no repeat answer carries a secret field. A change that breaks the contract MUST add a new version on a path of its own beside the earlier one rather than change it, and the earlier version's routes and behaviour MUST stay served while it is supported.

#### Scenario: The served contract drifts

- **WHEN** a change makes an issuance route answer a status or a body the registry's specification does not state for it
- **THEN** the replay of the recorded cases fails, naming the operation and the difference

#### Scenario: The recorded cases replay

- **WHEN** the registry's tests replay `api-key-issuance.v1.cases.json`
- **THEN** every step answers as recorded, a lost response's repeat answering the receipt of the key its first step minted

#### Scenario: A breaking version is added

- **WHEN** a change breaks the issuance contract
- **THEN** it adds a new version's operations on a path beside v1's in the specification, with a cases file of their own beside v1's, and the tests replay both files

#### Scenario: A version loses a route while its cases remain

- **WHEN** a change removes an issuance operation from the specification and leaves its version's cases file in the package
- **THEN** the replay of that file fails, naming the operation
