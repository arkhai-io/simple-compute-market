# Design: converge-ongoing-compute-leases

## Context

**What services a deal.** Both compute storefronts run one kit-owned servicing cycle,
`ServicingCycle` (`kit/deal-servicing/src/market_deal_servicing/servicing.py`), in a
`deal-servicing` loop registered through the kit loop controller, as `deal-lifecycle`'s
"Each deal's servicing steps run in one kit-owned order" and `market-composition`'s
"Both compute storefronts run one loop layout" state. A cycle discovers counterparty
cases once per dispute authority, then takes the page deal by deal: the authorities
read, the domain's recovery steps (a read of the site's lease: `recover_site_reports`
in the VM storefront, `recover_site` in bare metal), the physical end, local
reconciliation, site-report correction, filing dispatch, and the physical end again,
each step isolated. A deal's physical end runs after its own authorities read and after
every earlier deal's steps, and each authority client waits ten seconds by default
(`kit/arkhai-payments/src/market_arkhai_payments/client.py`,
`kit/arkhai-mediation/src/market_arkhai_mediation/client.py`). With both authorities
down a deal costs at least two timeouts before its physical end, so on a page of 100
deals the last deal's teardown waits half an hour or more, even when its end was
recorded before the cycle began. A physical end calls the site only for a pending
`terminate` or `truncate` intent (`kit/deal-servicing/src/market_deal_servicing/end.py`).

**Ends and filings.** End service keeps every final request and selects the earliest.
A seller failure cannot be recorded without its `delivery_end(cause=payee)` filing
(`kit/deal-servicing/src/market_deal_servicing/journal.py`, `record_end`), for every
kind of deal: an administrator's failure end, a site's unentitled withdrawal, and a
missed delivery deadline, which for a rate deal is recorded only after a payment read
made at or after the deadline. A filing for a failure before the Agreement's start
waits for that start.

**A changed claim.** When a new, earlier seller failure becomes the selected end, the
journal adds a filing for it. The mediation adapter treats every filed `delivery_end`
on the Agreement as the original — the seller's own filing, or the buyer's
`delivery_end(cause=payer)` case that `market end` files with the storefront's signed
concurrence (`kit/deal-lifecycle-buyer/src/market_deal_lifecycle_buyer/ending.py`) — and
answers a claim that differs from it `repair required: delivery-end revision requires
resolved prior rulings and effects`
(`kit/arkhai-mediation/src/market_arkhai_mediation/adapter.py`). A rejected filing is
terminal. The precondition is the adapter's own: the vendored contract's
`case_concurrency` allows repeated and concurrent cases on one Agreement, each holding
its own extensions, and nets earlier cases' effects; its `automatic_rulings` admits one
mechanical `delivery_end` ruling per Agreement, so a second endorsed claim goes to an
operator (`kit/arkhai-mediation/src/market_arkhai_mediation/contract_data/`, the traces
`manual-second-mechanical-claim` and `operator-nets-earlier-ruling`). A buyer's
surrender case carries the seller's concurrence and is ruled mechanically, so the
storefront's correction after any buyer end also goes to a person today. The authority
nets a later ruling's rate stops and reversals against earlier cases through the
payment snapshot, but its default effects for a second payee claim carry the
premature-stop penalty again and decline to compute once a once part was reversed. The
mediation lane double admits a second case on one Agreement with per-case extensions
(`tools/mediation-lane-double/src/mediation_lane_double/service.py`, `file`).

**When a deal is ended.** "The seller half lists deals" lists a deal with a recorded
end `ended` only when its resource is proven released, every payment part has a
verified stop or end, and a saved read of its dispute authority shows no case open;
otherwise `ending`, naming each outstanding condition from four closed codes. The list
computes this at read time (`kit/deal-servicing/src/market_deal_servicing/seller.py`,
`_outstanding`) and never reads the deal's own filings, so a deal whose filing is
unsent, waiting or unanswered can be listed `ended`. The list's `filings` report an
unattempted intent as `delivery-end filing has not been attempted`; the dispatcher's
`waits for Agreement start` answer is never journaled. The operator handbook's drain
procedure waits for `ended`.

**Release and the site's sends.** The provisioning service records a lease's end and
its capacity's release as events and sends them to the owning storefront: the signed
lease-end report and the capacity-released callback, its only sends to another
service. A command — terminate, retry-release, force-release — and a lease-watchdog
cycle that made a transition deliver them inline before returning, through the event
delivery worker's `deliver`, which a pause of that worker does not hold
(`provisioning/compute/src/compute_provisioning/lease_lifecycle.py`,
`provisioning/compute/service/src/compute_provisioning_service/services/operator_events.py`).
The worker's timer is the only path for a lease end with no inline delivery: the site's
release route, a resize supersede, a hold expiry. The capacity-reservation watchdog,
which records hold expiries, runs a timer with no pause. No compute lane holds event
delivery or that watchdog. The procedure for a deal ending on a pending release is
already in `docs/operator-handbook.md`, "A deal ending on a pending release".

**The lanes.** Every party of a Compose lane runs on one lane time a stage sets,
forward only. A scenario holds a storefront's loops and steps them; it cannot stop the
service, and a storefront whose loops are held still answers its routes. What runs
today is `test-compatibility`'s "A recurring purchase is delivered end to end in each
compute lane", "Rate deals are qualified in both compute lanes on lane time", "The
buyer's watchdog is qualified against a delivered deal", "Controls scenarios prove the
lane's dispute wiring in the VM lane" and "A dispute on a running rate deal is
qualified in the VM lane"; the bare-metal lane runs no dispute row on a rate deal. Both
lane storefronts declare `charged` and `returned` and no setup charge.

**What is released.** `marketplace-v0.4.0` carries all of the above; the kits this
change touches differ from it only in lockfiles.

## Decisions

### D1 — One change holds the remaining rows and the servicing fixes

This change is the remaining rate qualification rows and the fixes they need: a
revised `delivery_end` claim reaches the dispute authority (D6), the seller's list does
not show a deal `ended` while a filing of its own is unanswered (D11), a physical end
waits behind no authority read (D7), and the site's sends to a storefront become steps
a lane takes (D8).

A change costs a design, reviews, a validation and a closeout, so a piece of work left
over is placed by one rule: it goes to a related change where it fits; with no such
home, a small piece stays with the others; only a large piece with no home becomes a
change. The servicing fixes are small and exercised by the rows. The provisioning
refactor (D8) and the live evidence the revision needs (D14) came with the design; each
is needed by the rows here and neither closes out usefully apart, so the change keeps
them.

Rejected:

- A qualification change and a servicing change. Two designs and two closeouts for
  fixes the rows exercise.
- Splitting the provisioning refactor and lane holds into a change of their own. Rows 2,
  12 and 12b and every existing release stage need them, and the owning-change model
  would leave this change unable to fix what it meets.
