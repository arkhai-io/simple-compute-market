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

SCM consumes a fee-quote contract the payments provider has not yet published. This design states
what SCM requires of it, and every route, field, header and refusal name below is provisional until
the provider publishes them:

- the payee creates a quote for the mandate's pre-fee terms `{from, to, parts, deal, nonce,
  expires}` with the attested acceptance `{at, termSeconds}`, where `expires == at + termSeconds`
  and `at <= now < expires`; an identical request returns the stored quote, and a deal has one
  quote;
- the quote is signed with the receipt key under its own protocol tag, so the receipt trust pins
  SCM already configures verify it;
- the payer adopts it by naming it in its approval, under an `Idempotency-Key`; a quote-less
  approval is admitted at the current rate only while the provider's legacy admission is on;
- payer and payee read a quote by its terms hash, with an `active` or `expired` status;
- the payee may state the fee it expects in the request. A first issuance at another rate is refused
  `409 fee_override_conflict`, storing nothing, while an exact repeat returns the stored quote
  before any expectation is compared;
- before a deal exists, an unsigned, revisable fee schedule may be read; a permission-restricted key
  needs `fees:read`.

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
- no consumer ever falls back to a locally configured rate, and the rate leaves SCM's examples and
  hardcoded defaults and every Arkhai configuration;
- the fee follows SCM's existing hint precedence. A storefront
  may state an explicit fee or leave it unset; an independent deployment may settle with another
  compatible provider at its own fee, with no Arkhai client; Arkhai leaves the fee unset, and only
  the verified quote bound to the mandate decides an Arkhai settlement;
- older storefronts migrate once, and a retry or reopened checkout never extends a deadline.

## Goals / Non-Goals

**Goals**

- Each new paid checkout's fee comes from Payments' signed quote, obtained by the storefront at
  acceptance and verified by both parties, and is honoured until the original approval deadline.
- A storefront that cannot obtain a valid quote pauses only new paid bookings.
- An approval keeps one operation identity across every retry and resume, so a retry never renews a
  quote or becomes a second charge.
- Both parties retain the signed quote that governed their checkout.
- The once-required `fee_bps` leaves every consumer's configuration through a stated retirement.
- A role may deliberately state its fee: checked against a provider that quotes, and used with an
  independent provider that issues none.

**Non-Goals**

- Payments' own contract, its rate, its legacy admission setting, and activating any rate: each is
  Payments' and its operators' decision.
- Any hosted configuration, production promotion, live rental or credential action.
- Listing price, seller commercial terms, and Stripe processing costs.
- A seller's private view of its fee and proceeds, which no SCM surface presents beyond the payments
  check's advisory schedule (D15).
- Granting `fees:read` to any credential.
- Resuming an interrupted bare-metal approval, which the bare-metal buyer does not do today.

## Decisions

### D1 — The storefront obtains the quote inside acceptance, and refuses a new paid booking without one

The runtime awaits a mechanism preparation step after `_fix_acceptance_time` and before
`build_artifacts`. For `arkhai.payments.v1` the payments stage, in that step:

1. derives the pre-fee terms from the accepted Agreement;
2. creates the quote as the payee, naming the role's explicit fee as the expected fee when it states
   one (D17), repeating the identical request on an unknown outcome within a
   stated bound — an identical request returns the stored quote, so the repeat is the same request;
3. derives the mandate with the quote's fee and verifies the quote through D8's one verifier: the
   signature and issuer against the receipt trust pins at its `issuedAt`, its `livemode` against the
   configured mode, its terms hash, its fee as the mandate's, its signed `transaction` as the
   derived mandate's transaction ID, and its attested `at`, `termSeconds` and `expires` against its
   own derivation, the storefront checking that it is the terms' payee and, when it states an
   explicit fee, that the quote's fee equals it (D17);
4. records the verified quote (D5), and hands the fully bound quote and mandate to
   `build_artifacts`.

These steps are a quoting provider's; D18 gives the step for a provider configured as issuing none.

The call to Payments runs off the event loop. Without a verified quote nothing is recorded and the
thread stays open, and the refusal says whether trying again can help. The preparation step raises
one mechanism-neutral refusal of the negotiation runtime, carrying a code and whether it is
retryable, and every acceptance route, an administrator's force-accept included, maps it once:

| Cause | Answer | Retry |
|---|---|---|
| Payments unreachable or timing out, a `503` while it reconciles, a missing quote route (a rollback), or any refusal not classed below | `503 payments_fee_quote_unavailable` | yes |
| seller fault: a refused credential, an unauthorized or unknown account, a protocol violation (an empty, malformed, unknown-status or wrong-kind answer, or a quote that does not verify), or a missing explicit fee (D18) | `409 payments_seller_fault` | no |
| a conflict with the explicit fee (D17) | `409 payments_fee_override_conflict` | no |

The body is `{"error": <code>, "listing_id": …, "hint": <fixed text for the code>}`: no rate, cause
or credential leaves the storefront, whose log and stage events name the cause, a seller fault as an
error. These are new values on SCM's negotiation routes. A released buyer treats any error answer as
a failed negotiation, so it needs no change, and a compatibility test proves that for each. Only the
temporary causes are retried. No answer other than a verified quote yields an acceptance. A later
attempt at a later instant has a new `accepted_at` and so a new deal and quote, and a quote left by
a failed attempt is never adopted and expires; an identical retry at the identical whole-second
instant addresses the same deal and the same request, so it may adopt the same quote, which is
verified afresh before anything is recorded and is still within its own deadline. Servicing, other
mechanisms and contact-only listings are untouched. Settled on design review 60 F3 and F7, by the
owner, relayed by the coordinator (workflow log seq 145 and 148). Rejected: one retryable refusal
for every cause (buyers retry what only the seller can fix, against `settlement-servicing`'s
"Seller integration faults are blocked, not retried"); each storefront and route catching payments
errors itself (repeats the mapping and names a mechanism in shared routes).

**The opening preview runs no preparation step.** `NegotiationRuntime.preview_opening` shares
`_plan_opening` with `start`, so on an accepting decision it fixes the acceptance time and builds
the accepted artifacts. `market-composition`'s "Kit-owned synchronous negotiation runtime" requires
a side-effect-free preview that records no artifact, and its "Storefront deal controls are kit-owned
route services" requires evaluate-negotiate to make no durable write. The preparation step creates
a quote at Payments and writes D5's row, so the preview never runs it. With no quote there is no
mandate to build, so the preview builds no accepted payments artifact. It reports its decision as
it does today, and never reports a payments refusal, because it never asks Payments.
The owner confirmed this condition on planning's return (it follows from those requirements).

Decided by the owner, relayed by the coordinator. Rejected: falling back to the configured fee when
quoting fails (a local rate, which the owner ruled out; an explicit fee is an expectation checked
against the quote, never what a failed quote falls back to); accepting without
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
(refused by every released buyer and by a rolled-back storefront servicing its rows, and two staged
releases to make safe); a new top-level acceptance-response field (a mechanism's evidence in the
core storefront's models, and the buyer would still learn nothing of the quote's status).

### D3 — The buyer trusts the verified quote, or Payments' own legacy admission, never a local rate

This is the buyer of a quoting provider; D16 adds the explicit fee it may state, and D18 gives the
buyer of a provider issuing no quotes.

- **An `active` quote** is adopted only when it verifies through D8's one verifier: signature and
  issuer at `issuedAt` against the receipt trust pins, `livemode`, the terms hash and
  `transaction` against the buyer's own derivation, the fee as the mandate's, and the attested
  `at`, `termSeconds` and `expires` against the Agreement, the buyer checking that it is the
  terms' payer. The buyer then approves naming the quote.
- **An exact `404 quote_not_found`** means the seller's storefront issued none: an older
  storefront. The buyer approves without a quote, and Payments decides at its own current rate,
  only while Payments' legacy admission admits it; once it refuses `fee_quote_required`, the buyer
  reports that the seller's storefront must upgrade. This is the only quote-less path with a quoting
  provider, and D14 bounds it.
- **An `expired` quote**, or one that is altered or unrelated, is refused locally before any new
  approval (on a resume, only after D4 has established that none was sent); an expired one is reported as needing a new checkout, which is a new acceptance and a
  new quote under Payments' current policy, never a renewal. A resume of a recorded approval
  request is not a new approval (D4).
- **Any other answer** — an error, an empty or malformed body, an unknown status, a quote of
  another kind — is refused before any approval and reported as a payments integration fault; it
  never opens the quote-less path.

The buyer no longer takes the fee of a quoted checkout from any configuration. Older buyers and
storefronts keep today's behaviour, so the combinations the change admits across a rate step are
those of the Migration Plan's matrix. Rejected: requiring a quote always (refuses older storefronts
before Payments requires quotes, defeating the side-by-side transition); keeping the buyer's
`fee_bps` for quote-less approvals (a local rate).

### D4 — An approval's operation identity is derived from its transaction id

Every approval, quoted or quote-less, carries `Idempotency-Key: approve-<transaction_id>`, following
the client's `reverse-<transaction_id>` precedent (`client.py`), so no crash can mint a second key.
The key alone does not fix the request: the approval's body — the mandate, the quote reference and,
by the buyer's `attach_agreement` policy at the time, the Agreement — is the request the key names.
SCM requires the provider to bind the payer, the transaction id and the quote reference to the key,
and re-sends the exact body, so recovery rests on no provider's view of what else may differ. Nor
does the key identify where it was sent: a key is known only
to the Payments service that received it. So before its first send the buyer records the exact
approval request, the body as it will be sent, with the authority it is prepared for — the
configured service origin, service identity and mode — in D5's run-log event; recording it marks
that a send may have happened.

**One prepared request, one sending path.** `kit/arkhai-payments`' client gains two operations.
`prepare(mandate, agreement)` checks the Agreement's hash against the mandate, as approving does
today, and returns an immutable prepared request: the operation key, the exact encoded body, and
the authority. `send_prepared(prepared)` sends exactly that body under its key, and refuses before
sending when the client's authority is not the prepared request's. `PaymentApproval` prepares,
logs the prepared request, then sends it; a retry and a resume send the recorded prepared request
through `send_prepared`, never rebuilding it. The logged bytes are the sent bytes because there is
no other path that sends an approval.

- **A retry** within the run re-sends that recorded request under the same key.
- **A resume** that finds a recorded request re-sends exactly those bytes under the same key,
  whatever the configuration now says of the request and without D3's status gate, to the
  recorded authority only: the provider reconciles it with the original operation, as SCM
  requires of it — its receipt, pending state or terminal outcome, even after the quote expired — or, if
  no send ever reached it, judges it afresh, an expired quote then refused by Payments and never
  renewed. The buyer never answers an uncertain outcome by starting another operation.
- **A resume whose configured authority differs** from the recorded one — another service origin
  or mode, or a recorded service identity the configuration no longer lists among its receipt
  identities — is refused before any send, naming the recorded authority and the run: a key the
  configured service never received would start a second operation there. The origin and mode
  must match exactly. The identity matches while it is any configured receipt identity, current
  or retiring, since the configuration models a receipt-key switch as one service whose old key
  keeps overlapping, so a switch never strands a recorded approval; a removed key is refused. The
  operator restores the configuration naming the recorded authority and resumes, which recovers
  the original operation. Moving to another origin of the same service is not inferred, since SCM
  has no proof before sending that two origins are one authority. Resuming also takes the run's
  exclusive lock across reading, recording and sending, so two overlapping resumes cannot prepare
  or send two requests, and checks the recorded settlement data against the accepted Agreement
  before it sends. A fresh VM or API-credit buy holds the same lock from before its acceptance
  is logged until its settlement returns, so no resume prepares a request beside it, and a
  bare-metal buy holds it from preparing its approval through its last send.
- **A run with no recorded request may already have sent one.** A released buyer approves with no
  key and records nothing first. So before any new approval, a resume reads the transaction for the
  accepted mandate's ID, as payer: at the run's recorded authority when it has one, and otherwise
  at the configured trusted service.
  - A transaction whose signed snapshot verifies exactly against the accepted Agreement, the
    mandate, its parties, its transaction ID and the configured mode is adopted: no approval is
    sent, and the run goes on to commit. For a run with no recorded authority, that signed snapshot
    is itself the proof that this service holds the original approval. It is never adopted on a
    known change of service, a conflict over the authority or an ambiguity.
  - Only a definite not-found from the run's recorded authority leads to a new approval through
    D3's checks.
  - Anything else — an ambiguous or unreadable answer, a snapshot that does not verify, another
    provider, a configured service that is not the recorded one, or a not-found where no authority
    is recorded — holds the run: nothing is sent, and the buyer never suggests a new checkout.

  A buyer records its configured authority in the run log before it logs an acceptance, so its own
  runs prove it. A released run records none, and nothing else counts as evidence of its authority,
  an operator's statement included: it adopts a verified transaction or is held, and never approves
  anew. A held run's log is kept as written, and the resume reports the run as held, naming the run,
  its transaction ID and its approval deadline. Bare metal resumes no approval. The hold has no
  override: it can keep a released run that never sent from being paid, and no approval is admitted
  after the mandate's deadline. Buyers therefore settle the runs they mean to pay before upgrading
  (Migration Plan). Settled on design review 60 F1, by the owner, relayed by the coordinator
  (workflow log seq 139), and on design review 72 F1 and F3 (seq 170–171 and 176–177). Rejected:
  treating an unrecorded run as never sent (a local refusal then invites a second checkout for an
  approval already held); an operator attesting the original service (a wrong attestation approves
  at a second service); holding a released run whose verified transaction is found (strands a run
  already approved); only telling operators to finish runs before upgrading (nothing enforces it,
  so the hold stands beside the instruction); relying on the provider to answer a repeat (a
  released run has no key, and the new request may differ).

A refusal of the recorded request as a reused key, which no recorded request should meet, is
reported naming the conflict and never re-sent under another key.

The authority binding and the refusal before sending were decided by the owner on design review 14
F1, and the prepared request with its one sending path on design review 14 F2. Rejected: replaying
to whatever service the configuration now names (a changed origin or identity starts a second
operation at a service that never saw the key); admitting a moved origin once its equivalence is
proven (no contract operation proves it before sending; a signed transaction read proves a found
operation, but a missing one cannot tell a service that never received the request from another
service); a replay-only operation taking a recorded body beside today's `approve` (first send and
replay keep separate construction paths, so the logged bytes may not be the sent ones).

Amended by the owner's decision on design review 05 F1. Rejected: a random key persisted before the
request (a crash before it is persisted makes a new key, which Payments refuses while the deal is
held); rebuilding the request from the current configuration on resume (a changed `attach_agreement`
changes the body, which a provider binding the whole request refuses as a reused key, and D3's
expiry refusal would stop a resume after the deadline from ever learning the original outcome);
narrowing recovery to unchanged settings and live quotes (leaves a buyer who may have been charged
unable to reconcile, against the owner's decision that a retry reconciles with the original
operation).

### D5 — Each party retains the signed quote

- **Buyer.** Before its first approval send, the buyer appends a run-log event holding the signed
  quote as read, its status, the terms hash, and the prepared approval request — the operation key,
  the exact body and the authority it is prepared for (D4) — or the finding that no quote exists for
  the terms, or that its provider is configured as issuing none (D18), beside the `settlement_data`
  the run log already holds; `load_deal_context` reads it back on resume.
- **Storefront.** A kit-owned table holds the signed quote, keyed by negotiation id and terms hash,
  with its transaction id, its deadline and when it was recorded. It is written in D1's preparation
  step only once the quote has verified, before the acceptance commits, so a committed acceptance
  with a quoting provider always has its quote. A second record under one key holds the same quote
  or none: a different quote is refused as a payments integration fault, and the first stands. An
  acceptance that fails after the row is written — a hold lost to another buyer, a failed commit;
  acceptance is several commits — leaves a row that records no acceptance: an orphan row never
  establishes an accepted checkout, and no reader treats it as one. A checkout's quote is the row
  matching an acceptance the runtime recorded, whose record and lifecycle are the runtime's,
  unchanged. `kit/arkhai-payments` contributes the table as its own segment of the VM, bare-metal
  and API-credit storefronts' migration chains, as `kit/contact-exchange` does. Rolling a storefront
  back across it restores the backup taken before the upgrade, as every storefront migration does.
- **The storefront table's retention** is configured, as `persistence.md`'s "State kept for
  notification or audit is retained by time" requires: `[Settlement.arkhai_payments]
  fee_quote_retention_seconds`, a number of seconds or `indefinite`, counted from the quote's
  deadline, with a sweep interval, following `kit/contact-exchange`'s `retention_seconds`. Its
  default is `indefinite`: the signed quote is the seller's evidence of the fee Payments promised,
  which a dispute or refund on a long rental may need long after acceptance. A seller's finite
  setting prunes rows past it, orphan rows under the same setting. No retained row refers to a
  quote row — `settlement_data` does not — so pruning leaves no reference dangling. The fee itself
  stays Payments' decision; the setting governs only how long the storefront keeps its evidence.
  Decided by the owner on design review 05 F5; rejected: a finite default (loses a long or disputed
  deal's evidence unless the seller raised it), and indefinite retention fixed in code (a retention
  no seller could bound).

Rejected: no storefront retention (a seller that cannot reach Payments would hold nothing of what
Payments promised); the quote inside the stored `settlement_data` (an older image servicing the row
refuses it). The table does not block `own-settlement-evidence-in-kit`, which may later fold it
into a unified evidence store.

### D6 — `fee_bps` retires; Payments with quotes deploys first

- The storefront stops reading `fee_bps`, and publication readiness keeps its `fee_policy_missing`
  blocker only for a provider configured as issuing no quotes with no explicit fee (D18).
- A seller's or buyer's profile still stating `fee_bps` is accepted and ignored, and readiness and
  status report it as ignored. This is a compatibility path, and this change ships only it.
  Its retirement is the row this change adds at closeout to the release handbook's "Compatibility
  to retire": it retires at the second release after the first release carrying it, and what
  retiring removes is the accepting and reporting path; a deployment still stating the setting
  then meets a refusal naming its removal, that the fee comes from the provider's quote, and
  `fee_override_bps` for a role that must state one, as
  `dispute_authority` is refused today. That refusal is the work of the unit of work that retires
  the row, before that release's candidate, as the release handbook says; this change's
  specification states only the behaviour it ships. Refusing it at once would stop an upgraded
  storefront, its servicing included, until its deployment's values were edited. Settled by the
  owner on design review 14 F3; rejected: a version-aware cutoff implemented now (couples
  configuration parsing to a release number not yet set, and leaves a timer where retirement
  deletes the path).
- `fee_bps` and its defaults leave the quickstart, the examples, the chart values and the e2e
  settings, and none of them states `fee_override_bps` or `fee_quotes = false` in its place. The
  payments-lane double keeps its own fee setting: it stands in for Payments' policy.
- Payments with quotes deploys before upgraded storefronts; an upgraded storefront facing a Payments
  without quotes pauses new paid bookings (D1). `check-payments` proves the quote read, so an
  operator learns this before taking bookings: for a quoting provider it reads the quote for a terms
  hash no mandate has, under the storefront's credential, and passes that step only on the exact
  `404 quote_not_found`. A missing route, a general `404`, any other answer or an unreadable one
  fails the check, naming the quote read. With `fee_quotes = false` the probe is reported as not
  applicable. The lanes and the charts' Helm test stay mandatory, so an upgraded storefront deployed
  before Payments serves quotes fails them. Settled on design review 60 F6, by the owner, relayed by
  the coordinator (workflow log seq 154); rejected: reporting the probe without changing the result
  (a storefront that can take no paid booking would pass its deployment test).
  The operator handbook states the upgrade steps sellers and buyers are shown, and the Migration
  Plan's matrix: across a rate step an older storefront's and an older buyer's new checkouts are
  refused until they are upgraded or their `fee_bps` moves to the new rate, and older buyers are
  refused once Payments' legacy admission is off. Stepping a rate, and when, stays Payments'
  operators' decision under its own approval gates; this change activates none.

### D7 — API credits is in scope

The API-credit storefront materializes through the same payments stage and its buyer approves
through the same `PaymentApproval`; `buyer-orchestration`'s "Payment buyers preserve accepted state"
names it beside VM and bare metal. D1–D6 and D12–D19 apply to it, and leaving it out would leave it
on a configured fee that Payments refuses after a rate change.

### D8 — The contract is vendored, and its consumers are proven against its vectors

Once Payments publishes the contract, its schema and vectors are vendored under a pin in
`kit/arkhai-payments/schema/SOURCE.md` and the wire models regenerated, as today's contract is.
Nothing is vendored until the source has an approved public provenance and an exact, verified schema
pin; the existing record stays as it is meanwhile, and the provenance work is open in the change
index. Settled on design review 60 F5, by the owner, relayed by the coordinator (workflow log
seq 157). A Python `verify_fee_quote` mirrors the published verifier — signature and bindings only, no
clock — and is tested against the published vectors. It is the one verifier both parties use (D1,
D3): it checks the signature and issuer, the mode, the terms, the fee, the transaction against the
derived mandate and the attested acceptance, and returns a typed, fully bound quote that its caller
acts on, or a stated failure; each caller adds only its own role's account check. Before the
contract is published, round 1's provisional port returns the same typed result. The kit's fixture
authority and the payments-lane double gain quote creation with its expected fee and conflict, the
quote read and keyed quoted approval, and `check-generated` and `check-vectors` cover them. Every
rate in SCM's public tests, examples, documents and logs is a generic synthetic rate, unrelated to
any deployment's rate or activation policy.

### D9 — What this change never alters

An accepted deal keeps the fee its stored mandate carries through stops, refunds and disputes
(`require_bound_to`), whatever `fee_override_bps` or `fee_quotes` says since; a stored mandate with
no quote stays valid; an outstanding valid checkout keeps its quote until its original deadline. The
listing price and seller terms, Stripe processing costs and any deployment's rate are untouched.

### D10 — The buyer's explicit approval is unchanged in what it pays

The fee moves only the seller's net, so the buyer's confirmation shows what it showed: the agreed
terms for VM, the validated mandate, its fee included, for API credits, the disclosures for bare
metal. The approval request carries the quote reference and key (D3, D4).

### D11 — Implementation cadence, held behind the provider's contract

Two rounds, each reviewed and validated before the next. Each round passes every evidence kind the
repository requires: round 1 changes no fee behaviour of the running storefronts or buyers, so the
lanes it leaves behind still pass, and round 2 replaces that behaviour only once the contract and
the lanes' doubles serve quotes.

- **Round 1, compatible with today's fee behaviour, two sessions.** It lands the seam, the quote
  evidence and approval recovery. Every storefront and buyer still derives and checks the mandate
  with its configured `fee_bps`, as today, and still reads it.
  - *The storefront session.* The runtime's awaited preparation step, which a composition may
    supply and the preview never runs (D1). The payments kit's seller preparation behind a
    provisional in-kit quote port: deriving the pre-fee terms, creating the quote off the event
    loop with its bounded repeat, and verifying it through the verifier's interface (D1, D8). It is
    proven with in-process doubles of the port at unit and library-integration level, and is not
    wired into the deployed compositions. D5's table, its store, its retention setting and sweep,
    and its segment in the VM, bare-metal and API-credit migration chains.
  - *The buyer session.* D4's operation key on every approval, and the client's `prepare` and
    `send_prepared` over the immutable prepared request with its authority. The run-log event that
    records the prepared request before its first send (D5). Re-sending the recorded request
    through `send_prepared` on a retry and a resume, and refusing a resume whose configured
    authority differs before any send (D4). This is all wired into the VM, bare-metal and API-credit buyers. Today's
    Payments and the lanes' double ignore the key, so approvals behave as they do now. Approving
    still checks the configured fee. The quote read and D3 wait for round 2.
- **Round 2, three sessions, all held** until Payments' signed contract and vectors are published
  and reviewed. It integrates the published contract and replaces `fee_bps`.
  - *The contract session.* D8's vendoring and regenerated models, the client's quote creation with
    its expected fee and conflict refusal (D17) and quote read, the verifier tested against the
    published vectors in place of the provisional port, and the kit's fixture authority serving
    quotes.
  - *The switch session.* The three storefronts obtain and record the quote at acceptance (D1, D5)
    and derive the mandate with its fee. The three buyers read, verify and adopt it, or take the
    quote-less path (D3, D14), with the quote in the run-log event. `fee_override_bps` and
    `fee_quotes` take effect in every storefront and buyer, with the conflict refusal, the buyer's
    own comparison and the path without quotes (D12, D13, D16–D18). `fee_bps` is ignored and
    reported, its readiness blocker narrows to D18's case, and it leaves the examples, charts and
    e2e settings. `check payments` reports whether Payments answers the quote read and the advisory
    schedule (D15), and the operator handbook states the upgrade steps (D6).
  - *The lanes session.* The payments-lane double serves quote creation, the quote read and keyed
    quoted approval (D8). The lanes cover a step between two synthetic rates with an earlier quote
    just before and at its deadline, recovery from a lost response before and after the deadline, an
    altered, unrelated and expired quote, and the Migration Plan's matrix: each admitted combination
    with exactly one approval, and each refused one with its stated refusal. They also cover an
    explicit fee matching and then conflicting across a rate step, an earlier quote recovered after
    the step by an identical request, and a provider without quotes.

Round 1's interim behaviour, the configured fee, never lands: the change merges whole, after round
2. So no released storefront or buyer has both the seam and a local rate, and the owner's rule that
no consumer falls back to a configured rate holds for everything released.

Changed by the owner on planning's return. In the cut first chosen, round 1 retired the configured
fee against the provisional port. Its validation could not pass, because every paid scenario in the
pipeline fails against a payments double with no quote route. Rejected: moving provisional quote
routes into the double in round 1 (speculative wire work before publication, reworked if the
contract's names change); keeping the first cut and waiving the `pipeline` kind for round 1 (a
validation gate the owner keeps).

The Payments contract is recorded as a gate in the change's index notes, not as a dependency, since
it is not this repository's work. Lane runs are scheduled so they do not run concurrently with other
integrated acceptance gates. After the revision of 22 December the owner, relayed by the coordinator
(workflow log seq 128 and 129), kept these two rounds, round 1 as built. Rejected: an earlier round
of its own for the two settings and the path without quotes, which needs no published contract
(breaks the hold on work after round 1, and changes the same acceptance code twice). Design review 60's decisions land in round 2: the resume's transaction read and the authority record
(D4) rework section 7's resume, the refusal classes (D1) rework section 3's preparation, and the
runtime refusal, the quote-read probe and their tests join the switch and lanes sessions, with a
lost response against a provider without quotes. No step of
either round activates a rate or promotes anything to production. Notice to sellers and the
activation of a rate are gates of their own, outside this change, and meeting this change's gates
opens neither. Decided by the owner, relayed by
the coordinator, as D3–D10 were.

### D12 — A new setting states an explicit fee, and a leftover `fee_bps` never does

SCM resolves a term a lower party may suggest through one precedence: the storefront's override, the
hint, then the storefront's configured default (`storefront-publication`, "Domain-owned publication
and hold hints"). The fee follows it with its last tier deliberately absent: a role's explicit fee,
then the provider's fee, then nothing. The explicit fee is `[Settlement.arkhai_payments]
fee_override_bps`, an optional integer from 0 to 10000, unset by default and unset in every Arkhai
configuration.

The precedence orders what is stated, and the explicit fee has two effects, never a replacement of a
quoting provider's fee: with a provider that quotes it is the expected fee, and a new booking whose
quote differs is refused (D17), with no force and no fallback; with `fee_quotes = false` it is the
fee (D18). A quote already issued and accepted keeps its fee. Worded on design review 60 F8, by the
owner, relayed by the coordinator (workflow log seq 160); rejected: renaming the key.

```toml
[Settlement.arkhai_payments]          # settling with Arkhai Payments: no fee is stated
service_url = "https://payments.example"
```

A `fee_bps` a profile still states is not an explicit fee. `marketplace-v0.5.0`, the latest release,
publishes no payments listing without it (`fee_policy_missing`), so its presence cannot show that
the seller chose a fee; it stays ignored and reported on D6's schedule. A deployment that needs its
fee stated moves it to `fee_override_bps` on upgrade. Release 0.5.0 refuses keys it does not know,
so a rollback restores the configuration matching that release with its backup.

Decided by the owner, relayed by the coordinator (workflow log seq 125 and 126). Rejected: `fee_bps`
read as the explicit fee (every upgraded seller that left the once-required key in place would be
refused new bookings at the next rate change, the failure this change removes); `fee_bps` read only
where the provider issues no quotes (a role with a quoting provider could state no expected fee); no
explicit fee (an independent provider issuing no quotes could not be used).

### D13 — A role states that its provider issues no quotes; nothing infers it

`[Settlement.arkhai_payments] fee_quotes` is a boolean, `true` by default. `false` is the operator's
explicit assertion that the configured service is an authorized independent provider issuing no
quotes.

```toml
[Settlement.arkhai_payments]          # an independent provider that issues no quotes
service_url = "https://payments.independent.example"
fee_quotes = false
fee_override_bps = 200
```

| `fee_quotes` | `fee_override_bps` | A new paid checkout |
|---|---|---|
| `true` | unset | the verified quote decides the fee: Arkhai's configuration |
| `true` | 200 | the quote request expects 200, and a quote at another fee is refused (D17) |
| `false` | 200 | the mandate is derived at 200, with no quote (D18) |
| `false` | unset | none: readiness blocks new paid listings, naming `fee_override_bps` |

The mode is never inferred from an error, a missing route, `quote_not_found` or the presence of an
explicit fee, and a failed quote never switches it. SCM cannot recognise which service is Arkhai's.
A role asserting `false` against a service that quotes is held by that service's own admission,
which refuses a fee other than its current one, and every quote-less approval once it requires
quotes. Readiness and status report `fee_quotes = false`.

**What compatible means.** A provider without quotes implements SCM's vendored contract except the
quote routes. In particular it answers a repeated approval of the same transaction from the original
operation, and serves the payer a transaction read that says definitely when there is none (D4).
`fee_quotes = false` asserts this too; SCM cannot check it, and an ambiguous answer is failed
closed. Settled on design review 60 F2, by the owner, relayed by the coordinator (workflow log
seq 142); rejected: sending such a provider one approval with no repeat or resume (admits weaker
providers at the cost of recovery and a second sending behaviour).

Decided by the owner, relayed by the coordinator (workflow log seq 125, 126, 128 and 129). Rejected:
a `fee_source` of `quote` or `configured` (suggests an explicit fee is invalid with a quoting
provider); inferring the mode from the explicit fee (would bypass quotes at Arkhai); detecting it
from the service (an error or silence states nothing about what a provider issues).

### D14 — The quote-less path stays exactly the existing legacy matrix

D3's quote-less approval is kept unchanged for the interval before Payments requires quotes: only on
an exact `quote_not_found`, only for an older storefront's checkout, admitted only by Payments'
legacy admission at its current rate. The Migration Plan's matrix states every case. Once Payments
requires quotes, only new paid bookings without a valid quote pause; valid issued quotes, accepted
deals and recorded approvals continue.

Nothing here widens it. An upgraded storefront whose provider quotes never accepts without a quote.
A buyer stating an explicit fee compares it with the mandate's on this path too, before approving
(D16). A provider asserted to issue no quotes is D18's path, not this one.

`quote_not_found` is an authenticated answer about the terms, not an unobtainable quote, so it
opens the path; a missing route, an unsupported provider and every other answer do not. The same
answer is given to a caller outside the parties, so it does not by itself prove the storefront is an
older one: Payments' admission, not the buyer's reading, decides the fee. The owner reaffirmed this
path, relayed by the coordinator (workflow log seq 137).

Decided by the owner, relayed by the coordinator (workflow log seq 125, 126, 128 and 129). Rejected:
dropping the path now (an upgraded buyer could not buy from a released storefront before quotes are
required, a material change to the settled matrix); extending it to upgraded storefronts or explicit
fees (a second way around the quote).

### D15 — The fee schedule is advice in the payments check only

Each storefront's `check-payments` may read the provider's fee schedule and show its applicable
rate, a pending change, and whether the role's explicit fee conflicts with either. The read is
unsigned and revisable, and a permission-restricted credential needs `fees:read`, whose grant is
outside this change. Without it, or on any error or missing route, the check prints that the
schedule is unknown, and its result does not change. Publication readiness, quoting, acceptance and
approval never read it.

Decided by the owner, relayed by the coordinator (workflow log seq 125, 126, 128 and 129). Rejected:
the read in publication readiness (payments readiness contacts no service
by design, and an unreadable schedule would become a publication question); leaving it out (a seller
stating a fee would learn of a conflict only from a refused booking).

### D16 — The buyer states its own explicit fee and checks independently

The buyer's section has the same two settings. With a quoting provider the verified quote decides
(D3); a buyer stating an explicit fee also requires the mandate's fee to equal it, and refuses
before approving when it does not. With `fee_quotes = false` the buyer must state the fee, derives
the mandate with it, and refuses a mandate that differs, as it checks its configured fee today. A
resume of a recorded approval request compares nothing (D4).

So buyer and seller agree the fee of a provider without quotes outside SCM, and a buyer sets both
settings itself: a seller that changes its fee breaks each such buyer until it follows. The buyer's
refusal names its own setting. No role infers the mode, and no Arkhai role is configured
`fee_quotes = false`; a buyer set so against a quoting provider is an operator's misconfiguration,
held only by the provider's admission. To recover, a buyer states the settings its seller uses and
starts a new checkout, while a run already holding an approval is resumed (D4). Settled on design
review 60 F4, by the owner, relayed by the coordinator (workflow log seq 151); rejected: a fee
ceiling the buyer states (replaces the exact check).

It follows from the owner's direction that the buyer checks the Agreement independently; confirmed
by the owner, relayed by the coordinator (workflow log seq 128 and 129). Rejected: accepting
whatever fee the seller's mandate carries (no independent check).

### D17 — A conflicting explicit fee refuses the booking, and the expectation is never dropped

With a quoting provider, a storefront stating an explicit fee names it in its quote request as the
expected fee; one stating none omits it (names provisional):

```http
POST /fee-quotes
{ "terms": { … }, "acceptance": { "at": …, "termSeconds": … }, "expectedFee": { "bps": 200 } }

