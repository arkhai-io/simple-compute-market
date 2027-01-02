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
  and `at <= now < expires`, naming the buyer's signing key; an identical request returns the stored
  quote, a payee has one quote for a deal, and a quote reserves nothing (D26, D27);
- the quote is signed with the receipt key under its own protocol tag, so the receipt trust pins
  SCM already configures verify it;
- the payer adopts it by naming it in its approval, under an `Idempotency-Key`, with a statement
  signed by the key the quote names, without which the approval is refused before anything is held
  (D24); a quote-less
  approval is admitted at the current rate only while the provider's legacy admission is on;
- payer and payee read a quote by its terms hash, with an `active` or `expired` status;
- the payee may state the fee it expects in the request. A first issuance at another rate is refused
  `409 fee_override_conflict`, storing nothing, while an exact repeat returns the stored quote
  before any expectation is compared;
- the payee reads the provider's approval-term limit under the permission quote creation uses, and a
  quote for a longer term is refused `422 fee_quote_term_too_long` with the limit;
- an attested acceptance instant the provider's clock has not reached is refused with a typed
  temporary answer, `409 acceptance_not_reached`;
- before a deal exists, an unsigned, revisable fee schedule may be read; a permission-restricted key
  needs `fees:read`;
- an approval the provider could not complete in time is answered with a typed, terminal
  `approval_timeout`, distinct from a pending answer and from a lost one. The provider voids that
  operation, whose key gives the same answer from then on, and may admit the same request under
  another key;
- a payer, payee and deal have at most one approval in effect (D27), and so has a transaction, at one
  ledger reference, however many keys name it. An approval that took effect late is found by the
  payer's transaction read, and another key for it is answered `deal_already_approved`. What a
  voided operation left behind may make the next one time out too;
