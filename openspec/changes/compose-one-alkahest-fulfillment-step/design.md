# Design: compose-one-alkahest-fulfillment-step

## Context

**The step.** An Alkahest deal is settled by an escrow the buyer funds. The seller
verifies the escrow against the plan committed at acceptance, registers the plan's
obligations in the settlement journal and adopts the one the escrow funds. From there
the seller owes one step: deliver, publish a fulfillment statement on chain as a string
obligation referencing the escrow, and bind the attestation's UID as the obligation's
fulfillment. The settlement worker then checks the escrow's condition against that
attestation and collects (`kit/settlement-runtime/src/market_settlement_runtime/servicing.py`,
`SettlementServicingWorker`).

**What the kits hold for it.**

- `kit/alkahest`'s `AlkahestFulfillmentPublisher.publish(condition_anchor, data)`
  submits `data` under the wallet's one transaction lock and reports one of four
  outcomes: `published` with the attestation's UID, `not_submitted` where the failure
  provably preceded the submission, `rejected` where the chain refused it, and
  `outcome_unknown` for everything else, an empty UID included
  (`kit/alkahest/src/market_alkahest/fulfillment_publisher.py`).
- `kit/settlement-runtime`'s journal holds a fulfillment operation per obligation with
  a lease: `reserve_fulfillment`, `defer_fulfillment` (the obligation awaits delivery
  and is due again next cycle), `retry_fulfillment`, `record_fulfillment_submission`
  (the intent, first write wins), `record_fulfillment_publication` (the reference,
  first write wins), `clear_fulfillment_submission`, `complete_fulfillment`,
  `park_fulfillment` and `manual_required_count`
  (`kit/settlement-runtime/src/market_settlement_runtime/runtime.py`). It also holds
  `bind_fulfillment`, which binds a reference with no operation, intent or lease.
- The worker calls a storefront's `on_ready` for an adopted obligation that has no
  fulfillment, and after it returns reads the operation: awaiting delivery is due at
  once, anything else still pending takes the error backoff (`servicing.py`). With no
  `on_ready` the worker reschedules the obligation and does nothing.
- `SettlementJobCoordinator.start` prepares, registers, adopts, and then runs the
  storefront's fulfill hook in an `asyncio` task it holds in memory, binding the
  result with `bind_fulfillment` (`kit/settlement-runtime/src/market_settlement_runtime/jobs.py`).
  The VM and API-credit storefronts are its only callers.
- `kit/alkahest` already depends on `kit/settlement-runtime`
  (`kit/alkahest/pyproject.toml`).

