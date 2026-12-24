# Listing close retries preserve the existing closed state

## Why

The API-credit storefront declares a listing's close `RERUN`: an exact retry runs the
close again, which is sound only where a repeat changes nothing
([marketplace identity, "Each route declares how an exact retry is resolved"](../../specs/marketplace-identity/spec.md#requirement-each-route-declares-how-an-exact-retry-is-resolved)).
A repeat does change state. It stamps the closed listing with a new `updated_at`, and,
where registries are configured, it sends the close again to registries that already
took it: each publication record gets a new `published_at`, and a registry that is
down at that moment turns its record from `unpublished` to `failed` and the seller's
answer from `closed` to `error`, though the listing is closed everywhere.

The API-credit storefront's double-dispatch test of the close fails whenever its later
write and its retry fall in different seconds, so the storefront's suite fails by
chance. It runs with registries disabled and cannot see the other two effects.

The cause is in the shared close, `kit/capacity-publication`'s runtime over
`core/storefront`'s listing write. The VM and bare-metal storefronts declare the close
`RECORDED`, so their exact retries are answered from the recorded outcome; they meet
the same rewrites only when a close is repeated under a new request ID.

## What Changes

- A close that finds its listing already closed for the same recorded reason writes
  nothing to the listing, and the listing write reports that it wrote nothing (design
  D3).
- An exact retry of a seller's close that the listing already holds writes nothing,
  calls no registry, and answers from the publication records as they are (D2).
- Any other repeated close sends the close only to configured registries whose record
  says they did not take it, so a new close or a publication pass still repairs one
  that missed it (D2).
- A repeated close answers `closed` where a configured registry already holds the
  close, whatever another registry answers (D2).
- A first close, a seller's close of a listing reconciliation closed, a reopen, and
  every publication pass behave as they do.
- The close's exact retry is proven under injected time that moves between the calls,
  with registries enabled as well as disabled.

## Capabilities

### Modified Capabilities

- `storefront-publication`: adds "A repeated close changes nothing a completed close
  recorded".

### New Capabilities

None. `marketplace-identity` is applied and not modified.

## Non-Goals

- Do not change a route's exact-retry declaration, its authentication or its
  contract; `kit-owned-storefront-shell` proposes the close's declaration for every
  storefront, beside the seller's reopen that would make `RERUN` unsound here (D1).
- Do not give the API-credit storefront a seller's reopen, or change what its resume
  of a closed listing does; that is `kit-owned-storefront-shell`'s.
- Do not change listing policy, publication approval, or what convergence and the
  registry sweep do.
- No database migration and no live operation.

## Impact

- `core/storefront`: the listing write recognises a repeated close and reports whether
  it wrote.
- `kit/capacity-publication`: the close's registry selection and answer on a repeat,
  its exact-retry argument, and what `PublicationRepository.update_listing` returns.
- The API-credit storefront's close passes its admission's exact-retry indication.
- The packages that pin the two exactly move their pins (D5).
- Tests in both packages and in the API-credit storefront.
- No chart, configuration key, wire format or stored form changes.

## Permanent documentation impact

- [ ] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: no permanent destination — the route's declaration and the rule it follows,
  in `marketplace-identity`, stay as they are.
- D2: `openspec/specs/storefront-publication/spec.md`, the added requirement, and
  `openspec/specs/storefront-publication/architecture.md`, "Registry convergence":
  why an exact retry of a held close only reads, and why any other repeated close sends
  only what a registry's record says it missed.
- D3: `openspec/specs/storefront-publication/spec.md`, the added requirement, and
  `openspec/specs/storefront-publication/architecture.md`, "Durable seller close": why
  the listing write recognises the repeat.
- D4: `openspec/specs/storefront-publication/spec.md`, its evidence list, naming the
  tests that prove the added requirement.
- D5: no permanent destination — the versions are their packages' own.
- D6: no permanent destination — the cadence orders this change's own work.
