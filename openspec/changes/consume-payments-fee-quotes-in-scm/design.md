## Context

SCM's three `arkhai.payments.v1` consumers — the VM, bare-metal and API-credit storefronts and
their buyers — take the service fee from their own `[Settlement.arkhai_payments] fee_bps`. The
storefront derives the mandate with it at acceptance (`PaymentSettlementData.for_agreement`,
`kit/arkhai-payments/src/market_arkhai_payments/agreement.py`), and the buyer re-derives the
mandate under its own copy and refuses any difference (`PaymentApproval`, `buyer.py`;
`mandates.check`). Payments admits only its one current fee, so a rate change refuses every
checkout in flight across it and every consumer whose configuration has not moved. The fee comes
out of the seller's gross: the buyer pays the same amount at any rate, so the buyer's check of the
fee is a check of the mandate's identity, not of its own cost.

The Payments service is gaining a fee-quote contract, still in design in its own repository; this
design consumes the contract as that design states it, and every route, field, header and refusal
name below is provisional until Payments publishes it:

- the payee creates a quote for the mandate's pre-fee terms `{from, to, parts, deal, nonce,
  expires}` with the attested acceptance `{at, termSeconds}`; Payments requires `expires == at +
  termSeconds` and `at <= now < expires`, returns the stored quote to an identical request, and
  issues one quote per deal;
- the quote is signed with the receipt key under its own protocol tag, so the receipt trust pins
  SCM already configures verify it;
- the payer adopts it by naming it in its approval, under an `Idempotency-Key`; a quote-less
  approval is admitted at Payments' current rate only while Payments' legacy admission is on;
- `from` and `to` read a quote by its terms hash, with an `active` or `expired` status.

Facts of the current code the design rests on:

- **Acceptance is shared and local.** All three storefronts accept through
  `kit/negotiation-runtime`'s `NegotiationRuntime` (`runtime.py`): `_fix_acceptance_time` sets
  `accepted_at`, then the synchronous `build_artifacts` hook (`BuildArtifactsHook`) builds the
  Agreement and settlement data on the event loop, and only then are the acceptance's writes made,
  each its own commit. Acceptance makes no call to Payments today.
- **Released readers refuse a new field in settlement data.** `PaymentSettlementData` is
  `extra="forbid"` in marketplace 0.5.0, the latest release, and both buyers and servicing
  storefronts parse it.
- **Buyers differ.** VM and API-credit buyers run through `core_buyer`'s `run_buy` and resume by
  re-sending the same approval with no key (`settle --from`, `settle_cli`); the bare-metal buyer has
  its own flow and no approval resume. The core buyer reads the acceptance reply as a mapping.
- **A failed acceptance writes nothing.** A refusal raised while building artifacts leaves the
  thread open; a new attempt gets a new `accepted_at`, so a new Agreement and deal.
- **Accepted deals already keep their fee.** `require_bound_to` re-derives a stored mandate with
  the fee the stored mandate carries, never the setting.

The owner's product decisions for the fee, which this design applies:

- the storefront requests a signed quote from Payments for each new paid checkout, bound to a stable
  reference available before the mandate is built, and every consumer uses the same verified quote;
- once quote verification is required, only new paid bookings that lack a valid quote pause;
  outstanding valid checkouts, accepted rentals and contact-only listings continue;
- no consumer ever falls back to a locally configured rate, and the rate leaves seller-maintained
  configuration, SCM's examples and hardcoded defaults;
- older storefronts migrate once, and a retry or reopened checkout never extends a deadline.

## Goals / Non-Goals

**Goals**

- Each new paid checkout's fee comes from Payments' signed quote, obtained by the storefront at
  acceptance and verified by both parties, and is honoured until the original approval deadline.
- A storefront that cannot obtain a valid quote pauses only new paid bookings.
- An approval keeps one operation identity across every retry and resume, so a retry never renews a
  quote or becomes a second charge.
- Both parties retain the signed quote that governed their checkout.
- The configured fee leaves every consumer's configuration through a stated retirement.

**Non-Goals**

- Payments' own contract, its rate, its legacy admission setting, and activating any rate: each is
  Payments' and its operators' decision.
- Any hosted configuration, production promotion, live rental or credential action.
- Listing price, seller commercial terms, and Stripe processing costs.
- A seller's private view of its fee and proceeds, which no SCM surface presents.
- Resuming an interrupted bare-metal approval, which the bare-metal buyer does not do today.

## Decisions

### D1 — The storefront obtains the quote inside acceptance, and refuses a new paid booking without one

The runtime awaits a mechanism preparation step after `_fix_acceptance_time` and before
`build_artifacts`. For `arkhai.payments.v1` the payments stage, in that step:

1. derives the pre-fee terms from the accepted Agreement;
2. creates the quote as the payee, repeating the identical request on an unknown outcome within a
   stated bound — an identical request returns the stored quote, so the repeat is the same request;
3. verifies it: the signature against the receipt trust pins at its `issuedAt`, the terms hash,
   and the attested `at`, `termSeconds` and `expires` against its own derivation;
4. derives the mandate with the quote's fee, and hands the result to `build_artifacts`.

The call to Payments runs off the event loop. Without a valid quote — Payments unreachable, a
refusal, a `503` while Payments reconciles, a Payments image without quotes after a rollback —
acceptance is refused with one retryable refusal, `payments_fee_quote_unavailable`, in all three
storefronts, nothing is recorded and the thread stays open. A quote that fails verification is
refused the same way and reported as a payments integration fault. A later attempt has a new
`accepted_at` and so a new deal and quote; a quote left by a failed attempt is never adopted and
expires. Servicing, other mechanisms and contact-only listings are untouched.

Decided by the owner, relayed by the coordinator. Rejected: falling back to the configured fee when
quoting fails (a local rate, which the owner ruled out, and a second fee source); accepting without
a fee and preparing payment in a later step (accepts a paid booking before a valid quote, and
changes the wire released buyers expect at acceptance); doing nothing (a rate change keeps
refusing in-flight checkouts); making every artifact hook asynchronous (wider than the one
mechanism that needs it).

### D2 — The buyer reads the quote from Payments by its terms hash

SCM's wire does not change: the acceptance response keeps `settlement_data` as `{mandate,
transaction_id}`. The buyer derives the mandate, computes the stable reference the quote is bound
to — the terms hash, `jcs_sha256` of the mandate without `fee` — and reads the quote from Payments
as `from`:

```http
GET /fee-quotes/c41e…07                       (names provisional)
200 { "status": "active",
      "quote": { "quote": { "terms": "c41e…07", "transaction": "9f2c…41",
                            "fee": { "bps": 150 }, … },
                 "proof": { "scheme": "ed25519", "value": "…" } } }
