# Design: enforce-delivery-deadlines-at-the-site

## Context

**What the site does today.** `kit/site` owns the reservation and the agreed lease
window. Commit is idempotent, records only the window, and reads no pool fact
(`kit/site/src/market_site/ledger.py`, `commit`). It runs under the ledger's
`serialized()` alone and opens no decision transaction, which the offered read, probe,
reserve, assign and resize each open (`_begin_decision_transaction`). The due read
selects a `leased` reservation by its `lease_end_utc` alone (`list_lease_due`).
Activation writes `activated_at_utc` once, is admissible on any `leased` reservation with
a lease end, and changes nothing else (`activate_lease`). The API-credits service hosts
the same ledger and commits quota holds with no lease end; only the compute
provisioning service runs the lease watchdog.

**How a due lease leaves `leased`.** The lease lifecycle reads the fulfillment's release
decision before it writes
(`provisioning/compute/src/compute_provisioning/lease_lifecycle.py`, `_request_release`),
and calls the ledger through the `SiteAuthorityPort` wrappers
(`kit/site/src/market_site/authority.py`):

```
due read ─▶ release decision (read only)
             ├─ FREE (nothing dispatched)        ─▶ record_release_success → release(lease_lifecycle=True)  leased → released
             ├─ TEARDOWN / CREATE_IN_FLIGHT      ─▶ begin_release → begin_releasing                         leased → releasing
             └─ UNRELEASABLE, or FREE refused     ─▶ record_release_failure → record_release_failed          leased → release_failed
                twice by the release guard
```

The undelivered lease this change exists for usually takes the first path and never
enters `releasing`. The lifecycle, not the ledger, builds the end context each report
carries: `expiry`, `claimed_deadline` and phase `lease` when the lease end has passed,
else a plain `release`. The ledger stores what it is handed and writes a phase of its own
only for hold expiry (`hold_expired`/`reservation`). A failed release keeps the
context's phase and sets cause `release_failed` (`_mark_release_failed`), so it emits a
second report carrying the first one's phase.

**What the storefront enforces.** End service's delivery record holds the deal's
commitment instant and accepted `delivery_deadline_seconds`; its deadline is the earlier
of the term end and that many seconds after the later of the commitment instant and the
start (`kit/deal-servicing/src/market_deal_servicing/journal.py`, `DeliveryRecord`). A
missed deadline is recorded as the seller's non-delivery with its `delivery_end` filing.
For a deal that is not once-only and has a seller projection it is recorded only after a
payment read made at or after the deadline. The deadline is met by the storefront's
durable `available` record, not by the site's activation (`deal-lifecycle`'s
"Non-delivery is established at the delivery deadline"). The commitment instant is the
receipt's `approvedAt` on a payments deal; otherwise the VM storefront takes the
Agreement's acceptance instant and the bare-metal storefront reads its database's clock
(`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/sqlite_client.py`, a
`SELECT unixepoch()` for a mechanism other than payments whose record holds none).

**What is published.** A compute option whose mechanism has a lifecycle adapter carries
the value the composition's `delivery_deadline_for_pool(origin, pool_id)` port gives,
else the payments clause's `delivery_deadline_seconds`. The port is synchronous, defaults
to none, and no composition supplies it
(`domains/vms/storefront/src/market_storefront/settlement_composition.py`;
`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/settlement_composition.py`).
On the recurring path a deadline the dispute window or the horizon cannot cover refuses
that clause through `diagnose`
(`kit/settlement-runtime/src/market_settlement_runtime/rate_publication.py`). On the once
path the payments builder replaces the clause's deadline with the port's
(`kit/arkhai-payments/src/market_arkhai_payments/settlement_config.py`) and
`validate_terms` raises, which nothing catches, so the whole candidate is refused as
`payload_unbuildable`
(`kit/capacity-publication/src/market_capacity_publication/cycle.py`). Each cycle's
`diagnose` entries reach its `PublicationCycleReport`. No storefront startup report
exists.

**What a storefront can read of a pool.** The site's pool projection carries a pool's
`label`, `enabled`, `mechanism`, `policy_tags` and `pool_views`
(`kit/site/src/market_site/projections.py`), which the provisioning service builds
(`provisioning/compute/service/src/compute_provisioning_service/services/capacity_inventory.py`,
`load_capacity_pool_metadata`). The VM listing source already carries projected values
onto a candidate's resources, `max_duration_seconds` and `available_until_utc`
(`domains/vms/storefront/src/market_storefront/services/listing_service.py`). A provider's
defaults are composition data, projected nowhere.

**Pool facts.** The site ledger reads pool facts through the `PoolFactsReader` its
composition injects (`kit/site/src/market_site/pool_facts.py`), which the pool
authority's `ResourcePoolFacts` answers with a `StoredPoolFacts`
(`kit/resource-pools/src/market_resource_pools/pool_facts.py`); `kit/site` imports
neither pool distribution. The provisioning service's composition test fails a member of
`PoolFacts` that `StoredPoolFacts` lacks
(`provisioning/compute/service/tests/unit/test_authority_composition.py`). Admission
reads the pool of each candidate bucket it considers; a held reservation can later be
rebound to a bucket in another pool (`assign_settlement_resource_in_session`).

**One commit step.** Both compute domains commit at the delivery path's commit step
(`domains/compute/delivery/src/compute_delivery/path.py`), through
`CapacityEffects.commit` and the site client. A refused commit is classified only on a
signed 404 or 409; any other status is retried as unanswered.

**Classification.** The storefront's classifier reads a site report's phase, then its
`termination_ref`, then its cause
(`domains/compute/src/arkhai_compute/end_classification.py`, `classify_site_end`).

**Released and deployed.** `marketplace-v0.4.0`, the newest release tag, carries all of
the above. Its production example's clause states a 1800-second deadline, and its
operator handbook has an operator end an undelivered lease by hand. Sites and storefronts
are deployed and upgraded together by one business (`docs/development/ARCHITECTURE.md`,
"Operators"; `docs/guidance/repository/package-versions.md`, "Before 1.0.0").

## Decisions

### D1 — The site records an activation deadline at commit, on its own clock

A reservation gains one nullable `activation_deadline_utc`, in the shared site schema both
ledger-hosting services apply. Existing rows have none. No phase is stored: an
unactivated lease is one whose `activated_at_utc` is null.

