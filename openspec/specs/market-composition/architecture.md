# Market Composition Architecture

The [normative contract](spec.md) defines enforceable dependency and composition boundaries. This document explains why those boundaries exist and how the role packages form a market without making the shared core understand a concrete market schema.

## Composition from above and below

Arkhai separates invariant control flow from market meaning:

```text
composition root
    ├── core role machinery
    ├── domain vocabulary and deterministic interpretation
    └── kit mechanisms and authorities
```

Core is valuable as a stable control skeleton: signed transport, round sequencing, persistence mechanics, lifecycle transitions, and typed handoffs. It does not become a collection of interchangeable callbacks or acquire domain vocabulary merely because one shipped market needs it. A behavior belongs in core when it is invariant across listing schemas; behavior that varies by schema is supplied from below through injected domain or kit hooks.

Domain packages define what is bought and sold: listing fields, provision intent, deterministic validation, terms interpretation, fulfillment requirements, and domain result vocabulary. Kit packages supply reusable mechanisms and authorities such as identity, policy middleware, obligation servicing and stateless payment clients, site capacity, resource pools, and fulfillment scheduling. Composition roots select concrete implementations and are therefore allowed to depend on all lower layers.

## Typed phase boundaries

A conceptual market flow is:

```text
messages → Agreement → selected settlement evidence → domain provisioning
```

A phase remains separate when core-owned machinery or a typed invariant lies between it and the next phase. That separation gives each role a stable handoff, lets persistence and recovery refer to a durable carrier, and prevents a domain implementation from bypassing shared lifecycle rules. Hooks may be combined when no shared behavior or meaningful carrier exists between them.

These carriers are intentionally less expressive than every domain model. Domain-specific meaning travels in validated, versioned envelopes and is interpreted only by the owning domain or mechanism codec.

`market_core.settlement` owns `SettlementStageTable[StageT]` and
`SettlementEvidence`, exported by the dependency-light carrier wheel. The table
is an immutable mapping of canonical mechanism IDs to opaque domain-owned
values, with no callable bound or required stage methods. A settlement
capability declares independent `buyer_stages` and `seller_stages`; startup
validates non-empty support for its supplied roles, not mechanism payloads.
Escrow plan builders are explicitly injected helpers, not universal capability
methods.

Evidence carries only negotiation ID, mechanism, optional opaque settlement
reference, non-empty domain status and a domain-owned payload mapping. Carrier
fields and the copied mapping are immutable; nested payload values remain
opaque. Core checks identity continuity without defining a financial state
machine. Pending evidence can lack a reference. The seller's selected stage,
not buyer-local progress, owns the protected delivery gate.

The arrows describe handoffs, not an actor schedule. Seller-first, buyer-first
and fused settlement/delivery stages are equally valid. The selected domain
stage owns source revalidation and any post-delivery attestation, claim binding
or compensation. Core does not serialize continuations or choose them from
current priority.