- the provider admits no approval term (`termSeconds`) above its limit, seven days unless it says
  otherwise.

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
- **A prepared request's transaction is read out of its key.** `PreparedApproval.transaction_id`
  (`client.py`) strips the key's `approve-` prefix, and core's loader refuses a second, different
  recorded request for one negotiation (`core_buyer`'s `deal_helpers.py`). No release carries
  either: marketplace 0.5.0's buyers record no request.
- **Every buyer holds its marketplace signer where it approves**, and refuses an Agreement whose
  `buyer` is another principal, but `PaymentApproval` (`buyer.py`) is handed no signer. A resume
  recovers the signer of the principal its run recorded.
- **A seller delivers on the verified receipt alone.** Payment reconciliation advances a deal whose
  buyer has not committed it, and a receipt carries no buyer signature.
- **An approval term has no upper bound.** `PaymentsOptionParams` (`mandates.py`) defaults it to
  `P7D` and refuses only one that is not positive.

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
  quote or becomes a second charge. Only the provider's own word that the operation is void admits
  one successor to it.
- Both parties retain the signed quote that governed their checkout.
- No approval naming a quote is sent without its buyer's signature, and no unrelated account can
  block a quoted checkout. While the provider's legacy admission is on, a quoted checkout can still
  be approved unsigned, by the quote-less approval of an older buyer or of a buyer wrongly set
  `fee_quotes = false` (D14, the Migration Plan's matrix).
- The once-required `fee_bps` leaves every consumer's configuration through a stated retirement.
- A role may deliberately state its fee: checked against a provider that quotes, and used with an
  independent provider that issues none, whose buyers see it before they approve.
- No payments option is published with an approval term its provider would refuse.

**Non-Goals**

- Payments' own contract, its rate, its legacy admission setting, and activating any rate: each is
  Payments' and its operators' decision.
- Any hosted configuration, production promotion, live rental or credential action.
- Listing price, seller commercial terms, and Stripe processing costs.
- A seller's private view of its fee and proceeds, which no SCM surface presents beyond the payments
  check's advisory schedule (D15).
- Granting `fees:read` to any credential.
- Submitting an approval for a payer that does not send it itself (D25).
- Resuming an interrupted bare-metal approval, which the bare-metal buyer does not do today.

## Decisions

### D1 — The storefront obtains the quote inside acceptance, and refuses a new paid booking without one

The runtime awaits a mechanism preparation step after `_fix_acceptance_time` and before
`build_artifacts`. For `arkhai.payments.v1` the payments stage, in that step:

1. derives the pre-fee terms from the accepted Agreement;
2. creates the quote as the payee, naming the Agreement's buyer key (D26), and the role's explicit
   fee as the expected fee when it states one (D17), repeating the identical request as "The repeat
   is paced and bounded" below gives — an identical request returns the stored quote, so the repeat
   is the same request;
3. derives the mandate with the quote's fee and verifies the quote through D8's one verifier: the
   signature and issuer against the receipt trust pins at its `issuedAt`, its `livemode` against the
   configured mode, its terms hash, its fee as the mandate's, its signed `transaction` as the
   derived mandate's transaction ID, the buyer key it names as the Agreement's (D26), and its
   attested `at`, `termSeconds` and `expires` against its own derivation, the storefront checking
   that it is the terms' payee and, when it states an explicit fee, that the quote's fee equals it
   (D17);
4. records the verified quote (D5), and hands the fully bound quote and mandate to
   `build_artifacts`.

These steps are a quoting provider's; D18 gives the step for a provider configured as issuing none.

The call to Payments runs off the event loop. Without a verified quote nothing is recorded and the
thread stays open, and the refusal says whether trying again can help. The preparation step raises
one mechanism-neutral refusal of the negotiation runtime, carrying a code and whether it is
retryable, and every acceptance route, an administrator's force-accept included, maps it once:

| Cause | Answer | Retry |
|---|---|---|
| Payments unreachable, timing out or losing its answer, a `5xx` (a `503` while it reconciles among them), a `429`, `409 acceptance_not_reached`, or an availability code its contract publishes | `503 payments_fee_quote_unavailable` | yes |
| seller fault: a refused credential, an unauthorized or unknown account, a protocol violation (an empty, malformed, unknown-status or wrong-kind answer, or a quote that does not verify), a missing explicit fee (D18), or any other `4xx`, an uncoded `404` at the quote route included | `409 payments_seller_fault` | no |
| a conflict with the explicit fee (D17) | `409 payments_fee_override_conflict` | no |

A `4xx` nothing above names is terminal: a request the provider refused is refused again. An uncoded
`404` at the quote route is one of them: a storefront cannot tell a rolled-back provider from a wrong
service address, and calling it temporary tells buyers to retry a configuration that may never work.
The log says the quote route was not found. It is never read as the absence of a quote and opens no
other path; D3's and D14's buyer lookup and D20's recovery are as they are. The typed temporary cases
are those the kit's servicing calls already class so (`_transient`, `seller.py`),
`409 acceptance_not_reached` being the one addition.

**The repeat is paced and bounded.** The preparation repeats the identical request, its instant and
expected fee unchanged, only after a lost answer, a `5xx`, a `429` or `409 acceptance_not_reached`.
It pauses between attempts, measures the bound on the monotonic clock, starts no attempt more than
5 seconds after the first failure, and never sends at or after the request's own `expires`. While
the answers stay ones it repeats on, it makes a last identical attempt at the bound: a pause that
would run past the bound is cut to end on it. Without that attempt the difference covered would be
the bound less one pause. A test on a controlled clock proves a difference just under 5 seconds is
admitted. Any other temporary cause is answered at once. The attempt at the bound was settled on
design review 90 F4, by the owner, relayed by the coordinator (workflow log seq 228).

The bound is also the difference between clocks that SCM covers. The provider requires `at <= now`
on its own clock and is asked for no leeway, so the party that depends on the two agreeing waits the
difference out ([`adversarial-design.md`, "Where two clocks must agree, the party that depends on it covers the difference"](../../../docs/guidance/engineering/adversarial-design.md#where-two-clocks-must-agree-the-party-that-depends-on-it-covers-the-difference)):
a storefront less than 5 seconds ahead is admitted on the same instant. It never attests an earlier
one, which would move the deadline both parties derive. When the bound is exhausted on
`acceptance_not_reached`, the storefront answers `503` and logs an error naming the clock
difference. The fixture authority and the lane double refuse a future instant too. The typed refusal
is used only once the published contract is verified to state it; a contract with no distinct code
returns this to design. Settled on design review 80 F1 and with that review's triage. Rejected:
attesting an earlier instant by a margin (shortens the buyer's window or moves a recorded instant);
requiring a tolerance of the provider (leeway at the checker); repeating without a pause (every
attempt arrives before the clock difference has passed); repeating only a lost answer (a brief
provider error reaches the buyer); classing a missing route as temporary.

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
  `transaction` against the buyer's own derivation, the fee as the mandate's, the buyer key it names
  as the Agreement's (D26), and the attested `at`, `termSeconds` and `expires` against the
  Agreement, the buyer checking that it is the terms' payer. The buyer then approves naming the
  quote, with its signed statement (D24).
- **An exact `404 quote_not_found`** means the seller's storefront issued none: an older
  storefront. The buyer approves without a quote, and Payments decides at its own current rate,
  only while Payments' legacy admission admits it; once it refuses `fee_quote_required`, the buyer
  reports that the seller's storefront must upgrade. This is the only quote-less path with a quoting
  provider, and D14 bounds it.
- **An `expired` quote**, or one that is altered or unrelated, is refused locally before any new
  approval (on a resume, only after D4 has established that none was sent); an expired one is
  reported as needing a new checkout, which is a new acceptance and a new quote under Payments'
  current policy, never a renewal. A resume of a recorded approval request is not a new approval
  (D4).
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
The one other key an approval may ever have is its successor's, under D20's conditions alone.
The key alone does not fix the request: the approval's body — the mandate, the quote reference with
the buyer's signed statement (D24) and, by the buyer's `attach_agreement` policy at the time, the
Agreement — is the request the key names. SCM requires the provider to bind the payer, the
transaction id and the quote reference to the key, and re-sends the exact body, so recovery rests on
no provider's view of what else may differ. Nor does the key identify where it was sent: a key is
known only to the Payments service that received it. So before its first send the buyer records the
exact approval request, the body as it will be sent, with the authority it is prepared for — the
configured service origin, service identity and mode — in D5's run-log event; recording it marks
that a send may have happened.

**One prepared request, one sending path.** `kit/arkhai-payments`' client gains two operations.
`prepare(mandate, agreement)` checks the Agreement's hash against the mandate, as approving does
today, signs D24's statement with the buyer's signer when the approval names a quote, and returns an
immutable prepared request: which attempt it is (D20), its mandate's transaction ID, the operation
key, the exact encoded body, and the authority. The transaction ID is the body's mandate's and is
never read out of a key. `send_prepared(prepared)` sends exactly that body under its key, and
refuses before sending when the client's authority is not the prepared request's. `PaymentApproval`
prepares, logs the prepared request, then sends it; a retry and a resume send the recorded prepared
request through `send_prepared`, never rebuilding it. The logged bytes are the sent bytes because
there is no other path that sends an approval.

- **A retry** within the run re-sends that recorded request under the same key.
- **A resume** that finds a recorded request, and no successor to it (D20), re-sends exactly those
  bytes under the same key, whatever the configuration now says of the request and without D3's
  status gate, to the recorded authority only: the provider reconciles it with the original
  operation, as SCM requires of it — its receipt, pending state or terminal outcome, even after the
  quote expired — or, if no send ever reached it, judges it afresh, an expired quote then refused by
  Payments and never renewed. The buyer never answers an uncertain outcome by starting another
  operation.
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
  applicable. For a quoting provider it also makes D21's authenticated limit read, under the same
  credential and needing no `fees:read`, passes that step only on a `200` whose `maxTermSeconds` is
  a positive integer, and names the limit read when it fails; a storefront that cannot read the limit
  publishes no paid option, so a check that passed it would mislead. With `fee_quotes = false` the
  limit read too is not applicable. The lanes and the charts' Helm test stay mandatory, so an upgraded storefront deployed
  before Payments serves quotes fails them. Settled on design review 60 F6, by the owner, relayed by
  the coordinator (workflow log seq 154); rejected: reporting the probe without changing the result
  (a storefront that can take no paid booking would pass its deployment test). The limit read joined
  the check on design review 90 F2, by the owner, relayed by the coordinator (workflow log seq 222).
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
index. Settled on design review 60 F5, by the owner, relayed by the coordinator (workflow log seq
157). One import target ahead of the model generator takes the source as a parameter, checks the
published bytes against a pin file giving a version and digest for the schema and for the vectors,
and only then applies the neutral `$id` and fills the local folder, so that an import is repeatable
and verified where a hand copy is neither; a contract published to a package index is locked from
the index instead. Settled on merge review 109 F1, by the owner. A Python `verify_fee_quote` mirrors
the published verifier — signature and bindings only, no clock — and is tested against the published
vectors. It is the one verifier both parties use (D1, D3): it checks the signature and issuer, the
mode, the terms, the fee, the transaction against the derived mandate, the buyer key against the
Agreement's (D26) and the attested acceptance, and returns a typed, fully bound quote that its
caller acts on, or a stated failure; each caller adds only its own role's account check. Before the
contract is published, round 1's provisional port returns the same typed result. The kit's fixture
authority and the payments-lane double gain quote creation with its expected fee and conflict, the
quote read, the limit read (D21) and keyed quoted approval, which they admit only under a statement
the quote's key signed (D24), refuse an attested instant their clock has not reached, and
`check-generated` and `check-vectors` cover them. Every rate in SCM's public tests, examples,
documents and logs is a generic synthetic rate, unrelated to any deployment's rate or activation
policy.

### D9 — What this change never alters

An accepted deal keeps the fee its stored mandate carries through stops, refunds and disputes
(`require_bound_to`), whatever `fee_override_bps` or `fee_quotes` says since; a stored mandate with
no quote stays valid; an outstanding valid checkout keeps its quote until its original deadline. The
listing price and seller terms, Stripe processing costs and any deployment's rate are untouched.

### D10 — The buyer's explicit approval is unchanged in what it pays

The fee moves only the seller's net, so with a quoting provider the buyer's confirmation shows what
it showed: the agreed terms for VM, the validated mandate, its fee included, for API credits, the
disclosures for bare metal. The approval request carries the quote reference and key (D3, D4).

With a provider that issues no quotes, each buyer also shows the mandate's fee before it approves,
and whether the fee was checked against the buyer's own setting or is the seller's statement alone
(D16). It shows this before its confirmation, or before the first send where it asks for none, and
keeps every confirmation it asks for today.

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
    records the prepared request before its first send (D5). Re-sending the recorded request through
    `send_prepared` on a retry and a resume, and refusing a resume whose configured authority
    differs before any send (D4). This is all wired into the VM, bare-metal and API-credit buyers.
    Today's Payments and the lanes' double ignore the key, so approvals behave as they do now.
    Approving still checks the configured fee. The quote read and D3 wait for round 2.
- **Round 2, four sessions, all held** until Payments' signed contract and vectors, those of the
  approval timeout and its recovery included, are published and reviewed, with an approved public
  provenance and a verified pin (D8). It integrates the published contract and replaces `fee_bps`.
  - *The contract session.* D8's vendoring and regenerated models, D24's statement, signed and
    verified against the published vectors, the buyer key in the request, the quote and the verifier
    (D26), the client's quote creation with
    its expected fee and conflict refusal (D17) and quote read, the verifier tested against the
    published vectors in place of the provisional port, and the kit's fixture authority serving
    quotes.
  - *The switch session.* The three storefronts obtain and record the quote at acceptance (D1, D5)
    and derive the mandate with its fee, naming the buyer's key (D26). The three buyers read, verify
    and adopt it, hand their signer to the approval and sign it (D24), or take the quote-less path
    (D3, D14), with the quote in the run-log event. `fee_override_bps` and `fee_quotes` take effect
    in every storefront and buyer, with the conflict refusal, the buyer's own comparison and the
    path without quotes, its fee shown to the buyer (D10, D12, D13, D16–D18). A prepared request
    states its attempt, and the one successor is recorded, sent and recovered (D20). Publication
    holds approval terms to the provider's limit (D21). `fee_bps` is ignored and reported, its
    readiness blocker narrows to D18's case, and it leaves the examples, charts and e2e settings.
    `check payments` reports whether Payments answers the quote read and the advisory schedule
    (D15). The operator handbook's one checklist is written at closeout (D23).
  - *The lanes session.* The payments-lane double serves quote creation, the quote read and keyed
    quoted approval (D8). The lanes cover a step between two synthetic rates with an earlier quote
    just before and at its deadline, recovery from a lost response before and after the deadline, an
    altered, unrelated and expired quote, and the Migration Plan's matrix: each admitted combination
    with exactly one approval, and each refused one with its stated refusal. They also cover an
    explicit fee matching and then conflicting across a rate step, an earlier quote recovered after
    the step by an identical request, and a provider without quotes, its buyer stating the fee and
    stating none. The double answers a programmed `approval_timeout`, so the lanes also show the
    successor approved once, an approval that took effect late adopted with no successor sent, a
    second timeout ending with no third key, and no successor after a lost, pending, conflicting or
    expired answer (D20). They show a quoted approval refused with no statement, an altered one or
    another key's, holding nothing, a quote naming another key refused by both parties, and an
    unrelated account's quote and approval under the same deal leaving the real checkout payable
    (D24, D26, D27).
  - *The paired-evidence session.* It writes the paired scenario beside its lane twin, and records
    the observations of its run against both real services in test mode (D22). Round 2 is not
    complete, and closeout does not start, until each required observation is made.

Round 1's interim behaviour, the configured fee, never lands: the change merges whole, after round
2. So no released storefront or buyer has both the seam and a local rate, and the owner's rule that
no consumer falls back to a configured rate holds for everything released.

Design review 80 and its triage land in round 2: D1's classes and paced repeat rework section 3's
preparation and change what sections 9 and 15 plan for a missing quote route, and D21 adds the limit
read and a mechanism-neutral option refusal in `kit/settlement-runtime` and the API-credit
storefront's publication.

Design review 90 and its triage land in round 2 as well: D1's last attempt at the bound joins
section 3's rework; D21's unknown classification and its report join the option refusal and the
three storefronts' publication, with the `storefront-publication` scenarios; D6's limit read joins
the payments check, its command tests and the payments-lane double's limit route, which each lane's
check needs before its first scenario.

D24 to D27 land in round 2, in the same four sessions. They rework section 3's preparation, which
gains the buyer's key; section 5's prepared request, whose body gains the statement and whose
preparation gains a signer; and section 7's three buyers, which hand theirs over. Each session's work
stays held behind the published contract, which must carry them (D8).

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
(breaks the hold on work after round 1, and changes the same acceptance code twice). Design review
60's decisions land in round 2: the resume's transaction read and the authority record (D4) rework
section 7's resume, the refusal classes (D1) rework section 3's preparation, and the runtime
refusal, the quote-read probe and their tests join the switch and lanes sessions, with a lost
response against a provider without quotes. The later revision of 22 December (workflow log seq 181
and 182) lands in round 2 as well: D20 reworks section 5's prepared request, section 6's loader and
section 7's resume, whose sections stay as built. Replanning also takes in two omissions of the plan
it amends. A setting added to `ArkhaiPaymentsConfig` regenerates the storefront charts' values
schemas and bumps their charts. And the buyers' new cases belong in the two suites that run a
buyer's command, each storefront's `test_payment_approval_recovery.py`, not in those section 7's
plan first named. No step of either round activates a rate or promotes anything to production.
Notice to sellers and the activation of a rate are gates of their own, outside this change, and
meeting this change's gates opens neither. Decided by the owner, relayed by the coordinator, as
D3–D10 were.

### D12 — A new setting states an explicit fee, and a leftover `fee_bps` never does

SCM resolves a term a lower party may suggest through one precedence: the storefront's override, the
hint, then the storefront's configured default (`storefront-publication`, "Domain-owned publication
and hold hints"). The fee follows it with its last tier deliberately absent: a role's explicit fee,
then the provider's fee, then nothing. The explicit fee is `[Settlement.arkhai_payments]
fee_override_bps`, an optional integer from 0 to 10000, unset by default and unset in every Arkhai
configuration.

The precedence orders what is stated, and the explicit fee has two effects, never a replacement of a
quoting provider's fee: with a provider that quotes it is the expected fee, and a new booking whose
quote differs is refused (D17), with no force and no fallback; with `fee_quotes = false` a
storefront's is the fee (D18), and a buyer's is the fee it requires (D16). A quote already issued
and accepted keeps its fee. Worded on design review 60 F8, by the owner, relayed by the coordinator
(workflow log seq 160); rejected: renaming the key.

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

A storefront's two settings give (a buyer's are D16's):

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

Nothing here widens it. Its approval names no quote and carries no signed statement: the payer's
credential authorizes it, and this exception to D24 ends with the provider's legacy admission. An
upgraded storefront whose provider quotes never accepts without a quote.
A buyer stating an explicit fee compares it with the mandate's on this path too, before approving
(D16).

A checkout an upgraded storefront quoted can also be approved quote-less, so unsigned, while legacy
admission is on: by an older buyer, which knows no quote, where its storefront upgraded first; and by a
buyer set `fee_quotes = false` in error against a quoting service, which reads none. The first is
the legacy matrix. The second is a risk of the migration interval that a misconfiguration opens,
never a supported or recommended way to pay. An upgraded buyer set correctly never turns a quoted
checkout into a quote-less approval. Settled on design review 102 F1, under the owner's standing
rule for routine reviewer recommendations, relayed by the coordinator (workflow log seq 257), which
the coordinator applied (seq 258). Rejected: requiring the provider to refuse a quote-less approval
of a deal that has a quote (refuses every older buyer at an upgraded storefront, against the
matrix).

A provider asserted to issue no quotes is D18's path, not this one.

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

The buyer's section has the same two settings, `fee_override_bps` optional in both modes. With a
quoting provider the verified quote decides (D3); a buyer stating an explicit fee also requires the
mandate's fee to equal it, and refuses before approving when it does not. A resume of a recorded
approval request compares nothing (D4).

With `fee_quotes = false` the seller still states the fee, in the mandate it returns:

| Buyer's `fee_override_bps` | What the buyer does before approving |
|---|---|
| stated | derives the mandate at its own fee and refuses one that differs, naming its setting |
| unset | derives the mandate at the fee the seller's carries, refuses one that differs in anything else or whose fee is not an integer from 0 to 10000, and shows that fee (D10) |

Either way the provider must admit the approval, and its refusal ends it. Accepting the seller's
statement is safe for the buyer: the fee comes out of the seller's gross, so a false one costs only
the seller ([`adversarial-design.md`, "A claim is admitted on the first footing that applies"](../../../docs/guidance/engineering/adversarial-design.md#a-claim-is-admitted-on-the-first-footing-that-applies)).
A buyer that wants the exact check states the fee it agreed with its seller, and follows that
seller's changes itself.

No role infers the mode. A buyer on the default never takes this path, whatever a quoting provider
answers, and no Arkhai role is configured `fee_quotes = false`; a buyer set so against a quoting
provider is an operator's misconfiguration, held only by the provider's admission. To recover, a
buyer states its seller's mode, and the seller's fee or none, and starts a new checkout, while a run
already holding an approval is resumed (D4). First settled on design review 60 F4, by the owner,
relayed by the coordinator (workflow log seq 151). Revised by the owner, relayed by the coordinator
(workflow log seq 181 and 182): the buyer's fee was required, and is optional. Rejected: requiring
it (each buyer of such a seller must learn a value that changes nothing it pays, and breaks when the
seller changes it); a fee ceiling the buyer states (replaces the exact check).

It follows from the owner's direction that the buyer checks the Agreement independently; confirmed
by the owner, relayed by the coordinator (workflow log seq 128 and 129). With a quoting provider the
seller's statement of the fee is never enough: the buyer reads the signed quote.

### D17 — A conflicting explicit fee refuses the booking, and the expectation is never dropped

With a quoting provider, a storefront stating an explicit fee names it in its quote request as the
expected fee; one stating none omits it (names provisional):

```http
POST /fee-quotes
{ "terms": { … }, "acceptance": { "at": …, "termSeconds": … }, "expectedFee": { "bps": 200 } }

409 { "error": "fee_override_conflict", "applicable": { "bps": 300, "policy": 4 } }
```

- **The conflict** refuses the acceptance `payments_fee_override_conflict`, in all three
  storefronts, answered `409` (D1). Nothing is recorded and the thread stays open. It is not a
  retryable refusal: only the seller's configuration or the provider's rate resolves it. The
  seller's log and stage events name both rates; the refusal the buyer reads names none.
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

The buyer reads no quote, and checks and shows the fee as D16 and D10 say. Its pre-approval event
records that its provider is configured as issuing none, the mandate's fee, and whether the buyer's
own setting or the seller's statement supplied it, beside the prepared request (D4). A resume
re-sends that request to its recorded authority under the same key, whatever the configuration then
says. It recovers the original operation because a compatible provider answers a repeat from it
(D13); the lanes prove a lost response with no second charge.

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

### D20 — One successor key, only on the provider's terminal approval timeout

D4's one key serves every outcome but one. When the provider itself says the operation timed out and
is void, re-sending its key can only repeat that answer, and a buyer with a live quote could not
pay. So a run may prepare one successor to its original request, when all of these hold:

1. The answer is the contract's exact `approval_timeout`, given to the recorded original request by
   the recorded authority, over the client's verified connection and the payer's credential. Where
   the published contract signs the answer or names the transaction in it, that is verified too. A
   gateway's timeout, an untyped `5xx` or body, and a lost answer are none of these.
2. The payer's transaction read at that authority then answers a definite not-found.
3. The configured service is still the recorded one: the same origin and mode, and the recorded
   issuer still among the configured receipt identities, a retiring one included (D4).
4. The mandate's deadline has not passed.
5. The run has recorded no successor.

| Answer to an approval | What the buyer does |
|---|---|
| lost, an untyped `5xx`, or unreadable | unknown: the same request under the same key (D4) |
| pending | waits, under the same key |
| `approval_timeout` | reads the transaction: adopts one that verifies exactly (D4); on a definite not-found, prepares the successor if the five conditions hold; on anything else, holds |
| `deal_already_approved` | an approval took effect: reads the transaction, adopts one that verifies exactly, and otherwise holds |
| a reused key, an expired mandate or quote, a fee refusal, insufficient funds, or any other `4xx` | reports it by its type; no successor |

**The successor is the same request.** Its body is the original's bytes, so the mandate, quote,
signed statement, parties and transaction are the same, and so are its authority, mode and issuer.
Only the key differs: `approve-successor-<transaction_id>`, derived like the original's, so a crash
or a second resume names the same successor and never a third key. The buyer confirmed exactly this
request, so it is asked nothing more. SCM computes no ledger reference: it requires the provider to
hold both keys to one transaction with at most one approval in effect, which is what makes a
successor safe when the first approval succeeds late.

**The two are told apart by what is recorded, never by their keys.** Each prepared request states
its attempt and its transaction ID. Reading one back checks both, and the key, against its body's
mandate. The original's record is never rewritten. The successor is recorded before its first send,
in an event of its own:

```json
{"event": "settlement_request_prepared", "negotiation_id": "neg-1",
 "settlement_request": {"attempt": "original", "transaction_id": "9f2c…41",
   "operation_key": "approve-9f2c…41", "body": "{…}", "authority": {"origin": "https://payments.example", …}}}
{"event": "settlement_request_successor_prepared", "negotiation_id": "neg-1",
 "reason": "approval_timeout",
 "settlement_request": {"attempt": "successor", "transaction_id": "9f2c…41",
   "operation_key": "approve-successor-9f2c…41", "body": "{…}", "authority": {"origin": "https://payments.example", …}}}
```

Core reads both back without interpreting either. A successor with no original before it, two that
differ, and a malformed one are each a fault of the run's records, which sends nothing (D4). The kit
holds the successor's body and authority to the original's. No release wrote the earlier record,
which stated no attempt, so none is read.

**Recovery.** A crash after the timeout and before the successor is recorded leaves the original,
whose re-send is answered the same. A resume that finds a successor reads the transaction first and
adopts one that verifies exactly. Only on a definite not-found does it re-send the successor's
recorded bytes under the successor's key; on anything else it holds. It never re-sends the void
original.

**It ends there.** A successor answered `approval_timeout` is read once more for an approval that
took effect late, and the run is then held: both operations are void, no third key exists, and the
report names the run, its transaction ID and its approval deadline, as D4's hold does. A later
resume repeats the read and the successor's own request, never another key.

It applies to every approval, quoted or not, at either kind of provider, and in all three buyers;
bare metal, which resumes no approval (D4), uses it only within its one purchase command.

Decided by the owner, relayed by the coordinator (workflow log seq 181 and 182), revising D4's rule
that no second key ever exists. Rejected: no successor (a void operation leaves a live quote
unpayable); a successor after any failure or elapsed wait (an unknown outcome may be a charge); a
numbered series of keys (a provider that keeps timing out is retried without end); telling the two
apart by the key's text (a name, not a record, would decide recovery).

### D21 — Publication holds a payments option's approval term to the provider's limit

A provider refuses to quote or admit an approval term above its limit, so an option stating a longer
one advertises a checkout that always fails. The provider owns the limit, so a storefront asks a
provider that can answer and takes the operator's statement for one that cannot.

- **A quoting provider** (`fee_quotes = true`). For new paid publication the storefront reads
  `GET /fee-quote-limits`, authenticated as the payee under the permission quote creation uses, never
  `fees:read`. Only a `200` whose `maxTermSeconds` is a positive integer is a limit (name and form
  provisional). The storefront keeps no copy in configuration, and no setting applies.
- **A provider without quotes** (`fee_quotes = false`). `[Settlement.arkhai_payments]
  approval_validity_max_seconds`, a positive integer, 604800 (seven days) by default, states the
  limit, and publication makes no new call. A quoting role stating the key starts, warns and reports
  it ignored.

```toml
[Settlement.arkhai_payments]          # an independent provider that issues no quotes
fee_quotes = false
approval_validity_max_seconds = 604800
```

- **Where.** The publication step obtains the limit and passes it to the payments kit, which checks it
  as it builds an option, once and recurring alike; readiness stays pure and contacts no service. An
  option that cannot be published raises one mechanism-neutral option refusal, carrying its reason
  code and whether the mechanism is ruled out (`approval_term_exceeds_provider_limit`) or unknown
  (`approval_term_limit_unavailable`), which the shared step (`ClausePublication`, its once and
  recurring paths) and the API-credit storefront's composition each catch: that option alone is
  refused and reported, and every other option still publishes.
- **A limit that cannot be had** — unreachable, refused, a missing route, malformed or
  unverifiable — leaves the payments mechanism *unknown* to that publication, as an unreachable
  dependency does, and `storefront-publication`'s rules for an unknown mechanism apply. No option of
  that provider is derived, and:

  | Case | Outcome |
  |---|---|
  | open VM or bare-metal listing with nothing else to publish | held on its last-published terms |
  | new VM or bare-metal candidate with nothing else to publish | no listing until a read succeeds |
  | VM or bare-metal listing with another mechanism's option | published with the other options; the payments option returns on the first cycle that reads the limit |
  | API-credit seed | waits, whatever other mechanisms it uses |
  | API-credit create with nothing else to publish | `503` naming payments, retryable |
  | API-credit create with another mechanism's option | created without the payments option, which that listing's options then stay without |

  A failed read is never read as a configuration failure, so it closes no listing. A limit that was
  read and refuses a term is one: that option is ruled out by configuration, and a listing left with
  nothing closes, as for any configuration blocker. The storefront keeps no earlier limit or option.

  A permanent failure, such as a refused credential or a missing route, does not clear itself, and it
  holds a payments-only listing open while acceptance refuses its bookings. So each failed read is
  reported to the operator: the publication report and the storefront's log name the mechanism, the
  reason code `approval_term_limit_unavailable` and which kind of failure it was, with no
  credential, and `check-payments` fails on it (D6). Settled on design review 90 F1, by the owner,
  relayed by the coordinator (workflow log seq 219). Rejected: holding the whole listing on any
  failed read (the other mechanisms' prices and terms stop refreshing during a payments outage);
  republishing a remembered payments option (new stored state, and an option the storefront could not
  rebuild).
- **What it measures.** The approval term alone, `window` or `approval_window`: how long after
  acceptance the buyer may approve. It never reads or bounds a rental's duration, a rate part's
  maximum term, a delivery deadline or a dispute window. A term equal to the limit is published, and
  no term is ever lowered to fit.
- **What it leaves alone.** Accepted deals, recovery, running negotiations, other mechanisms and
  contact-only listings. An open VM or bare-metal listing follows its next publication cycle. An
  API-credit listing keeps the options it was created with, and the provider refuses the quote (D1).

The read only avoids a refusal; the provider's answer at quote time decides, `422
fee_quote_term_too_long` being a seller fault like any other `4xx` (D1). The shared refusal is settled
on design review 80 F2, and where the limit comes from with that review's triage, revising an earlier
configured limit for every provider. Rejected: a configured copy for a quoting provider (it goes
stale, advertising unquotable options or withholding usable ones); reading it for a provider without
quotes (it has no such route); lowering the term to the limit (changes terms the seller stated);
reading it inside readiness; checking only at acceptance.

### D22 — The change is accepted on a paired run of both services in test mode

Lane evidence proves SCM against its own double. One scenario also runs an SCM stack against the real
payments service: both isolated from every other deployment, the service in test mode, and no live
funds. It is added to every check the change already owes, and replaces none.

- **Its form.** A live verification scenario
  ([`system-tests.md`, "Locally verifiable and external-topology scenarios"](../../../docs/guidance/engineering/system-tests.md#locally-verifiable-and-external-topology-scenarios)),
  `e2e_vm_live_fee_quote`, extending the VM lane's quote scenario and sharing its assertion. It is
  in no lane and needs no private access here: a deployment prepares the topology, runs it, keeps
  the raw evidence and records a sanitized summary under `docs/attachments/`.
- **The scheduled change.** The run's settings name the instant, and the topology schedules the
  provider's rate change, between two synthetic rates, at it. The option's approval term reaches
  past it, so the scenario waits only for an instant its own data fixes.
- **What must be made.** One: a checkout quoted before the change and held across it is approved
  after it at the quoted fee, with one approval in effect. Two: the same request re-sent under its
  key returns that approval. Three: a new checkout on the same storefront, configuration and listing
  is quoted at the new rate. Four: every signed quote, receipt and snapshot verifies, `livemode`
  false, against the contract pin the change vendored. Five: before the first checkout's valid
  approval, approvals naming its quote with no statement, with an altered signature and with another
  key's are each refused and leave the payer no transaction, and the valid approval then succeeds.
  The scenario builds those three requests itself, since SCM's client sends none of them, and sends
  them only to the topology's own test-mode service from its own test accounts. The fifth
  observation shares its assertion with the lane twin. It verifies the refusal the fixture authority
  and the lane double stand in for
  ([`testing.md`, "A dependency's documented guarantee is cited; a double of it is verified live"](../../../docs/guidance/engineering/testing.md#a-dependencys-documented-guarantee-is-cited-a-double-of-it-is-verified-live)).
  Settled on design review 102 F2, under the owner's standing rule for routine reviewer
  recommendations, relayed by the coordinator (workflow log seq 261), which the coordinator applied
  (seq 262); rejected: relying on the provider's own tests and vectors (nothing of SCM's would show
  the deployed service enforces the rule).
- **Exact evidence.** For each checkout the assertion compares the fee of the quote, the mandate,
  the receipt and the snapshot, the terms hash, the transaction ID, the attested instants and the
  deadline, exactly. The summary names the SCM revision, the contract pin and each observation as
  made, failed or unproven, and no host, account or private build. The provider keeps its own record
  of both services' artifact digests, and confirms from its ledger one approval per deal, the
  identical retry and the scheduled boundary.
- **What it gates.** Three acceptances, each needing every observation: the change's closeout,
  integrated acceptance in a development environment, and the first release that carries fee quotes.
  Each is made on the builds that acceptance is of, with their exact contract version; where the
  revision or the pin differs from the one observed, the run is repeated. A failed or unproven
  observation holds the gate; a rerun, not an explanation, clears it. No run here waits on the
  provider's own closeout, so neither side's closeout depends on the other's. It opens neither the
  seller-notice gate nor a rate's activation, and performs no release or deployment.

This sets no condition on any later release or contract change. The two gates that outlive the change
are written into the release handbook at closeout, as a table of outstanding acceptance gates: one
row for integrated development acceptance and one for the first release with fee quotes, each naming
the observations it needs. A row is removed only once its gate is met on the builds and contract pin
it accepts, the sanitized evidence being kept; the handbook's prose states no one-time condition. So
whoever prepares a release sees what is still owed. Settled on design review 90 F3, by the owner,
relayed by the coordinator (workflow log seq 225). Rejected: rows in the change index (it tracks
gaps no change owns, and a release is not prepared from it); a standing sentence in the handbook
(dated once met); leaving the gates unrecorded. The successor (D20) is proven by the published vectors and the
lanes: a real service times out an approval only by chance, so the paired run claims nothing of it.

Rejected: lane evidence alone (a double proves only that the client agrees with the double); a run
against production (live funds); a pipeline job (it would need private images or credentials in
public CI); a standing condition on every later release.

### D23 — Sellers and buyers upgrade from one checklist of observable outcomes

The operator handbook's "Upgrading a deployment" holds one checklist for sellers and buyers. Each step
is a named outcome someone can observe, with the exact local commands that reach it and its reversal,
and a seller using an independent provider is told what differs. It states the order among SCM's own
steps, and what it needs of the payments provider as a condition that can be observed. It states no
provider step and no cross-service order: those are the provider's release checklist's, which can
refer to SCM's outcomes by name, and SCM's documents cite nothing private. Approval, seller notice,
rate activation and release stay gates of their own, and no step opens one. The seller and buyer
quickstarts link it. The handbook states no rate and announces none.

Settled with design review 80's triage. Rejected: the whole cross-service order here (written
twice, the two drift); commands alone (a seller or buyer cannot tell what order to work in, and one
using an independent provider has no other checklist); a list per role.

### D24 — A quoted approval carries the buyer's own signature

A deal is not bound until the buyer has signed for it. The buyer signs with the marketplace key its
Agreement already names, so nobody enrols, logs in again or holds another key, and the payer sends
the signature inside the approval it authenticates as today (names provisional):

```json
{ "mandate": { … }, "quote": "c41e…07",
  "authorization": {
    "statement": { "issuer": { "scheme": "ed25519", "identifier": "<the payments service>" },
                   "livemode": false, "transaction": "9f2c…41", "quote": "c41e…07",
                   "submitter": "<the paying account>",
                   "signer": { "scheme": "ed25519", "identifier": "<the buyer>" } },
    "proof": { "scheme": "ed25519", "value": "…" } } }
```

| Bound | By |
|---|---|
| amount, asset, both accounts, fee, deal, deadline | `transaction`, the mandate's hash |
| the seller's offer, and the key it names (D26) | `quote` |
| which service, test or live | `issuer`, `livemode` |
| who may send it | `submitter` (D25) |

**How it is made.** `kit/arkhai-payments` builds and signs the statement when it prepares a new
quoted approval, through the signer its caller hands it, framed by the identity kit under a protocol
tag of its own, as receipts and quotes are. So it verifies as nothing else, and no marketplace
message verifies as it. HTTP Message Signatures do not fit: the statement is kept, and may be read
or sent apart from the request that first carried it. Both schemes a marketplace principal may have,
Ed25519 and EIP-191, sign it. The buyer signs only after D3's checks and any confirmation. A signer
that is not the Agreement's `buyer`, or not the key the quote names, prepares, records and sends
nothing.

**What it proves.** That this key agreed to these exact terms, and nothing else
([`adversarial-design.md`, "A signed record is its signer's claim"](../../../docs/guidance/engineering/adversarial-design.md#a-signed-record-is-its-signers-claim)).
The payer's credential authorizes the debit. The service requires both, and refuses a missing or
invalid signature or another key before it holds anything. The signature is no defence against a
stolen payments credential, whose thief could accept an Agreement of its own. Nor does it show more
than the key's custody does: for a buyer whose key the account service holds, as it does until
buyers hold their own
([`ARCHITECTURE.md`, "Terms"](../../../docs/development/ARCHITECTURE.md#terms)), that service can
sign too, so the signature shows consent only as far as the account service is trusted.

**Recovery.** The signature is part of D4's recorded body, so a retry, a resume and D20's successor
send it unchanged and need no signer. The statement leaves the operation key out, since the successor
has another. The provider must accept a statement naming its retiring identity for as long as SCM may
still send one (D4).

**Never a downgrade.** An approval naming a quote is never sent unsigned, and a quote the buyer
cannot sign for never becomes a quote-less approval. An approval naming none carries no statement:
D14's legacy path, a temporary exception that ends with the provider's legacy admission, and D18's
provider without quotes, whose contract has nowhere to carry one.

The literal signature was decided by the owner, relayed by the coordinator (workflow log seq 240),
and so was keeping automated buyers on their existing credentials (seq 244). Their form was settled
under the owner's standing rule for technical recommendations, relayed by the coordinator (seq 248),
which the coordinator applied to it (seq 249). Rejected: the payer's credential alone (the buyer
signs nothing); an account certificate binding the key to the account (a separate login, and none
exists for an EIP-191 key); a signature before acceptance (the seller fixes the instant and may
change the price, so the buyer would sign terms it has not seen); requiring it of quote-less
approvals now (refuses every released buyer, against the Migration Plan's matrix).

### D25 — SCM's payer always submits its own approval

The statement names one submitter. The VM, bare-metal and API-credit buyers each hold the payer's
credential when they approve, so each names the paying account and sends the approval itself.

The owner also approved that a seller or an authorized service may submit the buyer's signed
authorization. SCM requires of the provider that this be possible only where the payer, under its own
credential, has first authorized that one exact payment for that one named submitter; that it ends at
the mandate's deadline and can be cancelled before it is used; and that it gives no standing
authority. Passing a signed statement on is never permission to debit. No SCM party needs that route
today, so SCM builds no caller of it; the statement would need no new form for one.

Submission by another was decided by the owner, relayed by the coordinator (workflow log seq 240);
the rest was settled under the owner's standing rule for technical recommendations, relayed by the
coordinator (seq 248), which the coordinator applied to it (seq 249). Rejected: a caller of that
route in this change (no party needs it); a statement naming no submitter (whoever holds it could
try to use it); a standing permission for a key (new spending authority).

### D26 — The seller names the buyer's key in the quote request

The payments service reads no Agreement, so it cannot tell whether a signer is the Agreement's buyer.
The seller can: it holds the Agreement. Its quote request names the Agreement's `buyer` principal,
and the signed quote repeats it (names provisional):

```http
POST /fee-quotes
{ "terms": { … }, "acceptance": { … }, "buyer": { "scheme": "ed25519", "identifier": "…" } }
```

D8's one verifier checks the quote's key against the Agreement's `buyer` for the storefront and the
buyer alike. The key stays outside the terms hash, so D2's lookup is unchanged. A quote that names no
key, or another, does not verify: the storefront answers it as a seller fault (D1), and the buyer
approves nothing (D3). The service admits an approval of that quote only when that key signed it.

A seller naming a wrong key or payer stops only its own sale, whose buyer needs a new checkout. The
service learns the buyer's public key at acceptance, before the buyer pays and even if it never does,
and may relate it to the paying account across deals. It learns nothing else of the Agreement, which
is attached only under the existing policies.

Decided under the owner's standing rule for technical recommendations, relayed by the coordinator
(workflow log seq 248), which the coordinator applied to it (seq 249). Rejected: leaving the key
unchecked (any key the payer presents would do); giving the service the Agreement (discloses the
whole deal); having the seller check the signature before delivery (the receipt carries none, and
the money is already held).

### D27 — What SCM requires of the provider's one approval per deal

- **A quote reserves nothing.** It holds no money, and no other party's approval or quote is refused
  because of it.
- **One quote for each payee and deal.** An identical request returns it; other terms, payer or key
  under that payee and deal are refused.
- **One approval for each payer, payee and deal**, whatever keys, submitters or routes name it,
  quoted or not. An Agreement names one paying account and one payee account, and the deal is the
  hash of the whole Agreement, so each accepted Agreement is paid at most once.
- **Another account's use of the same deal changes nothing for them.** Counted by the deal alone, any
  two accounts could close a deal they are no part of, even with valid signatures.

The service relies on the seller's quote and the buyer's signature agreeing, since it cannot read the
Agreement. During legacy admission an unrelated account may still pay the same seller, unsigned,
under the same deal. That is no payment of this Agreement: both SCM parties read the exact
transaction ID, which hashes the payer, and check the receipt's accounts.

Decided under the owner's standing rule for technical recommendations, relayed by the coordinator
(workflow log seq 248), which the coordinator applied to it (seq 249). It narrows no obligation
already accepted. Rejected: counting by the deal alone (above).

## Principles

Stated by the owner; candidates for `docs/development/ARCHITECTURE.md` at promotion:

- The service fee is the settlement provider's decision. A role's explicit fee is a deliberate
  statement, checked against a provider that quotes, and never a fallback.
- When a fee cannot be quoted, only new paid bookings pause; accepted and outstanding obligations
  and contact-only listings continue.
- Every consumer of a quoted checkout uses the same verified quote.

The design's own, following from D14 and D24 to D27, and a candidate for the same document:

- An approval naming a quote binds its deal only with that buyer's signature; a quote-less approval,
  admitted only by the provider's legacy admission or by a provider without quotes, rests on the
  payer's credential alone. A quote binds nobody, and no unrelated party can stop another's deal.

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
- A buyer of a provider without quotes must state the seller's mode, learned outside SCM, and has no
  payments check to tell it. One that states no fee sees the seller's, and nothing but the
  provider's admission checks it (D16).
- A provider that times out both of a run's approvals leaves it held, though its quote may still be
  live (D20). The buyer then pays only through a new checkout it chooses itself.
- D20 rests on the provider keeping at most one approval in effect for a transaction across both
  keys. If the published contract does not promise it, this design returns to design.
- For a provider without quotes `approval_validity_max_seconds` is an operator's copy of its limit.
  Set above it, an over-long option is published and its acceptances are refused; set below it, a
  usable option is withheld (D21).
- New paid publication with a quoting provider depends on its limit read, so an outage there
  publishes no payments option: a payments-only listing is held, and a listing with another
  mechanism drops the payments option until a read succeeds (D21).
- A permanently failing limit read leaves a payments-only listing open whose bookings are refused,
  until the seller corrects it; the publication report and the payments check name it (D21).
- A storefront more than 5 seconds ahead of the provider takes no new paid booking until its clock is
  corrected, and its log says why (D1).
- A provider rolled back to no quote route makes new paid bookings fail as seller faults rather than
  as temporary (D1).
- Closeout, development acceptance and the first release with quotes wait on a prepared topology of
  both services (D22), which this repository cannot supply.
- A released run records no authority, so its resume holds unless a verified transaction is found,
  and one that never sent cannot be paid through the upgraded buyer. Settling before the upgrade
  avoids it, and nothing enforces that (D4).
- Rolling a buyer back loses D4's protection for a run the newer buyer wrote; only an instruction
  guards it, and nothing enforces it (Migration Plan).
- A buyer that loses its marketplace key between acceptance and approval cannot pay that checkout
  (D24).
- D24 to D27 rest on the provider refusing an unsigned or wrongly signed quoted approval, keeping one
  quote for each payee and deal and one approval for each payer, payee and deal, and accepting an
  identical repeat. A published contract without one of these returns this design to design.
- SCM cannot check a provider's compatibility; `fee_quotes = false` asserts it (D13).
- `fee_quotes = false` set in error against a quoting service bypasses the quote, and with it the
  buyer's signature, while that service's legacy admission is on, at that service's current rate
  only (D13, D14).
- While legacy admission is on, an older buyer's approval of a quoted checkout carries no signature,
  so the payer's credential alone approves it (D14).
- `kit/arkhai-payments` and the lock files are also touched by open pull request #387; the
  version bump and lock are coordinated with it before implementation edits them.

## Migration Plan

The operator handbook's one checklist is drawn from this plan's SCM steps (D23).

**Gates.** Each is its own approval, and meeting one opens no other:

| Gate | What must be true | What it holds |
|---|---|---|
| Contract | the provider's signed contract and vectors are published and reviewed, with an approved public provenance and a verified pin (D8) | every task of round 2 |
| Paired evidence | every observation D22 requires is made, on the builds and contract pin being accepted | closeout, integrated development acceptance, and the first release with fee quotes |
| Seller notice | sellers have been told, by whoever owns that notice | outside this change |
| Rate activation | the provider's operators approve a new rate | outside this change |

**Versions.** Storefronts and buyers move to one marketplace release that carries this change, each
with the packages and the configuration of that release. It needs a payments service serving the
contract revision it vendors.

**Outcomes, in SCM's order.**

1. Buyers' accepted runs are settled: each run a buyer means to pay, before that buyer upgrades
   (below).
2. The storefront is ready to upgrade: its database is backed up, the migration previewed with
   `--check`, and its configuration prepared. `fee_bps` is removed, or is ignored and reported. A
   seller using a provider without quotes states `fee_quotes = false`, `fee_override_bps`, and
   `approval_validity_max_seconds` where its limit is not seven days, and shortens any longer
   approval term (D21).
3. The storefront is upgraded and its payments check passes: the migration adds D5's table, and
   `check-payments` shows that a quoting provider serves the quote read and the limit read (D6), before it takes
   bookings.
4. Buyers are upgraded. A buyer of a provider without quotes states `fee_quotes = false`, and the
   seller's fee only if it wants the exact check (D16). Buyers and storefronts may upgrade in either
   order while the rate is unchanged; across a rate step older ones behave as the matrix below.
5. The `fee_bps` compatibility path retires at its release, by the later unit of work that retires
   its release-handbook row, after which a profile stating it is refused naming its removal.

Once the payments service requires quotes, new paid bookings pause at storefronts not yet upgraded,
and older buyers' approvals are refused.

**Reversal.** A step is undone by its own row, the last taken first:

| Undoing | What to do |
|---|---|
| a buyer's upgrade | resolve every unconfirmed approval first, a successor's included (below), then install the earlier buyer |
| a storefront's upgrade | restore the backup and the configuration matching that release: release 0.5.0 refuses `fee_override_bps`, `fee_quotes`, `approval_validity_max_seconds` and the retention settings |

While a payments service serves no quote route, new paid bookings at upgraded storefronts are refused
as seller faults until it does (D1); accepted deals continue.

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
| both `false`, the buyer stating the seller's fee | issues no quotes | approved quote-less at that fee by the provider's own admission |
| both `false`, the buyer stating none | issues no quotes | the buyer shows the seller's fee, then approves quote-less at it by the provider's own admission |
| none, `fee_quotes = false` | issues no quotes | no new paid checkout |
| buyer on the default, storefront `false` | issues no quotes | the buyer's quote read gets no exact `quote_not_found`: it approves nothing |
| both `false`, the buyer stating another fee | issues no quotes | the buyer refuses before approving, after the storefront recorded the acceptance |
| buyer `false` in error, stating the mandate's fee or none | quotes | approved quote-less, only while legacy admission is on and at its current rate |

Before upgrading a buyer, settle every accepted run you mean to pay. A released run not yet
approved is held after the upgrade (D4); its log is kept, and nothing is deleted or started again
for it. To recover, check the run's transaction ID in the payer's account at the service the run
used. An existing transaction is adopted by resuming with the configuration naming that service.
With none there once the approval deadline has passed, nothing can still approve it. Nothing
enforces this step. Settled on design review 72 F1, by the owner, relayed by the coordinator
(workflow log seq 170–171).

After a storefront is rolled back, outstanding valid quotes remain at Payments and are honoured
until their deadlines.

Before rolling a buyer back, resolve every unconfirmed approval. A released buyer reads none of D4's
records, so never resume with an older buyer a run a newer one wrote: upgrade it again and resume
there, with the settings and original authority compatible with that release. Nothing enforces this.
Settled on design review 60 F9, by the owner, relayed by the coordinator (workflow log seq 163).

## Open Questions

- The provider's route, field, header and refusal names, `acceptance_not_reached`, the limit route and
  `fee_quote_term_too_long` among them, and the approval recovery semantics.
  Revisit when Payments publishes its contract, before round 2 is planned in detail; a semantic
  change returns this change to design. `expectedFee`, `fee_override_conflict`, the schedule's route
  and `fees:read` are among these names, and so are `approval_timeout`, `deal_already_approved`,
  their statuses, whether those answers are signed or name the transaction, and how the provider
  states its approval-term limit. That the timeout is terminal, and that one transaction has at most
  one approval in effect across keys, are requirements rather than names (D20). The buyer key's
  field, the statement's fields, protocol tag and refusals, and what a quote reference is, are names
  too; what D24 to D27 bind is not.
- Whether a seller or a dispute authority can later read the buyer's signed statement from the
  provider. Nothing here depends on it: the buyer keeps the statement in its run log, and the seller
  keeps the signed quote naming the key. Revisit when the published contract states it.
