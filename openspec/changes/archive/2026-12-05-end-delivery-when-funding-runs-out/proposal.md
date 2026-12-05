# End delivery when funding runs out

## Why

A compute deal stops being delivered for want of funds by three routes that share
nothing but the journal they end in:

- A deal paid per period ends when the storefront reads the payment authority's own
  stop. The authority stops the deal at the instant it is funded through, and the
  storefront's watch records that stop on its next verified read
  (`kit/deal-servicing/src/market_deal_servicing/watch.py`).
- A deal paid once ends at the Agreement's end, which the servicing cycle records for
  itself (`kit/deal-servicing/src/market_deal_servicing/servicing.py`).
- An Alkahest deal ends when the settlement worker reports its settlement terminal,
  through a callback each compute storefront wires for itself. The two differ with no
  reason stated: the VM storefront ends on every outcome but a collection and leaves the
  end's classification pending for good, and the bare-metal storefront ends on three
  named outcomes and classifies the end as the term end wherever its instant falls
  (`domains/vms/storefront/src/market_storefront/settlement_composition.py`;
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/runtime.py`).

One case falls through. When a storefront cannot read the payment authority after a
deal's funded instant has passed, it records no stop and ends nothing, so the seller
serves unpaid for as long as the authority stays out of reach. The instant a per-period
deal is funded through is read, saved and shown at every servicing read, and it gates
delivery phases, but nothing ends delivery on it
(`kit/arkhai-payments/src/market_arkhai_payments/rate_parts.py`;
`openspec/specs/deal-lifecycle/architecture.md`, "Current limits"). On-demand and spot
VM are a supported configuration in marketplace 0.4.0, and those are the deals whose
funded instant moves while they run.

## What Changes

- **One rule in the kit ends a payments deal whose funding is not confirmed.** In the
  servicing cycle both compute storefronts run, `kit/deal-servicing` ends a deal at its
  funded instant on the payment authority's own stop wherever a read shows it, as today,
  and otherwise at the bound its pool states past a funded instant no verified read has
  confirmed — or an earlier pending stop, which cannot be withdrawn, so past it too the
  authority pays for nothing more (design D1, D6, D9, D12).
- **A pool states the bound.** A new pool policy tag, `unconfirmed_funding_seconds`,
  states a number of seconds or `none`; a pool stating nothing serves on until a read
  succeeds, as 0.4.0 does. Its value is captured when a deal is first registered; where
  the site's projection cannot be read then, the bound is held unresolved beside the
  pool's identity, and each servicing cycle reads that pool again until it can, without
  holding delivery (D3, D9, D13).
- **Such an end is recorded pending** and resolved by the authority's later read: as
  an echo of the authority's stop where one took effect by then, otherwise as the
  seller's failure with its `delivery_end(cause=payee)` filing (D10). An echo names the
  stop it echoes on the stored request, which `deal-lifecycle`'s pending-correction
  requirement is modified to admit; where that stop is itself pending, the echo waits
  for its classification, and nothing is filed meanwhile. The storefront decides on its own clock and records
  the stated instant (D11).
- **Alkahest reaches end service through one terminal-settlement step** both
  storefronts share, replacing their two callbacks: `expired`, `reclaimed` and `failed`
  end delivery, classified as a `terms` stop is; `collected`, `manual_required`, any
  other outcome and a report naming no obligation or Agreement end nothing, the
  record's own collection or reclaim deciding before the outcome reported (D4, D14).
- **The site, the payments contract and every adapter are unchanged**, and no wire field
  is added (D1, D2, D12). The rule reads instants and computes no money (D7).
- **Each compute lane runs funds running out with the payment authority out of reach**,
  on lane time against the payments double, with and without a pool bound, beside the
  row that runs today with the authority readable.

## Capabilities

### Modified Capabilities

- `deal-lifecycle`: the rule and its place in the servicing order, the pending end and
  its resolution, the controlling link pending correction records for an echo, and the
  one terminal-settlement step with its classification.
- `settlement-servicing`: what a rate observation is used for, and that it yields no
  money figure.
- `resource-pool-management`: the `unconfirmed_funding_seconds` tag and its
  validation.
- `test-compatibility`: the lane rows with the payment authority out of reach.

### New Capabilities

None.

## Non-Goals

- A billing horizon the seller advances at the payment authority. Nothing is asked of
  the payments contract (D2).
- A deadline on the active site lease that the storefront renews, and any site policy
  for one that lapses. The site is untouched; the alternative is revisited when a
  site's operator is not its storefront's (D1).
- An Alkahest lifecycle adapter, which waits for the specialized arbiter (D4).
- A provider's default for the pool bound (D9).
- Resolving ends a 0.4.0 VM storefront left pending for a terminal settlement (D14).
- Pooled funding, one balance behind several leases, which the roadmap tables as
  unowned.
- A cancellation term for a buyer leaving a committed deal early, which the roadmap
  tables as unowned. A deal billed in parts ends at its funded instant; what the buyer
  then owes is not this change's (D5).
- Ending a lease whose storefront is not running. An operator ends it at the site, as
  the operator handbook's "Leases the storefront has not delivered" says (D1).
- API credits, whose roles compose no lifecycle servicing.
- Any change to what a buyer may do at the authorities.

## Dependencies and Related Changes

- Nothing gates this change.
- `converge-ongoing-compute-leases` and `enforce-delivery-deadlines-at-the-site`, both
  archived on 2026-12-02. This change lands after the first and reverifies its
  `deal-lifecycle` "Each deal's servicing steps run in one kit-owned order", which now
  has a leading physical pass; it redraws that change's scenario diagram of a funding
  timer, left in its archive for this change. The second names this change as the owner
  of any end calculated from what a deal has funded (its design, D4); nothing of it is
  used, and its pool tag is the precedent for this change's.
- `discover-open-ended-compute-listings` settles how a class is read. The rule reads no
  class (D5).
- Goal 8 waits for this change: the roadmap's "Done when" names its closeout (D8).
  `qualify-per-period-bare-metal-and-setup-charges` does not depend on it and adds no
  live scenario for it.
- **Builds on**, all archived: `agreed-evidence-and-early-termination` (end service and
  its journal), `spot-deals-through-arkhai-payments` (the rate adapter and its
  observations), `serve-running-rate-deals` (the servicing cycle and the payment-stop
  classifier), `unify-compute-delivery-path` (one delivery path for both domains),
  `add-arkhai-payments-lane-double` and `drive-the-storefront-clock-in-lanes` (the
  double's controls and lane time), `converge-ongoing-compute-leases` (the servicing
  order and the wait-for-a-read helper `payment_unobserved`) and
  `enforce-delivery-deadlines-at-the-site` (the pool-tag precedent).

## Impact

`kit/deal-servicing` (the rule in local reconciliation, the delivery record's captured
or unresolved bound and the cycle's pool-bound reader, `resolve_correction` recording an
echo's controlling link, the
terminal-settlement step), `domains/compute` (the family classifier for
terminal outcomes), `kit/resource-pools-contracts` (the tag's validation and its typed
read), `kit/resource-pools` (the tag's validation in pool-document import),
`kit/capacity-publication` (the pool-bound read of a site's projection),
`core/storefront` (the trusted listing binding's lookup that tells a binding naming no
pool from a missing one), both compute
storefronts (registration capture, the worker's wiring, the removed callbacks), both
lanes' scenario stages, `docs/operator-handbook.md` and `deal-lifecycle`'s scenario
diagrams. `kit/alkahest`, `kit/arkhai-payments`, `kit/deal-lifecycle-contracts`,
`kit/settlement-runtime` and the site are unchanged.

Compatibility is owed to `marketplace-v0.4.0`, the newest release tag, which carries
every form below as it stands on the development branch.

- **Behaviour.** Where the payment authority can be read, a deal ends as it does under
  0.4.0, on the authority's recorded stop. A pool that states nothing keeps 0.4.0's
  behaviour where it cannot be read, and deals registered under 0.4.0 serve on. An
  Alkahest settlement that ends uncollected still ends delivery, and the two
  storefronts now agree: VM no longer ends on `manual_required` or leaves the end
  pending, and bare metal classifies a `failed` before the Agreement's end as
  exhaustion rather than the term end. The operator handbook's upgrade note says so.
- **The site.** Nothing changes. A 0.4.0 site serves an upgraded storefront, and
  accepts and projects the pool tag as one it does not know; only the tag's validation
  waits for a site's release.
- **The payments contract.** Nothing is requested, and the vendored revision is
  unchanged.
- **Wire.** None.
- **Persistence.** The kit's delivery record gains an optional field inside its JSON
  record, a number, none or unresolved with the pool's site and pool identity, with no
  migration; records a 0.4.0 storefront
  wrote read it as none. A final request resolved as an echo gains its controlling link
  in its stored JSON, a field the request already has. An older
  image cannot read a record carrying it, so a rollback restores the backup taken before
  the upgrade, as it already must for the storefront migration the release after 0.4.0
  carries.
- **Configuration.** No storefront setting is added; one pool policy tag is.

## Permanent documentation impact

- [ ] `docs/development/ARCHITECTURE.md`
- [x] Existing subsystem specification: the capabilities above.
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `openspec/specs/deal-lifecycle/spec.md` and its companion;
  `docs/operator-handbook.md`, "Serving rate deals".
- D2: `openspec/specs/deal-lifecycle/architecture.md`, "External authorities".
- D3: `openspec/specs/deal-lifecycle/spec.md`;
  `openspec/specs/deal-lifecycle/architecture.md`, "Current limits", which stops saying
  a storefront runs no funding timer.
- D4: `openspec/specs/deal-lifecycle/spec.md` and its companion;
  `openspec/specs/settlement-servicing/architecture.md`.
- D5: `openspec/specs/deal-lifecycle/architecture.md`, "Parts and terms".
- D6: `openspec/specs/deal-lifecycle/spec.md`.
- D7: `openspec/specs/settlement-servicing/spec.md` and its companion.
- D8: `docs/development/ROADMAP.md`, Goal 8, whose open-gap row leaves the table and is
  absorbed into the goal's current state when this change closes out.
- D9: `openspec/specs/resource-pool-management/spec.md` and its `configuration.md`;
  `openspec/specs/deal-lifecycle/spec.md`; `docs/operator-handbook.md`, "Pool
  definitions".
- D10: `openspec/specs/deal-lifecycle/spec.md` and its companion.
- D11: `openspec/specs/deal-lifecycle/spec.md` and its companion.
- D12: `openspec/specs/deal-lifecycle/architecture.md`.
- D13: `openspec/specs/deal-lifecycle/architecture.md`;
  `openspec/specs/resource-pool-management/configuration.md`;
  `docs/operator-handbook.md`, its upgrade note.
- D14: `openspec/specs/deal-lifecycle/spec.md` and its companion;
  `openspec/specs/settlement-servicing/architecture.md`; `docs/operator-handbook.md`,
  its upgrade note.
- D15: no permanent destination — `deal-lifecycle`'s "Cause classification is owned by
  end service" already states it.