The protocol is discovery, negotiation and the selected mechanism's commitment
act ([negotiation protocol](../negotiation-protocol/spec.md)); settle is the
seller's handoff after commitment, not another protocol step. What belongs in
the Agreement, and what stays each party's evidence, is
[deal lifecycle, "Commitment and authority"](../deal-lifecycle/architecture.md#commitment-and-authority).

## Package ownership

Dependency direction protects substitutability and testability:

- core packages do not import domain implementations;
- kit authorities do not import deployed services or higher kit layers;
- domain concept modules do not become service bundles containing databases, operator policy, provider SDKs, or infrastructure wiring;
- composition roots own registration and configuration of concrete plugins and adapters.

Type-only imports still couple packages and therefore obey the same direction.

Capacity backing shows the direction at work. Its delegate lives in
`kit/resource-pools-contracts`, a contracts package that may import no binding,
client, or effect, so every operation takes the caller's work as an argument.
`kit/capacity-publication` depends downward on it for the binding's delegate,
and so does `core/storefront`, whose durable listing binding validates its
label through the delegate's registry rather than a copy of the vocabulary; its
SQL check on the column stays as a backstop, held equal to the registry's labels
by a test.

What stays in a core package is universal to every market.
`market_core.identifier_encoding` is: it encodes operator-chosen identifiers
unambiguously for any market that joins them into a key. So is
`market_core.VersionedEnvelope`, the carrier for every provider-specific payload
that crosses a domain or persistence boundary. `arkhai-core` ships it with only
pydantic, so the fulfillment kit, the compute contracts, and the domains all
take it from there.

`kit/capacity-publication`, `kit/pool-overrides` and `kit/deal-servicing` are
storefront-side kits beside `kit/storefront`: storefronts compose them, never a
site or a buyer. `kit/deal-lifecycle-buyer` is the buyer-side kit, depending
only on foundation libraries and contracts and consumed only by buyer
compositions ([deal lifecycle](../deal-lifecycle/architecture.md#package-and-counterpart-boundaries)).

The direction and knowledge rules are held mechanically: `make check-architecture` classifies every project by layer, kind, and scope from its path and name, treats every import and every declared internal dependency as an edge, and fails on any the rules forbid that no owned exception row excuses (`docs/guidance/repository/package-layers.md`). Ownership — whether a package holds the right responsibilities when every edge points a permitted way — remains review's.

## The compute family vocabulary

The VM and bare-metal domains sell the same kind of thing in different units: a slice of a host, or a whole one. What a buyer compares across them (GPU count and model, vCPUs, memory, storage) must therefore mean one thing in both. The compute-family capability schema lives once, in `domains/compute` (`arkhai_compute`), and both domains bind it, so a VM slice and a whole machine with the same hardware publish the same flat fields and one registry filter finds both.

It has neither of the two obvious homes:

- **Not the foundation kit.** `kit/capability-shape` is market-neutral: it validates, flattens, unflattens, and digests family-grouped shapes for any schema, and names no family. A compute vocabulary there would make every market's foundation know compute.
- **Not core.** Core carries what every market shares, and GPU models are not that.

It is also not either domain's, since a domain importing its sibling couples two markets that should vary independently. A family vocabulary package therefore sits between the kit and the domains, depends only on foundation kits, and is the one place a change to the compute family's spelling is made, for both domains at once.

The schema gives each field two names. Its family and field, such as `memory.gib` and `cpu.count`, name it wherever a seller states or prices a shape and wherever a negotiation round revises one: a listing shape, an override, a constraint, a family rate, a revised shape. Its flat name is the wire name of the same value everywhere else: a published listing field, a registry filter, the shape a buyer opens a negotiation with, a claim dimension, a capacity declaration's key. The flat names are `gpu_count`, `gpu_model`, `vcpu_count`, `ram_gb` and `disk_gb`. They are not derived from the family and field: `memory.gib` flattens to `ram_gb` and `storage.gib` to `disk_gb`, both in GiB. They are the names released storefronts, sites, registries and buyers read, and the names operators write in their capacity declarations and buyers in their queries, so the schema keeps them; spelling them after their families would change every one of those forms for no change in what any of them says. Nothing that keys on a shape depends on a flat name, since a shape's digest is taken over its family-grouped form.

`unflatten_shape` is the exact inverse of `flatten_shape`, and it serves this sharing. A shape derived from a declaration's flat fields has the same digest as the same shape stated by hand, so asking rates, overrides, and derivation keys agree whether a shape was stated, generated, or derived.

A field the schema marks `required` is required whenever the shape names its family, not in every shape. The compute schema requires no family: a machine without GPUs states no `gpu` family, and `{cpu: {count: 8}, memory: {gib: 32}}` is a valid compute shape. It marks `gpu.count` and `gpu.model` required, so a shape states both or neither, because a GPU commitment always names how many and which model. A model with no count would publish a GPU model on a listing whose claim reserves, and whose fulfillment attaches, no GPU; and a GPU count with a constraint mapping but no `offer` still leaves its base shape unreadable, which holds the pool rather than publishing silently, because the admissibility kit reads base shapes under the same schema. A plain optional field would admit both. A compute-only check outside the kit would split shape validation in two, and the admissibility kit's base-shape read would not see it. Every compute shape still carries a quantity, since the kit refuses an empty shape.

## Capability shape admissibility

Admissibility answers which capability shapes a seller will sell for a listing: a listing offered at one GPU may also be sold with up to four, or with memory at or under 512 GiB. The concept is the same for VM vCPUs, pod memory, or inference tokens, so it lives in a foundation kit, `kit/capability-admissibility` (`market_capability_admissibility`), beside the shape and pricing kits, depending only on `kit/capability-shape` and the standard library. A domain supplies its capability schema; the kit names no family or field. It is not part of `kit/capability-shape`, which is capacity vocabulary kept free of commercial evaluation, nor of `kit/capability-pricing`, which changes for different reasons and shares no code with it, nor of `kit/resource-pools`, an authority kit buyers should not install to evaluate a seller's policy.

**Whole shape in, problems out, never unconditional bounds.** The first implementation is a static minimum and maximum per field, a box. A seller's real policy can couple dimensions — at most 64 GiB of memory per GPU — and buyer and seller are expected to negotiate dimensions with counter-proposals. An interface returning a range per dimension would make every caller compare numbers itself and encode the box, so a coupled form would mean rewriting each caller. The kit instead takes whole shapes and answers questions about them: a check returning structured problems, each naming every path it involves, and the values one dimension may take given a partial shape. That answer is valid only for the partial shape it was computed from, and fixing dimensions one at a time from successive answers always ends at an admissible shape, so a counter-proposal policy chooses which dimension to give up without search and without assuming the region is a box. The values come back as an opaque set rather than an interval, because a later constraint may produce steps or gaps. Callers hold declarations and resolved policies as opaque values; only the kit reads a constraint, so a coupled form arrives as a new key inside the kit with its own parsing, merge, and evaluation, and no caller changes.

**Occupancy is excluded.** A limit that depends on what is already rented is availability, which the site decides at admission. Admissibility is what the seller would sell from an empty pool, so it can be evaluated anywhere without reading site state, and admitting a shape says nothing about whether the site can serve it now.

**Constraints sit inline on the listing they govern.** A stated listing shape gives a quantity field `{offer, min, max}` in place of its scalar, so no dimension path is restated apart from its shape and each listing carries the range around its own offer, the form a buyer would be shown. A pool-level constraint block would restate every path and give a pool-wide range to listings that differ; a separate policy tag would also be ignored by an older reader, which would then sell outside it. Inline, an older reader meets a mapping where it expects a scalar and treats the shape as unreadable, and an unknown constraint key makes a shape's constraints unreadable rather than ignored, so a newer form always fails closed on an older kit. A plain scalar stays shorthand for an offer, so every shape stated before constraints remains valid, and an offer alone says nothing about negotiability: a fixed value is written with `min` and `max` equal to it.

**A dimension a shape omits is free.** A shape is admissible when it can be completed to an admissible shape, the same meaning the values query has, so the two operations never disagree. This follows [omission states no commitment](../../../docs/development/ARCHITECTURE.md#omission-states-no-commitment): constraints govern what an agreed shape states, not what is provisioned, and a ceiling on what is provisioned per deal would be a site-admission constraint. A requirement that a dimension be stated is therefore not a constraint at all: under completion semantics an omitted field can always be completed, so such a rule would need its own check beside the admissibility check, and none exists.

## Settlement runtime composition

`market_settlement_runtime`, the distribution `arkhai-kit-settlement-runtime`,
is a foundation kit because its obligation and operation lifecycle is reusable
across storefront roles and market domains. It
depends only on generic carriers and its own injected ports. A composition root
provides the SQLite repository path, conditional-escrow clients, accepted-plan
and fulfillment callables, status projection, and real failure actions.

For mechanisms using the obligation runtime, it owns materialize, status, check, collect, and reclaim transitions. Arkhai payments bypasses that API and owns no servicing worker. Mechanism clients may keep opaque durable state, but they cannot
introduce a second scheduler or persistence authority. Domain-private delivery
data remains in the domain's existing response channel and never becomes
generic settlement state.

A verified-only domain may register and adopt a pre-materialized obligation
without installing a servicing worker. Full servicing begins only after the
composition can bind a real immutable fulfillment reference; a no-op executor
would falsely advertise collectability.

Each domain composes independent buyer and seller role tables. Registrations
control fresh admission; accepted work resolves its recorded Agreement through
the table even when publication is disabled. VM and API-credit tables bind
Alkahest and payments; bare-metal purchase binds payments while its seller also
binds Alkahest and contact exchange. Delivery consumes validated source
and domain facts, not the mechanism ID or an escrow-shaped progress row.

What services a payment deal, once-only or rate, is the payments seller stage. The VM
and bare-metal settlement compositions each build their own in `__post_init__`
(`VmSettlementComposition`, `BareMetalStorefrontSettlementComposition`), over the
rate servicing declaration their publication and acceptance read, whenever the
payments section has its servicing fields, whether or not new payment options are
published; no composition root or test helper builds a second. A storefront whose
configuration builds no stage while it holds open deals of that mechanism still
starts, so one mechanism's configuration mistake does not take down its other
business. Its seller list shows each such deal repair required, naming the missing
`[Settlement].arkhai_payments` servicing fields, and it reports them at startup, a
warning in its log per deal, and in its readiness report, system status's
`unserviceable_deals`. A deal is reported while it is open: until the seller list's
rule would call it ended, read from its last saved views, so a released rate deal
whose part last showed no stop stays reported until the stage is restored.
Withdrawing a treatment from the servicing declaration withdraws new offers and
acceptances only: a deal's mandate is checked against the declaration when it is
materialized, and servicing re-checks the stored mandate against the accepted
Agreement without the declaration, so a deal already materialized is serviced to its
end.

Every domain's seller stage-table entry declares `fulfils_through_capacity`:
whether settling through that mechanism delivers through capacity. It is one
name each domain's own settlement-admissibility callback reads from the entry a
clause's mechanism selects, not a kit protocol, because core's stage table is
opaque by design. A stage that does not declare it cannot be constructed, so no
mechanism is classified lazily or by a separate map that could drift from the
table.

Beside it, every seller stage-table entry in VM and bare metal declares
`completes_outside_settlement`: whether a deal through the entry completes
outside settlement and fulfillment, so that it has no settle, delivery, or refund
operation. Contact exchange is such a stage, completing by its introduction. The
two declarations are separate because they answer different questions.
`fulfils_through_capacity` says whether settling delivers through capacity and
decides what an unbacked listing may publish; `completes_outside_settlement`
says whether there is a settlement at all. They agree today only because contact
exchange is the one stage that does not fulfil through capacity; a mechanism that
takes settlement without delivering through capacity, such as hosted settlement
over unbacked supply, would be refused wrongly by a rule reading the first. A
stage that omits either cannot be constructed.

A stage convention lives in a kit, never in core, whose stage table is opaque, or
in a mechanism package. The obligation runtime is not an assumed home for a
convention consumed by non-escrow mechanisms. The first shared convention is the
introduction refusal in `kit/storefront` (see "Storefront composition kit").
Seller-first and fused stages need no adapter.

## Negotiation runtime composition

`market_negotiation_runtime`, the distribution `arkhai-kit-negotiation-runtime`,
is the foundation kit every storefront's signed synchronous negotiation runs
through: VM, bare metal and API credits use the one lifecycle. It owns signed
round ordering, complete canonical principal checks, the durable transcript and
terminal-state transitions, exact continuation recovery, and the acceptance
chokepoint. A storefront domain injects authoritative opening and continuation
resolvers, codecs, seller policy, agreement and artifact construction, and
domain persistence and effect hooks. The runtime treats the selected domain
binding and every payload as opaque; it never imports a domain or guesses one
from a listing, terms, or proposal shape.

Two administrative operations run through the same pipeline. `preview_opening`
runs an opening's resolution, decoding, validation, checks, and round-zero
policy, then stops before anything is written. `accept_administratively` accepts
a recorded thread at an administrator's amount through the same commit a
negotiated acceptance takes, so the domain's hold, if it places one, and its
accepted artifacts are always recorded. `kit/storefront`'s evaluate-negotiate
and force-accept route services call them, and no storefront records negotiation
state any other way.

Each storefront contributes the check of a listing against the declaration it
was published from: VM, bare metal and API credits each supply one. The check is
optional in the hook set, and a domain whose listings derive from no declaration
would contribute none. The runtime applies the verdict after the policy chain,
so the chain's guards still refuse a malformed request for its own reason
first.

## Settlement configuration registration

Composition roots register installed settlement mechanisms explicitly. Each registration contributes its canonical ID, typed configuration, role applicability, preflight, client factory, listing-option builder, buyer compatibility, and optional command group. Core roles consume only ordered registrations and common readiness; they neither branch on mechanism IDs nor import concrete configuration models.

A domain's seller stage for a mechanism may also declare what the domain can deliver under it. Each domain's Alkahest seller stage declares the release models it can deliver — VM all three, bare metal `recipient` and `oracle_gated`, API credits `recipient` — and a storefront whose Alkahest section, enabled or not, lists a model the domain does not declare refuses to start, naming it (see the [settlement configuration architecture](../settlement-configuration/architecture.md)). A stage's `settles_from_agreement` likewise says whether a deal under its mechanism settles from the accepted Agreement alone; an exact selection of a mechanism whose registration builds no accepted obligation is accepted without a plan only when it does.

Registration controls construction, not lifecycle ownership. A composition injects the marketplace signer, wallet, chains, or other shared resources only into mechanisms that declare them, then composes only the lifecycle the selected mechanism uses. An Arkhai-payment-only VM composition starts without EVM resources. Its mandate and receipt feed the existing selected-site fulfillment stage, not the obligation journal.

## Frozen storefront registry and executable ownership

The registry, its bindings, and the application builder are core-owned,
schema-opaque role machinery extended from below; each storefront executable
is a domain-owned composition root over them. Every executable freezes its
registrations in a `StorefrontDomainRegistry` before state or network effects. Each registration
retains its contribution ID, its offering mode, and the exact contract object,
whose publication capability supplies that contribution's publication source.
Installed domain packages publish one `StorefrontDomainContribution`, an ID
and a contract builder, through the canonical `market.storefront_contributions`
entry group. The VM executable's public configuration selects an exact
contribution/mode/domain/version set among them, which startup validates; every
other storefront executable registers its own contract alone.

Application, persistence, publication, negotiation, settlement, fulfillment,
recovery, result, and teardown layers resolve bindings only through the
executable's frozen registrations. Every listing binding freezes its offering
mode, domain identity, contract version, trusted site, and pool or Physical
Resource provenance; negotiation copies the immutable binding before storing a
domain artifact. Core stores a negotiation's domain artifacts by slot (`listing`,
`message`, `terms`, `materialization`, `receipt`, `result`); the `listing` slot
holds the listing as the buyer accepted it, which a domain issues from rather
than from the listing's current row, so a later republication cannot change
what an accepted negotiation delivers. Durable bindings resolve only to their pre-registered exact
objects, and schema-opaque payloads are validated only by the selected
contract. Every executable uses these same carriers, and none has a default
registration. Each builds its services, routes, and migration chain for one
registration, so a second registration changes neither persistence nor routing.
The VM executable's image installs the bare-metal contribution too, so its
selection may name both. A registration beyond the one an executable serves is
validated at startup and reported in its system status, as `storefront_domains`,
and serves nothing: the executable publishes, negotiates, and delivers only its
own mode's listings, and refuses a record bound to another registration.

## Storefront composition kit

`arkhai-kit-storefront`, imported as `market_storefront_kit`, is the reusable
role-composition layer between the common schema-opaque storefront executable
and the lower core storefront shell. A composition supplies the frozen
`StorefrontDomainRegistry`, one selected durable binding, the exact registered
`MarketDomainContract`, immutable service/container lifecycle callbacks, and
an ordered route contribution with the admission core its routes admit
through. The core storefront shell places the registry's projection in
application state. The kit places the selected binding and the lifespan-owned
container there, has the domain's build hook construct that container against
the selected contract, and rejects even an equal contract reconstructed outside
the registry. Domain codecs, negotiation policy, settlement, fulfillment, and
publication semantics remain behind registered hooks; the kit never looks them
up globally or interprets their payloads.

The kit also owns storefront mechanisms whose control flow is common across
domains. Alkahest client construction receives an immutable tuple of chain
name, RPC URL, address-config path, private-key readiness, and missing
requirements, and yields the per-chain constructor the Alkahest chain probe in
`kit/alkahest` builds each client with; scheduling the probe and rebuilding
clients stay in `kit/alkahest`, so this kit gains no Alkahest behaviour; the
construction still makes it depend on `kit/alkahest`, a divergence
`docs/development/ARCHITECTURE.toml` records
([`package-layers.md`, "Where the current tree diverges"](../../../docs/guidance/repository/package-layers.md#where-the-current-tree-diverges)).
The negotiation watchdog receives an existing repository plus
timeout, interval, terminal-state, and event hooks. These inputs preserve
operator and domain configuration without copying the factory or sweep loop.
Per-chain construction failures remain isolated, and stale-thread write or
event failures do not stop later threads or later sweeps.

The kit holds the first shared stage convention: how a storefront answers a deal
settled by introduction. `refuse_introduction_settle` answers a settle request
409 and `refuse_introduction_fulfillment` answers a fulfillment read or teardown
404, each when the stage the deal's accepted Agreement selected declares
`completes_outside_settlement`, never by comparing a mechanism identifier or the
listing's backing. They sit beside the framework-free deal-control route services
and raise their `LifecycleRouteError`, which every storefront already composes
and translates. The domain resolves the accepted stage and passes the kit its
declaration and the reason text: the kit owns the decision and the status codes
but not the wording that names contact exchange, and it imports neither
`core_storefront` nor a stage type. A fulfillment route checks ownership against
the accepted thread's recorded buyer first, so a stranger cannot learn that a deal
was an introduction, then the stage and the refusal, and only then loads a
fulfillment context, which an unbacked deal's host-less binding could not supply.
The two compute domains' delivery route surfaces differ — VM reports
delivery through settle status, bare metal through negotiation-keyed fulfillment
routes — and unifying them keeps this rule at the stage.

Multi-site capacity publication follows the same inversion. The capacity kit
owns exact site projection, event reconciliation, registry fan-out, durable
publication results, and close-before-reopen ordering. A domain contributes
schema-opaque candidates, codecs, and durable binding hooks. Each candidate
carries one exact `PublicationBinding(site_id, offering_mode, source_id,
backing)` whose mode is declared by the selected Resource Pool and matches the
public offer, and whose `backing` is the delegate its pool's declared label
selects. Commit, release, fulfillment, and restart use the recorded site and
never default a mode or fan out to another authority.

The capacity kit also owns per-site projection state, `SiteProjectionState`:
for every site the storefront's aggregate capacity client names, the
resource-pool and capacity-bucket projections, their poller, a per-site
refresh, the poller's cycle on demand, the drift check a topology-sensitive
refusal triggers, and a per-site, per-family status. The composition root
builds exactly one instance per process over its aggregate, with the
publication wake as its resource-pool change callback, and injects it into
every consumer. It is an instance rather than module state for the same reason
the loop controller is: two ways to reach the state would leave tests patching
a module, and a domain facade over a kit registry would be a second way. The
state is built once and never replaced; every refresh updates it in place, so
refreshing every site during an outage keeps an unreachable site's last
generation as stale rather than turning the site unknown. It runs one
operation at a time on a site's family, its version check included, in core's
`ProjectionCache`, so every user of the primitive is serialized: a poll
arriving during another joins it, a refresh-and-reconcile waits for it and then
fetches, and a failed operation never replaces a confirmation that completed
after it began. `freshly_confirmed` is the rule a listing-source check applies
in every domain: a `loaded` generation confirmed within the storefront's window.
The state is domain-neutral; a domain checks a generation's trust when it reads
it.

The kit loop controller is the one place a storefront loop's cycle runs.
`run_cycle(name)` takes that loop's lock, runs its step, and records exactly
one terminal outcome in a `finally`, whether its timer or an operator's step ran
it; the timer the controller starts is a gate, `run_cycle`, and wait over the
same operation, so the two never run concurrently, and a held loop runs no timer
cycle, so a step taken while held never waits. A loop registers in one of two
forms: `register_loop`, a timer loop with its interval, or `register_fan_out`, a
loop whose task a kit runtime owns and which runs independent cycles in declared
children — the per-site capacity-event pollers, each serialized under its site's
cursor lock. A fan-out's children are declared as its children when it
registers and again when it starts, so status lists every site's poller before
its first cycle, a child reports its parent's `exited` or `cancelled` once the
parent's task has ended, and the controller issues a cycle recorder only to a
declared child, never to a loop whose cycles it runs. `register_step` registers
a loop's step apart from its timer, so every lifecycle route can run a step
before startup registers timers, and `start_loops()` is the only start, for
timers and fan-outs together. A recorded error carries its exception's type,
and its message only when the exception is one of the storefront's disclosed
configuration or publication errors, so no value an unexpected exception's text
holds reaches status; the full exception stays in the log. A preview records
nothing, and an exited or cancelled loop stays distinct from a running one
whose last cycle failed. The controller's snapshot is what every storefront's
system status reports as `lifecycle`. Kits below `kit/storefront` take the
controller's gate and wait as injected callables, so none imports it, and each
storefront binds the controller's framework-free route service,
`StorefrontLifecycleRouteService`, behind its own administrator authentication.

Beside the loop controller the kit owns the trading pause, `TradingPause`, which
refuses new negotiations and leaves the loops running. The negotiation runtime
reads it, system status reports it, and each storefront binds its framework-free
route service, `TradingPauseRouteService`, at its admin pause and resume routes.
The two pauses are separate, and both are process-local: a restarted storefront
trades and runs its loops again, which suits an operator who is actively
correcting an issue.

Both compute storefronts register the same four servicing loops through the
controller, under the same names (`deal_servicing` in status, stepped at the route
`deal-servicing`, and so for each), each running one job:

| Loop | Job |
|---|---|
| `deal-servicing` | One page of the kit servicing cycle (`market_deal_servicing.ServicingCycle`): respondent discovery per dispute authority, then each deal's steps in the kit's order |
| `delivery-recovery` | The compute family's re-drive of unfinished deliveries ([compute delivery, "Dispatch and recovery"](../compute-delivery/architecture.md#dispatch-and-recovery)) |
| `payment-reconciliation` | Advancing accepted payment deals their buyer has not settled |
| `settlement-servicing` | The settlement worker alone |

One job per loop lets an operator holding the loops step servicing without
re-driving delivery, and a lane scenario hold one job apart from another. A loop
whose job the storefront composes nothing for — payment reconciliation with no
payments stage, VM's servicing with no deal lifecycle, bare metal's settlement
servicing with no settlement worker — still registers and runs an empty cycle, so
both storefronts report the same layout. Each loop's interval is its own key;
`deal_servicing_interval_seconds` and `delivery_recovery_interval_seconds`, unstated,
take the interval of a key the storefront already reads — in VM
`settlement_servicing_interval_seconds` and `fulfillment_resume_sweep_interval`
respectively, in bare metal `payment_reconciliation_interval` for both.

Every capacity effect — reserve, commit, lease activation, release, lease
truncation — passes one guarded boundary, `CapacityEffects`, composed over any
aggregate capacity client and acting only at the sites that aggregate names. It
asks the binding's delegate to admit the effect before checking the site, so an
unbacked listing is refused before any site call, and a refusal is a conflict
rather than an unknown site. `CapacityRuntime` composes one over its own
aggregate; a storefront with its own aggregate, as bare metal's is, builds one
over that, so whatever the aggregate records per reservation is still recorded.
Because the aggregate is whatever a storefront composes, `CapacityEffects` also
refuses a reserve or activation result the aggregate tags with a site other than
the binding's. Nothing reserves, commits, activates, releases, or truncates
through an aggregate directly. `CapacityEffects` always names the binding's
site, so a storefront never takes an aggregate's route order, the cache-first
walk across sites `AggregateCapacityClient` keeps for a caller that names none.
Where a site refuses with an error rather than a null answer, as commit and
activation do, route order raises the most informative failure when no site
accepts: a site's refusal of a reservation it holds (a 409 naming its state)
over a site that could not be asked, and either over a 404, so a reservation
claimed by release is never reported as one no site holds.
Seller-authenticated creation carries the capacity source separately from the
public resource. The storefront checks that source against the configured site
topology and the parsed offer, then writes the listing projection and immutable
binding in one SQLite transaction before publishing. This prevents a visible
listing from existing without the authority route required by negotiation,
reservation, fulfillment, and recovery.

Settlement servicing keeps a domain-neutral
`StorefrontSettlementFulfillmentInput` with the accepted thread binding, buyer
principal, opaque domain input, and optional fulfillment anchor. At delivery,
core constructs `StorefrontFulfillmentContext` by adding the selected stage's
evidence and caller-owned authority ports, resolves the exact contract from the
same frozen registry, invokes only that contract's fulfillment hook, and
rejects a result that changes the negotiation, settlement reference, or site
identity. The VM hook translates the opaque input into VM executor arguments; core and kit
own lifecycle and dispatch, while the domain owns interpretation and the
concrete effect.

The buyer CLI and registry executable remain core-owned for the same
schema-opaque reason. Each domain package exports one validated contribution
while retaining its market meaning, codecs, publication semantics, seller
policy,
route and service contributions, and concrete fulfillment behavior. Each
storefront executable owns its process configuration. The
bare-metal contribution uses shared lifecycle contexts with its own
site/capacity/fulfillment adapters and never imports VM services. VM and bare
metal share the frozen-registry lifecycle and those contexts, each in its own
executable, while the `api` family's storefronts, API credits and inference,
compose the same registry and kit mechanisms at their own non-physical
storefront boundary. No topology gains a default domain, global
selector, or no-op fulfillment implementation.

## The negotiation runtime's opening unit of work

The kit negotiation runtime
(`kit/negotiation-runtime/src/market_negotiation_runtime/runtime.py`) writes an
opening before it records the seller's decision. A domain that supplies the
`open_negotiation` hook receives one `OpeningWrite` — the thread, the opening
message, and the domain's own opening record — and commits it through the core
client's `open_negotiation`, which writes the thread, the message, the listing's
binding, and the domain's opening state on one connection in one transaction,
so a failure in any write leaves none of them. API credits composes it, writing
its purchase terms as the domain state, so no continuation finds a bound thread
without the terms it validates against. Without the hook, the runtime creates
the thread, saves the message, and runs `persist_opening` as separate writes.

## Agreement-based payment composition

Core defines shared-reader carriers: public settlement options, accepted Agreements, role tables and settlement evidence. Mechanism status, refunds and provisioning translation stay in the supporting domain/kit composition. `make_settle_hook` looks up `Agreement.settlement.mechanism` in the injected buyer table and passes the exact negotiation to its domain-owned invoker. Missing entries fail before effects. `make_escrow_settle_hook` is an explicit helper for an applicable entry, never a default.

Acceptance fixes exact Agreement bytes and puts the seller-derived mandate in opaque `settlement_data`; both are committed together in `negotiation_threads` and carried in responses and outcomes. VM, bare-metal, and API-credit sellers load the mandate by negotiation ID, poll its deterministic transaction ID, verify the signed receipt, and only then provision or issue. Pending evidence is retryable, completed calls are idempotent, and nonterminal domain work is re-driven. Receipt evidence and physical/grant progress remain domain-owned.

## Current and historical payment wire compatibility

Before a consumer, endpoint, or server change, verify rebuilt consumer responses against both the currently deployed authority contract and the selected publication. Bind each check to the contract it observed. One check may cover both only when their identity is established; if they differ, establish a compatible rollout order before mutation. Historical signed-byte verification is additional evidence, not a substitute for current response parsing. Do not change or downgrade the external authority to match the consumer. The vendored payment kit records source and transformation provenance, current and historical vectors, and generation rules in its README and schema source notes. Local vector conformance does not establish live funding, deployed service compatibility, or physical delivery.

## Identity composition

Marketplace identity is a foundation kit alongside the generic settlement lifecycle. It owns canonical principals, signer/verifier dispatch, the version 3 authenticated request and response profile, a profile of HTTP Message Signatures, with its wire names, the exact-retry declaration vocabulary, the evidence records and verifiers for retained signed messages, and rotation primitives. Replay handling is the admission core's: every authority admits its requests through `kit/authenticated-requests`, over the standalone replay component `tools/request-replay` ([marketplace identity](../marketplace-identity/architecture.md#the-admission-core)). The dependency is deliberately one way: roles, domains, settlement adapters, and their composition roots may depend downward on these interfaces, while the identity kit imports no role, domain, settlement mechanism, hosted provider, or chain runtime.

Composition roots resolve public identity and secret credential material separately, construct one scheme-neutral signer, and inject it into registry, negotiation, service-peer, and settlement clients. Core orchestration carries the complete principal and signer ports opaquely; it neither branches on scheme or private-key shape nor treats an identifier as a wallet address, provider account, or mechanism setting. Scheme plugins own identifier interpretation, while provider account references remain resources rather than credentials. A domain can therefore compose Ed25519 marketplace identity without an EVM package.

Chain and provider dependencies enter only after a composition root selects a concrete mechanism. The selected domain or settlement adapter owns wallet derivation, chain preflight, RPC clients, and provider SDKs; a no-wallet Arkhai payment composition consequently does not instantiate an Alkahest client or import those dependencies into scheme-neutral orchestration.

Arkhai payment authentication is independent of marketplace request signing: headless calls use owner-scoped WorkOS API keys, and receipts use the service's Ed25519 `arkhai.payments.receipt.v1` framing. Generated wire models and identity-kit verification preserve the published service boundary without importing service code.

## Current limits

The composition contract covers the shipped role protocols and versioned domain contracts; it is not a claim that every possible market shape fits the current phases. Auctions, sealed-bid protocols, arbitrary settlement plans, and a universal storefront executable require explicit changes rather than inference from the extension points.

The frozen-registry, binding, and dispatch seams have deterministic repository
evidence, but complete live VM/bare-metal restart, teardown, and
capacity-restoration proof requires deployment against an external production
site authority, provider, and the selected-site POOLS-7 lifecycle. The shipped
bare-metal contribution and its exact hooks do not by themselves prove live
hardware access or revocation. A no-op hook, synthetic result, or common-shell
success cannot stand in for that proof.

VM and bare metal supply no `open_negotiation` hook, so their openings commit
the bound thread, the opening message, and the domain's opening state as
separate writes: a failed domain write can leave a bound thread with no domain
state behind it. No change owns closing that gap yet.


## Related contracts

- [Marketplace identity](../marketplace-identity/spec.md)
- [Registry discovery](../registry-discovery/spec.md)
- [Negotiation protocol](../negotiation-protocol/spec.md)
- [Settlement servicing](../settlement-servicing/spec.md)
- [Buyer orchestration](../buyer-orchestration/spec.md)
- [Storefront publication](../storefront-publication/spec.md)
