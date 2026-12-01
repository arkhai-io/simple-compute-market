---
tags: [repository, architecture]
---

# Arkhai Market Stack — Architecture Reference

> **Purpose:** This system's cross-system description — what the system is and why its major boundaries exist. The rules a change here satisfies across systems — its package layers, scope, and kinds among them — are [`docs/guidance/repository/`](../guidance/repository/README.md), and what the owner or an operator does is in the handbooks: the [operator handbook](../operator-handbook.md) and the [release handbook](../release-handbook.md). Detailed normative subsystem contracts live in [`openspec/specs/`](../../openspec/specs/); proposed transitions live in [`openspec/changes/`](../../openspec/changes/). It is not a backlog or changelog: the goals being pursued and the value each delivers belong to [`ROADMAP.md`](ROADMAP.md), and delivery readiness belongs to the changes' index, in [`openspec/changes/`](../../openspec/changes/).

## Document map

| Section | Purpose |
|---|---|
| [System overview](#system-overview) | Marketplace purpose and production shape |
| [Composition from above and below](#composition-from-above-and-below) | Core, kit, domain, and composition-root ownership |
| [Package and dependency layers](#package-and-dependency-layers) | The package layers, the family kits, the kit areas, and the cross-system capabilities they hold, events among them |
| [Runtime service map](#runtime-service-map) | Processes, authorities, and principal calls |
| [Authority boundaries](#authority-boundaries) | Which component is authoritative for each kind of state, and how authority is decided |
| [Shared vocabulary and identities](#shared-vocabulary-and-identities) | Official cross-service terms and identifiers |
| [Major lifecycle flows](#major-lifecycle-flows) | Negotiation, settlement servicing, capacity, and fulfillment |
| [Deployment topology](#deployment-topology) | Local and deployed structure, and who operates it |
| [Build, packaging, and initialization](#build-packaging-and-initialization) | The build flow from internal wheels to images, the migration baseline, and how the repository adopts the change workflow |
| [Recovery workers](#recovery-workers) | Timer-driven durable recovery: capacity, fulfillment convergence, lease expiry, event delivery |
| [Operator lifecycle controls](#operator-lifecycle-controls) | The storefront loop controller and the trading pause |
| [Testing strategy](#testing-strategy) | Where the tests are described; see `TESTING.md` |
| [Capability documentation index](#capability-documentation-index) | Permanent detailed contracts and rationale |

Directional context — which goals are being pursued, the value each delivers, and which change owns each open gap — lives in [`ROADMAP.md`](ROADMAP.md). This document states what is true now; the roadmap states where it is going.

## System overview

Arkhai is a reference implementation of an agent-driven marketplace. Buyers discover listings through registries, negotiate with seller storefronts through signed synchronous HTTP rounds, settle accepted Agreements through a selected mechanism, then receive domain delivery. Market-domain code defines what is traded; shared role packages provide schema-opaque control flow; reusable kit capabilities provide identity, policy, settlement, capacity, resource-pool, and fulfillment machinery.

Physical delivery is deliberately separate from commercial agreement. A seller may advertise fungible capacity or intentionally expose a specific resource. The storefront owns market-facing listings and deal state. Site authorities own admitted capacity. Resource-pool services own provisioning routing metadata. Fulfillment scheduling binds admitted capacity to a settlement resource, and providers execute against that selected resource.

Not every market has physical delivery. API credits reuse the same schema-opaque negotiation and settlement roles while a quota authority issues prepaid bearer-key balances. They do not acquire compute-provisioning dependencies merely to fit the physical lifecycle.

The diagram below places every process at the boundary of the operator that runs it. The resource service stands for whatever seller infrastructure delivers a domain's resource, such as the compute provisioner or the API-credits service; each domain's own diagram names it. The contact-exchange mechanism settles inside the storefront and buyer with no external party, so it has no node here.

![Every process at the boundary of the operator that runs it](diagrams/system-overview.svg)

The diagram's source is [`diagrams/system-overview.drawio`](diagrams/system-overview.drawio); the SVG beside it is the export and also opens in draw.io.

Production permits independently operated registries and seller stacks. Buyers may be ephemeral CLI invocations or long-running agents. Local development adds an Anvil fixture and test-only composition.

## Composition from above and below

A behavior belongs in the market core when it is invariant across listing schemas. Shared carriers define settlement options, the accepted Agreement, immutable role-stage tables and settlement evidence. The table declares support without prescribing a mechanism API; evidence carries negotiation, mechanism, opaque reference, domain status and domain payload without interpreting financial state. Mechanism status, servicing, refunds, and provisioning translations belong to their owning kits and domain compositions. Behavior that varies by schema is supplied from below through injected domain or kit hooks.

The schema-opaque market composition is:

```text
agreement = negotiate(messages...)
evidence  = settle(agreement)
result    = provision(evidence)
```

Protocol consists of discovery, negotiation and the mechanism's commitment act.
The negotiated Agreement is input to the mechanism's committed form, which the
buyer derives and verifies before committing; there is no universal agreement
hash. Settle is the post-commitment seller handoff, not another protocol step.
Later information is evidence, kept by each party rather than committed by core.
Information known and binding before agreement belongs in the Agreement; secrets
and personal delivery information are exchanged after commitment. Authority-created
facts stay in authority records and fulfillment-created facts in delivery results.

Core owns schema-opaque carriers and role structure around these phases: signed transport, round sequencing, persistence mechanics, and deterministic handoffs. The phases are handoffs, not a fixed actor order; seller-first and fused stages are valid. Accepted dispatch uses the Agreement's mechanism through an explicit role table, never proposal presence or a default escrow helper. The selected entry owns source revalidation and mechanism-specific continuations. Domain packages own listing vocabulary, message content, validation, deterministic interpretation of terms, fulfillment requirements, and result vocabulary. Kit packages own reusable mechanisms and authorities, including obligation servicing and stateless payment clients and the shared storefront application/lifecycle shell. Composition roots wire concrete domain and kit implementations into role packages.

Each domain-owned storefront validates one immutable `MarketDomainContract` at its composition boundary before constructing persistence, services, workers, or the HTTP application. The validated object is carried through common listing/negotiation/artifact bindings and lifecycle contexts. Domain contributions expose that contract through `market.storefront_contributions`; shared core dispatch resolves only the frozen domain identity/version and never guesses from a payload or imports the domain.

The VM and bare-metal storefronts can run as separate one-domain processes or as installed contributions selected by a shared shell. Bare metal owns its seller policy, site bindings, and provisioning adapters and imports no VM services. The common binding schema freezes offering mode, domain identity/version, site, and Physical Resource for both shapes, so restart and composition changes do not change the authority selected by an accepted agreement.

The `arkhai-kit-storefront` distribution (`market_storefront_kit`) owns the
shared FastAPI app, lifespan, container, ordered-route, middleware, Alkahest
client-construction, and negotiation-watchdog composition seams. A
domain-owned executable supplies one exact validated contract, immutable
service lifecycle callbacks, its route contribution, and configuration. The
VM, API-credit, and bare-metal roots all use this shell. Domain codecs, policy,
settlement, fulfillment, and publication hooks stay in their injected
contract; neither the kit nor a route recovers them from a global domain
resolver. Extracted kit mechanisms have one implementation: domains retain
only the values and hooks that instantiate them. When two of a domain's hooks
stay separate is [`production-code.md`, "Domain hooks"](../guidance/repository/production-code.md#domain-hooks).

Each composition root also installs its process's time source before anything reads the time: every storefront from `[Time] source`, through `market_storefront_kit.time_controls`; the provisioning service and the API-credits service from `time.source`; the registry from `TIME_SOURCE`; the buyer from its `[time]` table. Every read of the time of the world in core, the kits, the domains and provisioning goes through that one source from the standalone component `tools/injected-time`, wall time unless the process is configured for injected time, and a duration of a process's own activity is measured on the monotonic clock ([injected time](../../openspec/specs/injected-time/architecture.md)). A database time production logic reads is supplied by the application from that source, not by SQL.

VM and bare metal follow [`implementation.md`, "Composition from one component"](../guidance/engineering/implementation.md#composition-from-one-component) through the kit both use: they share the close or hold of a listing left with no settlement option, one site-derivation summary and log, and one answer for a deal settled by introduction, which has no settlement or fulfillment; each keeps only what its market needs, such as its own delivery route surface.

The registry is the schema-centralizing point for discovery. A registry publishes one filter/listing schema and remains opaque to market-domain payloads beyond its configured validation and filter vocabulary. A market-domain operator composes the relevant buyer and storefront plugins around that registry schema.

See the [market composition specification](../../openspec/specs/market-composition/spec.md).

## Package and dependency layers

Every package has a **layer**, which says in which direction it may depend; a **scope**, the families, domains, and mechanisms it may know; and a **kind**, what it defines. The tree carries all three in a package's path and name. The rules that place a package, which `make check-architecture` holds with [`ARCHITECTURE.toml`](ARCHITECTURE.toml), are [`package-layers.md`](../guidance/repository/package-layers.md), and how a family kit is placed is [`family-kits.md`](../guidance/repository/family-kits.md). This section describes the layers as the tree has them, and the cross-system capabilities they hold.

### Repository layers

![The four package layers in dependency order](diagrams/repository-layers.svg)

The diagram's source is [`diagrams/repository-layers.drawio`](diagrams/repository-layers.drawio); the SVG beside it is the export and also opens in draw.io. The kit areas diagram below uses the same layers and colours and adds scope and kind.

The layer names what a package may do, not where it lives: a kit is depended on and composes nothing; a specialization is composed and composes nothing; a composition is the only place wiring happens. Role implementations such as the buyer and storefront roles are compositions, as are the deployed services and every market domain's executables. Repository-wide contracts and typed clients are kits; a family's or a domain's contracts and clients are specializations.

A family vocabulary package holds what sibling domains of one market family share, so they bind one definition instead of importing each other. `domains/compute` (`arkhai_compute`) is the compute family's: the capability schema whose families, fields, and flat names both the VM and bare-metal domains publish, claim, and declare capacity in. It depends only on foundation kits, never on a domain, a role, or core. The vocabulary belongs to neither the market-neutral foundation kit, which knows no family, nor core, which carries no market's vocabulary. See the [market composition architecture](../../openspec/specs/market-composition/architecture.md#the-compute-family-vocabulary).

### Family kits

What a family kit is, and how a capability is placed in one, is
[`family-kits.md`](../guidance/repository/family-kits.md). In the compute family, `domains/compute` (`arkhai_compute`) is the vocabulary and `provisioning/compute` (`compute_provisioning`) is the family kit for cross-domain physical provisioning: executor registration, provisioning jobs, the operational host registry, lease lifecycle, shared release, job-backed fulfillment support, and the mock mechanism. The family kit owns the shared buyer-relay mechanism too: relay records and leases, port allocation and release, signed grant creation, reconciliation and administration, and integration with the standalone relay admission plugin. Its Ansible project owns the shared `frp-binary`, `relay-client`, `relay-proxy`, and `relay-server` roles; the client baseline and host-local proxy operations are family behavior, while each domain supplies its playbook call and delivery interpretation. Domain playbooks name these roles bare. Each domain's `ansible.cfg` adds the family roles directory to its search path for repository runs; the provisioning image sets `ANSIBLE_ROLES_PATH` to the packaged family roles directory beside the domain roles. The shared service Ansible configuration contains no domain paths. The family kit has three further distributions. `provisioning/compute/ansible` (`compute_provisioning_ansible`) is its optional Ansible implementation distribution: the SSH connection codec, the Ansible process and inventory mechanics, the Ansible job executor and its mock runner, and connectivity probes. It depends on the base kit's job, executor, and host contracts, never the reverse, so a consumer of jobs or hosts installs no Ansible. `provisioning/compute/contracts` (`compute_provisioning_contracts`) holds the family's wire models and route contracts, and `provisioning/compute/client` (`compute_provisioning_client`) the typed sync and async clients built on them. Both are thin, so a caller does not install the kit to call the service, and they are split so that the server never depends on its own client. The VM and bare-metal provisioning adapters contribute their execution preparation, codecs, playbooks, result interpretation, credentials, and provider semantics, and neither imports the other or the deployed service. The host registry owns host connection identity and composes its pool-change checks; the compute-family relay mechanism contributes the relay-binding rule. The compute provisioning service is the composition root that wires them.

Executor selection is one table. `(offering_mode, action)` resolves to one complete job executor. Composition fills the table from each adapter bundle's contributions, refuses a key registered twice, and freezes it before the service accepts traffic. The job engine resolves a job's executor from the job's persisted offering mode and action, and it knows no playbook, inventory, or connection detail. Under the service's mock profile, each adapter composes its own mock executor. Every mock is built on the compute-family mock mechanism, `compute_provisioning.jobs.executor_mock`, which provides:

- rules matched against a job's opaque parameters;
- pause gates that report deterministically when a job is held;
- an evaluate-job dry run;
- a framework-free rule route service, which each adapter binds under its own `/test` prefix.

A rule installed for one domain therefore never matches another domain's jobs. Mock output passes through the same codec a real run's output does. The mechanism serves the compute family only and is not a foundation kit.

The compute family's delivery order is a second family library, `domains/compute/delivery` (`compute_delivery`), beside `provisioning/compute`. It owns what happens between verified settlement and a delivered deal for every compute domain — the Agreement window, the wait for a future start, commit, dispatch, activation, billing start, availability, the classified hand-off of an undelivered deal, recovery, and the live credential read — and keeps no table. Each compute storefront contributes two ports over its own progress row and its domain preparation, and adapts its provisioning client to the library's site-routed fulfillment protocol; the library imports no storefront and branches on no domain or mechanism. It depends on the neutral lifecycle kits, `kit/capacity-publication`, the site client and the provisioning family's contracts, not on `provisioning/compute` itself. API credits composes none of it. See the [compute delivery architecture](../../openspec/specs/compute-delivery/architecture.md).

The mechanism's routes are a worked instance of the five-piece route pattern under [`production-code.md`, "Route contracts and their HTTP binding"](../guidance/repository/production-code.md#route-contracts-and-their-http-binding), with every piece but the binding the family's. The route contract is a template, `MockRouteMount` in `compute_provisioning_contracts`, whose declarations for rule add, list, delete, and resume and for job evaluation are generated under a prefix and an operation-name prefix; the wire models sit beside it; the route service is `MockRuleRouteService` in the family kit; and the typed clients are `MockRuleClient` and `SyncMockRuleClient` in `compute_provisioning_client`, constructed over the family client's transport with a mount. Each domain's adapter binds the routes and contributes its mount's declarations, so a domain states only its two prefixes; only the evaluated job's request, whose fields are the domain's job parameters, stays the domain's.

### Kit areas

The kit layer is not a flat peer group. Within it, capabilities fall into areas with an explicit one-way order, which is the acyclicity the layer rule requires stated as a map of where a capability lives and what it may build on. The order is a map, not a checked rule: the rules a check holds are the layer and scope rules of [`package-layers.md`](../guidance/repository/package-layers.md), and a kit-to-kit edge those allow but this order forbids is a review finding, guarded where it matters by that kit's own boundary test. Mechanism kits — `kit/alkahest`, `kit/arkhai-payments`, `kit/contact-exchange` and `kit/contact-exchange-storefront` — sit beside the foundation area rather than in this order: only the kits a mechanism's row in [`ARCHITECTURE.toml`](ARCHITECTURE.toml) lists hold its scope, each depends on the foundation and, for a mechanism's runtime kit, on that mechanism's light kit, and outside a mechanism's own kits only specializations and compositions depend on them. A mechanism whose callers need its route contract and clients without the runtime its host composes is two kits, both listed in its row: the light one, which the callers install, and the runtime, which depends on it and never the reverse. Dispute kits sit beside mechanism kits: `kit/arkhai-mediation` owns only
`arkhai.mediation.v1`, not a payment mechanism. Advertisement data states authority
compatibility. The `[[disputes]]` registry in `ARCHITECTURE.toml` grants interface
scope/vocabulary and enforces foundation/contracts-only dependencies, distinct
from mechanism scope. Thin client kits — `kit/site-client`, `kit/resource-pools-client`, `core/registry-client`, `core/storefront-client` — depend on their contracts and the identity kit, whatever area their server belongs to.

1. **Foundation capabilities** — identity, configuration, generic policy, `kit/negotiation-runtime`'s schema-opaque round lifecycle, settlement-mechanism primitives, `kit/settlement-runtime`'s domain-neutral obligation/operation lifecycle, `kit/capability-shape`'s family-grouped capability shapes, which import only the standard library so buyers, pool administration, sites, and domains can all depend on them, `kit/capability-pricing`'s exact pricing of a shape from per-family rates behind a replaceable aggregator, which imports only the standard library and the shape kit so storefronts, buyers, and hold billing can all price a shape, and `kit/capability-admissibility`'s evaluation of which shapes a seller will sell, the only reader of a shape constraint, which imports only the standard library and the shape kit so storefronts, buyers, and pool administration can all evaluate a policy (see the [market composition architecture](../../openspec/specs/market-composition/architecture.md#capability-shape-admissibility)), and `kit/schema-migrations`'s migration engine, which imports only the standard library, with SQLAlchemy as an optional extra, so every stateful service and every kit that owns tables can declare and apply its migrations through it (see the [deployment-state architecture](../../openspec/specs/deployment-state/architecture.md#one-engine-one-contract)), and `kit/introduction-custody`, the mechanism-neutral custody of every host's introduction contacts — encrypted at rest under a Tink keyset through the standalone keyed-encryption component [`tools/keyset-aead`](../../tools/keyset-aead/README.md), redacted one way, retained under one running policy and re-encrypted on rotation — whose allowlist admits only the time component, the keyed-encryption component, SQLAlchemy and its contracts package beside it, `kit/introduction-custody-contracts`, which holds the payload validator and bounds a party that only sends contacts applies and admits nothing beyond the standard library, so contact exchange's light kit, and every buyer that installs it, carries neither custody's store, SQLAlchemy nor Tink (see the [introduction custody architecture](../../openspec/specs/introduction-custody/architecture.md#two-packages)), and `kit/authenticated-requests`, the admission core every authority composes over the standalone replay component `tools/request-replay`, in this area so that `kit/site`, `kit/deal-servicing`, and the storefronts, registry, and provisioning and API-credits services can all admit their requests through it (see "Marketplace identity" below).
2. **Authority capabilities** — `kit/site` and `kit/resource-pools`, which own capacity and pool administration and depend only on foundation capabilities.
3. **Orchestration capabilities** — kits that drive a lifecycle across the authorities and may depend on them. `kit/fulfillment` is the one today: it owns provider-neutral scheduling and provider execution contracts.
4. **Storefront role composition** — `kit/storefront`, which composes the core storefront shell with injected domain service and route hooks. It owns the storefront loop controller that holds every storefront's timer loops, the process-local trading pause, and the framework-free deal-control route services: the stage-event read, evaluate-negotiate, and force-accept. It also owns the first shared seller-stage convention: a deal whose accepted stage declares `completes_outside_settlement` has no settlement or fulfillment, so its settle request and its fulfillment reads are refused, the kit deciding the refusal and its status from the declaration the domain passes it. It may depend only on core storefront contracts and foundation capabilities; its Alkahest client construction makes it depend on `kit/alkahest`, a divergence [`ARCHITECTURE.toml`](ARCHITECTURE.toml) records ([`package-layers.md`, "Where the current tree diverges"](../guidance/repository/package-layers.md#where-the-current-tree-diverges)).

`kit/capacity-publication`, `kit/pool-overrides` and `kit/deal-servicing` are
storefront-side kits in the same area as `kit/storefront`: composed by storefronts,
never by a site or a buyer. Servicing owns end/admission/filing journals, watch
cursors, respondent answers and seller evidence, not financial authority. The
payments transaction adapter is stateless and mechanism-owned in `kit/arkhai-payments`;
the journals its operations are recorded through, and the servicing of a running
deal, belong to `kit/deal-servicing`'s end service, which the adapter never imports.

The **buyer-side area**, `kit/deal-lifecycle-buyer`, depends only on foundation
libraries/contracts and is consumed only by buyer compositions. Domains inject
its client, evidence root and Agreement projections. Foundation
`kit/deal-lifecycle` owns terms, adapter protocols and the neutral acknowledgement
verifier; `kit/deal-lifecycle-contracts` owns wire/routes and
`kit/deal-lifecycle-client` owns signed transport. Payment/dispute kits import no
role orchestration. See [deal lifecycle](../../openspec/specs/deal-lifecycle/architecture.md#package-and-counterpart-boundaries).

The diagram below places the kit layer between the layers above and below it and draws the areas as numbered bands inside it. Each layer states the scope bound of [`package-layers.md`, "Scope"](../guidance/repository/package-layers.md#scope), and the composition and specialization layers group their packages by the scope they hold. A kit may depend on the bands below its own, on the mechanism and thin-client groups where those rules allow, and on `kit/identity` and `arkhai-core`, which every kit may use. A package's fill colour is its kind, library, executable, contracts or client, and a corner dot marks the plugin property; the legend under the diagram keys both. A package with a dashed border carries a tracked divergence: an exception row in [`ARCHITECTURE.toml`](ARCHITECTURE.toml) or an edge named under [`package-layers.md`, "Where the current tree diverges"](../guidance/repository/package-layers.md#where-the-current-tree-diverges). The specialization layer's family provisioning capabilities are what the prose above calls the compute family kit; the diagram names them by their layer rather than by that word. The diagram's source is [`diagrams/kit-areas.drawio`](diagrams/kit-areas.drawio); the SVG beside it is the export and also opens in draw.io.

![Package layers, their scope bounds, kinds, and the kit areas](diagrams/kit-areas.svg)

Dependencies never point upward. Kit packages never import deployed services or domain adapters.

`kit/pool-overrides` is a storefront-side kit beside `kit/capacity-publication`: the durable, site-scoped storefront pool override store and its reader, the write checked against a site's live projection, override status, the signed-resource contract, a typed client extension, and a framework-free route service each storefront binds with its own router and administrator authentication. It depends only on the identity kit, the site client, and pydantic. Each market contributes its vocabulary per offering mode — the VM and bare-metal storefronts both do — and its typed client wraps any transport exposing the core client's generic `authenticated_request`, so the core storefront client carries no market's vocabulary. See the [storefront publication architecture](../../openspec/specs/storefront-publication/architecture.md#storefront-pool-overrides).

`kit/config`, a foundation kit, holds what the storefronts share about their own configuration, so neither compute storefront depends on the other for it. Its setting types are `PositiveSeconds`, a positive, finite number of seconds, at least a microsecond, that can be applied to an instant without leaving `datetime`'s range, and `SiteAuthorityUrl`, a site authority's HTTP(S) origin, parsed by the WHATWG URL standard through pydantic and carrying no credentials, path, query, or fragment; each is a pydantic annotated type over a plain function, so an untyped read can apply the same rule. Its values-schema generator turns a storefront's typed configuration models into the definition its chart's values schema carries. Each storefront passes in its own sections, settlement registrations, and discovered delivery sinks, so the kit depends on neither the delivery kit nor a storefront, and each storefront writes only its own chart's schema with its own drift test.

`kit/alkahest`, the Alkahest mechanism kit, owns a listing's release conditions. `market_alkahest.release_conditions` derives each chain's arbiter and demand data from the seller's `[Settlement.alkahest]` policy, the seller wallet, and the chain's address book, identically for every domain that composes Alkahest, and each domain's Alkahest seller stage declares the release models it can deliver. Every kit entry point that materializes an obligation from a buyer's proposal takes the listing and authorizes the selected condition against it (`market_alkahest.release_authorization`), so no seller policy and no acceptance path can skip the check. Release conditions are derived only for escrows published while Alkahest is ready (`market_alkahest.release_conditions.escrow_release_conditions`). On the buyer side the kit writes and reads what a buyer records about a listing's release conditions (`release_conditions_record`, `recorded_release_conditions`), which the buyer's run-log carries as one opaque `listing_record`, so core never names a release condition; a resumed run derives its escrow through the kit and holds it to the seller's recorded plan (`derive_accepted_escrow_terms`), and the buyer's escrow settle hook checks the buyer's own derivation against that plan before any escrow is created (`require_escrow_terms_fund_plan`). The kit also owns the chain probe, `market_alkahest.chain_probe.AlkahestChainProbe`: each storefront composing Alkahest registers its step as the `alkahest-chain-probe` lifecycle loop, the probe holds and rebuilds the storefront's live map of chain clients, and Alkahest's readiness reads each chain's last result rather than calling a chain. See the [negotiation protocol](../../openspec/specs/negotiation-protocol/spec.md) and the [settlement configuration architecture](../../openspec/specs/settlement-configuration/architecture.md).

`kit/resource-pools-contracts` and `kit/resource-pools-client` are the pool capability's thin distributions. The contracts package holds the pool wire models, which validate every domain-neutral hint's structure, the declaration hints and their shared offering-mode resolver, the capacity-bound hints and their tier selection (`capacity_bounds`), the listing-terms resolver both compute storefronts resolve a candidate's settlement clauses through, from their override down the pool's `pricing` hint tiers to configuration (`listing_terms`), the asking-rate structural checks and the asking-rate resolution beside them, the reader of a site's projected pool declarations (`site_declarations`), the capacity backing delegate, and the pool route declarations as plain data. It depends only on pydantic, the admissibility kit, which splits a pool's stated shapes from their constraints, and the shape kit, which the asking-rate checks use directly. The client package holds typed sync and async pool methods over any transport exposing `authenticated_request`. The authority, its persistence, and its framework-free route service stay in `kit/resource-pools`, and the hosting service owns the HTTP binding and adds the declarations to its route table. A caller that only reads or administers pools therefore installs neither the authority nor the compute family's client.

The backing delegate, `CapacityBacking`, makes every decision that differs between backed and unbacked supply, for every market whose listings are admitted against capacity an authority holds — VM and bare metal against physical capacity, API credits against quota — so it is a repository-wide kit rather than core or a family's. It sits beside the `capacity_backing` label it interprets because both sides of the provisioning boundary consult it, and storefront-side packages depend downward on it: `kit/capacity-publication` for its bindings, `core/storefront` to validate a durable binding's label, and the VM and bare-metal domain packages for their listing models. See the [resource-pool management architecture](../../openspec/specs/resource-pool-management/architecture.md#advertisement-delivery-and-backing).

What stays in a core package is universal to every market. `market_core.identifier_encoding` is: it encodes operator-chosen identifiers unambiguously for any market that joins them into a key. So is `market_core.VersionedEnvelope`, the carrier for every provider-specific payload that crosses a domain or persistence boundary (see "Fulfillment" below). `arkhai-core` ships it with only pydantic, so the fulfillment kit, the compute contracts, and the domains all take it from there.

The two authority capabilities do not depend on each other. The site ledger decides on a Resource Pool's facts — whether it exists, whether it is enabled, the offering modes it delivers, and whether its declarations need a host — through a pool-facts port `kit/site` defines and each composition root fills with the pool authority's reader, so `kit/site` imports and declares neither pool distribution, and `kit/resource-pools` imports no site authority; each kit's boundary test holds its half (see the [site-capacity architecture](../../openspec/specs/site-capacity/architecture.md#declared-capacity-and-connection-identity)). The pool authority is provider-neutral — it stores a provider as an opaque string and validates configuration through provider-owned handlers, and API credits and `kit/fulfillment` both depend on it — so it is a repository-wide kit, not compute-family knowledge (see the [resource-pool management architecture](../../openspec/specs/resource-pool-management/architecture.md#ownership-boundary)).

The settlement-runtime distribution is
`arkhai-kit-settlement-runtime`, imported as
`market_settlement_runtime`. It owns stable obligation identity, the operation
journal and work leases, conditional-escrow client ports, materialize/status/
check/collect/reclaim transitions, durable servicing, and ordered failure
dispatch. Storefront composition roots inject database repositories,
mechanism clients, domain fulfillment and projection callables, and real
failure actions. The kit does not import a storefront, domain, mechanism, or
provider SDK. Its framework-free settlement deal controls are settle verify and
evaluate-settle, which are dry runs over per-domain hooks, and settle wait.
`kit/capacity-publication` holds the capacity deal controls, admin reserve and
the capacity-released callback, which act through a listing's capacity binding.
Each storefront binds the controls it offers behind its own authentication.

The negotiation-runtime distribution is
`arkhai-kit-negotiation-runtime`, imported as
`market_negotiation_runtime`. It owns signed round ordering, complete canonical
principal checks, durable transcript and terminal-state transitions, exact
continuation recovery, and the acceptance chokepoint. A storefront domain
injects authoritative opening and continuation resolvers plus codecs, seller
policy, agreement and artifact construction, and domain persistence/effect
hooks. The runtime treats the selected domain binding and every payload as
opaque; it never imports a domain or guesses one from a listing, terms, or
proposal shape. Two administrative operations run through the same pipeline.
`preview_opening` runs an opening's resolution, decoding, validation, checks,
and round-zero policy, then stops before anything is written.
`accept_administratively` accepts a recorded thread at an administrator's
amount through the same commit a negotiated acceptance takes, so the domain's
hold, if it places one, and its accepted artifacts are always recorded. The kit's evaluate-negotiate and force-accept
route services call them, and no storefront records negotiation state any
other way.

The fulfillment distribution is `arkhai-kit-fulfillment`, imported as `market_fulfillment`. It owns both scheduling and provider-neutral fulfillment contracts. Keeping those contracts together avoids a reverse dependency from resource-pool administration into provisioning execution while preserving module-level separation between pure carriers and operational scheduling.

Within `market_fulfillment`, carrier modules such as identifiers, requests, resources, results, and provider protocols must not import concrete services. The versioned envelope these modules carry belongs to `arkhai-core`. Scheduler implementations may depend on the site and resource-pool authorities explicitly permitted by this layer.

### Marketplace identity

`kit/identity` is the foundation owner for canonical scheme-tagged principals, Ed25519 and EIP-191 signer/verifier dispatch, the version 3 authenticated request and response profile and its wire names, the exact-retry declaration vocabulary, the evidence records and verifiers for retained signed messages, and dual-proof rotation. Composition roots resolve public principal configuration and secret credential material separately, construct signers, and inject them into roles and typed clients. Core, domain, settlement, and service-peer code handles only the signer interface and complete public principals; it does not receive raw private-key fields or infer identity from an address.

Version 3 is a profile of HTTP Message Signatures (RFC 9421) with the body hashed into an RFC 9530 `Content-Digest`. The signature's `keyid` is the complete principal and its `tag` names the profile; it covers the method, `@query` — the query string exactly as sent, `?` alone where there is none — the digest, and the `Market-*` fields: the caller's role, the stated operation, the resource where the operation acts on one object, the request ID, the request's origin, its first signing instant, kept unchanged on every retry, and its audience, the set of authority principals the caller would accept the answer from. An authority routes a request by method and path, accepts it only when its own signing principal is in the audience, and refuses it when the stated operation or resource differs from what the route derives. A response covers its status and digest and binds the request it answers over that request's method, operation, resource and request ID. Every answer to a request carrying a request identity is signed and bound to it, refusals included; a request carrying none, a version 2 request among them, is refused unsigned. A signed delivery to an endpoint known only by its URL covers `@target-uri` in place of the audience. Version 2 is not accepted on the wire: it remains a readable evidence format, whose retained requests and responses `kit/identity`'s evidence verifiers read beside version 3 records.

Every authority admits its requests through one admission core, `kit/authenticated-requests`, a foundation kit only authorities compose, over the standalone replay component [`tools/request-replay`](../../tools/request-replay/README.md), which knows no market concept. The core verifies a request through `kit/identity` — signature, audience, freshness, and the caller's role and principal against the authority's injected trust — and admits it once: dispatched, run again as an exact retry, answered with a recorded outcome, or refused. Each route declares how an exact retry is resolved, and an authority refuses to start over a route carrying neither a declaration nor an explicit unauthenticated or public mark. A `RERUN` route runs its handler again and records no body, which only a route whose domain recognises the retry as already applied may declare; a credential read is one, so access material is never kept for replay and a retry after an end is refused by the route's own guard. A `RECORDED` route is dispatched once and answers an exact retry with its recorded outcome for the authority's retention, 24 hours by default, and with a signed 410 `exact_retry_expired` after it. A retry arriving while the first attempt holds its lease is answered a signed 409 `request_in_progress`. Replay state is bounded by the request: each row expires at a bound computed from the request's origin, and a sweep the core starts in each authority's lifespan deletes expired rows at startup and every interval after, 24 hours by default, from the store bound to that authority's own database. A handler raising after admission is answered a signed 500 that reveals nothing of the error, recorded as the outcome on a `RECORDED` route; a replay store failing while it admits a request is answered a signed 503 `admission_unavailable`, and its caller retries the same request. The core serves a middleware form, for an authority routing by a contract table, and a request-dependency form, for one authenticating inside its routes; in both, a request carrying a request identity that no route serves is refused signed.

The scheme-neutral role lifecycle supports wallet-free Ed25519 discovery, negotiation, Arkhai payment settlement, status, and recovery. Wallet and chain inputs are required only for selected EVM effects. Payment calls use separate owner-scoped WorkOS credentials; receipts use trusted Ed25519 `arkhai.payments.receipt.v1` framing through the identity kit.

Buyer identity lifecycle is core-owned above that cryptographic foundation.
`market_identity.profiles` stores versioned public XDG metadata: stable random
profile UUIDs, canonical principal history, redacted provider references,
selection/lifecycle, and opaque authority bindings. `market_identity.credentials`
is the closed keyring/strict-file/environment provider registry. Neither package
depends upward into buyer core or a domain.

Core resolves one `ResolvedBuyerIdentity` at the command boundary. Fresh work
uses the selected primary; run-log-v3 recovery uses the exact recorded profile
UUID and retained canonical principal. Every buyer plugin declares
`core.resolved-buyer-identity.v1` and receives only the signer plus safe profile
context. VM and API-credit packages cannot add direct `[Identity]` precedence or
resolve provider values themselves. Rotation therefore advances new work while
accepted runs recover under immutable ownership.

See the [marketplace identity contract](../../openspec/specs/marketplace-identity/spec.md) and its [architecture](../../openspec/specs/marketplace-identity/architecture.md), which hold the profile's coverage lists, the refusals, the replay bounds and the exact-retry rules in detail.

### Registry self-description

Each registry publishes a strict portable descriptor at
`/.well-known/arkhai/registry-descriptor.json`. Reading it is the market's one
public operation: the request states a request identity — its operation and a
request ID — and carries no signature, audience, origin or digest, nothing is
reserved, and a request to it carrying signature fields is refused as malformed.
The registry answers it with the same signed version 3 response as every other
route, bound to the client's request ID, so a client that sent a fresh one
learns that whoever answered holds the named key as it answers, and that the
answer replays no older descriptor. The descriptor is readable without a read
key. Its authority principal is the live response signer, its schema identity is
the active filter specification, and its access posture is the live read gate.
The registry process does not maintain duplicate configuration for those facts.

A client adding a registry by its URL alone bootstraps it:
`RegistryClient.bootstrap_registry_descriptor` reads the descriptor knowing no
registry principal and verifies the signed answer against the principals the
descriptor names; its caller pins them, so every later read is verified against
the learned principal. That first contact is trust on first use. The bootstrap
refuses a URL whose scheme is not `https` unless its caller passes
`allow_insecure_http`, an opt-in for a local stack or a test, so TLS's
certificate check proves the host, and it refuses a descriptor whose base URL is
not the URL it read, so a host cannot pin its key under another registry's base
URL. A client that already knows the registry's principal is a configured client
and verifies the descriptor against it.

The public URL, display name, operator identity, and any key-acquisition
pointer remain operator-owned deployment configuration. A response proof
establishes possession of the named credential, not that the key is the URL's
rightful operator or any third party's endorsement. A directory's
countersignature over the descriptor is a separate trust layer: directory
curation and offline operator signatures remain outside the registry service
boundary. The optional `recommendedDisputeAuthorities` list
is likewise operator-authored and signed with the descriptor. Roles resolve local
preferences before recommendations from that specific registry; buyers opt in
explicitly. A recommendation is not an embedded authority or credential.

### Capacity publication and multi-domain storefront composition

`arkhai-kit-capacity-publication` owns the storefront-side multi-site capacity
source, per-site projection state, capacity-event reconciliation loop, registry
fan-out, durable publication result recording, and close-before-reopen
lifecycle. It also owns how an async storefront drives one publication cycle:
the driver that runs the synchronous core publication runner in a worker thread
and returns each source callback to the event loop, the cycle report, and the
registry convergence every publication pass ends with, followed by the sweep that
closes, at each registry, an open listing under the storefront's own principal
and of an offering mode it serves that it does not hold open (see the
[storefront publication architecture](../../openspec/specs/storefront-publication/architecture.md#registry-convergence)). A domain contribution
supplies only schema-opaque candidates and codecs plus hooks that resolve each
listing's durable capacity binding. Each storefront keeps its domain's cycle
semantics — which sources it reads, what it derives, closes, and holds — and
composes them onto that driver.

What a cycle does with a candidate its payload builder refuses is one
implementation for every storefront driving its cycle through the kit,
`RefusedCandidates`. It records the refusal under the candidate's site
(`record_payload_refusal`), as `no_settlement_option`,
`settlement_mechanism_unknown`, or `payload_unbuildable`, and it is the
source's close hook the core runner calls when the storefront's configuration
rules out every mechanism the candidate could publish: it closes the open
listing bound under the candidate's derivation key through the storefront's
own reconciliation, so the listing reopens under the same identity once its
payload builds again. Each domain supplies only its derivation key and source
and its reconciliation close. Every hold, refusal, and report a real
publication cycle makes is kept per publication source and site by one
`SiteDerivationLog`, which both compute storefronts serve as
`publication_derivation` in system status and which logs an entry once when
it appears and once when it clears; a preview records nothing.

The per-site projection state, `SiteProjectionState`, holds the resource-pool and
capacity-bucket projections of every site a storefront's aggregate capacity
client names. A storefront that derives listings from site projections builds
exactly one instance in its composition root and injects it into every consumer:
publication, the listing-source checks, override status, and system status read
that one state, and no domain keeps a projection cache of its own. Its poller is
a loop on the storefront's loop controller, refreshes update it in place, a
failed refresh keeps a site's last generation as stale, and a resource-pool
generation change a poll observes wakes publication. The state is
domain-neutral: it holds whatever generation a site serves, and a domain's
acceptance rule for a generation applies when that domain reads it. Both
dedicated compute storefronts, VM and bare metal, publish on a timer loop over
that held state, and a listing-source check confirms a listing only from a
generation a poll confirmed within the storefront's source-confirmation window.
See the [market composition architecture](../../openspec/specs/market-composition/architecture.md#storefront-composition-kit)
and the [storefront publication architecture](../../openspec/specs/storefront-publication/architecture.md#autonomous-publication).

Every candidate carries one
`PublicationBinding(site_id, offering_mode, source_id, backing)`, which every
domain builds from its durable listing binding through `publication_binding`
and never from a published payload. `backing` is the delegate the pool's
declared label selects, so one binding class serves every backing and no
binding names a category. The site ID comes from
trusted local composition, the offering mode must be declared by the selected
Resource Pool and must equal the public offer's mode, and the opaque source ID
identifies the pool, quota resource, or Physical Resource. The offering mode
itself resolves from the frozen contribution registration; the Resource Pool's
declaration is a separate authorization gate, rechecked at each execution layer,
and applies only where a pool was selected. Publication,
reservation, commit, release, and restart recovery reload and compare that
exact binding. An unknown site, missing mode, changed binding, or incomplete
candidate fails closed; the runtime never invents a home site, scans other
authorities after restart, or defaults an offering mode. VM, API-credit, and
bare-metal contributions inject their candidate derivation and binding codecs
into this same runtime, so each publishes, reconciles, and converges its
registries through one implementation. A bare-metal binding's source is the
Physical Resource the listing sells. The kit imports no VM, API-credit, bare-metal, provider, or
deployed-service package.

Every storefront capacity effect — reserve, commit, lease activation, release,
lease truncation — passes one guarded boundary, the kit's `CapacityEffects`, composed over any
aggregate capacity client and acting only at the sites that aggregate names.
Its guard is the binding's backing delegate, which refuses an effect for a
listing with no admission authority behind it before any site call; a refused
admission is a conflict, distinct from an unknown site or a changed binding.
`CapacityRuntime` composes one over its own aggregate, and a storefront that
owns its aggregate, as bare metal does for its durable reservation-to-site map,
builds one over that. See the [market composition architecture](../../openspec/specs/market-composition/architecture.md#storefront-composition-kit).

Every storefront resolves contracts through a frozen
`StorefrontDomainRegistry`. Each registration binds a contribution ID, pool offering mode, exact domain
identity, contract version, and the exact validated `MarketDomainContract`. A
durable binding resolves only to the registered object: no storefront selects
a contract from installed order, a payload, or a default, or reconstructs one
from stored strings.

VM, bare metal, and API credits each run a dedicated storefront executable,
and each executable builds its services, routes, and migration chain for one
registration. The bare-metal and API-credit executables register their own
contract alone. The VM executable discovers the installed
`market.storefront_contributions` entry points, applies the operator's explicit
`[[storefront_domains]]` selection, and freezes the result; its image installs
the bare-metal contribution too, so a selection may name both. A registration
beyond the one an executable serves is validated at startup and reported in
its system status, and serves nothing: the executable publishes, negotiates,
and delivers only its own mode's listings, and refuses a record bound to
another registration.

Each storefront's database holds immutable listing, negotiation-thread, and
domain-artifact bindings in one common schema. They retain the selected site,
mode, domain identity/version, and collision-safe provenance. Opening a thread inherits its
listing binding before domain policy runs. Publication, negotiation,
settlement, fulfillment, result recovery, and teardown resolve only that
recorded binding against the frozen registry. Selected-site calls are pinned
and never fan out. Removing a mode closes new publication but does not
reinterpret accepted work.

Settlement retains domain-neutral `StorefrontSettlementFulfillmentInput`: the
immutable thread binding, buyer principal, schema-opaque domain input, and any
fulfillment anchor. When servicing reaches delivery, core adds the accepted
settlement evidence and caller-owned authority ports to form
`StorefrontFulfillmentContext`, then invokes the fulfillment hook on the exact
contract resolved from the binding. Core validates that the returned
negotiation, settlement reference, and site identities did not change. Only
the domain's hook interprets the opaque domain input. Core and kit therefore own lifecycle
and dispatch while each domain owns payload meaning and concrete fulfillment;
a missing hook fails closed rather than becoming a no-op.

Bare metal's settle path starts fulfillment. The buyer makes one settle call,
as in every domain, and there is no separate begin route. The bare-metal
storefront starts fulfillment through the same idempotent fulfillment service
its contract's hook wraps, by one of two paths:

- **Alkahest.** The deal starts through the storefront's one
  mechanism-neutral settlement servicing worker. Settle verify adopts the
  escrow's obligation and steps it once through the worker's own path. The
  worker's ready hook resolves its continuation from the seller entry the
  obligation's accepted Agreement selected, comparing no mechanism ID, and
  starts or resumes the fulfillment. Only the worker retries a ready obligation whose
  fulfillment has not started.
- **Arkhai payments.** The mechanism creates no obligation. Fulfillment starts
  from the settle path, or from its reconciliation loop, once the signed
  receipt verifies.

An Alkahest fulfillment publishes only its lease-ready evidence's digest on
chain, as a string obligation that references the escrow. The evidence body
names the deal's parties, so it stays in the storefront behind an
authenticated read. The chain does not deduplicate that submission, so the
step records its intent before submitting and records the attestation UID
before completing. An evidence submission whose outcome is unknown is never
repeated: it parks its obligation for an operator, and the storefront's status
counts the parked obligations.

### Settlement configuration

Marketplace roles configure settlement mechanisms through one typed `[Settlement]` root. Its duplicate-free `priority` list contains canonical mechanism IDs; registered `alkahest`, `arkhai_payments`, and `contact` subsections own their mechanism policy and public client inputs. Identity, wallet, and chains remain independent shared resources. Composition roots register installed mechanisms explicitly and inject only the resources each declares.

A market may settle by introduction: the `contact-exchange.v1` mechanism completes a deal with no payment and no provisioning — buyer and seller are put durably into contact with the context established during negotiation, revealed only after acceptance through the authenticated introductions surface. Its options are rateless (the mechanism declines scalar negotiation), its one obligation is non-financial, and contact payloads are bounded, deliberately persisted PII that never appears in listings or discovery, which a storefront holds in introduction custody, encrypted at rest and redacted one way ([introduction custody](../../openspec/specs/introduction-custody/architecture.md)).

Each side may deliver its own copy of a revealed introduction to sinks its operator configures locally — a file, a local program, a webhook, mail, or any sink installed as a plugin. Delivery is recipient-side and self-addressed: the storefront delivers the buyer's contact to the seller's own destinations and the buyer's CLI delivers the seller's to theirs, and neither side ever sends anything to an address the counterparty supplied. It is never authoritative — a sink failure cannot fail a deal, change obligation servicing, or extend a counterparty's request — because the reveal is durable and idempotently re-readable, which is also why delivery is best-effort with explicit re-delivery rather than a queue. A delivered copy falls outside the introduction retention boundary: `delete_introduction` governs what the marketplace persists, not what a recipient's own mailbox or file already holds.

The shared CLI comparison grammar has two typed uses. Resource queries derive their fields, aliases, operators, types, and missing-value semantics from the active registry filter specification and carry its ETag. Settlement clauses use common option identity fields, lifecycle-codec projections and mechanism-owned public projections. Buyer clauses are correlated ordered alternatives after resource filtering; storefront clauses are complete option-construction inputs. Provider, secret, raw RPC, and administrator fields are outside both languages.

The only shared lexer, source-spanned AST, comparison operators, typed field
descriptors, validation, and canonical rendering live in
`market_core.query_dsl`, shipped by the dependency-light `arkhai-core`
distribution. That module imports no registry client, settlement runtime, role,
domain, CLI framework, or provider package. Schema-specific compilation stays
with the owning lower-level consumers: `arkhai-core-registry-client` converts
filter specifications into resource descriptors, while
`arkhai-kit-settlement-runtime` combines common settlement descriptors with
registration-owned projections and publication-input validators.

The dependency edges point downward and never back into role or domain code:

```text
buyer/storefront role compositions
        ├──> arkhai-core-registry-client ──> arkhai-core (`market_core.query_dsl`)
        └──> arkhai-kit-settlement-runtime ─> arkhai-core (`market_core.query_dsl`)
```

Role compositions may consume the schema compilers, but they do not own or
fork the parser. Neither compiler may import an affected buyer/storefront role
to obtain vocabulary or policy.

What an Agreement and the listing it was accepted against determine, each party derives for itself. A counterparty's copy of a derivable input — the seller's settlement plan in an accept reply, say — is compared with the party's own derivation and never used in its place: a buyer funds only the escrow it derives from its acceptance and the listing, and only when that equals the seller's plan, and a seller verifies and settles a deal against the plan it committed at acceptance rather than against the listing as it now stands.

A configured mechanism whose section parses but which cannot currently settle — an Alkahest section with no usable oracle, no seller wallet or key, or no chains — is unready: its options are not published and the storefront runs on its other mechanisms. A section that does not parse stops startup, as all configuration does, and so does configuration that is incoherent in itself or offers an Alkahest release model its domain cannot deliver. Every readiness blocker states its kind, `configuration` or `reachability`, so publication can tell a mechanism the storefront's configuration rules out from one whose readiness could not be determined because its chain or service cannot be reached.

Preflight remains mechanism-owned but projects one sanitized readiness contract. Storefront publication combines enabled ready registrations with explicit typed clauses in configured mechanism order; it never uses one untyped price for multiple mechanisms. Buyer policy ranks only compatible advertised survivors after ordered explicit clauses. Priority and clauses apply before acceptance only. Accepted Terms and persisted operation identities remain authoritative through readiness or configuration changes.

Typed metadata generates role-appropriate templates, edit validation, environment schema fragments, clause descriptors, and reference output. Marketplace schemas admit public consumer trust and policy but reject payment-provider, administrator, webhook, ledger database, and service-migration state. A chart passing a service's configuration through carries no schema of that configuration, which the service validates itself ([`helm.md`, "A chart's values schema types the chart's own values"](../guidance/engineering/helm.md#a-charts-values-schema-types-the-charts-own-values)); the two storefront charts carry a definition generated from their storefront's models. See the [CLI query language](../../openspec/specs/cli-query-language/spec.md), [settlement configuration contract](../../openspec/specs/settlement-configuration/spec.md), and its [architecture](../../openspec/specs/settlement-configuration/architecture.md).

### Events

A service that tells others about its state changes has one eventing system
([`eventing.md`](../guidance/engineering/eventing.md)). Producers record events in
the service's own database, each in the transaction of the change it reports, and
every delivery of them, to an operator's sinks or to a peer service, is a consumer
of that one store, never a mechanism of its own per event type. Which state changes
are reported to operators, and how a producer adds a kind, is
[`operator-events.md`](../guidance/repository/operator-events.md).

The system is the standalone component `tools/eventing`, which depends on no
internal package and names no market concept
([`package-layers.md`, "Kind"](../guidance/repository/package-layers.md#kind)). It
holds a versioned envelope, whose routing fields every consumer reads without knowing
an event's kind; kind declarations, collected in a catalogue; a recorder writing in
the producer's transaction, which records an occurrence once by its kind's dedup key
and runs the kind's record-time hook in the same transaction; consumers delivering
each event to each destination in order, retrying each delivery until it succeeds
or is abandoned, with each destination's delivery state, park and resume, and a finally sink for an abandoned delivery; routes selecting
events by an SQL condition, validated with sqlglot; pruning by time, per table; and a
framework-free read and status service. It owns no migration engine: it supplies its
tables and one schema step per version, which each service's chain applies. Its
model and rationale are the [eventing architecture](../../openspec/specs/eventing/architecture.md).

The provisioning service composes it, with one recorder that the site ledger, the job
engine and the lease lifecycle share. Two packages declare its kinds. `kit/site`
declares `site.lease_ended` and `site.capacity_released` (`market_site.events`),
which the ledger records in its ending and release transitions. Compute provisioning
declares `provisioning.lease_release_failed`, `provisioning.teardown_attempt_held`
and `provisioning.job_finished` (`compute_provisioning.operator_events`): the lease
lifecycle prepares the first and hands it to the site's release-failure transition,
which records it only when it accepts the transition, and the job engine records the
other two in its own transitions. Every event of a lease names the lease among its
related references, so the events read by `lease:<reservation>` are its history.
Three consumers deliver them:

| Consumer | Destinations | Delivers |
|---|---|---|
| `event-sinks` | One per sink enabled under `[Events.sinks]` | The events the deployment's `[Events.routes]` select, through `kit/delivery`'s sinks |
| `lease-end-reports` | One named for the configured storefront peer | Each `site.lease_ended` event's signed lease-end report ("Release" below) |
| `capacity-released` | One, `storefront` | The capacity-released callback for each release the lease lifecycle makes ("Release" below) |

`EventDeliveryWorker` runs all three, then prunes ("Recovery workers" below). An
administrator reads the events, by kind, severity, subject or related reference, at
`GET /api/v1/events`, each destination's delivery state at
`GET /api/v1/events/deliveries`, and resumes a parked destination at
`POST /api/v1/events/destinations/{name}/resume`. The service reads its sinks, routes,
retention per table, delivery interval, the sinks' maximum age and its finally sink
from `[Events]`, and refuses to start on a sink, route or finally sink the component
refuses ([physical provisioning](../../openspec/specs/physical-provisioning/spec.md)
and its [configuration](../../openspec/specs/physical-provisioning/configuration.md));
its chart passes the section through
([`DEPLOYMENT_AND_CONFIG.md`, "Kubernetes: ConfigMap and Secret mounting"](DEPLOYMENT_AND_CONFIG.md#kubernetes-configmap-and-secret-mounting)).

The event-sink consumer is `kit/delivery`'s (`market_delivery.event_sinks`, under the
distribution's `events` extra, so a buyer installs no eventing). The sinks that
deliver introductions deliver events too: a sink takes a `Deliverable`, which an
introduction's delivery event and an event both satisfy, and a signing webhook signs
as its composition says, the provisioning service as role `service` and operation
`operator_event_delivery`. Introduction delivery itself keeps its own at-most-once
claim and does not pass through the eventing system
([introduction delivery, "One sink layer"](../../openspec/specs/introduction-delivery/architecture.md#one-sink-layer)).

The site's capacity-event feed and the storefronts' stage events are mechanisms of
their own, outside the eventing system.

## Runtime service map

```text
┌──────────────────────────────────────────────────────────────┐
│                   Settlement mechanisms                      │
│                Alkahest / Arkhai payments                    │
└───────────────────┬──────────────────────────┬───────────────┘
                    │                          │
          ┌─────────▼─────────┐       ┌────────▼──────────┐
          │ Registry         │       │ Seller storefront │
          │ listings/schema  │◄──────┤ publication       │
          └─────────▲─────────┘       │ negotiation       │
                    │                 │ settlement claims │
                    │                 └────────┬──────────┘
          ┌─────────┴─────────┐                │
          │ Buyer (`market`)  │                │ capacity / fulfillment
          │ discovery         │                ▼
          │ negotiation       │       ┌────────────────────┐
          │ settlement       │       │ Compute provisioner │
          └───────────────────┘       │ site authority      │
                                      │ resource pools      │
                                      │ scheduler/providers │
                                      │ jobs/lease release  │
                                      │ recovery watchdogs  │
                                      └─────────┬──────────┘
                                                │
                                      ┌─────────▼──────────┐
                                      │ VM / bare-metal /  │
                                      │ future domains     │
                                      └────────────────────┘
```

The buyer is normally a pure HTTP client. The registry is a shared discovery service. A storefront is seller-owned market state. The compute provisioner hosts the site capacity authority and shared physical-provisioning service, with concrete domain adapters registered at composition time; it also runs the timer-driven recovery workers described in "Recovery workers" below. The API-credits seller stack instead composes a storefront with a credits service and quota authority; the credits service owns keys, balances, grants, and online consumption.

## Authority boundaries

| State or decision | Authority | Notes |
|---|---|---|
| Listing schema and discovery filters | Registry operator | Published through `filter-spec.yaml`; storefronts and buyers consume the schema |
| Marketplace principal normalization, proof dispatch, the version 3 request profile, and evidence verification | Identity kit | Scheme-neutral foundation capability; roles inject signers and authorities own subject/role bindings |
| Listing, negotiation, deal, and seller policy state | Storefront | Market-facing state, not physical inventory |
| The rates a multiplier-priced compute deal is held to | The seller's signed publication, which the registry retains | The seller-signed acceptance pins the multiplier and the digest of the publication's `pricing.rate_structure`; the buyer verifies them, and the publication's whole `pricing` object, against the retained publication before it persists or funds the deal, never against a snapshot the seller returns, and refuses a record missing either |
| Capacity admission and reservation | Site authority | Serialization point for competing reservations |
| Sellable capacity: each Physical Resource's declared shape, quantity, pool, and match attributes | Site authority | Declared only by registration, a capacity-definitions document, or capacity import; no host write declares capacity, and host records are connection identity only |
| Host connection identity, enabled state, and membership changes | Compute provisioning host registry | A host record supplies the execution connection; the registry reports to admission, scheduling, and projection only which hosts take new delivery; the host authority composes checks, including the compute-family relay-binding rule |
| VM listing shapes a storefront publishes | Storefront, within what the site declares | A storefront pool override, else the pool's `listing_shapes` hint, else the VM domain's default generator; constraints a stated shape carries, merged with the storefront's configured `[admissibility.defaults.vm]`, decide which shapes it would sell, and a site's constraints are advisory input to that policy; feasibility is judged against the site's declarations, and admission remains the site's |
| A bare-metal listing's shape | Site authority, through the Physical Resource's declaration | Derived from the declared capacity and attributes; the storefront chooses nothing |
| Resource-pool metadata and provider configuration | Resource-pool service | Provisioning routing metadata; the provider is fixed at creation, and disabled pools remain resolvable |
| Pool deliverable-mode authorization | Resource-pool operator and service | One explicit set per pool; absence authorizes no mode, and each execution layer rechecks it |
| Pool advertisement authorization and capacity backing | Resource-pool operator and service | Both declared explicitly on every pool write, never defaulted; a backed pool advertises only what it delivers, an unbacked pool delivers nothing, and backing is fixed at creation |
| Settlement-resource selection | Fulfillment scheduler | Placement occurs before provider execution |
| Provider-specific create/status/teardown | Fulfillment provider | Executes against the selected resource and does not substitute placement |
| Asynchronous infrastructure job state | Compute provisioner | Durable job identity with in-process execution queue |
| Lease expiry and physical release | Provisioning lifecycle plus fulfillment convergence | Lease lifecycle owns the release decision; fulfillment convergence owns teardown dispatch/recovery — see "Release" and "Recovery workers" |
| Escrow claims and obligation journal | Settlement-runtime and Alkahest kit | Domain codecs and fulfillment policy |
| Payment transactions, ledger, hold release/extensions, fees and cash movement | External Arkhai payments service | SCM derives mandates and verifies receipt/snapshot records, not provider state |
| Cases, rulings and their payment effects | Agreement's independent dispute authority | Its own interface, credential, errors and policy; SCM files/appends/observes, never decides/applies a case. SCM's interface to it ends where its public client ends — filing, appends, the respondent listing and record reads — and SCM depends on no endpoint that client lacks, such as the authority's private operator API; an operator's ruling, and the interaction between mediation and payments, are qualified by the payments service's own live tests |
| Attributed delivery ends and admission | Storefront end service | One earliest final request and transactional revision/CAS; not a financial-end ledger |
| Seller delivery authorization | Selected domain settlement stage | Revalidates authoritative source evidence; local materialization and buyer progress are not authority |
| API keys, credit balances, grants, and consumption | API-credits service | Receives operator-authenticated neutral issuance intent, not raw settlement evidence or a mechanism allowlist |

### Post-commitment counterparts

A deal pins its dispute authority's full interface/origin/account/record-key
identity in the selected option. Preferences affect only new deals; identity-bound
credentials also serve accepted deals. Payment and dispute adapters are injected
separately, preserving each counterpart's accepted/rejected/pending/unknown answer.

| Actor/action | Counterpart |
|---|---|
| Buyer negotiate, commit, hint, end_delivery | Storefront |
| Buyer approve or supported entitled payment command | Payment authority |
| Seller voluntary reverse or supported entitled payment command | Payment authority |
| Either party file, append, read cases | Agreement's dispute authority |
| Seller physical delivery end | Own storefront/end service |
| Dispute authority extend/lift and remedy effects | Payment authority, outside SCM |

Authorities are trusted for their own records, never inferred from a peer hint
([`adversarial-design.md`, "An authority speaks for its own records and nothing else"](../guidance/engineering/adversarial-design.md#an-authority-speaks-for-its-own-records-and-nothing-else)).
The buyer's protection is its own authority action and retained evidence/case,
not counterparty cooperation or the assumption that the seller runs SCM
([`adversarial-design.md`, "No party's protection depends on its counterparty"](../guidance/engineering/adversarial-design.md#no-partys-protection-depends-on-its-counterparty)). Signed
claim formats and mechanism-defined commitment keep alternative arbiters possible.
Current Alkahest has no lifecycle adapter and is used at the user's own risk.
See [lifecycle authority limits](../../openspec/specs/deal-lifecycle/architecture.md#current-limits).

### Deciding which party is authoritative

Authority is the party that can make its answer stick
([`adversarial-design.md`, "Authority"](../guidance/engineering/adversarial-design.md#authority)).
Applied across the storefront–site boundary:

- **The site never sees commercial terms.** Nothing commercial crosses the
  provisioning boundary — a capacity claim carries dimensions, offering mode, and
  placement requirements, never a price — so a site cannot refuse a deal on price.
  A price a site declares on its pools is a default the storefront may adopt or
  replace through its own override, and the storefront's resolution decides
([`adversarial-design.md`, "A value declared to the deciding party can only ever be advisory"](../guidance/engineering/adversarial-design.md#a-value-declared-to-the-deciding-party-can-only-ever-be-advisory)).
- **The site sees every dimension a claim reserves and controls admission**, so it
  prevails on physical capacity, offering mode, and the host requirement. A
  storefront that has agreed a shape cannot make the site admit it; the storefront
  mirrors those constraints early, from its projections, only to avoid committing to
  what admission will refuse.
- **Either party can refuse more than the other would; neither can make the other
  accept.**

A rule a site declares but does not enforce at admission is therefore advisory to
the storefront whatever its wording
([`adversarial-design.md`, "Either party can refuse more, and neither can make the other accept"](../guidance/engineering/adversarial-design.md#either-party-can-refuse-more-and-neither-can-make-the-other-accept)). A rule that must bind every storefront acting
for a site belongs in site admission, over what a claim carries.

The same judgement applies to what crosses a wire between parties: anything a
counterparty can send is handled on its own terms, whatever client produced it
([`adversarial-design.md`, "No party relies on the counterparty's software"](../guidance/engineering/adversarial-design.md#no-party-relies-on-the-counterpartys-software); [`adversarial-design.md`, "Claim admissibility"](../guidance/engineering/adversarial-design.md#claim-admissibility)). So
an escrow proposal that names no escrow
contract is refused at the seller's materialization chokepoint as well as by its
default shape guard, rather than read as a negotiation carrying no escrow, and a
deal's settlement inputs are derived by each party rather than taken from the
other's message (see "Settlement configuration").

### Omission states no commitment

A term a declaration leaves out states that nothing is committed on it
([`adversarial-design.md`, "Omission states no commitment"](../guidance/engineering/adversarial-design.md#omission-states-no-commitment)). It is not a
default value and not an error: the decision belongs to the party holding the next
decision, and site admission keeps the last word on whether a deal is scheduled and
provisioned. Existing terms already behave this way. A dimension a VM shape omits is
outside the listing's commitment and is supplied by the pool's defaults or downstream
provisioning; a capacity family with no rate is not charged; a pool that states no
asking rate publishes none; an offer stated without a range commits nothing about
whether another value is negotiable, and a field no constraint bounds is not bounded
by admissibility. A term that is present but cannot be read is not an
omission, and asking rates and family rates never treat it as one.

### Holding or closing a listing the storefront cannot fully derive

When a storefront cannot derive every term of a listing, it either holds the listing,
keeping the last-published offer standing, or closes it. One test decides which. Hold
when the last-published offer is still one the storefront made and the trouble is that
a declaration cannot be read: an unreadable declaration is not a withdrawn one, and
delisting on a parse error would turn every malformed input into a withdrawal. Close
when every declaration can be read but the storefront can no longer say what its own
policy would sell: keeping the listing open would advertise what that policy may
exclude, and since a site cannot be refused a projection, closing is the signal that
reaches the site's administrator.

So an unreadable family rate or asking rate holds the pool, and so does an unreadable
listing-shape list. Base shapes are read before constraints, so a constraint mapping
that states no `offer` for a required field leaves its base shape unreadable and holds
the pool too. Only when every base shape reads does a listing whose admissibility
policy cannot be computed — unreadable constraints, an empty merged range, or one base
shape stated twice with different constraints — close, alone, while the pool's other
listings publish. A storefront's own configuration is its operator's input, so an
unreadable configured term stops startup instead.

A pool may legitimately publish nothing — its members declare nothing its shapes
fit, or nothing its default generates from — provided its operator can easily
discover why. So every such outcome is reported in the storefront's system status
rather than left silent: a VM pool that states no shapes and has enabled members,
none declaring GPUs, an unresolvable bare-metal declaration, a candidate with no settlement
option, and an infeasible stated shape each name their site and pool there.

The same test applies to settlement. A candidate left with no settlement option is
classified by the mechanisms of the clauses it could publish — its pool's override,
else the configured clauses, after admissibility for its backing. While any of those
mechanisms is unknown, its readiness undetermined because its chain or service
cannot be reached, its open listing is held: the offer it published is still one the
storefront would make once the dependency answers. Only when the storefront's
configuration rules every one of them out is the listing closed through
reconciliation, as `no_settlement_option`, to reopen under the same identity once an
option returns. A mechanism outside those clauses decides nothing either way.

Each term's rule is normative in
[storefront publication](../../openspec/specs/storefront-publication/spec.md); the
rationale for admissibility's is in its
[architecture](../../openspec/specs/storefront-publication/architecture.md#shape-constraints).

### Storefront capacity boundary

The storefront owns capacity offerings and projections used to publish and negotiate listings. It is not the source of truth for physical resources. A projection may be stale; authoritative admission occurs at the site authority.

Specific-resource listings are a valid opt-in: the seller exposes a concrete resource and permits the buyer to constrain placement. The ordinary fungible path reserves capacity and lets fulfillment scheduling select a settlement resource.

Storefront capacity pools and provisioning resource pools are separate concepts. Mapping is explicit configuration or attributes, never a cross-service foreign key.

A listing's capacity backing is declared by the pool it derives from and read from that declaration; it is never inferred from absent capacity data, an empty projection, or a stale generation. It is fixed on the listing's binding when the listing is created, and it is independent of how a pool's listings are enumerated and of which settlement mechanisms a listing offers. A capacity-backed listing is admitted at its site; an unbacked listing has no admission authority behind it, so it never reaches reservation and publishes only settlement options its domain does not fulfil through capacity. A listing's origin site is where it was declared, not an authority that admits it. Every decision that differs between the two — admitting an effect, placing a hold, judging availability, the scope of availability reconciliation, settlement admissibility, and which delivery terms a listing carries — is asked of the backing delegate the listing's binding carries; no storefront compares the label. A listing's backing is compared with its source's before anything else on every refresh, reopen, and source check, and a mismatch closes the listing for good.

Every VM listing is a listing shape, and a published dimension is a commitment: the claim a VM listing produces reserves every quantity it publishes, so it publishes exactly the quantities its shape declares. A dimension its shape omits is outside the commitment; fulfillment may supply it from the pool's configured VM defaults or leave it to downstream provisioning, and the operator keeps capacity sufficient for it. A VM shape comes from the storefront's own override for that site and pool, else the pool's `listing_shapes` hint, else the VM domain's default generator, and it is published only where a source member is feasible for it.

A bare-metal listing's shape is derived, not chosen: it is its Physical Resource's declaration read through the compute-family schema, published under the same flat names so the compute filters read both domains alike. Its commitment is one whole unit: the claim reserves exactly one `units` of the resource, exclusively, and requires the shape's attributes, while the shape's quantities describe what that unit contains rather than being reserved one by one. The shape's digest completes the listing's derivation identity, so a corrected declaration closes the listing and publishes a successor. A bare-metal listing is backed or unbacked, as its pool declares. Some of its fields commit the marketplace to delivering something — its host identity, physical host identity, and access methods — and these delivery terms are the backing delegate's decision: a backed listing carries every one, and an unbacked listing, which nothing stands behind, carries none, even where its declaration names a host. The site builds a resource's publication view through the delegate's `carry_delivery_terms`, and the trusted view carrier the site and the storefront share applies its `delivery_term_constraints` against the containing pool's backing, so a view contradicting its pool refuses the site's generation. An unbacked listing is never judged against availability; it is refused only by its declaration. API-credit listings are not listing shapes. A configured site whose projection the storefront does not hold is unknown, not empty: its listings are held, and nothing is derived in its place ([`adversarial-design.md`, "An authority that cannot be reached has said nothing"](../guidance/engineering/adversarial-design.md#an-authority-that-cannot-be-reached-has-said-nothing)). See the [storefront publication architecture](../../openspec/specs/storefront-publication/architecture.md#listing-shapes-and-the-storefronts-authority).

VM and bare-metal publication each run on their own as a storefront lifecycle loop over the site projections the storefront holds, and every listing, backed or unbacked, derives only from those projections: a storefront holds no physical inventory to derive from. A publication command is a client of that loop, run through the storefront's administrator API. Terms of sale come only from durable sources — pool declarations, per-pool overrides, and configuration — never from a command's arguments. A storefront that derives listings from site projections refuses to start when publishing is impossible for the whole storefront: no registry, or one without its authority pin; no enabled settlement mechanism; or no site, or a site not bound to exactly one service peer. Missing storefront-wide terms are not such a case, because a pool's override or hint may state them. A pool that resolves no lease bound is held and reported; a candidate whose pool resolves no settlement clause is refused as `no_settlement_option`, its open listing closed through reconciliation and reopened once a clause resolves.

Which registry a listing is published to is an operator curation decision, expressed by forking a filter spec, rather than a property of the listing. A registry deployment serves one filter spec and buyer commands match its declared schema identity, so listing shape is deployment-scoped — but the compute family's form factors share one schema identity rather than needing a registry each. Separate profiles exist for listings whose shape genuinely differs, such as the sparse option-only profile an introduction market ships.

### Site authority

A site authority owns resources, allocations, reservation expiry, capacity versions, and the event feed for one failure domain or datacenter. A storefront's code may aggregate several sites, routing each record to the site that admitted it. That is proven at integration level and is not a deployed topology: every deployment and lane runs one storefront beside one site.

Capacity claims name their requested offering mode explicitly. The authority
records that value on the reservation and never derives it from host
attributes, resource type, or a default offering mode. Admission refuses a matching
resource when its pool does not authorize the mode; durable legacy rows are
backfilled only from single-valued evidence and otherwise quarantined from
execution.

Each provisioning connection is bound to an operator-configured `site_id`, its authority URL, and exactly one service peer. Configuration seeds the peer; once seeded, its principals are the storefront's durable identity state, rotated with bounded overlap through the storefront's identity routes. Version 3 signatures authenticate its requests, and every signed response or callback from the site is verified against that peer's currently active principals, read from memory at verification, so a rotation reaches responses and callbacks together as it commits. Matching an address-like body value, administrator key, private-key field, or identifier under another scheme never substitutes for the peer's principal and role. The trusted connection binding, not a counterparty assertion, selects the site.

Capacity events are anonymous availability deltas broadcast through a pull feed.
Deal-scoped pushes to the owning storefront have separate durable acknowledgements:
immutable site-signed `lease_ended` reports state intended end before teardown;
the capacity-released callback states proven capacity return. Each is a consumer
of the event the site records with its transition ([Events](#events)).
Authenticated lease reads recover the original signed reports. Neither an intended end nor its push
acknowledgement frees capacity
([`adversarial-design.md`, "Intent and outcome are separate records"](../guidance/engineering/adversarial-design.md#intent-and-outcome-are-separate-records)). Fulfillment status/results remain pull surfaces.
A storefront reconciles listings for every capacity delta regardless of initiator.
See [site evidence](../../openspec/specs/site-capacity/architecture.md#intended-end-evidence).

A site authority's client-facing surface splits into two separately typed clients, both living in `kit/site-client`: a buyer-facing read/reserve/commit client (`SiteCapacityClient`) never used for operator writes, and a typed capacity-administration client (`SiteCapacityAdminClient`) for operator resource registration and update. Neither client depends on the other's implementation.

### Resource pools

Resource pools group the Physical Resources a settlement may be placed on, identify the provider and
provider-specific configuration used after selection, and declare the exact set
of offering modes that configuration can deliver. The declaration belongs to
the pool rather than each host because provider, playbook, and requirement
delegate are pool-owned execution policy; missing or empty declarations deliver
nothing. Pool disablement prevents new assignment but does not erase existing
host membership or lifecycle records. Pool administration is distinct from
scheduling policy.

A pool's provider, like its backing, is fixed at creation: every administration
path, API and definition document alike, refuses to change it, because existing
members and records were resolved through it. Inventory reaches another provider
through a second pool and explicit member reassignment, under the site's and
the host authority's own move guards. VM and bare metal register as `vm.ansible`
and `bare_metal.ansible`. No pool is special and none is created implicitly:
migration creates no pool, and a fresh site, storing no pool and configuring no
pool document, is seeded at startup from a pool document packaged with the
provisioning service, which declares `vm-default` and `bare-metal-default`. An
operator replaces the seed or disables it; a site that already holds pools is
never seeded. See the
[resource-pool management architecture](../../openspec/specs/resource-pool-management/architecture.md#administrative-reconciliation).

Hosts reach the registry through the host API, the Ansible INI import route, or a
host definitions document, which startup reconciles when its digest changes, as it
does the pool and capacity documents, and which the host routes also export and
import. No host write places a host in a pool it does not name or declares its
capacity, whatever its entry point. A host names its pool, or is unplaced; a host's pool is placement intent,
read by the pool-change hooks and host reads, and nothing that admits, schedules,
dispatches, or sells reads it. A host sells only through capacity an operator has
explicitly declared, and a declaration names its own pool. So a host an
administrator lists or registers is never sold before they decide how to sell it,
and every entry point that writes a host has the same effect.

A pool also declares which offering modes its listings may advertise and whether
it is capacity-backed. Advertisement is separate from delivery so a seller with no
execution integration can list without fabricating provider configuration; a
backed pool may advertise only what it delivers, and an unbacked pool delivers
nothing, which keeps it out of every capacity path through the deliverable
recheck each execution layer already performs rather than through new backing
checks. Readers of the resource-pool projection resolve both declarations through
the shared resolver in `kit/resource-pools-contracts`. See the
[resource-pool management architecture](../../openspec/specs/resource-pool-management/architecture.md).

The site authority, fulfillment scheduler, and fulfillment orchestrator all use
the shared pool-membership predicate at their own boundary. Rechecking before
provider dispatch means narrowing a declaration blocks a held or assigned
operation without rewriting its historical requested mode. This authorization
does not replace physical accounting: a pool may authorize both VM slices and
whole-host delivery while the exclusive/shareable conflict rule still prevents
them from overlapping on one physical host.

A pool's provider also decides whether declarations in the pool need a host to
deliver through. Each provider declares it, and the provisioning composition
supplies the per-provider requirement as plain data. Where the pool is backed and
its provider needs a host, a declaration has a usable host only when it names one
taking new delivery; the composition that owns hosts tells the lower layers which
hosts those are through a `DeliverableHosts` report, the identifiers of
registered, enabled hosts less any it withholds — in the compute composition,
every host placed or declared in a pool on a disabled relay, since disabling a
relay drains it
([physical provisioning, "Disabling a relay drains it"](../../openspec/specs/physical-provisioning/architecture.md#disabling-a-relay-drains-it))
— which each layer reads in the transaction that decides, so the site owns no
host record. Site admission, the site's rebind
recheck, and settlement scheduling each refuse a declaration with no usable host,
and the site's offered read, from which every projection is built, projects it not
enabled: the same layer-by-layer recheck, so no layer relies on another having
refused. The report's protocol and the predicate that applies it live in `kit/site`
(`market_site.deliverable_hosts`), taking a pool's need for a host as a boolean; the
requirement, which maps a pool's provider to that need, lives in `kit/resource-pools`,
whose reader of pool facts resolves it for the site. Dispatch is the last check. It renders execution
inventory only from the registered host record and refuses a host with none, and a
create a disabled one. A composition that delivers nothing through hosts supplies
no requirement, and its admission is host-agnostic; one that supplies a requirement
but no report treats every named host as usable. See the
[site-capacity architecture](../../openspec/specs/site-capacity/architecture.md#declared-capacity-and-connection-identity).

## Shared vocabulary and identities

### Marketplace principals

A marketplace principal is the complete canonical `{scheme, identifier}` credential identity. The scheme is part of the authorization namespace, so equal identifier text under different schemes does not imply equal authority. Stable publishers, storefronts, negotiations, settlements, accounts, and service peers remain separate subjects whose owning authority binds active principals to explicit roles. Public principals and trust pins may cross configuration and protocol boundaries; private signing material remains inside Secret-backed signer construction and never enters public carriers or durable state.

### Authenticated service boundaries

Service-to-service calls follow the engineering rules on messaging, [`messaging.md`](../guidance/engineering/messaging.md), through the version 3 profile and the admission core ("Marketplace identity" above). Here the configured keys a verifier trusts are the public service principals and roles the operator configured for that connection, and the authority bindings an owning authority keeps.

Each signed hop checks the signer's timestamp against the verifier's own instant within a skew, 300 s almost everywhere, in both directions, so the two parties on a hop must agree on time within it ([`adversarial-design.md`, "Freshness is a tolerance, not an order"](../guidance/engineering/adversarial-design.md#freshness-is-a-tolerance-not-an-order)). Every signer and verifier reads its timestamps and its freshness reference from its process's one time source ([injected time](../../openspec/specs/injected-time/architecture.md#one-source-per-process)). In an end-to-end lane every party — the storefronts, the provisioning service and the site it hosts, the registries, the API-credits service and the site ledger it hosts, the sample app's metering middleware, both lane doubles, the chain, the buyer and the harness's own signing clients — runs on one lane time the scenario sets, so moving time keeps every hop within the skew: a party moved alone would break every signed exchange with a party that did not move ([lane time](../../openspec/specs/test-compatibility/architecture.md#lane-time-and-the-doubles-controls)). The skew stays a security parameter no configuration widens. One operation alone is exempt from request freshness: the time-setting operation of a signed administrator surface, present only on an instance configured for injected time, whose signature, principal, operation and request-id reservation are verified as every request's ([`marketplace-identity`](../../openspec/specs/marketplace-identity/spec.md)).

### The administrator's reach

The administrator is the operator of the service it calls, and what it may reach
follows from what that service holds. On a route that acts on resources the
operator owns, the administrator is admitted beside any role the route names:
every route of the provisioning service and of a site authority is such a route,
since hosts, leases, capacity and the ledger are all the operator's, and a role
that can administer the whole authority but not one named route only obstructs
the person holding it. On a route whose authorization binds the caller to a deal
as a party — a buyer's negotiation and settlement routes, a seller acting as
counterparty, a service peer's callback — the administrator is never authorized
as that party. It acts there only through administrator operations, which record
it as the administrator, so a party's history holds only what that party sent. A
storefront's own records of its deals, such as bare-metal lease-ready evidence,
are the storefront operator's, and its administrator reads them.

Each service states its form in its specification and holds it with a test: the
provisioning service refuses, when it assembles its route table, a route that does
not admit `admin`; `kit/site` admits `admin` on every site contract without
enumerating it; each storefront refuses an administrator's request on its party
routes and admits it on its administrator routes. How an administrator
authenticates is separate from what it reaches: the registry's administrator
presents a bearer key, and the API-credits service accepts a shared administrator
key when signing is not configured.

### Terms

| Term | Definition | Primary authority |
|---|---|---|
| **Market Agreement** | Commercial terms accepted after negotiation | Core/domain and storefront |
| **Capacity Offering** | Market-facing representation of sellable capacity | Storefront |
| **Capacity Projection** | Storefront view of capacity believed sellable | Storefront, sourced from sites |
| **Capacity Claim** | What a storefront asks a site to probe or reserve: the quantities requested, as `dimensions`; the offering mode; and the pool or Physical Resource, resource type and attributes a declaration must match | Storefront builds it; site authority admits it |
| **Capacity Reservation** | Admitted hold against authoritative capacity | Site authority |
| **Physical Resource** | Real supply resource such as host, pod allocation, storage, power, or bandwidth | Site/provisioning |
| **Capacity Declaration** | Authoritative statement of a Physical Resource's sellable shape and quantity, its pool, and the attributes claims match | Site authority |
| **Resource Pool** | Provisioning-owned group and provider-routing context | Resource-pool service |
| **Capacity-backed** | Said of a pool with an admission authority behind it: capacity can be reserved, committed, and released against it. Backing means an admission authority exists, not that hardware does | Resource-pool service |
| **Unbacked** | Said of a pool with no admission authority behind it: nothing can be reserved against it, and its deliverable set is empty | Resource-pool service |
| **Capacity Settlement Assignment** | Durable binding of a capacity reservation to one settlement resource | Site/fulfillment boundary |
| **Settlement Resource** | Physical resource selected to satisfy a reservation | Fulfillment scheduler |
| **Physical Settlement** | Provider-specific execution that makes the agreed resource available | Fulfillment provider |
| **Fulfillment** | Post-acceptance lifecycle encompassing assignment, provider execution, status, teardown, and results | Fulfillment capability |
| **Provisioned Resource** | One output created by fulfillment, such as a VM or pod | Domain/provider |
| **Settlement Record** | Durable lifecycle record linking reservation, resource, provider snapshot, operations, and results | Compute provisioning lifecycle |
| **Kind allowlist** | What a package of one light kind — contracts or client — may depend on, by layer, kind, distribution, or its family's vocabulary | `docs/development/ARCHITECTURE.toml`, held by `make check-architecture` |
| **Package allowlist** | Every distribution, internal or third-party, one package may declare or import beyond the standard library: its `allowed-dependencies` | The package's own `pyproject.toml`, held by `make check-architecture` |
| **Role** | An actor in the market — buyer, seller, operator — whose part a role package such as core buyer or core storefront implements, or the authorization role a principal is bound to, such as `seller`, `admin`, or `service`. A deployable process is a service, not a role | The market's participants; each authority's role bindings |
| **Service** | A deployable process with its own state and lifecycle — compute provisioning, a storefront, the API-credit service, the registry — which owns its database and migrations | `openspec/specs/deployment-state/spec.md` |
| **Event** | One state change a service records in its eventing system, in the transaction of the change, under the eventing envelope. A capacity event of the site's feed and a storefront's stage event are not events in this sense | The recording service, through `tools/eventing` ("Events" above) |
| **Event kind** | A declared type of event, such as `site.lease_ended`: its name, version, default severity, attributes, dedup key and details. Not a package's kind, nor a `VersionedEnvelope`'s `kind` | The package declaring it |
| **Release candidate** | A default-branch commit loaded under its nine-character revision by `make load-candidate` | The release handbook's load; validated by the deployment |
| **Marketplace release** | A release candidate the deployment promoted, named by its semver and recorded by its `marketplace-v<semver>` tag | The deployment; recorded by the bill of materials |
| **Release component** | An entry of the release declaration other than a development image: a distribution, a release image, the chart, or the binary | `manifests/release-components.json` |
| **Candidate store** | The set of revision-keyed generic packages a release candidate's files are stored in | Provisioned outside this repository |

A bare "candidate" is never said, nor a bare "release" where a Helm release could be
meant.

Avoid `SettlementTarget` as a noun. Use `SettlementResource`; method names may use `select_target_resource` only where it improves call-site clarity.

### One name per concept

Five concepts sit close enough together to have been conflated, and each has
exactly one name.

| Concept | Name |
|---|---|
| What the seller is offering: `vm`, `bare_metal`, `container`, `api_credits` | `offering_mode` |
| The machine and its connection identity | `host`, identified by `host_id` |
| The fulfillment implementation selected for a pool | `provider` |
| The component that validates, submits, and polls an execution action | `executor` |
| One listing a publication pass could publish, derived from a source declaration before anything is decided about it | `publication candidate` |

The offering mode carries one name on every surface that names it: the capacity
claim, the Resource Pool's deliverable and advertisable declarations, the durable
listing binding, and the published listing. So does the pool's identifier,
`pool_id`, including in the site's resource-pool and capacity-bucket projections. It is a separate axis from the
site-inventory `resource_kind`/`resource_type` discriminator, and naming it
consistently does not merge the two.

The host is named `host_id` on every interface that names it: the host
registry's key, a capacity declaration's host link, a reservation's
`executor_ref`, fulfillment metadata, job parameters, lease APIs, playbook
variables, and the bare-metal listing. The VM listing model still accepts a
`vm_host` field so older payloads parse, but no storefront sets it: which host
serves a slice is provisioning's. The address the provisioner connects to is the host's
`ssh_host`. `physical_host_id` is a different concept and keeps its own name: the
stable identity of a physical machine across hosts. A host belongs to at most one
Resource Pool, so one machine offered both as VM slices and as a whole host is
registered as two hosts, and `physical_host_id` is what lets cross-mode accounting
see one machine.

A seller's published shape is a **listing**, never an offer. `offer` names a
negotiation message either party sends. For a domain using capability-shaped
publication, what one listing offers, in its family-grouped vocabulary, is its
**listing shape**; VM publication states its shapes, from an override or a pool's
`listing_shapes` hint, and bare-metal publication derives each one from a Physical
Resource's declaration. A buyer's family-grouped statement of what it needs
is a capability shape, not a listing shape. How many publication candidates a pool yields
is its `listing_cardinality_mode`, which carries cardinality only — not what is
offered, how a deal settles, or whether an admission authority backs the listing.

`executor` names the action-dispatch abstraction **as a head noun** and nothing
else: not the offering mode, not the machine, not the delivery handler.
`executor_`-prefixed compounds naming that abstraction's own targets, references,
or actions do keep the name, because `executor` carries its action-dispatch sense
in them — `executor_ref` is the executor's reference and `executor_target` is the
target of an executor action. The prohibition is on the head noun, not the prefix.
See [physical provisioning](../../openspec/specs/physical-provisioning/spec.md).

A **publication candidate** is what a storefront's publication pass derives from a
source declaration — a site's projected pool, Physical Resource, or quota resource —
before deciding anything: a candidate with no listing is published, one matching an
existing listing refreshes or reopens it, and an open listing no candidate matches
closes. It is not a scheduling candidate, a Physical Resource considered for placement
of an admitted reservation, which is chosen after a deal and never becomes a listing.

### Identifiers

Fulfillment lifecycle identifiers are opaque UUIDv7 strings. They are not encoded composite keys and callers must not derive routing data from them.

| Identifier | Meaning |
|---|---|
| `capacity_reservation_id` | Admitted capacity and idempotency boundary for scheduling/begin fulfillment |
| `fulfillment_id` | Durable post-acceptance fulfillment aggregate |
| `settlement_resource_id` | Selected underlying supply resource |
| `provisioned_resource_id` | One provider-created output; one fulfillment may create several |
| `result_id` | One durable settlement/fulfillment result |
| `site_id` | Explicit authority/routing identity; never encoded into another ID |
| `pool_id` | Site-local operator slug for a pool; every durable or public reference keys on `(site_id, pool_id)`, never `pool_id` alone |

Accepted deal identity is the negotiation ID and exact Agreement. Mechanisms using the obligation runtime correlate through `obligation_ref` in `settlement_obligations`, with escrow and introduction references as `mechanism_ref`. Arkhai payments instead stores the mandate in `negotiation_threads.settlement_data` and derives its transaction ID from it; it creates no plan or obligation. Seller SettlementEvidence is negotiation-keyed and bound to the exact Agreement
digest, immutable established reference and versioned validated delivery facts.
VM physical progress and API-credit issuance progress have independent domain
records; bare-metal evidence and selected-site lifecycle remain separate.
Payment progress never occupies an `escrows` row. API-credit grants derive one
uniform fulfillment identity from negotiation ID, not mechanism or escrow UID.
Buyer recovery retains opaque references and exact accepted inputs, not
SettlementEvidence. Existing genuine escrow rows may be backfilled only where
persisted plans provide neutral obligation identity.

`fulfillment_uid` is a distinct, older identifier predating `fulfillment_id`: the on-chain settlement-claim identity a storefront's settlement mechanism (Alkahest today) issues for escrow arbitration. It is not part of the fulfillment-lifecycle UUIDv7 family above, is owned by the settlement mechanism rather than the fulfillment capability, and MUST NOT be confused with `fulfillment_id` — a storefront workflow row may legitimately carry both, for the same deal, meaning two different things.

`site_id` is owned at the storefront aggregation boundary and bound to a configured provisioning connection. Provisioning-local capacity persistence is already scoped by its database authority and does not duplicate that storefront-owned identity on every pool, resource, or reservation row. Counterparties cannot self-assert the routing identity used by the storefront.

Commercial agreement identity does not cross the generic provisioning boundary merely for correlation. Storefronts retain commercial context and translate it into fulfillment requirements. The capacity reservation is the generic physical-lifecycle identity.

## Major lifecycle flows

### Discovery and negotiation

The buyer discovers listings from a registry and drives signed synchronous request/response rounds against a storefront. Acceptance emits one Agreement with accepted terms, exact option and opaque selection parameters, canonical parties, explicit start, and domain provision terms. Relative starts resolve once at acceptance. Both parties retain exact response bytes rather than reconstructing the Agreement from the transcript. Seller policy evaluates listing data, captured side inputs, and the message history; protocol infrastructure does not reinterpret domain policy.

VM, bare-metal, and API-credit storefronts use that one kit lifecycle. Opening resolution
selects the storefront's configured domain contract and listing before the
runtime persists anything. Continuation resolution starts from the recorded
thread, re-establishes the exact listing and canonical buyer/seller binding,
then lets the selected domain validate its persisted terms before a policy or
acceptance effect can run. Domain policy remains the only component that
interprets the provision-term and proposal schemas.

Before every seller decision (opening and counter) and before any write of an
acceptance (buyer accept and administrative acceptance), the runtime checks
the listing against the declaration it was published from. Each domain
contributes the check. A domain whose listings derive from no declaration,
such as API credits, contributes none. The runtime applies the verdict after
the policy chain, so the chain's guards still refuse a malformed request for
its own reason first:

- a declared mismatch or an unavailable source rejects the round or refuses
  the acceptance;
- a source that cannot be verified is a retryable refusal;
- an exit is never checked, so a buyer can always leave.

The runtime records a thread's terminal `success` only after its agreed terms,
any hold, and its settlement plan are recorded, on every acceptance path.
Settlement reads only successful threads, so it never sees a partial
agreement. A thread is resumed only when its transcript ends with the seller's
counter and nothing agreed is recorded. A crash mid-acceptance therefore
leaves a thread that the buyer may exit and the negotiation watchdog abandons,
and that is never accepted again.

Normal buyer commands apply two separate constraint layers in fixed order: one filter-spec-typed resource query is pushed to the registry, then zero or more settlement clauses are evaluated locally against installed, enabled, compatible advertised options. Every comparison in one settlement clause must match the same option; repeated clauses are alternatives in command order. Explanation stops before negotiation and reports registry-owned predicates, local settlement rejections, and survivor counts without making a physical indexing claim.

Negotiation is a conversation of counter-offers over what capacity is being sold, not over which specific physical resource serves it. A buyer and seller negotiate pooled capacity ("4 GPUs", not "host `kvm-17`"); a counter-offer that changes the requested shape (fewer/more units, a different dimension mix) is a negotiation event. Today the effective terms are recorded with each seller quote and no capacity is held until the shape is final, so a reservation carries the agreed shape from its creation; a hold placed while the shape is still negotiated would express a shape change by superseding that reservation through `resize_reservation`, never by mutating an existing reservation or committed settlement assignment in place (see "Capacity reservation" below, and `openspec/specs/site-capacity/spec.md`, "Reservation supersede and the release guard"). Today's negotiation rounds exchange hard counters; the same model extends to richer forms (a buyer asking what shape a given price can buy, or what price a given shape costs) without changing this premise.

A listing is priced either flat or by its shape. A flat-priced listing's settlement clause states one rate for the whole listing, whatever its shape. A shape-priced listing states rates per capacity family — per GPU of a model, per vCPU, per GiB of memory or storage — in an asset; each settlement option's rate is the listing's own shape evaluated against those rates through the domain's aggregator, which lives in `kit/capability-pricing` and is exact for amounts beyond 64 bits. A family without a rate is not charged, and a listing that would be free in an asset is never published. The resolved rates are recorded on the storefront's listing record and published with the listing's asking rate in its registry listing's top-level `pricing` object, as `pricing.rate_structure`; the registry keeps them, with the seller's signed publication, without interpreting them, and its rate filters read only the asking rate (see `openspec/specs/registry-discovery/spec.md`, "The compute schema carries a listing's asking rate"). Whatever the mode, a seller negotiates from the rate of the settlement option or accepted escrow the buyer's proposal selects, in that option's own asset, and from its configured floor only when the selected option advertises no rate. See `openspec/specs/storefront-publication/spec.md`, "Shape-resolvable commercial rates", and `openspec/specs/negotiation-protocol/spec.md`, "The seller's reference amount is the selected option's rate".

A round may change what is sold. A round after the first may carry a revised capacity shape as `proposal.provision_terms`, in the domain's versioned provision envelope, which core and the negotiation runtime carry opaquely; the domain's codec decodes and validates it — for VM, a whole family-grouped shape its capability schema validates — and the effective terms are recorded with each seller quote, so continuation and acceptance resume the shape the seller last quoted without mutating the opening. On a shape-priced listing the negotiated scalar is a multiplier in basis points over the advertised rates, 10,000 being 1.0×, not an amount. The quote for a shape is the selected option's rate scaled by the ratio of the shape's composed price to the advertised shape's, then by the multiplier, computed exactly and rounded up once, so a concession stays comparable when the shape changes and the seller's floor is one bound for every shape. Flat-priced and hidden-reserve listings negotiate an absolute amount, and a flat-priced listing, which prices only its own shape, is shape-fixed. The storefront records the scalar as the negotiation's `negotiated_scalar`; the Agreement, its mandate, and settlement carry only the derived payment. The core buyer accepts an optional, schema-opaque amount codec that converts its monetary price bounds to the domain's scalar and the accepted scalar back to a payment, so its outcome stays monetary; the VM buyer supplies the listing-aware codec, anchored on the shape it opens with. Before pricing a requested shape the VM seller resolves the shape's policy, checks admissibility, caps the shape at the advertised quantities in place of the authoritative feasibility check it does not yet compose, and compares its categorical commitments, each refusal distinct; it prices and pins the negotiation from the rate structure it last published successfully, which is what the buyer read at the registry. The agreed shape, not the listing's, is what the settlement order, the capacity claim, and the committed reservation carry. See `openspec/specs/negotiation-protocol/spec.md`, "Rate-multiplier negotiation", "A round may revise the capacity shape" and "Seller feasibility precedes pricing", the [negotiation protocol architecture](../../openspec/specs/negotiation-protocol/architecture.md#negotiating-a-shape), and `openspec/specs/vm-storefront-fulfillment/spec.md`, "The agreed shape is reserved".

A compute option states how it is billed and how it may end, and its product class is read from those terms, never stored: an option billed once is reserved, one billed per period whose lifecycle grants only the payer a stop is on-demand, and one granting the payee a stop as well is spot. One listing over one capacity identity may offer several such options, each at its own price. A recurring deal's horizon is the Agreement's `duration_seconds`, resolved at acceptance from the buyer's request or the earlier of the listing's two capacity bounds, `max_duration_seconds` and `available_until_utc`, so the option carries no term of its own and keeps one ID from the registry to the Agreement. `Agreement.amount` stays the accepted money — a total for a reserved deal, one period's price for a recurring one — and every consumer that spends, caps, displays, recovers or confirms it reads it through core's `agreed_price`, which labels it `total` or `per_period` through a billing projection the selected mechanism owns; core parses no mechanism's period. On a multiplier-priced listing the seller-signed acceptance pins the multiplier and the digest of the publication's `pricing.rate_structure`, the digest the opening already pinned. See `openspec/specs/negotiation-protocol/spec.md`, "Agreed compute prices carry their unit", "Acceptance pins the published rate identity" and "The horizon is the Agreement's, and the option is unchanged by it", and `openspec/specs/storefront-publication/spec.md`, "Compute product classes are derived options".

Physical resource identity (`resource_id`, `host_id`, and equivalent identifiers) is an optional pinning/telemetry pathway, not the unit buyers and sellers negotiate over. It is deliberately not exposed across the capacity-reservation boundary (`openspec/specs/site-capacity/spec.md`'s opaque-reservation requirement) for exactly this reason: the storefront and buyer should not need to know or care which physical resource ultimately serves a deal in the ordinary case. Code that makes ordinary fulfillment depend on a physical resource identity being present is very likely encoding the wrong unit of negotiation.

```text
registry listing
    ↓
buyer opening message
    ↓
signed synchronous rounds
    ↓
seller acceptance
    ↓
exact Agreement bytes + opaque settlement_data
```

### Settlement servicing

The selected settlement stage consumes the exact Agreement and produces its own evidence. Alkahest uses plans, obligations, condition checks, collection, and expiry/reclaim through the shared settlement-runtime journal and its own client. Contact exchange may fuse settlement and delivery. A charge-first stage does not implement a conditional-escrow API. When the shared servicing worker reports an obligation ready or ended, the domain resolves the continuation from the seller entry the accepted Agreement selected; each entry declares its own servicing or declines it, so the worker's hooks hold no mechanism switch.

`arkhai.payments.v1` is a stateless peer of Alkahest in VM, bare-metal, and API-credit compositions. Shared registration, typed configuration, and owner-scoped client provision live in `kit/arkhai-payments`'s `settlement_config.py`. Seller acceptance returns the derived mandate in opaque `settlement_data`, persisted next to exact `agreement_bytes` in `negotiation_threads`. Buyer `payer_account` travels in selection params and Agreement `settlement_params`, separately from marketplace identity.

The kit defines `deal = sha256(JCS(agreement))` and transaction ID `sha256(JCS(mandate))`. Hold intervals round up and approval expiry rounds down without rewriting fractional Agreement timestamps. The buyer validates/approves the mandate and polls that ID; its seller settle call carries only the negotiation ID. The seller loads accepted state, polls the same transaction, and verifies the signed receipt against the mandate before provisioning or issuing. Pending is retryable, completed delivery is idempotent, and nonterminal domain progress is re-driven. `make_settle_hook` dispatches the exact accepted outcome through the injected buyer-role table using the selected option's `settlement.schema`. Missing entries fail before effects; an escrow helper is reachable only from an explicitly bound entry.

The payments service owns ledger, fees, hold release/extensions and cash providers;
the independent Agreement-named dispute authority owns cases, rulings and remedies. The kit has no servicing daemon, ledger, plan, or obligation; refund calls `reverse`. Domain source evidence is the seller's verified delivery gate, distinct from
mutable delivery journals and private results. Compute payment buyers send canonical
`commit`; API credits retains settle. One payments transaction adapter serves every
mandate by composition: shared verified reads, descriptor recording and refusal
classification, `once` behaviour (reverse, extend, observations) for every deal, and
rate behaviour (start, stop, notice, rate observations and pure delivery-phase
authorization) composed in when the mandate has a time-rate part, whose
`partialPeriod` terms let the payment authority price the period in progress
([settlement servicing, "Charge-first payment settlement"](../../openspec/specs/settlement-servicing/architecture.md#charge-first-payment-settlement)).
Every monetary rate operation is recorded through the caller's operation store before
it is sent. Both compute storefronts deliver and service a rate deal as they do a
once-only one: end service asks the deal's payment adapter for every delivery phase,
whatever its parts. A rate adapter reads a fresh signed snapshot each time, so its
answer can change while the deal's admission revision stands still; the first `allow`
or `refuse` journaled for a phase at a revision stands, and a changed one is returned pending and
journals nothing, so it can only hold a phase back until the watch records an end and
the revision moves. Every payment stop the watch records is classified by the compute
family's `classify_payment_stop` in `arkhai_compute.end_classification`, which both
storefronts' watches pass: an entitled party's stop is an entitled stop, the dispute
authority's is a ruling, and a `terms` stop is the term end when it takes effect at or
after the Agreement's end and exhaustion before it. The servicing declaration decides
which rate options are offered and accepted, not whether a materialized deal is
serviced
([storefront publication, "The servicing declaration and its three doors"](../../openspec/specs/storefront-publication/architecture.md#the-servicing-declaration-and-its-three-doors)).
Shared lifecycle servicing retains independent payment/dispute
cursors, current refresh outcomes and exact signed records. End service journals
the earliest attributed request plus required filing/classification atomically and
orders delivery admission through caller-session revision/CAS. It terminates due
ends, truncates future ones at second precision, and does not compute money.
Seller exceptional ends file with the dispute authority independently of physical
teardown; voluntary refunds remain payment reverses. Both parties keep exact
acceptance/peer/authority/site evidence under the frozen dispute window; production
storefronts currently have no prune trigger. Recovery resolves the same
Agreement-selected stage and revalidates its source before protected effects.
Common physical convergence and credit issuance read normalized facts only;
attestation, claim binding, refunds and compensation return to the selected
continuation. A journaled Alkahest materialization is adoption history, not
current authority: recovery also checks active lifecycle and chain evidence.
These records are not financial authority.

```text
Alkahest: Agreement → SettlementPlan → active obligations → Receipt
                         ├─ condition checks
                         ├─ claims / collection
                         ├─ heartbeats
                         └─ expiry / reclaim
```

### Capacity reservation

Negotiation-time availability is advisory. Authoritative reservation occurs at a site authority
([`adversarial-design.md`, "A copy of another party's rule only avoids a refusal"](../guidance/engineering/adversarial-design.md#a-copy-of-another-partys-rule-only-avoids-a-refusal)).

1. The storefront reads snapshots for listing and policy decisions.
2. Accepted terms create a TTL soft hold where required.
3. Settlement commits the deal's hold, or reserves and commits a settlement placement, for the Agreement's window before physical execution.
4. Fulfillment runs against the committed reservation.
5. Lease expiry or early termination invokes physical teardown before capacity release.

A reserve may carry a placement key in its deal reference, `<negotiation_id>:<placement>`, naming the deal and the purpose of the placement (`hold` or `settlement`). The site treats it as an idempotency key beside `escrow_uid`: an exact replay returns the recorded reservation in whatever state it has reached, and a replay that changes the request is refused with nothing written ([`adversarial-design.md`, "A retry is the same request"](../guidance/engineering/adversarial-design.md#a-retry-is-the-same-request)). The site judges a replay against the request it recorded at admission rather than the row, since commit and truncation move the row's window. A storefront whose reserve acknowledgement is lost therefore finds the same reservation rather than leaving an orphan, and a lapsed hold is replaced under a different placement.

A site also records a delivered lease's activation: once, from its own clock, addressed by the reservation identity alone, the instant the lease began running ([`adversarial-design.md`, "A decision about time is made on its authority's clock"](../guidance/engineering/adversarial-design.md#a-decision-about-time-is-made-on-its-authoritys-clock)). Activation is a fact of the lease's lifecycle that the site records, not delivery evidence: the deal lifecycle judges delivery from the storefront's own records, and a lease with no recorded activation, including one older than the record, says nothing about whether it was delivered. It changes neither the lease's window nor admission. The compute delivery path calls it through the storefront's guarded capacity path once the fulfillment is ready and before billing starts, so every lease delivered on that path records its activation; a lease delivered earlier records none. See the [site-capacity architecture](../../openspec/specs/site-capacity/architecture.md#reservation-lifecycle).

A reservation whose negotiated shape changes is superseded, never mutated: `CapacityLedgerService.resize_reservation` atomically releases the old reservation and admits a new one under a new `capacity_reservation_id`, so the reservation's committed dimensions always reflect the shape actually being negotiated. Scheduling (see "Fulfillment" below) MAY further narrow within a reservation's bound for a placement or pricing check against a candidate shape; a scheduling narrower than the reservation reports back exactly what it scheduled, not the reservation's original shape, since that is what gets provisioned if accepted (`openspec/specs/site-capacity/spec.md`'s committed-dimensions-through-scheduling requirement). `resize_reservation` has no negotiation-side caller, because no storefront holds capacity before a negotiation's shape is final: an acceptance hold, where configured, claims the agreed shape, and otherwise the claim built at settlement from the agreed shape is reserved fresh, so there is nothing to resize. A hold placed while the shape is still negotiated would be its first caller.

#### Layered placement ownership

Which physical resource ultimately serves a deal is decided up to three separate times, by two different processes, and these decisions must not be conflated:

| Decision | Owned by | When | Mechanism |
|---|---|---|---|
| Which pool/resource a listing represents | Storefront | Publish time | Baked into the listing's `listing_resource` at creation |
| Which site to route a reserve/probe call to | Storefront (`AggregateCapacityClient`) | Reserve/negotiate time | `fill_first`/`most_available` ranking policies over a live per-request snapshot |
| Which concrete host within that pool fulfills the reservation | Provisioning service (`PhysicalSettlementScheduler`) | Schedule time | Deterministic round-robin (or a replaceable fairness policy) |

The second layer stays storefront-owned rather than moving into the provisioning service alongside the third: pooling/placement ranking is a commercial judgment a seller makes about their own sites, not a physical-fulfillment concern, so it lives in the storefront process. The second and third layers pick among fundamentally different things — sites versus hosts within one already-chosen site — and are correctly separated by process boundary, not merely by convention.

The second layer's ranking policies (`fill_first`/`most_available`) read a live, per-request capacity snapshot, never a storefront's own advisory `CapacityProjection` cache — that cache is explicitly allowed to go stale for display/listing purposes, and routing a real reservation attempt through it would turn a display cache into a load-bearing admission input, defeating the reason it's allowed to be stale. The ranking policies' own claim-matching is deliberately a *coarse, best-effort hint*, not shared code with the enforcement-level predicates `kit/site` and fulfillment scheduling use: a wrong ranking costs one extra round-trip when the aggregator falls through to the next site, not an incorrect admission, so the two matchers are allowed to diverge in a way an actual eligibility gate never could.

### Fulfillment

```text
Capacity Reservation
        ↓
PhysicalSettlementRequest
        ↓
PhysicalSettlementScheduler.schedule_resource(...)
        ↓
Capacity Settlement Assignment / SettlementResource
        ↓
FulfillmentProvider.create(...)
        ↓
Provider result + zero or more Provisioned Resources
        ↓
status / teardown / durable results
```

VM and bare-metal payment delivery requires a matching signed receipt before any protected physical effect. Accepted selected-site bindings govern fulfillment and recovery; VM's local provisioning progress under the negotiation ID is not a chain escrow or obligation. API-credit payment similarly gates idempotent authority-owned issuance and private credential delivery.

Both compute domains enter delivery through core's `fulfill_domain` hook, which runs the compute delivery path. Its order is fixed: commit the Agreement's window, wait for the Agreement start, dispatch with the dispatch recorded before `begin_fulfillment`, poll to ready evidence, activate the lease at the site, start billing through end service with the activation as evidence, then record the deal available, with no buyer read, and run the domain's continuation. End service authorizes or admits each protected step, so a due end stops delivery before the next effect, and an undelivered deal is handed to end service's end operation with classified evidence. Each step is recovered without a second resource. See the [compute delivery specification](../../openspec/specs/compute-delivery/spec.md).

Scheduling and provider execution are separate. The scheduler selects and binds a resource. The provider may validate the selected resource but must not choose a substitute. Retries for the same reservation and equivalent request return the existing assignment or operation result; conflicting retries are rejected.

Provider-specific dictionaries crossing domain or persistence boundaries use a versioned envelope (`market_core.VersionedEnvelope`) with a non-empty `kind`, positive `schema_version`, and typed or explicitly validated payload. Readers reject unknown `(kind, schema_version)` pairs rather than guessing.

The current round-robin scheduling policy is deterministic for the same candidate order and state. Multidimensional fit checks every requested dimension; a candidate missing a requested dimension has zero availability for that dimension.

### Fulfillment status and results

A caller observes fulfillment progress by pulling `GET /fulfillment/{fulfillment_id}/status` and `GET /fulfillment/{fulfillment_id}/result` from the durable aggregate. Neither intended-end reports nor capacity-released callbacks carry those results. `status` is a plain read with no provider call. `result` returns a provider-neutral `fulfillment.result.v1` envelope; for a fulfillment in `active` state it also performs an uncached credential fetch against the provider outside any open database transaction, so the fulfillment aggregate never holds credentials; the job-backed provider that VM and bare metal share reads them from the job authority, which stores what the create job's executor reported. A live credential-fetch failure on an otherwise-healthy `active` fulfillment is its own stable error category (`credential_fetch_failed`), distinct from a create/status/teardown failure.

Neither compute storefront stores a credential. A buyer's credential read — VM's `settle` and `settle-status`, bare metal's `access` — goes through the compute delivery path's access check, which requires the deal available, its start reached and end service's admission, fetches the `result` outside any transaction, and rechecks admission before the response is signed, discarding what it fetched if an end won. A storefront records only how to reach a delivery, never the secret that admits a client to it.

Provisioning does not push fulfillment results. Intended-end reports and capacity-return callbacks are independent facts, not a replacement for status/result reads. The durable persistence this section describes does not depend on the delivery transport; a pushed notification would change only how a caller learns that state changed.

### Release

Physical release is proof-driven and split across two cooperating state machines with distinct retry ownership. Lease lifecycle (site/provisioning-lease layer) owns `releasing`/`released` and the final capacity-return decision; it never dispatches a second teardown operation itself. Fulfillment convergence (see "Recovery workers" below) owns dispatch, requeue, and recovery of the teardown states themselves (`teardown_dispatch_pending` → `tearing_down` → `torn_down`/`teardown_failed`). Lease-side retry re-observes the same fulfillment aggregate by its durable `fulfillment_id` rather than resubmitting a teardown.

Every offering mode releases through the fulfillment aggregate. A lease delivers nothing; fulfillment does, and the aggregate already knows its provider through the pool. So the lease lifecycle is mode-agnostic, and one provider-neutral release executor and status port in `compute_provisioning.release` serve every mode. Release follows the state of the reservation's aggregate:

| Aggregate | Release |
|---|---|
| `active`, or teardown already begun | Begin or adopt teardown; the lease is `releasing` with the fulfillment as its handle |
| `torn_down` | Free the capacity directly |
| Absent, `assigned`, or `abandoned`, when provenance proves nothing was dispatched | Free the capacity directly, abandoning an `assigned` aggregate on the way |
| `dispatch_pending` or `dispatching` | Wait for the create to settle, then follow the new state |
| `failed` and compensable: a dispatched create its provider reported failed, whose job metadata names its create job | Begin a compensating teardown, the domain's ordinary teardown, marked `create_compensation`; the lease is `releasing`, and capacity returns only at `torn_down` |
| `failed` otherwise, or undelivered without that proof | `release_failed`, for an operator to verify and force-release |

The proof that nothing was dispatched is that the reservation records no create handle and no job is bound to it.

Whether a `failed` aggregate is compensable is one predicate, `compute_provisioning.release.compensable`, which the release decision, the status port, and the teardown port all ask, so compute provisioning alone interprets its own failure reasons and job metadata. The fulfillment kit owns the edge from `failed` and the marker, and keeps provider metadata opaque. A compensation that cannot be prepared — its create job missing, or its metadata naming another host or target — is refused, and the lease records `release_failed` with `compensation_refused` under its release handle. A compensated aggregate is one whose `failure_reason` is `create_compensation`; convergence keeps that reason through a teardown failure.

A requeued teardown re-observes its latest job rather than running it again, unless that job's record proves its execution never started: the job engine records `execution_started_at` immediately before an executor starts anything that can act on the host, and `finished_at` on every terminal status, and a failed, uncancelled job recording a finish but no start and no handle was refused before anything acted on its host. Such a teardown, compensating or not, is run again under a new job, `"{reservation}:teardown:rerun-{n}"`, spaced by the job retry policy from the previous job's finish, up to `teardown_rerun_limit` reruns. One predicate, `compute_provisioning.teardown_rerun`, decides it for dispatch and for the status port, which reads a `teardown_failed` aggregate with a rerun pending as still tearing down, so the lease stays `releasing`; `release_failed` then means only that an operator must act. The lease watchdog's grace (`lease_watchdog_grace_period_seconds`, 3600 seconds by default), timed from entering `releasing`, is the backstop that sends any lease still `releasing` to `release_failed` with `teardown_timeout`. See [physical provisioning](../../openspec/specs/physical-provisioning/architecture.md#proof-driven-release) and [fulfillment](../../openspec/specs/fulfillment/architecture.md#durable-persistence-and-recovery).

Capacity is freed only behind a release guard. `kit/site`'s ledger consults a `CapacityReleaseGuard` inside every transaction that reclaims capacity: a release, a lapsed TTL hold, and a resize's supersede step. A refused reclaim changes nothing. The site cannot see what was delivered, so the guard is supplied by the provisioning composition. That guard, `FulfillmentReleaseGuard`, permits a `torn_down` aggregate, or an undelivered one whose provenance proof holds. Capacity therefore never returns to scheduling, whoever asks, until teardown is proven, nothing was dispatched, or an operator explicitly force-releases after external verification. The audit state distinguishes forced release from proven teardown.

End service retains source/actor/cause/evidence even before a lease exists. Both
compute buyers' canonical `end` verb (`market end`, `market bare-metal end`) uses
receipt-time surrender through the canonical client for a once-only deal, inventing
no payment stop or once refund; for a rate deal it is the buyer's own stop at the
payment authority, then a hint, with service kept through any priced notice. A spot
seller's `deals preempt` sends its notice as one stop the payment authority holds
pending, and administrator interruption classifies preemption and failure in the
shared seller half
([deal-lifecycle, "Seller notice and administrator interruption"](../../openspec/specs/deal-lifecycle/architecture.md#seller-notice-and-administrator-interruption)). A signed site end is retained
and returned verbatim, not reinterpreted as capacity return. Due ends terminate
immediately; future ends truncate the immutable lease horizon. Storefront teardown goes through lease termination. A storefront never frees a delivered reservation's capacity itself. Buyer teardown at the bare-metal storefront terminates the lease at the reservation's site, which is the release path expiry takes. A repeated teardown finds the same `releasing` or `released` lease. The storefront marks its own lifecycle released only on the site's capacity-released callback.

The lease-end report and the capacity-released callback are consumers of the provisioning service's eventing system ([Events](#events)). The ledger records `site.lease_ended` with every `lease_ended` record, in the ending transaction, and that kind's record-time hook signs the report under `arkhai.site.lease-ended.v1` and writes it to `lease_end_reports` in the same transaction. The signed report is domain evidence, not delivery state: it is kept under its own retention, every report by default, and while its event is kept, and the authenticated lease read serves it whether or not it was pushed. The `lease-end-reports` consumer sends the stored bytes to the configured storefront peer's destination, retrying without limit. A peer answering 404, 405, 501 or "unsupported" parks its destination until an administrator resumes it; a peer configured beside or in place of another starts at the latest committed event; and the replaced peer's destination is retired, its undelivered reports handed to the finally sink, never redirected. Every release that frees capacity records `site.capacity_released` in its own transaction, marked `lease_lifecycle` when the lease lifecycle made it through the site authority port. The `capacity-released` consumer calls the storefront back for those releases alone, under a request identity derived from the release, until the storefront acknowledges it. A signed 409 whose body code is `request_in_progress`, the storefront's first attempt at the callback still holding its lease, refuses nothing: the callback stays pending and is retried under the same request identity. Any other answer of 400, 404 or 409 is a refusal, and the callback is abandoned to the finally sink and holds back no later one; while no storefront URL is configured a callback waits for one. A lease command — terminate, retry-release, force-release — and a lease-watchdog cycle that made a transition run both consumers' cycles once, after the transition commits, so a report or callback leaves within the request or cycle that recorded it; a delivery that fails there is retried by `EventDeliveryWorker` alone. See [physical provisioning, "Lease-end report delivery"](../../openspec/specs/physical-provisioning/architecture.md#lease-end-report-delivery).

`begin_fulfillment_teardown(fulfillment_id)` is the whole-fulfillment teardown entrypoint: it resolves the aggregate, reuses an already-prepared teardown operation when present (as legacy-backfilled rows carry) or prepares one via the provider when a native row reaches teardown for the first time, then hands off to convergence for dispatch — it never dispatches to the provider inline.

## Deployment topology

### Local development

Compose is organized by market domain and includes the shared development chain. There is no required long-running buyer service. The bare-metal seller uses its dedicated image, its own writable storefront database, durable reservation-to-site route map, a separately injected seller signer, and its configuration in mounted files: the operator's `storefront.toml`, which binds each site to its URL and service peer, and the Secret overlay `storefront.secrets.toml`, as every storefront reads them. VM and bare-metal storefront services are independently selectable, each beside a provisioning service of its own and with its own writable storefront database. The root compose file combines domain stacks for full end-to-end work. On a local Kubernetes cluster, `make -C helm deploy-local` installs the umbrella as one release, and `make helm-topology-up` installs the two-release topology described below.

How the stacks are composed is [`DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack composition"](DEPLOYMENT_AND_CONFIG.md#per-domain-stack-composition); how they take their configuration and secrets is [`compose-stacks.md`](../guidance/repository/compose-stacks.md) and [`service-configuration.md`](../guidance/repository/service-configuration.md).

### Production and staging

The deployment surfaces support independently selectable registries, VM and bare-metal storefront services, compute provisioning, and optional development/test components. The umbrella chart uses the schema-opaque registry subchart for its default compute registry and may enable a second aliased API-credits registry. Each registry has its own schema path, authority signer Secret, descriptor, Service, and retained PVC. `helm/charts/bare-metal-storefront` installs the dedicated one-domain storefront service with its own Kubernetes Service, persistence boundary, health probes, external signer Secret, and its configuration passed through as public `config` with an optional existing Secret overlay; its sites, their service peers, and its public URL are public configuration. The umbrella/shared-shell chart may instead select installed domain contributions. Disabling one service creates no wait or reference from another.

The supported topology is several storefronts per registry, each storefront in its own release of the umbrella with its own provisioning service, publishing to one release's registry. A provisioning service trusts one storefront principal and calls back one storefront, so several storefronts per site is not supported yet, and the umbrella refuses a release that runs both compute storefronts on its own provisioning service. Several sites per storefront are handled in code, by each storefront's per-site projection state, per-site trust and exact-site routing, and proven at integration level; no deployment or lane runs that topology. Locally, release 1 is `deploy-local`'s umbrella (registry, Bob's VM storefront, provisioning, and the development chain) and release 2 is the same chart with `helm/bare-metal-release-values.yaml` layered: the bare-metal storefront and its own provisioning service, on release 1's registry and chain. See [`DEPLOYMENT_AND_CONFIG.md`](DEPLOYMENT_AND_CONFIG.md#release-topology).

Configuration resolution, ConfigMap/Secret mounting, stateful-service persistence strategy, and migration-at-startup conventions are this repository's application of the engineering guidance ([`configuration.md`](../guidance/engineering/configuration.md), [`kubernetes.md`](../guidance/engineering/kubernetes.md), [`deployment.md`](../guidance/engineering/deployment.md), [`migrations.md`](../guidance/engineering/migrations.md)), stated in [`service-configuration.md`](../guidance/repository/service-configuration.md), [`helm-charts.md`](../guidance/repository/helm-charts.md), [`service-databases.md`](../guidance/repository/service-databases.md), and [`migrations-at-startup.md`](../guidance/repository/migrations-at-startup.md), described in [`docs/development/DEPLOYMENT_AND_CONFIG.md`](DEPLOYMENT_AND_CONFIG.md), and required by [the deployment and state specification](../../openspec/specs/deployment-state/spec.md).

### Operators

Sites and storefronts are currently deployed and operated by one business, which
upgrades them together. Accordingly, a storefront calling an operation its site
does not yet offer is not a supported deployment, and no compatibility path is
kept for it: a caller that cannot complete the operation has not completed it, and
nothing treats the outcome as if it had. Authority boundaries are still drawn as if the two were
independent parties, because that is what decides where each rule belongs. What a
single operator does not yet need is upgrade-order guidance between independently
operated sites and storefronts — for example, a site writing a declaration that a
storefront release cannot yet read. Designs record where such ordering would matter,
to be revisited once operators are no longer all known, at the first major release.
How packages are versioned until then is
[`package-versions.md`](../guidance/repository/package-versions.md#before-100), and
migration and backwards compatibility are engineered only for what has been deployed
([`package-versions.md`, "Compatibility is owed to what a release has shipped"](../guidance/repository/package-versions.md#compatibility-is-owed-to-what-a-release-has-shipped)).

## Build, packaging, and initialization

Internal Python packages are consumed as built artifacts ([`packaging.md`, "Internal packages are consumed as built artifacts"](../guidance/engineering/packaging.md#internal-packages-are-consumed-as-built-artifacts)): wheels in the repository `.dist` directory, which each environment, image, and lock refreshes explicitly, the set derived from the project's lock:

```text
make dist                      build every internal wheel
        ↓
make reinit (in the project)   sync, upgrading and reinstalling the lock's internal packages
        ↓
run focused tests
        ↓
image build                    install the committed lock unchanged, same internal packages
```

One root `.python-version` fixes the interpreter for every environment and image. Docker builds copy `.dist` from the build context into builder stages; runtime stages receive only the finished environment. The rules of the mechanics — [`wheelhouse.md`](../guidance/repository/wheelhouse.md), [`python-version.md`](../guidance/repository/python-version.md), [`project-environments.md`](../guidance/repository/project-environments.md), [`locks.md`](../guidance/repository/locks.md), [`images.md`](../guidance/repository/images.md) — and the `make check-packaging` checks that enforce them, [`packaging-checks.md`](../guidance/repository/packaging-checks.md), are the repository's guidance.

The aggregate Make targets, `make test` among them, run as [`test-targets.md`](../guidance/repository/test-targets.md) says.

Nothing reaches a public channel except bytes a deployment validated. A public version is permanent, and only the deployment knows which bytes passed, so continuous integration builds and tests and publishes nothing, and no workflow holds a credential that could. A marketplace release is a default-branch commit loaded under its revision as a release candidate, validated and promoted by the deployment, recorded last by a bill of materials committed on its release branch, and only then published. One declaration, `manifests/release-components.json`, says what a release comprises. Every identity a release record holds is a content identity — a wheel's SHA-256, an image's manifest digest, the chart's content digest, the binary's SHA-256 — because development tags, revision tags and a registry's contents are rewritten as developers and operators iterate and guarantee nothing. One program has one name: the release's `market` binary freezes the same entry point, with the same buyer domains, as the `market` PyPI installs. What a release comprises and how it is recorded is [`published-packages.md`](../guidance/repository/published-packages.md), the owner's procedure [the release handbook](../release-handbook.md), and the [deployment and state specification](../../openspec/specs/deployment-state/spec.md) its requirements.

### The bill of materials

The deployment builds each release's bill of materials and owns its format, since only
it knows which digests passed. This repository commits it at the cut as
`manifests/release-bom.cdx.json` and reads layout 1 of it (`scripts/release_bom.py`):

- CycloneDX 1.6, with no serial number, timestamp or tools entry, so the document's
  identity is the SHA-256 of its bytes;
- its subject, `marketplace`, carries the release semver, the public vcs link, and the
  properties `arkhai:bom-layout` = `1` and `arkhai:source-revision`, the full commit
  every component was built from;
- each component has bom-ref `<kind>/<name>`: a wheel its version and SHA-256, an image
  its manifest digest, the chart its version and `arkhai:content-digest`, the binary
  its SHA-256 and `arkhai:platform` = `linux/amd64`, and a declared npm package its
  version and the SHA-512 of its tarball;
- no registry host, project or path appears anywhere, purls included.

A product version is distinct from a distribution version. Wheels and the chart keep
the versions they were built with; images and the binary have no version of their own.
The release semver appears once, on the subject. The record holds content identities
only, which is why `AGENTS.md`'s exceptions admit it to the public repository.

### Accepted representations and application views

What a service accepts of a stored representation, and what a cutover counts as live, is [`accepted-representations.md`](../guidance/repository/accepted-representations.md).

Each stateful service's migration chain begins at a supported baseline and
declares its floor release. A database is either built by that chain from empty, or
adopted as one its floor release ran on, whatever earlier releases recorded in it. An
older database is refused, to be upgraded through the floor release once confirmed
as the service's. A database the chain did not build is refused as not the
service's. No refusal directs a fresh database in place of one that can upgrade
([`DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup"](DEPLOYMENT_AND_CONFIG.md#migrations-at-startup)).
VM/bare-metal seller evidence/delivery and API-credit evidence/grant schemas reach
the current release only through their chains; startup rejects drift instead of
silently copying/adopting old payment rows. Their
capability architecture companions define quiesce, ownership and bootstrap
boundaries.

See the [deployment and state specification](../../openspec/specs/deployment-state/spec.md).

### The change workflow

This repository's changes are worked through the change workflow, an external tool it
names only as its distribution, `arkhai-change-workflow`, as it names any tool it
installs. One version of the workflow is installed per machine, and the committed
configuration, [`.agents/workflow.toml`](../../.agents/workflow.toml), declares the
versions this repository accepts in `[workflow] version`; the installed command refuses
outside that range. What a developer may set differently — the pointer to this
repository's engineering guidance and the models each step runs — sits in each
checkout's gitignored local configuration, written from
[`.agents/workflow.local.template.toml`](../../.agents/workflow.local.template.toml).

The workflow is how this repository is changed, not part of how it is validated: a
machine without it builds, tests, and releases the repository. Continuous integration
installs no workflow and no suite needs it. The `Makefile` includes the workflow's
make fragment only where `change-workflow` is on the path, so its own build, test, and
release targets work without it, and only the checks the workflow's steps run reach
its command.

This repository keeps no test of its configuration or wiring of the workflow. The
workflow verifies what it requires of every adopter, and the engine checks both
configuration files whenever it reads them; this repository's statement of how it
provides each role the workflow leaves to a repository is held complete by review when
a change edits the range, the configuration, the statement, or a make target the
statement names. That statement, and the rest of how this repository runs the
workflow, are the [`market-change-workflow`](../../openspec/specs/market-change-workflow/README.md)
capability ([specification](../../openspec/specs/market-change-workflow/spec.md)).

## Recovery workers

The compute provisioner runs four independent timer-driven workers, composed once at startup alongside the request-serving app, each owning a distinct slice of durable recovery:

| Worker | Owns |
|---|---|
| `CapacityReservationWatchdog` | Expiring stale/unconfirmed capacity holds |
| `FulfillmentConvergenceWatchdog` | Create and teardown dispatch/status convergence for the fulfillment aggregate (see "Fulfillment" and "Release" above) |
| `LeaseWatchdog` | Lease expiry detection that triggers release |
| `EventDeliveryWorker` | Every consumer's cycle of the service's eventing system — the operator sinks, the lease-end reports and the capacity-released callbacks — then pruning by the configured retention (see "Events" above) |

`LeaseWatchdog` drains nothing and retries no delivery. A lease command or watchdog cycle that made a transition asks for the two storefront consumers' cycles once, after the transition commits, and every retry is `EventDeliveryWorker`'s. A consumer's cycles run one at a time, so a cycle asked for while one runs waits for it and then reads what committed before it, never waiting on another consumer's deliveries or on pruning. The worker's timer runs a cycle every `[Events] delivery_interval_seconds`, and the worker has pause, resume and run-cycle controls at `/api/v1/system/event-delivery/*`; a pause holds the timer, not a cycle a lease command asks for.

`FulfillmentConvergenceWatchdog` runs four handler passes each cycle — create-submission recovery, create-status convergence, teardown-submission recovery, teardown-status convergence — plus a `teardown_failed` requeue step, sharing one timer rather than one watchdog per pass. Each pass claims eligible rows durably (a short transaction reserving the row with a lease and worker identity), performs any provider call entirely outside a database transaction, and applies the outcome in a second short transaction only if the claim is still owned — a claim whose lease lapsed before the provider call returns is silently superseded, not double-applied. No attempt-count ceiling exists anywhere in this recovery path; a fresh worker instance resumes purely from durable claim state after a restart. A row's attempt count is its run of consecutive unproductive claims: exponential backoff and jitter space attempts that fail, an applied outcome or a provider answering "still pending" starts the count again, and a healthy pending poll keeps its claim only for the initial interval, so a fast operation is observed on the next cycle rather than after a backoff it never earned. Every reset happens under the claim's owner, so a worker whose lease lapsed changes nothing.

## Operator lifecycle controls

Long-running lifecycle workers follow [`implementation.md`, "Operator lifecycle controls"](../guidance/engineering/implementation.md#operator-lifecycle-controls).

Each storefront process holds its timer loops with one loop controller from `kit/storefront`. Every loop registers with it, bound to the step that runs one cycle, in one of two forms: a timer loop, whose timer the controller runs over that step, or a fan-out, whose task a composed kit runtime owns and which runs independent cycles in declared children, as the per-site capacity-event pollers are; a fan-out's children are declared when it registers, so status lists them before their first cycle. Starting the registered loops is the only way a loop's task starts. The controller's `run_cycle` is the one place a cycle runs: it holds that loop's lock, so a timer cycle and an operator's step never run together, and records each cycle's outcome — when it finished, whether it completed, and for a failure its stage and error, an error's message only when it is one of the storefront's own disclosed errors. A fan-out serializes each child's cycle under the child's own lock instead and records it through a recorder the controller issues to declared children only. System status reports each loop's state and last outcome as `lifecycle`. The pause route holds every loop at a cycle boundary without cancelling it and each `run-cycle` route runs exactly the operation the loop's timer runs. A loop gates on entry and immediately before its work, and waits between cycles through the controller, which returns on a pause request, so a pause is observed within its bounded wait whatever the interval; a loop's reported state comes from what it has acknowledged at its gate. Kits below `kit/storefront` take the gate and wait as injected callables. Each storefront binds the controller's framework-free route service behind its own administrator authentication.

Both compute storefronts register the same four servicing loops under the same names, each running one job:

| Loop | Job |
|---|---|
| `deal-servicing` | One page of the kit servicing cycle, `ServicingCycle` in `kit/deal-servicing`: respondent discovery once per dispute authority on the page, then each deal's steps in one fixed order — the authorities read, the domain's recovery steps, the physical end, local reconciliation, site-report correction, filing dispatch, and the physical end again — each in its own error handler, so a failed step skips none after it. The page position is kit-owned state, so a restarted storefront resumes from it |
| `delivery-recovery` | The re-drive of unfinished deliveries through one routine, `recover_deliveries` in `domains/compute/delivery`, over each domain's listing of unfinished deliveries, its own serialization, and its settlement stage's re-check of the deal's evidence |
| `payment-reconciliation` | The advance of accepted payment deals their buyer has not settled |
| `settlement-servicing` | The settlement worker alone |

An operator who holds every loop and steps `deal-servicing` therefore runs one servicing cycle and re-drives no delivery. Each loop's interval is its own configuration key ([storefront publication configuration, "The settlement servicing interval"](../../openspec/specs/storefront-publication/configuration.md#the-settlement-servicing-interval)). See [market composition](../../openspec/specs/market-composition/spec.md), "Both compute storefronts run one loop layout".

A storefront composing contact exchange also registers introduction custody's two workers as loops, `introduction_retention` and `introduction_rekey`, stepped and previewed through the routes `introduction-retention` and `introduction-rekey`: the retention sweep, `IntroductionRetentionSweep`, which redacts introductions past the retention window, and the re-encryption worker, `IntroductionRekey`, which moves stored contacts under the keyset's primary key after a rotation. Each worker is framework-free and owns its gate, cycle, preview and status, so a host with no loop controller binds them itself; on a storefront the controller owns their timers, gates and locks, and a loop's step runs the worker's `run_cycle` and its preview the worker's `preview`. The administrator's system status carries both workers' figures as `introduction_custody`, among them how far past the window the oldest unredacted introduction is and how many stored contacts each key holds, and a storefront's startup runs the sweep until nothing eligible remains before it accepts requests. See the [introduction custody architecture](../../openspec/specs/introduction-custody/architecture.md#the-workers).

Beside the loop controller, `kit/storefront` owns the trading pause, which refuses new negotiations and leaves the loops running. The negotiation runtime reads it, and system status reports it. Each storefront binds the pause's framework-free route service at its admin pause and resume routes. The two pauses are separate, and both are process-local: a restarted storefront trades and runs its loops again, which suits an operator who is actively correcting an issue. See [market composition](../../openspec/specs/market-composition/spec.md).

An instance configured for injected time adds one control to its operator surface: a time-setting route, `POST /api/v1/admin/time` on the storefronts, `POST /api/v1/system/time` on the provisioning service and the API-credits service, `POST /admin/time` on the registry, each behind that service's administrator authentication, moving its time forward only; the storefronts bind one kit-owned route service for it, as for the pauses. Every status carries a time section, `{"source": "injected", "now": …}` or `{"source": "wall"}`. A wall-time instance mounts no such route, so no live deployment's time can be changed: switching source is reconfiguring and restarting, and an incident is reproduced on a copy configured for injected time ([injected time, "No live change"](../../openspec/specs/injected-time/architecture.md#no-live-change)).

## Testing strategy

Tests follow [`test-levels.md`](../guidance/engineering/test-levels.md) and [`testing.md`](../guidance/engineering/testing.md). See [`docs/development/TESTING.md`](TESTING.md) for this repository's tests at each level, its end-to-end lanes, its canonical deal, their doubles, and offline review validation, and [the testing and compatibility specification](../../openspec/specs/test-compatibility/spec.md) for the normative requirements. What a test here must hold — its placement, its determinism, what a deal scenario proves, and what a double answers — is the testing guidance under [`docs/guidance/repository/`](../guidance/repository/README.md), [`deal-scenarios.md`](../guidance/repository/deal-scenarios.md) and [`lane-doubles.md`](../guidance/repository/lane-doubles.md) among it.

## Capability documentation index

The canonical [capability documentation index](../../openspec/specs/README.md) links each normative `spec.md` and its optional freeform `architecture.md` companion. Capability contracts own detailed behavior; companions own durable subsystem models and rationale; this document remains the cross-system map.