- **The anchor is the site's own commit.** The first commit records the later of the
  site's commit instant and the lease start, plus the deal's accepted
  `delivery_deadline_seconds` where the commit carries it, else the value the pool
  resolves (D3). The commit carries no commitment instant.
- **A commit with no lease end records none**, whatever it carries or the pool resolves.
  A deadline is a lease's: a lease is due at the earlier of its deadline and its end, and
  a quota hold has neither an end nor a watchdog.
- **The pool's value is a ceiling.** A first commit whose accepted deadline exceeds what
  the pool resolves is refused with nothing written and answers 409, so the delivery path
  records seller failure before dispatch and releases the reservation through end
  service's no-dispatch path. A pool that resolves none sets no ceiling. The pool read is
  the one the reservation is bound to at commit, read in a decision transaction the commit
  now opens.
- **The site enforces the deadline on every pool.** A pool that resolves none contributes
  nothing of its own (D3) and does not stop the site reclaiming a lease at the deadline
  the deal accepted.
- **The record does not move.** A repeated commit returns the reservation unchanged,
  whatever deadline it names and whatever the pool now resolves, and is not judged again
  against the ceiling. Activation writes only `activated_at_utc`; truncation moves only
  the agreed end. A rebinding to a bucket in another pool leaves it unchanged.
- **The due instant.** A lease with a deadline and no recorded activation is due at or
  after the earlier of its deadline and its agreed end (`instant <= now`); every other
  lease is due at its agreed end. When the two instants are equal, the end is what is
  reported. Admission accounts the agreed window throughout: an elapsed deadline frees no
  capacity until release succeeds.

