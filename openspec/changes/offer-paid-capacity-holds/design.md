# Design: offer-paid-capacity-holds

## Context

**Where capacity becomes exclusive.** A storefront running its shipped configuration
reserves nothing when terms are accepted. A compute deal's capacity becomes exclusive
at its settlement placement, which delivery reserves and commits after the selected
mechanism's settlement is verified, and a placement that finds no capacity ends the
deal as the seller's failure before anything is dispatched (`negotiation-protocol`'s
"Acceptance holds no capacity under shipped configuration"). Two buyers can therefore
agree terms for the same capacity, and the one who loses learns of it after it has
funded.

**The acceptance hold.** Where an operator sets a positive
`capacity.hold_ttl_seconds`, the negotiation runtime asks the domain to hold when terms
are accepted, on every acceptance path, through one optional hook
(`kit/negotiation-runtime/src/market_negotiation_runtime/runtime.py`, `place_hold`).

| Storefront | The setting | What it holds |
|---|---|---|
| VM | `capacity.hold_ttl_seconds`, packaged at 0 with the reason beside it | The agreed shape over the Agreement's window, under the placement key `<negotiation_id>:hold`, for a deal on any mechanism, on a capacity-backed listing; for no longer than the pool's `max_reservation_hold_seconds`, where the pool states a valid one (`domains/vms/storefront/src/market_storefront/negotiation_runtime.py`, `_place_capacity_hold`) |
| API credits | The same key, packaged at 0 with no reason beside it | A quota hold under the same key form, for a deal on Arkhai payments alone, for the configured duration whatever the pool states (`domains/api/selling-arkhai-payments/src/arkhai_api_selling_arkhai_payments/stage.py`, `place_hold`) |
| Bare metal | None | Nothing: it composes no hold hook, and answers the delivery path's hold port with none (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/delivery_ports.py`) |

Four committed profiles set 900, two local and two lane profiles of the VM and
API-credit storefronts, each annotated as a development value.