- One change also holding the funding timer, operator recovery and a release
  acknowledgement. D2 to D4 place each elsewhere or drop it.

### D2 — Operator recovery with the storefront stopped is its own change

Filing a seller's `delivery_end`, or sending its notice, for a deal whose storefront is
not running is a storefront command, designed in
`recover-deals-from-the-storefront-cli`, which is deferred. It is large — an evidence
export, a client method, a command, a durable command envelope and a rule for a filing
that overlaps the restarted storefront's own — and nothing here needs it: a buyer's
protection is its own stop and a case, and a seller whose storefront is down ends the
lease at the site and lets the restarted storefront file
(`docs/operator-handbook.md`, "Leases the storefront has not delivered").

Rejected: keeping it here, where the largest item with no named user would hold the
fixes; and an unowned roadmap row, which would drop the design already worked out for
it.

### D3 — A pending release is cleared at the site

A deal listed `ending` with `release_pending` is cleared at its site, through the
provisioning service's administrator API: `retry-release` re-observes a teardown that
has since finished, and `force-release` returns the capacity on the operator's word,
with a reason and evidence. Either leads the service to deliver the capacity-released
event the storefront records. A site that no longer serves listings does the same: it
runs its provisioning service to answer those requests. The storefront gains no command
for it. `docs/operator-handbook.md`, "A deal ending on a pending release", already gives
the procedure; this change keeps it current with D11's code.

The site is the party that can see the host and that owns the lease's release, so it is
where an operator's assertion belongs
(`docs/guidance/engineering/adversarial-design.md`, "One party decides each thing").

Rejected: a seller command acknowledging physical recovery at the storefront. It would
add a command kind, a client method and an audit record for an assertion the site
already records, made by the party that cannot check it. Rejected too: recording a
condition under which to revisit, since a site can always run its provisioning service
again.

### D4 — The funding timer is `end-delivery-when-funding-runs-out`'s

This change builds no funding timer. When a deal's delivery ends for want of funds is
calculated by one rule from what the deal has funded, for every class of deal, and
`end-delivery-when-funding-runs-out` holds it. Until it lands, a running rate deal's
funding end reaches end service only as the payment authority's recorded stop, as
`deal-lifecycle`'s companion states under "Current limits".

Rejected: a seller's opt-in timer for rate deals here. It would be one of several
mechanisms each ending delivery for its own category of deal.

### D5 — The late-anchor row is `enforce-delivery-deadlines-at-the-site`'

The row in which a storefront commits with a later anchor than the payment authority's
approval, the site enforces the longer physical deadline, and the buyer's case is ruled
non-delivery at the accepted deadline needs a delivery deadline the site enforces.
`enforce-delivery-deadlines-at-the-site` builds that, so it runs the row. Here the row
would make this change wait on another.

### D6 — The dispute authority rules a payee's earlier-end revision, identified from its own record

The storefront files a changed claim at once, as a plain `delivery_end` filing; the
dispute authority recognises it as a revision from its own record of the Agreement's
cases, rules it mechanically, and nets it against what earlier cases applied. Nothing
new goes on the wire.

What the dispute authority owes, recorded in `deal-lifecycle`'s companion under
"External authorities" and in the roadmap's Goal 8 row:

- **R1.** A payee-endorsed `delivery_end(cause=payee)` filed on an Agreement holding an
  earlier `delivery_end` case is a revision of the latest such case, in the order the
  authority accepted them, when its `ended_at`
  is no later than that case's claim, whichever party filed it. A revision is ruled
  mechanically, outside the once-per-Agreement guard, at most once per revised case. A
  claim with a later end, or one the payee did not endorse, goes to an operator.
- **R2.** A revision's effects are its own claim's, net of what every earlier case on
  the Agreement applied: rate stops and reversals as today, once parts only the
  unserved share not already reversed, the premature-stop penalty at most once per
  Agreement. The operator default nets the same way.
- **R3.** A revision is accepted and protected at once and ruled only after every
  earlier case on the Agreement has closed or applied all its effects.
