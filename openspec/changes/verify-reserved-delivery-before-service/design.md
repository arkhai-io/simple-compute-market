# Verify reserved delivery before service — design

## Context

A buyer of a reserved compute deal must receive usable access for the term it paid for, or
receive the entire amount back. The compute family already delivers both domains through one
path, `domains/compute/delivery`, and already hands an undelivered deal to end service, which
records the seller's non-delivery and journals its own `delivery_end(cause=payee,
delivered=false)` filing at the Agreement's start for the dispute authority to rule
([compute delivery](../../specs/compute-delivery/architecture.md#the-end-hand-off);
[deal lifecycle](../../specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission)).
What is missing, read against the code at the start of this design:

- **Ready is not verified.** A deal is recorded available once provisioning reports its
  fulfillment `active` and its result parses as an SSH endpoint
  (`domains/compute/delivery/src/compute_delivery/path.py`, `_ready`; each storefront's
  `delivery_ports.py`, `ready_evidence`). The VM role tests tenant SSH only for a key it
  generated, ignoring errors, and never for a key the buyer supplied
  (`domains/vms/provisioning/iac/ansible/roles/vm-management/tasks/vm-create.yml`); bare
  metal makes no outward check. The readiness digest is kept only inside the billing-start
  intent; no observation record exists.
- **The signed buyer read loses availability history.** `EndSession.view`
  (`kit/deal-servicing/src/market_deal_servicing/journal.py`) returns the selected end, the
  current progress and site reports; `DeliveryView`
  (`kit/deal-lifecycle-contracts/src/market_deal_lifecycle_contracts/models.py`) has no
  availability field, so after an end a reader cannot tell "never available" from "available,
  then ended". The read carries no Agreement digest.
- **The paid window is fixed at every layer.** An immediate deal's `start_utc` is its
  acceptance instant (`kit/negotiation-runtime/src/market_negotiation_runtime/runtime.py`,
  `_fix_acceptance_time`); every commit uses `[start, start + duration]`; a once part ends at
  `ceil(start + duration)` with its hold after that end; the dispute authority maps the
  Agreement's start and duration to the mandate. A prepaid deal therefore pays for the time
  provisioning takes, up to its delivery deadline. Rate parts already bill from site
  activation.
- **No provisioning lead exists.** Nothing is dispatched before `start_utc`, and a scheduled
  deal's deadline runs after its start.
- **The full return is proven only for rate deals, against doubles.** No published vector or
  lane scenario shows a once-only mandate returned in full, the hosted dispute authority rules
  production sellers' options by hand (ROADMAP, Goal 8), and Alkahest has no lifecycle
  adapter.
- **Surrender receipts claim delivery.** Both storefronts sign `delivered=true, cause=payer`
  on a buyer's surrender whatever availability was recorded
  (`domains/vms/storefront/src/market_storefront/deal_lifecycle.py`,
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/lifecycle.py`, each
  `receipt_claim`), against "Setup returns by delivered for either cause".

### The SCM issues: earlier evidence against current behaviour

| Issue | Filed against | At the design's base (`2abb13c6`) |
|---|---|---|
| #345, availability history absent from the signed read | an earlier pin | Still true. `DeliveryView` is unchanged at that pin, `marketplace-v0.4.0`, `marketplace-v0.5.0` and the base |
| #346, a fractional `start_utc` refused by mediation mapping | an earlier pin | Changed in code, not re-driven against hosted authorities: the negotiation runtime reads whole seconds from the injected clock, and the vendored mediation contract accepts a fractional start and rounds the payment boundary up; both are in v0.4.0 and v0.5.0. A buyer's explicit fractional start is still signed as given, which that contract accepts |
| #378, bare-metal settlement refuses accepted terms that omit `duration_seconds` | an earlier pin | The refusal reads as still present (`settlement_service.py`, `physical_terms`, compares the message's absent duration with the resolved horizon); it was not reproduced at design. Its comparison case, `rate_servicing_unavailable`, no longer exists |

This change verifies and coordinates each issue; it claims none closed (D7, D19).

## Goals and Non-Goals