**Bare metal** (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/`).
Settle verify registers, adopts, records the escrow and steps the obligation once
through the worker (`settlement_stages.py`, `verify_alkahest`). The worker's `on_ready`
resolves the servicing of the seller entry the accepted Agreement selected
(`runtime.py`) and reaches `BareMetalAlkahestLifecycle.ready`
(`alkahest_lifecycle.py`), which:

1. reserves the fulfillment operation;
2. completes with a reference the journal already holds, and parks where it holds an
   intent with no reference;
3. calls the fulfillment service's `deliver`, which drives the compute delivery path,
   and defers while the deal is not yet available;
4. builds and stores the deal's lease-ready evidence, records its digest as the
   submission's intent, and publishes the digest through the kit's publisher;
5. on `published` records the reference and completes; on `outcome_unknown` parks; on
   `not_submitted` or `rejected` clears the intent and retries, parking after three
   rejections, which it counts in a table of its own.

Its servicing is built whenever the Alkahest section is configured, enabled or not
(`alkahest_servicing`; `settlement_composition.py`, `configures`). Its system status
reports the journal's parked count (`api.py`). Bare metal composes no coordinator.

**VM** (`domains/vms/storefront/src/market_storefront/`). The settle route calls the
Alkahest stage's `start`, which calls the coordinator (`settlement_stages.py`). The
coordinator's task runs `fulfill_vm_settlement` (`settlement_composition.py`), which
drives the compute delivery path through core's fulfillment hook. The path's
continuation after availability calls the stage's `continue_delivery`
(`delivery_ports.py`, `VmDeliveryDomain.continuation`), which:

1. writes `fulfillment_phase = "onchain_submission_started"` on VM's delivery row;
2. calls `reconcile_or_submit_compute_fulfillment`
   (`domains/vms/settlement/src/arkhai_vms_settlement/fulfillment.py`), which submits
   on a first attempt and, on an attempt that finds the phase already written, raises
   because no attestation lookup is configured, so the continuation stays pending;
3. writes the UID and `fulfillment_phase = "onchain_fulfilled"` on the delivery row,
   binds it with `bind_fulfillment`, wakes the worker and marks the escrow row ready.

With no chain client the helper returns a made-up reference, `fulfill_<uuid>`, and the
continuation binds it. The worker has no `on_ready`
(`settlement_composition.py`, `build_vm_settlement_composition`). A task a restart
interrupts is finished by the `delivery-recovery` loop's re-drive of unfinished
deliveries, which reaches the same continuation. An obligation whose submission is
ambiguous is not parked in the journal, and no status counts it.

**API credits** (`domains/apicredits/storefront/src/apicredits_storefront/`). The
settle route calls the Alkahest stage's `settle`, which calls the coordinator
(`settlement_stages.py`, `_start`). The task issues the credits and then
`continue_delivery` signs and stores the issuance evidence and submits it with
`do_obligation` under the transaction lock, recording no intent. Any exception in that
block rolls the issuance back and reports an error, as `api-credits`'s "Verified
settlement fulfillment" requires of a failed attestation. The worker has neither
`on_ready` nor a terminal callback (`settlement_composition.py`). The storefront runs
no recovery loop for an escrow deal (`lifecycle_steps.py`): a deal whose task a
restart interrupted is driven again when its buyer reads the settle status
(`settlement_stages.py`, `status`).

**What each publishes.** Bare metal publishes a digest and keeps the evidence body,
which names the deal's parties, behind an authenticated read. VM publishes its
connection details, the endpoint, readiness and resource identities with the
credential removed, as JSON. API credits publishes the signed issuance evidence itself,
which names the owner, buyer, claimant and issuer, the key and the quantity, and also
serves it by digest to an authenticated caller
(`controllers/issuance_evidence_controller.py`). No buyer in this repository reads a
published statement: each shows the fulfillment UID its settle result carries. The
seller's `arbitrate` command decides from a value its caller supplies
(`domains/vms/storefront/src/market_storefront/services/listing_service.py`).

**A mechanism configured and disabled.** Bare metal builds an Alkahest section's
servicing while the section exists. VM builds a mechanism client for every configured
section and, for a disabled one whose resources are missing, logs at debug and builds
none (`build_vm_settlement_composition`). API credits builds mechanism clients for
enabled sections only (`settlement_composition.py`,
`build_api_credit_settlement_composition`) and Alkahest chain clients only while the
section is enabled (`server.py`).

**The compute delivery order.** Both compute storefronts deliver through
`domains/compute/delivery`. `drive` advances one deal as far as it can go and returns;
it does not wait. After availability it asks the domain for its continuation and
reports the deal converged once the continuation is acknowledged. VM's continuation
publishes; bare metal's reports whether settlement has recorded the obligation's
fulfillment, which its ready step does
(`openspec/specs/compute-delivery/architecture.md`, "Domain compositions").

**Other mechanisms.** An Arkhai payments deal adopts no obligation: it starts from the
settle route and each storefront's `payment-reconciliation` loop. A contact exchange's
obligation is bound by its reveal, and its entry declines servicing
(`settlement_stages.py`, `DeclinedServicing`). The fulfillment step above is
Alkahest's alone.

**Released.** `marketplace-v0.4.0`, the newest release tag, carries all of the above:
all three storefronts settle through Alkahest in it, each in the way described.

## Decisions

### D1 — One Alkahest fulfillment step lives in `kit/alkahest`, and every storefront's Alkahest stage calls it

`kit/alkahest` owns the step from an adopted obligation to a bound fulfillment:
reserve the fulfillment operation; complete with a reference already recorded; park an
intent that has no reference; ask the storefront to deliver; record the submission's
intent; publish through `AlkahestFulfillmentPublisher`; record the reference; complete;
clear the intent and retry where nothing was submitted or the chain refused it, up to a
bound; park where the outcome is unknown. A storefront supplies a delivery hook: given
the obligation, it delivers its domain's thing and answers that delivery is pending,
that it ended, or that it is done, with the statement to publish. The step is
generalised from bare metal's `BareMetalAlkahestLifecycle.ready`, whose only
domain-specific parts are its call to bare metal's fulfillment service and the evidence
it builds.

All three storefronts call it. The coordinator's start of an Alkahest fulfillment,
VM's `fulfillment_phase` submission checkpoint and `arkhai_vms_settlement.fulfillment`,
API credits' direct `do_obligation`, and both `FulfillmentPublisher` declarations are
removed, and `kit/settlement-runtime`'s `jobs.py` goes with its last caller. The
storefronts' escrow fulfillments use the journal's operation, with its lease, intent
and reference, in place of `bind_fulfillment`.

The step is Alkahest's and not a mechanism-neutral one because no other mechanism has
it: a payments deal has no obligation and a contact exchange binds its own.

Rejected:

- **A mechanism-neutral start path in `kit/settlement-runtime`, with a publisher port
  and a verification contribution on the mechanism registration.** Each would have one
  implementer. `move-escrow-into-alkahest` takes `settlement_verifier` off the
  registration and makes the journal a library used inside the mechanisms, so the
  abstraction would be built and then removed.
- **Folding the work into `move-escrow-into-alkahest`.** That change moves persisted
  escrow fields and changes the shared carriers; this one can be validated without
  either, and leaves that change one step to move.
- **Sharing only the publish call and leaving each storefront its own start, intent
  and retry.** The intent, the reference and the parked state are what make a
  submission safe, and they are the part two storefronts lack.

### D2 — A listing's close, pause and resume, and VM's listing carry-over, are not this change's

The kit owns a seller's close and reopen of a listing
(`kit/capacity-publication/src/market_capacity_publication/publication.py`,
`PublicationRuntime.close` and `reopen`, each taking who acts). What each storefront
still writes is the route-level sequence of close, pause and resume, and API credits'
differs from the compute storefronts': its resume does not reopen a seller's close or
refuse a reconciliation close, and its close has no retryable answer. One route service
for the three, and API credits taking the shared behaviour, is
`kit-owned-storefront-shell`'s, which owns the storefronts' route set.

VM's carry-over of a seller's close or pause from a listing written before shapes
existed onto its successor
(`domains/vms/storefront/src/market_storefront/services/listing_identity_carryover.py`)
is a compatibility path of one storefront, first carried by marketplace 0.3.0. No
other storefront has one, so there is nothing to extract. It has no row in
`docs/release-handbook.md`'s "Compatibility to retire", and the change index records
that as unowned.

Rejected: keeping the route service here as a second piece of work. It shares no code
with the fulfillment step, and the shell cannot share the listing routes without
writing the same handler.

### D3 — What is built elsewhere is not this change's

Each of these is in the code and held by a permanent requirement, and this change
neither builds nor modifies it:

- **Compute delivery convergence after a restart.** `compute-delivery`'s "Unfinished
  deliveries are re-driven by one routine" and `market-composition`'s "Both compute
  storefronts run one loop layout".
- **A terminal settlement ending delivery.** `deal-lifecycle`'s "Terminal settlement
  reaches end service through one step in both compute domains".
- **The access rule.** `compute-delivery`'s "Credentials are disclosed only through a
  live, admitted read" and `vm-storefront-fulfillment`'s "A VM deal records only how to
  reach its VM".
- **Verification against the plan committed at acceptance.** `settlement-servicing`'s
  "Settlement verifies against the accepted plan". One kit function verifies an escrow
  for all three storefronts (`kit/alkahest/src/market_alkahest/escrow_verification.py`,
  `verify_escrow_against_plan`).
- **The ready step's cadence while delivery is awaited.** `settlement-servicing`'s "A
  ready step awaiting delivery is rechecked every cycle".
- **A seller's close and reopen of a listing.** `market-composition`'s "Kit-owned
  capacity and publication lifecycle" and `storefront-publication`'s "A seller's close
  is durable".
- **Payment deals converging without an obligation.** `settlement-servicing`'s
  "Payment settlement is retryable and idempotent", and for the compute storefronts
  the `payment-reconciliation` loop of "Both compute storefronts run one loop layout".
- **A deal settled by introduction having no settle or fulfillment operation.**
  `storefront-publication`'s "A deal settled by introduction has no settlement or
  fulfillment".

### D4 — A compute storefront reports deals its configuration cannot service, and starts

`market-composition`'s "A storefront reports deals its configuration cannot service"
decides it for the compute storefronts: a storefront whose configuration composes no
adapter for an open deal's mechanism starts, lists each such deal repair required
naming what is missing, and reports them at startup. This change adds no startup
refusal for unfinished obligations under a mechanism that is no longer configured.
What API credits does in that case is Q3.

Rejected: refusing to start. An operator who removed a section by mistake would lose
the storefront's service of every other deal until the section returned.

### D5 — No evidence envelope and no second publisher

Each domain's delivery hook returns the statement its stage publishes, and the step
publishes it through the one publisher. No kit envelope wraps a domain's evidence, and
no publisher port is declared for a second implementer.

Rejected: a layered envelope binding the Agreement, the obligation and the condition
anchor around a domain's projection. Its purpose was a condition that verifies the
projection's fields, and the one mechanism that had such a condition, hosted
settlement, is not part of the system. What each domain publishes is Q2.

### D6 — No change gates this one

The step is settlement code. It adds no route and changes none, so it does not wait for
`kit-owned-storefront-shell`, and it is not one of the extractions ordered behind that
change.

`move-escrow-into-alkahest` moves the journal and the servicing jobs inside Alkahest
and contact exchange and reduces the mechanism registration. The two changes meet at
`kit/alkahest`: with this one landed, that one moves one fulfillment step and finds no
coordinator; with that one landed, this one puts the step beside a journal that is
already Alkahest's. Neither order blocks the other, and each change's documents say
so.

Rejected: a dependency on `move-escrow-into-alkahest`. The step calls the journal
through its public operations, which that change keeps in substance.

### D7 — The settle-status resolver, one settlement evidence store, and delivery retention are not taken

Three things an archived change pointed here are not this change's:

- The buyer-facing settle status route resolving a reference through the kit's resolver
  is `kit-owned-storefront-shell`'s.
- One kit-owned store in place of each domain's settlement evidence table is
  `own-settlement-evidence-in-kit`'s, with the migration across the domains' status
  vocabularies. It and this change both name `api-credits`' "API-credit settlement
  evidence has independent persistence" among the requirements they modify, and
  whichever lands second reverifies against the other.
- What a storefront keeps of a delivery, and when it stops serving it, is retention.
  The storefronts compose retention eligibility and invoke no prune trigger
  (`openspec/specs/deal-lifecycle/architecture.md`), and the fulfillment step neither
  reads nor writes what retention would remove.

Rejected: taking them as riders. None shares code with the step.

### D8 — Bare metal's step is the model, and nothing is built for a bare-metal program

Bare metal's share of this change is to give its step to the kit: what stays in the
bare-metal contribution is its delivery hook and its lease-ready evidence, and
`alkahest_lifecycle.py` shrinks to those. `unify-vm-and-bare-metal-storefronts`
removes the dedicated bare-metal storefront's routes, server and composition and keeps
the bare-metal contribution's hooks and tables (its D10), which is where the delivery
hook and the evidence live, so the work is the same whichever of the two changes lands
first. This change adds nothing to bare metal's own routes, runtime or server.

### D9 — The change is the extraction goal's

It is Goal 4's work: kit code exists for a concern and two storefronts keep their own
alternative to it, and API credits, half of that goal's proof, is one of the two. It
is not Goal 6's, whose remaining Alkahest work is where the escrow model lives, and
not Goal 3's.

### D10 — Nothing here needs a real host or a GPU

The change touches neither the Ansible layer nor how an adapter executes it. Its
proofs are library and application integration tests and the lanes' escrow deals on
mock provisioning.

## Open Questions

Each is decided in this change's design session.

### Q1 — Where the step sits in the compute delivery order

Bare metal publishes from the settlement worker's ready step, which calls delivery and
publishes once the deal is available; its delivery path's continuation only reads
whether the fulfillment is bound. VM publishes from inside the delivery path's
continuation, driven by whoever drives delivery: the settle-started task or the
`delivery-recovery` loop. Siblings of one family behave alike unless a reason is
stated (`docs/guidance/repository/family-kits.md`, "Sibling domains behave alike"), and
none is.

- (a) **The worker's ready step, for both.** Settle verify adopts and steps the
  obligation once. The ready step calls the storefront's delivery hook, which drives
  the delivery path, and publishes once the deal is available. The continuation reads
  whether the fulfillment is bound. Only the worker retries a publication.
- (b) **The delivery path's continuation, for both.** The continuation calls the kit
  step, so the settle-started drive, the recovery loop and, in bare metal, a status
  read can each publish, excluded from one another by the operation's lease.
- (c) **Each where it is**, both calling the same kit step.

Two cases show the difference. A VM becomes ready while the lane holds
`settlement-servicing`: under (a) nothing is published until the lane steps that loop,
as in the bare-metal lane today; under (b) a step of `delivery-recovery` publishes. A
storefront restarts after availability is recorded and before the submission: under
(a) the worker's next cycle publishes; under (b) the recovery loop's next re-drive
does.

Recommended: (a). `storefront-publication`'s "Complete bare-metal seller lifecycle"
already states it for bare metal: fulfillment starts "through the kit
settlement-servicing worker's ready hook" and is not "retried by any other path". One
owner of the retry gives one backoff, one parked state and one count. It is also what
`unify-vm-and-bare-metal-storefronts` needs from a worker that dispatches each record
to its registration's hooks (its Q3): one ready step for both compute registrations.
The cost is in VM: its settle route no longer starts a task, its lane stages that reach
a delivered deal step `settlement-servicing`, and the scenario "Evidence publication
fails after provisioning" of "A step after physical fulfillment defers a VM deal, never
fails it" names the worker where it names restart convergence. The session also checks
what one VM drive costs the worker, which services obligations one at a time, since
VM's composition sets the fulfillment lease to at least its provisioning timeout.

### Q2 — What an Alkahest fulfillment puts on chain in each domain

A chain is public and permanent. Bare metal publishes a digest for that reason. VM
publishes a host, a port and resource identities; API credits publishes signed
evidence naming four principals and a key.

- (a) **Each domain keeps its statement.** The hook returns it and the step publishes
  it. Nothing a reader of the chain sees changes.
- (b) **Every domain publishes the digest of an evidence document it stores and serves
  to the deal's parties.** API credits already stores its evidence and serves it by
  digest. VM gains a stored evidence document over its connection details.
- (c) **(b) for the compute family, API credits as it is.**

Example under (b): a VM deal's attestation carries `sha256:9f2c…` where today it
carries `{"host": "203.0.113.7", "port": 22014, …}`; the buyer still reads its
connection details from settle status, as now.

One fact is owed before choosing (b) or (c): whether anything outside the seller reads
a statement. Within this repository nothing does (Context). Whether a deployment's
arbiter does is not recorded here. Attestations a 0.4.0 storefront published are
unchanged under every option.

Recommended: (a) in this change. The step's value does not depend on the statement,
and (a) changes nothing a released reader could depend on. It would move to (c) if the
session establishes that no arbiter reads VM's statement, since VM's submission is
being rewritten here anyway and one compute statement is what owner direction on VM and
bare-metal differences asks for.

### Q3 — API credits under an unconfigured mechanism, and a configured mechanism that is disabled

Two cases, one rule to choose.

**A section removed while deals are open under it.** D4 settles the compute
storefronts. API credits has no rule.

- (a) The compute rule: it starts, its seller's view shows each such deal repair
  required naming the missing section, and it reports them at startup.
- (b) It refuses to start.
- (c) No rule: the obligations stay in the journal and nothing reports them, as today.

**A section configured and disabled.** A seller sets `enabled = false` on its Alkahest
settlement section to stop offering escrow while three escrow deals run. Bare
metal keeps servicing them. API credits builds no mechanism client and no chain
client, so the worker has nothing to check or collect them with. VM builds the client
unless the section's resources are missing, and then logs at debug.

- (a) A configured section builds its clients and its step in every storefront,
  enabled or not; `enabled` governs publication and acceptance only. A section whose
  clients cannot be built is a deal the configuration cannot service, reported as in
  the first case.
- (b) A disabled section whose clients cannot be built refuses startup while deals are
  open under it.
- (c) As today.

Recommended: (a) in both cases, one rule for three storefronts. The second case is a
defect in VM and API credits whichever is chosen. `move-escrow-into-alkahest` replaces
the untyped resources each registration is built from with a typed model; the rule
here is stated over what a configured section builds, so that change keeps it.

### Q4 — API credits on a submission whose outcome is unknown

Today any failure after issuance rolls the issuance back, and a later settle may issue
and submit again. Under the kit step a submission has four outcomes, and `api-credits`'s
"Verified settlement fulfillment" requires a stage whose downstream attestation fails
after issuance to "attempt compensating balance adjustment".

Take a submission that times out after the transaction was broadcast, and is mined.

- (a) **Park and keep the grant.** The obligation waits for an operator; the buyer
  keeps the 10,000 credits it paid for; the seller collects once the operator finds
  the attestation and binds it. Compensation runs only where the step establishes that
  no attestation exists and gives up: the rejection bound.
- (b) **Compensate and park.** The buyer's balance is reduced by 10,000 while an
  attestation on chain says they were issued; the escrow is uncollectable without an
  operator and returns to the buyer at its expiry.
- (c) **Compensate and allow another submission**, as today. The buyer's next status
  read issues again and submits a second attestation.

Recommended: (a). The unknown outcome is the seller's outage, and the seller bears it:
the buyer has what it paid for and the seller waits for its money. (c) is what "A
fulfillment submission with an unknown outcome is never repeated" forbids. Under (a)
the scenario "Attestation fails after issuance" is restated for a submission that
provably failed.

### Q5 — API credits' start and its re-drive after a restart

An API-credit storefront restarts after adopting an escrow's obligation and before
issuing, and the buyer's command has exited. Today nothing issues until the buyer asks
again; if it never does, the escrow expires and is reclaimed.

- (a) **The worker's ready step is the one start and the one retry.** Settle verifies,
  adopts and steps the obligation once; the `settlement-servicing` loop retries; a
  status read only reads.
- (b) **The ready step, and the status read's re-drive kept beside it.**
- (c) **The coordinator kept for API credits**, sharing only the journaled submission.

Recommended: (a). It is D1 applied to API credits, and "Idempotent credit issuance"
makes a repeated ready step safe. The API-credit lane then steps
`settlement-servicing` to reach an issued escrow deal, one of the transitions
`hold-the-api-credit-lane-timers`' Q1 decides how its scenarios step.

### Q6 — VM deals in flight when a storefront upgrades

A 0.4.0 VM storefront's database can hold an escrow deal in any of these states: the
obligation adopted and delivery unfinished; available with nothing submitted;
`fulfillment_phase = "onchain_submission_started"` with no UID, which is the ambiguous
case; a UID on the delivery row and the obligation not yet bound; bound. None has a
fulfillment operation in the journal, because 0.4.0 binds with `bind_fulfillment`.

- (a) **VM's delivery hook reads the old checkpoint.** For the ambiguous state it
  answers that a submission's outcome is unknown, and the step parks the obligation.
  For a UID not yet bound it answers with that UID, and the step records and completes
  with it. The other states take the ordinary path. Reading the old column is a
  compatibility path with a row in `docs/release-handbook.md`'s "Compatibility to
  retire".
- (b) **A migration writes the journal.** At startup each such row becomes a
  fulfillment operation with its intent or its reference, and the step knows the
  journal alone.
- (c) **An operator drains.** The upgrade procedure has escrow deals settle first, and
  the storefront reports any row left in the ambiguous state.

Recommended: (a). It is small, it changes no stored row, and it retires on a stated
release. (b) writes journal rows from another table inside a schema migration, which
the session checks against `docs/guidance/repository/migrations-at-startup.md` before
preferring it. (c) asks an operator to do what the code can.

The session writes the scenarios with it: physical delivery done and no fulfillment
bound; the ambiguous checkpoint; a UID recorded and not bound; and a deal the old
recovery loop was part-way through.

### Q7 — What else a marketplace 0.4.0 deployment is owed

- **API-credit deals whose issuance failed.** 0.4.0 rolled the issuance back and left
  the obligation adopted with no fulfillment. Once the worker has a ready step it would
  meet that obligation every cycle. (a) The API-credit hook answers that a deal whose
  progress is `failed` has ended, and the step leaves it to expire; (b) the step issues
  again. Recommended: (a); a deal a released storefront failed and compensated is not
  revived by an upgrade.
- **API-credit deals whose issuance is unfinished.** The ready step resumes them; the
  issuance is idempotent.
- **Settle responses.** Recommended: unchanged. VM's settle and settle status keep
  `status`, `fulfillment_uid` and `connection_details`
  (`settlement_composition.py`, `serialize_settlement_job`), and API credits' keep
  theirs.
- **Bare metal's rejection count.** It is a column of a bare-metal table. If the step
  counts rejections itself, a deal part-way to the bound at upgrade starts its count
  again, which delays its parking by at most the bound. Recommended: accept that, and
  drop the column in the same change.
- **`arkhai-kit-settlement-runtime`'s public names.** Removing the coordinator is an
  incompatible change to a published package, bumped as
  `docs/guidance/engineering/versioning.md` gives.
- **Rollback.** A 0.4.0 storefront started over a database this change wrote finds
  fulfillment operations it did not write for VM and API-credit deals. The session
  states whether that is supported or refused.

### Q8 — Provisional answers

Each follows from something settled or from the nearest precedent, and is confirmed or
moved in the design session.

- **Requirements this change modifies**, their deltas written once Q1 to Q7 settle.
  `settlement-servicing`: "A fulfillment submission with an unknown outcome is never
  repeated", which comes to name every storefront's Alkahest fulfillment, and "A
  fulfillment attempt may be deferred to its domain's convergence", whose three-outcome
  attempt is the coordinator's. `vm-storefront-fulfillment`: "Ambiguous on-chain
  submission safety", whose pending escrow becomes a parked obligation; "Foreground and
  restart convergence", whose foreground task goes; "Full settlement convergence
  ownership", whose Alkahest continuation moves under Q1; and "A step after physical
  fulfillment defers a VM deal, never fails it". `api-credits`: "Verified settlement
  fulfillment" (Q4) and "API-credit settlement evidence has independent persistence",
  whose scenario "Prepared Alkahest delivery is issued" names the prepared hand-over.
  `storefront-publication`: "Complete bare-metal seller lifecycle", whose Alkahest
  sentences become a rule for every storefront and move to `settlement-servicing`.
  `market-composition`: "A storefront reports deals its configuration cannot service",
  if Q3 extends it.
- **The hook's shape.** One awaitable per stage taking the obligation record and
  answering pending, ended with a reason, or delivered with the statement and the
  intent to record. The step, not the hook, touches the journal and the publisher.
- **The rejection bound.** Three, as bare metal's, counted by the step.
- **The parked count.** Every storefront's system status reports it, as bare metal's
  does. `kit-owned-storefront-shell` extracts the system service; whichever change
  lands second finds the count in the other's form.
- **A missing chain client.** The step retries, as bare metal's does. VM's made-up
  reference goes with its helper.
- **Test levels.** The step is proven by library integration tests in `kit/alkahest`
  against the real settlement repository and a fake chain client: one test per
  publisher outcome and per point a process can stop at. Each storefront proves its
  hook and its wiring by application integration tests through its typed client,
  including Q6's and Q7's upgraded rows. Bare metal's existing tests of its step move
  with the code they prove. The compute lanes' canonical deal settles through Alkahest
  and is the system-level proof, repeating none of those.
- **Current-state text this change rewrites when it lands.**
  `openspec/specs/settlement-servicing/architecture.md`'s paragraphs on bare metal's
  settle path and on what an Alkahest fulfillment publishes;
  `openspec/specs/compute-delivery/architecture.md`, "Domain compositions", rows
  "Entry" and "Continuation"; `docs/development/ROADMAP.md`, Goal 4's current state.
- **Documents.** `docs/operator-handbook.md` gains what a parked obligation is and
  what an operator does with one, for all three storefronts, and the upgrade note Q6
  and Q7 settle. `docs/release-handbook.md` gains a row if Q6 takes (a).

### Q9 — Implementation cadence

Recommended: three rounds. First, the step in `kit/alkahest` with bare metal moved onto
it, which changes no behaviour and proves the generalisation against the storefront it
came from; one session. Second, API credits: the ready step, the journaled submission,
Q3 to Q5 and Q7's API-credit rows; one or two sessions. Third, VM: the ready step under
Q1, Q6's upgraded rows, the removal of the coordinator and of VM's helper, and the
lanes; two sessions.

## Verification

Provisional levels are in Q8. The acceptance is that no storefront submits an Alkahest
fulfillment except through the kit step, proven by each storefront's application
integration tests and by the lanes' escrow deals, with `jobs.py` and both
`FulfillmentPublisher` declarations gone. Nothing here is proven on a real host (D10).

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 one Alkahest fulfillment step in `kit/alkahest`, called by every storefront's Alkahest stage | `openspec/specs/settlement-servicing/spec.md` and `architecture.md`, "Servicing lifecycle"; `openspec/specs/market-composition/spec.md` and `architecture.md`, "Package ownership" |
| D2 a listing's close, pause and resume, and VM's carry-over, are not this change's | None: the change index records which change owns the work while both are open |
| D3 what is built elsewhere is not this change's | None: the requirements it names already state it |
| D4 a compute storefront reports deals its configuration cannot service | None: `market-composition`'s "A storefront reports deals its configuration cannot service" already states it |
| D5 no evidence envelope and no second publisher | None: nothing is built |
| D6 no change gates this one | None: the change index's "Depends on" records it |
| D7 the settle-status resolver, one evidence store and retention are not taken | None: the roadmap's gap table records who owns each |
| D8 bare metal's step is the model | `openspec/specs/storefront-publication/spec.md`, "Complete bare-metal seller lifecycle"; `openspec/specs/compute-delivery/architecture.md`, "Domain compositions" |
| D9 the change is the extraction goal's | `docs/development/ROADMAP.md`, Goal 4 |
| D10 no real host or GPU | None: `docs/development/TESTING.md` already describes the lanes' mock provisioning |