- **R4.** The authority's advertisement says so — `automatic_rulings` takes a new value
  — and its published vectors carry a trace of a payee revision ruled against an
  earlier mechanical ruling.
  As published, `automatic_rulings` is a structure, not a single value: its
  `delivery_end.revisions` member advertises mechanical revisions (cause `payee`, an end
  no later than the latest earlier claim, ruled once earlier cases are closed or
  applied), absent for an authority that rules none, and its trace is
  `payee-revision-after-payee-ruling` (recorded at closeout from section 5e's vendoring).

Rule R1 keeps the authority's endorsement principle: it rules automatically only on a
claim endorsed by the side it costs, and moving the end earlier costs the payee, who
files it.

In `kit/arkhai-mediation` the adapter drops its "resolved prior rulings" precondition:
it adopts a filed claim equal to its own, and otherwise files at once, keeping a
single-writer reservation per revised request and staying `Pending` only while its own
earlier filing is of unknown outcome. The same path serves the buyer kit, whose
`delivery_end` filed after a seller's case is no longer refused; the authority routes it
to an operator. The filing names no earlier case. While the revision waits
the deal shows `case_open`. Against an authority without R1–R4 the same filing is an
ordinary second case for an operator, so nothing need land first. Deals a 0.4.0
storefront already refused keep their terminal rejection, as "The seller half lists
deals" requires; the operator handbook says how to raise such a deal by hand. Row 3's
lane scenario programs the netted ruling the producer's trace shows, and D14's live
scenario proves the authority's behaviour.

A writer reservation marketplace 0.4.0's adapter recorded names no claim, only an
operation's owner digest, and the record's actors are accounts the adapter cannot tell
apart, since no route says which account a credential authenticates. Once any
`delivery_end` is on the record the adapter cannot tell whether it is that original, so
for such a store the order rests on the caller (22 F1): the storefront's dispatcher sends
a deal's journaled filings in journal order, and a later filing only once every earlier
one is accepted or rejected. Sending in order alone is not enough, since an original whose
attempt fails at its read of the authority never reaches the adapter's order slots, and a
later claim read a moment after would take the first slot. The hold applies to every
later filing, whatever its reservation, and is checked filing by filing, so a later one
goes out in the same pass once the earlier one is answered. An earlier filing pending for
another reason holds it too; waiting for the Agreement's start costs nothing, since every
filing of the deal waits for the same start.
Rejected for it: taking the original's slot before the read, which tangles the slot walk
and equal-claim adoption with the read; telling the adapter its own
account at the authority, which needs a new setting in every storefront and buyer for a
compatibility path due to retire; counting the actors on the record, which cannot tell a
seller-filed original from a buyer's case; and an `OperationStore` read, which finds only
the owner digest.

Rejected:

- A repeated case ruled by an operator, the authority netting only its default. Every
  correction waits for a person.
- An explicit `revises` field naming the revised case. Released readers are not owed
  reading it before 1.0, but it adds nothing the authority's own sequence does not
  give, and opens refusals of its own: a case on another Agreement, a case that is not a
  `delivery_end`, a case that is not the latest.
- Waiting in the adapter for the earlier case's ruling before filing. The contract
  admits concurrent cases, and the authority, which knows its cases' state, sequences
  them (R3).
- Keeping `repair required` with a handbook procedure. The deal stays repair required
  and the buyer's remedy rests on an out-of-band request.

### D7 — A leading physical pass, with the per-deal order unchanged

Each cycle first drives the physical end of every deal on its page, then discovers
counterparty cases, then runs each deal's steps in today's order. An end recorded
before the cycle — a site's pushed report, a buyer's `end_delivery`, an administrator's
interrupt, a teardown that failed — waits behind no read; an end a deal's own steps
discover is torn down after those steps, as today. A deal with no pending end costs
one local transaction in the pass.

Rejected:

- Passes over the page with the second physical end after the whole page's authority
  work. An end a deal's own payment read discovers would wait for every later deal's
  reads: with payments answering and the mediation authority timing out, deal 1's
  teardown would wait for 99 timeouts.
- A per-cycle breaker skipping an authority after its first failure. It bounds a
  partial outage too, but adds cycle state and an outage-or-refusal distinction the
  gap does not need.
- Servicing deals concurrently, and a fifth loop for physical ends. The first changes
  the page model and makes ordering harder to prove; the second changes the four-loop
  layout and adds an interval key a release must keep.

### D8 — Every send from the site to a storefront is a step a lane takes

In a lane every state change is a step the harness takes. A request the harness makes
may carry its own effect into the service it addresses; any further delivery from that
service to another is a pausable step of its own. The provisioning service's sends to a
storefront become such steps:

- While event delivery is paused, a command or a stepped watchdog cycle records its
  events and leaves them for the event delivery worker; `POST
  /api/v1/system/event-delivery/run-cycle` delivers them. Unpaused, delivery is inline
  as today.
- A pause holds the sends that start after it is acknowledged. An inline delivery
  already under way when the pause lands may still reach the storefront, and the
  worker's gate goes on counting its timer cycles only (13 F2). The pause serves the
  lanes, which take their holds before any traffic, and an operator present to judge
  what is going wrong; neither needs in-flight sends drained.
- The capacity-reservation watchdog gains a pause and a one-cycle step, through route
  contracts and the provisioning client.
- Every compute lane holds event delivery and the capacity-reservation watchdog for the
  whole module, Alice's provisioning in the VM lane too; stages that wait today for a
  release or a report step event delivery instead.

The rule goes into `docs/guidance/engineering/system-tests.md` and, with the new
holds, `docs/guidance/repository/deterministic-tests.md`. The other ungated sends an
inventory found — the VM settle and payments drive tasks, the introduction mail, loops
unheld before a module's holds, the chain probe's thread, sends a route starts and only
logs, the mediation double's ungated rulings — have no owning change: each change that
meets one fixes it under the written rule.

The rows then hold a storefront back with held loops and held event delivery:

- **Row 2** runs in production's order: the site terminates the lease and its report
  waits; the buyer's `market end --end-now-regardless` is answered by the storefront,
  which has not heard from the site, and the buyer kit files its case with the
  storefront's concurrence; event delivery and servicing are stepped, the storefront
  records the site's earlier end, by the pushed report or its lease read, and files the
  payee's revision (D6). The row does not observe which of the two brought the end: a
  report for a reservation no storefront holds parks the site's lease-end destination
  (an unowned row in `openspec/changes/README.md`), and the typed lease-end callback is
  proven at application integration (60 F1). The storefront's return
  from a real outage — rebuilt over its database, reading the site's lease — is proven
  at application integration.
- **Row 12** holds the storefront's loops throughout. The buyer stops at the payments
  double and files its case through the harness's dispute adapter, since `market end`
  files only after the storefront's acknowledgement and no buyer command files on a
  running deal.
- **Row 12b** holds nothing more: the storefront contests with its `available` record,
  the buyer's case carries its watchdog's observation, and the row asserts both evidence
  classes in the case record.

Rejected:

- Held loops alone, rows reshaped around them. The site's report would race the
  buyer's end, and the release stages would keep waiting on a timer.
- Draining inline sends at the gate: pause and inline admission sharing one gate, the
  worker at its gate only once every inline delivery admitted before the pause has
  finished (13 F2). Its guarantee covers a pause taken under traffic, which neither the
  lanes nor an operator's pause needs, at the cost of a second count and its tests.
- Gating every ungated send the lanes meet in this change. Three further subsystems,
  none needed by these rows.
- A follow-up change owning the rest. It would go unprioritised and make every other
  change hesitate to fix what it meets.

### D9 — Each row runs once in the VM lane, and in bare metal where bare-metal code is on its path

`docs/guidance/repository/family-kits.md`, "Sibling domains behave alike", asks the
domains to behave alike; `docs/guidance/engineering/test-levels.md` asks for the fewest
system tests covering a cross-service contract. One lane proves the shared code — the
kit servicing cycle, end service, the seller's list, the mediation adapter, the compute
delivery path — and both lanes prove what differs: site-report recovery, the physical
end, the buyer CLIs and each storefront's refusal of the seller's notice `deals
preempt` sends, the command's own handling of that refusal proven at application
integration. The scenario table gives each
row's lanes. The bare-metal lane gains the twins of the VM lane's two rate dispute rows.

Rejected: every row in both lanes, which mostly re-proves shared code; the VM lane plus
only the two twins, which leaves bare metal's buyer CLI, the bare-metal storefront's refusal of a notice and site-report
recovery unexercised by the new rows; and leaving bare-metal rows to
`qualify-per-period-bare-metal-and-setup-charges`, whose design is live twins and
documentation.

### D10 — Setup rows run on a lane-only setup declaration

Each lane storefront that runs a setup row declares `setup = true` in its lane
configuration only, beside a lane option whose clause prices a setup amount; every other
row keeps today's setup-free option. This follows the lanes' declaring `charged` and
`returned` before either was supported. No shipped example or document changes, and
"Setup returns by delivered for either cause" stands until
`qualify-per-period-bare-metal-and-setup-charges` rewords it; that change's design
records this decision and adds live twins only for the setup rows that reach an
authority.

Rejected: moving the setup rows to that change, which would add lane work to a design
of live twins and documentation; and dropping the setup variants, which would leave no
setup reversal crossing from the authority to the payer.

### D11 — The list names an unanswered filing with a fifth code

`EndingCode` gains `filing_unanswered`, with the text "A filing of the deal's own has
no answer from the dispute authority." in `ENDING_TEXT`, as the four codes arrived. The
list computes it at read time from the journal: a `delivery_end` filing intent whose
outcome is neither accepted nor rejected — unsent, waiting for the Agreement's start,
pending or unknown. A rejected filing already shows repair required; a revision is
accepted at once (D6) and shows `case_open`. Other intents do not count: `terminate` and
`truncate` are `release_pending`'s, billing is `payment_running`'s. The startup report
of unserviceable deals applies the same rule.

```json
{"negotiation_id": "n-123", "state": "ending", "ending": ["filing_unanswered"],
 "filings": [{"intent_ref": "9f2c…", "outcome": {"status": "pending",
   "reason": "delivery-end filing has not been attempted"}}]}
```

The code is an incompatible step of `kit/deal-lifecycle-contracts`, shipped with the
seller client that reads it; until 1.0 a released client is not owed reading a later
storefront.

Rejected: folding the condition into `case_unobserved`, which would misname a case that
does not exist; and persisted completion state, tables no reader needs.

### D12 — Consequences and conventions

- **The deltas modify the landed requirements**, so each rule is stated once:
  `deal-lifecycle`'s servicing order (D7), seller's list (D11), filing identities and
  revised cases (D6); a `physical-provisioning` requirement for its sends (D8);
  `test-compatibility`'s module holds (D8), the remaining rows (D9, D10) and the live
  verification (D14).
- **Rulings are programmed, effects executed.** A row's ruling is a rule the scenario
  installs, its basis, delivery end and effects those the producer's published trace
  gives; the double executes `stop`, `reverse` and `penalty` over the payments engine
  (`docs/guidance/engineering/test-doubles.md`, "A double mirrors its producer"). Where no
  trace rules an effect in the state a row reaches it — the ruling's stop on a part the
  payer stopped first, a penalty on a delivered deal's setup charge — the netted amount is
  the double's execution (a stop's reversal of what was charged past it, a penalty's
  reversals of what each part holds in mandate order), and the row names it unqualified
  against the dispute authority; both gaps are unowned work in `openspec/changes/README.md`
  (44 F1). A row
  that steps servicing while a ruling waits gates it with `pause_before_effects`.
