# Design: end-delivery-when-funding-runs-out

## Context

**Three routes end a deal for want of funds.** Each records a final request in the
kit's end journal, and end service then terminates the lease, or truncates it where the
end is still ahead (`kit/deal-servicing/src/market_deal_servicing/journal.py`,
`schedule_physical`). Nothing else is shared.

- A rate deal ends on the payment authority's own stop. The authority stops every
  co-funded part at the instant it is funded through, with cause `terms`. Every
  servicing cycle reads the payment authority first, for every committed deal
  (`kit/deal-servicing/src/market_deal_servicing/servicing.py`, `read_authorities`),
  and the watch records the stop on its next verified read, even when it carries no new
  event sequence (`kit/deal-servicing/src/market_deal_servicing/watch.py`, `_observe`
  and `_record_payment_stop`). The compute family's classifier calls a `terms` stop
  before the Agreement's end exhaustion
  (`domains/compute/src/arkhai_compute/end_classification.py`, `classify_payment_stop`).
- A deal paid once ends at the Agreement's end. The servicing cycle records the term
  end itself (`servicing.py`, `reconcile`), and the site's lease watchdog expires the
  lease at its agreed end.
- An Alkahest deal ends when the settlement worker of `kit/settlement-runtime` reports
  a terminal outcome through the callback each compute storefront wires to it
  (`kit/settlement-runtime/src/market_settlement_runtime/servicing.py`, `_terminal` and
  `_cleanup`). The two callbacks differ with no reason stated. The VM storefront ends
  on every outcome but a collection, records the end with its classification pending
  and the worker's free-text `last_error` as its cause, and nothing ever resolves that
  slot (`domains/vms/storefront/src/market_storefront/settlement_composition.py`,
  `truncate_lease_for_terminal_settlement`; `delivery_records.py`,
  `record_delivery_end`). The bare-metal storefront ends on `expired`, `reclaimed` and
  `failed` and classifies the end as the term end, wherever its instant falls
  (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/runtime.py`,
  `on_terminal`; `lifecycle.py`, `local_end`).

**What Alkahest's terminal outcomes say.** An Alkahest obligation's escrow expires at
the Agreement's end (`kit/alkahest/src/market_alkahest/plans.py`,
`split_settlement_obligation_into_intervals`, whose interval split nothing composes
outside its tests), and a reclaim requires expiry
(`kit/settlement-runtime/src/market_settlement_runtime/runtime.py`, `reclaim`).

| Outcome | What the mechanism said | When it can arrive |
|---|---|---|
| `collected` | The seller was paid | Any time |
| `expired` | The escrow passed its expiration uncollected | At or after the Agreement's end |
| `reclaimed` | The buyer took the funds back | After expiry |
| `failed` | The chain holds no attestation for the escrow (`kit/alkahest/src/market_alkahest/claim_hooks.py`, `status`); the worker reports it again from its cleanup once a fulfillment is bound | Any time |
| `manual_required` | The worker cannot tell: a revoked attestation, malformed fields, or an unexpected servicing error | Any time |

Alkahest's condition check never answers `failed`: an oracle that has not approved
stays `pending` until expiry. An Alkahest deal cannot carry a seller-failure filing: its
`delivery_end` filing is unsupported (`openspec/specs/deal-lifecycle/architecture.md`,
"Package and counterpart boundaries"), and `record_end` refuses a seller-failure
classification without one. `deal-lifecycle`'s "End service keeps the earliest final
request" already counts terminal settlement among the local delivery decisions.

**What reads the funded instant today.** The payments adapter's read reports, for each
rate part, the instant it is reserved through as `funded_through`, and folds the
earliest of each rate part's end, funded instant, pending stop and final stop into the
view's `deadline`; a once-only commitment has none
(`kit/arkhai-payments/src/market_arkhai_payments/rate_parts.py`, `observations` and
`state`; `adapter.py`). The watch saves that view on every verified read, and records
the read's instant, taken before it is sent (`watch.py`, `poll` and
`record_payment_observation`). The seller's list shows the deadline, and the buyer's
`market delivery` prints the funded boundary. Delivery authorization refuses a phase once
the signed snapshot's `fundedThrough` has passed (`rate_parts.py`, `authorize`). Nothing
ends delivery on any of it: `openspec/specs/deal-lifecycle/architecture.md`, "Current
limits", says a storefront runs no funding timer.

The Alkahest adapter authorizes delivery phases and reports nothing: its read answers
that the mechanism has no lifecycle adapter
(`kit/alkahest/src/market_alkahest/payment_adapter.py`, `AlkahestOnceAdapter.read`),
which `deal-lifecycle`'s "A read without an adapter still shows delivery" requires. An
Alkahest lifecycle adapter waits for the specialized arbiter, deferred indefinitely
(`agreed-evidence-and-early-termination`'s design, D13; Goal 8's campaign in
`openspec/changes/README.md`).

**The gap.** Where the payment authority can be read, a rate deal already ends at its
funded instant, one read late, on the authority's own stop. When the storefront cannot
read the authority after the funded instant, it records no stop, so nothing ends
delivery: the seller serves unpaid until a read succeeds. The buyer is not charged past
the instant, since the authority stops billing on its own clock. When the storefront is
not running, the lease runs to its agreed end; the operator handbook's "Leases the
storefront has not delivered" has an operator end it at the site.

**What the payment authority publishes.** In the vendored payments contract
(`kit/arkhai-payments/schema/payments.schema.json`) a rate part states its `period`,
`reserveAhead` and an absolute `end`. A signed snapshot carries an optional
`fundedThrough` and, per part, `rate.reservedThrough`, `started`, `end`, `stop` and
`pendingStop`. The lifecycle events are `start`, `stop`, `reverse`, `extend` and
`lift`. A stop's cause is one of `payer`, `payee`, `authority` and `terms`; funds
running out and a part's end both stop it with `terms`. `fundedThrough` is absent before
`start`, and the contract does not state when a started part is reserved further: the
lane double's reservation control stands in for that decision
(`openspec/specs/test-compatibility/architecture.md`).

**The precedent for waiting on a read.** End service already holds one end back for a
payment read. A missed delivery deadline on a deal that is not once-only is recorded
only once a verified payment read made at or after the deadline has had the chance to
record an earlier end (`journal.py`, `payment_unobserved`; `deal-lifecycle`'s "Delivery
authorization delegates payment interpretation").

**Pool policy.** The site's pool projection carries a pool's `policy_tags`, which a
storefront reads verbatim (`kit/site/src/market_site/projections.py`); both compute
compositions read a pool's delivery deadline from it through a
`delivery_deadline_for_pool` port
(`kit/capacity-publication/src/market_capacity_publication/site_projections.py`,
`pool_delivery_deadline`). That tag is validated in one shared check: a positive whole
number of seconds, or `none`
(`kit/resource-pools-contracts/src/market_resource_pools_contracts/hints.py`,
`validate_delivery_deadline`). A pool write on a site that does not know a tag accepts
it (`resource-pool-management`'s "Typed pool models validate policy hints").

**Released.** `marketplace-v0.4.0`, the newest release tag, carries all of the above. A
storefront it runs ends a rate deal only on the authority's recorded stop. The two
changes this one overlapped have landed since: `converge-ongoing-compute-leases` gave
the servicing order its leading physical pass, and `enforce-delivery-deadlines-at-the-site`
added a storefront migration, so the release after 0.4.0 is already rolled back by
restoring a backup (`docs/guidance/engineering/migrations.md`, "Migrations fail
forward").

## Decisions

### D1 — One rule in the kit ends a payments deal whose funding is not confirmed, and the site is untouched

`kit/deal-servicing` holds one rule, run in the servicing cycle both compute storefronts
already run, for every deal the cycle services, whatever its class: a payments deal's
delivery ends at its funded instant on the authority's own stop wherever a read shows
it, and otherwise at the bound its pool states past a funded instant no read has
confirmed (D9). An Alkahest deal ends through the one terminal-settlement step both
storefronts share (D4). Every end is a final request in the end journal like any other,
so the earliest final request still governs, and end service terminates or truncates as
it does today.

The site gains nothing: no column, no transition, no route, no policy read, no report
field. A lease still ends at the site when its storefront ends it, at its agreed end,
or when an operator terminates it.

When a storefront is not running, the lease therefore runs on, and the seller serves
unpaid until the storefront returns or an operator ends the lease at the site. That is
chosen. Of the two outcomes a storefront's outage can have, the one that favours the
buyer is right: a site that reclaimed a machine at its last renewed instant would take
it from a buyer whose balance is still being charged, for the seller's own outage. Here
the seller alone bears its outage.

Rejected:

- A deadline on the active lease that the storefront renews to the funded instant and
  the site enforces. It ends a working, paid lease when the storefront stops, which
  harms the buyer for the seller's failure. `enforce-delivery-deadlines-at-the-site`
  leaves it buildable: its expiry claim is stated over what made a lease due, and its
  lease-end report names which deadline was claimed (that change's D2 and D5). It is
  revisited when a site's operator is not its storefront's, since such a site has its
  own exposure to bound.
- The storefront moving the lease's agreed end with the funded instant. The site
  refuses a later end (`site-capacity`'s "Lease truncation neither resurrects nor
  extends a lease"), and admission frees capacity past a truncated end.
- A rule in each storefront. The two terminal-settlement callbacks already differ in
  which outcomes end a deal and how the end is classified, with no reason stated
  (`docs/guidance/repository/family-kits.md`, "Sibling domains behave alike").

### D2 — Nothing is asked of the payments contract

The rule stands on what the storefront already verifies and saves at each read. No
operation, field or behaviour is requested of the payments service, and the payments
kit sends nothing new.

Rejected: a billing horizon the payee advances, where the storefront tells the payment
authority each cycle how far it may bill and the authority stops the part when the
horizon lapses. The published contract has no such operation. It would bound billing by
the seller's liveness, which is not a calculation from what a deal has funded. A buyer's
protection against a seller that fails is its own stop at the payment authority and a
case over held money (`docs/development/ARCHITECTURE.md`, "Post-commitment
counterparts").

### D3 — The rule always runs, and only a pool states the unconfirmed bound

Every storefront that services deals runs the rule for every deal, and no storefront
setting turns it on. What a pool may state is only whether, and how long after, a funded
instant no read has confirmed, delivery ends (D9). A pool that states nothing serves on
until a read succeeds, as marketplace 0.4.0 does.

Rejected: a seller's funding timer enabled by a composition setting, off by default. A
switch shipped off is a second product state to qualify, policy that varies is stated on
the resource pool rather than service-wide, and a timer for rate deals alone would be
one of several mechanisms each ending delivery for its own kind of deal.

### D4 — Each mechanism's own report reaches end service on one path both storefronts share

| Mechanism and billing | What it is funded through | How its end reaches end service |
|---|---|---|
| Arkhai payments, paid once | The Agreement's end | The cycle's term end |
| Arkhai payments, per period | The instant the payment authority has reserved through | The authority's stop, read by the watch; otherwise the rule of D9 |
| Alkahest | The Agreement's end while its escrow stands; an uncollected terminal outcome ends it (D14) | The settlement worker's terminal report, through the one terminal-settlement step |

The settlement worker's terminal report is Alkahest's own report: the escrow's state
lives only in the worker's repository, so an adapter would re-read what the worker
wrote. Both storefronts' terminal-settlement callbacks are replaced by one step: a
compute-family classifier in `arkhai_compute.end_classification`, beside
`classify_payment_stop`, decides which outcomes end delivery and how each is classified
(D14), and a `kit/deal-servicing` operation records the end under one source identity
and drives the physical end, as both callbacks do today. The classifier is composed into
the kit's operation, as `classify_payment_stop` is into `DealWatch`, so the kit takes
no compute dependency. Each storefront keeps only the wiring of its worker to the step.

The Alkahest adapter, the buyer read, and the requirements "A read without an adapter
still shows delivery" and "An option without a lifecycle adapter makes no delivery
promise" are unchanged.

Rejected:

- Alkahest reporting through its adapter's lifecycle read. The adapter would answer an
  accepted view carrying a stop it invents, with the storefront's own worker state as
  its authority record, which "A read without an adapter still shows delivery" forbids;
  it builds part of the Alkahest lifecycle adapter deferred until the specialized
  arbiter exists; and the end would wait for the next servicing cycle.
- Reconciling the two callbacks in place, each storefront keeping its own. Reconciled
  sibling behaviour moves to shared code ("Sibling domains behave alike").
- Splitting the Alkahest half into its own change, or deferring it. It is small and
  understood, and Goal 8's gap names both halves.

### D5 — The class never enters the calculation

A compute option's class is read from its early-termination entitlements alone, as
`discover-open-ended-compute-listings` settles it. The rule reads what the mechanism
reports as funded and never the class. How a class of deal comes out follows from how
it is billed:

| Class | Entitled to end early | Funded through, as billed today |
|---|---|---|
| Reserved, prepaid | Nobody | The Agreement's end |
| Reserved on a downpayment, further payment due | Nobody | The funded instant of the part that bills the remainder; no preset publishes one |
| On-demand | The payer | The instant reserved through |
| Spot | The payer and the payee | The instant reserved through |
| Committed spot | The payee | The instant reserved through; no preset publishes one |

A reserved or committed-spot deal billed in parts ends at its funded instant like any
other. What a buyer owes for leaving a committed term that way is no part of the rule.

Rejected: a rule per class or per product. The class says who may end a lease, not what
has been paid for.

### D6 — A read comes before an end

The rule records no end on a saved funded instant alone. The cycle reads the payment
authority before it reconciles, and a verified read made at or after the funded instant
has one of three outcomes:

- it shows a later funded instant, which replaces the earlier one, and nothing ends;
- it shows the mechanism's own end, such as the payment authority's stop, which is that
  end, recorded as the watch records it today;
- it shows neither, which confirms nothing: the authority's clock may not yet have
  reached the instant.

A funded instant is confirmed only by a read of the first two kinds. While no read has
confirmed it, because the authority is out of reach, its answer cannot be verified, or
it shows neither, the pool's bound of D9 applies. A top-up that lands before the funded
instant is therefore never lost to a stale view, and where the authority can be read,
the end that governs is the authority's own. The read is bounded, so an authority that
is down does not hold the page's physical work.

Rejected: ending on the saved instant. The payment authority reserves further on a
schedule the contract does not state, so a saved instant is out of date as often as not.

### D7 — The calculation reads an instant and computes no money

The rule compares instants and adds a pool's stated duration to one. It reads no
balance, no amount and no price, journals none, and derives no instant from a rate and
an amount of its own. Money moves and is priced only at the payment authority
(`docs/development/ARCHITECTURE.md`, "Settlement servicing";
`settlement-servicing`'s "Payment settlement is retryable and idempotent").

Rejected: the storefront dividing a funded amount by a price. It would make the
storefront a second ledger that can disagree with the first.

### D8 — Goal 8 waits for this change

The gap is one of
[Goal 8's](../../../../docs/development/ROADMAP.md#goal-8--sell-compute-by-the-period-until-either-party-stops)
open gaps, listed in its table with the change that owns it, and the goal is not
complete while it is open. The products the goal sells are the ones whose funded instant
moves while the deal runs.

The roadmap carries that order: its "Done when" names this change's closeout among
those the goal waits for. No change depends on this one for it.
`qualify-per-period-bare-metal-and-setup-charges`, which makes Goal 8's remaining live
observations, adds none for this change: funds running out with the payment authority
readable is already compared live, and a funded instant the authority cannot confirm
cannot be made live, so it stays lane-double evidence. The gap's row, whose wording
predates D1 and D4 as settled here, leaves the table at closeout and is absorbed into
the goal's current state.

Rejected: keeping it outside the goal as preserved work. The goal's own current state
names the missing funding timer. Rejected too: a dependency of
`qualify-per-period-bare-metal-and-setup-charges` on this change, which would gate
nothing that change does and make the goal's order a property of one change's index row.

### D9 — A pool states how long delivery outlasts a funded instant no read confirms

A resource pool's policy tags may state `unconfirmed_funding_seconds`. Where a deal's
pool stated a number of seconds N (D13), the rule ends the deal's delivery at the funded
instant plus N when no verified read has confirmed that instant (D6). A pool stating
`none`, or nothing, serves on until a read succeeds, as marketplace 0.4.0 does; no
provider declares a default.

```yaml
pools:
  - id: vm-california
    provider: vm.ansible
    policy_tags:
      deliverable_modes: [vm]
      advertisable_modes: [vm]
      capacity_backing: backed
      delivery_deadline_seconds: 1800
      unconfirmed_funding_seconds: 900   # ends 15 minutes after an unconfirmed funded instant
  - id: whole-host-california
    provider: bare_metal.ansible
    policy_tags:
      deliverable_modes: [bare_metal]
      advertisable_modes: [bare_metal]
      capacity_backing: backed            # states nothing: serves on until a read succeeds
```

The bound belongs to the seller and its site's hardware, which bear unpaid serving, so it
is stated where pool policy lives. Whether such an end was lawful is settled later by
the authority's own record (D10), so neither party is judged on a fact no authority
recorded.

Rejected:

- The same tag with a default each provider declares, as the delivery deadline has. A
  pool written under 0.4.0 states nothing, so its running deals would gain an end on
  upgrade, and nothing derives the default ("The party that must react has the later
  deadline" asks for margins derived from stated worst cases).
- No posture, the storefront always serving until a read succeeds. It leaves the first
  half of Goal 8's gap open.
- A lifecycle term the buyer accepts, capped by the pool's tag. Lifecycle terms refuse
  unknown keys, so every 0.4.0 buyer would refuse an option carrying it; and the fact
  the end rests on, that the storefront could not read the authority, is recorded by no
  authority, so no dispute authority could rule on it ("Each fact a dispute turns on has
  a record that decides it").
- Deferring the posture to an unowned row.

### D10 — An end on an unconfirmed funded instant is recorded pending and resolved by the authority's later read

The rule records its end with its classification pending, and physical work does not
wait for the classification:

```jsonc
{"source_ref": "funding-unconfirmed:1794823200", "source": "pool", "cause": "funding_unconfirmed",
 "ended_at": 1794824100, "evidence_refs": ["9f2c…:snapshot:14:1794820900"]}   // classification: pending
```

The source names the instant it counted from (D12), and the evidence the verified read
that last reported it. A later verified read resolves the slot through
`deal-lifecycle`'s "Pending correction resolves in the same journal", a stop deciding
before any funded instant does:

- a read showing the authority's stop effective at or before the recorded end resolves
  it as an echo of that stop, whatever instant the read reports the deal reserved
  through, since the periods past a stop are returned, not paid; the watch records the
  stop at its own instant, classified as the family classifier classifies it, and it
  governs; nothing is filed;
- a read showing no such stop, and the deal funded past the recorded end, by a later
  funded instant or a stop effective after it, resolves it as the seller's failure, with
  its `delivery_end(cause=payee)` filing on the recorded end.

**The echo is recorded on the request (07 F1).** `selected_end` leaves out a request only
when the stored request names its controlling end, and `resolve_correction` today
validates a controlling source but writes only the classification
(`journal.py`, `selected_end` and `resolve_correction`). So resolving the slot as an echo
writes the verified `controlling_source_ref` onto the stored request in the same
transaction as its classification. Nothing else of the request changes: its source
identity, instant, actor, cause, source and evidence stay as recorded. A repeated
resolution naming the same link and classification is admitted as a no-op; one naming
another link is refused, as a changed classification is. At an equal instant, a stop
effective exactly at the recorded end, the stop is therefore selected and the local end
stays its evidence, though `funding-unconfirmed:…` sorts before `payment-stop:…`.
`deal-lifecycle`'s "Pending correction resolves in the same journal" is modified to admit
that link, and only it, beside the classification.

**An echo waits for its stop's classification (14 F2).** The family classifier leaves a
payer's or payee's stop pending when the accepted entitlements do not name that party
(`domains/compute/src/arkhai_compute/end_classification.py`, `classify_payment_stop`),
and the watch records it pending. Only a classified end can control another
(`journal.py`, `_validate_controlling`), so while the stop the local end echoes is
pending, the local end stays pending too. Each cycle's local reconciliation, which runs
after the authorities read, tries again, and once the stop is classified it resolves the
local end as the stop's echo, linked with the stop's classification as above. Nothing is
filed in the meantime: the seller's failure needs a read showing no stop at or before
the recorded end, and this read shows one. The rule records no second end either,
because a read showing the mechanism's stop confirms the instant. A stop that is never
classified leaves the local end pending as long, asserting nothing the stop does not.
While the echo waits, a stop effective exactly at the local end's instant loses the tie
on source identity, so the deal's selected end shows the local end at that same instant.
The physical end is the same, both are pending, and nothing is filed. The link corrects
the selection once it is written. A stop earlier than the local end wins on time
anyway.

Rejected: recording the end as lawful at once, which ends a deal that was in fact funded
with nothing filed; and recording it as the seller's failure at once, which files
against a seller whose buyer's funds had in fact run out. Rejected too, for the echo: a
separate correlation operation, which adds a transaction and retry boundary and a window
in which a request is classified an echo but not yet linked; a tie-break preferring
authority sources at an equal instant, which selects correctly but leaves the local end
standing as an end of its own; and, for a pending stop, an echo linked at once with its
classification pending and the stop's passed on later (14 F2). That would change the
journal's correlation contract, which every site-report correction also goes through.

### D11 — The storefront decides on its own clock, and records the stated instant

Stopping service is the seller's own decision ("Work a party can do alone does not wait
for others"), so the rule decides on the storefront's clock, as admission of a missed
delivery deadline does. A read's instant is the storefront's, taken before the read is
sent (`watch.py`, `poll`). The rule records its end once the storefront's clock is at or
after the funded instant plus N, and the instant it records is the funded instant plus
N, not the instant the cycle runs ("A recorded instant does not move"). The seller
depends on the two clocks agreeing, and covers their difference through the N its pool
states ("Where two clocks must agree, the party that depends on it covers the
difference").

A pool stating 900 seconds, on a deal funded through 12:00:

```text
11:58  verified read: funded_through 12:00          saved
12:05  read fails, or verifies showing 12:00 and no stop    nothing yet: 12:05 is before 12:15
12:16  still nothing confirms                       end recorded at 12:15:00, pending; physical end follows
later  read shows the authority's terms stop at 12:00  the stop is recorded at 12:00 as exhaustion and governs;
                                                    the 12:15 end resolves as its echo; nothing is filed
  or   read shows funded_through 13:00              the 12:15 end resolves as seller failure; delivery_end(cause=payee) is filed
```

Rejected: the authority's observation instant as the confirming read's time, which adds
a field to the port and puts the seller's own decision on another party's clock; and a
fixed allowance beside N, which the pool's N already is.

### D12 — The rule reads the saved verified view's deadline, and no port changes

The rule reads the latest verified view the watch saved for the deal, its `deadline` —
the earliest of each rate part's end, funded instant, pending stop and final stop — and
the deal's latest verified read instant. That deadline is the instant past which the
payment authority pays for nothing more, which this design calls the funded instant
where funds run out and the paid-through instant where it speaks of the rule's input
(07 F4).

A pending stop counts as the funded instant does because it cannot be withdrawn: "The
earliest pending stop wins and cannot be withdrawn"
(`openspec/specs/deal-lifecycle/architecture.md`, "External authorities"), and the payments
double takes the earliest pending stop into effect when its time reaches it. A view
reserved through 13:00 carrying a pending stop at 11:50 is a deal the authority stops at
11:50, its periods past the stop returned; serving past 11:50 is unpaid. Counting from
the reserved instant alone would serve such a deal, with the authority out of reach,
until 13:00 plus N, with nothing to end it sooner. The pending stop is never recorded as
the end ("Stop requests are distinct from final stops"): the rule only counts its
allowance from it, and the authority's later read decides the end (D10). A part's end is
the Agreement's end, which the rule leaves to the term end, and a final stop is recorded
by the watch on the read that shows it.

A deadline at or after the Agreement's end leaves the deal to the term end
reconciliation records, and a deal with no saved verified view, or a once-only one,
whose view has no deadline, is not the rule's.

No wire field is added and no adapter changes. Its callers: the rule reads the saved
view and the read instant; the watch, the seller's list, the buyer's `market delivery`
and delivery authorization are unchanged.

Rejected: a view-level funded instant beside `deadline`, an incompatible step of
`kit/deal-lifecycle-contracts` that the per-part observations make unnecessary; a
separate adapter operation answering an instant, an end or unknown, which every adapter
and double would implement for nothing the read lacks; and counting from the rate parts'
`funded_through` alone, leaving pending stops to their own paths (07 F4), since with the
authority out of reach no other path ends delivery past an irrevocable pending stop.

### D13 — A pool's bound is captured when its deal is first registered

`unconfirmed_funding_seconds` is a positive whole number of seconds or `none`; absent
reads as `none`. It is validated through one shared check in
`kit/resource-pools-contracts`, beside `validate_delivery_deadline`, refusing zero,
null, fractions, booleans and any other string, on every surface that persists a pool's
tags. A 0.4.0 site accepts and projects it verbatim, so only its validation waits for a
site's release.

Each compute domain reads the value its site projection carries for the deal's pool,
resolved from the Agreement's listing as both compositions resolve a pool for its
delivery deadline, and passes it when it first registers the deal for delivery. The kit's
delivery record keeps it, beside `delivery_deadline_seconds`, as an optional field of its
JSON record, and a later registration does not change it. Deals registered under 0.4.0
carry none and serve on.

**The read and its failure (07 F2).** The read is of the composition's held generation of
the site's resource-pool projection, in memory, as `pool_delivery_deadline` reads it
(`kit/capacity-publication/src/market_capacity_publication/site_projections.py`). It
does no I/O, so each domain makes it inside the registration transaction, through a port beside
`delivery_deadline_for_pool` that both compositions wire to the site projections and
pass to `register_delivery` (VM, and its `deal_lifecycle.py` registration) and
`register_agreement` (bare metal). It has three answers: a number; none, for a pool
stating `none` or nothing, or a pool the held generation does not carry; and unavailable,
where the storefront holds no generation yet, as just after a start, or the pool's value
cannot be read. The pool is resolved from the deal's trusted listing binding, which
cannot change under the deal: the negotiation's domain binding is immutable, and the
listing binding refuses a conflicting site or pool
(`core/storefront/src/core_storefront/migrations.py`, `negotiation_domain_binding_immutable`;
`sqlite_client.py`). Only a trusted binding that names no pool reads none. A missing
binding, or a lookup that fails, is never none (14 F1); today's `pool_id_for_listing`
returns `None` for both, so the port tells them apart. The binding is a row of the
storefront's own database, read in the registration transaction. A lookup that fails
fails the registration as any other read in it does, and registration is retried as it
is today. A deal with no trusted binding is refused with a diagnosis, as registration
already refuses a deal without verified evidence. Only the projection's read, which
needs a loaded generation, is unavailable. The record keeps the three answers apart:

| Read at registration | Record | The rule |
|---|---|---|
| A number N | N | Applies with N |
| None | none | Never applies |
| Unavailable | unresolved, with the pool's site and pool identity | Records no end; reconciliation retries the read |
| A 0.4.0 record, the field absent | none | Never applies |

**The retry reads the pool registration resolved (14 F1).** An unresolved record keeps
the `site_id` and `pool_id` the binding gave, in the same optional field of the delivery
record's JSON. `ServicingCycle` takes a pool-bound reader, `(site_id, pool_id) → number |
none | unavailable`. It is the same projection read the registration port makes, and
both compositions wire it to their site projections, so the kit names no domain and
reads no listing. A deal whose bound is unresolved is delivered as any other. Each
servicing cycle's local reconciliation calls the reader for it inside its own
transaction, since the read is of memory and does no I/O. It freezes the first number or
none answered under the record's revision, so a concurrent answer cannot overwrite it.
From then on the rule applies as it would have from registration, so a deal whose funded
instant plus N has already passed unconfirmed has its end recorded at the funded instant
plus N on that cycle. A pool edited during the outage therefore gives its edited value;
the window is the outage's, and the edit its operator's. Records a 0.4.0 storefront wrote lack the field and read as none. An older strict reader
refuses a record carrying it, so a rollback restores the backup taken before the
upgrade.

Rejected: reading the tag live every cycle. It needs no field, but a pool edit or a
lapse in the site's projection would move a running deal's bound partway through it.
Rejected too: failing a deal's registration, or holding its delivery, until its pool can
be read, which would hold delivery on a site projection, most likely just after a
restart, when deals are registered; recording a pool that cannot be read as stating
none, which drops a configured bound for the deal's whole life on a transient lapse; and
capturing the tag when an option is published, which would need somewhere to keep it per
deal between offer and acceptance. Rejected too, for the retry: a lookup from the deal to
its pool each domain supplies to the cycle (14 F1). It would recover the same pool
through the immutable bindings, but each domain would need its own lookup, with its own
failure modes, on every retry, where the stored identity needs one reader keyed by site
and pool.

### D14 — An uncollected Alkahest settlement ends delivery as a `terms` stop does

| Outcome | Ends delivery | Classification |
|---|---|---|
| `collected` | No | — |
| `expired`, `reclaimed`, `failed` | Yes, at the instant the storefront observes it | At or after the Agreement's end, the term end; before it, exhaustion; both lawful |
| `manual_required` | No | — |

A verified answer from the mechanism that the escrow cannot pay the seller is to
Alkahest what a `terms` stop is to the payment authority: the mechanism's own end, which
says nothing of why. It is classified by the family's rule for that stop. `expired` and
`reclaimed` arrive at or after the Agreement's end, so they end nothing the term end does
not; `failed` before the Agreement's end is exhaustion. `manual_required` ends nothing:
an authority that cannot be read has said nothing, and the obligation stays on operator
status, among the obligations the settlement runtime counts as waiting for an operator
(`kit/settlement-runtime/src/market_settlement_runtime/sqlite_repository.py`,
`count_manual_required`), whose operator ends the deal by hand where it must. The end's cause is the code `settlement_<outcome>`, its source
`settlement`, and its source identity names the obligation, so a plan of several
obligations keeps each record and the earliest governs:

```jsonc
{"source_ref": "settlement-terminal:obl-3", "source": "settlement", "cause": "settlement_failed",
 "ended_at": 1795600000}                    // classification: {"kind": "exhaustion"}
```

**Anything else ends nothing (07 F3).** The worker's callback takes any string: when the
runtime answers `terminal` with no named mechanism status on the record, it passes
`record.mechanism_status or status.status`, the generic `terminal` or another status
(`kit/settlement-runtime/src/market_settlement_runtime/servicing.py`). An outcome other
than the five above, and a record that names no obligation or no Agreement it serves,
ends nothing: the step logs a diagnosed refusal naming the obligation, where it has one,
and the outcome it received. As for `manual_required`, an answer that says nothing of
the escrow ends nothing. Rejected: raising a typed error so the worker retries, which
calls the step again on an obligation already terminal for the worker, with nothing on
the record to change between attempts.

**The record decides before the string (14 F3).** A successful collection reaches the
step as no named outcome. `reconcile_status` answers `terminal` for a succeeded
collection (`kit/settlement-runtime/src/market_settlement_runtime/runtime.py`), and the
worker takes that branch before its `collected` branch, passing the record's mechanism
status, which can still be the `ready` it was created with. So the step reads the
record's own state first. A succeeded collection is `collected`, and ends nothing and
logs nothing. A succeeded reclaim is `reclaimed`. Only then is the reported outcome read.
The diagnosed refusal is left for what remains, which the current worker does not reach:
it answers `terminal` only for a succeeded collection or reclaim, and passes a named
outcome on every other route. The refusal is a log, and the obligation's operator status
shows whatever its own states record. Only `manual_required`, which the worker parks and
the operator's count reads, is on operator status by that answer. Rejected: a new
repair-status transition in `kit/settlement-runtime` that parks an obligation the step
refuses. It would make the operator-status promise true, but it would change the
runtime's behaviour and status model for a branch the current worker cannot reach.

Ends a 0.4.0 VM storefront recorded pending stay as recorded: their cause is the
worker's error text, not the outcome, so no verified evidence resolves them.

This changes both storefronts: VM no longer ends on `manual_required` and no longer
leaves its ends pending, and bare metal classifies a `failed` before the Agreement's end
as exhaustion rather than the term end.

Rejected:

- Every uncollected outcome ending delivery pending, as VM does. It ends deals that may
  still be funded whenever the worker cannot tell, and no Alkahest pending slot ever
  resolves: nothing reads the outcome again, and a seller failure is unavailable.
- `expired`, `reclaimed` and `failed` as the term end, as bare metal does. It calls an
  end before the Agreement's end the term end, against the family's rule.
- `failed` left pending, for an escrow the storefront may have misread. The slot never
  resolves, and the chain probe and readiness already guard the endpoint read.
- `manual_required` ending under D9's bound. That bound waits for a read that can
  settle the question; a `manual_required` obligation is terminal for the worker, so the
  bound would end the deal unconditionally on an answer that says nothing.

### D15 — A `terms` stop needs nothing more

The payment authority records funds running out and a part's end under one cause. The
family classifier tells them apart by the stop's effective instant against the
Agreement's end, and both are lawful ends; the buyer is told after a funding stop that a
top-up cannot revive the deal. Under the vendored contract a part's periods are reserved
only up to its end, and commit refuses an expired, unapproved mandate
(`settlement-servicing`'s commit authorization), so a `terms` stop before the end is
funds running out and one at it is the end.

Rejected: reading the snapshot part's own `end` in place of the Agreement's end, which
differs only for a deal approved after its mandate's end, which cannot commit; and a
distinct cause in the published contract, which D2 rules out.

## Implementation cadence

One round, implemented in two sessions, reviewed once before closeout:

- Session one: the kit and the family — the rule in `kit/deal-servicing`, with the
  delivery record's captured bound and its unresolved state carrying the pool's identity,
  the cycle's pool-bound reader, its end at the funded instant plus N and that end's
  resolution both ways, `resolve_correction` recording the echo's controlling link and
  an echo of a pending stop waiting for its classification; the kit's
  terminal-settlement step, deciding from the record first; the family classifier for
  terminal outcomes; and the tag's validation in `kit/resource-pools-contracts`; with
  their library integration and unit tests.
- Session two: both storefronts and the lanes — each domain capturing its pool's bound and
  identity at registration, from its trusted listing binding, and wiring the pool-bound
  reader into its servicing cycle; each worker wired to the shared step, with both callbacks removed; their
  application integration tests through each typed lifecycle client; the lane rows in
  both compute lanes; the operator handbook's sections and upgrade note; and the redrawn
  diagram pair.

## Verification

Provisional levels, from the engineering guidance's "Test levels", for planning to
confirm or move:

- The rule, its read outcomes and its end's resolution, including a pending stop before
  the funded instant, a stop at exactly the recorded end selected over the local end
  `resolve_correction` links to it, an echo of a pending stop waiting until the stop is
  classified, and an unresolved bound frozen by a later cycle through the pool-bound
  reader: library integration in `kit/deal-servicing`.
- The family classifier for terminal outcomes, including an unrecognized outcome, a
  record with no obligation or Agreement, and a collected or reclaimed record reported
  as `terminal` or `ready`, and the tag's validation: unit tests in their packages.
- Each storefront's registration capture, including a trusted binding with no pool and
  a missing binding, its servicing cycle's pool-bound reader, its worker's wiring to the
  shared step and the removed callback: application integration through its typed
  lifecycle client.
- In both compute lanes, on lane time against the payments double, with the double's
  unavailable rule standing in for an authority out of reach: a deal whose pool states a
  bound, ended at the funded instant plus the bound and resolved both ways, and a deal
  whose pool states none serving on; system level, labelled lane-double evidence. An
  Alkahest terminal outcome adds a lane row only where a lane can make an escrow fail.

Nothing here is proven against a hosted authority: every lane row is lane-double
evidence, and no live scenario is added (D8).

**The diagram.** `converge-ongoing-compute-leases` left its scenario diagram of a
seller's funding timer for this change
(`openspec/changes/archive/2026-12-02-converge-ongoing-compute-leases/diagrams/06-funds-exhausted.*`).
It is redrawn as a `rate-deal-*` pair beside `deal-lifecycle`'s scenario diagrams,
showing D11's timeline; the archived pair stays where it is.

## Implementation notes

What implementation settled within the decisions above, the departures from the plan and
why, and what it left as known limits.

**The rule (refines D6, D11, D12, D13).**

- The rule reads no read instant. Every verified read that confirms the deadline replaces
  the saved view or records the mechanism's stop, and every other read leaves the same
  deadline, so the instant decides nothing. The end's evidence is each rate part's
  snapshot reference in the saved view, which carries the snapshot's own sequence and
  observed instant.
- Two cases the plan did not name record nothing. A deal whose selected end is already at
  or before the instant plus N gains no later request, since that end governs anyway and a
  later request would wait on a read that never resolves it. A deal whose missed delivery
  deadline admission holds for a payment observation is held as its term end is, since the
  later end would be selected in the deadline's place and filed beside it.
- `ServicingCycle`'s pool-bound reader defaults to unavailable, not none, so a composition
  that wires no reader keeps a deal's bound unresolved rather than freezing none for its
  life, which D13 refuses.
- A reader that raises, or answers anything but a positive whole number, none or
  unavailable, is logged naming the deal, site and pool, and the rest of that deal's
  reconciliation still runs, the bound staying unresolved. Failing the whole step would
  have held the term end on a projection read.
- `kit/capacity-publication` answers unavailable by raising `PoolBoundUnavailable`, a
  `CapacityBindingError`, as `pool_delivery_deadline` answers a site holding no
  generation: it does not depend on `kit/deal-servicing`, so it cannot answer that kit's
  `PoolBound.UNAVAILABLE`. Each composition maps the raise in the one reader it wires to
  both registration and its cycle.
- The projected read decides on key presence (implementation review 24, F1). A
  `pool_metadata` or `policy_tags` key present with null is unreadable, as any present
  value that is not a mapping is, so the deal's bound stays unresolved and is read again.
  An absent key answers none. The site omits a field it has no value for, so only
  malformed input carries the null, and reading it as none would freeze a configured bound
  as none for the deal's life. The other readers in `site_declarations.py` freeze nothing
  and keep reading null as empty.

**The journal (refines D10).**

- `record_end`'s retry comparison ignores a controlling link the stored request gained
  since it was first recorded, so a pending request recorded again as first recorded, such
  as a site report replayed after its correction, stays idempotent rather than refused. A
  request first recorded with its link and retried without it is still refused.

**Registration (refines D13).**

- The capture rule both storefronts share is one kit function,
  `registration_funding_bound` in `market_deal_servicing.servicing`, with
  `UntrustedListing` for a listing with no trusted binding and a `ListingPoolBinding`
  protocol, over core's `read_listing_binding`, so the two domains record the bound by one
  rule.
- VM's payments registration at settle, `VmDealLifecycle.register`, builds its own
  delivery record, so it resolves the bound itself on its own connection, reading the pool
  only for a new record. The VM paths that register lazily — delivery admission, refund
  completion and a failed delivery's end — pass no reader and record the pool unresolved,
  which the next cycle freezes. A payments deal always registers through the lifecycle,
  with the reader, before its delivery is admitted, so only an Alkahest deal is first
  registered without one, and the rule never ends an Alkahest deal, which has no payment
  view. Threading the reader into the repository's admission was not worth that.
- VM's settle route answers a registration refused for want of a trusted binding as 409
  with the diagnosis, on first verification and on revalidating a stored receipt. A refund
  still lands for such a deal: the refund path records the payment without the
  registration, and refund completion journals no end for a deal it cannot register, which
  was never delivered or serviced.
- Bare metal's port is its `SQLiteClient`'s `pool_bound`, not the settlement
  composition's, because a bare-metal deal is first registered at acceptance, inside the
  acceptance transaction the database client owns. A deal with no trusted binding raises
  there and rolls back the servicing and settlement records of that transaction. It is
  unreachable in practice: opening a negotiation copies the listing's binding, and nothing
  deletes one.
- A listing created naming only a resource is bound to no pool and reads none. The VM
  lane's rate rows had listed their resources that way, so their deals first recorded no
  bound; a VM purchase whose pool states a bound now lists its resource under its pool.
  An operator meets the same rule, which the operator handbook's "Pool definitions"
  states.

**The terminal-settlement step (refines D4, D14).**

- The step takes a `prepare(conn, negotiation_id)` hook run in its recording transaction
  before the delivery record is read, because the VM storefront registers delivery lazily.
  VM's registers the deal there; bare metal registers at acceptance and passes none. A VM
  deal whose listing has no trusted binding stays unregistered, and the step's own refusal
  of an Agreement with no delivery record ends nothing.
- A record naming no obligation or no Agreement is refused with its diagnosis before a
  succeeded collection is taken as `collected` (implementation review 24, F2), so a
  malformed collected record is logged rather than passed silently.
- Bare metal's Alkahest servicing entry's own `terminal` also ended the lease, recording a
  second end classified `terms`, which "by no other route" refuses. It now ends nothing,
  and the lease end only it called is removed. `local_end` stays for the refund's
  `end_delivery`.

**What the lanes show (refines "Verification").**

- No route reads a classification, so what the rows show of it is bounded. The exhausted
  row's "nothing filed" would hold for an end classified lawful at once too, and its stop
  governs on time either way, so only the funded row's filing shows the end was pending;
  "classified exhaustion" rests on the buyer's read and the storefronts' application
  tests. The `none` row cannot tell `none` from a bound never captured, since both serve
  on; the two 900-second rows show the bound is captured. The bare-metal exhausted row
  cannot tell a bound captured at acceptance from one frozen on a later cycle.
- With the payment authority out of reach, the seller's list shows the recorded end as the
  deal's `deadline` with `payment_running` among its `ending` codes. The storefronts' test
  worlds list `repair_required` instead because their deals name a dispute authority the
  storefront holds no credential for, so those tests assert only the deadline.

**The operator handbook.** "Serving rate deals" has a subsection of its own, "A deal whose
funding no read confirms", beside "Leases the storefront has not delivered". An
obligation left `manual_required` is ended, where it must be, at the site, since the
storefront's interrupt route ends only a payments deal. The VM storefront reports no count
of such obligations, which the bare-metal storefront's system status does; that is tabled
as unowned in the change index.

## Open Questions

None.

## Design promotion record

Each `spec.md` named below is written by the archive from this change's deltas, which
merge into `deal-lifecycle`, `settlement-servicing`, `resource-pool-management` and
`test-compatibility`. The roadmap update (Goal 8: the open-gap row removed, the change
dropped from "Done when", and the current state stating the rule, the pool tag, the
terminal-settlement step and the lane rows) and the change index update (this row and
the Goal 8 campaign's graph) are closeout's roadmap and campaign index currency.
`docs/development/ARCHITECTURE.md` is unchanged: it describes end service at a level
this change does not alter.

| Accepted decision | Permanent location |
|---|---|
| D1 one rule in the kit, the site untouched | `openspec/specs/deal-lifecycle/spec.md#requirement-a-funded-instant-no-read-confirms-ends-delivery-at-its-pools-bound` and `#requirement-each-deals-servicing-steps-run-in-one-kit-owned-order`; `openspec/specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission`, "A funded instant no read confirms ends at its pool's bound"; `openspec/specs/deal-lifecycle/architecture.md#package-and-counterpart-boundaries`, "The kit owns each deal's servicing order"; `docs/operator-handbook.md#a-deal-whose-funding-no-read-confirms` |
| D2 nothing asked of the payments contract | `openspec/specs/deal-lifecycle/architecture.md#external-authorities` |
| D3 the rule always runs, only a pool states the bound | `openspec/specs/deal-lifecycle/spec.md#requirement-a-funded-instant-no-read-confirms-ends-delivery-at-its-pools-bound`; `openspec/specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission`; `openspec/specs/deal-lifecycle/architecture.md#current-limits` |
| D4 one path per mechanism, shared by both storefronts | `openspec/specs/deal-lifecycle/spec.md#requirement-terminal-settlement-reaches-end-service-through-one-step-in-both-compute-domains` and `#requirement-end-service-keeps-the-earliest-final-request`; `openspec/specs/deal-lifecycle/architecture.md#package-and-counterpart-boundaries`, "Terminal settlement reaches end service through one step"; `openspec/specs/settlement-servicing/architecture.md#servicing-lifecycle` |
| D5 the class is not an input | `openspec/specs/deal-lifecycle/architecture.md#parts-and-terms`, "The class never enters an end" |
| D6 a read before an end, three outcomes | `openspec/specs/deal-lifecycle/spec.md#requirement-a-funded-instant-no-read-confirms-ends-delivery-at-its-pools-bound`; `openspec/specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission` |
| D7 an instant, no money | `openspec/specs/settlement-servicing/spec.md#requirement-rate-observations-require-verified-authority-state`; `openspec/specs/settlement-servicing/architecture.md#charge-first-payment-settlement`, "A rate observation yields an instant, never a money figure" |
| D8 Goal 8 waits for this change | `docs/development/ROADMAP.md#goal-8--sell-compute-by-the-period-until-either-party-stops`: the gap row absorbed into the current state |
| D9 the pool's unconfirmed-funding bound | `openspec/specs/resource-pool-management/spec.md#requirement-a-pool-states-its-unconfirmed-funding-bound-or-none`; `openspec/specs/resource-pool-management/configuration.md#pool-definitions`; `openspec/specs/deal-lifecycle/spec.md#requirement-a-funded-instant-no-read-confirms-ends-delivery-at-its-pools-bound`; `docs/operator-handbook.md#pool-definitions` |
| D10 pending, resolved by the authority's later read | `openspec/specs/deal-lifecycle/spec.md#requirement-an-end-on-an-unconfirmed-funded-instant-resolves-on-the-authoritys-later-read` and `#requirement-pending-correction-resolves-in-the-same-journal`; `openspec/specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission` |
| D11 the storefront's clock, the stated instant | `openspec/specs/deal-lifecycle/spec.md#requirement-a-funded-instant-no-read-confirms-ends-delivery-at-its-pools-bound`; `openspec/specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission` |
| D12 the saved view's deadline, no port change | `openspec/specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission` |
| D13 the bound captured at first registration | `openspec/specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission`, "The bound is captured when a deal is first registered"; `openspec/specs/resource-pool-management/configuration.md#pool-definitions`; `docs/operator-handbook.md#pool-definitions` and `#what-the-upgrade-from-v030-changes` |
| D14 Alkahest's outcomes as a `terms` stop | `openspec/specs/deal-lifecycle/spec.md#requirement-terminal-settlement-reaches-end-service-through-one-step-in-both-compute-domains`; `openspec/specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission`, "A terminal settlement outcome is classified as a `terms` stop"; `openspec/specs/settlement-servicing/architecture.md#servicing-lifecycle`; `docs/operator-handbook.md#what-the-upgrade-from-v030-changes` |
| D15 a `terms` stop needs nothing more | No permanent destination: `deal-lifecycle`'s "Cause classification is owned by end service" already states it |
| "Verification", the lane rows | `openspec/specs/test-compatibility/spec.md#requirement-funds-running-out-with-the-payment-authority-out-of-reach-is-qualified-in-both-compute-lanes`; `docs/development/TESTING.md#the-canonical-compute-deal` |
| "Verification", the diagram | `openspec/specs/deal-lifecycle/diagrams/rate-deal-funding-unconfirmed.drawio` and `.svg`, cited in `openspec/specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission` |
| "Implementation notes" | The rule's and the capture's refinements in `openspec/specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission` and `#package-and-counterpart-boundaries`; what the lanes show in `docs/development/TESTING.md#the-canonical-compute-deal`; the listing binding and the handbook's subsection in `docs/operator-handbook.md#pool-definitions` and `#a-deal-whose-funding-no-read-confirms`; the VM storefront's missing count of `manual_required` obligations in `openspec/specs/deal-lifecycle/architecture.md#current-limits` and the change index's unowned table |
