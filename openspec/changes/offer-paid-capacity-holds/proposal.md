# Offer paid capacity holds

## Why

A capacity hold is exclusion: while one buyer holds capacity, no other buyer can have
it. It takes a scarce, physical resource out of sale before any payment exists. The
market grants that exclusion to nobody before payment, because the only hold it has
costs its holder nothing.

- **No shipped configuration holds capacity before settlement.** The VM and API-credit
  storefronts are packaged with `capacity.hold_ttl_seconds = 0`, the bare-metal
  storefront has no such setting and composes no hold, and no chart value sets the key.
  Capacity becomes exclusive to a deal through the reservation made at its settlement,
  after its payment is verified (`negotiation-protocol`'s "Acceptance holds no capacity
  under shipped configuration").
- **Where an operator enables the acceptance hold, it is free.** With a positive value
  a storefront asks its site to hold the agreed capacity when terms are accepted.
  Nothing gates that hold on funds, and a storefront admits every buyer whose requests
  are signed (`core/storefront/src/core_storefront/admission.py`,
  `AnyVerifiedPrincipal`). One actor can therefore take a capacity-backed listing out
  of sale with one or two signed requests and keep it out by repeating them under new
  keys. A shorter hold bounds nothing: it raises only the request rate that takes
  (`openspec/specs/storefront-publication/configuration.md`, "The acceptance hold").
- **Two buyers can negotiate the same capacity to completion.** With no hold, the one
  who loses learns of it at settlement's reserve, after it has funded: the deal ends as
  the seller's failure before anything is dispatched, and the buyer recovers through
  the selected mechanism.
- **A buyer is told nothing about a hold.** No buyer package and no wire model carries
  a hold's reservation or its expiry. The VM storefront logs a hold it could not place
  and records one the site did not grant as a stage event of its own, and the
  acceptance stands either way
  (`domains/vms/storefront/src/market_storefront/negotiation_runtime.py`,
  `_place_capacity_hold`).

Limiting who may hold does not close this. A cap per identity is met by minting
identities, and it stops a buyer who is willing to pay from holding what it pays for.
The defect is that an identity can keep other buyers from physical capacity without
compensating anyone. A price removes it: a hold that costs its holder by the
capacity and the time it holds makes new identities worth nothing, and a buyer may hold
as much as it funds (`docs/guidance/engineering/adversarial-design.md`, "A move that is
cheap to make and costly to suffer is priced, or its abuse is bounded").

A priced hold is also what lets a deal fail early. Capacity held while a buyer
negotiates is capacity the buyer does not lose at settlement, and capacity that can be
held for as long as someone pays is the precondition for reserving ahead.

Everything a priced hold is charged with exists for compute deals paid by the period.
A deal's money is a mandate derived from its accepted Agreement; the payment authority
reserves each period ahead, earns it at the period's end or the part's stop, returns
what is not earned, and states in a signed snapshot the instant the deal is funded
through (`kit/arkhai-payments/schema/payments.schema.json`, `RatePart`,
`StopAuthority`, `TransactionSnapshot`). One calculation in `kit/deal-servicing` ends a
deal's delivery from that instant. A paid capacity hold is such a deal, whose service is
the reservation.

## What Changes

- **A seller offers a capacity hold as something a buyer buys.** The buyer accepts a
  hold Agreement and approves its mandate, the seller verifies the payment authority's
  signed receipt and only then reserves at its site, the authority charges held time on
  its own clock and returns the remainder, the buyer stops at the authority alone, and
  the lease's settlement adopts the held reservation (design D1).
- **A hold exists only where terms state one.** No hold default is restored. A hold
  statement has three forms: stated terms commit to a hold, an explicit none commits to
  holding nothing, and an omitted statement commits to nothing either way (D3).
- **Only an option settled through Arkhai payments states hold terms.** An option
  settled through Alkahest states none and behaves as it does today (D4).
- **The site's reservation carries no price, and the storefront computes no money.**
  The site is told how long to hold; the hold ends when its funding does, by the
  calculation that ends any payments deal (D5, D6).
- **A listing with no capacity behind it states no hold terms** (D7).
- **The hold is the compute family's**, placed, adopted and released alike for VM and
  bare metal. API credits is not in it (D8).
- **One change carries the hold from its offer to its release**: what places it, the
  window it claims, what the buyer is told and keeps, how it ends, how the site lapses
  it, and what becomes of the unpaid acceptance hold and its setting (D2).
- **The negotiation watchdog marks a thread abandoned only if it is still open** (D9).
- **A buyer charged for a hold the seller did not keep recovers the charge by an act of
  its own.** It is part of what completes Goal 5, and how far this change alone carries
  it is the design's Q8.

What places a hold, where its statement lives and how the site's and the seller's
compose, the window it claims, the first shape of its price, the buyer's funding step,
when its charge starts, how the site's expiry follows its funding, what a buyer is owed
when the seller does not keep it, how its release is made certain, whether a held
reservation follows a change of shape, the fate of `capacity.hold_ttl_seconds`, and how
the site selects due holds are open in the design's "Open Questions".

## Capabilities

### Modified Capabilities

- `negotiation-protocol`: how a buyer buys a hold and how a lease names the hold it
  adopts; the acceptance hold; the watchdog's terminal write.
- `storefront-publication` and `registry-discovery`: the published hold statement in
  its three forms.
- `resource-pool-management`: what a pool states about holds, and its validation.
- `site-capacity`: the hold duration a site admits, how it selects due holds, and the
  boundary a commit observes; superseding a held reservation, if it is built.
- `compute-delivery`: adoption of a reservation held under another deal.
- `deal-lifecycle` and `settlement-servicing`: a hold deal's start, its end, the
  evidence each carries, and the signed claim a buyer files when a hold was not kept.
- `settlement-configuration`: the hold terms of a settlement clause.

`.openspec.yaml` sets `skip_specs` until the design session settles the open
questions. The requirements a design would modify or add to, by title:

- `negotiation-protocol`: "Acceptance holds no capacity under shipped configuration",
  whose permission for an operator-configured hold is the design's Q11; "A round may
  revise the capacity shape", for a round on a thread that names a hold (Q10); and one
  added requirement for buying a hold and naming it in a lease (Q1).
- `storefront-publication`: "Domain-owned publication and hold hints", and "A
  listing's origin site is not its admission authority", which is applied and not
  changed (D7).
- `resource-pool-management`: "Reservation hold and SLA preference validation", which
  makes the pool's hold preference advisory metadata (Q2).
- `site-capacity`: "Reservation lifecycle"; "Reserve replay is keyed by the deal's
  placement" and "Reservation supersede and the release guard", only if superseding is
  built (Q10).
- `compute-delivery`: "A live acceptance hold is adopted" and "Delivery commits the
  Agreement window" (Q1, Q3).
- `deal-lifecycle`: "Billing-start intent and evidence have one owner", which has
  activation precede a rate start (Q6); "End service terminates or truncates, and
  journals each effect" (Q9); "Receipts embed reusable signed claims", whose form the
  seller's signed claim of an unkept hold takes (Q8); "Lifecycle servicing is composed
  by the compute domains", which is applied and not changed (D8).
- `settlement-servicing`: "Hosted rate commands preserve part identity and uncertain
  outcomes", which requires the activated-delivery envelope for a rate start (Q6). "The
  payments mandate is derived exactly from the Agreement", "A rate mandate authorizes
  from the accepted rights", "Rate stops consume authority-priced period treatment" and
  "Rate observations require verified authority state" are applied and not changed.

### New Capabilities

None.

## Non-Goals

- A charge of its own for a hold: a rate on the site's reservation, an obligation
  generated for held time, or a duration the storefront derives from an amount and a
  price (D1, D5, D6).
- A hold on an option settled through Alkahest. Charging by elapsed time needs a
  collection of part of an escrow, which Alkahest's escrows do not offer (D4).
- A paid hold on API-credit quota. API-credit roles compose no deal servicing, and
  quota is not a negotiated shape (D8). What becomes of the API-credit storefront's
  unpaid quota hold is decided with the acceptance hold's setting (Q11).
- Retention of terminal reservations, the reads that grow with a site's history and
  the `escrow_uid` column's name. They are an unowned row of the change index, under
  "Lesser goal — POOLS capacity and fulfillment foundation".
- A buyer asking whether a shape is feasible without opening a negotiation. That is
  `negotiation-capacity-feasibility-probe`'s open question. An operation that reserves
  nothing is charged nothing (D5).
- A seller's penalty beyond the earnings the payment authority still holds, which
  needs a part the seller funds (Q8).
- The default horizon of an on-demand lease, which the change index tables as unowned
  under "Lesser goal — POOLS capacity and fulfillment foundation"; Q3 states where a
  hold meets it.
- Forward reservation of a future window as a product, and any scheduling policy among
  buyers.
- Evidence from a real host or a GPU (D12).

## Dependencies and Related Changes

- **Nothing gates this change** (D10).
- **Named `billable-capacity-reservations` until 2026-12-11**, the name archived
  changes cite it by.
- **Took the work of three changes archived on 2026-12-11.** From
  `negotiation-time-capacity-hold`, archived as folded into this one: what places a
  hold, the window it claims, how it follows a change of shape, what the buyer is told
  and how it is released, with its task that a resize admits an `unmanaged`
  reservation. From `capacity-reservation-lifecycle-hardening`, archived as superseded
  in part: selecting due holds in the database, with whether lazy expiry narrows,
  whether a hold past its expiry is committable, and whether the site bounds the
  duration it is sent. From `default-no-pre-settlement-capacity-hold`, archived as
  delivered: whether a positive `capacity.hold_ttl_seconds` is refused, the fate of
  that key, a static check on committed configuration, and the comment missing from
  the API-credit `settings.toml`.
- **`negotiation-capacity-feasibility-probe`** has a seller's round ask its site
  whether it would admit a claim. A thread that names a hold is judged against its
  hold and not by a probe, since its own reservation would count against the answer
  (Q1, Q10). Neither change needs the other.
- **`offer-a-seller-chosen-payout-hold`** concerns how long a payments part's money
  stays reversible, which the payments contract calls a part's `hold`. It is another
  thing than a capacity hold (D11), and neither change needs the other.
- **`unify-vm-and-bare-metal-storefronts`** leaves one compute storefront program. The
  hold is written once behind the compute delivery path's ports for that reason (D8);
  whichever lands second reverifies against the other.
- **Builds on**, all archived: `capacity-shape-pricing` (a rate composed for a shape),
  `unify-compute-delivery-path` (the placement key and the adoption of a live hold),
  `redesign-authenticated-requests` (the key as a required field of every reserve),
  `negotiation-driven-capacity-resize` (a hold's claim from the agreed shape, a shape
  in a round, the supersede operation at the site),
  `spot-deals-through-arkhai-payments` and `serve-running-rate-deals` (the rate adapter
  and the servicing cycle), `end-delivery-when-funding-runs-out` (the one calculation
  that ends a deal from what it has funded),
  `enforce-delivery-deadlines-at-the-site` (a clause term published within its pool's
  ceiling, and the pool facts the site reads) and
  `store-registry-listings-as-published` (the retained, seller-signed publication a
  buyer reads a seller's terms from).

### What waits on the hosted payment or dispute authority

Nothing in D1 to D12 does. The payments contract vendored here carries a rate part
reserved ahead at approval, started by the payee, stopped under a stated treatment of
the cut period and ended at a stated instant, and a signed snapshot stating the instant
a transaction is funded through (`kit/arkhai-payments/schema/payments.schema.json`).
The mediation contract vendored here rules a delivery-end claim over the exact
Agreement a mandate commits to, whatever that Agreement's subject
(`kit/arkhai-mediation/src/market_arkhai_mediation/contract_data/mediation.schema.json`,
`AgreementProjection`, `DeliveryEndClaim`).

Goal 5 is complete only when a buyer charged for a hold the seller did not keep
recovers the charge by an act of its own. One route to that needs nothing an authority
does not offer: the buyer files a delivery-end claim the seller signed, which the
dispute authority rules without a person on the payee's signature (`Filing`,
`SignedDeliveryEndClaim`, `DeliveryEndAutomaticRuling` in the vendored mediation
contract). The change builds it (design Q8 (e)). It serves wherever the seller signed
the end of its own hold.

Two capabilities an authority does not offer:

- **A ruling, without the seller's signature, that a hold was not kept.** A buyer
  whose seller signed nothing recovers a charge only by it. Nothing rules a buyer's
  contested claim without a person (`deal-lifecycle`'s "Mechanical claims require
  payee agreement and guards"), and an unanswered case stays open. If Goal 5's
  criterion covers a seller that withholds its signature, this capability is what
  blocks the goal (Q8 (f)).
- **A part the seller funds.** A penalty for a hold not kept, beyond the earnings the
  payment authority still holds, needs one. A mandate names one payer (`Mandate`,
  `from`), and `settlement-servicing`'s "Mandate holds and approval follow the option's
  timing" refuses a hosted option's `bond` until payments can hold a seller-funded
  part. The goal's criterion does not need it, and the design recommends no answer
  that does (Q8).

## Impact

`kit/negotiation-runtime` (the acceptance-time hold hook, and how a lease names a
hold); `domains/compute/delivery` (adoption, and a delivery that reserves and
dispatches nothing); `kit/deal-servicing` (a hold deal's start and end);
`kit/arkhai-payments` (the evidence a hold's rate start carries); `kit/arkhai-mediation`
and `kit/deal-lifecycle` (the seller-signed claim of a hold not kept, and the buyer's
filing of it);
`kit/settlement-runtime` (the per-clause publication step and the recurring clause);
`kit/resource-pools-contracts` and `kit/resource-pools` (the pool's hold statement and
its validation); `kit/site` (the duration a reserve may ask for, the due-hold
selection and its migration, the commit's boundary, and a supersede route if built);
`kit/capacity-publication` (the storefront's capacity effects); `kit/storefront` (the
negotiation watchdog) and `core/storefront` (the conditional terminal write, the
`capacity_holds` record); `core/registry` (the filter specification, if the statement
needs a revision); the VM and bare-metal storefronts and their buyer commands; both
compute lanes; `docs/development/ARCHITECTURE.md`, `docs/operator-handbook.md`,
`docs/seller-quickstart.md`, `docs/cookbooks/vllm-apicredits-seller.md` and
`docs/development/ROADMAP.md`. The API-credit storefront is touched only by what Q11
decides for its setting.

Compatibility is owed to `marketplace-v0.4.0`, the newest release tag; marketplace
0.5.0 is merged to `main` and carries no tag.

- **Behaviour.** A storefront whose terms state no hold behaves as 0.4.0 does: it
  holds nothing before settlement, and a deal reserves at its settlement placement.
- **Configuration.** `capacity.hold_ttl_seconds` is a released key of the VM and
  API-credit storefronts, packaged at 0 in 0.2.0, 0.3.0 and 0.4.0, and
  `max_reservation_hold_seconds` is a released pool tag. A change to the use of either
  is made with a path and a row in the release handbook's "Compatibility to retire"
  (`docs/guidance/engineering/versioning.md`, "Compatibility is owed to what has been
  released"; Q2, Q11). A recurring option publishes only where a seller's
  `[Settlement.rate_servicing.<mechanism>]` declares its treatments, so a hold is
  offered only by a seller that services rate deals.
- **Wire.** Where the hold statement sits in a published listing decides what a 0.4.0
  registry admits and what a 0.4.0 buyer reads. The filter specification closes
  `pricing` and each settlement option and leaves the listing's top level open, and
  the lifecycle term model refuses a term it does not know
  (`core/registry/src/core_registry/filter-spec.yaml`;
  `kit/deal-lifecycle/src/market_deal_lifecycle/terms.py`, `LifecycleTerms`). The
  statement is placed so that a 0.4.0 buyer never selects a hold believing it a lease
  (Q2). A hold deal has an Agreement and a mandate of its own, so the mandate a 0.4.0
  buyer checks for a lease is unchanged.
- **The site.** A 0.4.0 storefront sends a reserve as it does today. If the site
  refuses a duration above its pool's ceiling, a 0.4.0 storefront whose operator set a
  longer acceptance hold has that hold refused, and its acceptance stands (Q2).
- **Persistence.** The site's `capacity_reservations` table gains an index and no
  column that holds a price (D5, Q12); the migration is one of `market_site`'s, so it
  reaches both services that host the ledger. What the storefront's `capacity_holds`
  record gains is Q1's.
- **The payments and mediation contracts.** Nothing is requested, and the vendored
  revisions are unchanged.

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md`: "Capacity reservation", "Shared vocabulary
  and identities" and its "One name per concept".
- [x] Existing subsystem specification: the capabilities above.
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `openspec/specs/negotiation-protocol/spec.md` and its companion;
  `openspec/specs/deal-lifecycle/spec.md` and its companion;
  `docs/development/ARCHITECTURE.md`, "Capacity reservation";
  `docs/development/ROADMAP.md`, Goal 5.
- D2: no permanent destination — it says which change owns the work, which the change
  index records.
- D3: `openspec/specs/storefront-publication/spec.md` and its `configuration.md`;
  `openspec/specs/resource-pool-management/spec.md` and its `configuration.md`;
  `docs/operator-handbook.md`, "Pool definitions"; `docs/seller-quickstart.md`.
- D4: `openspec/specs/storefront-publication/spec.md`;
  `openspec/specs/settlement-configuration/configuration.md`.
- D5: `openspec/specs/site-capacity/architecture.md`, "Reservation lifecycle".
- D6: `openspec/specs/deal-lifecycle/architecture.md`.
- D7: `openspec/specs/storefront-publication/spec.md`.
- D8: `openspec/specs/compute-delivery/spec.md` and its companion;
  `openspec/specs/api-credits/architecture.md`.
- D9: `openspec/specs/negotiation-protocol/spec.md`.
- D10: no permanent destination — the change index records what gates a change.
- D11: `docs/development/ARCHITECTURE.md`, "Shared vocabulary and identities" and "One
  name per concept".
- D12: no permanent destination — it says what evidence this change's proof needs,
  which is nothing of the system.