- **Row 4 is proven at integration**, in `domains/compute/delivery/tests/integration`.
- **Compatibility** is owed to `marketplace-v0.4.0`. Persistence: none. Wire: D11's code;
  the mediation filing is unchanged; the provisioning routes are additive.
  Configuration: none. Pausing event delivery now holds inline delivery too, which the
  operator handbook notes.
- **Diagrams.** Pairs 00, 02, 03 and 05 are redrawn to the settled design; 06 stays for
  `end-delivery-when-funding-runs-out`. At closeout the pairs that draw the product are
  promoted to `docs/development/diagrams/` and cited from `deal-lifecycle`'s companion.

### D13 — Implementation cadence

Two rounds, then a pause:

- **Round 1**, two sessions, in either order or together: the kit fixes — D7's pass,
  D11's code through contracts, client and kit, D6's adapter — with their library and
  application integration tests; and the provisioning refactor with the lane holds —
  D8's paused delivery, the watchdog's pause and step, both lanes' holds, the existing
  stages stepping event delivery, and the rule in the guidance.
- **Round 2**, two sessions: the VM lane's rows with the setup option and D14's live
  verification scenario; then the bare-metal lane's rows and twins.
  Its first session found the VM rows too large for one session; on the owner's standing
  direction that the plan may split a round's sessions whenever a session asks, the round's
  remaining work runs one session per plan section, the VM rows first, the bare-metal rows
  after the VM rows whose stages they share.
- **Pause**: the coordinator's live verification evidence (D14), then pre-closeout and
  closeout. The plan gives the pause a section of its own, implemented as a round of one
  session that runs no scenario: it confirms the coordinator's summary and commits it.

### D14 — The revision's live verification is run by a coordinator, and closeout waits for it

This change writes the revision's live verification scenario in the VM live
verification, extending the live seller-filing scenario on a deal of its own and
sharing one assertion with row 3's lane twin: basis `payee_filed`, `end_delivery` at the
earlier instant, a stop whose reversal covers only the earnings between the two ends,
no penalty under an option stating none, the case closed. The run cannot show that a
premature-stop penalty is taken at most once across two payee rulings, since its option
owes none, and no lane can, since the lane double computes no ruling; that rests on the
producer's `payee-revision-after-payee-ruling` trace and on the shared assertion's unit
cases with a penalty (70 F1). Its topology requirement is a dispute authority
advertising R4's `automatic_rulings` value; it reads the advertisement through a new
`describe` method on the mediation client, over the authority's public description
route, and leaves the observation unproven without it.

The change does not run the scenario. A coordinator deploys the change and a dispute
authority meeting R1–R4 to a prepared topology, runs it, and writes the evidence into
this change as a sanitized summary naming no host, project or path, each observation
made, failed or unproven (`docs/guidance/engineering/system-tests.md`), at
`docs/attachments/converge-ongoing-compute-leases/live-verification.md`, as
`switch-on-hosted-per-period-vm`'s live verification summary is kept. The change takes
the evidence in good faith. Closeout waits for it, so the change reaches closeout only
once R1–R4 are deployed. The other live twins of rows here stay with
`qualify-per-period-bare-metal-and-setup-charges`.

The lane rows that program a revision's ruling, and this scenario's reading of the
advertisement, use the dispute authority's publication carrying R4 — its `automatic_rulings`
value and its revision trace — vendored into `kit/arkhai-mediation` as its
`schema/SOURCE.md` says; the vendored schema admits only the published value, so until
that publication exists those rows and the scenario wait for it, and the plan puts them
last in each lane's work.

Rejected: writing the scenario here and leaving its run to that change, closing out on
lane-double evidence; and leaving the scenario wholly to that change, which would
separate a twin from the row whose assertion it shares.

## Open Questions

None.

## Scenarios and evidence

Rows keep the numbers the diagrams use. Every row runs against the lane doubles on lane
time, each on a deal of its own, with every lane timer held (D8), and is lane-double
evidence; D14's scenario is live evidence the coordinator supplies.