**Goals.** Verified access before service, recorded as durable evidence with its original
time; that evidence and the first recorded availability readable through a signed buyer read;
a new prepaid timing rule — an immediate reservation's paid term starting at verified
delivery, a scheduled reservation ready at its signed start — explicit in the signed terms;
and an automatic full return on non-delivery through the existing dispute filing, offered
only where every party proves support.

**Non-Goals.** Verification of a real GPU workload, or of a buyer's login (D4, D14); Alkahest
and API credits (D8); any return path other than the dispute authority's ruling (D6, D11); a
buyer confirmation route (D13); changing what an earlier signed Agreement means (D16);
switching the new rule on, which follows external qualification (D17, D19).

## Decisions

### D1 — An immediate prepaid reservation's paid term starts at verified delivery

Under the new rule an immediate prepaid reservation pays for its full duration from the
instant its delivery is verified, even when that is well before its readiness deadline. The
deal must be verified within the seller's readiness allowance after its commitment; its paid
term is `[verified, verified + duration_seconds]`, inside an envelope whose end is the latest
the term can reach. A scheduled reservation keeps its signed start and end (D2). This changes
the timing contract of new prepaid deals only: an Agreement signed under the existing rule
keeps it (D16). The Payments and Mediation changes it needs are gated consumers (D19).

Decided by the owner, against the recommendation. Rejected:

- **Starting an immediate reservation at the deadline** (`start_utc = accepted_at +
  readiness`), which gives the full duration with no authority change, but makes a buyer
  ready at five minutes wait the whole allowance; the accepted marketplace requirement starts
  the paid term at verified delivery.
- **Keeping the fixed window**, which charges the buyer for provisioning time up to the
  deadline.
- **Deferring the timing rule**, which leaves the same gap.

### D2 — A scheduled reservation is prepared before its signed start

A scheduled reservation keeps its signed start and end. Access, the paid term and billing
begin at the signed start, with no earlier access. Its delivery is verified before then: the
seller prepares inside a preparation window the site admits explicitly as capacity (D18),
whose length is the seller's own published readiness allowance, specific to its capacity
and timing, with no global buffer. Ready-for-use is due at the start, and the automatic
full-return rule applies at that deadline. A requested start the seller cannot prepare for —
earlier than acceptance plus the allowance — is refused at acceptance, before any approval,
naming the earliest start it can meet; a buyer asking for "now" takes the immediate rule.

Rejected: a separate preparation term beside the readiness allowance (a second number every
buyer reads); early access once verified, which gives capacity away and makes "available" and
"paid term start" two instants every reader keeps apart; preparing outside the window the
site admitted, which "Hardware is never used outside the window the site admitted" forbids.

### D3 — The new rule and its mode are explicit in the signed terms

A new-rule option carries a versioned lifecycle group, and the Agreement states the deal's
mode in core's `Agreement`:

```json
{"start_utc": "2026-12-17T12:00:00Z", "accepted_at": "2026-12-17T12:00:00Z", "duration_seconds": 14400,
 "paid_term_start": "verified_delivery",
 "settlement": {"settlement": {"schema": "arkhai.payments.v1"},
   "lifecycle": {"adjudication": {"version": 1, "dispute": {}, "dispute_window_seconds": 172800, "case_hold_max_seconds": null},
                 "delivery": {"version": 1, "readiness_seconds": 1800}}}}
```

`paid_term_start` is `verified_delivery` for an immediate deal and `start_utc` for a
scheduled one; it is required exactly when the option carries `lifecycle.delivery`, and
refused otherwise. A new-rule option carries no flat `delivery_deadline_seconds`, whose
meaning stays the existing rule's alone, so an earlier Agreement keeps its bytes and its
meaning. Existing opted-in legacy offers stay separately identified, by their own option
identity, under their existing terms. Lifecycle query projections expose `readiness_seconds`.

Because `LifecycleTerms` and core's `Agreement` refuse unknown keys, a deployed buyer
(`marketplace-v0.4.0`, `marketplace-v0.5.0`) refuses a new-rule option when it decodes it,
before acceptance, and still sees and accepts legacy options; compatibility tests prove both,
under either upgrade order.

