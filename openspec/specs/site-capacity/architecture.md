# Site Capacity Architecture

The [normative contract](spec.md) defines reservation and projection behavior. This document explains why capacity admission is a separate authority from storefront publication and fulfillment execution.

## Admission authority

A site is the serialization point for competing reservations in one failure domain. Storefronts may cache and aggregate availability, but only the site can atomically decide whether capacity remains admissible.

```text
storefront projection (advisory)
            ↓ request
site reservation ledger (authoritative)
            ↓ committed reservation
fulfillment scheduling
```

Putting the ledger outside storefronts allows several sellers or processes to share supply without treating independently refreshed caches as locks. It also lets a reservation outlive the storefront process that initiated it.

What a storefront asks the ledger to probe or reserve is a capacity claim, one mapping read in two ways. Its `dimensions` are quantities, each matched by sufficiency: the resource must have at least that much of the dimension free, and a dimension the resource does not declare has none. A claim carrying no `dimensions` map asks a unit count under one of the composition's unit keys, which is read as its mirror dimension. Every remaining key but the `offering_mode`, which the resource's pool must deliver, is matched by equality against the declaration's attributes and its own facts, in one namespace: the pool or resource a claim names, its `resource_type`, and each attribute such as a GPU model. A claim that names no `resource_type` matches any.

The ledger records the claim's offering mode on the reservation and reads it from there afterwards. A reservation row that records none is never executed: settlement assignment refuses it, and no executor target or reference is written to it.

## Declared capacity and connection identity

What a site sells is declared by capacity declarations: a Physical Resource's shape
and quantity across every dimension it names, its pool, the categorical attributes
claims match, and, where it is delivered through a host, that host's `host_id`. A
host record is connection identity — how the provisioner reaches a machine — and
supplies no capacity. The resource-pool projection is built from declarations: every
declaration projects, and no entry carries host connection identity. A host record's
connection is joined to a declaration only where it is used, at dispatch, which
refuses a host with no record. Joining earlier would add nothing a projection
consumer reads and would carry the provisioner's connection address to storefronts.

A listing whose delivery has no usable host is the same as a listing with no host,
and neither appears. Where a declaration's pool is backed and the pool's provider
delivers through a host, the declaration has a usable host only when it names one
that is registered and enabled. A disabled host, a host never registered, and no
host at all leave a backed listing equally undeliverable, so one predicate,
`declaration_has_usable_host` in `market_site.deliverable_hosts`, decides
all three, and every layer that decides what is offered applies it itself: admission
(probe, reserve, resize), the rebind recheck, settlement scheduling, and the ledger's
offered read. A declaration without a usable host is neither admitted nor placed,
and projects not enabled. The rule does not apply in an unbacked pool, whose
listings deliver nothing through a host and legitimately name none, nor where the
provider needs no host. Disabling a host thereby drains it: nothing new lands on
it, while an assignment already made keeps its host and its create waits at
dispatch until the host is enabled again. The predicate takes the pool's need for a
host as a boolean, so it names no provider: the site owns it and the
`DeliverableHosts` protocol beside it, `kit/fulfillment`'s scheduler and the compute
relay report take both from `market_site`, and the pool authority keeps only the
mapping from a pool's provider to that need (`market_resource_pools.host_requirement`).

