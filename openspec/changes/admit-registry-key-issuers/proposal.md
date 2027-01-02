## Why

A storefront connection service needs to issue and revoke dedicated publisher keys without holding every registry administrator power.

## What Changes

- Admit only configured key issuers, each a stable subject with pinned principals that change only by the identity capability's two-proof rotation, delivered as a verified startup artifact, signing under the existing version 3 request profile in a role of their own, `key-issuer`, on three signed routes of their own: an idempotent issuance of a write-scoped key under the issuer's own issuance id, its withdrawal, and the exact-key revoke of a key the issuer issued (design D1, D2, D5).
- Give every issuer its own namespace on `recover-registry-key-issuance`'s issuance record, apart from the administrator's reserved namespace, which keeps every existing row; an issuer reaches no other namespace's ids, outcomes or keys, through rotation, removal or name reuse included (D3, D4, D11).
- Reuse the producer's issuance machinery and its recovery and refusal semantics: one key per issuance id, the secret only in the minting reply, a secret-free receipt on every repeat, serialization through each engine's lock, busy answers, permanent ids and a revoke keeping its first time; the signed audience is the expected registry authority, and every answer is signed (D6, D7, D8).
- Bound each issuer's live keys by a number the operator configures, with no default, without blocking recovery (D9, D12).
- Refuse startup only for what the configuration and the clock alone show to be wrong, and hold a subject whose configuration only the record contradicts, a restore included, refusing its requests while every other subject and route serves, never rebinding or overwriting the record, and never resuming a subject whose record is lost (D11).
- Report each held issuer to the operator, as a warning at every startup and, with its cause, on the existing `GET /admin/status` (D14).
- Keep the administrator surface otherwise unchanged, with no fallback from an issuer route to it (D10).
- Publish the issuer contract the connection service pins: the three operations in the registry's one `openapi.json`, and versioned, synthetic recorded cases whose signed steps name their signer (D13).

## Capabilities

### Modified Capabilities

- `registry-discovery`: adds "A key issuer is admitted only to its own write-key operations", "A key issuer's issuances are isolated in its own namespace", "A key issuer's live keys are bounded by its configured limit", "A key issuer's identity holds through rotation, removal and name reuse", "A held key issuer is reported to the operator", "Key issuers are configured as public settings", and "The key issuer contract is recorded in versioned artifacts".

- `registry-discovery`, modified: "Administrator keys are issued, listed and revoked behind the administrator key", scoped to the administrator's routes, and "A key issuance is recovered by its issuance id without a second key", qualified by the reserved namespace.

## Non-goals

No general account access, administrator access, list, read, other delete or unrelated mint for an issuer; no change to the administrator routes, beyond the held issuers on the status read, or to the rows they wrote; no operator notification from the registry; no revocation on an issuer's removal; no deployment, new marketplace application, Webapp component, new seller role, automatic publication, live credentials, real funds or production activation.

## Acceptance

Demonstrate allowed and denied operations, isolation across issuers and registries, exact key ownership, retries and recovery, wrong authority rejection, missing proof, concurrency at the bound, recovery at the bound, identity through rotation, removal and name reuse, the combined restart, a stale or restored artifact, the artifact's expiry bound, a lost record, a retired principal still pinned, each cause that holds a subject with every other subject and route serving, the held subject on the status read, the restore gate, the migration of existing rows into the reserved namespace, and compatibility. No manual administrator fallback, broad list, read, delete or unrelated mint access.

## Dependencies

`recover-registry-key-issuance`, the producer, owns the underlying routes, record and recovery contract. It is on `dev` with its contract artifacts reviewed, and `dev` is merged into this change, where its publication, the registry's `openapi.json` and its recorded cases, was compared with this design (design D15). No operation is implemented against an unreviewed publication. The delta carries MODIFIED forms of the producer's "Administrator keys are issued, listed and revoked behind the administrator key" and "A key issuance is recovered by its issuance id without a second key". `serve-storefront-connections`, the consumer, re-verifies its D4 against D1, D2, D6, D7, D8 and D11 and pins D13's artifacts under its own gate. Do not alter either change's files.

