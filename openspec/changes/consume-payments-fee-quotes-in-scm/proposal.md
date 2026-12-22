## Why

The VM, bare-metal and API-credit storefronts and their buyers each carry a configured hosted
settlement fee, `[Settlement.arkhai_payments] fee_bps`, and build or check every payments mandate
with it. A rate change at Payments therefore refuses checkouts already accepted and every consumer
whose configuration has not moved. The agreed marketplace fee flow obtains Payments' signed quote
for each new paid checkout and honours it until the original approval deadline.

## What Changes

- The storefront obtains Payments' signed fee quote inside acceptance, through an awaited
  preparation step the negotiation runtime runs before building the acceptance artifacts, verifies
  it, and derives the mandate with its fee; without a valid quote it refuses the new paid booking,
  retryably, and records nothing.
- The buyer reads the same quote from Payments by its terms hash, verifies it against its own
  derivation of the Agreement, and approves naming it; against an older storefront it approves
  quote-less only while Payments' legacy admission admits it. No consumer trusts a configured fee.
- Every approval carries one operation key derived from its transaction id, and the buyer records
  the exact approval request, with the Payments authority it is prepared for, before its first
  send, sending it through one kit operation for a prepared request, so a retry or resume re-sends
  that request to that authority and recovers the original operation, never renewing a quote or
  charging twice; a resume whose configured authority differs is refused before any send.
- Both parties retain the signed quote: the buyer in its run log, the storefront in a kit-owned
  table added to each payments storefront's migration chain, under a configured retention whose
  default keeps it.
- `fee_bps` is ignored and reported, a compatibility path retiring on its release-handbook row's
  schedule; it leaves examples, charts and defaults.
  Accepted deals keep their stored fee. SCM's wire does not change.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `settlement-servicing`: the mandate's fee comes from Payments' verified quote; the storefront
  quotes at acceptance and fails closed; the buyer adopts the quote under a stable operation key;
  both retain it; accepted deals keep their fee.
- `settlement-configuration`: `[Settlement.arkhai_payments]` holds no fee policy; a stated
  `fee_bps` is ignored and reported until it retires.
- `deployment-state`: payments consumers' deployment configuration holds no fee policy.
- `buyer-orchestration`: payment buyers record the verified quote before approving and resume
  under the same operation.

## Non-Goals

- Payments' contract, its rate, its legacy admission and any rate activation.
- Hosted configuration, production promotion, live rentals and credential actions.
- Listing price, seller commercial terms and Stripe processing costs.
- A seller's private view of its fee and proceeds.
- Resuming an interrupted bare-metal approval.

## Acceptance

- Local fixtures exercise VM, bare-metal and API-credit paid offers through each buyer's approval
  route, using the provider's published quote contract and its vectors.
- A step between two synthetic rates with an earlier quote just before and at its original
  deadline, recovery from a lost response, an altered, unrelated and expired quote, and a new
  checkout after expiry: exactly one approval and one authoritative settlement, with no
  retry-driven renewal.
- The same upgraded storefront, with unchanged seller price and listing, quotes the new rate for
  new checkouts; accepted deals keep their fee; an unavailable quote pauses only new paid bookings.
- Upgraded and older storefronts and buyers side by side, as the design's compatibility matrix
  states: released packages keep working while the rate is unchanged, and across a rate step
  behave as today, each refused combination with its stated refusal.
- Public tests, examples, documents and logs use generic synthetic rates only.

## Dependencies

The Payments fee-quote contract must be published before the wire-coupled work, round 2 of the
cadence (`design.md`, D11); round 1 is independent of it. The contract lives in another repository,
so it is a gate recorded in the change's index notes, not a `Depends on` entry. No rate activation,
production promotion, live rental or credential action follows from this change.

## Impact

