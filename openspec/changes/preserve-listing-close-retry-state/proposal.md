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
- The API-credit storefront declares the close `RECORDED`, as the compute storefronts
  do: an exact retry is answered with the first attempt's recorded outcome, or as
  `marketplace-identity` answers one with none, and runs nothing (D1).
- A repeated close sends the close to configured registries whose record says they
  did not take it, so a new close or a publication pass still repairs one. Once none
  says so, a seller's new close probes each configured registry with no record,
  recording only a success. Where no configured registry has a record, or the records
  cannot be read, a repeat sends to all of them, recording only successes (D2).
- An exact retry of a close admitted before the upgrade dispatches nothing while its row
  is retained, being told the request is in progress while its lease is held and that
  its outcome is unknown after: about ten minutes from the
  request's first signing at the default skew, after which it has expired (D5).
- An API-credit close proven to have failed before the listing was written is answered
  503 `listing_close_incomplete`, for the seller to send again under a new request ID.
  Any other unexpected failure of that route is the signed 500 with its fixed detail,
  no longer the error's text (D7).
- A repeated close answers `closed` where a configured registry already holds the
  close, whatever another registry answers (D2).
- A repeated close never writes over a record that says the registry took the close,
  even one written while it was sending (design D2, 55 F1).
- A first close's registry sends, a seller's close of a listing reconciliation closed, a reopen, and
  every publication pass behave as they do.
- The close's exact retry is proven under injected time that moves between the calls,
  with registries enabled.
- The provisioning image installs its Ansible collections from archives committed beside
  its Dockerfile, as `dev` already does, so a Galaxy outage no longer stops this change's
  pipeline evidence (D8).

## Capabilities

### Modified Capabilities

- `storefront-publication`: adds "A repeated close changes nothing a completed close
  recorded", and modifies "Registries converge on each listing's local status" so a
  close the listing already durably holds needs no local change before registries are
  told.

### New Capabilities

None. `marketplace-identity` is applied and not modified: the replay guard is brought
to it for a row whose route has since become `RECORDED`.

## Non-Goals

- Do not change any other route's exact-retry declaration or answers, or any route's
  authentication.
- Do not change the replay store's schema, or how the guard resolves any other row.
- Do not give the API-credit storefront a seller's reopen, or change what its resume
  of a closed listing does; that is `kit-owned-storefront-shell`'s.
- Do not add a timed publication pass to the API-credit storefront; the missing bound
  on its repair is an unowned gap in the change index.
- Do not change listing policy, publication approval, or what convergence and the
  registry sweep do.
- No database migration and no live operation.

## Work taken from another change

`kit-owned-storefront-shell` proposes declaring the close `RECORDED` for every
storefront (its D13). This change takes over that declaration for the API-credit
storefront, and its 503 `listing_close_incomplete` answer, narrowed to failures proven
to precede the commit; the reopen, its conflict answers and the shared route stay that
change's,
whose design is to be reverified against this.

## Impact

- `core/storefront`: the listing write recognises a repeated close and reports whether
  it wrote, and names a failure that preceded its commit.
- `kit/capacity-publication`: the close's registry selection and answer on a repeat,
  what `PublicationRepository.update_listing` returns, and an option on its publication
  write by which a repeat leaves a recorded success.
- The API-credit storefront's close route is declared `RECORDED`, and its composition
  root takes a registry-client factory and the listing close, for its tests; the route
  gains the 503 answer and loses its catch-all.
- `tools/request-replay`: the guard never dispatches a retained `RERUN` row for a
  `RECORDED` request; the API-credit storefront raises its floor on it, and on `core/storefront`.
- The packages that pin the two exactly move their pins (D5).
- Tests in the three packages and in the API-credit storefront.
- The provisioning image's build reads four committed archives in place of a download;
  the public-content check admits a binary file listed with its digest (D8).
- No chart, configuration key, wire format or stored form changes.

## New paths

- `kit/capacity-publication/tests/integration/`, the kit's first library integration
  tests.
- `provisioning/compute/service/collections/`, the Ansible collections' archives.
- `reviewed-binaries.toml` in `scripts/`, the binary files the public-content check admits.

## Permanent documentation impact

- [ ] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `openspec/specs/storefront-publication/spec.md`, the added requirement. The
  rule the declaration follows, in `marketplace-identity`, stays as it is.
- D2: `openspec/specs/storefront-publication/spec.md`, the added requirement, and
  `openspec/specs/storefront-publication/architecture.md`, "Registry convergence":
  why a repeated close sends only what a registry's record says it missed, why a
  seller's close probes an unrecorded one and records no failure for it, why a repeat never
  writes over a recorded success, what triggers a repair on each storefront, what a new close and a pass do not reach, and
  that the API-credit storefront's passes have no deadline.
- D3: `openspec/specs/storefront-publication/spec.md`, the added requirement, and
  `openspec/specs/storefront-publication/architecture.md`, "Durable seller close": why
  the listing write recognises the repeat.
- D4: `openspec/specs/storefront-publication/spec.md`, its evidence list, naming the
  tests that prove the added requirement.
- D5: `openspec/specs/marketplace-identity/architecture.md`, "Exact-retry resolution":
  why a `RECORDED` request never dispatches over a row not admitted as `RECORDED`; and
  `tools/request-replay/README.md`, "Admission", with the guard's module docstring: what
  such a row's retry is answered. The versions have no permanent destination.
- D6: no permanent destination — the cadence orders this change's own work.
- D7: `openspec/specs/storefront-publication/spec.md`, the added requirement and the
  modified one, and
  `openspec/specs/storefront-publication/architecture.md`, "Durable seller close": why
  only a failure proven to precede the commit is answered as retryable.
- D8: `docs/guidance/repository/images.md`, `AGENTS.md`, "Exceptions to shared
  guidance", `openspec/specs/market-change-workflow/README.md`, "Public repository
  content checks", and `provisioning/compute/service/collections/README.md`, each in the
  words `dev` holds and written with the section, not at closeout.