| # | Row | Runs today | Remains | Lanes (D9) |
|---|---|---|---|---|
| 0 | On-demand baseline, ended by the buyer's stop | Both lanes | A setup part beside the rate (D10) | VM |
| 1 | The buyer ends while the payment authority is unreachable | — | The buyer journals its stop and retries it under one key, sends `end_delivery`, keeps the signed receipt and files `delivery_end(cause=payer)` with it; billing runs until the stop lands | Both |
| 2 | The site ends a lease the storefront has not heard of | — | The site's report held; the buyer's `market end --end-now-regardless` and case; the site's earlier end recorded late, by the pushed report or the storefront's lease read; the storefront's payee revision ruled mechanically and netted, its stop and the Agreement's first penalty (D6, D8); release proven apart | Both |
| 3 | Authority effects interrupted | A lost filing answer and a held ruling's resend, on once-only deals in the VM lane | The same on a rate deal; earlier evidence after a filed end, the revision ruled as the producer's trace shows (D6) | VM; live twin (D14) |
| 5 | An undelivered rate deal passes its delivery deadline | At integration, with the payment read the deadline waits for | The filing at the Agreement's start and the ruled return, setup included (D10) | VM |
| 7 | Spot preemption with notice | Both lanes | The buyer's earlier stop during the notice | Both |
| 8 | Activated, never available | — | Both orders of "Non-delivery is established at the delivery deadline": no start sent, refused; a start accepted before the deadline standing as history, the ruling returning what the rate earned; the setup variant (D10) | VM |
| 9 | Maximum term | Both lanes | A late start; an end inside a period | VM |
| 10 | Seller emergency | An on-demand seller's filing ruled with a stop and the penalty, in the VM lane | The storefront's refusal of the on-demand notice `deals preempt` sends, naming `delivery_end` (both lanes); a spot seller's filing and the cap's other ends, the setup charge alone held among them (VM) | Both / VM |
| 12 | The seller never files | — | Storefront loops held throughout; the buyer's stop and its case from the accepted Agreement and kept evidence are the whole remedy (D8) | Both |
| 12b | Availability asserted | — | The storefront contests with its `available`; the buyer's case carries its watchdog's observation; both evidence classes in the record | Both |
| 13 | A case over paid-out money | A once part, in the VM lane | A rate part: the filing accepted, the part `not_held`, no money moved | VM |
| — | The VM lane's two rate dispute rows | VM lane | Their twins | Bare metal |

Rows no longer here:

| # | Row | Where it went |
|---|---|---|
| 4 | A stop between start and disclosure | Proven at integration (D12) |
| 6 | Funds running out | Runs in both lanes. Its variants under a funding timer left with the timer (D4) |
| 11 | Receipt key rotation across a running deal | No change owns it: a key change is a drained cutover, and re-anchoring is tabled in Goal 8's unowned work |
| 12a | A late anchor against a site-enforced deadline | `enforce-delivery-deadlines-at-the-site` (D5) |

## Verification

Provisional levels, for planning and review to confirm:

- The leading physical pass and the list's accounting: library integration in
  `kit/deal-servicing/tests/integration`, beside `test_servicing_order.py`.
- The revision path: library integration in `kit/arkhai-mediation` against the
  producer's traces, the revision trace once vendored.
- Paused inline delivery and the watchdog's pause and step: application integration in
  the provisioning service.
- The storefront's return from an outage, and all three servicing fixes through the
  typed lifecycle client: application integration in each storefront.
- The new holds: `e2e-tests/tests/unit/test_scenario_lane_holds.py`.
- The rows: system level, lane-double evidence.
- The revision's live verification: live evidence supplied by the coordinator (D14).

## Implementation notes

What implementation found that explains the code's shape, moved here from the completed tasks' notes at closeout, by plan section.

### Section 1 — The servicing pass and the unanswered-filing code

- A deal with a pending end meets three physical ends per cycle: the leading pass's and the two in its own steps. A test counting physical ends counts all three.
- `kit/deal-lifecycle-client` interprets no ending code and renders reasons through `DealSummary.ending_reasons`, so a new code changes the contracts alone.
- The dispatcher's wait for the Agreement's start is never journaled, so the list sees a filing waiting for the start as an unattempted intent and names it `filing_unanswered`.
- The VM storefront's `test_lifecycle_ends.py` harness has no dispute credential and its `make` harness mounts no administrator cycle route, so cycle cases there step the composed `VmDealLifecycle`. The bare-metal `harness` fixes the Agreement's start at acceptance; a case needing a later start goes through `recurring_world(clock=...)` or the VM harness's `start`.
- `change-workflow run test-before` cannot show a storefront test failing before a kit change while the checkout's `.dist` holds the newer kit wheel, since the base's lower bound resolves it; such behaviour is shown failing at the kit.
- A relock after a kit contracts bump touches every lockfile resolving it; `make dist-ci-kits` then `make dist-domains` rebuild the wheels the storefronts' suites install, the VM storefront pinning the bare-metal storefront exactly. Pre-commit validates a fixed tree: an edit during its run, `tasks.md` included, aborts the evidence run.

### Section 2 — A revised `delivery_end` filed at once

- A claim's writer reservation is `mediation-delivery-end:<sha256([identity, fixed request])>`, owned by the digest of the operation key and filing, and the filing's idempotency key is the same claim digest. The caller's claims hold numbered slots, `mediation-delivery-end-order:<identity>:<n>`, in the order it first sent them: a claim walks them until it finds its own or takes the first free one, and a slot held by a claim not yet on the authority's record answers `Pending`. An earlier claim of unknown outcome holds back every later one because a later claim accepted first would reverse the order in which the authority reads them as revisions.
- A store marketplace 0.4.0 (kit 0.3.1) wrote holds one writer per Agreement, an owner digest, under `mediation-delivery-end:<identity>`; any other store holds the marker `slotted` there, written by the first claim to look, which is how the adapter tells the two apart. The durable keys live in the caller's existing operation store, so no store table changes.
- No path answers `repair required`: a filed entry is a verified signed record whose claim the schema requires, and the adapter's own refusals are those of an invalid request.
- A refused earlier claim cannot release its slot: `OperationStore` answers only whether a key holds a digest, and reading an absent key writes it, so the adapter cannot tell a refused claim from one of unknown outcome. The storefront's refusal is terminal and lists the deal repair required; the buyer kit files one claim.
- The dispatcher's order (22 F1) closes a hole the adapter alone leaves: an original whose attempt fails at the adapter's read of the authority never takes its order slot, so a later claim read a moment after would take slot 0. A `test_semantic_filing.py` case pins the adapter's half (the original's retry takes slot 0 after the buyer's case and holds the changed claim while unknown) and passes before and after the fix.
- `describe()` returns validated schema data, not a generated model, since the kit keeps advertisements as validated data; `_request` and `describe()` validate through a shared `_document`. `docs/attachments/vm-end-classification/readiness.py` reads the same `GET /` route.
- The buyers' `arkhai-kit-arkhai-mediation` bounds stay `>=0.3.1`, no buyer code having changed; the relock moves their locks to 0.4.0.
- The mediation contract fake signs with the vectors' key only: a harness whose Agreement names another `record_key` reads none of its records, which is why the bare-metal `harness` publishes the mediation contract's own authority (`_option()` in `test_payment_settlement_client.py`).
- The storefront's list reflects the authority view the cycle's read saved, and that read precedes filing dispatch, so a case a cycle filed is listed after the next cycle.
- Both revision tests run on `injected_source`, the VM Agreement starting at its instant (`start=`), and record the deal's availability themselves, since neither harness's delivery double records it.
- Only the rejection-path route sweeps in `test_administrator_reach.py` build the lease-end request by hand; everything else sends through `notify_lease_ended`, whose route and operation `test_lease_end_route.py` holds equal to `LEASE_ENDED_CALLBACK`.

### Section 3 — The site's sends to a storefront held by a pause