409 { "error": "fee_override_conflict", "applicable": { "bps": 300, "policy": 4 } }
```

- **The conflict** refuses the acceptance `payments_fee_override_conflict`, in all three
  storefronts, answered `409` (D1). Nothing is recorded and the thread stays open. It is not a retryable refusal: only
  the seller's configuration or the provider's rate resolves it. The seller's log and stage events
  name both rates; the refusal the buyer reads names none.
- **A repeat after an unknown outcome** sends the identical request, its original expected fee
  included, whatever the configuration says by then. No path retries without it or with the
  applicable rate.
- **A recovered quote.** Payments answers an exact repeat with the quote it already issued, before
  comparing any expectation. The storefront verifies that quote, then compares its fee with the
  explicit fee before recording anything; a difference is the same refusal.
- Accepted deals, issued quotes already adopted and recorded approvals are never compared again.

It follows from the owner's direction; confirmed by the owner, relayed by the coordinator (workflow
log seq 128 and 129). Rejected: reusing `payments_fee_quote_unavailable` (invites the buyer to retry
what only the seller can fix); comparing in SCM alone (Payments would sign and enrol a deal at a fee
its payee disowns).

### D18 — A provider without quotes settles at the explicit fee, with no quote evidence

With `fee_quotes = false` the storefront's preparation derives the mandate from the Agreement with
`fee_override_bps`, calls no quote route, and writes no row in D5's table: the table holds only what
a provider signed. The derivation is the kit's existing one, reading the new setting. An acceptance
reached with no explicit fee is refused as D1's seller fault, and the seller's log names the missing
setting. Readiness's `fee_policy_missing` blocker remains for this case alone, and
names `fee_override_bps` even where a profile states `fee_bps`.

The opening preview builds no payments artifact here either (D1), and `check-payments` does not
probe the quote read, which this provider does not serve.

The buyer reads no quote, and its pre-approval event records that its provider is configured as
issuing none, beside the prepared request (D4). A resume re-sends that request to its recorded
authority under the same key, whatever the configuration then says. It recovers the original
operation because a compatible provider answers a repeat from it (D13); the lanes prove a lost
response with no second charge.

An independent provider that issues quotes under its own receipt identity is a quoting provider, and
D1–D5 apply to it as to Arkhai's. Neither case needs another client: the provider is the service the
section already names.

It follows from D12 and D13; confirmed by the owner, relayed by the coordinator (workflow log seq
128 and 129). Rejected: recording a locally made quote (reads as a promise no provider signed).

### D19 — Both settings belong to the role, never to a pool or a listing

A settlement clause's mechanism inputs are published in the listing's option, and the service fee
stays off listings and SCM's wire, so neither setting is a clause input, a pool hint or a per-pool
override. A seller settling with two providers runs a storefront for each.

It follows from D12 and the listing's published terms; confirmed by the owner, relayed by the
coordinator (workflow log seq 128 and 129). Rejected: a fee per pool or clause (publishes the fee,
and one section names one provider).

## Principles

Stated by the owner; candidates for `docs/development/ARCHITECTURE.md` at promotion:

- The service fee is the settlement provider's decision. A role's explicit fee is a deliberate
  statement, checked against a provider that quotes, and never a fallback.
- When a fee cannot be quoted, only new paid bookings pause; accepted and outstanding obligations
  and contact-only listings continue.
- Every consumer of a quoted checkout uses the same verified quote.

## Risks / Trade-offs

- Payments' availability now gates new paid acceptances, and acceptance waits for one bounded
  Payments call.
- The provider has not published the contract, so its names and approval recovery are provisional.
  Round 2 waits on publication; a change to the approval semantics returns this design to design.
- An older storefront's or older buyer's paid bookings work only while Payments' legacy admission
  is on, and across a rate step only once its `fee_bps` moves to the new rate (the Migration Plan's
  matrix).
- A role stating an explicit fee with a quoting provider is refused every new paid booking once the
  provider's rate moves from it, until the seller changes it; Arkhai's roles state none.
- A seller using an independent provider without quotes on release 0.5.0 takes no new paid booking
  after upgrading until its profile states `fee_quotes = false` and `fee_override_bps`. Readiness
  cannot see this case, since the default assumes a quoting provider and nothing detects otherwise;
  the payments check's quote read and the operator handbook's upgrade steps show it.
- A buyer of a provider without quotes must state the seller's mode and exact fee, agreed outside
  SCM, and has no payments check to tell it (D16).
- A released run records no authority, so its resume holds unless a verified transaction is found,
  and one that never sent cannot be paid through the upgraded buyer. Settling before the upgrade
  avoids it, and nothing enforces that (D4).
- Rolling a buyer back loses D4's protection for a run the newer buyer wrote; only an instruction
  guards it, and nothing enforces it (Migration Plan).
- SCM cannot check a provider's compatibility; `fee_quotes = false` asserts it (D13).
- `fee_quotes = false` set in error against a quoting service bypasses the quote while that
  service's legacy admission is on, at that service's current rate only (D13).
- `kit/arkhai-payments` and the lock files are also touched by open pull request #387; the
  version bump and lock are coordinated with it before implementation edits them.

## Migration Plan

1. Payments with quotes deploys, legacy admission on; nothing in SCM changes.
2. Upgraded storefronts and buyers deploy. Each storefront's migration adds D5's table; a profile
   still stating `fee_bps` has it ignored and reported. A deployment settling with an independent
   provider that issues no quotes states `fee_quotes = false` and `fee_override_bps` in the same
   upgrade: its sellers, and each of its buyers with the seller's fee (D16). While Payments' rate is unchanged, older and upgraded storefronts and buyers work side
   by side; across a rate step, older ones behave as today (the matrix below).
3. Payments' decision to require quotes pauses new paid bookings at storefronts not yet upgraded
   and refuses older buyers' approvals.
4. The `fee_bps` compatibility path retires at its release, by the later unit of work that retires
  its release-handbook row, after which a profile stating it is refused naming its removal.

Which combinations work, an older party being a released one carrying its own `fee_bps`; only an
upgraded storefront with an upgraded buyer has the change's guarantee across a rate step:

| Storefront | Buyer | Rate unchanged, legacy on | After a step from rate r1 to r2, legacy on | Legacy admission off |
|---|---|---|---|---|
| upgraded | upgraded | quoted | new checkouts quoted at r2; a checkout quoted at r1 approved at r1 until its deadline | quoted |
| upgraded | older | its matching `fee_bps` passes its check; approved quote-less, admitted by legacy as the deal's one approval | refused: the buyer's check refuses a mandate at r2 until its `fee_bps` moves to r2; a checkout quoted at r1 is refused `fee_mismatch` by legacy at r2 | refused `fee_quote_required` |
| older | upgraded | `quote_not_found`; approved quote-less, admitted by legacy | refused `fee_mismatch` until the seller's `fee_bps` moves to r2 | refused `fee_quote_required`; reported as the storefront needing an upgrade |
| older | older | as today | as today: both settings must move to r2 | refused `fee_quote_required` |

The table follows from the released code (`buyer.py`'s check, `agreement.py`'s derivation) and the
provider's stated admission; round 2's lane exercises each cell (D11), and the operator handbook
states its limits (D6). Settled by the owner on design review 05 F2.

The matrix is a quoting provider's, for upgraded roles stating no explicit fee; no row gains an
admitted case (D14). An explicit fee only narrows it:

| Upgraded role's explicit fee | Provider | Outcome |
|---|---|---|
| storefront's equals the applicable rate | quotes | quoted, and settles at it |
| storefront's differs from it | quotes | a first quote refused `payments_fee_override_conflict` |
| storefront's equals an earlier rate, its quote issued before a step | quotes | an identical request recovers that quote, usable until its deadline |
| buyer's differs from the mandate's fee, quoted or quote-less | quotes | the buyer refuses before approving |
| both state one fee, `fee_quotes = false` | issues no quotes | approved quote-less at that fee by the provider's own admission |
| none, `fee_quotes = false` | issues no quotes | no new paid checkout |
| buyer on the default, storefront `false` | issues no quotes | the buyer's quote read gets no exact `quote_not_found`: it approves nothing |
| both `false`, fees differ | issues no quotes | the buyer refuses before approving, after the storefront recorded the acceptance |
| buyer `false` in error, its fee the mandate's | quotes | approved quote-less, only while legacy admission is on and at its current rate |

Before upgrading a buyer, settle every accepted run you mean to pay. A released run not yet
approved is held after the upgrade (D4); its log is kept, and nothing is deleted or started again
for it. To recover, check the run's transaction ID in the payer's account at the service the run
used. An existing transaction is adopted by resuming with the configuration naming that service.
With none there once the approval deadline has passed, nothing can still approve it. Nothing
enforces this step. Settled on design review 72 F1, by the owner, relayed by the coordinator
(workflow log seq 170–171).

Rolling a storefront back restores its pre-upgrade backup and the configuration matching that
release, since release 0.5.0 refuses `fee_override_bps`, `fee_quotes` and the retention settings;
outstanding valid quotes remain at Payments and are honoured until their deadlines.

Before rolling a buyer back, resolve every unconfirmed approval. A released buyer reads none of D4's
records, so never resume with an older buyer a run a newer one wrote: upgrade it again and resume
there, with the settings and original authority compatible with that release. Nothing enforces this.
Settled on design review 60 F9, by the owner, relayed by the coordinator (workflow log seq 163).

## Open Questions

- The provider's route, field, header and refusal names, and the approval recovery semantics. Revisit when Payments publishes its contract, before round 2 is planned in
  detail; a semantic change returns this change to design. `expectedFee`, `fee_override_conflict`,
  the schedule's route and `fees:read` are among these names.