Which hosts take new delivery is the host registry's fact, and the site keeps no
copy of it. The composition that owns hosts supplies a `DeliverableHosts` report,
the identifiers of registered, enabled hosts less any it withholds from new
delivery, and the ledger and the scheduler read it in the session of the
transaction that decides. The compute composition withholds every host placed
in, or declared in, a pool on a disabled relay, which is how a relay's drain
keeps new deliveries off it without the site learning of relays
([physical provisioning, "Disabling a relay drains it"](../physical-provisioning/architecture.md#disabling-a-relay-drains-it)). The fact keeps one authority and
is read where it is kept, so the decision is judged against the host state its own
transaction sees, and nothing is copied, migrated, or put on a wire. That holds only
if the transaction has begun before the first read the decision rests on. The SQLite
driver begins one only at the first write, and a host write does not take the
ledger's lock, so each ledger decision path — probe, reserve, resize, the
own-session rebind, and the offered read — begins `BEGIN IMMEDIATE` after lapsing
stale holds, which commits, and before reading, as scheduling's unit of work already
does; a host write through another session then commits only after the decision
ends. The cost is that a projection read waits behind another writer, within the
busy timeout. The site learns
only `host_id`s, which declarations already carry, and no connection information.
This is the shape the release guard and the host pool-change hooks already have: a
narrow interface a lower layer defines without naming the upper one. A composition
can supply it only where hosts share the ledger's database, which holds for every
host-delivering provider, since all run inside the compute provisioning service. The
site keeps no copy of its own, such as an eligibility column a host hook would keep current:
it would be a second copy of a host fact that drifts wherever a write path misses the
hook. Nor is the set read before the decision and passed in, which would let a disable
commit between the read and the decision. A composition that supplies a host
requirement but no report treats every named host as usable; one that supplies no
requirement, as API credits does, applies no host rule.

The site decides on five facts of a Resource Pool — whether it exists, whether it is
enabled, the offering modes it delivers, whether its declarations need a host, and
the delivery deadline it resolves — and the pool is another authority's record, so
the site reads none of its storage.
`kit/site` defines a pool-facts port, `PoolFactsReader` in `market_site.pool_facts`,
and the ledger requires one at construction: it has no default, so no composition can
omit it and no permissive reader exists to fall back on. Each decision reads each pool
it touches once, in its own session, so admission judges the pool inside the
transaction that creates the reservation, under the ledger's serialization, and a
pool's deliverable modes cannot narrow between the check and the write. Registration
refuses a pool the reader reports as not existing; probe, reserve, resize, and the
rebind recheck admit only into an enabled pool declaring the requested mode, then
apply the usable-host predicate with the pool's `needs_host`; a pool whose declaration
cannot be read admits nothing. The port's values are structural, `PoolFacts` as much
as the reader, so a reader answers it with values of its own and never imports
`market_site`: the edge runs from the composition root to both authorities, never
between them. The pool authority's `ResourcePoolFacts` answers it from the stored
pool, resolving the pool's provider against the composition's host requirement into
`needs_host`, and reports a missing pool as not existing, not enabled, with unreadable
modes, and needing a host exactly when a requirement is supplied. It resolves the
pool's delivery deadline from the pool's `delivery_deadline_seconds` tag and the
provider defaults its composition supplies, and reports a missing pool as resolving
none, so the site learns the resolved number of seconds, or none, and nothing of the
tag or a default
([resource-pool management, "Capacity bounds and listing terms"](../resource-pool-management/architecture.md#capacity-bounds-and-listing-terms)).
A first commit reads that fact alone, to bound and fill a lease's activation
deadline ([Reservation lifecycle](#reservation-lifecycle)). The provisioning
service composes it with the merged requirement its scheduler applies too, so
admission and placement judge a pool's need for a host alike, and with the providers'
merged delivery-deadline defaults, and holds the test that
the reader's values carry every member the port declares; API credits composes it
with no requirement and no default, so no pool needs a host, its admission is
host-agnostic, and only a pool stating a number resolves a deadline
([resource-pool management, "Ownership boundary"](../resource-pool-management/architecture.md#ownership-boundary)).
`kit/site` imports and declares neither pool distribution, which its boundary test,
`kit/site/tests/unit/test_import_boundaries.py`, holds, since the layer and scope rules
cannot see an edge between two kits of empty scope. The kit-area order does not
sanction the edge, since amending it to do so would retire the rule that authorities
build on the foundation alone, and leave each new fact half a row read and half an
injected value. Nor does the port have a method per fact, which would move the site's
admission rules into the reader, or a raw row view, which would keep the site
interpreting pool tags.

Projected `enabled` follows admission. A storefront mirrors admission's constraints
from its projections only to avoid committing to what admission will refuse, so
the projection states what admission enforces: a declaration's projected `enabled`
is its own `enabled` and a usable host. Storefronts already close a disabled
source's listings and reopen them under their original identities when it returns,
and their inventory guard refuses a listing whose declaration is no longer enabled,
so no storefront, wire shape, or event changes for it. No additive per-member field
such as `host_enabled` carries the host's part, since no consumer needs the
distinction and every consumer would have to learn it; nor do the projections omit
such a declaration, since omitting it would hide it from consumers for no gain. The operator's own
listing keeps each declaration's stored `enabled`, so an operator sees what they
declared.

The ledger states each declaration's offered `enabled` in one read,
`list_offered_resources`, which takes the declarations, each pool's facts through
the port, and the deliverable-host report in one transaction, reading the report at
most once, and only once a pool needs a host. The capacity-bucket projection, the
advisory snapshot, and the compute service's resource-pool projection are all built
from it, so the domain views that projection builds, bare metal's `available` among
them, cannot drift from the capacity-bucket projection, and no projection builder
reads a host. The read judges a pool by whether it declares a deliverable offering
mode, as admission does, rather than by its backing, which the port does not carry:
an unbacked pool delivers nothing, so a pool declaring no deliverable mode keeps its
declarations' own `enabled`. A pool whose modes cannot be read, a missing pool among
them, is judged to deliver, so wherever it needs a host the host rule applies rather
than being skipped: its declarations are offered enabled only with a usable host.
Admission refuses them whatever their host, since such a pool delivers no mode it can
read, so the offered read can show enabled a declaration that admission refuses.
The ledger applies the rule rather than each projection builder, which would call the
rule from two places and read hosts in a session apart from the declarations. This makes
the ledger hold projection logic beside its records; a ledger would better be closer
to a raw data structure, with projection logic kept apart from it, but the ledger
already mixes the two, and separating them is a change of its own.

The alternatives each left capacity with more than one authority. Adding vCPU, RAM,
and disk columns to hosts would have folded sellable capacity into records whose
job is SSH users, key material, and addressing, and an Ansible inventory is a poor
carrier for declarations because it exists to describe how to reach a machine.
Keeping GPUs on hosts and moving the other dimensions to declarations would have
left two partial authorities in one service. So declarations own every dimension,
and a host record describes no hardware at all: it carries no GPU count or model,
and its storage has no column for either. Keeping them as descriptive fields would
have left a second, unchecked statement of hardware beside the declaration. A host
API request or an INI entry that still carries them has them ignored, as any field
or variable the host contract does not define is ignored: refusing or warning would
be code kept until something retires it, guarding a mistake — expecting a field
that affects nothing to be recorded — that is easily diagnosed and fixed. Before
the columns were dropped, the ordered migration read them for capacity once, at
upgrade: a host with GPUs that no declaration named received a declaration derived
from it. No host write declares capacity —
not a host definitions document, not an INI inventory submitted to the import
route, and not the host API — because a declaration made as a side effect of listing a host would sell
it before its administrator decided how, and would make one host behave
differently by the entry point that wrote it.

One declaration type serves every entry point — single registration, a mounted or
submitted definitions document, and capacity import — with the same validation and
the same refusals, so a declaration means the same thing however it arrives. Every
declaration names its pool, and a stored row with none is malformed: it is reported
by the administrative listing, so an operator can find and re-declare it, but is
projected, admitted, scheduled, and moved as a member of no pool, rather than read
as `default` or as a pool named for its resource. The ledger skips such a row before
reading any pool fact for it: the offered read reports it not offered, so the advisory
snapshot omits it, and each read logs it. The column stays nullable rather than
backfilled or refused by a migration, since the rows are already inert; that is worth
revisiting once anything other than the ledger writes declarations.

Administration composes with the ledger's serialization rather than around it. A
declaration's checks against stored state (a pool move while the resource holds a
live reservation, a host another declaration names) are true only until something
else commits, so a caller writing declarations into its own transaction holds the
ledger's serialization lock through that transaction's commit, and the ledger's
in-session writers refuse to run without it.

## Private accounting

Multidimensional balances are represented by private capacity buckets and current reservation debits. The public reservation identifies its lifecycle and reserved dimensions; it does not expose a backing bucket or physical-resource identity. Scheduling may atomically move the debit when selection binds the reservation to another eligible bucket.

Admission and scheduling use the same fit semantics. Every requested dimension must be present and sufficient; a missing dimension means zero availability rather than an unconstrained match. This avoids accepting a request under one predicate and selecting a resource under another.

## Reservation lifecycle

A hold protects negotiation-time intent for a bounded period. Commit makes capacity durable for execution. Release returns capacity only through the owning lifecycle. Expiry and early termination may initiate release, but physical capacity remains held until executor or provider teardown succeeds or an operator explicitly force-releases it.

Capacity is freed only behind a release guard. The ledger consults a `CapacityReleaseGuard` inside every transaction that reclaims capacity — a release, a lapsed TTL hold, and a resize's supersede step — and a refused reclaim changes nothing. The site cannot see what was delivered, so it defines the guard as a protocol and the composition that hosts it supplies the implementation: the provisioning composition's `FulfillmentReleaseGuard` permits a reclaim only once teardown is proven or nothing was dispatched ([physical provisioning](../physical-provisioning/architecture.md#proof-driven-release)). Capacity therefore never returns to scheduling, whoever asks, until then or until an operator force-releases after verifying the host, and the reservation's state distinguishes a forced release from a proven one.

A lease's activation is one instant, `activated_at_utc`, which the site records once from its own clock when the lease begins running against a provisioned resource. It is admissible only on a lease, a `leased` reservation with a lease end: activation cannot commit a hold, resurrect a lease, or undo a release an expiry or an operator claimed first, and an open-ended hold, which has no lease tail, is never activated, so every activated reservation is one the compute contract's `LeaseView` can show. Whether a lease is activated is derived from the instant and stored nowhere else, so no second field can disagree with it and truncation needs no capping of a copy. Activation changes neither the state, nor the window an earlier truncation may have shortened, nor admission, which accounts the full agreed window before and after it. Null means only that no activation is recorded: a reservation stored before the column existed records none, and that says nothing about whether its resource was delivered. The instant is a fact of the lease's lifecycle, not delivery evidence, which the deal lifecycle judges from the storefront's own records. Activation records no capacity event, because availability does not move, and pushes nothing, because the storefront that asked holds the answer; capacity release remains the one transition a site pushes to a storefront. A request carries the reservation identity alone and no instant, so the recorded instant is the site's whatever time the caller acted ([`adversarial-design.md`, "A decision about time is made on its authority's clock"](../../../docs/guidance/engineering/adversarial-design.md#a-decision-about-time-is-made-on-its-authoritys-clock)). The site's clock is the time source of the process hosting it, the provisioning service or the API-credits service: every instant the site records or compares — hold expiry, lease due, activation, release requests and lease-ended reports — and every stored time its logic reads come from that source, so under injected time a hold lapses and a lease falls due when that process is set past it, not when wall time passes ([injected time](../injected-time/architecture.md#database-times)).

A lease that is never activated is reclaimed at its activation deadline, `activation_deadline_utc`, which the site records once, at the lease's first commit, on its own clock ([spec](spec.md#requirement-commit-records-an-activation-deadline-on-the-sites-own-clock)). The deadline is the later of the site's instant of that commit and the lease start, plus the deal's accepted `delivery_deadline_seconds` where the commit carries it, else plus the delivery deadline the reservation's pool resolves. The site is the authority on reclaiming its own capacity, so the deadline runs from an anchor it recorded itself ([`adversarial-design.md`, "A deadline runs from an instant its authority recorded"](../../../docs/guidance/engineering/adversarial-design.md#a-deadline-runs-from-an-instant-its-authority-recorded)); the commit carries no commitment instant, which the site could neither derive nor verify and which could only ever shorten its safeguard. The accepted value is one the site cannot verify either, so it is accepted where shorter, since a short deadline costs only the seller whose deal fails first, and bounded by the pool where longer: a first commit whose accepted deadline exceeds what the pool resolves is refused as a conflict, 409, with nothing written, so the storefront records its seller failure before anything is dispatched and releases the reservation through its no-dispatch path. A pool that resolves none sets no ceiling and fills nothing in, and the agreed end the site already admitted is the bound; it does not stop the site enforcing a deadline the commit carries, so enforcement does not vary by pool. The pool read is that of the bucket the reservation is bound to, made in the decision transaction the commit opens, as the other decision paths do, so a pool edit cannot fall between the read and the write. A deadline past any instant the site can record is refused as a conflict the same way. A commit naming no lease end, a quota hold among them, records none whatever it carries or its pool resolves: a deadline is a lease's, and a hold has neither an end nor a watchdog. A reservation committed before the column existed records none and is due only at its end.

The recorded deadline does not move ([`adversarial-design.md`, "A recorded instant does not move"](../../../docs/guidance/engineering/adversarial-design.md#a-recorded-instant-does-not-move)). Activation writes only `activated_at_utc`, truncation moves only the agreed end, and a rebinding to a bucket in another pool leaves it. A repeated commit returns the reservation as recorded, whatever deadline or window it names and whatever the pool resolves by then, and is not judged again against the ceiling: refusing it would hand a deal already dispatched to the storefront's refused-commit path, as refusing a changed window would. That departs from the shared rule that a changed repeat is refused, and the departure is recorded in this capability's [exceptions](exceptions.md). Shortening a pool reclaims nothing early, because the deal was accepted at the longer value.

A lease with a deadline and no recorded activation is due at or after the earlier of its deadline and its agreed end, an instant equal to the reading counting as due; every other lease is due at its agreed end ([spec](spec.md#requirement-an-unactivated-lease-is-due-at-its-activation-deadline)). No phase is stored beside the deadline: an unactivated lease is one whose `activated_at_utc` is null. An elapsed deadline frees nothing by itself: admission accounts the agreed window until release succeeds behind the release guard. The due read, `list_lease_due`, returns each due lease's view carrying what made it due — its end, its deadline and its activation — from which `market_site.LeaseObservation` is built. Every transition the lease lifecycle makes out of `leased` for a lease it read as due — the direct release where nothing was dispatched, recording a release failure, and entering `releasing` — takes that observation, through the `SiteAuthorityPort` wrappers (`record_release_success`, `record_release_failure`, `begin_release`) as well as the ledger, and is refused, inside the ledger's serialized transaction, where any of the three differs: nothing is written and no event, report or guard call is made, and the next pass reads again ([spec](spec.md#requirement-the-lease-lifecycles-writes-are-conditional-transitions); [`adversarial-design.md`, "A write is conditioned on the state it read"](../../../docs/guidance/engineering/adversarial-design.md#a-write-is-conditioned-on-the-state-it-read)). The releasing pass, acting on leases already `releasing`, passes none and is conditioned on state alone. The deadline is therefore enforced by the claim, not by the clock: activation stays admissible on a `leased` reservation with a lease end, so an activation the site records before the claim wins whatever the clock read, and one requested after it is refused; the ledger's own sequence orders the two. Refusing activation by the clock would turn the watchdog's interval into an eviction. Conditioning all three transitions, not only entering `releasing`, covers a truncation, which can meet any of them, and a lease cut back before its deadline is never reported as a lapse. The rule is stated over what made the lease due rather than over the activation deadline by name, so a further deadline a site enforced would join the same claim. The claim is atomic against activation through the ledger's serialization lock, which holds within one ledger; the provisioning service composes one ledger for its lifecycle and its routes alike, and the transitions take no SQLite writer slot of their own, so two ledgers over one database file would not be ordered by it.

Where the commit is the later anchor, the site measures the accepted duration from an event that follows the storefront's approval, so in real time its deadline falls after the storefront's whatever either clock reads. Where the lease start is the later anchor, both deadlines run from the same agreed instant read on two clocks, and a site clock ahead by some amount reclaims such a lease up to that amount before the storefront's deadline. The storefront, whose deal depends on the site not reclaiming early, covers that difference: the site's clock and its storefront's are kept within the bound the operator handbook states ([`operator-handbook.md`, "Leases the storefront has not delivered"](../../../docs/operator-handbook.md#leases-the-storefront-has-not-delivered)), and a delivery recorded within that bound of the storefront's deadline, on a lease whose start follows its commit, is the seller's risk. The site applies no leeway of its own ([`adversarial-design.md`, "Where two clocks must agree, the party that depends on it covers the difference"](../../../docs/guidance/engineering/adversarial-design.md#where-two-clocks-must-agree-the-party-that-depends-on-it-covers-the-difference)): leeway at the site would hold every unactivated lease's capacity longer and make its constant one every party must know. The site's deadline is the seller's capacity safeguard, not the buyer's guarantee, which the dispute authority judges from the payment authority's approval record and the storefront's own records.

Every reserve names its placement in `placement_key`, a required top-level field of the request: `<negotiation_id>:<placement>` for a deal's hold and its settlement placement, `<fulfillment_id>:issuance` for a quota grant, `admin:<request_id>` for an administrator's reserve. The key is opaque to the site, which stores it in a unique `placement_key` column and keys replay by it alone. `deal_ref` is bookkeeping the ledger records, and nothing in it recognises a reserve, a `placement_key` inside it included. Under the key the ledger records the request it admitted — resource type, claim attributes (the pool among them), offering mode, dimensions, and the window as asked, its start and duration — and judges a replay against that record rather than the row, because commit and truncation move the row's window after admission and the exact replay of a truncated lease must still find it. An exact replay returns the recorded reservation in whatever state it has reached, held, committed or released, admitting nothing; a changed replay raises the ledger's conflict error, which the reserve route answers 409, and a request with no key, or a blank one, is refused 422. The hold's TTL is not compared: a replay returns the hold whose expiry admission fixed. The site is the ledger itself, so a replay at another site finds no key. A reserve under an unrecorded key whose `escrow_uid` a held reservation carries is refused with the same conflict error: that reservation belongs to another placement, and is neither this one's answer nor one to hold beside. A resize puts no key on its new row, which would put two rows under one key. Keying the placement's purpose, not only the deal, lets a deal replace a lapsed hold under a different placement while a lost settlement acknowledgement replays its own. A storefront's lookup before reserving again does not stand in for the key: it reads every reservation at the site, cannot refuse a changed request, and races a dying process's request.

Every state `ReservationState` defines is one a lifecycle transition writes, and no ledger operation writes a state its caller names: release takes whether it is forced, not a target state. A generic state writer would be the one way a reservation could enter a state its lifecycle forbids, so tests reach a state through the real transitions or seed the row, as `docs/guidance/engineering/integration-tests.md` permits for state no API expresses.

Two states nothing wrote, `provisioning` and `provisioning_failed`, are not defined, and no supported database holds a row in either: compute provisioning's v0.3.0 floor converted them — a `provisioning` row to `unmanaged`, whose capacity stays held until an operator repairs it, and a `provisioning_failed` row to `force_released`, whose capacity stays free, each with a failure reason naming the state it held — and the API-credit service migrates no database its own chain did not build.

## Resize as one transaction, not two calls in either order

When a negotiated shape changes for an already-held reservation, the ledger supersedes it (`resize_reservation`) rather than mutating it in place or composing two ordinary `reserve()`/`release()` calls. Two simpler designs were considered and rejected because each has a real correctness bug the other doesn't:

- **Reserve-new-then-release-old** evaluates the new shape's availability while the old hold is still artificially consuming capacity. A resource that would satisfy the new request the instant the old hold clears can incorrectly report as unavailable, because that capacity is invisible until release actually happens — a false negative, most visible exactly when the new shape targets the same resource or pool the old hold already occupies.
- **Release-old-then-reserve-new** as two separate calls fixes that visibility problem but reintroduces a different risk: if the new reservation then fails, the old one is already gone, leaving the negotiation with nothing.

Both properties — evaluating the new shape's availability *as if* the old hold were already released, and leaving the old reservation completely untouched if the new shape can't be satisfied — are only simultaneously achievable inside one transaction that releases-then-reserves internally, committing only on success and rolling back in full on failure. This generalizes the atomic-rebind pattern scheduling already uses for moving a settlement assignment between resources, to the case that pattern doesn't cover on its own: source and destination can legitimately be the same resource or pool, which is exactly when the visibility problem shows up.

## Intended-end evidence

The ledger records one immutable `lease_ended` event with the transition that
forms end intent, before executor teardown. Repeating that transition returns
the same event. The event binds reservation/site, instant, cause and source state,
including termination/failure reasons and any applicable deadline phase. In the
same transaction the ledger records a `site.lease_ended` event carrying that
payload through the event recorder its composition injects, and the kind's
record-time hook, which compute provisioning attaches, signs the report and keeps
it, so rollback removes the record, the event and the signed report together;
direct release, expiry, explicit termination, failed release and operator
force-release are all covered. A ledger composed without a recorder records no
event. The release that frees capacity records `site.capacity_released` in its own
transaction the same way. The release-failure transition records an event its
caller prepared, `provisioning.lease_release_failed` from the lease lifecycle, in
its transaction without interpreting its kind, and records nothing when it refuses
the transition, so a failure the site turned away, such as one an operator's force
release overtook, reports nothing.

The ledger stores the end context its caller hands it and writes a phase of its own
only for hold expiry (`hold_expired`, phase `reservation`); the lease lifecycle builds
every other context
([physical provisioning, "Proof-driven release"](../physical-provisioning/architecture.md#proof-driven-release)).
A lease claimed at its activation deadline ends with cause `activation_lapsed`, the
deadline as its claimed deadline and phase `activation`, beside `expiry` with phase
`lease`; the cause and the phase are open strings, so the record's version is the
same for both. A lapse report, like every other, states an intended end: it
authorizes no payment effect, and the storefront's own delivery-deadline rule and its
`delivery_end` filing do not wait for it. A release failure that takes a reservation straight out of `leased`
with an end context — an unreleasable decision, or a direct release the guard refused
— first records the end report its context names, under the transition key `end` that
a direct release and entering `releasing` use, and then its own `release_failure`
report with cause `release_failed`, the context's claimed deadline and phase and the
failure's reason, in one transaction. A failure therefore never stands as the only
report of the end it follows, and a lease claimed at its end gains the same pair on
that path. A failure after entering `releasing` records only its own report, the end
report having been recorded on entry.

A first commit's signed answer states the deadline the site recorded, as
`activation_deadline_utc` on the reservation view, through every client layer —
`kit/site-client`'s reservation model and `CapacityEffects.commit`'s result — and the
compute contract's `LeaseView` shows it beside `activated_at_utc`. That answer is the
site's signed statement, in advance, of when it will reclaim an unactivated lease
([`adversarial-design.md`, "An authority's promise to act later is signed"](../../../docs/guidance/engineering/adversarial-design.md#an-authoritys-promise-to-act-later-is-signed)).

The site's kinds are declared in `kit/site`
(`market_site.events`); the eventing system is
[`ARCHITECTURE.md`, "Events"](../../../docs/development/ARCHITECTURE.md#events).

Compute provisioning signs and persists the original wrapper under
`arkhai.site.lease-ended.v1`. Owner-scoped push and authenticated
`LeaseView.end_reports` recovery return identical signed bytes even after signer
changes. Push is a consumer of `site.lease_ended`: unsupported push parks the
configured peer's destination, transient failures retry, and old events are never
redirected on peer reconfiguration. Explicit resumption follows receiver upgrade.
See [report delivery](../physical-provisioning/architecture.md#lease-end-report-delivery).

This report states intended end, not successful teardown or financial state
([`adversarial-design.md`, "Intent and outcome are separate records"](../../../docs/guidance/engineering/adversarial-design.md#intent-and-outcome-are-separate-records)).
A due end terminates immediately; a future end truncates the lease without
extending its immutable horizon, using second precision. Storefront end service
keeps actor/cause/source and translates physical intent without importing payment
logic into the site. A separate capacity-released callback reports proven return
and alone permits normal storefront availability reconciliation. Failure keeps
capacity unavailable; force-release remains an explicit audited override.

## Projection boundaries

The site exposes two independent storefront views:

- per-resource inventory for deliberately individual-resource offerings;
- grouped currently available shapes for fungible capacity publication.

Each view has its own revision and canonical digest. Grouped rows use deterministic criteria and counts, omit physical-resource identifiers, and are never allocation targets. These properties let storefronts replace one cached projection without conflating publication convenience with admission truth.

## Event privacy and convergence

Capacity events are anonymous availability changes. Broadcasting deal context would leak one storefront's customer activity to another seller sharing the site. Deal-scoped outcomes therefore use an owner-specific channel.

Revisions make missed events detectable. A consumer that sees a gap refreshes a complete snapshot rather than attempting to infer unknown intermediate deltas. Reconciliation reacts to every capacity change, not only changes caused by the local storefront.

A change of a host's state — enabling, disabling, or registering it — changes what the site offers without recording a capacity event or advancing the capacity version, as enabling or disabling a pool does. Projection revisions and digests are computed when a projection is read, so a projection whose contents the change alters advances its revision and digest at its next read, and a storefront sees it at its next projection poll; registering a host no declaration names alters neither projection. Source-publication reconciliation then closes or reopens the listings. Admission refuses at once, so the residual is one poll interval in which a listing is advertised that fails reservation in the ordinary capacity class. The ledger emits no delta from inside each host write: that would need a hook on every host write path for a gain of one poll interval.

## Routing identity

`site_id` is selected and trusted at the storefront aggregation boundary, where it is bound to a configured provisioning connection. Provisioning-local rows are already scoped by their database authority and do not encode routing endpoints or credentials into reservation identifiers.

## Typed site clients

A site authority's client-facing surface is two separately typed clients, both in `kit/site-client`. `SiteCapacityClient` is the storefront's client for projections, probe, reserve, commit, release, lease truncation and activation, reservation reads, and the event feed, and is never used for operator writes. `SiteCapacityAdminClient` is the capacity-administration client: resource registration and listing, and capacity-definitions import. Each is built on the same authenticated transport, and neither depends on the other.

## Site ranking

Which site a reserve or probe that names no site is routed to is the storefront's choice, the second of the placement decisions [`ARCHITECTURE.md`, "Layered placement ownership"](../../../docs/development/ARCHITECTURE.md#layered-placement-ownership) maps: its `AggregateCapacityClient` ranks the storefront's sites by the `fill_first` or `most_available` policy.

The ranking policies read a live capacity snapshot taken for the request, never the projections the storefront holds for publication. A held projection may go stale because it serves listing and display; routing a reservation attempt through it would make a display cache an admission input.

## Projected feasibility matching

Ranking multiple sites for a claim (`most_available` placement) and
authoritative admission at a single site use the same claim-matching
semantics, but not the same code path by default. The core-layer
aggregator's default matcher is deliberately coarse (pool/resource
identity and quantitative dimensions only) — it cannot depend on any
kit-layer package, so it cannot know a domain's categorical attributes
(region, GPU model) the way the site's own admission path does. A
domain composing the aggregator MAY inject an exact `ClaimMatcher` that
delegates to its backing site's own authoritative matching function,
so ranking and admission agree on every field the site actually checks,
without moving site-specific matching logic into the core layer. This
is composition, not a shared implementation: the aggregator's own
default remains available to any domain whose backing site doesn't
warrant the exact match, and the same package-layering rule that keeps
core backend-agnostic still applies.

The default matcher is a coarse, best-effort hint and deliberately shares
no code with the enforcement predicates `kit/site` and fulfillment
scheduling apply. A wrong rank costs one extra round trip, when the
aggregator falls through to the next site, never an incorrect admission,
so the two matchers may diverge where an eligibility gate could not.

## Current limits

The current ledger is not a distributed consensus system for active-active replicas. Generic deal-event ownership across arbitrary storefront topologies and universal aggregation across every physical resource type are not established by the capacity contract.

A compute lease's tail shares the reservation row with API credits' quota grants, because the API-credits service hosts the whole site ledger as its quota ledger. A column the ledger maps for leases therefore lands in that service's migration chain too, though nothing there reads or writes it and no quota grant, an open-ended hold, is ever activated. Separating the lease tail from the reservation is unowned work recorded in the [change index](../../changes/README.md).

`resize_reservation` has no negotiation-side caller, and no site route serves it. No storefront holds capacity before a negotiation's shape is final: an acceptance hold, where configured, claims the agreed shape, and otherwise the claim built at settlement from the agreed shape is reserved fresh, so there is nothing to resize. A hold placed while the shape is still being negotiated would be its first caller.

A storefront's code aggregates several sites, routing each record to the site that admitted it. That is proven at integration level and is not a deployed topology: every deployment and lane runs one storefront beside one site.

## Related contracts

- [Storefront publication](../storefront-publication/spec.md)
- [Fulfillment](../fulfillment/spec.md)
- [Physical provisioning](../physical-provisioning/spec.md)