- A `release_failed` transition records a lease-end report as well as its `provisioning.lease_release_failed` event, so a stage that fails a release with event delivery held has a report waiting for its next step; the retry-release case reads only what reaches the peer after the pause for that reason.
- `expire_due_holds` reports nothing, so the capacity-reservation watchdog's run-cycle route answers `WorkerPauseResponse` and `contracts/system.py` is unchanged. Its timer waits out its interval on an event a pause sets and reads its gate again after each wake.
- The service's integration harness composes the capacity-reservation watchdog but runs no timer task, so timer behaviour is proven at unit level, the cycle held on an event as the convergence watchdog's gate tests hold it.
- The provisioning client and contracts change together: `make dist-compute-provisioning-client dist-compute-provisioning-service`, then `make lock`, rebuilds what the service and e2e suites install.

### Section 4 — The lanes hold the site's sends

- The shared `Stage11b` steps event delivery without asserting the hold because real-host modules no lane selects reuse it with no hold; a manual cycle waits for a timer cycle of the same consumer, so the read after it is current either way. A stage that runs only in lane modules asserts the hold.
- Stages reading a deal's site reports after a servicing step (Stage12b, Stage12d) need no delivery step: the storefront's recovery reads the report back from the lease in that cycle. With the lease-end destination parked after the first report for a reservation no deal holds, no stage relies on a pushed report.
- The capacity-reservation watchdog has no read-back helper, since no stage depends on it beyond the module rule; the provisioning service's status takes both workers as required.
- `buy.py`'s comment states that a storefront may answer the settle request before dispatching fulfillment, as the VM storefront does for Alkahest.
- The lane stacks' project names can be overridden on the `make` command line (`E2E_VMS_PROJECT`, `E2E_BARE_METAL_PROJECT`); the host ports (8545, 8080, 8081) and the bare-metal stack's `anvil` container name are fixed, so no other lane may run on the host meanwhile.

### Section 5 — The VM lane's rows and the revision's live verification

- A setup-priced row's mandate holds the setup's once part at index 0 and the rate part at
  `RateTerms.rate_part` (1). The VM buyer's "Initial reserve" excludes the setup charge,
  which it prints as "Setup once charge"; the payer's drop at approval includes both.
- `test_domain_stack_configuration.py` already drops the lane's `rate_servicing` table
  from its comparison with `storefront.bob.toml`, so the lane-only `setup = true` needed
  no change there.
- The late-start row is one module for the plan's "a late start and an end inside a
  period": the late start is what puts the Agreement's end inside a period.
- `market-storefront deals preempt` signs with the storefront's own configured signer and
  settings, which the harness container does not hold, so the lanes send the notice
  through the typed seller lifecycle client the command calls, as the preemption row
  sends its notice.
- Each lane module's host in `host_registry.py` declares a GPU model of the registry's
  filter spec no other module declares, so its listing resolves to its own resource.

### Section 5a — The VM lane's remaining servicing rows

- The create gate (`Stage07a`) held past the deadline gives an undelivered deal, not an
  activated one; holding `available` back after activation needs a payments-double
  `drop_response_after_commit` rule. Scoped to the seller's snapshot reads of the
  transaction, on which every delivery phase is authorized, it holds delivery at the
  billing start's authorization; scoped to the `start` event, just past it.
- A rule holding delivery back is removed only once lane time has passed the deadline, so
  no unheld drive can deliver before it and the servicing step's payment read is made
  after it. No route says when the storefront read, so this is arranged, not observed.
- `PAST_THE_DEADLINE_SECONDS` puts lane time a minute into the second period: the
  deadline (300 s) falls inside the first, and the first period's earnings are what a
  never-available started row's ruling returns.
- A ruling rule that states no `delivery_end_at` records the end at the ruling's time.
  The seller-filing row's ruling states none and matches its claim's end only because the
  ruling is recorded when the filing arrives; a mechanical ruling of a claim with an
  earlier end states the claim's end, as `NonDelivery07` does.
- The storefront records a ruling's delivery end earlier than its own recorded end as the
  deal's end: the ruled end at the Agreement's start replaces the non-delivery recorded
  at the deadline, classified `ruling`.
- A non-delivery row's `market buy` never sees its settlement ready and keeps polling;
  the purchase's cleanup stops it, and no stage reads what it would end with.
- The re-drive's report after the deadline counts no delivery driven, which is how
  `Unstarted09` and `Unavailable09` show no start or disclosure sent; that admission would
  refuse one is end service's library evidence.

### Section 5b — The VM lane's buyer-end and lost-answer rows

