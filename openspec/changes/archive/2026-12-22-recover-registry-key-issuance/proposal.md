# Recover registry key issuance

## Why

A caller automating storefront setup mints a registry write key through the
administrator key route, `POST /admin/api-keys`. The registry stores only the key's
hash and returns its secret once, in that reply. A lost reply can leave the caller
with neither the key's id nor its secret. Listing the keys after a timeout cannot
rule out a mint still in flight, and cannot tell which key is the caller's, since
names are not unique. Minting again may leave a second usable write key.

## What Changes

- A caller names its issuance with an **issuance id** and mints through its own
  idempotent route, `PUT /admin/api-keys/issuances/{issuance_id}`, behind the same
  administrator authorization as the other key routes. A registry that does not
  serve it refuses it before minting (design D1).
- The request that mints answers 201 carrying the secret, once. Every exact repeat
  answers 200 with a receipt that has no secret field: the key's id, name, scope,
  creation and revocation times (D2).
- The issuance id and its key are persisted together in a minimal record holding no
  key material, so concurrent attempts, a lost reply and a restart all resolve to the
  original key; other input under the same id is refused, writing nothing; an id
  stays bound permanently (D3–D7). Concurrent attempts serialize through each
  engine's own lock, on SQLite a bounded `BEGIN IMMEDIATE` on connections of the
  routes' own over the same database file; a lock wait that expires is answered
  `503 issuance_busy`, an uncertain outcome repeated under the same id (D5).
- A caller binds its issuance to the registry's authority principal, its origin and
  its credential context, and every recovery request — issuance, withdrawal and
  exact-key revoke — states that principal in `Expected-Registry-Authority`; a
  registry of another authority refuses it `412 authority_mismatch` before any
  database work. The answers that name a key, and that refusal, carry the
  registry's authority principal (D1's R5, D2).
- `DELETE /admin/api-keys/issuances/{issuance_id}` withdraws an issuance id without
  minting or revoking: it reports the key an earlier mint made, or closes the id so
  no later request mints under it (D13).
- A key whose secret was lost is retired through the existing exact-key
  `DELETE /admin/api-keys/{id}`, and replaced under a new issuance id. That route
  sets a key's revocation time through one conditional write in a transaction of its
  own — on SQLite on the issuance routes' connections — so the time a caller reads
  back never changes; a lock wait that expires is answered `503 revocation_busy`, and
  an optional `Expected-Registry-Authority` refuses a revoke meant for another
  registry (D11).
- The registry's key routes are specified: the manual route, listing, hash-only
  storage and the one-time secret as they are, and revocation with its first time
  kept, beside the issuance routes.
- The contract of the external consumer's recovery operations — issuance, withdrawal and the
  exact-key revoke — is recorded in versioned, synthetic artifacts the registry
  package carries, with the versions it serves declared, and its tests hold every
  served version to them: an OpenAPI document and recorded cases (D14).

## Capabilities

### Modified Capabilities

- `registry-discovery`: adds "Administrator keys are issued, listed and revoked
  behind the administrator key", "A key issuance is recovered by its issuance id
  without a second key", "An issuance id is withdrawn without minting", and "The key
  issuance contract is recorded in versioned artifacts".

### New Capabilities

None.

## Non-Goals

- Do not change the manual `POST /admin/api-keys`, the list, scopes, hashing, the
  bootstrap seed, write admission or its attribution; tools using the manual route
  stay as they are. The revoke route answers a request without the authority header
  as it does today, but for the busy answer of its bounded lock wait; its write
  becomes conditional, on its own SQLite connection (D11).
- Do not change the served SQLite engine the other routes share; that is an unowned
  gap in the change index.
- Do not bind keys to signers; that is `bind-registry-write-keys-to-principals`'s.
- Do not add authorization, signing or a caller identity to the administrator
  routes, or return a secret anywhere but the minting reply.
- Do not add a registry-client call (D10).
- Do not prove registry admission, production configuration or live issuance; the
  evidence is the registry's local integration tests.

## Scope

This change is the registry's side of automated key issuance: the producer's HTTP
contract, its record, and its proof in local fixtures. The caller owns its approval
to create a key, the secure installation of the key it receives, and the cleanup of
what it set up; rules R1 to R5 (design D1) are what it relies on the registry for.

## Impact