- Code: `kit/negotiation-runtime` (the awaited preparation step); `kit/arkhai-payments` (the quote
  port and client methods, the prepared approval request and its one sending operation, the
  verifier, the seller stage, `PaymentApproval`, the settings, the fixture authority, the retention table and its migration segment, the vendored contract); the
  VM, bare-metal and API-credit storefronts' and buyers' payments stages, migration chains and
  resume paths; `tools/payments-lane-double`.
- Wire: none of SCM's own; consumes the Payments quote contract.
- Persistence: one kit-owned table in each payments storefront's database, by forward migration.
- Configuration: `fee_bps` ignored and reported, retiring on its release-handbook row's schedule
  by a later unit of work; examples, charts and e2e settings
  lose it. A storefront gains `fee_quote_retention_seconds`, default `indefinite`.
- Coordination: open pull request #387 touches `kit/arkhai-payments` and the lock files.

## Permanent documentation impact

- [x] Existing subsystem specification
- [x] The repository's architecture document
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `openspec/specs/settlement-servicing/spec.md` (the quote at acceptance and the fail-closed
  refusal); `openspec/specs/settlement-servicing/architecture.md` (the preparation step);
  `docs/development/ARCHITECTURE.md` (the fee's authority and the checkout flow);
  `openspec/specs/market-composition/architecture.md`, "Negotiation runtime composition" (the
  awaited preparation step).
- D2: `openspec/specs/settlement-servicing/spec.md` (the buyer reads the quote by its terms hash);
  `kit/arkhai-payments/README.md`.
- D3: `openspec/specs/settlement-servicing/spec.md` (adoption, the quote-less path, refusals).
- D4: `openspec/specs/settlement-servicing/spec.md` and `openspec/specs/buyer-orchestration/spec.md`
  (the operation key and resume); `openspec/specs/settlement-servicing/architecture.md`, "Charge-first
  payment settlement" (the prepared request and its one sending path);
  `openspec/specs/buyer-orchestration/architecture.md`, "Persisted runs" (the prepared-approval
  event and the resume to its authority);
  `openspec/specs/settlement-configuration/configuration.md` and the operator handbook's
  "Draining payment deals before a receipt key change" (an unconfirmed approval is resumed before the retiring
  receipt identity is removed, or its resume is refused until the entry is restored).
- D5: `openspec/specs/settlement-servicing/spec.md`, `openspec/specs/buyer-orchestration/spec.md`
  (retention); `openspec/specs/settlement-servicing/architecture.md`, "Charge-first payment
  settlement" (the quote table); `openspec/specs/settlement-configuration/spec.md` and
  `openspec/specs/settlement-configuration/configuration.md` (the retention setting);
  `docs/development/DEPLOYMENT_AND_CONFIG.md` ("Migrations at startup"); the operator handbook's
  lifecycle loops and routes and payments keys (`fee_quote_retention`, the `fee-quote-retention`
  loop and its two settings).
- D6: `openspec/specs/settlement-configuration/spec.md`, `openspec/specs/settlement-configuration/configuration.md`,
  `openspec/specs/deployment-state/spec.md`; the release handbook's "Compatibility to retire" row;
  the operator handbook's "Upgrading a deployment" (upgrade steps) and "Payments access"
  (`check-payments` and the quote read); `docs/seller-quickstart.md`.
- D7: no permanent destination — its effect is carried by D1–D6's requirements, which name all
  three consumers.
- D8: `kit/arkhai-payments/schema/SOURCE.md` and `kit/arkhai-payments/README.md`;
  `docs/development/TESTING.md` (the doubles' quote routes).
- D9: `openspec/specs/settlement-servicing/spec.md` (accepted deals keep their fee).
- D10: no permanent destination — it records that the buyer's confirmation is unchanged.
- D11: no permanent destination — the implementation cadence describes this change's work only.
- Principles: `docs/development/ARCHITECTURE.md` (the fee is Payments'; no local fallback; only new
  paid bookings pause; one verified quote per checkout).