- Row 1's buyer end is the immediate surrender, `market end --end-now-regardless`: only
  that path (`kit/deal-lifecycle-buyer`'s `end_delivery`) yields the storefront's receipt
  and a `delivery_end(cause=payer)` filing; a normal rate stop files nothing. Its exit
  status follows the surrender alone, so it succeeds with the stop and the filing still
  unknown or pending, and re-running the same command resumes both.
- The payments double's `unavailable` rule is a whole-double outage (`match: {}`) that
  runs no request, the only outage the controls admit; while it stands the mediation
  double cannot protect a filing either, so a filing answers `protection_incomplete` and
  waits. A transport fault scoped to one caller's events is `drop_response_after_commit`,
  which commits.
- A lane cannot show the request identity a stop's resend went under: payments answers
  any stop on a stopped part with the stop it holds, so a resend under a fresh identity,
  or no resend at all, looks the same. A reverse would show exactly-once delivery (a
  second one moves money); a stop does not. A retried filing likewise looks like a first
  one at the mediation double, which holds one case either way.
- A ruling rule acts only on the case a matching filing reaches. After a lost answer the
  storefront's adapter adopts the case it reads on the authority's record for the same
  claim and files nothing (a refusal rule for any filing on the transaction, installed
  for the step, matches none), so the adopted case is ruled by an operator decision
  (`decide`) in the rule's shape.
- With a stop and a ruling's end at the same instant the storefront keeps the buyer's
  surrender as the recorded end (`Unreachable14`), where an operator's end gives way to
  the ruling (`SellerFiling11`).
- Payments counts a period earned only once it completes: a minute into the second
  period a running part has earned one period and holds the second reserved.

### Section 5c — The VM lane's seller-emergency and paid-out rows

- The lane's spot option states no `premature_stop_penalty`, since the preset sets one
  only where no seller stop is entitled; `premature_stop_penalty` therefore reads an
  absent term as zero. `require_state` reads a zero as unset, so a stage gating on the
  penalty would skip under the spot option; the seller-filing stages gate on
  `_ruling_installed` instead.
- The on-demand preset's penalty is 24 periods' price (6,000,000), so the existing
  seller-filing row already binds the cap on the rate part (its penalty takes the one
  period held after the stop's reversal); a second setup-free deal would re-prove it, so
  the binding end runs on the setup-priced option, where a capped penalty takes from a
  once part as well, as `payee-filed-undelivered-capped-penalty`'s penalty takes a once
  part's remaining hold.
- A penalty above every holding takes everything held, so no amount shows the order
  parts are taken in; the rows claim the amounts only.
- The payments engine refuses to extend a stopped part holding nothing
  (`hold_not_extendable`), which the mediation double reports `not_held` with the reason
  read from the part's amounts, and extends a running rate part holding nothing; a
  paid-out case therefore needs the part stopped first.
- The paid-out row moves lane time 15 days on (`afterStop` the dispute window); modules
  after it on a stack start there, as after the hold-passed module.
- Kept as they are: `rate_servicing_stages._the_part` reads the one part, since no setup
  row uses the stages calling it; the setup part's index stays `0` as `RateTerms` defines
  it; the setup part's refund is not compared, since a once part owed from approval
  refunds nothing.

### Section 5d — The VM lane's absent-seller and contested-evidence rows

- A deal's delivery needs the delivery re-drive and `Recurring06`'s servicing step, so
  row 12's storefront is held from the rate part's start, not from the purchase, and the
  storefront's billing start precedes the hold.
- Row 12 steps the storefront once after the remedy is shown: left unserviced, the
  deal's ruling and site end would run on the storefront's resumed timers or in a later
  module's servicing step, outside the module that made them. Any row that leaves the
  storefront unstepped steps it before the module ends for the same reason.
- A lane cannot make the storefront unreachable (D8), so the shipped buyer's `market
  end` sends its courtesy hint and the held storefront, which still answers its routes,
  records the payer's end without filing.
- The buyer's own evidence store is readable in the harness's process while the
  in-process buyer's profile is set (`arkhai_vms_buyer.evidence.evidence_store()`). An
  `EvidenceItem`'s `body` is held decoded on the model and base64 in its JSON, so the
  filed item is compared to the kept observation as JSON, not byte for byte.
- Building the buyer's evidence envelope through the mediation kit was rejected: the
  kit packages only the seller's evidence (`build_append`, naming the seller as
  producer), so the harness's `market_evidence` copies the envelope's format, recorded
  in the unowned row.
- The contest's `available_at` is the rate part's start because lane time is held
  through activation, availability and the rate start, so all three share one instant.

### Section 5e — The VM lane's revision rows

- The producer changed its v1 interface in place before its 1.0.0: `automatic_rulings`
  became a structure, so the single-string form is refused with no compatibility path.
  Every earlier trace in the refreshed vectors keeps its records, effects and snapshots;
  its first filing makes one payments call fewer. `make generate-models` changed
  nothing, `Description` not being a transport model.
- `make check-version-bumps` holds one bump per change, so a kit or tool already bumped
  by an earlier section takes no second bump.
- Under the on-demand preset the first ruling's penalty (24 periods) takes every
  holding, and payments then refuses to extend the stopped part
  (`hold_not_extendable`), so a revision is `not_held` and dismissed with no reversal
  to show. Row 3 and the live twin therefore run on the spot option, where "no second
  penalty" is shown as the revision carrying no penalty effect.
- `assert_payee_revision_ruled` holds only a deal whose only part is the rate part,
  since both revision traces also reverse once parts' unserved shares, which it would
  refuse as a `reverse` effect.
- Where the first filing is ruled before the part earns past its claimed end, its stop
  reverses nothing and the revision's reversal is what the stop settled less what a stop
  at the revised end keeps; where it earns past it first, as in
  `payee-revision-after-payee-ruling`, the earlier stop's reversal is netted. The
  assertion holds both.
- The mediation lane double's earlier stop rule reversed what the part earned beyond a
  stop at the ruling's time, capped at what it held, without netting earlier reversals:
  on the producer's trace it gave 300 where the trace reverses 200. The fix nets by
  amount, not by which earnings each reversal returned.
- The cycle's saved read of the dispute authority precedes its filing dispatch, so the
  servicing step that files a revision lists it `case_open` only on the next step.
- In a live topology the earlier failure needs the site's event delivery and the
  storefront's servicing held, or the storefront hears of the termination before its
  own end. A description the vendored schema refuses raises `MediationProtocolError`.
- The double's stop-rule netting was treated as a fix under D12's "effects executed",
  not a decision, so it has no promotion-record row or proposal clause.

### Section 5f — The revision's live verification scenario

- The advertisement is read as a prerequisite before any hold or purchase: the
  registry's descriptor recommends the authority whole, `params` included, so reading it
  after the purchase on the premise that only the Agreement states it whole was
  rejected. The bought Agreement's pin is still checked in `LiveDispute07`.
- Only the vendored schema's own refusal counts as an unmet requirement; other
  `MediationProtocolError`s (a description naming another authority, a body that is no
  JSON) and error statuses are raised, since they are faults, not an authority lacking
  revisions.
- The revision's claimed end is the site's end as the storefront recorded it, read
  after the event-delivery step, so no harness clock is compared with the site's.
- The live module needs the provisioning service's event delivery held and stepped,
  which only this repository's provisioning service offers.
- The term must outlast the second period's end plus `LIVE.POLL_BOUND_SECONDS`, since
  the seller files only after two periods are held; a short period needs a poll bound
  below it.

### Section 6 — The bare-metal lane's rows and twins

- A bare-metal rate row names no host registry entry, pool or GPU model: its conftest's
  driver seeds a whole machine and a pool override of its own. A new rate-servicing row
  is a module beside `test_preemption.py`, its `RateRow` stating the notice, and an entry
  in the both-lane or a domain's own map of `ORDERS` in
  `tests/unit/test_recurring_purchase_stages.py`; a rate-dispute row on an option other
  than on-demand adds a `rate_row`, as `bare_metal/rate_servicing/conftest.py` has.
- The bare-metal lane target reads `E2E_BARE_METAL_MODULE` and
  `E2E_BARE_METAL_PROJECT`, not the VM lane's `E2E_MODULE`.
- The lanes send the seller's notice through `SyncSellerLifecycleClient.notice` rather
  than running `deals preempt`, because the command builds its client from the
  storefront's configuration files and `ARKHAI_IDENTITY_CREDENTIAL`, and running it in a
  lane would need the storefront package as an `e2e-tests` dependency with its settings
  pointed at the lane. The refusal itself is the kit's shared `SellerServicing` rule, so
  the bare-metal row shows the storefront routing the notice to it; the command's exit
  on that refusal is proven at application integration for both domains' CLIs.

### Section 6a — The bare-metal lane's dispute twins and buyer rows

- The rate-dispute stages are shared by both lanes in `helpers/rate_dispute_stages.py`
  because every stage body agreed across the domains; they reach the domain only through
  the row's `RecurringPurchaseDriver` and shared helpers.
- The two storefronts carry out the administrator's end and the buyer's surrender as
  they record them (each storefront's `interrupt` and the kit's `end_delivery` route
  call `drive_physical`). Only the payer's end recorded on a stop's hint differs: the
  bare-metal storefront's peer handler in `lifecycle.py` carries it out at once, held
  loops notwithstanding, while VM carries it out at the next servicing step. A stage
  reading the site between the hint and a servicing step would see the two lanes differ;
  no shared stage reads it there, and `begin_teardown` reads the same state after a
  servicing step in both lanes.
- No stage order names the dispute stages, so a separate twin check holds every module
  in `bare_metal/rate_dispute/` to the `vms/rate_dispute/` module of the same name, in
  run order, the domain's listing stages excepted; a bare-metal row with no VM twin of
  its name needs an exemption there.
- The rate-dispute markers stay one per lane (46 O1): each lane selects its scenarios by
  marker over the whole tree, and every scenario family pairs a marker per lane.
- The in-process bare-metal buyer is `in_process_buyer(cli,
  command_module=arkhai_bare_metal_buyer.cli)`, its evidence store
  `arkhai_bare_metal_buyer.evidence.evidence_store()`.
- The adapter cannot tell a claim the authority refused outright from one of unknown
  outcome, so the owner chose to state the resulting wait in the delta rather than add an
  `OperationStore` read now; that read is unowned work.

### Section 6b — The bare-metal lane's revision row

- In the revision row the 500000 reversed splits between the revision's stop, reversing
  the second period, and its premature-stop penalty, taking the first; `Revision07` and
  `Revision09b` show the site's end still unheard before the steps, and `Revision12`
  shows it recorded as `termination` after them.
- A bare-metal twin of `test_earlier_evidence.py` (row 3, spot) would need a `rate_row`
  in the rate-dispute conftest; none is planned.
- `change-workflow run pre-commit` refuses its local evidence if the worktree changes
  while it runs, task notes included.

### Section 7 — The revision's live verification evidence

- The change workflow 0.2's citations check reads a bare repository path only when its
  first segment is tracked at the repository's root, and resolves neither a pytest node
  id (`path::test`) nor an elided path; notes name a test's file in full and the test
  beside it.

## Design promotion record

Each `spec.md` named below is written by the archive from this change's deltas.

| Accepted decision | Permanent location |
|---|---|
| D1 scope of the change | none |
| D2 boundary with operator recovery | none |
| D3 a pending release is cleared at the site | operator handbook (`docs/operator-handbook.md`), "A deal ending on a pending release", kept current with D11's code and the paused event delivery |
| D4 boundary with the funding timer | none; the `deal-lifecycle` companion (`openspec/specs/deal-lifecycle/architecture.md`), "Current limits", goes on saying a storefront runs no funding timer |
| D5 boundary with the site-enforced deadline | none |
| D6 the authority rules a revision | `openspec/specs/deal-lifecycle/spec.md` ("Filing identities and revised requests are safe across callers", "Revised cases carry their prior rulings"); `deal-lifecycle` companion (`openspec/specs/deal-lifecycle/architecture.md`), "External authorities" (R1–R4, the live observation) and `deal-lifecycle` companion (`openspec/specs/deal-lifecycle/architecture.md`), "Buyer surrender and cases" (the adapter's filing and the dispatcher's journal order); `ROADMAP.md`, Goal 8 (`docs/development/ROADMAP.md`); operator handbook (`docs/operator-handbook.md`), "What each dispute outcome shows"; release handbook, "Compatibility to retire" (`docs/release-handbook.md`), the 0.4.0 writer reservation |
| D7 leading physical pass | `openspec/specs/deal-lifecycle/spec.md` ("Each deal's servicing steps run in one kit-owned order"); `deal-lifecycle` companion (`openspec/specs/deal-lifecycle/architecture.md`), "Package and counterpart boundaries", and `deal-lifecycle` companion (`openspec/specs/deal-lifecycle/architecture.md`), "One end instant, transactional admission" |
| D8 the site's sends are lane steps | `openspec/specs/physical-provisioning/spec.md` ("A storefront hears from its site only through steps a pause holds"); `physical-provisioning` companion (`openspec/specs/physical-provisioning/architecture.md`), "Operator events" and "Lease-end report delivery", with its configuration (`openspec/specs/physical-provisioning/configuration.md`); `openspec/specs/test-compatibility/spec.md` ("Scenarios hold shared services for the whole module"); `test-compatibility` companion (`openspec/specs/test-compatibility/architecture.md`), "Lane time and the doubles' controls"; `ARCHITECTURE.md`, "Operator lifecycle controls" (`docs/development/ARCHITECTURE.md`); `system-tests.md`, "A scenario is a sequence of state changes" (`docs/guidance/engineering/system-tests.md`) and `docs/guidance/engineering/test-seams.md`; `docs/guidance/repository/deterministic-tests.md`; operator handbook (`docs/operator-handbook.md`), "Pausing and stepping the delivery worker" |
| D9 which lane runs which row | `openspec/specs/test-compatibility/spec.md` ("The remaining rate rows are qualified on lane time", "A dispute on a running rate deal is qualified in both compute lanes"); `docs/development/TESTING.md`, "The canonical compute deal" |
| D10 lane-only setup | `openspec/specs/test-compatibility/spec.md` ("The remaining rate rows are qualified on lane time"); `docs/development/TESTING.md`, "The canonical compute deal" |
| D11 the fifth ending code | `openspec/specs/deal-lifecycle/spec.md` ("The seller half lists deals"); `deal-lifecycle` companion (`openspec/specs/deal-lifecycle/architecture.md`), "One end instant, transactional admission"; operator handbook (`docs/operator-handbook.md`), "What each dispute outcome shows", and its drain procedure, step 3 |
| D12 consequences and conventions | each with the decision it follows; rulings programmed from the producer's traces and the double's unqualified execution in the `test-compatibility` companion (`openspec/specs/test-compatibility/architecture.md`), "The in-lane mediation double"; the diagrams redrawn from pairs 00, 02, 03 and 05 in `docs/development/diagrams/` (`rate-deal-baseline`, `rate-deal-site-end-unheard`, `rate-deal-interrupted-effects`, `rate-deal-delivery-deadline`), cited from the `deal-lifecycle` companion (`openspec/specs/deal-lifecycle/architecture.md`) |
| D13 implementation cadence | none |
| D14 coordinator-run live verification | `openspec/specs/test-compatibility/spec.md` ("Rate deals and dispute filings are verified live against a prepared topology"); `docs/development/TESTING.md`, "Live verification"; the coordinator's summary at `docs/attachments/converge-ongoing-compute-leases/live-verification.md` |
| Roadmap currency | `ROADMAP.md`, Goal 8 (`docs/development/ROADMAP.md`): this change's gap row and its name in "Done when" removed; the current state states what landed |
| Campaign index currency | `openspec/changes/README.md`, Goal 8: this change's row; the campaign's dependency graph unchanged, since this change's placement in it is unchanged until archive cleanup |