Why. The site is the authority on reclaiming its own capacity, so its deadline is an
instant on its own clock, run from an anchor it recorded
(`docs/guidance/engineering/adversarial-design.md`, "A deadline runs from an instant its
authority recorded"). It can derive that anchor, so it accepts none from the storefront
("An interface leaves its sender few choices"). The commit follows the approval it serves.
Where the site's commit is the later anchor, each side measures the accepted duration on
its own clock from an event that follows the other's, so in real time the site's deadline
falls after the buyer's whatever either clock reads. Where the lease start is the later
anchor, both deadlines run from the same agreed instant read on two clocks, and causality
orders nothing: a site clock fast by some amount lapses such a lease up to that amount
before the buyer's deadline (design review 15, F2). The storefront, whose deal depends on
the site not reclaiming early, covers that difference, and the site applies no leeway of
its own ("Where two clocks must agree, the party that depends on it covers the
difference"): the site's clock and the storefront's are kept synchronised within a bound
the operator handbook states, as `physical-provisioning` requires of the relay's and the
provisioning service's clocks, and a delivery recorded within that bound of the buyer's
deadline, on a lease whose start follows its commit, is the seller's risk. An honest
storefront that meets its own deadline by more than the bound has activated before the
site's. Leeway at the site would hold every unactivated lease's capacity longer and make
the site's constant one every party must know. The accepted value is one the site can neither derive nor verify. A shorter value costs only
the seller, whose deal fails first ("Accept it where a lie costs only the sender"). A
longer one is bounded by the pool's value, the limit the site sets for itself ("Bound
it"). Where the pool states none, the agreed end the site already admitted is the bound.
The site's deadline is the seller's capacity safeguard, not the buyer's guarantee: the
buyer's deadline is the dispute authority's to judge from the payment authority's approval
record. The repeated commit follows the commit's existing repeat rule rather than the
guidance's "refuses a repeat that changes the request": a 409 there would hand an
already-dispatched deal to the refused-commit path, as it would for the window, and the
departure is named beside that rule, in `site-capacity`'s guidance.

Rejected:

- The commitment instant on the commit, clamped to the site's clock when ahead and
  replaced by the site's commit when missing. The site cannot verify it, and it could only
  ever shorten the site's safeguard by as much as the storefront chose.
- The commitment instant with a payment-authority proof the site verifies. The site would
  learn a payment mechanism and its keys.
- A site-wide deadline, or reuse of the hold's time to live. Providers differ.
- A stored phase beside `activated_at_utc`, or the deadline as a movable agreed end.
- Reclaiming early when a pool is shortened. The deal was accepted at the longer value.
- A commit with no lease end refused when a deadline would be recorded. A number stated on
  a credits pool by mistake would stop every quota commit.
- A commit flag naming the deal's class or billing. The site stays independent of both.
- The site adding the clock bound to a deadline anchored at the lease start (design review
  15, F2). It holds capacity longer on every such lease and puts leeway at the checker.
- A start event the site observes, with a rule across the two clocks. A new interface and
  recovery state to cover a window of seconds.
- Permitting the site to lapse early, with the term's meaning changed to suit. It weakens
  what the buyer accepted.

### D2 — Expiry claims the lease as it read it, on every path out of `leased`

The due read returns, for each due lease, what made it due: its agreed end, any deadline,
and whether an activation was recorded. Every transition the lease lifecycle makes out of
`leased` for a lease it read as due — the direct `release`, `record_release_failed` and
`begin_releasing` — takes those observed values, through the `SiteAuthorityPort`
wrappers as well as the ledger. When they are given, any difference refuses the
transition inside the ledger's serialized transaction with no write, no event, no outbox
entry, no report and no provider call, and the next pass reads again. The releasing pass,
which acts on leases already `releasing`, passes none.

The lifecycle builds the end context from the due read: the activation-lapse cause, the
deadline as `claimed_deadline` and the activation phase where the deadline made the lease
due; `expiry`, the end and phase `lease` where the end did.

The deadline is enforced by the claim, not by the clock. Activation stays admissible on a
`leased` reservation with a lease end, so an activation the site records before the claim
wins, whatever the clock read: the ledger's own sequence orders the two. Refusing it by
the clock would turn the watchdog's interval into an eviction. Such an activation is a
capacity fact; the storefront's own deadline rule decides whether the deal was delivered.
The claim supplements the release guard: it frees no capacity while a create is in flight
or teardown is unproven, and no database lock spans a provider call.

The rule is stated over what made the lease due, not over the activation deadline by name,
so another deadline a site enforces joins the same claim (D4).

Why. A write that follows from a read takes effect only if what it read still holds
(`docs/guidance/engineering/adversarial-design.md`, "A write is conditioned on the state
it read"). An activation race reaches only `begin_releasing` in practice, but a truncation
can meet all three paths, and a lease cut back before its deadline must not be reported as
a lapse. Conditioning all three lets `kit/site`'s suite prove the rule in both orders on
each path without leaning on the fulfillment's state machine.

Rejected:

- Claiming first: always entering `releasing` before reading the fulfillment. It reverses
  an order the lifecycle chose on purpose and adds a step to every undelivered trace.
- A row version bumped by every write. Broader than the rule, a column in both hosting
  services, and every later writer must remember it.
- Conditioning `begin_releasing` alone. It rests on an argument about the fulfillment's
  state machine the site's suite cannot hold.
- Provider calls under a row lock; refusing activation by the clock alone; the ledger
  writing the lapse phase, which would split the end context between two writers.

### D3 — A pool states a deadline, nothing, or none

`delivery_deadline_seconds` is a Resource Pool policy tag with three states, which a
site's admin sets per pool through the pool API or a pool document. The pool resolves one
value from it, which is what the site contributes. It does not decide whether a deadline
a deal accepted is enforced (D1).

| The pool states | What publication does with it (D7) | Ceiling on a commit | Deadline for a commit that carries none |
|---|---|---|---|
| A number of seconds | Caps the clause's value; published where the clause states none | That number | That number |
| Nothing | The same, with its provider's declared default, or nothing where the provider declares none | The same | The same |
| `none` | Nothing | No ceiling | No deadline |

- **What the site contributes varies by pool; enforcement does not.** A site may give its
  VM pools a deadline and its bare-metal pools none. No service-level or site-wide setting
  exists, and nothing is shipped off to be turned on.
- **Per lease, the deadline is the one the deal accepted**, never above a value the pool
  resolves (D1). A committer cannot opt a lease out.
- **`none` is the site's omission**
  (`docs/guidance/engineering/adversarial-design.md`, "Omission states no commitment"): the
  site commits to nothing of its own. Across the boundary the projection carries the
  resolved value explicitly and omits it for `none`, and a commit that omits a deadline
  leaves the site to decide by its own policy. The provider default is the site
  operator's own composition data, not a reading of another party's silence.
- **Providers declare their default as data.** Each provisioning adapter exports its
  declaration; the composition merges them and hands the result to `ResourcePoolFacts`, as
  it does the host requirement. VM declares 1800 seconds and bare metal 7200. Neither is
  measured: VM equals 0.4.0's example clause, so no VM clause a deployment configured is
  capped on upgrade, and bare metal is given room, since a default too short reclaims an
  honest slow delivery and caps sellers' clauses, while one too long only holds idle
  capacity for longer. The values are revised beyond this change, in Goal 8's release
  qualification, and a site's admin adjusts any pool through its tag meanwhile. The
  API-credits service composes the reader with no declaration.
- **Any provider's pool may state a number.** The tag is provider-neutral; on a pool whose
  commits carry no lease end it is inert (D1).
- **The resolved value is a pool fact.** `PoolFacts` gains it, `StoredPoolFacts` carries
  it, and `ResourcePoolFacts` resolves it from the stored pool's tag and provider, so the
  site learns the resolved value and nothing of the tag or the default.
- **Validation.** A stated value is a positive whole number of seconds or the word `none`.
  The shared functions beside the hold and SLA preferences
  (`kit/resource-pools-contracts/src/market_resource_pools_contracts/hints.py`) are called
  from both write surfaces, the API models and document import. Zero would read as
  "immediately" and an explicit null is hard to tell from absence.

Rejected:

- A composition switch shipped off, or a permanent site-wide setting. What a site
  contributes differs by pool, and enforcing a deadline a deal accepted needs no setting.
- Each provider's default as a provisioning-service setting. A second place to set per
  site what the tag sets per pool.
- The tag's presence as the opt-in, or a per-lease opt-out. The party the deadline
  protects is not the committer.
- A pool stating `none` recording the deal's deadline for an operator to act on, or
  discarding it. Nothing is protected by holding capacity past a deadline the storefront's
  own rule already counts as missed.
- Refusing a number on a pool whose provider declares no default. It ties "has no default"
  to "cannot take a deadline" and needs composition data at both write surfaces.
- One default for both providers until bare metal is measured. It errs short where a short
  default costs most. Bare metal declaring none. Its pools would keep the gap this change
  closes.

### D4 — An end calculated from what a deal has funded is `end-delivery-when-funding-runs-out`'s

This change's deadline reads no money. It answers when a lease that was never activated is
reclaimed, from the time since the site's commit. When a running deal's delivery ends,
calculated from what the deal has funded, is one calculation for every class of deal, and
`end-delivery-when-funding-runs-out` holds it; that change has the storefront end delivery
itself and leaves the site untouched. This change stays built so that a deadline on an
active lease could follow it: one activation deadline written at commit and never
rewritten, an expiry claim over what made the lease due (D2), and a lease-end report that
names which deadline was claimed (D5). No change renews a deadline on an active lease or
sets a site policy for one that lapses.

Rejected: one neutral due instant holding the delivery deadline before activation and a
funded instant after it; waiting for that change.

### D5 — An activation lapse is lease-end evidence, and the deadline is shown

When expiry claims a lease at its activation deadline, the `lease_ended` record states the
activation-lapse cause, the deadline as its claimed deadline, and the activation phase,
beside the phases `lease` and `reservation`. The cause is `activation_lapsed` and the phase
`activation`, paired as `expiry` pairs with `lease` and `hold_expired` with `reservation`.
The cause and the phase are open strings, so the record's version does not change.

- The record is written with the claim, before teardown, and states an intended end.
  Proven release stays the separate fact the capacity-released callback carries.
- It authorizes nothing about money and is no prerequisite: the storefront's own deadline
  rule and its `delivery_end` filing do not wait for it.
- The storefront's classification reads the cause beside the phase. A report with the
  activation phase and the lapse cause is an echo where the storefront recorded its own
  deadline failure, a seller failure where nothing was available and no earlier lawful end
  exists, and unclassified while a deal that is not once-only waits for its payment read.
  A report carrying the activation phase under cause `release_failed` echoes the end
  already classified.
- **An echo is evidence, never the deal's end** (implementation review 26, F1). A site
  clock behind the storefront's by more than the gap between approval and commit names an
  earlier instant for a lapse the storefront's missed deadline preceded in real time, and
  on a payments deal whose start has passed the storefront then records its failure
  first. The report still echoes that failure: the journal admits the storefront's own
  missed deadline as a controlling end later than the report it controls, and the deal's
  end is the earliest request that echoes no other, so the echo neither moves the end nor
  files again. No echo precedes its controlling end otherwise; where one shares its
  instant and its source identity sorts first, as a release failure's beside its lapse
  can, the rule moves only the attribution to the controlling end, never the end's
  instant. Rejected: leaving the report pending under skew, which, the
  journal selecting the earliest request, would make an unclassified report the deal's
  end at the site's instant.
- **A report of a reservation outside any deal is acknowledged** (validation 27, V1).
  Every release records a lease-end report, an administrator's reservation's included,
  and the site's consumer parks a storefront answering 404 as one that takes no reports.
  Both storefronts acknowledge such a report and record nothing, as the VM storefront's
  capacity-released callback already does, so one administrative release does not stop
  every later report, this lapse's included, until an administrator resumes the
  destination.
- **Every claimed lapse carries its own report first.** A release failure that takes a
  lease out of `leased` directly — an `UNRELEASABLE` decision, or a `FREE` release the
  guard refused twice — first records the end report its context names, under the
  transition key the direct release and `begin_releasing` use, then its own failure
  report, in the same transaction. A failure therefore never stands as a lapse's only
  report, and the echo rule above holds on every path (design review 15, F1). A lease
  claimed at its end gains the same pair on that path, both read as the same end, as
  after a failed teardown from `releasing` today.
- The commit's answer carries the recorded deadline through every client layer — the
  site's reservation view, `kit/site-client`'s model and `CapacityEffects.commit`'s result
  — and the compute contract's lease view shows it beside `activated_at_utc`, optional on
  its current major.

Why. A signed record is its signer's claim and authorizes nothing by itself, and intent
and outcome are separate records (`docs/guidance/engineering/adversarial-design.md`,
"Evidence"). An authority that commits to act later states what it will do and by when in
its signed answer ("An authority's promise to act later is signed"); the commit's answer,
signed under the version 3 profile, is that statement.

Rejected: a refund triggered by the site's event; a second event format; classifying by
phase alone; classifying the first activation-phase report as the lapse under either
cause and later ones as echoes (design review 15, F1), which leaves the cause no longer
naming the lapse and the classifier depending on what preceded.

### D6 — The storefront sends the accepted deadline, and reads the pool's value from the projection

- **The commit.** The delivery path's commit step sends the deal's accepted
  `delivery_deadline_seconds` as end service's delivery record holds it, through
  `CapacityEffects.commit` and the site client, and omits it where the record holds none.
  Both domains commit through that step.
- **The projection.** The projected pool's metadata gains a neutral, allowlisted
  `delivery_deadline_seconds`: the provisioning service writes it from the same resolver
  `ResourcePoolFacts` uses, and omits it where the pool resolves none, which is also what
  a 0.4.0 site serves. `kit/resource-pools-contracts` gains its reader, which reads a
  value, absence, or an unreadable value. A present value that is not a positive whole
  number of seconds — zero, a negative, a string, a boolean — is not an omission
  (`docs/development/ARCHITECTURE.md`, "Omission states no commitment"): it makes the pool
  unresolvable, as the declaration reader marks a pool whose declarations cannot be read
  (`kit/resource-pools-contracts/src/market_resource_pools_contracts/site_declarations.py`),
  so the storefront holds that pool's listing, neither withdrawing nor refreshing it, and
  the cycle reports the problem through `diagnose` (design review 15, F3).

  ```json
  {"pool_id": "vm-default",
   "pool_metadata": {"label": "VM default", "enabled": true, "mechanism": "vm.ansible",
     "policy_tags": {"deliverable_modes": ["vm"], "advertisable_modes": ["vm"],
                     "capacity_backing": "backed"},
     "pool_views": {"vm.ansible_pool_defaults.v1": {"…": "…"}},
     "delivery_deadline_seconds": 1800}}
  ```

- **The port.** Each listing source reads the projected value through that reader and
  carries it on the candidate — on its resources in VM, as `max_duration_seconds` already
  is, and on the candidate in bare metal — and `delivery_deadline_for_pool` returns it. The
  port's signature is unchanged.

Why. The ceiling and the published value come from one resolution over one stored pool,
so they cannot disagree. The storefront's copy only avoids a refusal; the commit's read
decides (`docs/guidance/engineering/adversarial-design.md`, "A copy of another party's
rule only avoids a refusal").

Rejected:

- A versioned `pool_views` key. `pool_views` holds content a domain shapes, and the service
  never names a domain's view.
- The storefront reading the tag and holding the providers' defaults. Each default would
  live in two services, and a drift would refuse a seller's commits.
- Widening the synchronous port to take the projection.
- Holding the site's whole projection generation on one unreadable value (design review
  15, F3). It holds unrelated pools, against the declaration reader's per-pool rule.
- Each domain deriving what its commit carries.

### D7 — A compute option publishes its clause's deadline, capped at its pool's

A compute option whose mechanism has a lifecycle adapter publishes the payments clause's
`delivery_deadline_seconds`, however the clause was resolved, never above the value the
candidate's pool resolves; where the clause states none, it publishes the pool's value;
with neither, it publishes without the term, with the existing diagnostic.

| Clause | Pool | Published |
|---|---|---|
| 1200 | 1800 | 1200 |
| 1200 | 900 | 900, and the cap is reported |
| none | 1800 | 1800 |
| 1200 | none | 1200 |

- **One function.** Both compositions and both paths apply this rule through one shared
  function, run where publication's `diagnose` is reachable. It returns the published
  value and, where it lowered a clause's, a report naming the site, the pool, the
  mechanism, the configured and the published values (reason
  `delivery_deadline_capped_by_pool`). The payments builder receives the resolved value and
  no longer chooses between the clause and the pool.
- **One refusal on both paths.** An option whose dispute window cannot cover the published
  deadline plus the authority's minimum is refused alone, with
  `dispute_window_before_delivery_deadline`, through `diagnose` and the cycle's report, on
  the once path as on the recurring path; the candidate's other mechanisms still publish.
  Capping only eases the window and horizon checks, so the refusal arises where the pool's
  value stands alone.
- **The clause key is kept.** Marketplace 0.4.0 ships it as the supported configuration,
  and a pool that states `none` publishes the clause's deadline alone.

Why. The storefront is the authority on its listing's terms, so a value the site declares
about them is advisory: the storefront may adopt it, replace it or ignore it, and its own
resolution decides (`docs/guidance/engineering/adversarial-design.md`, "A value declared
to the deciding party can only ever be advisory"). Its copy of the site's ceiling only
avoids promising what the commit would refuse ("A copy of another party's rule only avoids
a refusal"). So the pool's value caps the term and fills one the storefront left open, and
never raises a promise the seller chose. The once path's refusal unifies one concern
handled two ways (`docs/guidance/engineering/implementation.md`, "Composition from one
component").

Rejected:

- The pool's value replacing the clause's, reported. It has the site's value decide the
  storefront's term; it was settled while the site was to enforce exactly what was
  published.
- The pool's value as a tier between the storefront's override and its configuration. A
  seller's configured promise would rise without its choosing, and a pool value would be
  merged into a clause resolved from another tier.
- The clause's value alone, capped, with the pool's never adopted. A seller with no clause
  deadline would publish options a default buyer refuses, though the site enforces its
  default.
- No cap. It publishes terms every commit refuses.
- Leaving the once path as it is. A pool's value would take a candidate's whole listing
  down.

### D8 — What `marketplace-v0.4.0` is owed, and the ordering left for the first major release

Read against `marketplace-v0.4.0`. Sites and storefronts are upgraded together by one
business, so no upgrade-order step is owed between them; what is owed is the persisted
state and configuration that release carried.

- **Leases.** A lease a 0.4.0 site committed carries no deadline and is due only at its
  end; the operator handbook's manual procedure still covers it.
- **Pools.** A pool stored under 0.4.0 states nothing, so on upgrade it resolves its
  provider's default for new commits. A deal accepted under 0.4.0 with a clause value
  above that default, and committed after the upgrade, is refused at commit. The operator
  handbook's upgrade note says so: an operator with such clauses states a value at least
  as large, or `none`, on those pools before upgrading.
- **Configuration.** The payments clause's `delivery_deadline_seconds` keeps its meaning;
  no setting is added.
- **Wire.** The commit field, the projection field and the lease view's field are
  optional additions; the `lease_ended` record's cause and phase are open strings.

Where an ordering between independently operated parties would matter, recorded for the
first major release (`docs/development/ARCHITECTURE.md`, "Operators"): a storefront that
predates this change commits no deadline, so a site that has it enforces the pool's
default, which may be shorter than the clause that storefront published.

Rejected: an operator handbook step to upgrade storefronts before sites, and
compatibility paragraphs for a 0.4.0 storefront against a new site. Neither is a supported
deployment.

### D9 — The bare-metal storefront's commitment instant comes from its time source

The bare-metal storefront's `SELECT unixepoch()` for a deal not paid through payments
reads the database's wall clock, which the process's one time source does not govern
(`docs/guidance/engineering/implementation.md`, "One time source per process"). The
instant comes from the process's time source instead. It no longer reaches the site
(D1); it is fixed here as a small, understood defect found while working the change.

Rejected: an unowned gap in the change index; deriving the instant alike in both domains,
which needs a decision on which instant commits such a deal.

## Questions a design answers

The site's activation deadline crosses the boundary between the storefront and the site
(`docs/guidance/engineering/adversarial-design.md`, "Questions a design answers").

1. **Authority.** The site decides when it reclaims an unactivated lease; it makes that
   stick because it holds the capacity and runs the watchdog. The storefront decides the
   published term and whether its deal was delivered; the dispute authority rules on the
   buyer's deadline.
2. **What the others hold.** The storefront holds a copy of the pool's resolved value
   (advisory, D6) and the site's signed commit answer stating the recorded deadline
   (evidence, D5). The buyer holds the published term and its own approval record.
3. **Inputs.** The anchor is derived (the site's commit). The accepted deadline is
   accepted where shorter, since a lie costs only the seller, and bounded by the pool's
   value where longer. The commitment instant is not accepted at all.
4. **Time.** The site's clock decides. The site records the anchor and the deadline at the
   first commit; a retry returns the recorded deadline.
5. **Order.** Only the site's own sequence: activation and the claim are writes to one
   ledger, and the claim is conditioned on what the due read saw (D2). The approval
   preceding the commit is causal and the site's decision does not need it proven. That
   order places the site's deadline after the buyer's only where the commit is the later
   anchor; where the lease start is, the stated bound on the two clocks does (D1).
6. **Records.** The site keeps the deadline and signs the `lease_ended` report, which
   proves the site's stated intent to its storefront; the capacity-released callback
   proves return. The storefront keeps its delivery record, its `available` record and the
   site's answers.
7. **Lies and stops.** A storefront that sends a longer deadline is bounded by the pool;
   one that sends a shorter one fails its own deal. A storefront that stops before
   delivery loses the lease at the deadline; one that stops after activation leaves the
   lease to its end, the accepted limitation Goal 8 states. A site that stops reclaims
   nothing until it runs again, and the storefront's own deadline rule still files.
8. **Deadlines.** The anchor is the later of the site's commit and the lease start, which
   the site recorded. The lease is due at or after the deadline; an activation recorded
   first wins. Where the commit is the later anchor, the site reacts later than the
   buyer's deadline by at least the gap between approval and commit; where the lease start
   is, it may react up to the stated clock bound earlier. It keeps no margin of its own:
   the storefront, whose delivery depends on the site not reclaiming early, covers the
   difference by delivering more than the bound before its deadline (D1).
9. **What no ruling restores.** The capacity a lost storefront would have held to the
   agreed end; this change bounds it to the deadline.
10. **Invoking the dispute authority.** Unchanged: the buyer files on its own evidence; the
    site's report is not needed for it.
11. **Disputes.** A buyer's non-delivery case turns on whether `available` was recorded by
    the buyer's deadline, decided from the payment authority's approval record and the
    storefront's records, as `deal-lifecycle` states; the site's report is evidence beside
    them.
12. **Silence.** A storefront's silence past the deadline ends in the reclaim and the lapse
    report, stated in the commit's answer in advance; stalling gains the seller nothing it
    could not have had by delivering.
13. **What a ruling can enforce.** Unchanged by this change: the payment authority's held
    funds.

## Implementation cadence

One round, two sessions, before the round's review:

1. **The site and provisioning side.** The tag, its validation and its resolution; the
   provider declarations; the port's new fact; the column and both hosting services'
   migrations; the commit's field, its decision transaction, the ceiling's 409 and the
   no-lease-end rule; the due read and the claim on all three transitions, through the
   port's wrappers; the lifecycle's lapse context and the lapse report recorded before a
   direct failure's own; the projection field and its reader, unreadable values included;
   the reservation and lease views and the client's pass-through.
2. **The storefront side.** Delivery sending the accepted deadline and its refused-commit
   handling; the shared publication function, its capped-value report and the once path's
   single-option refusal; the candidates carrying the pool's value, and holding a pool
   whose projected deadline is unreadable; the classification of the lapse; the bare-metal
   time read; the lane scenario; the operator handbook's upgrade note, its clock bound
   between site and storefront (D1), and its rewritten "Leases the storefront has not
   delivered".

Provisional test levels, for planning and review to confirm or move: the claim in both
orders on each of the three transitions, the ceiling, the anchor, a pool edit and a commit
with no lease end are library integration in `kit/site`, whose reader double gains the
fact; the tag is unit in `kit/resource-pools-contracts` and library integration in
`kit/resource-pools`; the provisioning service's composition test holds the reader to the
port's new member; the migration is each hosting service's chain test; the commit's field,
its 409 and, under clock doubles, the properties that with the start passed at commit the
site's deadline falls after the delivery record's in real time whatever the clocks'
offset, and that with a future start and the site's clock fast by an offset within the
bound it falls no more than that offset before, are the delivery path's integration suite;
a direct release failure at the deadline recording the lapse report before its own is
library integration in `kit/site`; the projected deadline's reader, its unreadable values
included, is unit in `kit/resource-pools-contracts`; publication's rule, its
report and the once path's refusal are storefront unit and integration tests; and one VM
lane scenario holds the storefront's loops before delivery, sets lane time past the
deadline, steps the watchdog, and sees the site reclaim and the report reach the storefront
once its loops resume. A real-host teardown after an interrupted create is
`complete-real-provisioning-qualification`'s to hold, as its row records.

## Implementation notes

What implementation settled within the decisions above, the departures from the plan and
why, and what it left as known limits.

**The tag and its resolution (refines D3).**

- A stored value the validation refuses reads as nothing stated
  (`stated_delivery_deadline`). Policy tags were free-form before the tag was read, so a
  pool stored then with such a value resolves its provider's default. It does not fail a
  commit or the projection.
- The resolver has its own module beside the host requirement's
  (`kit/resource-pools/src/market_resource_pools/delivery_deadline.py`). The projection
  and `ResourcePoolFacts` both call it, and so does the API-credit host's projection, with
  no provider default (implementation review 26, F2).
- The tag has no upper bound. A deadline, accepted or the pool's, past what a `datetime`
  can add is refused at commit as a conflict, with nothing written, rather than raising
  out of the commit. Neither D1 nor the delta states this; the round's review did not move
  it to a bound on the wire model or the tag.

**The commit and the claim (refines D1, D2).**

- The commit route runs again on an exact retry. A repeat answers the recorded deadline
  without reading the pool, after a pool change and a clock step alike.
- The claim is atomic against activation through the ledger's lock. The provisioning
  service composes one ledger for its lifecycle and its activation route. The transitions
  take no SQLite writer slot of their own, so two ledgers over one file would not be
  atomic.
- A failure report's cause is always `release_failed`, whatever cause its end context
  names. The ledger sets it, and the lifecycle passes the context unmodified.
- A retried release (`retry_release`) of an unactivated lease past its deadline, with no
  end context of its own, builds an `activation_lapsed` context through
  `_due_end_context`. Where the claim recorded the lapse's `end` report it already exists,
  so only a lease that failed before the site recorded deadlines could gain one.

**Classification (refines D5).**

- What the pending branch waits for is end service's own rule. `kit/deal-servicing`'s
  journal exports it as `payment_unobserved(session, record, instant)`: a deal that is
  not once-only waits for an observation made at or after the instant, and a once-only
  deal, or one with no seller projection, never waits. Its deadline barrier calls it at
  the deadline, and both storefronts' classifiers call it at the report's instant.
- A lapse reported after the deal's own deadline passed, but before end service recorded
  that missed deadline, waits. End service records the missed deadline with its filing at
  its next admission, whatever end is selected after it, so classifying the report first
  would file the one failure twice. `activation_lapse` therefore arises only where the
  site lapsed at or before the deal's own deadline, or the deal accepted none.
- A lapse whose instant equals the deal's own deadline is the seller's `activation_lapse`
  (`deadline < event.effective_at` is the wait). It was first left pending, and then it
  never resolved. End service counts a deadline missed only after its instant (`admit`,
  `now > record.deadline`), and once the pending report was the selected end at that
  instant, `admit` answered `ended` without recording the missed deadline, so nothing was
  filed. Lane time produces this tie for every lease starting after its commit, since both
  deadlines run from the agreed start on one clock. So does a lease approved and committed
  in the same second. The lane scenario's report is therefore classified on receipt, not
  once the storefront's loops resume as planned, and its deal-servicing step sends the
  filing.
- A report naming the activation phase while something was available stays pending. The
  storefront recorded availability the site never saw activated, which D5 does not
  classify.
- Considered and declined: naming the `no_deal` answer as a shared constant (the VM
  storefront has one, bare metal a literal; the site's consumer reads only an
  `unsupported` answer), and adding it to `LEASE_ENDED_CALLBACK`. Not verified, left as
  found: the VM route's outer `KeyError` would still answer 404 should `site_report` raise
  one for a deal with a hold and no servicing record.

**Publication (refines D6, D7).**

- D7 says the payments builder receives the resolved value. Only a clause's mechanism
  reads that clause's input, so publication cannot compute the value for the builder.
  The builder is instead handed the pool's `PoolDeliveryDeadline` as the
  `pool_delivery_deadline` resource and resolves its clause's own deadline through it.
- The cap's report names neither site nor pool, because the storefronts' existing
  `publication_diagnostic` adds `site_id`, `pool_id` and `source`, and an entry carrying
  either key would collide there. On the paths that only log a diagnostic (the VM
  stored-listing rebuild, `derive_listing` with no recorder) the detail therefore names
  neither.
- D6 had each listing source carry the projected value on its candidates. Instead, one
  reader at the port serves both storefronts on every path:
  `SiteProjectionState.pool_delivery_deadline` in `kit/capacity-publication`. The VM
  create path builds its settlement resources from the listing request rather than the
  candidate, and a listing rebuilt from its stored record has no candidate value. The value
  is read when an option is derived, not from the generation that cleared the pool. So a
  poll landing between the two that makes it unreadable refuses that candidate as
  `payload_unbuildable` for one cycle, rather than as the pool's hold.
- Known limits: a VM listing created naming only a resource carries no pool id to the
  port, so it publishes its clause's deadline uncapped, while the site enforces the pool's
  at commit. A compute once option with no deadline whose dispute window is short of the
  authority's minimum alone still raises a plain refusal, so its whole candidate is
  `payload_unbuildable`; D7 unifies only the deadline case. The VM runtime's wiring in
  `server.py` is exercised by no test, and no lane can show either storefront's wiring:
  the lanes' pools project 1800 and 7200, above their clauses' 300, so an unwired port
  publishes the same terms.

**Tests.**

- `test_commit_clocks.py` places the clock offset between the storefront's journal and
  the site. The signed hop reads the process time source at both ends, so the offset never
  crosses that hop. The test stands up the real site in process, which is why the
  compute-delivery wheel's `dev` group gained eight dependencies, each commented; the
  wheel's runtime dependencies are unchanged (owner's note 28, O1).
- The delivery path's rig binds its payment adapter to one negotiation id, so a test
  drives a second deal through `Rig.another_deal`. A test composing its own settlement
  composition sets `delivery_deadline_for_pool` itself: the VM and bare-metal
  `recurring_world` take `projected`, which maps each pool to its projected value.
- The lane scenario buys through the hosted payments deal's typed clients, not `market
  buy`, whose buy blocks on a delivery the scenario never makes. Its stage 01 restates
  most of `payment_deal.commit_hosted_deal` rather than widening a helper every hosted VM
  scenario uses. `check-leases` runs no event delivery: the provisioning service's worker
  pushes reports on its own timer, which the lanes do not hold, so the scenario runs one
  event-delivery cycle before it reads at the storefront. A lane module cannot run twice
  on one stack, since a listing's binding to its resource outlives the listing.

**Versions.** No check catches a version bump too small for its edit, or a floor below a
name its consumer imports. `make check-release-versions` compares only versions a release
recorded, so it passes a bumped version unread. The bumps this change owed were found by
reading each touched package's diff against `dev` and `marketplace-v0.4.0`'s release
record. The first such reading missed `arkhai-kit-arkhai-payments`, which a fresh-context
check then found.

## Open Questions

### A digest binding on the lease-end report

The site's `lease_ended` report could carry a digest of the deal's commitment, so that a
third party could check that the lapse followed the approval. Nothing needs it now: the
site's decision rests on its own commit, and the dispute authority rules on the buyer's
deadline from the payment authority's record. Revisit when a site's operator is not its
storefront's — the trigger D8 names — since the site's report would then be evidence
between separate businesses, and a commercial identity crossing the provisioning boundary
would need its own design.

## Design promotion record

Each `spec.md` named below is written by the archive from this change's deltas. The roadmap update (Goal 8: the gap row removed, the current state and accepted limitations rewritten, the change dropped from "Done when") and the change index update (this row, the campaign's graph and prose, and two unowned rows for the publication limits) are part of closeout's roadmap and campaign index currency.

| Accepted decision | Permanent location |
|---|---|
| D1 — The site records an activation deadline at commit, on its own clock | [`site-capacity/spec.md`, "Commit records an activation deadline on the site's own clock"](../../../specs/site-capacity/spec.md#requirement-commit-records-an-activation-deadline-on-the-sites-own-clock); [`site-capacity/spec.md`, "Commit begins a lease once and never resurrects one"](../../../specs/site-capacity/spec.md#requirement-commit-begins-a-lease-once-and-never-resurrects-one); [`site-capacity` companion, "Reservation lifecycle"](../../../specs/site-capacity/architecture.md#reservation-lifecycle); [`site-capacity/exceptions.md`](../../../specs/site-capacity/exceptions.md) (the commit's repeat rule against `adversarial-design.md`, "A retry is the same request"); [`site-capacity/testing.md`, "Activation deadline and the expiry claim"](../../../specs/site-capacity/testing.md#activation-deadline-and-the-expiry-claim); [`ARCHITECTURE.md`, "Site authority"](../../../../docs/development/ARCHITECTURE.md#site-authority); [operator handbook, "Leases the storefront has not delivered"](../../../../docs/operator-handbook.md#leases-the-storefront-has-not-delivered) (the clock bound) |
| D2 — Expiry claims the lease as it read it, on every path out of `leased` | [`site-capacity/spec.md`, "An unactivated lease is due at its activation deadline"](../../../specs/site-capacity/spec.md#requirement-an-unactivated-lease-is-due-at-its-activation-deadline); [`site-capacity/spec.md`, "The lease lifecycle's writes are conditional transitions"](../../../specs/site-capacity/spec.md#requirement-the-lease-lifecycles-writes-are-conditional-transitions); [`physical-provisioning/spec.md`, "The lease watchdog releases a lease the site reports due"](../../../specs/physical-provisioning/spec.md#requirement-the-lease-watchdog-releases-a-lease-the-site-reports-due); [`site-capacity` companion, "Reservation lifecycle"](../../../specs/site-capacity/architecture.md#reservation-lifecycle); [`physical-provisioning` companion, "Proof-driven release"](../../../specs/physical-provisioning/architecture.md#proof-driven-release); [`ARCHITECTURE.md`, "Recovery workers"](../../../../docs/development/ARCHITECTURE.md#recovery-workers) |
| D3 — A pool states a deadline, nothing, or none | [`resource-pool-management/spec.md`, "A pool states its delivery deadline, nothing, or none"](../../../specs/resource-pool-management/spec.md#requirement-a-pool-states-its-delivery-deadline-nothing-or-none); [`resource-pool-management/spec.md`, "Providers declare a default delivery deadline"](../../../specs/resource-pool-management/spec.md#requirement-providers-declare-a-default-delivery-deadline); [`resource-pool-management/spec.md`, "The pool authority answers the site's pool facts"](../../../specs/resource-pool-management/spec.md#requirement-the-pool-authority-answers-the-sites-pool-facts); [`site-capacity/spec.md`, "The site authority reads pool facts through an injected port"](../../../specs/site-capacity/spec.md#requirement-the-site-authority-reads-pool-facts-through-an-injected-port); [`resource-pool-management` companion, "Capacity bounds and listing terms"](../../../specs/resource-pool-management/architecture.md#capacity-bounds-and-listing-terms); [`resource-pool-management/configuration.md`, "Pool definitions"](../../../specs/resource-pool-management/configuration.md#pool-definitions); [`site-capacity` companion, "Declared capacity and connection identity"](../../../specs/site-capacity/architecture.md#declared-capacity-and-connection-identity); [`site-capacity/testing.md`, "Activation deadline and the expiry claim"](../../../specs/site-capacity/testing.md#activation-deadline-and-the-expiry-claim); [`ARCHITECTURE.md`, "Resource pools"](../../../../docs/development/ARCHITECTURE.md#resource-pools); [operator handbook, "Pool definitions"](../../../../docs/operator-handbook.md#pool-definitions) |
| D4 — An end calculated from what a deal has funded is `end-delivery-when-funding-runs-out`'s | No permanent destination: a boundary between two changes, held in this design and in `end-delivery-when-funding-runs-out`'s; the roadmap's Goal 8 keeps that change's gap |
| D5 — An activation lapse is lease-end evidence, and the deadline is shown | [`physical-provisioning/spec.md`, "An activation lapse is reported as an intended lease end"](../../../specs/physical-provisioning/spec.md#requirement-an-activation-lapse-is-reported-as-an-intended-lease-end); [`compute-provisioning-contract/spec.md`, "A lease view shows the lease's activation deadline"](../../../specs/compute-provisioning-contract/spec.md#requirement-a-lease-view-shows-the-leases-activation-deadline); [`deal-lifecycle/spec.md`, "A site's activation-lapse report is classified by its cause and its phase"](../../../specs/deal-lifecycle/spec.md#requirement-a-sites-activation-lapse-report-is-classified-by-its-cause-and-its-phase); [`deal-lifecycle/spec.md`, "A storefront acknowledges a lease-end report of a reservation outside its deals"](../../../specs/deal-lifecycle/spec.md#requirement-a-storefront-acknowledges-a-lease-end-report-of-a-reservation-outside-its-deals); [`deal-lifecycle/spec.md`, "End service keeps the earliest final request"](../../../specs/deal-lifecycle/spec.md#requirement-end-service-keeps-the-earliest-final-request); [`deal-lifecycle/spec.md`, "The recorded end retains cause and source"](../../../specs/deal-lifecycle/spec.md#requirement-the-recorded-end-retains-cause-and-source); [`site-capacity` companion, "Intended-end evidence"](../../../specs/site-capacity/architecture.md#intended-end-evidence); [`physical-provisioning` companion, "Lease-end report delivery"](../../../specs/physical-provisioning/architecture.md#lease-end-report-delivery); [`deal-lifecycle` companion, "Site evidence and retention"](../../../specs/deal-lifecycle/architecture.md#site-evidence-and-retention); [`deal-lifecycle` companion, "One end instant, transactional admission"](../../../specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission) |
| D6 — The storefront sends the accepted deadline, and reads the pool's value from the projection | [`compute-delivery/spec.md`, "Delivery commits the Agreement window"](../../../specs/compute-delivery/spec.md#requirement-delivery-commits-the-agreement-window); [`site-capacity/spec.md`, "Resource-pool projection metadata"](../../../specs/site-capacity/spec.md#requirement-resource-pool-projection-metadata); [`compute-delivery` companion, "Commit and hold adoption"](../../../specs/compute-delivery/architecture.md#commit-and-hold-adoption); [`compute-delivery` companion, "Position"](../../../specs/compute-delivery/architecture.md#position), with the diagram [`delivery-path.svg`](../../../specs/compute-delivery/delivery-path.svg) beside its source [`delivery-path.drawio`](../../../specs/compute-delivery/delivery-path.drawio); [`compute-delivery` companion, "The end hand-off"](../../../specs/compute-delivery/architecture.md#the-end-hand-off); [`storefront-publication` companion, "The pool's delivery deadline"](../../../specs/storefront-publication/architecture.md#the-pools-delivery-deadline), under "Compute terms of sale" |
| D7 — A compute option publishes its clause's deadline, capped at its pool's | [`storefront-publication/spec.md`, "A compute option's delivery deadline is its clause's, capped at its pool's"](../../../specs/storefront-publication/spec.md#requirement-a-compute-options-delivery-deadline-is-its-clauses-capped-at-its-pools); [`deal-lifecycle/spec.md`, "The delivery deadline is the availability term the clause sets within the site's ceiling"](../../../specs/deal-lifecycle/spec.md#requirement-the-delivery-deadline-is-the-availability-term-the-clause-sets-within-the-sites-ceiling); [`deal-lifecycle/spec.md`, "Lifecycle terms are part of the selected option"](../../../specs/deal-lifecycle/spec.md#requirement-lifecycle-terms-are-part-of-the-selected-option); [`storefront-publication` companion, "One per-clause step for both compute domains"](../../../specs/storefront-publication/architecture.md#one-per-clause-step-for-both-compute-domains); [`settlement-configuration/configuration.md`, "Settlement consumer configuration and cutover"](../../../specs/settlement-configuration/configuration.md#settlement-consumer-configuration-and-cutover); [seller quickstart, "Offering on-demand and spot"](../../../../docs/seller-quickstart.md#offering-on-demand-and-spot); [`ROADMAP.md`, Goal 8](../../../../docs/development/ROADMAP.md#goal-8--sell-compute-by-the-period-until-either-party-stops) (current state and accepted limitations) |
| D8 — What `marketplace-v0.4.0` is owed, and the ordering left for the first major release | [operator handbook, "What the upgrade from v0.3.0 changes"](../../../../docs/operator-handbook.md#what-the-upgrade-from-v030-changes) (written in implementation). The release's notes are its release pull request's description, written at release from the archived changes and the operator handbook's upgrade notes ([release handbook, "The release pull request"](../../../../docs/release-handbook.md#the-release-pull-request)); closeout writes none. The ordering for the first major release stays in this design |
| D9 — The bare-metal storefront's commitment instant comes from its time source | No permanent destination: a defect fixed under [`implementation.md`, "One time source per process"](../../../../docs/guidance/engineering/implementation.md#one-time-source-per-process), already written |
