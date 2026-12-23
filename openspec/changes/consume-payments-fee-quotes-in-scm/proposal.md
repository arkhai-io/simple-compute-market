## Why

The VM, bare-metal and API-credit storefronts and their buyers each carry a configured hosted
settlement fee, `[Settlement.arkhai_payments] fee_bps`, and build or check every payments mandate
with it. A rate change at Payments therefore refuses checkouts already accepted and every consumer
whose configuration has not moved. The agreed marketplace fee flow obtains Payments' signed quote
for each new paid checkout and honours it until the original approval deadline.

## What Changes

- The storefront obtains Payments' signed fee quote inside acceptance, through an awaited
  preparation step the negotiation runtime runs before building the acceptance artifacts, verifies
  it, and derives the mandate with its fee; without a verified quote it refuses the new paid booking
  and records nothing, saying whether a retry can help: temporary failure, seller fault or fee
  conflict.
- The buyer reads the same quote from Payments by its terms hash, verifies it against its own
  derivation of the Agreement, and approves naming it; against an older storefront it approves
  quote-less only while Payments' legacy admission admits it.
- Every quoted approval carries a statement the buyer signs with the marketplace key its Agreement
  already names, inside the payer's authenticated approval: no new login, and automated buyers keep
  their credentials. The seller names that key when it asks for the quote, and both parties check it.
- A quote reserves nothing, and the provider counts one approval for each payer, payee and deal, so an
  unrelated account cannot block a checkout. Quote-less approvals stay unsigned only as the legacy
  matrix and a provider without quotes already admit them.
- The fee follows SCM's hint precedence without a default tier: a role's explicit
  `fee_override_bps`, then the provider's quoted fee. Arkhai leaves it unset. With a provider that
  quotes, a stated fee is an expectation, and a conflict refuses the booking, never retried without
  it. `fee_quotes = false` asserts an independent provider that issues no quotes, settled at the
  stated fee.
- A resume with no recorded approval request reads the transaction before any new approval, and
  holds unless it can adopt a verified one or its recorded authority definitely has none. A released
  run records no authority, so it is adopted or held, never approved anew.
- `check-payments` fails for a quoting provider that does not serve the quote read or the limit
  read, and may show
  the provider's advisory fee schedule; no checkout depends on the schedule.
- A provider without quotes must otherwise meet the contract, repeated approvals and a definite
  transaction read included.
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
  Accepted deals keep their stored fee. The settlement data on SCM's wire does not change; the
  negotiation routes gain three refusals.
- When the payments service itself declares an approval timed out and void, the buyer may send one
  successor: the same request to the same authority under one other key, recorded apart from the
  original. An approval that took effect late is adopted once verified, and there is never a third
  key.
- A buyer of a provider without quotes need not state the fee: it is shown the seller's before it
  approves, and states one only to check it exactly.
- A storefront publishes no payments option whose approval term exceeds its provider's limit, read
  from a provider that quotes and configured, seven days by default, for one that does not. Rental
  duration is not bounded by it. A limit that cannot be read leaves payments unknown to publication,
  as an unreachable dependency does: nothing closes for it, other mechanisms stay published, and the
  failure is reported.
- A refusal of the quote with an unknown `4xx`, an uncoded `404` included, is terminal. The
  storefront repeats the identical request, paused and within 5 seconds, only after a lost answer,
  a `5xx`, a `429` or the provider's refusal of an instant its clock has not reached.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `settlement-servicing`: the mandate's fee comes from Payments' verified quote; the storefront
  quotes at acceptance and fails closed; the buyer adopts the quote under a stable operation key;
  both retain it; accepted deals keep their fee.
- `settlement-configuration`: an optional `fee_override_bps` and `fee_quotes` replace the required
  `fee_bps`, which is ignored and reported until it retires; the payments check's advisory schedule;
  the provider's approval-term limit.
- `deployment-state`: packaged payments configuration states no fee; a deployment may state its own;
  the payments check proves the quote read and the limit read.
- `storefront-publication`: an option a mechanism refuses while it is built is refused alone, and
  classifies its mechanism as ruled out or unknown for holding, closing, seeding and creating.
- `buyer-orchestration`: payment buyers record the verified quote before approving and resume
  under the same operation, or its one recorded successor.
- `market-composition`: a buyer composition hands its marketplace signer to the payment approval, for
  the signed statement alone.
- `marketplace-identity`: a marketplace key may sign a payment approval statement under a protocol of
  its own, which authenticates no marketplace request.
- `test-compatibility`: a live verification scenario holds a quote across a scheduled rate change at
  the real payments service in test mode.

## Non-Goals

- Payments' contract, its rate, its legacy admission and any rate activation.
- Hosted configuration, production promotion, live rentals and credential actions.
- Listing price, seller commercial terms and Stripe processing costs.
- A seller's private view of its fee and proceeds, and granting `fees:read` to any credential.
- Resuming an interrupted bare-metal approval.
- An SCM caller that submits an approval for a payer not sending it itself.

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
- An explicit fee matching the provider's rate settles, one conflicting after a rate step refuses
  the booking with nothing recorded, and an earlier quote is recovered by the identical request.