- `core/registry`: an Alembic revision and the `api_key_issuances` model, the
  issuance and withdrawal routes, the mint function they share and their SQLite
  pool, the authority precondition, the conditional write of `set_revocation_time` on
  that pool, their entries in
  the admission core's unauthenticated mark (`core_registry.main`), the key lines'
  logging, `core_registry/contract_data/`, and integration tests on SQLite and
  PostgreSQL, the race tests on both, PostgreSQL's in `make test-registry-postgres`.
- `openspec/specs/registry-discovery/architecture.md`, `openspec/specs/marketplace-identity/architecture.md`'s
  list of unauthenticated administrator routes, and `docs/operator-handbook.md`.
- A registry release; no compatibility path, as `marketplace-v0.5.0` carried none of
  these forms (D8).

## New paths

- `core/registry/src/core_registry/alembic/versions/20261218_001_registry_api_key_issuances.py`
- `core/registry/src/core_registry/key_issuance.py`
- `core/registry/src/core_registry/api/key_issuance_routes.py`
- `core/registry/src/core_registry/contract_data/`
- `core/registry/src/core_registry/contract_data/api-key-issuance.v1.openapi.json`
- `core/registry/src/core_registry/contract_data/api-key-issuance.v1.cases.json`
- `core/registry/src/core_registry/contract_data/api-key-issuance.served.json`
- `core/registry/tests/integration/test_api_key_issuance.py`
- `core/registry/tests/integration/test_api_key_issuance_races.py`
- `core/registry/tests/integration/test_api_key_issuance_contract.py`

## Permanent documentation impact

- [ ] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: the issuance route beside the untouched manual route, the term "issuance id",
  the no-404 rule, and the callers' rules R1 to R5, to
  `openspec/specs/registry-discovery/spec.md` (the delta's added requirements),
  `openspec/specs/registry-discovery/architecture.md`, a new section "Recovering a key
  issuance", and `docs/operator-handbook.md`, a new section "Issuing a registry key by
  its issuance id"; the `Expected-Registry-Authority` precondition, its
  `412 authority_mismatch`, and its limit at a registry built before this change, to
  the same three.
- D2: the typed 201 and the secret-free 200 receipt, `registry_authority` on the
  answers that name a key and on the authority refusal, and no read route, to registry
  discovery's specification and "Recovering a key issuance".
- D3: the minimal issuance record, compared against the key row, and the strict
  request model, to registry discovery's specification and "Recovering a key
  issuance".
- D4: an issuance id bound permanently, to registry discovery's specification.
- D5: serialization on the issuance id through each engine's own lock, the loser
  answered from the record, and the busy answer, to
  registry discovery's specification and "Recovering a key issuance".
- D6: `issuance_conflict`, nothing written, to registry discovery's specification.
- D7: the issuance id's form and the shared namespace, to registry discovery's
  specification and the operator handbook's section.
- D8: the revision and its refused downgrade, to "Recovering a key issuance"; the
  ordering against signer binding has no permanent destination beyond its landing.
- D9: the issuance log lines, to registry discovery's specification and its
  architecture's "Attribution in the logs".
- D10: no permanent destination — no client call is added, and the contract artifacts
  of D14 are the interface.
- D11: retiring a lost secret by its exact key and replacing it under a new id, to the
  operator handbook's section and "Recovering a key issuance"; the conditional
  revoke keeping the first revocation time on its own SQLite connection, and its
  `503 revocation_busy`, to registry discovery's specification.
- D12: no permanent destination — the relation to `bind-registry-write-keys-to-principals`
  is recorded in that change's index row and is its design's to apply.
- D13: withdrawal, to registry discovery's specification, "Recovering a key issuance"
  and the operator handbook's section; the two routes to
  `openspec/specs/marketplace-identity/architecture.md`, "The admission core".
- D14: the versioned artifacts of the recovery operations, the served-version
  declaration, their drift, replay and wire tests and their versioning, to
  registry discovery's specification and "Recovering a key issuance".
- D15: no permanent destination — the implementation cadence is this change's plan.
- Principles the owner stated, candidates for the engineering guidance, for the
  owner to place at closeout: a retry resolves an operation only while the caller
  holds the authority that justified it, and afterwards a non-acting operation closes
  its identity (`adversarial-design.md`); a secret is delivered once, and a recovery
  path returns evidence whose type has no field for it (`adversarial-design.md`); a new
  idempotent form gets a route an older server refuses, not a field it ignores
  (`boundary-changes.md`); an identity once bound or closed never acts again
  (`implementation.md`, "Idempotent operations").