## Impact

- `helm/charts/registry`: `keyIssuers` and rotation values, their ConfigMap rendering, values schema and a render test.
- `core/registry`: an Alembic revision after the producer's, adding the issuance namespace and the issuer identity, principal and rotation records; the per-role trust in `core_registry.api.admission`; the settings `REGISTRY_KEY_ISSUERS` and `REGISTRY_KEY_ISSUER_ROTATIONS`, startup binding and rotation verification with the identity kit's `verify_rotation`; the three signed issuer operations in `openapi.json`, their class mapping, and their routes on the producer's issuance machinery parameterized by namespace; the log lines; the held issuers on `GET /admin/status`; `core_registry/contract_data/api-key-issuer.v1.cases.json` and signed steps in its replay; and integration, race and contract tests on SQLite and PostgreSQL.
- `core/registry-client`: the generated classes and client, which gain the three operations and the status field.
- `openspec/specs/registry-discovery/` (specification, architecture and configuration reference), `openspec/specs/marketplace-identity/architecture.md`'s "The admission core", and `docs/operator-handbook.md`.
- A registry release; no compatibility path, as `marketplace-v0.5.0` carried none of these forms (D3).

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: the three signed issuer routes beside the unchanged administrator surface, and why they are distinct, to `openspec/specs/registry-discovery/spec.md` (the delta's added requirements) and `openspec/specs/registry-discovery/architecture.md`, a new section "Key issuers".
- D2: the subject, its pinned principals and the role `key-issuer`, to registry discovery's specification, "Key issuers", and `openspec/specs/marketplace-identity/architecture.md`'s "The admission core" and "Scheme-tagged principals and stable subjects"; the term "key issuer", a principal a registry admits to its own write-key operations, distinct from an account issuer, to `docs/development/ARCHITECTURE.md`, "Shared vocabulary and identities", "Terms".
- D3: the per-issuer namespace, the reserved administrator namespace, the identity record and the refused downgrade, to registry discovery's specification and "Key issuers".
- D4: ownership of a key by its namespace and the `404` for any other, to registry discovery's specification.
- D5: write scope only, to registry discovery's specification.
- D6: the signed audience as the expected authority, to registry discovery's specification and "Key issuers".
- D7: `RERUN` issuance, `RECORDED` deletes and no recorded secret, to registry discovery's specification and "Key issuers".
- D8: the answers and the refusal order, to registry discovery's specification and the contract artifacts.
- D9: `REGISTRY_KEY_ISSUERS` and `REGISTRY_KEY_ISSUER_ROTATIONS`, to registry discovery's specification and `openspec/specs/registry-discovery/configuration.md`.
- D10: the unchanged administrator surface, its one status field and the operator's revocation of an issuer's keys, to registry discovery's specification and `docs/operator-handbook.md`, a new section "Admitting a registry key issuer".
- D11: identity through rotation, removal and name reuse, the two-proof rotation artifact, its signed subject text, and what stops the registry or holds one issuer, to registry discovery's specification, "Key issuers" and the operator handbook's section.
- D12: the operator's live-key bound and its serialization, to registry discovery's specification, its configuration reference and the operator handbook's section.
- D13: the issuer operations in the specification and their recorded cases, to registry discovery's specification and "Key issuers".
- D14: the issuer log lines, to registry discovery's architecture, "Attribution in the logs"; the held issuers' report and its causes, to registry discovery's specification, "Key issuers" and the operator handbook's section.
- D15: no permanent destination — the gate on the producer is this change's sequencing, recorded in its index row.
- D16: no permanent destination — the implementation cadence is this change's plan.
- Principle the owner stated, a candidate for the engineering guidance, for the owner to place at closeout: a principal admitted to a scoped authority reaches no other's records through rotation, removal or the reuse of a name (`adversarial-design.md`).
- Principle the owner decided, a candidate for the engineering guidance, for the owner to place at closeout: a service refuses to start only for what its configuration and clock show to be wrong, while what only its records contradict disables the one party affected, visibly to the operator (`configuration.md`).