- A deployment with an independent provider that issues no quotes settles at its stated fee, and
  takes no new paid booking without one.
- A programmed terminal timeout yields one successor and one charge; a late approval is adopted; a
  second timeout ends held; and no lost, pending, conflicting or expired answer yields a successor.
- Each buyer's quoted approval carries its signed statement; a missing, altered or other key's
  statement holds nothing; a retry, a resume and a successor send the one first signed; and an
  unrelated account's quote or approval under the same deal leaves the checkout payable once.
- An option over the provider's approval-term limit is not published, and a long rental with a short
  approval term is.
- A paired, isolated run of both real services in test mode, with no live funds, makes every
  observation `design.md`'s D22 requires, beside every other check, before closeout, integrated
  development acceptance, and the first release with fee quotes.
- A failed limit read closes no listing: a payments-only one is held, another mechanism's option
  stays published, an API-credit seed waits, and the payments check fails naming the read.
- Public tests, examples, documents and logs use generic synthetic rates only.

## Dependencies

The Payments fee-quote contract must be published before the wire-coupled work, round 2 of the
cadence (`design.md`, D11); round 1 is independent of it. It is the provider's to publish, so it is
a gate recorded in the change's index notes, not a `Depends on` entry. Vendoring it also waits on an
approved public provenance and a verified schema pin (`design.md`, D8). Closeout waits on the paired
run (D22), whose topology a deployment supplies. No rate activation,
production promotion, live rental or credential action follows from this change.

## Impact