```

Decided by the owner, relayed by the coordinator. Rejected: the quote inside `settlement_data`
(refused by every released buyer and by a rolled-back storefront servicing its rows, and two
staged releases to make safe); a new top-level acceptance-response field (a mechanism's evidence
in the core storefront's models, and the buyer would still learn nothing of the quote's status).

### D3 — The buyer trusts the verified quote, or Payments' own legacy admission, never a local rate

- **An `active` quote** is adopted only when it verifies: signature at `issuedAt` against the
  receipt trust pins, `livemode`, the terms hash and `transaction` against the buyer's own
  derivation, and the attested `at`, `termSeconds` and `expires` against the Agreement. The
  mandate's fee must equal the quote's. The buyer then approves naming the quote.
- **`quote_not_found`** means the seller's storefront issued none: an older storefront. The buyer
  approves without a quote, and Payments decides at its own current rate, only while Payments'
  legacy admission admits it; once it refuses `fee_quote_required`, the buyer reports that the
  seller's storefront must upgrade.
- **An `expired` quote**, or one that is altered or unrelated, is refused locally before any
  approval; an expired one is reported as needing a new checkout, which is a new acceptance and a
  new quote under Payments' current policy, never a renewal.

The buyer no longer trusts any configured fee. Rejected: requiring a quote always (refuses older
storefronts before Payments requires quotes, defeating the side-by-side transition); keeping the
buyer's `fee_bps` for quote-less approvals (a local rate).

### D4 — An approval's operation identity is derived from its transaction id

Every approval, quoted or quote-less, carries `Idempotency-Key: approve-<transaction_id>`,
following the client's `reverse-<transaction_id>` precedent (`client.py`). The VM and API-credit
resume paths re-send the identical approval under the same key; Payments answers it from the
original operation, its receipt, pending state or terminal outcome, even after the quote expires.
Nothing has to be persisted for recovery, and no crash can mint a second key. A retry whose body
changed — the buyer's `attach_agreement` policy changed between attempts — is refused
`request_id_reused` by Payments and reported naming the change.

Rejected: a random key persisted before the request (a crash before it is persisted makes a new
key, which Payments refuses while the deal is held).

### D5 — Each party retains the signed quote

- **Buyer.** Before approving, the buyer appends a run-log event holding the signed quote as read,
  its status, the terms hash and the operation key, beside the `settlement_data` the run log
  already holds; `load_deal_context` reads it back on resume.
- **Storefront.** A kit-owned table holds the signed quote, keyed by negotiation id and terms hash,
  with its transaction id and when it was recorded. It is written in D1's preparation step before
  the acceptance commits, so a committed acceptance always has its quote; a row from a failed
  attempt is harmless. `kit/arkhai-payments` contributes it as its own segment of the VM, bare-metal
  and API-credit storefronts' migration chains, as `kit/contact-exchange` does. Rolling a
  storefront back across it restores the backup taken before the upgrade, as every storefront
  migration does.

Rejected: no storefront retention (a seller that cannot reach Payments would hold nothing of what
Payments promised); the quote inside the stored `settlement_data` (an older image servicing the row
refuses it). The table does not block `own-settlement-evidence-in-kit`, which may later fold it
into a unified evidence store.

### D6 — The configured fee retires; Payments with quotes deploys first

- The storefront stops reading `fee_bps`, and publication readiness drops its
  `fee_policy_missing` blocker.
- A seller's or buyer's profile still stating `fee_bps` is accepted and ignored, and readiness and
  status report it as ignored. This is a compatibility path, with a row in the release handbook's
  "Compatibility to retire": it retires at the second release after the first release carrying it;
  afterwards the setting is refused naming its removal, as `dispute_authority` is refused today.
  Refusing it at once would stop an upgraded storefront, its servicing included, until its
  deployment's values were edited.
- `fee_bps` and its defaults leave the quickstart, the examples, the chart values and the e2e
  settings. The payments-lane double keeps its own fee setting: it stands in for Payments' policy.
- Payments with quotes deploys before upgraded storefronts; an upgraded storefront facing a Payments
  without quotes pauses new paid bookings (D1). The `check payments` command reports whether the
  configured service answers the quote read, so an operator learns this before taking bookings.
  The operator handbook states the upgrade steps sellers are shown.

### D7 — API credits is in scope

The API-credit storefront materializes through the same payments stage and its buyer approves
through the same `PaymentApproval`; `buyer-orchestration`'s "Payment buyers preserve accepted
state" names it beside VM and bare metal. D1–D6 apply to it, and leaving it out would leave it on
a configured fee that Payments refuses after a rate change.

### D8 — The contract is vendored, and its consumers are proven against its vectors

Once Payments publishes the contract, its schema and vectors are vendored under
`kit/arkhai-payments/schema/SOURCE.md`'s pin and the wire models regenerated, as today's contract
is. A Python `verify_fee_quote` mirrors the published verifier — signature and bindings only, no
clock — and is tested against the published vectors. The kit's fixture authority and the
payments-lane double gain quote creation, the quote read and keyed quoted approval, and
`check-generated` and `check-vectors` cover them. Every rate in SCM's public tests, examples,
documents and logs is a generic synthetic rate, unrelated to any deployment's rate or activation
policy.

### D9 — What this change never alters

An accepted deal keeps the fee its stored mandate carries through stops, refunds and disputes
(`require_bound_to`); a stored mandate with no quote stays valid; an outstanding valid checkout
keeps its quote until its original deadline. The listing price and seller terms, Stripe processing
costs and any deployment's rate are untouched.

### D10 — The buyer's explicit approval is unchanged in what it pays

The fee moves only the seller's net, so the buyer's confirmation shows what it showed: the agreed
terms for VM, the validated mandate, its fee included, for API credits, the disclosures for bare
metal. The approval request carries the quote reference and key (D3, D4).

### D11 — Implementation cadence, held behind the provider's contract

Two rounds, each reviewed before the next:

- **Round 1, wire-independent, two sessions.** First the storefront: D1's preparation seam
  against a provisional in-kit quote port with test doubles, D5's table and migrations, D6's
  configuration retirement, readiness, examples and charts. Then the buyer: D4's key, D5's
  run-log event, D3's quote-less path and the resume paths, behind the same port.
- **Round 2, after Payments publishes its contract, two sessions.** First D8's vendoring, the
  client's quote methods and the verifier; then the doubles and the lanes: a step between two
  synthetic rates with an earlier quote just before and at its deadline, recovery from a lost
  response, an altered, unrelated and expired quote, and an upgraded and an older storefront side
  by side, each with exactly one approval.

The Payments contract is recorded as a gate in the change's index notes, not as a dependency, since
it lives in another repository. Lane runs are scheduled so they do not run concurrently with other
integrated acceptance gates. Decided by the owner, relayed by the coordinator, as D3–D10 were.

## Principles

Stated by the owner; candidates for `docs/development/ARCHITECTURE.md` at promotion:

- The service fee is Payments' decision; no SCM consumer falls back to a locally configured rate.
- When a fee cannot be quoted, only new paid bookings pause; accepted and outstanding obligations
  and contact-only listings continue.
- Every consumer of a checkout uses the same verified quote.

## Risks / Trade-offs

- Payments' availability now gates new paid acceptances, and acceptance waits for one bounded
  Payments call.
- The provider's contract is unsettled: its approval recovery and rollback are under review, and
  its names are held. Round 2 waits on its publication; a change to the approval semantics returns
  this design to design.
- An older storefront's paid bookings work only while Payments' legacy admission is on.
- `kit/arkhai-payments` and the lock files are also touched by open pull request #387; the
  version bump and lock are coordinated with it before implementation edits them.

## Migration Plan

1. Payments with quotes deploys, legacy admission on; nothing in SCM changes.
2. Upgraded storefronts and buyers deploy. Each storefront's migration adds D5's table; a profile
  still stating `fee_bps` is ignored and reported. Older and upgraded storefronts and buyers work
  side by side.
3. Payments' decision to require quotes pauses only new paid bookings at storefronts not yet
  upgraded.
4. The `fee_bps` compatibility path retires at its release, after which a profile stating it is
  refused naming its removal.

Rolling a storefront back restores its pre-upgrade backup; outstanding valid quotes remain at
Payments and are honoured until their deadlines.

## Open Questions

- The provider's route, field, header and refusal names, and the approval recovery semantics its
  review is settling. Revisit when Payments publishes its contract, before round 2 is planned in
  detail; a semantic change returns this change to design.
