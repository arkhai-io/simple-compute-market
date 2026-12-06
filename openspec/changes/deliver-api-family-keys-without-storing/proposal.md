## Why

An api-family storefront keeps every delivered key's bearer secret, in plain
text, in a private result table of its own database, and returns it on every
read of a settlement's status. The provider's authority issued the key and
keeps only its hash. A storefront is the commercial party, not the key's
authority, and a compute storefront stores no credential: it reads one live
for each answer. A stored copy outlives the secret's rotation and is read for
longer, by more people, than the secret was meant to reach.

## What Changes

- **The storefront keeps no bearer secret.** The private result table is
  removed by a migration that also clears what a released API-credits
  storefront stored.
- **A buyer's status read carries a secret only when the authority delivers
  one.** How — the authority holding the secret so its owner can read it
  again, a re-read that issues a new secret, or a delivery made once — is this
  change's **decision gate**: each reworks the authority's hash-only record or
  the polled delivery.
- **A parked obligation recovers its credential from the authority**, where
  today it relies on the storefront's stored copy.
- **The buyer's private store is the durable copy** of a delivered secret.

## Capabilities

### Modified Capabilities

- `api-family`: a storefront stores no delivered secret; the recovery of an
  obligation whose outcome is unknown.
- `api-credits`: its released storefront's stored secrets are cleared.
- `buyer-orchestration`: what a buyer keeps of a delivered credential.

## Non-Goals

- No change to how a key is scoped, consumed, or metered.
- No rotation a buyer or seller asks for.

## Dependencies and Related Changes

- **Depends on** `inventory-api-family-routes`, which reworks the same
  issuance path and leaves the stored secret in place.
- The SCM maintainers' design review of 2026-11-11 states this in
  `inventory-api-family-routes`' starter proposal; it is its own change
  because it alters the escrow recovery path, the authority's record of a
  key, and state a release wrote.

## Impact

- Touched: the api family's selling library (private results, issuance
  progress, the parked-obligation path) and authority (re-delivery); the
  buying library; the API-credits and inference storefronts' migrations.
- Wire: the authority's re-delivery, if the gate chooses one. Database: the
  storefront's private result table is removed; the authority's key record
  may change. Compatibility: read against the newest release tag at design;
  `marketplace-v0.4.0` stores secrets in the API-credits storefront.

## Permanent documentation impact

- [x] Existing subsystem specification — `api-family`, `api-credits`,
      `buyer-orchestration`.
- [x] `docs/development/ARCHITECTURE.md` — that no storefront stores a
      credential holds for the api family too.

## Status

Design phase. Proposal only.