The hold is the seller's act alone and costs the buyer nothing. A hold the VM storefront
cannot place is logged, and one the site does not grant is a stage event; the acceptance
stands in both cases, and the buyer is told of neither. The storefront records a placed
hold in its `capacity_holds` table, keyed by the negotiation, with the exact placement
it asked for. The compute delivery path commits a live hold for the Agreement's window,
or replays the hold's placement to prove it lapsed and then reserves under
`<negotiation_id>:settlement` (`compute-delivery`'s "A live acceptance hold is
adopted"). Nothing releases a hold when its negotiation ends without a deal; the site
lapses it at its expiry.

**The site's ledger.** A reservation row carries a claim, a window, a placement key, a
hold expiry and nothing commercial (`kit/site/src/market_site/db.py`,
`CapacityReservation`).

- A reserve is idempotent by its required placement key. An exact replay returns the
  recorded reservation in whatever state it has reached and a changed one is refused;
  the hold duration is not compared (`site-capacity`'s "Reserve replay is keyed by the
  deal's placement").
- The site stamps a hold's expiry once, at the reserve, as its own clock's reading
  plus the `ttl_seconds` the request carries, whatever that number is. A pool's
  `max_reservation_hold_seconds` is advisory metadata the caller may apply
  (`resource-pool-management`'s "Reservation hold and SLA preference validation"). A
  pool stating 0 caps the VM storefront's request to zero seconds, and the storefront
  still sends the reserve, for a hold that is due at once.
- Due holds are found by loading every uncommitted hold that carries an expiry and
  comparing instants in the application (`kit/site/src/market_site/ledger.py`,
  `_expire_stale_holds`). The pass runs ahead of the declaration and projection reads,
  probe, reserve, settlement-resource assignment and resize, and in the compute
  provisioning service's sweep, every 60 seconds by default. Commit and release do not
  run it, and commit does not look at a hold's expiry: a hold past its expiry that no
  pass has reached is committed. The API-credit service runs no sweep.
- A commit writes the window it is given and does not ask admission again.
- The ledger can replace a held reservation by another shape in one transaction
  (`site-capacity`'s "Reservation supersede and the release guard"). Nothing calls it:
  there is no site route, client method or storefront capacity effect for it, the
  replacement row carries no placement key, and it admits a reservation in the
  `unmanaged` state.
- The site reads a pool's facts through one port, which carries the pool's resolved
  delivery deadline (`kit/site/src/market_site/pool_facts.py`).

**A compute deal paid by the period.** On Arkhai payments a deal's money is a mandate
derived exactly from the accepted Agreement, whose `deal` field commits to that
Agreement's bytes (`kit/arkhai-payments/src/market_arkhai_payments/mandates.py`).

- The buyer re-derives the mandate and approves it; the seller does nothing for the
  deal until it has verified the payment authority's signed receipt
  (`settlement-servicing`'s "Arkhai payments settles charge-first from an agreement").
- A `rate` part reserves `reserveAhead` of periods at approval. Only the payee starts
  it. A part approved and never started earns nothing, and its reservations return at
  the authority when it stops (`settlement-servicing`'s "A rate mandate authorizes from
  the accepted rights", and "Rate stops consume authority-priced period treatment",
  scenario "A part never started").
- A part's stop entries are one per accepted early-termination entitlement and the
  dispute authority's. An option whose payer alone is entitled gives the seller no
  stop. A seller ends such a deal only by filing its own failure with the dispute
  authority (`deal-lifecycle`'s "A seller's exceptional end is a dispute filing"), and
  may `reverse` money it has earned that is still held.
- The payer's stop charges its started period in every recurring clause a storefront
  publishes
  (`kit/settlement-runtime/src/market_settlement_runtime/rate_publication.py`).
- A rate start requires the deal's activated-delivery evidence: a reservation, a
  fulfillment, the site's activation record and ready evidence
  (`deal-lifecycle`'s "Billing-start intent and evidence have one owner").
- The authority's signed snapshot states `fundedThrough`. `kit/deal-servicing` ends a
  deal's delivery on the authority's own stop, and otherwise at the bound its pool
  states past a paid-through instant no verified read confirms; it compares instants
  and computes no money (`deal-lifecycle`'s "A funded instant no read confirms ends
  delivery at its pool's bound").
- Each amount a part earns pays out no earlier than the part's end plus the option's
  dispute window, which is no shorter than the dispute authority's advertised minimum
  (`deal-lifecycle`'s "The dispute window sets the earliest payout").
- A deal with no `available` record by its option's delivery deadline is the seller's
  non-delivery, which the seller's servicing files (`deal-lifecycle`'s "Non-delivery is
  established at the delivery deadline").
- The VM and bare-metal roles compose this servicing. API-credit roles compose the
  authority list alone (`deal-lifecycle`'s "Lifecycle servicing is composed by the
  compute domains").
- A recurring option publishes only where the seller's
  `[Settlement.rate_servicing.<mechanism>]` declares the treatments it services; no
  packaged configuration declares any
  (`openspec/specs/settlement-configuration/configuration.md`).

Alkahest has no adapter for any of this. An Alkahest escrow is sized to a duration and
collected whole.

**What a listing publishes.** A settlement option states its price, its settlement and
its lifecycle terms (`deal-lifecycle`'s "A settlement option states price, settlement
and lifecycle").

- Both compute storefronts resolve a listing's settlement clauses through one order of
  five tiers: the storefront's override for the pool, the pool's hint for the model,
  the pool's hint for the whole pool, the storefront's configuration for the model, and
  its flat configuration
  (`kit/resource-pools-contracts/src/market_resource_pools_contracts/listing_terms.py`).
  A pool's operator can thus hint whole clauses, prices included, and the storefront
  decides what it publishes.
- One per-clause step derives each option for both domains (`ClausePublication` in
  `kit/settlement-runtime`).
- A clause term is published within its pool's ceiling in one case: an option's
  `delivery_deadline_seconds` is the clause's value, never above the value the pool
  resolves, and the pool's where the clause states none. The pool's tag has three
  forms: a number, `none`, or absent for its provider's default (`deal-lifecycle`'s
  "The delivery deadline is the availability term the clause sets within the site's
  ceiling"). The `unconfirmed_funding_seconds` tag is a number or `none`, and absent
  bounds nothing.
- The registry keeps the document a seller published, with the seller's signed request
  record, and a buyer checks what it negotiates against it. The filter specification
  closes the `pricing` object and each settlement option, leaves an option's
  `lifecycle` and the listing's top level open, and the lifecycle term model refuses a
  term it does not know (`core/registry/src/core_registry/filter-spec.yaml`;
  `kit/deal-lifecycle/src/market_deal_lifecycle/terms.py`).
- A compute option's class is read from its early-termination entitlements: neither
  party entitled is reserved, the payer alone is on-demand, both are spot.

**How a negotiation runs and ends.** A buyer's first request is its opening, which is
a signed proposal; no inquiry precedes it. An exact selection of an advertised option
that bargains no amount is accepted by the seller's default policy on the opening, once
its guards pass. A later round may
revise the capacity shape (`negotiation-protocol`'s "A round may revise the capacity
shape"). A thread becomes terminal in several places, with no one writer:

| The thread ends because | Written by |
|---|---|
| The buyer exits | The runtime (`kit/negotiation-runtime`) |
| The seller exits or rejects a round | The runtime |
| The seller rejects the opening | Nothing: no thread is kept |
| Terms are accepted | The runtime, as success |
| The thread is quiet past its policy's timeout | The watchdog, through the repository, whatever the thread's state has become (`kit/storefront/src/market_storefront_kit/negotiation_watchdog.py`; `core/storefront/src/core_storefront/sqlite_client.py`, `update_negotiation_thread_terminal`) |
| A listing's other threads are cancelled in favour of one | The repository, as superseded |

The watchdog is given a repository and nothing else. It reads the stale threads and
then writes each terminal with no condition on what it read, so an acceptance recorded
between the read and the write is overwritten.

**The authorities.** The payment authority owns money. The dispute authority rules a
`delivery_end` claim over the exact Agreement a mandate commits to; a claim the payee
filed or signed is ruled mechanically, and any other is an operator's to rule
(`deal-lifecycle`'s "Mechanical claims require payee agreement and guards"). The
contract vendored for it projects an Agreement's settlement, start and duration and
ignores its other fields
(`kit/arkhai-mediation/src/market_arkhai_mediation/contract_data/mediation.schema.json`,
`AgreementProjection`).

**Three things are called a hold.** The payments contract calls a part's `hold` how
long its money stays reversible, a case hold extends that for an open case, and the
site holds capacity. D11 names them apart.

**What a release carries.** `marketplace-v0.4.0`, the newest release tag, carries
`capacity.hold_ttl_seconds` at 0 in the VM and API-credit storefronts, the
`max_reservation_hold_seconds` pool tag, the recurring clause and the rate adapter.

**One part of this design may be cut.** Following a change of shape while a hold stands
(Q10) can be built in a later round or recorded as a gap, and the rest holds without
it.

## Decisions

### D1 — A paid capacity hold is a per-period deal on the payments lifecycle

A seller offers a capacity hold as something a buyer buys. The buyer accepts a hold
Agreement and approves the mandate derived from it. The seller verifies the payment
authority's signed receipt and only then reserves at its site. The payment authority
charges held time on its own clock and returns what is not earned. The buyer stops at
the payment authority alone, with nothing asked of the seller. The lease's settlement
adopts the held reservation.

Every step is one a compute deal paid by the period already takes: the mandate is
derived from the Agreement, the receipt gates the protected effect, the charge is a
`rate` part's, the end is the one calculation that ends a deal from what it has funded,
and the seller's failure is a `delivery_end` filing. The hold adds no second way to
charge, to verify funds, to return a remainder or to end for want of funds.

Two things follow.

- A hold is charged only under a mandate its buyer approved
  (`settlement-servicing`'s "The buyer approves only a mandate it has checked"). A
  seller cannot charge for a hold a buyer did not buy.
- A hold is funded before it exists. A seller holding for a buyer who has not paid is
  the unpaid acceptance hold, whose fate is Q11.

Rejected:

- A charge of the hold's own: a burn rate on the reservation, an obligation generated
  from a rate and a funded duration, a remainder computed and returned by the seller.
  It duplicates what the payment authority does for a rate part, and no mechanism
  offers it: Alkahest cannot collect part of an escrow, and Arkhai payments constructs
  no obligation (`settlement-servicing`'s "Mechanism-neutral plan carrier").
- Not charging, and limiting who may hold. A limit per identity is met by minting
  identities, and it stops a buyer from holding what it would pay for.
- A hold part inside the lease's own mandate. The lease's Agreement does not exist
  while the buyer is still negotiating, and a buyer on a released client refuses a
  mandate carrying a part it does not derive.

### D2 — One change carries the hold from its offer to its release

This change owns the paid hold whole: what places it, the window it claims, what its
buyer is told, how it ends and is released, how the site lapses it, and what becomes of
the unpaid acceptance hold and its setting. It is Goal 5's work: the goal's value is
that exclusivity before payment is compensated, and a charge with no hold to bill
delivers none of it.

Rejected: a change that charges the acceptance hold where it is placed today, and a
second that moves it into the negotiation. A hold funded before it exists cannot be
funded by the lease's own payment, since once that payment is verified delivery
reserves and commits at once. So the first change would bill the seconds between a
hold's approval and the lease's, for the price of a second approval on every purchase.

### D3 — A capacity hold exists only where terms state one

No hold default is restored, and nothing ships disabled to be enabled later. The owner's
words settle what a statement means:

> An omission of a capacity hold statement on a listing implies there is no guarantee
> of a hold policy on a listing. A site can commit to no capacity hold without omission
> and can commit to a capacity hold by including one.

A hold statement therefore has three forms.

| Form | What it commits to |
|---|---|
| Stated terms | A hold a buyer can buy on those terms |
| An explicit none | No hold: nobody holds this capacity before a deal's settlement |
| Omitted | Nothing either way |

A seller whose terms state nothing keeps the behaviour a release carries. The storefront
makes the promise to the buyer; the most a site contributes is a ceiling and a default.
Which level carries which statement, and how a pool's and a seller's compose, is Q2.

Rejected:

- A hold rate that defaults to the lease rate where none is stated. Omission would
  commit a seller who said nothing
  (`docs/guidance/engineering/adversarial-design.md`, "Omission states no
  commitment").
- A non-zero `capacity.hold_ttl_seconds` default. It is a storefront-wide static
  setting for a policy that varies by pool, and it would begin holding for every
  seller on upgrade.
- Shipping the paid hold disabled behind a switch. A switch shipped off is a second
  product state to qualify.

### D4 — Only an option settled through Arkhai payments states hold terms

Hold terms are stated for a mechanism that has a lifecycle adapter, which is Arkhai
payments alone. A listing whose options settle through Alkahest states no hold terms
and behaves as it does today.

Rejected: a hold on Alkahest as a run of interval escrows, one chain write each, or
behind a specialized arbiter that does not exist. A term that needs a lifecycle adapter
is published only where the mechanism has one (`deal-lifecycle`'s "An option without a
lifecycle adapter makes no delivery promise").

### D5 — The site's reservation carries no price

The site is told a claim, a window and how long to hold. Its reservation carries no
rate, amount, asset or payment reference, and no site operation is charged: a probe, a
projection read and a reserve cost what they cost today. The hold's price and its
payment are the storefront's and the payment authority's records.

It follows from `docs/development/ARCHITECTURE.md`, "Authority boundaries": the site
never sees commercial terms. It also follows from `site-capacity`'s "Reservation
supersede and the release guard", under which a resize is one transaction of the site's
own and is composed into no caller's.

Rejected:

- A burn rate and a funded bound on the reservation row. They would make the site a
  party to the price.
- Repricing inside the supersede's transaction. The storefront and the site are
  separate services, and the new price is a new mandate the buyer approves (Q10).

### D6 — The storefront computes no money for a hold

A hold ends when its funding does, by the calculation that ends any payments deal: the
storefront compares the paid-through instant of a verified read with its own clock. It
derives no duration from an amount and a price, journals no balance and computes no
remainder.

It follows from `settlement-servicing`'s "Rate observations require verified authority
state" and "Payment settlement is retryable and idempotent", and from
`deal-lifecycle`'s "A funded instant no read confirms ends delivery at its pool's
bound".

Rejected: a maximum hold duration derived from committed funds divided by a rate. It
makes the storefront a second ledger that can disagree with the first.

### D7 — A listing with no capacity behind it states no hold terms

An unbacked listing has nothing to reserve: its backing answers a hold request by
placing none
(`kit/resource-pools-contracts/src/market_resource_pools_contracts/backing.py`,
`place_hold`). Such a listing publishes no hold terms, a hold deal opened on it is
refused before any Agreement is issued, and nothing is charged.

It follows from `storefront-publication`'s "A listing's origin site is not its
admission authority" and from `negotiation-protocol`'s "Acceptance holds no capacity
under shipped configuration", which admits a hold on a capacity-backed listing alone.

Rejected: selling a hold that reserves nothing. The buyer would pay for exclusion
nobody provides.

### D8 — The hold is the compute family's, and API credits is not in it

A paid hold is placed, adopted and released once, in the compute family's code behind
the compute delivery path's ports, and a VM listing and a bare-metal listing behave
alike. Bare metal needs it most: one listing is one machine, so two buyers always
contend for all of it.

API credits has no paid hold. Its roles compose no deal servicing, so nothing there
starts, watches or ends a rate deal (`deal-lifecycle`'s "Lifecycle servicing is
composed by the compute domains"), and quota is not a shape a buyer negotiates.

It follows from `docs/guidance/repository/family-kits.md`, "Sibling domains behave
alike".

Rejected:

- A VM-only hold. It would be written again for bare metal and removed again when the
  two storefronts become one program.
- A paid quota hold. It needs API credits to compose the servicing halves first, which
  is no part of making exclusivity compensated.

### D9 — The watchdog marks a thread abandoned only if it is still open

The watchdog's terminal write is conditioned on the thread still being open, and a
write that finds it closed changes nothing.

It follows from `docs/guidance/engineering/adversarial-design.md`, "A write is
conditioned on the state it read". It is fixed here because this change is what makes
it costly: where a thread's end releases capacity, an acceptance overwritten as
abandoned would release the capacity of a deal just agreed.

Rejected: leaving the write as it is and having whatever releases a hold read the
thread again. The thread's record would still be wrong.

### D10 — No change gates this one

Nothing here needs what another open change lands. Reserve replay by placement key,
adoption of a live hold, the rate adapter, the servicing cycle and the retained
publication are all on the development branch. The feasibility probe, the seller-chosen
payout hold and the unification of the compute storefronts are related and are met by
reverifying whichever lands second.

Rejected: a dependency on indexing due holds or on retention. Neither is something a
paid hold calls; the index is this change's (Q12) and retention is an unowned row.

### D11 — A capacity hold, its terms and its deal each have one name

| Term | Meaning |
|---|---|
| Capacity hold | A reservation at a site that excludes other buyers and is not yet committed to a lease |
| Hold terms | What a seller states for a capacity hold a buyer can buy: its price and its limits |
| Hold deal, hold Agreement | The purchase of a capacity hold and the Agreement it is made under |
| Payout hold | How long a payments part's money stays reversible; the payments contract's `hold` |
| Case hold | The extension of a payout hold while a case is open |

A bare "hold" is never written for money. The terms are added to
`docs/development/ARCHITECTURE.md`, "Shared vocabulary and identities", with the first
change that uses them.

It follows from `docs/guidance/engineering/terms.md`, "One home per term".

Rejected: "billable reservation" for the capacity hold. The reservation carries no
bill (D5).

### D12 — Nothing here needs a real host or a GPU

Nothing touches the Ansible layer, an executor, or how an adapter runs one. The change
is proven at the ledger, through each compute storefront's application, and in both
compute lanes against the payments and mediation doubles on mock provisioning. A live
observation of the hosted authorities runs on mock provisioning too.

## Open Questions

Each is decided in this change's design session.

One example runs through them.

> Listing L offers a VM of 8 vCPU and 32 GiB at 1.20 USD an hour, on demand, and its
> seller is available until 2027-06-30. L states hold terms: 0.10 USD for each
> five-minute period, two periods reserved ahead, at most one hour. The site has room
> for one such VM. Buyers A and B both want it.

### Q1 — What places a capacity hold

A capacity hold is a deal its buyer buys (D1). What is open is where in a buyer's
dealings with a seller the purchase happens. Four facts bound the answer.

- A mandate is derived from an Agreement at acceptance, so a hold has an Agreement of
  its own.
- An exact selection of an option that bargains no amount is accepted or refused on
  the opening.
- The runtime asks a domain to hold in one place, when terms are accepted, and that
  act is the seller's alone.
- The delivery path adopts the hold recorded for the lease's own negotiation
  (`domains/compute/delivery/src/compute_delivery/ports.py`, `accepted_hold`).

Alternatives:

- (a) **Bought outright on the listing.** A buyer opens on the listing's hold terms
  with an exact selection, the seller accepts on the opening, the buyer approves, and
  the seller verifies and reserves. The hold deal has a negotiation identity of its
  own. A lease negotiation, opened before or after, names the hold deal it wants
  adopted. A buyer may hold with no lease negotiation open.
- (b) **A step in the lease thread.** A buyer's round asks for the hold, naming the
  published hold terms. The seller's signed answer carries the hold Agreement, the
  buyer approves its mandate, and the buyer's next request carries the receipt. The
  seller verifies, reserves, and names the reservation in its answer. An opening may
  ask in advance, "hold if you counter".
- (c) **Both.**

Example. Under (a), A buys a hold on L at 12:00 and opens a lease negotiation that names
it. A and the seller exchange three rounds and agree at 12:11, and the lease's
settlement adopts A's reservation. B's opening at 12:04 is refused, the capacity being
unavailable. Under (b), A's opening at 12:00 asks for the hold, the seller's answer
carries the hold Agreement, and A's second request carries the receipt.

Recommended: (a).

- It sends a hold down the path every deal takes: an exact selection, a mandate, a
  receipt, a retry identity, and the records each side keeps. (b) adds a second place
  where an Agreement is issued and a receipt is carried, in message forms only a hold
  uses. (c) is two mechanisms for one concern.
- A buyer in the middle of a negotiation loses nothing: buying a hold is one more
  request to the same storefront, at any time.
- It removes the judgement a seller-placed hold needs, of which counter-offer is in
  earnest.
- A whole-machine listing gets its whole value from it with no round at all.

(b) is the better answer if one thread is to be everything a buyer sees.

Settled with it, whichever is chosen:

- **How a lease names its hold deal**, and what the seller checks when it does. At the
  least: the hold deal's buyer is the thread's buyer, its listing is the thread's
  listing, the hold stands, and the lease's shape and window are the held ones (Q3,
  Q10).
- **A thread that names a hold is judged against its hold.** The seller's feasibility
  check and any probe would count the thread's own reservation against it. A round
  that keeps the held shape is feasible because it is held.
- **What the storefront's hold record gains**: the hold deal it belongs to, in place
  of the lease's negotiation alone.

### Q2 — Where the hold statement lives, and how the site's and the seller's compose

D3 gives a statement three forms and leaves its place open. The owner's first sentence
speaks of a listing and the second of a site. Three things are decided together: where
a seller's statement is published, what a pool states, and what a listing publishes
when the two differ.

**The seller's statement.** It reaches a listing through the five clause tiers, so a
pool's operator can hint it and the storefront decides. Where it sits in the published
document:

- (a) **A term of a lease option**, in its `lifecycle`: this option's capacity can be
  held on these terms. A buyer on a released client refuses an option whose lifecycle
  carries a term it does not know, so every lease option that states a hold is lost to
  such buyers.
- (b) **An option of its own** among `settlement_options`, marked as a hold. A released
  registry admits it. A buyer on a released client must not be able to select it
  believing it a lease, which depends on where the mark sits and on what that client
  does with it.
- (c) **A statement of the listing**, beside its options, whose stated form carries an
  option in the shape `settlement_options` entries have. The listing's top level is
  open in the filter specification, so a released registry keeps it and a released
  buyer does not read it. An explicit none is naturally the listing's: it says nobody
  holds this capacity ahead of a settlement.

**The pool's statement.**

- (i) **The released tag carries it.** `max_reservation_hold_seconds` as a positive
  number is the longest hold the site admits on the pool; 0 is the explicit none, and
  the site refuses a hold there; absent states nothing, and the site admits what it is
  sent, as today. The tag keeps its released form.
- (ii) **A tag in the newer form**, a number or `none`, beside a staged retirement of
  the released one.
- (iii) **The pool states nothing binding.** The tag stays advisory metadata a caller
  may apply.

Under (i) and (ii) the site enforces its own statement: the pool's value reaches the
ledger through the pool facts port, as the delivery deadline does, and a reserve asking
for a longer hold is refused or capped. Under (iii) the VM storefront alone applies it.

**How they compose**, as recommended:

| The pool states | The seller's terms state | The listing publishes | The site |
|---|---|---|---|
| Nothing | Nothing | Nothing | Admits what it is sent |
| Nothing | Hold terms, at most M | Hold terms, at most M | Admits what it is sent |
| Nothing | None | None | Is asked for no hold |
| At most N | Nothing | Nothing | Refuses a hold longer than N |
| At most N | Hold terms, at most M | Hold terms, at most the lesser of M and N, a lowered value reported | Refuses a hold longer than N |
| At most N | None | None | Is asked for no hold |
| None | Nothing | None | Refuses every hold |
| None | Hold terms | None, and the unpublished terms reported | Refuses every hold |
| None | None | None | Refuses every hold |

Three choices inside the table are open:

- **A pool states none and the seller states nothing.** The listing publishes none, as
  drawn, since the commitment is real and the site enforces it; or it publishes
  nothing, since the seller made no statement.
- **A pool's default terms.** A pool that wants its listings to offer a hold hints the
  clause through the pricing tiers, as it hints any clause. No tag of its own states a
  price.
- **Refuse or cap** a reserve that asks for longer than the pool admits. A paid hold's
  buyer bought a stated maximum, so a silent cap would leave it paying for a hold that
  lapsed early; a refusal tells the storefront at once. A released API-credit
  storefront sends its configured duration whatever the pool states, and whether its
  acceptance survives a refused hold, as the VM storefront's does, is read before
  this is decided.

Example. The pool behind L states `max_reservation_hold_seconds = 1800`, and the
seller's clause for L states the example's terms with a maximum of one hour. L publishes
hold terms with a maximum of thirty minutes, and the storefront's derivation log reports
the lowered value. A second pool states 0, and its listings publish an explicit none
whatever the seller's clause says.

Recommended: (c) for the seller's statement, (i) for the pool's, the table as drawn, and
refusal.

- (c) is the one place that keeps every released buyer and registry working and gives
  an explicit none a natural home.
- (i) adds no tag and changes no released value's meaning: a pool stating 0 already
  asks for a hold of no length.
- The table has the storefront promise and the site bound, and a pool or a seller
  stating nothing keeps released behaviour.

(ii) is the better answer if the pool's tags are to read alike.

To read before this is decided: what a released buyer's listing parser does with a
top-level key it does not know, and with an option it cannot classify.

### Q3 — The window a capacity hold claims

The site admits a reservation over a window: a reserve carries a start and a duration,
and held quantity is summed over the reservations that overlap it. A lease's start and
horizon are fixed when its terms are accepted. A hold bought before then has no agreed
window to claim. Three facts bound the answer.

- A commit writes the window it is given and does not ask admission again. A lease
  committed over a wider window than its hold claimed is admitted nowhere.
- A reserve repeated under one placement key with another window is refused.
- An on-demand lease's default horizon is the lesser of the listing's maximum duration
  and what remains of the seller's availability (`negotiation-protocol`'s "Compute
  horizons bind both seller bounds"), which can be years, and which the change index
  tables as an unowned row.

Alternatives:

- (a) **The window the buyer names in the hold Agreement**, a start and a horizon,
  defaulting to what the listing's default lease would resolve to at that instant. A
  lease adopts the hold only where its agreed window lies inside the held one.
- (b) **No window.** The hold counts against every window.
- (c) **The hold's own paid span**, from the reserve to the hold's maximum.
- (d) **The window the lease thread's current terms resolve to**, superseded each time
  they move. It is possible only under Q1 (b).

Example. A buys a hold on L at 12:00 and names no window. Under (a) and (b) the hold
takes the capacity from every other buyer out to 2027-06-30, the window A's on-demand
lease would claim, for 0.10 USD each five minutes. Under (c) the hold claims 12:00 to
13:00, and a reservation for a deal starting next week is admitted beside it; A's
lease, agreed at 12:11, then claims out to 2027-06-30, most of which was never held,
and its commit is not checked against next week's deal.

Recommended: (a).

- It asks admission the question the lease's commit relies on.
- It makes the claimed window a term the buyer signed, which a seller cannot widen or
  narrow by inference.
- (b) is (a) with the widest window forced on every hold. (c) holds something other
  than what the buyer is negotiating for and leaves the commit unadmitted.

Its cost is the on-demand case: a five-minute hold reaches as far as the lease does.
That is no worse for each deal than an on-demand lease is today, and it is cheaper to
cause. Whether a hold's price grows with the window it claims is Q4's, and the change
index's unowned row on the default horizon stops being harmless once a hold can claim
that horizon for one period's price.

### Q4 — The first shape of the hold's price

Hold terms are a seller-chosen term, so their shapes are an open set: the first is
built, and a later one adds a case and edits none. The first shape is a rate, since
D1 charges a hold as a `rate` part. A recurring clause already states a rate, a period,
a reserve-ahead, each party's notice and the treatment of a cut period. What is open is
what a hold's clause fixes and what it leaves to the seller.

- **The period and the reserve-ahead.** They are the exposure: a buyer can lose one
  period's price to a seller that does not keep the hold, and a seller can serve
  unpaid for no longer than the reserve-ahead covers. A shorter period buys less
  exposure with more calls on the payment authority.
- **The buyer's stop.** Every recurring clause a storefront publishes has the payer's
  stop charge its started period, which makes one period the least a hold costs. The
  other treatments are `prorated`, which charges the seconds held, and `returned`,
  under which a buyer who stops just short of each boundary and buys again holds for
  nothing.
- **Who may stop.** With the payer alone entitled a hold reads as on-demand, and the
  seller ends it only by filing its own failure. A seller entitled to stop on notice
  sells a hold it may withdraw, which reads as spot.
- **The maximum.** The hold Agreement's duration, which is the rate part's end and the
  longest the site is asked to hold (Q7). A recurring option's horizon is never
  shorter than its approval window, its delivery deadline and one period together
  (`negotiation-protocol`'s "Compute horizons bind both seller bounds"), which is the
  shortest hold a seller can offer.
- **The price beside the lease's.** A hold priced below the lease is a discount on
  excluding others: the gap is what an actor saves by holding and never leasing.
- **The price and the window.** Whether a hold that claims a longer window (Q3) costs
  more.
- **The price and the shape.** A listing may price its lease by shape: per-family
  rates composed for the shape agreed, with a negotiated multiplier
  (`storefront-publication`'s "Shape-resolvable commercial rates";
  `negotiation-protocol`'s "Rate-multiplier negotiation"). A hold's rate is either
  stated in that form and composed for the held shape by the step that composes the
  lease's, with no multiplier since a hold's price is not bargained, or it is one
  amount for the listing whatever shape is held. Under the first a larger hold costs
  more with no rule of its own.
- **A seller's penalty.** An on-demand clause that states none carries a
  premature-stop penalty of 24 periods' price, which the dispute authority takes from
  held earnings when the seller files its own failure.
- **The payout.** A hold's earnings pay out no earlier than its end plus the option's
  dispute window.

Alternatives for the first shape:

- (a) **The recurring clause as it stands, marked as a hold, with a maximum.** The
  seller chooses the rate, the period, the reserve-ahead and the maximum; the payer's
  stop charges its started period; the payer alone is entitled; the penalty is the
  clause's or the default.
- (b) **As (a), and publication refuses a hold rate below the listing's lease rate**
  for the same shape and period.
- (c) **A fixed shape**: the lease's own rate and period, with the seller choosing
  only the maximum.

Example. L's terms under (a): 0.10 USD each five minutes, 600 seconds reserved ahead,
at most 3600 seconds. A's hold starts at 12:00:10 and A stops it at 12:11:00. Three
periods have started, and A is charged 0.30 USD; the rest of what was reserved returns
at the payment authority.

Recommended: (a), with a shape-priced listing's hold rate composed for the held shape,
and with the seller quickstart saying that a hold priced below the lease discounts
exclusion by the difference. A flat fee, a price that grows with the window and a
seller's notice are later shapes.

(b) is the better answer if a discounted hold is to be ruled out and not only
explained.

### Q5 — The buyer's funding step, and what the buyer is told and keeps

Under D1 a buyer holds two records with no new work: the seller-signed hold Agreement
and the payment authority's signed receipt. Neither says the capacity was reserved. The
site's routes admit the seller's roles, so the buyer cannot read the reservation, and
site and storefront are one business.

Alternatives:

- (a) **The seller states the reservation.** After reserving, the seller's signed
  answer names the hold Agreement's digest, the reservation, its claim and window, the
  instant the site recorded for the reserve, and the instant the hold ends if nothing
  ends it sooner. The hold deal's status read returns the same statement, so a buyer
  whose answer was lost reads it. A hold that cannot be reserved is answered with a
  refusal reason of its own.
- (b) **Status only.** The buyer polls the hold deal as it polls any deal's delivery.
- (c) **Nothing more** than the Agreement and the receipt.

Recommended: (a). It is the one record that says what the buyer is paying for, and the
one a later claim that the hold was not kept could contradict. The seller's signed
claim that a hold ended, which the buyer files to recover its charge, is Q8 (e).

Settled with it:

- **The buyer pays before the seller reserves.** The seller can judge whether there is
  room before it accepts a hold Agreement, as it judges any opening, and a judgement
  is not a reservation. So A and B can both approve, and one is refused. Q8 states
  what the refused buyer is owed.
- **What another buyer is told.** B's round is refused as any round is when capacity is
  unavailable. Recommended: the same reason, with no word that a hold exists or whose
  it is. How soon a hold reaches the seller's own judgement of a round, which reads
  projections, is read before this is decided.
- **The buyer's command.** A buyer buys a hold, reads it and stops it through the
  buyer commands that buy, read and stop a deal paid by the period.

### Q6 — When the charge starts, and whose clock measures it

The payment authority charges by periods on its own clock, from the payee's start of
the part. The site records a reservation's instants on its own clock. The two never
agree exactly, and there is a gap at each end: between the approval and the reserve,
and between a stop and the release.

What starts the charge:

- (a) **The seller starts the part after it has reserved.** A part approved and never
  started earns nothing. The start carries evidence of the reservation: its identity,
  the site's recorded instant and its expiry.
- (b) **The reserve stands as the hold's activation**, and the start carries the
  activated-delivery evidence every rate start carries, with the reservation's record
  in the place of the site's activation record.

Both change what a rate start requires for a hold deal, which today is a fulfillment,
an activation and ready evidence. Under (a) the evidence is a second form; under (b)
it is one form read two ways.

How long the seller has to reserve:

- (c) **The hold option's delivery deadline.** A hold with no reservation recorded by
  then is the seller's non-delivery, filed as any deal's is, and the buyer's default
  refusal of a compute option with no deadline applies to a hold.
- (d) **No deadline.** The buyer's own stop is its protection.

Example. A approves at 12:00:00. The seller verifies the receipt at 12:00:04, reserves
at 12:00:06 and starts the part at 12:00:10, which the payment authority records as the
part's start. With a deadline of 60 seconds, a seller that has not reserved by 12:01:00
has failed to deliver.

Recommended: (a) with (c). The buyer is charged from an instant that follows the
reserve, on the payment authority's count and never the seller's. The site's instants
are evidence. At the other end, capacity held between a stop's effect and the seller's
release is the seller's cost, bounded by how often it reads.

### Q7 — How the site's expiry follows the hold's funding

The site fixes a hold's expiry once, at the reserve, and a replay does not move it. A
rate part's funding advances as the buyer's balance is topped up, and ends at a stop or
when the money runs out.

Alternatives:

- (a) **The expiry is the hold's maximum.** The reserve asks the site to hold until
  the hold Agreement's end. The storefront releases earlier, when the buyer stops or
  the funding ends. A storefront that is down leaves the capacity held, unpaid, until
  that end at the latest, and the seller bears its own outage.
- (b) **The expiry is the paid-through instant, and the storefront extends it** as
  funding advances. It needs an operation that moves a recorded expiry, which the
  ledger does not have, and it ends a hold the buyer is paying for when the storefront
  stops.
- (c) **A short expiry the storefront renews.** It is (b) with a fixed step.

Recommended: (a). The same choice was made for a running lease, where a deadline the
storefront renews was not taken because it harms a paying buyer for the seller's
failure. The site is the backstop: it lapses the hold on its own clock, so a stopped
storefront never holds capacity past what was bought.

With it, the seller's exposure when a hold stops being paid is the exposure of any
payments deal, and is bounded the same way: by the reserve-ahead, by how often the
storefront reads, and by the pool's `unconfirmed_funding_seconds` where the payment
authority cannot be read (D6). A hold deal's pool bound is captured as a lease's is.

### Q8 — What a buyer is owed when the seller does not keep the hold

A seller is paid while a hold lasts, and the one record that a reservation stood is its
own site's. Goal 5 is complete only when "a buyer charged for a hold the seller did not
keep recovers the charge by an act of its own", shown in a lane on every pipeline run.
The second case below is the one that criterion measures. Four cases need an outcome
stated in advance.

**The seller cannot reserve after the buyer approved.** A and B both approve, and one
reserve is refused.

- (a) **The refused buyer's money returns and nothing more.** The part was never
  started, so nothing was earned and nothing was charged. The seller ends the deal as
  its own failure before delivery and files it, as it does for a lease whose
  settlement placement finds no capacity; the dispute authority stops the part and the
  reservations return. The buyer can also stop alone, and its stop returns everything
  it reserved. The race this goal set out to close is moved, from after a lease is
  funded to after a hold's first reservation of funds, and made small. It is not
  removed.
- (b) **The refused buyer is compensated.** It needs money the seller put up, which is
  the second gate below.

**The seller takes the money and does not hold**: it starts the part without
reserving, releases early, gives the capacity to another, or refuses the adoption.

What can move a charge back is fixed by the payments mandate. Money a part has earned
stays held until the part's end plus the option's dispute window, and while it is held
the payee and the dispute authority can reverse it and nobody else can. At the payment
authority the buyer approves and stops. So a buyer recovers a charge already earned
through the seller's own reverse or through a ruling. The dispute authority rules the
first delivery-end claim on an Agreement without a person where the payee filed it or
signed it, and otherwise an operator rules it
(`kit/arkhai-mediation/src/market_arkhai_mediation/contract_data/mediation.schema.json`,
`DeliveryEndAutomaticRuling`, `RulingBasis`).

What each act of the buyer's own recovers:

| The buyer's act | Recovers | Does not recover |
|---|---|---|
| Stops a part the seller never started | Everything it reserved; nothing was charged | Nothing is left to recover. A seller that starts the part without reserving is not this case: the payment authority does not check a start's evidence |
| Stops a part the seller started | What was reserved ahead and not yet earned, and every later period | The periods already earned and, under the clause's treatment, the period it stopped in |
| Files a delivery-end claim the seller signed | What the dispute authority returns for the time after the claim's instant, by a ruling no person makes, while the earnings are held | A charge already paid out after the dispute window. Nothing where the seller signed no claim |
| Files a claim the seller did not sign, with the seller's statement of the reservation and what contradicts it | The same, if an operator rules for it | Nothing until an operator rules, and the case stays open if none does |

The site's signed record that a reservation ended is evidence in the last two rows. It
is not the payee's signature: a concurrence is signed by the Agreement's seller
(`deal-lifecycle`'s "Concurrence binds the exact Agreement and claim").

Alternatives, each marked by whether it meets the goal's criterion:

- (c) **No ruling; the loss is kept small.** The buyer can lose the periods it was
  charged and no more, and its only act is its stop. It leaves the criterion unmet: a
  stop recovers no charge.
- (d) **The seller's own filing.** A seller that knows it failed files its failure,
  and the dispute authority returns what the hold did not serve and takes the option's
  premature-stop penalty from held earnings. This is what a seller's storefront does
  with no new work. It leaves the criterion unmet alone: the act is the seller's, and
  a buyer whose seller's filing never arrives has nothing to do.
- (e) **The buyer files a claim the seller signed.** Wherever the storefront tells the
  buyer that a hold it charged for does not stand, its signed answer embeds the
  delivery-end claim it would file, signed as the hold Agreement's seller: in its
  refusal to adopt the hold at the lease's settlement, and in the hold deal's status
  read once its records show the hold ended before its part did. The buyer keeps the
  claim and files it, and the dispute authority rules it on the payee's signature. It
  is the form a buyer's surrender receipt already takes (`deal-lifecycle`'s "Receipts
  embed reusable signed claims"), and it needs nothing the vendored mediation contract
  lacks. It meets the criterion wherever the seller signed, which a seller running the
  storefront as shipped always does, and it can be shown in a lane. It does not reach
  a seller that withholds its signature or says the hold stands.
- (f) **The buyer files a claim the seller did not sign.** The seller's signed
  statement of the reservation (Q5), set beside its later signed answer to another
  buyer for the same capacity, or beside a settlement it never answers, is what the
  buyer brings. An operator rules it. It meets the criterion against any seller, and
  it waits on the first gate below.

**The seller draws out a negotiation to be paid for the hold.** It answers only inside
the buyer's requests, so it cannot keep a thread open alone; it can counter where it
would have accepted, or answer slowly.

- (g) **Nothing but the buyer's own stop.** The exposure is the period and the
  maximum.
- (h) **Held time is credited against the lease** when the negotiation ends in one.

**The lease adopts the hold and delivery then fails as the seller's failure.** The
lease is remedied as any lease is. Whether the hold's charges return too is the owner's
to say: the buyer paid to be sure of capacity it did not get, and the capacity was in
fact held.

Recommended:

- (a) for the refused buyer.
- (c) with (d) and the records of Q5 (a) as far as the first buildable round goes, and
  (e) in a round of its own. The change is not complete until (e) has landed and its
  lane row runs: until then a buyer recovers no charge by its own act.
- (g) for a drawn-out negotiation.
- The hold's charges returned in the last case, by the seller's `reverse` of what is
  still held.

One reading is the owner's to give. The criterion names "a hold the seller did not
keep" and no kind of seller. (e) meets it for a seller that signs the end of its own
hold. Against a seller that signs nothing, the buyer is where (c) leaves it, and only
(f) recovers the charge. If the criterion covers that seller, the ruling (f) needs is
what blocks the goal, and this change completes everything up to it.

Two capabilities an authority does not offer, each stated in the roadmap where an
answer needs it:

- **A ruling, without the seller's signature, that a hold was not kept.** (f) needs
  the dispute authority to rule a buyer's contested delivery-end claim on a hold
  Agreement. Nothing rules such a claim without a person (`deal-lifecycle`'s
  "Mechanical claims require payee agreement and guards"), and an unanswered case
  stays open.
- **A part the seller funds.** (b), and any penalty beyond held earnings, need one. A
  mandate names one payer (`kit/arkhai-payments/schema/payments.schema.json`,
  `Mandate`), and `settlement-servicing`'s "Mandate holds and approval follow the
  option's timing" refuses a hosted option's `bond` until payments can hold a
  seller-funded part. The goal's criterion does not need it.

### Q9 — How a hold ends, and how its release is made certain

A capacity hold ends in these ways:

- The lease's settlement adopts it.
- The buyer stops its part at the payment authority.
- Its maximum passes.
- Its funding ends.
- The seller fails and files.
- A lease negotiation that names it ends without agreement, if the design says that
  ends it.

Three things are decided.

**What carries out the release.**

- (a) **A release hook** the runtime calls at each terminal write.
- (b) **The servicing cycle converges each hold deal**, as it converges every payments
  deal: it ends a hold whose part has stopped or run out on the payment authority's
  record, or whose terms have ended, and it releases the reservation through end
  service, journaled and repeated under one identity until done. The terminal writes
  only write.
- (c) **Both.**

Recommended: (b). Three of the ways a thread ends are not the runtime's to hook, and
the watchdog has nothing to call. A cycle that reads records survives a crash between a
write and a release, and a hook does not. It gives one rule: a hold lasts as long as it
is paid for. The site carries the backstop (Q7).

**Which ends of a lease thread end the hold.**

| The thread ends because | The hold | The money |
|---|---|---|
| The seller exits or rejects | Ends, as the seller's failure to keep it | The seller files; the cut period returns |
| The listing's other threads are cancelled in favour of one | Ends, as the row above | As the row above |
| The buyer exits | Continues until the buyer stops it or its maximum passes | As charged. The buyer's client stops the hold when it exits |
| The thread is quiet past its timeout | Continues | As charged |
| Terms are accepted and the buyer never settles | Continues until the buyer stops it or its maximum passes | As charged: this is the stated outcome of that silence |

A quiet thread ends nothing, because a timeout is a guess that can be wrong and ending
a hold the buyer is paying for takes away what it bought. Nobody is harmed by a paid
hold lasting. With the example's terms a forgotten hold costs at most 1.20 USD. The
alternative is a quiet thread ending the hold at once or after a grace period, which is
the better answer if maximums are long enough that a forgotten hold costs real money.

A seller with no stop entitlement cannot end the charge for a buyer who has exited.
Under Q1 (a) a hold is tied to no thread, so the first three rows apply only where a
lease thread names it.

**The hand-over when a lease adopts the hold.** The lease's commit clears the hold's
expiry and makes the reservation the lease's. Two deals then exist, and the hold's
part is still charging.

- (d) **The buyer's client stops the hold** once its lease's commit is confirmed. The
  stop is the buyer's own act; a hold it does not stop charges to its maximum, and the
  seller returns by `reverse` what the hold earned after the commit.
- (e) **Hold terms entitle the seller to stop**, and it stops at the commit. The hold
  then reads as spot, and the seller may withdraw any hold on its notice.
- (f) **The hold is charged until the lease's charge starts**, so the buyer pays the
  hold rate for the seller's provisioning time.

Under each, the hold deal's end releases nothing once the reservation is the lease's.

Recommended: (d). Provisioning time is the seller's and is unpriced today, bounded by
the activation deadline, and (d) keeps it so. (e) is the better answer if a seller is
to end a hold without filing a failure, at the cost of a hold that can be withdrawn.

### Q10 — How a held reservation follows a change of shape

This part can be cut to a later round or to a gap row, "A capacity hold cannot follow
a change of shape". The design decides which.

A round after the first may revise the capacity shape, and a hold claims one shape. Two
things make a change of shape more than a ledger operation.

- **The money.** A mandate's parts are fixed at approval, and hold terms follow the
  shape, so another shape is another amount and another approval.
- **The ledger.** The site can replace a reservation by another in one transaction,
  and nothing can ask it to. There is no route, client method or capacity effect; the
  replacement row carries no placement key, so a repeated request is not recognised;
  it gives one answer both when the old reservation is not held and when the new shape
  does not fit; it admits an `unmanaged` reservation, against "Only a forced release
  MAY free an `unmanaged` reservation"; and settlement adopts a hold by replaying its
  recorded placement, which a replaced reservation does not answer.

Alternatives:

- (a) **Supersede.** The buyer buys a second hold deal for the new shape, naming the
  one it replaces. Once the seller has verified the new receipt it asks the site to
  replace the old reservation by the new in one transaction, or to refuse and leave
  the old one as it was. It needs the route, the client method and a guarded effect; a
  placement key for each supersede; separate answers for "not held" and "does not
  fit"; the `unmanaged` guard; and adoption of the replaced reservation. The old
  hold's part ends as Q9 ends a hold.
- (b) **One hold, one shape.** A lease whose agreed shape differs from the held one
  cannot adopt it. The buyer stops the hold and buys another, and another buyer can
  take the capacity between the two.
- (c) **Hold the envelope.** The buyer holds the largest shape it may want, the lease
  agrees any shape inside it, and the commit shrinks the claim. A shrink always fits,
  and it still needs the operation.

Example. A holds 8 vCPU and 32 GiB at 0.10 USD a period and revises to 16 vCPU and
64 GiB, whose hold terms are 0.20 USD a period. Under (a), A approves a second mandate
and the seller supersedes; if the site has no room the answer says so and A still holds
8 vCPU. Under (b), A stops and buys again, and B can take the VM in between. Under (c),
A must have bought the 16 vCPU hold at 12:00.

Recommended: (a) as the design, and cut from the first round if rounds that revise a
shape on a held thread are rare, which is not measured.

If it is cut, the first round owes one rule: a round that revises the shape on a thread
naming a hold is refused with a reason of its own. It is never judged as though the
thread held nothing, because the thread's own hold would count against it (Q1).

### Q11 — The acceptance hold and `capacity.hold_ttl_seconds`

The unpaid hold at acceptance stays in the code, off as packaged, and four profiles
turn it on. `negotiation-protocol`'s "Acceptance holds no capacity under shipped
configuration" permits it "only where its operator configures a positive
acceptance-hold duration and the listing is capacity-backed". Once a hold can be paid
for, what becomes of the unpaid one is open, with what came with it.

Alternatives:

- (a) **Retire it in the compute storefront.** The key and the acceptance-time
  placement go from the VM storefront; a hold before settlement is a paid hold or
  none. The key is a released form, so it goes by a stated path with a row in the
  release handbook's "Compatibility to retire": a positive value is refused at
  startup, naming the hold terms that replace it. The lanes cover adoption through a
  paid hold against the payments double, and the VM profiles' 900 goes.
- (b) **Keep it as the unpaid hold of a deployment that trusts its buyers**, off as
  packaged, which is what the four profiles and the cookbook use it for. The lanes
  keep 900.
- (c) **Keep it and refuse a positive value** unless the configuration also states
  that its buyers are trusted.

For the API-credit storefront, whichever is chosen for compute:

- (i) **Leave its quota hold as it is**, unpaid, off as packaged, with its duration
  bounded as Q2 decides.
- (ii) **Retire it with the compute one**, so that no storefront can configure an
  unpaid hold.

With each go five small things:

- **A static check** that committed configuration outside the test stacks never sets
  the key. Nothing holds the packaged 0 or the profiles' 900 in a test today.
- **The comment missing from the API-credit `settings.toml`**, which says why the
  value is 0.
- **The VM comment's wording.** It says a hold costs "two signed HTTP requests", where
  an opening accepted outright costs one, and "Turn holds back on only once held
  capacity is billed", which under D3 is not what a seller does.
- **One condition, stated once.** The cookbook says to raise the value only "on a
  deployment whose buyers you trust", and the VM comment says only once held capacity
  is billed.
- **A statement of none and a positive value.** A listing that publishes an explicit
  none (D3) while its storefront holds at acceptance contradicts itself, and is
  refused at publication or at startup.

Recommended: (a) with (i). An unpaid hold is a second mechanism for one concern and a
storefront-wide setting for a policy that varies by pool. API credits is outside this
change (D8), its hold is on quota a buyer does not negotiate over, and it stays off as
packaged. (ii) is the better answer if no unpaid hold is to be configurable anywhere.

Under (a) the merged requirement loses its permission for the compute storefront and
keeps it for API credits; under (b) it stands.

### Q12 — Expiry at the site: selecting due holds, and the boundary a commit observes

Holds are placed in a default deployment once a seller states hold terms, so the
expiry pass has a population it does not have at the packaged 0.

**Selecting due holds.**

- (a) **An index over the stored expiry.** The site selects
  `state = 'reserved' AND hold_expires_at <= :now` in the database, served by a partial
  index over uncommitted holds, and loads only those. The stored form does not change:
  the ledger alone writes `hold_expires_at`, as an aware-UTC ISO string, and such
  strings order as their instants do. The index is one migration of `market_site`'s,
  so it reaches both services that host the ledger, with no backfill.
- (b) **A second, integer column**, indexed and backfilled, with the string kept for
  the wire.
- (c) **Leave it.** A paid hold is bounded by what buyers pay for, and the pass loads
  uncommitted holds only.

Recommended: (a). It costs one migration and bounds the pass by the holds that are
due. It bounds the expiry pass alone: probe and reserve still load every held row of
each candidate bucket, which capacity bounds. Whether the migration refuses a database
holding an expiry in another form, or trusts the single writer, is decided with it.

**Where the pass runs.**

- (d) **On every path it runs on today**, bounded by the index.
- (e) **At admission alone**, the rest left to a scheduled sweep. The API-credit
  service then needs a sweep of its own, and a projection shows a lapsed hold as held
  for up to one interval.

Recommended: (d). Once the query is bounded, a call with nothing due costs one index
lookup.

**The boundary a commit observes.**

- (f) **A commit refuses a hold whose expiry is at or before the site's reading of
  now**, whether or not a pass has lapsed it. The boundary is the recorded instant.
- (g) **A hold is committable until a pass lapses it.** The boundary is the pass, and
  a quiet site favours the holder.

Example. A hold expires at 10:15:00, the lease's payment is verified at 10:15:20, and
the next sweep is at 10:15:40. Under (g) the commit at 10:15:20 succeeds if no read or
reserve reached the ledger in those 20 seconds and fails if one did.

Recommended: (f). An outcome that depends on whether an unrelated request happened to
arrive is one neither party can predict. Under Q7 (a) the expiry is the hold's maximum,
so the instant the charge ends and the instant the hold stops being committable are the
same.

With the index go the comments that say the pass runs in every ledger operation:
`expire_due_holds`' docstring in `kit/site/src/market_site/ledger.py`, the watchdog
module's docstring in
`provisioning/compute/service/src/compute_provisioning_service/services/capacity_reservation_watchdog.py`,
the startup comment in
`provisioning/compute/service/src/compute_provisioning_service/app_runtime.py`, and
`CapacityReservation`'s docstring in `kit/site/src/market_site/db.py`, which excuses
the comparison in the application.

### Q13 — Provisional answers

Each follows from something settled or from the nearest precedent, and is confirmed or
moved in the design session.

- **Requirements this change modifies**, their deltas written once Q1 to Q12 settle,
  are listed by title in the proposal's "Capabilities".
- **A hold option is an on-demand option by its entitlements** under Q4 (a), and its
  publication, selection and mandate check run through the steps a recurring option's
  do. It publishes only where the seller declares rate servicing.
- **A hold Agreement is in the Agreement's form**: its start is its acceptance, its
  duration is the hold's maximum, and it names the listing, the shape and the window
  it holds. The dispute authority reads its settlement, start and duration.
- **Test levels.** The ledger's duration bound, due-hold selection and commit boundary
  are library integration in `kit/site`, over a migrated database. The hold deal's
  reserve, start, end and release are proven in `domains/compute/delivery` and
  `kit/deal-servicing` and through each compute storefront's application over its
  typed client. The conditional terminal write is proven in `core/storefront`.
- **Lane rows**, in each compute lane on lane time against the payments and mediation
  doubles. Four are the goal's:
  - a hold bought and adopted by its deal, with no second reservation at the site;
  - a second buyer refused meanwhile, before it funds anything;
  - a hold the buyer abandons, charged for the time it stood, with the remainder
    returned and the capacity released;
  - a hold the seller did not keep, whose buyer files the seller-signed claim and has
    its charge returned (Q8 (e)).

  Three more are this design's: a hold whose funding ends, with the payment authority
  readable and out of reach; two buyers approving, one reserved and one returned
  whole; and a listing stating none refusing a hold.
- **What the mediation double rules.** Whether it rules a payer's filing that carries
  the payee's signed claim, as the hosted contract does, is read before the lane row
  is planned.
- **A live observation** of the hosted authorities' outputs for a hold bought, stopped
  and returned, and for a seller-signed claim a buyer files, on mock provisioning.
- **Version bumps.** Each package whose contents change takes one bump.
- **Documents.** `docs/development/ARCHITECTURE.md`, "Capacity reservation" and the
  vocabulary (D11); `docs/operator-handbook.md`, "Pool definitions", for the pool's
  statement, and its upgrade note for the retired key; `docs/seller-quickstart.md`,
  for offering a hold; `docs/cookbooks/vllm-apicredits-seller.md`, for the one
  condition of Q11; `docs/development/ROADMAP.md`, Goal 5.
- **Current-state text this change rewrites when it lands.**
  `openspec/specs/storefront-publication/configuration.md`, "The acceptance hold";
  `openspec/specs/site-capacity/architecture.md`, "Reservation lifecycle" and "Current
  limits", which says nothing calls resizing.

### Q14 — Implementation cadence

Recommended: five rounds, and a sixth that can be cut.

1. The statement: the pool's and the seller's, the published form, and the duration
   the site admits (Q2). One session.
2. The hold deal: buying it, the reserve after the receipt, the start, what the buyer
   is told and keeps, the end and the release (Q1, Q3 to Q9), with the seller's own
   filing of a hold it did not keep and the watchdog's conditional write. Two
   sessions.
3. Adoption by a lease, the buyer commands, and the lane rows for a hold bought and
   adopted, a second buyer refused, and a hold abandoned. One session.
4. The buyer's recovery: the seller-signed claim in the refusal to adopt and in the
   status read, the buyer's filing of it, and its lane row (Q8 (e)). One session. The
   change is not complete before this round, whatever else is cut.
5. The acceptance hold's setting, the static check and the comments (Q11), and the
   due-hold index with the commit boundary (Q12). One session.
6. Superseding a held reservation (Q10), if it is not cut.

A ruling for a buyer whose seller signed nothing (Q8 (f)) is no round of this change:
it waits on the dispute authority.

## Questions a design answers

The paid hold crosses the boundaries between the buyer, the storefront, the site, the
payment authority and the dispute authority
(`docs/guidance/engineering/adversarial-design.md`, "Questions a design answers"). Each
answer below names the decision that gives it or the question that settles it.

1. **Authority.** The site decides that a hold stands and until when, and makes it
   stick because it holds the capacity and lapses on its own clock (D5, Q7). The
   storefront decides the hold terms it publishes (D3, Q2). The payment authority
   decides what was charged (D1, D6). The dispute authority rules a claim that the
   hold was not kept (Q8).
2. **What the others hold.** The storefront holds the site's answer to its reserve,
   which is evidence. The buyer holds the hold Agreement, the receipt and, if Q5 (a)
   is taken, the seller's signed statement of the reservation, which is the seller's
   claim. The pool's ceiling in a published listing is a copy (Q2).
3. **Inputs.** The duration a reserve asks for is bounded by the pool's statement
   (Q2). The buyer's payment is verified against the payment authority's signed
   receipt, whose `deal` commits to the hold Agreement, so one payment funds one hold
   (D1). The window a hold claims is the buyer's signed term (Q3). The hold a lease
   names is verified against the storefront's own record (Q1).
4. **Time.** The payment authority's clock decides the charge, from the payee's start,
   which the authority records (Q6). The site's clock decides the expiry, recorded at
   the reserve, and a replay returns it (Q7, Q12). The storefront decides a hold's end
   for want of funds on its own clock against a verified read (D6).
5. **Order.** Funds before the hold is an order between parties, carried by the
   receipt the seller verified before it reserved (D1). The reserve before the charge
   is carried by the start's evidence (Q6). A stop and a release are ordered by
   neither party: the payment authority's count is the charge and the site's instants
   are evidence (Q6).
6. **Records.** Q5 for the buyer's; the storefront's hold record and the site's
   reservation for the seller's (Q1); the payment authority's snapshot for the charge.
7. **Lies and stops.** A seller that does not reserve, or releases early: Q8. A buyer
   that stops paying: D6 and Q7. A storefront that stops: the site lapses the hold at
   its maximum (Q7). A site that stops: nothing lapses until it runs, and the charge
   ends at the hold's maximum at the payment authority. A payment authority out of
   reach: the pool's unconfirmed-funding bound (D6).
8. **Deadlines.** The hold's expiry is anchored at the site's reserve and recorded by
   the site; which side its boundary falls on is Q12. The seller's time to reserve is
   anchored at the commitment instant (Q6). The buyer's last useful act, its lease's
   settlement, precedes the expiry by the time delivery takes to commit, a margin Q7
   and Q12 state.
9. **What no ruling restores.** For the buyer, a charge already paid out when it
   files, and, against a seller that signed nothing, the periods charged until an
   operator rules; both are kept small by the period (Q4, Q8). For the seller, the
   capacity held between a stop and its release, and for other buyers the capacity a
   hold kept from them, which is what the price pays for (Q4).
10. **Invoking the dispute authority.** The buyer files on the hold Agreement alone. A
    claim the seller signed is ruled without a person (Q8 (e)); what rules a claim the
    seller did not sign is Q8's first gate.
11. **Disputes.** "The seller did not reserve", "the hold ended before it was paid
    through" and "the capacity went to another" each turn on whether a reservation
    stood, which the seller's site alone records. The seller's signed claim decides
    each where there is one; what is concluded when it is missing is Q8 (f), on the
    records of Q5.
12. **Silence.** A buyer silent on a paid hold pays until its maximum (Q9). A seller
    silent after approval earns nothing, since it has not started the part, and fails
    at the deadline (Q6). A seller that stalls a negotiation gains the periods the
    buyer lets run (Q8).
13. **What a ruling can enforce.** The hold's earnings the payment authority still
    holds, through the dispute window. A stake beyond them is Q8's second gate.

For the move a hold is: it is cheap to make and costly to suffer, and D1 prices it.
Whether one period is price enough, and whether the price reaches as far as the window
the hold claims, are Q4's and Q3's.

## Verification

Provisional levels are in Q13. Goal 5's completion is shown by four things in a lane
on every pipeline run, on VM and on bare metal, against the payments and mediation
doubles:

- a hold bought and adopted by its deal, with no second reservation;
- a second buyer refused meanwhile, before it funds anything;
- an abandoned hold charged, with the remainder returned;
- a buyer charged for a hold the seller did not keep recovering the charge by an act
  of its own.

The fourth is shown by a claim the seller signed and the buyer files (Q8 (e)). A
recovery against a seller that signed nothing needs a ruling the dispute authority does
not give without a person, and where the goal's criterion covers that seller, that
capability is what the goal waits on (Q8 (f)).

Beside them the change is accepted on this: the site holds only after the seller has
verified the payment authority's receipt; a hold whose funding ends is released and
charged by the payment authority's record alone; a listing stating none and a listing
stating nothing hold nothing; and no site record carries a price. Nothing here is
proven on a real host (D12).

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 a paid capacity hold is a per-period deal | `openspec/specs/negotiation-protocol/spec.md` and `architecture.md`; `openspec/specs/deal-lifecycle/spec.md` and `architecture.md`; `docs/development/ARCHITECTURE.md`, "Capacity reservation"; `docs/development/ROADMAP.md`, Goal 5 |
| D2 one change carries the hold | None: the change index records it |
| D3 a hold exists only where terms state one | `openspec/specs/storefront-publication/spec.md` and `configuration.md`; `openspec/specs/resource-pool-management/spec.md` and `configuration.md`; `docs/operator-handbook.md`, "Pool definitions"; `docs/seller-quickstart.md` |
| D4 hold terms on Arkhai payments alone | `openspec/specs/storefront-publication/spec.md`; `openspec/specs/settlement-configuration/configuration.md` |
| D5 no price on the site's reservation | `openspec/specs/site-capacity/architecture.md`, "Reservation lifecycle" |
| D6 the storefront computes no money | `openspec/specs/deal-lifecycle/architecture.md` |
| D7 an unbacked listing states no hold terms | `openspec/specs/storefront-publication/spec.md` |
| D8 the compute family's hold, and no API-credit one | `openspec/specs/compute-delivery/spec.md` and `architecture.md`; `openspec/specs/api-credits/architecture.md` |
| D9 the watchdog's conditional write | `openspec/specs/negotiation-protocol/spec.md` |
| D10 no change gates this one | None: the change index records it |
| D11 the terms | `docs/development/ARCHITECTURE.md`, "Shared vocabulary and identities" and "One name per concept" |
| D12 no real host or GPU | None: stated with the verification above |