- Code: `kit/negotiation-runtime` (the awaited preparation step); `kit/arkhai-payments` (the quote
  port and client methods, the prepared approval request and its one sending operation, the
  verifier, the seller stage, `PaymentApproval`, the settings, the fixture authority, the retention
  table and its migration segment, the vendored contract); the VM, bare-metal and API-credit
  storefronts' and buyers' payments stages, migration chains and resume paths; `core/buyer` (the
  successor's record); `kit/settlement-runtime` and the API-credit storefront's publication (the
  option refusal, the limit's passing and the report of a failed read), with the VM and bare-metal
  storefronts' classification of a refused option; `tools/payments-lane-double`; `e2e-tests` (the lane and paired scenarios).
- Wire: SCM's settlement data is unchanged; the negotiation routes gain
  `payments_fee_quote_unavailable`, `payments_seller_fault` and `payments_fee_override_conflict`,
  carried by package version bumps and proven against released buyers. Consumes the quote contract,
  whose quote request gains the buyer's public key and whose approval gains the signed statement.
- Persistence: one kit-owned table in each payments storefront's database, by forward migration.
- Configuration: `fee_override_bps` and `fee_quotes` added, optional; `fee_bps` ignored and
  reported, retiring on its release-handbook row's schedule by a later unit of work; examples,
  charts and e2e settings lose it. A storefront gains `fee_quote_retention_seconds`, default
  `indefinite`, and `approval_validity_max_seconds`, default 604800, for a provider without quotes;
  the storefront charts'
  generated values schemas follow.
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
- Refusals (D1): `openspec/specs/settlement-servicing/spec.md` (codes, statuses and released
  buyers' behaviour); `openspec/specs/market-composition/architecture.md`, "Negotiation runtime
  composition" (the runtime's neutral refusal).
- Buyer upgrade, recovery and rollback (D16, D20, Migration Plan): D23's checklist in the operator
  handbook (the mode learned outside SCM, settling runs before a buyer upgrade, recovering a held
  run, resolving approvals, a successor's included, before a buyer rollback).
- D2: `openspec/specs/settlement-servicing/spec.md` (the buyer reads the quote by its terms hash);
  `kit/arkhai-payments/README.md`.
- D3: `openspec/specs/settlement-servicing/spec.md` (adoption, the quote-less path, refusals).
- D4: `openspec/specs/settlement-servicing/spec.md` and `openspec/specs/buyer-orchestration/spec.md`
  (the operation key and resume); `openspec/specs/settlement-servicing/architecture.md`,
  "Charge-first payment settlement" (the prepared request and its one sending path);
  `openspec/specs/buyer-orchestration/architecture.md`, "Persisted runs" (the prepared-approval
  event and the resume to its authority); `openspec/specs/settlement-configuration/configuration.md`
  and the operator handbook's "Draining payment deals before a receipt key change" (an unconfirmed
  approval is resumed before the retiring receipt identity is removed, or its resume is refused
  until the entry is restored).
- D5: `openspec/specs/settlement-servicing/spec.md`, `openspec/specs/buyer-orchestration/spec.md`
  (retention); `openspec/specs/settlement-servicing/architecture.md`, "Charge-first payment
  settlement" (the quote table); `openspec/specs/settlement-configuration/spec.md` and
  `openspec/specs/settlement-configuration/configuration.md` (the retention setting);
  `docs/development/DEPLOYMENT_AND_CONFIG.md` ("Migrations at startup"); the operator handbook's
  "Payments access" (`fee_quote_retention`, the `fee-quote-retention`
  loop and its two settings).
- D6: `openspec/specs/settlement-configuration/spec.md`,
  `openspec/specs/settlement-configuration/configuration.md`,
  `openspec/specs/deployment-state/spec.md`; the release handbook's "Compatibility to retire" row;
  the operator handbook's "Upgrading a deployment" (upgrade steps) and "Payments access"
  (`check-payments`, the quote read and the limit read); `docs/seller-quickstart.md`.
- D7: no permanent destination — its effect is carried by D1–D6's requirements, which name all
  three consumers.
- D8: `kit/arkhai-payments/schema/SOURCE.md` and `kit/arkhai-payments/README.md`;
  `docs/development/TESTING.md` (the doubles' quote routes).
- D9: `openspec/specs/settlement-servicing/spec.md` (accepted deals keep their fee).
- D10: `openspec/specs/settlement-servicing/spec.md` (the fee shown by a buyer of a provider without
  quotes); `openspec/specs/buyer-orchestration/architecture.md`, "Compute terms before approval".
- D11: no permanent destination — the implementation cadence describes this change's work only.
- D12: `openspec/specs/settlement-configuration/spec.md`,
  `openspec/specs/settlement-configuration/configuration.md` (the setting),
  `openspec/specs/settlement-configuration/architecture.md`, "Precedence and secret boundaries" (the
  fee's precedence, with no default tier); the operator handbook's "Upgrading a deployment".
- D13: `openspec/specs/settlement-configuration/spec.md`,
  `openspec/specs/settlement-configuration/configuration.md` and the operator handbook's "Payments
  access" (an independent provider without quotes).
- D14: `openspec/specs/settlement-servicing/spec.md` (the quote-less path's bounds).
- D15: `openspec/specs/settlement-configuration/spec.md` and the operator handbook's "Payments
  access" (the advisory schedule).
- D16: `openspec/specs/settlement-servicing/spec.md` (the buyer's own comparison).
- D17: `openspec/specs/settlement-servicing/spec.md` (the expectation, the conflict and the
  refusal).
- D18: `openspec/specs/settlement-servicing/spec.md` and
  `openspec/specs/settlement-servicing/architecture.md`, "Charge-first payment settlement" (settling
  with a provider without quotes).
- D19: `openspec/specs/settlement-configuration/architecture.md`, "Precedence and secret boundaries"
  (why the fee is no clause input).
- D20: `openspec/specs/settlement-servicing/spec.md` and
  `openspec/specs/buyer-orchestration/spec.md` (the successor and its record);
  `openspec/specs/settlement-servicing/architecture.md`, "Charge-first payment settlement", and
  `openspec/specs/buyer-orchestration/architecture.md`, "Persisted runs" (why one, and how the two
  are told apart); the operator handbook's "Payments access" (a run held after two timeouts).
- D21: `openspec/specs/settlement-configuration/spec.md`,
  `openspec/specs/settlement-configuration/configuration.md` (the setting);
  `openspec/specs/storefront-publication/spec.md` (the option refusal and the unknown mechanism);
  `openspec/specs/storefront-publication/architecture.md` (why a failed read holds and never
  closes); `docs/seller-quickstart.md` (the approval term's limit).
- D22: `openspec/specs/test-compatibility/spec.md`; `docs/development/TESTING.md`, "Live
  verification"; `e2e-tests/README.md`, "Live verification" (its topology requirements);
  `docs/release-handbook.md`, a table of outstanding acceptance gates (development acceptance and
  the first release with fee quotes).
- D23: the operator handbook's "Upgrading a deployment" (the one checklist of outcomes), linked from
  `docs/seller-quickstart.md` and `docs/buyer-quickstart.md`.
- D24: `openspec/specs/settlement-servicing/spec.md` (the signed statement);
  `openspec/specs/settlement-servicing/architecture.md`, "Charge-first payment settlement" (what the
  signature proves and what the payer's credential does);
  `openspec/specs/buyer-orchestration/spec.md` (the run's signer);
  `openspec/specs/market-composition/spec.md`; `openspec/specs/marketplace-identity/spec.md` and
  `openspec/specs/marketplace-identity/architecture.md`, "Protocol ownership" (the statement's
  protocol); `kit/arkhai-payments/README.md`; `docs/buyer-quickstart.md` (a lost key).
- D25: `openspec/specs/settlement-servicing/spec.md` and
  `openspec/specs/settlement-servicing/architecture.md`, "Charge-first payment settlement" (the payer
  submits its own approval, and a statement is never permission to debit).
- D26: `openspec/specs/settlement-servicing/spec.md` (the key named in the quote);
  `kit/arkhai-payments/README.md` (what the provider learns).
- D27: `openspec/specs/settlement-servicing/spec.md` and
  `openspec/specs/settlement-servicing/architecture.md`, "Charge-first payment settlement" (one
  approval for each payer, payee and deal); `docs/development/ARCHITECTURE.md`.
- Principles: `docs/development/ARCHITECTURE.md` (a deal is bound only by its buyer's signed
  authorization; the fee is the provider's; an explicit fee is
  never a fallback; only new paid bookings pause; one verified quote per checkout).
