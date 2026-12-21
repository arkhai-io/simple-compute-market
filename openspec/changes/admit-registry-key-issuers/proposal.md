## Why

A storefront connection service needs to issue and revoke dedicated publisher keys without holding every registry administrator power.

## What Changes

- Admit only configured key issuers, each a stable subject with pinned principals, signing under the existing version 3 request profile in a role of their own, `key-issuer`, on three signed routes of their own: an idempotent issuance of a write-scoped key under the issuer's own issuance id, its withdrawal, and the exact-key revoke of a key the issuer issued (design D1, D2, D5).
- Give every issuer its own namespace on `recover-registry-key-issuance`'s issuance record, apart from the administrator's reserved namespace, which keeps every existing row; an issuer reaches no other namespace's ids, outcomes or keys, through rotation, removal or name reuse included (D3, D4, D11).
- Reuse the producer's issuance machinery and its recovery and refusal semantics: one key per issuance id, the secret only in the minting reply, a secret-free receipt on every repeat, serialization through each engine's lock, busy answers, permanent ids and a revoke keeping its first time; the signed audience is the expected registry authority, and every answer is signed (D6, D7, D8).
- Bound each issuer's live keys by a number the operator configures, with no default, without blocking recovery (D9, D12).
- Keep the administrator surface unchanged, with no fallback from an issuer route to it (D10).
- Publish the issuer contract in versioned, synthetic artifacts the connection service pins, written from the producer's reviewed publication (D13).

## Capabilities

### Modified Capabilities

- `registry-discovery`: adds "A key issuer is admitted only to its own write-key operations", "A key issuer's issuances are isolated in its own namespace", "A key issuer's live keys are bounded by its configured limit", "A key issuer's identity holds through rotation, removal and name reuse", "Key issuers are configured as public settings", and "The key issuer contract is recorded in versioned artifacts".

## Non-goals

No general account access, administrator access, list, read, other delete or unrelated mint for an issuer; no change to the administrator routes or the rows they wrote; no revocation on an issuer's removal; no deployment, new marketplace application, Webapp component, new seller role, automatic publication, live credentials, real funds or production activation.

## Acceptance

Demonstrate allowed and denied operations, isolation across issuers and registries, exact key ownership, retries and recovery, wrong authority rejection, missing proof, concurrency at the bound, recovery at the bound, identity through rotation, removal and name reuse, the migration of existing rows into the reserved namespace, and compatibility. No manual administrator fallback, broad list, read, delete or unrelated mint access.

## Dependencies

`recover-registry-key-issuance`, the producer, owns the underlying routes, record and recovery contract. Planning waits until it has landed on `dev` with its contract artifacts reviewed and `dev` is merged into this change, which then records it in `Depends on` gating planning (design D15). No operation is implemented against an unreviewed publication. Do not alter that change's files.

## Impact

- `core/registry`: an Alembic revision after the producer's, adding the issuance namespace and the issuer identity record; the per-role trust in `core_registry.api.admission`; the setting `REGISTRY_KEY_ISSUERS`; the three signed issuer routes on the producer's issuance machinery parameterized by namespace; the log lines; `core_registry/contract_data/` issuer artifacts; and integration, race and contract tests on SQLite and PostgreSQL.
- `openspec/specs/registry-discovery/` (specification, architecture and configuration reference), `openspec/specs/marketplace-identity/architecture.md`'s roles, and `docs/operator-handbook.md`.
- A registry release; no compatibility path, as `marketplace-v0.5.0` carried none of these forms (D3).

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: the three signed issuer routes beside the unchanged administrator surface, and why they are distinct, to `openspec/specs/registry-discovery/spec.md` (the delta's added requirements) and `openspec/specs/registry-discovery/architecture.md`, a new section "Key issuers".
- D2: the subject, its pinned principals and the role `key-issuer`, to registry discovery's specification, "Key issuers", and `openspec/specs/marketplace-identity/architecture.md`'s roles; the term "key issuer", a principal a registry admits to its own write-key operations, distinct from an account issuer, to `docs/development/ARCHITECTURE.md`, "Terms".
- D3: the per-issuer namespace, the reserved administrator namespace, the identity record and the refused downgrade, to registry discovery's specification and "Key issuers".
- D4: ownership of a key by its namespace and the `404` for any other, to registry discovery's specification.
- D5: write scope only, to registry discovery's specification.
- D6: the signed audience as the expected authority, to registry discovery's specification and "Key issuers".
- D7: `RERUN` resolution and no recorded secret, to registry discovery's specification and "Key issuers".
- D8: the answers and the refusal order, to registry discovery's specification and the contract artifacts.
- D9: `REGISTRY_KEY_ISSUERS`, to registry discovery's specification and `openspec/specs/registry-discovery/configuration.md`.
- D10: the unchanged administrator surface and the operator's revocation of an issuer's keys, to registry discovery's specification and `docs/operator-handbook.md`, a new section "Admitting a registry key issuer".
- D11: identity through rotation, removal and name reuse, and the two-step rotation, to registry discovery's specification, "Key issuers" and the operator handbook's section.
- D12: the operator's live-key bound and its serialization, to registry discovery's specification, its configuration reference and the operator handbook's section.
- D13: the issuer contract artifacts, to registry discovery's specification and "Key issuers".
- D14: the issuer log lines, to registry discovery's architecture, "Attribution in the logs".
- D15: no permanent destination — the gate on the producer is this change's sequencing, recorded in its index row.
- D16: no permanent destination — the implementation cadence is this change's plan.
- Principle the owner stated, a candidate for the engineering guidance, for the owner to place at closeout: a principal admitted to a scoped authority reaches no other's records through rotation, removal or the reuse of a name (`adversarial-design.md`).
