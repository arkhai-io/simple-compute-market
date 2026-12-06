## Why

A key's balance lives on the provider's authority, whose routes that read a
key admit the seller and an administrator, never the buyer. A buyer sees a
balance only in the credentials delivered at a purchase or top-up; after that,
a refusal for an exhausted balance says only that it is exhausted, because the
gate drops the balance the authority's refusal carries. A test proves a charge
by counting requests until one is refused.

## What Changes

- **A buyer balance route.** A storefront route, signed by the buyer's
  principal, lists that principal's keys with each key's remaining balance,
  listing scope, recent usage, and the current address of the key's route,
  read from the authority and reported as unknown when the authority cannot be
  reached. A delivery records the address issued with the key, which a later
  change of the route's address leaves stale. It reads the storefront's own ledger once
  `meter-inference-usage` places the ledger there, and the authority until
  then.
- **A buyer command** that shows the same.
- **Balance on refusal.** A refusal for an exhausted balance states the
  remaining balance; a metering service may also report it in response
  headers.

## Capabilities

### Modified Capabilities

- `api-family`: a buyer reads its own keys' balances and usage through the
  storefront.
- `buyer-orchestration`: a buyer command reports balances.

## Non-Goals

- No seller-side reporting change.
- No balance reads by a principal other than the key's owner.

## Dependencies and Related Changes

- **Depends on** nothing open.
- `meter-inference-usage` moves the ledger the route reads.
- `inventory-api-family-routes` lets a route's address change in place; this
  change is how a buyer learns the current one.
- `strengthen-inference-end-to-end` asserts every charge through this route.

## Impact

- Touched: the api family's contracts, selling library, client and buying
  library; the inference and API-credits storefronts and buyer plugins.
- Wire: one new signed storefront route; refusal bodies gain a balance.
  Database: none.

## Permanent documentation impact

- [x] Existing subsystem specification — `api-family`,
      `buyer-orchestration`.

## Status

Design phase. Starter proposal taken from the SCM maintainers' design review
of the inference fork (2026-11-11).