Rejected: deriving the mode from `start_utc == accepted_at` (every consumer, the dispute
authority included, re-implements an edge rule); a flat key beside the existing one (the
existing key's meaning would depend on a sibling, with no version for the next change); an
Agreement-only field with the option unchanged (a deployed buyer would select the option and
fail after acceptance).

### D4 — Delivery is verified at the deal's own endpoint, and a pass shows only what was observed

Before availability, the compute delivery path verifies the deal through a port each
storefront fills, with an established SSH client in a small standalone tool, so the library
gains no SSH dependency. The check is bounded to the authoritative endpoint already bound to
the signed deal and its pinned allocation, and verifies:

- the pinned allocation: the reservation and fulfillment the deal records;
- the expected SSH host, by the host key provisioning pinned for that resource, and the
  expected tenant user;
- the exact buyer public key from the signed provision terms, by a `publickey` query carrying
  no signature, which the server answers `USERAUTH_PK_OK` only for a key it would accept
  (RFC 4252, section 7); where VM generated the tenant key, its public half;
- that the buyer's instructions are retrievable, through the live, admitted credential read,
  whose material is discarded and never recorded.

It never adds a seller key, never asks for the buyer's private key and opens no session. A
pass records only those observations: not a GPU workload, not a buyer's login, and not the
buyer's network path, which differs from the storefront's. A failed check leaves the deal in
progress until an authoritative terminal outcome — the deadline end service records, or
another end — and is never itself non-delivery.

Under the new rule the first pass is the verified instant (D1, D9). Under the existing rule
the check runs and is recorded as evidence only, and never changes a deal's availability or
billing (D16).

Rejected: the same probe run by provisioning (it misses the relay and public path and becomes
provisioning's claim relayed); an in-guest `authorized_keys` check (nothing on the buyer's
path); a login with a seller-held key (pollutes the tenant's access).

### D5 — A separate signed delivery read, bound to the deal

A new buyer-scoped operation, `lifecycle_buyer_delivery_read` on `GET
/api/v1/negotiations/{negotiation_id}/lifecycle/delivery`, admitted as today's read is and
refused to any principal but the Agreement's buyer, answers:

```json
{"negotiation_id": "neg_3d9a…", "commitment_ref": "tx_51c0…", "agreement_digest": "9f2b…e4",
 "rule": "paid_term.v1", "paid_term_start": "verified_delivery",
 "availability": {"state": "recorded", "available_at": 1797508032},
 "paid_term": {"start": 1797508032, "end": 1797522432},
 "verification": {"evidence_id": "ev_01JFW…", "kind": "delivery_verification", "classification": "seller_assertion",
   "recorded_at": 1797508032, "body": "eyJ…", "context": {}},
 "recorded_end": null}
```

An existing-rule deal with nothing recorded answers `"rule": "existing"` and `"availability":
{"state": "none_recorded", "available_at": null}`. `none_recorded` states that no availability
was recorded and carries no verdict: the recorded end, and the authority view and filings of
today's read, are the outcome, and a reader never replaces them with an absent observation.
First availability and the verification evidence are immutable and kept apart from that
outcome. The read returns no credential. Today's strict `lifecycle_buyer_read` is unchanged,
and a deployed client, which never calls the new operation, is proven unaffected. Serving the
read is switched on with compatible clients and serving components.

Rejected: new fields in `DeliveryView` (every deployed buyer's `read()` fails under
`extra="forbid"`); a view parameter on today's route (two shapes behind one operation, keyed
through the middleware, replay and evidence capture); the evidence item in `site_reports`
(misnames a seller assertion as a site report and cannot carry the rest).

### D6 — The dispute authority's ruling is the only return

A deal's return on non-delivery is the existing seller self-filing, `delivery_end(cause=payee,
delivered=false)` at the Agreement's start, journaled when end service establishes
non-delivery or the delivery path hands off a definitive failure, and ruled by the
Agreement's dispute authority. For the new rule, that authority must act automatically on
verified non-delivery, returning everything: zero net charge, no retained fee, no seller
earnings and no open extension. An automatic remedy the authority does not support blocks
offering the new rule as qualified (D17). A remedy left to an operator stays visibly held on
the deal's existing outstanding codes. Money is never moved on an absent observation, only on
an authority's terminal decision, with the original evidence kept.

Rejected: the seller's own `reverse` before or instead of the filing, a second refund path
the owner excluded.

### D7 — #378 is reproduced before it is placed

#378 is first reproduced exactly, in an isolated fixture: the bare-metal on-demand option of
`domains/bare_metal/storefront/tests/integration/test_rate_delivery.py` with only the authored
`duration_seconds` omitted, the resolved horizon asserted, the mandate approved and settlement
requested. Its fix joins this change only if that reproduction shows the funded deal escaping
this change's funded-delivery boundary — approved money with neither delivery nor a recorded
end and filing. Otherwise the change records a named follow-up row in the change index, and
the issue stays independently owned and coordinated.

At design the reproduction could not run: the checkout has no built wheelhouse or project
environment, and the design step's sandbox could not create one.

### D8 — Scope

The new timing rule is offered only on Arkhai payments compute options priced as a prepaid
`once` part, in VM and bare metal. Rate options keep the existing rule, since they already
bill from activation. D4's evidence-only check runs on every Arkhai payments compute deal.
Alkahest stays outside this first-release payment path ("An option without a lifecycle
adapter makes no delivery promise"), as do API credits. A deal's class does not enter the rule
("The class never enters an end").

### D9 — The verification evidence record

The first pass is one `delivery_verification` evidence item in the servicing evidence store,
classified `seller_assertion`, its body the exact bytes of its canonical JSON — the
negotiation, the Agreement digest, the reservation and fulfillment, the endpoint and tenant
user, the host key's and the buyer key's fingerprints, the server's answer, the retrieval of
the instructions, and its storefront-clock instant — under a stable identity of the
negotiation and fulfillment, so a retry with changed content is refused. It is written before
activation and disclosure. Under the new rule `available_at` is its instant; under the
existing rule `available_at` keeps its meaning. A failed attempt's latest reason stays on the
domain's progress row as diagnosis, not evidence. The item is the seller's assertion of what
it observed, distinct from availability, from the paid term and from the authoritative
outcome.

### D10 — Surrender receipts state delivery from the retained record

Both storefronts sign a surrender receipt's `delivered` from the deal's retained
`available_at` instead of `true`, as "Setup returns by delivered for either cause" already
requires. A small, understood defect on this change's path, fixed here.

### D11 — No second return

The existing replay fence stays: the filing key derived from the claim, an equal claim
adopting the case already filed, the ledger capping every reversal at what is held, and the
refund intent recorded by compare-and-set. On a new-rule deal VM's opt-in `refund` failure
action and bare metal's seller refund are refused, so the authority's ruling is the only
return and no refund happens without authoritative non-delivery. Legacy deals keep both.

### D12 — Cleanup and capacity return reuse the end hand-off

An end before availability releases with nothing dispatched or terminates through end
service's no-dispatch path, as today. The release covers a scheduled deal's preparation window
and an immediate deal's envelope; truncation returns the envelope's remainder after the paid
term.

### D13 — No buyer-confirmation route

No route takes a buyer's confirmation. The buyer kit keeps its own observations as
`buyer_observation` evidence; they support a case and never gate use or move money or time
("A courtesy message carries no weight").

### D14 — No private planning labels; GPU workload verification deferred

The public artifacts name no private planning item or private repository. Real GPU workload
verification of delivered compute stays deferred, as an unowned row of the change index. The
buyer-side consumer of the delivery read is named generically.

### D15 — A crash recovers without changing the evidence or the term

An immediate deal's order is: evidence, truncation to `verified + duration_seconds` computed
from the journaled instant, activation, disclosure. A scheduled deal's: evidence before the
start, activation at the start, disclosure. Each step repeats idempotently from the journaled
evidence through the existing re-drive: truncation only shortens, and repeating the same end
changes nothing; activation repeats by reservation. A crash anywhere between them changes
neither the evidence nor the term.

### D16 — Existing-rule deals keep their behaviour

An Agreement whose option carries the flat `delivery_deadline_seconds`, or no delivery term,
keeps today's window, deadline, availability, billing, filing and refund paths. The only
addition on such a deal is D4's evidence, which changes nothing else, and D10's corrected
`delivered`.

### D17 — The new rule is offered only on current evidence of every party's support

The new path ships off by default. A storefront publishes, and accepts, a new-rule option
only while all hold, read as current authoritative evidence: its configuration selects a
qualified payments contract revision; the payments service positively evidences serving that
revision; the site's signed projection states support for preparation windows; the settlement
mapping of that revision maps the new rule; and the option's dispute authority advertises the
automatic remedy (`automatic_rulings.delivery_end` naming `paid_term.v1`). At each acceptance,
before the mandate is returned for approval, a case-specific preflight reads that evidence and
refuses with a named reason if any is absent or stale, so nothing is charged on an unqualified
path. The buyer kit checks the dispute authority's advertisement on its own.

Rejected: a configuration flag alone (nothing stops a deal when an authority stops
advertising or the site is behind); a pinned contract version alone (proves the producer
shipped, not that the authority applies it).

### D18 — The site admits the preparation window; truncation shifts the immediate term

A commit may carry `preparation_start_utc`: the site admits capacity from it, refuses
activation before the lease start, records the activation deadline at the lease start with no
allowance, and shows the window on its reservation view and `LeaseView`. An immediate new-rule
deal commits its envelope — `lease_start_utc` the Agreement start, `lease_end_utc` the latest
the term can reach — and is truncated at verification, through the existing idempotent
`truncate-lease`, from the seller's journaled verified instant. A site that cannot read the
field refuses the commit, failing closed.

Rejected: widening the lease (the site would not know the preparation window and would admit
an early activation, holding the rule only in the storefront); having the site shift the term
from its own activation instant (the term would rest on two clocks and two records).

### D19 — Gated consumers and the order they qualify in

| Consumer | Owner | Requirement |
|---|---|---|
| Codec and core `Agreement` | this repository | D3's group and field |
| Payments kit mandate rule | this repository | A new-rule immediate deal's once part ends at `ceil(approval expiry + readiness + duration)`, its hold after that end; a scheduled one's at `start + duration`; buyers re-derive it exactly |
| Site | this repository | D18 |
| Both compute storefronts | this repository | D4, D5, D9, D11, D15, D17, D18 |
| Buyers and the buyer kit | this repository | Decode, re-derive, check the authority's advertisement, show the terms, read D5 |
| Registry | this repository | Project `readiness_seconds` |
| Published payments contract | external | Map a new-rule Agreement to its mandate cleanly in both modes, with vectors |
| Payments service | external | Serve that revision and evidence it; hold the derived once part |
| Dispute authority | external | Rule a payee's never-delivered `delivery_end` on a new-rule Agreement mechanically as a full return; compute an unserved share over the term the Agreement states, the claim carrying the verified start where the term was shifted; advertise `paid_term.v1` with traces of never-delivered immediate and scheduled once-only deals and of a shifted term ended early |
| A buyer-side consumer of the delivery read | external | Read D5, taking `none_recorded` as no verdict |

The order: this repository ships everything it owns, off, with compatibility proven under
both upgrade orders; the payments contract publishes and the payments service serves its
revision; the dispute authority advertises and publishes its traces; this repository's lanes
adopt them in the doubles as DEV evidence for both storefronts; external integrated DEV
acceptance passes (D20); a seller then turns the rule on, behind D17's preflight. Hosted TEST
qualification is a later, separately authorized run.

### D20 — Cross-repository DEV integration is owned separately

This repository's suites run no private service ("Private dependencies stay out of its
tests"). Its integrated DEV acceptance covers both compute storefronts end to end against the
doubles, and a consumer-contract test of D5 against its published schema and vectors. The
integrated DEV run with the buyer-side consumer is owned outside this repository, against this
repository's artifacts; this repository records only that an external consumer's acceptance
passed, naming nothing private. The new rule stays off until it has.

### Implementation cadence

Three rounds, each reviewed before the next:

1. **Shared delivery transitions and evidence** (two sessions): (a) the delivery library's
   verification step and port, the probe tool and the evidence record (D4, D9, D15 for the
   existing rule); (b) the delivery read with its compatibility tests, the storefront wiring
   in both domains, the surrender `delivered` fix, the refusal of a second refund path, and
   #378's isolated reproduction (D5, D7, D10, D11, D16).
2. **The new prepaid timing contract, off** (two sessions): (a) the codec, core `Agreement`
   field, payments kit mandate rule, registry projection and buyer kits (D3, D8, D19's
   in-repository rows); (b) the site's preparation window and activation-not-before, the
   storefront envelope, truncation and recovery, and the preflight gate (D1, D2, D12, D15,
   D17, D18).
3. **Evidence and documentation** (one session): both compute lanes on DEV against the
   doubles, the compatibility matrices for both upgrade orders, D5's consumer-contract vectors,
   and the scoped documentation (D19, D20).

## Risks and Trade-offs

- The storefront's network vantage is not the buyer's: a pass does not prove the buyer's own
  route, and a buyer reaching nothing keeps its own evidence for a case (D4, D13).
- The verified instant is a seller assertion that starts the paid term; the buyer reads it
  with its evidence (D5) and contests with its own observations.
- A seller holds its preparation window and envelope as unpaid capacity, sized by its own
  allowance (D2, D18).
- Until every gated consumer qualifies, the new rule is not offered and buyers keep the
  existing rule (D17, D19).

## Open Questions

Design review 11 returned the design. The owner disposed of its findings as follows; the
amended design settles each and rewrites the decisions and deltas it names.

- **11 F1 (D1, D9, D15):** an immediate deal's full paid term starts at durable usable
  access — the `available` instant — not at the probe's pass, which stays immutable evidence
  apart from that trigger. Crash recovery keeps one stable start across the site, the
  storefront and Payments, within a bounded envelope, billing no inaccessible time.
- **11 F2 (D2, D18):** a scheduled deal is armed durably before its signed start —
  preparation and a time-enforced access grant — with no renter access or disclosure before
  the start and no commercial grace. Armed is distinguished from observed usable delivery; a
  grant that fails to open may establish non-delivery with the same full return and is never
  delivered for having been armed. Post-start evidence, clock behaviour, failure detection
  and recovery count no inaccessible time as delivered; a domain that cannot establish them
  keeps scheduled activation off, the gap reported.
- **11 F3 (D12, D18):** reserve and accepted holds admit the whole preparation window or
  immediate envelope, with exact replay identity and overlap accounting; the first commit
  honours the reserved interval; the narrowest reliable period is kept afterwards and unused
  capacity released; existing-mode behaviour is unchanged.
- **11 F4 (D4, D9, D17, D19):** a versioned delivery record binds the buyer-facing endpoint
  and its host key from its provisioning authority, the guest's identity apart from the VM
  execution host's; the new rule fails closed without it; legacy behaviour is unchanged.
- **11 F5 (D4, D9, D16):** on an existing-rule deal the check is a non-gating diagnostic
  after the existing availability transition; the new rule keeps its required probe and
  evidence gate.
- **11 F6 (D17, D19):** positive, typed, source-authenticated evidence per authority, with
  explicit scope, exact revision and validity through the approval deadline; live inputs
  that can change are rechecked immediately before approval, and an unknown binding or
  freshness rejects the new path; legacy offers and Agreements are unchanged; proof in local
  fixtures activates no hosted environment.
- **11 F7:** the delta modifies the permanent requirements it contradicts and adds the full
  return — zero net buyer charge, no fee or earnings retained, no open extension — offered
  only with an authority advertising it, a lesser ruling left unresolved, each of the three
  non-delivery branches tested.
- **11 F8 (D19):** a versioned `delivery_end` claim carries the journaled paid-term start and
  the digest of the signed delivery evidence, within the Agreement's and the paid term's
  bounds, replayed exactly from the original claim; a seller's assertion alone settles no
  contested early end, conflicting evidence stays visible for the authority's decision, and
  a never-delivered case returns the entire once payment with no fee retained.
- **D7, redirected by the owner:** #378's small correction joins the funded-delivery work,
  carried with its exact signed-duration reproduction and the owner's rehearsal of it as
  evidence; the historical live operation is reconciled separately, outside this change's
  execution.

Switching the new rule on after external qualification is an unowned row of the change
index, revisited when D19's external consumers have published and D20's acceptance has passed.
