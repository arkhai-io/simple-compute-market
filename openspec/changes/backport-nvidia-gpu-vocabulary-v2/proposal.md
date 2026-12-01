# Backport NVIDIA GPU vocabulary additions to the V2 registry

## Why

The released compute listing vocabulary omits B300, A30 and RTX PRO 6000 Blackwell.
These are additional GPU model names in the existing open compute domain; adding
names must preserve the deployed V2 request protocol and every existing model.
Current development code also changes authority admission to V3, so publishing that
whole runtime is a separate compatibility migration.

## What Changes

- Add exactly the three missing GPU strings to the packaged compute filter spec.
- Preserve the prior 39 names, schema identity/version, aliases and all other fields.
- Reuse the authenticated publish/read/exact-discovery/unknown-rejection test.
- Patch the released registry distribution from 0.6.1 to 0.6.2 with its normal lock.
- Require normal workflow review/checks and an owner-settled release route before
  publication. No workflow or validation gate is implicitly waived.

## Impact

Only the registry schema, its focused test, distribution version and local lock
change. No payment, provisioning, storefront or V3 authority code is introduced.
Rollout requires separate coordination through the supported delivery procedure;
API-credit behavior, configuration and inventory history are preserved. Bulk sample publication is outside this change.

## Permanent documentation impact

- [ ] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `openspec/specs/registry-discovery/architecture.md` — retain request-protocol compatibility for additive vocabulary.
- D2: `docs/operator-handbook.md` — withdraw open listings carrying added values before old-schema rollback; retain history.
- D3: `docs/release-handbook.md` — document bounded DEV-only selection of a reviewed branch candidate, preserving the formal main-based release flow, complete-set loading, exact validation, immutable pins, backups and rollback.
