---
tags: [repository, architecture]
---

# Arkhai Market Stack — Architecture Reference

> **Purpose:** This system's cross-system description — what the system is and why its major boundaries exist. What belongs here, and where everything else goes, is "[What this document holds](#what-this-document-holds)" below: a capability's own model, rationale and limits are in its documents under [`openspec/specs/`](../../openspec/specs/), which the [capability documentation index](../../openspec/specs/README.md) lists and this document links. The rules a change here satisfies across systems — its package layers, scope, and kinds among them — are [`docs/guidance/repository/`](../guidance/repository/README.md), and what the owner or an operator does is in the handbooks: the [operator handbook](../operator-handbook.md) and the [release handbook](../release-handbook.md). The tests are described in [`TESTING.md`](TESTING.md), and configuration and deployment in [`DEPLOYMENT_AND_CONFIG.md`](DEPLOYMENT_AND_CONFIG.md). Proposed transitions live in [`openspec/changes/`](../../openspec/changes/). It is not a backlog or changelog: the goals being pursued and the value each delivers belong to [`ROADMAP.md`](ROADMAP.md), and delivery readiness belongs to the changes' index, in [`openspec/changes/`](../../openspec/changes/).

## What this document holds

A statement about this system has one home, found by two questions: whether it describes the system or rules on work on it, and how far it reaches.

| | One capability | Several capabilities of this market | Any repository |
|---|---|---|---|
| **Describes** what the system is and why | The capability's companion: `openspec/specs/<capability>/architecture.md`, or its `README.md` where it has an `index.md` | **This document** | Nothing: a description is of this system |
| **Rules** on what a change must produce or satisfy | A requirement in the capability's `spec.md`, or a guidance file beside it | A file under [`docs/guidance/repository/`](../guidance/repository/README.md) | A file under [`docs/guidance/engineering/`](../guidance/engineering/README.md) |

A procedure, what a person does or types, is a handbook's whatever it reaches, and an endpoint, a field list, a state table, or a configuration key's meaning is a requirement or a capability's guidance however many capabilities read it.

So this document holds a statement only when it describes, and what it describes spans capabilities: how two or more of them relate, which of them is the authority for a kind of state, the terms they share, the order of a flow across services, or the shape of the whole system.

A capability's companion holds what describes that capability alone: its conceptual model and the flows inside it, why its authority and dependency boundaries are where they are, what its packages own and what they deliberately do not, the trade-offs still relevant to its design, and its operational consequences and current limits (`arkhai-change-workflow`'s guidance, "Capability documentation pattern"). This document says at most a sentence of that and links it.

Where a rule that holds in any repository decides one of this market's boundaries, the rule stays in the engineering guidance. This document describes the boundary the rule produces here and cites it; what a change here must do to apply the rule is stated as this repository's rule, in the repository guidance.

## Document map

| Section | Purpose |
|---|---|
| [What this document holds](#what-this-document-holds) | Where a statement about the system belongs: here, a capability's companion, or guidance |
| [System overview](#system-overview) | Marketplace purpose and production shape |
| [Composition from above and below](#composition-from-above-and-below) | Core, kit, domain, and composition-root ownership |
| [Package and dependency layers](#package-and-dependency-layers) | The package layers, the family kits, the kit areas, and the cross-system capabilities they hold, events among them |
| [Runtime service map](#runtime-service-map) | Processes, authorities, and principal calls |
| [Authority boundaries](#authority-boundaries) | Which component is authoritative for each kind of state, and how authority is decided |
| [Shared vocabulary and identities](#shared-vocabulary-and-identities) | Official cross-service terms and identifiers |
| [Major lifecycle flows](#major-lifecycle-flows) | Negotiation, settlement servicing, capacity, fulfillment, and release, each as a short sequence |
| [Deployment topology](#deployment-topology) | The deployed structure, and who operates it |
| [Build, packaging, and initialization](#build-packaging-and-initialization) | Where the build, the release record, and the migration baseline are described |
| [Recovery workers](#recovery-workers) | The provisioning service's timer-driven workers |
| [Operator lifecycle controls](#operator-lifecycle-controls) | The storefront loop controller and the trading pause |

## System overview

Arkhai is a reference implementation of an agent-driven marketplace. Buyers discover listings through registries, negotiate with seller storefronts through signed synchronous HTTP rounds, settle accepted Agreements through a selected mechanism, then receive domain delivery. Market-domain code defines what is traded; shared role packages provide schema-opaque control flow; reusable kit capabilities provide identity, policy, settlement, capacity, resource-pool, and fulfillment machinery.

Physical delivery is deliberately separate from commercial agreement. A seller may advertise fungible capacity or intentionally expose a specific resource. The storefront owns market-facing listings and deal state. Site authorities own admitted capacity. Resource-pool services own provisioning routing metadata. Fulfillment scheduling binds admitted capacity to a settlement resource, and providers execute against that selected resource.

Not every market has physical delivery. API credits reuse the same schema-opaque negotiation and settlement roles while a quota authority issues prepaid bearer-key balances. They do not acquire compute-provisioning dependencies merely to fit the physical lifecycle.

The diagram below places every process at the boundary of the operator that runs it. The resource service stands for whatever seller infrastructure delivers a domain's resource, such as the compute provisioner or the API-credits service; each domain's own diagram names it. The contact-exchange mechanism settles inside the storefront and buyer with no external party, so it has no node here.

![Every process at the boundary of the operator that runs it](diagrams/system-overview.svg)

Production permits independently operated registries and seller stacks. Buyers may be ephemeral CLI invocations or long-running agents. Local development adds an Anvil fixture and test-only composition.

## Composition from above and below

A behavior belongs in the market core when it is invariant across listing schemas; behavior that varies by schema is supplied from below through injected domain or kit hooks. The schema-opaque market composition is:

```text
agreement = negotiate(messages...)
evidence  = settle(agreement)
result    = provision(evidence)
```

The phases are handoffs, not a fixed actor order: seller-first and fused stages are valid. Protocol consists of discovery, negotiation and the mechanism's commitment act. The negotiated Agreement is input to the mechanism's committed form, which the buyer derives and verifies before committing, and there is no universal agreement hash; settle is the post-commitment seller handoff, not another protocol step ([deal lifecycle, "Commitment and authority"](../../openspec/specs/deal-lifecycle/architecture.md#commitment-and-authority)).

Core owns the schema-opaque carriers and the role structure around these phases: signed transport, round sequencing, persistence mechanics, and deterministic handoffs. Domain packages own listing vocabulary, message content, validation, the deterministic interpretation of terms, fulfillment requirements, and result vocabulary. Kit packages own reusable mechanisms and authorities. Composition roots wire concrete domain and kit implementations into role packages, and each installs its process's one time source before anything reads the time ([injected time](../../openspec/specs/injected-time/architecture.md)).

Each domain's storefront is its own executable. It validates one immutable `MarketDomainContract` at its composition boundary and composes the shared storefront shell, `kit/storefront`, around it, so codecs, policy, settlement, fulfillment, and publication hooks stay in the injected contract and neither the kit nor a route recovers them from a global resolver ([market composition, "Storefront composition kit"](../../openspec/specs/market-composition/architecture.md#storefront-composition-kit)).

The registry is the schema-centralizing point for discovery. A registry publishes one filter/listing schema and remains opaque to market-domain payloads beyond its configured validation and filter vocabulary. A market-domain operator composes the relevant buyer and storefront plugins around that registry schema ([registry discovery, "Discovery-schema authority"](../../openspec/specs/registry-discovery/architecture.md#discovery-schema-authority)).

See the [market composition specification](../../openspec/specs/market-composition/spec.md) and its [architecture](../../openspec/specs/market-composition/architecture.md).

## Package and dependency layers

Every package has a **layer**, which says in which direction it may depend; a **scope**, the families, domains, and mechanisms it may know; and a **kind**, what it defines. The tree carries all three in a package's path and name. The rules that place a package, which `make check-architecture` holds with [`ARCHITECTURE.toml`](ARCHITECTURE.toml), are [`package-layers.md`](../guidance/repository/package-layers.md), and how a family kit is placed is [`family-kits.md`](../guidance/repository/family-kits.md). This section describes the layers as the tree has them, and the cross-system capabilities they hold.

### Repository layers

![The four package layers in dependency order](diagrams/repository-layers.svg)

The kit areas diagram below uses the same layers and colours and adds scope and kind.

The layer names what a package may do, not where it lives: a kit is depended on and composes nothing; a specialization is composed and composes nothing; a composition is the only place wiring happens. Role implementations such as the buyer and storefront roles are compositions, as are the deployed services and every market domain's executables. Repository-wide contracts and typed clients are kits; a family's or a domain's contracts and clients are specializations.

A family vocabulary package holds what sibling domains of one market family share, so they bind one definition instead of importing each other. `domains/compute` (`arkhai_compute`) is the compute family's ([market composition, "The compute family vocabulary"](../../openspec/specs/market-composition/architecture.md#the-compute-family-vocabulary)), and `domains/api` (`arkhai_api`) is the api family's ([api family, "Conceptual model"](../../openspec/specs/api-family/architecture.md#conceptual-model)).

### Family kits

What a family kit is, and how a capability is placed in one, is
[`family-kits.md`](../guidance/repository/family-kits.md). In the compute family, `domains/compute` (`arkhai_compute`) is the vocabulary; `provisioning/compute` (`compute_provisioning`) is the family kit for physical provisioning and the buyer relay, with its Ansible, contracts and client distributions; and `domains/compute/delivery` (`compute_delivery`) is the family's delivery order, what happens between verified settlement and a delivered deal. The VM and bare-metal provisioning adapters contribute their own execution and neither imports the other; the compute provisioning service is the composition root that wires them. API credits composes none of it. See the [physical provisioning architecture](../../openspec/specs/physical-provisioning/architecture.md#compute-composition) and the [compute delivery architecture](../../openspec/specs/compute-delivery/architecture.md).

In the api family, `domains/api` (`arkhai_api`) is the vocabulary and the eleven distributions beneath it are the family kit: contracts, the authority's client, the authority, the selling and buying libraries with one distribution per settlement mechanism on each side, the bearer gate and the gateway. Each api-family domain's service root, storefront, buyer plugin, and gateway executable compose them, passing only the domain's own values, and nothing under `domains/api/` imports a domain. See the [api family architecture](../../openspec/specs/api-family/architecture.md#conceptual-model).

### Kit areas

The kit layer is not a flat peer group. Within it, capabilities fall into areas with an explicit one-way order, which is the acyclicity the layer rule requires stated as a map of where a capability lives and what it may build on. The rules a check holds are the layer and scope rules of [`package-layers.md`](../guidance/repository/package-layers.md), and of the areas `make check-architecture` holds one, the buyer-side area, from the `[kit_areas]` table of [`ARCHITECTURE.toml`](ARCHITECTURE.toml). Any other kit-to-kit edge those rules allow but this order forbids is a review finding, guarded where it matters by that kit's own boundary test.

Three groups sit beside the order rather than in it:

- **Mechanism kits** — `kit/alkahest`, `kit/arkhai-payments`, `kit/contact-exchange` and `kit/contact-exchange-storefront` — hold their mechanism's scope, depend on the foundation, and are depended on only by specializations and compositions.
- **Dispute kits** — `kit/arkhai-mediation` — hold a dispute interface, not a payment mechanism.
- **Thin client kits** — `kit/site-client`, `kit/resource-pools-client`, `core/registry-client`, `core/storefront-client` — depend on their contracts and the identity kit, whatever area their server belongs to.

The areas, in order:

1. **Foundation capabilities** — identity, configuration, generic policy, the negotiation and settlement runtimes' schema-opaque lifecycles, capability shapes with their pricing and admissibility, the deal-lifecycle terms and adapter protocols, schema migrations, introduction custody, and the admission core every authority composes.
2. **Authority capabilities** — `kit/site` and `kit/resource-pools`, which own capacity and pool administration and depend only on foundation capabilities.
3. **Orchestration capabilities** — kits that drive a lifecycle across the authorities and may depend on them. `kit/fulfillment` is the one today: it owns provider-neutral scheduling and provider execution contracts.
4. **Storefront role composition** — `kit/storefront`, which composes the core storefront shell with injected domain service and route hooks, and beside it the storefront-side kits `kit/capacity-publication`, `kit/pool-overrides` and `kit/deal-servicing`: composed by storefronts, never by a site or a buyer.

The **buyer-side area**, `kit/deal-lifecycle-buyer`, depends only on foundation libraries and contracts and is consumed only by buyer compositions ([deal lifecycle, "Package and counterpart boundaries"](../../openspec/specs/deal-lifecycle/architecture.md#package-and-counterpart-boundaries)).

The diagram below places the kit layer between the layers above and below it and draws the areas as numbered bands inside it. Each layer states the scope bound of [`package-layers.md`, "Scope"](../guidance/repository/package-layers.md#scope). A package's fill colour is its kind and a corner dot marks the plugin property; the legend under the diagram keys both. A package with a dashed border carries a tracked divergence: an exception row in [`ARCHITECTURE.toml`](ARCHITECTURE.toml) or an edge named under [`package-layers.md`, "Where the current tree diverges"](../guidance/repository/package-layers.md#where-the-current-tree-diverges). The specialization layer's family provisioning capabilities are what the prose above calls the compute family kit.

![Package layers, their scope bounds, kinds, and the kit areas](diagrams/kit-areas.svg)

The two authority capabilities do not depend on each other: the site ledger decides on a Resource Pool's facts through a port `kit/site` defines and each composition root fills with the pool authority's reader ([site capacity, "Declared capacity and connection identity"](../../openspec/specs/site-capacity/architecture.md#declared-capacity-and-connection-identity); [resource-pool management, "Ownership boundary"](../../openspec/specs/resource-pool-management/architecture.md#ownership-boundary)). What each kit owns is described with its capability; [market composition, "Package ownership"](../../openspec/specs/market-composition/architecture.md#package-ownership) covers the kits that compose a storefront.

### Marketplace identity

`kit/identity` is a foundation kit below every role and domain. It owns canonical scheme-tagged principals, signer and verifier dispatch for Ed25519 and EIP-191, the version 3 authenticated request and response profile, and the verifiers for signed messages retained as evidence. Composition roots construct signers and inject them; core, domain, settlement, and service-peer code handles only the signer interface and complete public principals.

Every authority admits its requests through one admission core, `kit/authenticated-requests`, over the standalone replay component [`tools/request-replay`](../../tools/request-replay/README.md). A request is verified, then dispatched, run again as an exact retry, answered with its recorded outcome, or refused, and every answer to a request carrying a request identity is signed.

Who signed is authenticated apart from what a signer may do ([`messaging.md`, "Who signed is authenticated apart from what a signer may do"](../guidance/engineering/messaging.md#who-signed-is-authenticated-apart-from-what-a-signer-may-do)). A signer that authenticates an Arkhai account carries its account certificate in `Market-Account`, a field the request signature covers, on any request to any authority, and the admission core verifies it against the issuers its authority pins, or refuses the request, before any route runs; an authority pinning none — every one but the registry — refuses every certificate. Grants stay in each route: the registry's one write rule grants a write to a write key or, on a route that says so, to an authenticated account, and no listing or publisher route does ([registry discovery, "Write admission"](../../openspec/specs/registry-discovery/architecture.md#write-admission)). The buyer CLI signs in to its configured account service, keeps the account's written-back key as an ordinary profile key, and attaches its certificate, best effort, wherever a registry's descriptor lists its issuer ([marketplace identity, "Account login and the account service"](../../openspec/specs/marketplace-identity/architecture.md#account-login-and-the-account-service)). Buyer core resolves one buyer identity at the command boundary, from the profiles and credential providers the kit holds, and every buyer plugin receives only the signer and safe profile context ([marketplace identity, "Local buyer profile boundary"](../../openspec/specs/marketplace-identity/architecture.md#local-buyer-profile-boundary)).

See the [marketplace identity contract](../../openspec/specs/marketplace-identity/spec.md) and its [architecture](../../openspec/specs/marketplace-identity/architecture.md), which hold the profile's coverage, the refusals, the replay bounds and the exact-retry rules.

### Registry self-description

Each registry serves a signed descriptor, the market's one public read, which names its authority principal, its schema identity, its access posture, the account issuers it trusts, and whether its writes are gated. A client adding a registry by its URL bootstraps from that descriptor, trusting it on first use and pinning the principals it names ([registry discovery, "Self-description boundary"](../../openspec/specs/registry-discovery/architecture.md#self-description-boundary)).

### Capacity publication and multi-domain storefront composition

`kit/capacity-publication` owns the storefront side of capacity: the multi-site capacity source the VM and API-credit storefronts compose, the per-site projection state, the publication cycle and its registry convergence, and the one guarded boundary every storefront's capacity effects pass — reserve, commit, lease activation, release, and lease truncation. The bare-metal storefront builds its own aggregate capacity client over the shared site client and passes its effects through the same boundary. A domain supplies only schema-opaque candidates, codecs, and the hooks that resolve each listing's durable capacity binding. That binding fixes the site, offering mode, source and backing, and publication, reservation, commit, release, and restart recovery reload and compare it rather than trust a published payload ([storefront publication, "Autonomous publication"](../../openspec/specs/storefront-publication/architecture.md#autonomous-publication)).

VM, bare metal, API credits, and inference each run a dedicated storefront executable that serves one frozen registration. A registration beyond that one, as when the VM executable's selection also names bare metal, is validated and reported, and serves nothing. Each storefront's database holds immutable listing, negotiation-thread, and domain-artifact bindings in one common schema, so every later stage resolves the recorded binding against the frozen registry, and removing a mode closes new publication without reinterpreting accepted work ([market composition, "Frozen storefront registry and executable ownership"](../../openspec/specs/market-composition/architecture.md#frozen-storefront-registry-and-executable-ownership) and ["Storefront composition kit"](../../openspec/specs/market-composition/architecture.md#storefront-composition-kit)).

### Settlement configuration

Marketplace roles configure settlement through one typed `[Settlement]` root: a `priority` list of canonical mechanism IDs and one subsection per registered mechanism — `alkahest`, `arkhai_payments`, and `contact`, by which a market settles by introduction, with no payment and no provisioning. A configured mechanism that cannot currently settle is unready: its options are not published, and the storefront runs on its other mechanisms. Readiness and priority govern publication and selection only; accepted Terms and persisted operation identities remain authoritative through readiness or configuration changes.

The buyer's commands read the same model through one comparison grammar with two typed uses: a resource query typed by the registry's filter specification, and settlement clauses typed by the mechanisms ([CLI query language](../../openspec/specs/cli-query-language/architecture.md)). See the [settlement configuration contract](../../openspec/specs/settlement-configuration/spec.md) and its [architecture](../../openspec/specs/settlement-configuration/architecture.md), and, for introductions, [introduction custody](../../openspec/specs/introduction-custody/architecture.md) and [introduction delivery](../../openspec/specs/introduction-delivery/architecture.md).

### Events

A service that tells others about its state changes has one eventing system
([`eventing.md`](../guidance/engineering/eventing.md)): the standalone component
`tools/eventing`, which depends on no internal package and names no market concept.
Producers record events in the service's own database, each in the transaction of the
change it reports, and every delivery of them, to an operator's sinks or to a peer
service, is a consumer of that one store. Which state changes are reported to
operators, and how a producer adds a kind, is
[`operator-events.md`](../guidance/repository/operator-events.md); the component's
model is the [eventing architecture](../../openspec/specs/eventing/architecture.md).

The provisioning service composes it, with one recorder that the site ledger, the job
engine and the lease lifecycle share, and three consumers: the operator's sinks, the
signed lease-end reports, and the capacity-released callback ("Release" below;
[physical provisioning, "Operator events"](../../openspec/specs/physical-provisioning/architecture.md#operator-events)).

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

The buyer is normally a pure HTTP client. The registry is a shared discovery service. A storefront is seller-owned market state. The compute provisioner hosts the site capacity authority and shared physical-provisioning service, with concrete domain adapters registered at composition time; it also runs the timer-driven recovery workers described in "Recovery workers" below. An api-family seller stack, which API credits is, instead composes a storefront over the family's `selling` library and its own service root over the family's `authority` library, which owns keys, balances, grants, quota as capacity, the provider's routes, and online consumption; the operator registers each route there by a mounted document or an operator-only HTTP route, the storefront derives one listing per enabled route from the route's served facts and its configured offer, and issuance returns the route's address; the seller's own application checks each request through the family's bearer gate. An inference seller stack is the same shape with a gateway in place of the seller's application: a domain executable over the family's `gateway` library sits in front of a model server, admits only the model its listing serves, verifies and charges each request through the gate, and forwards it under the deployment's own upstream credential.

## Authority boundaries

| State or decision | Authority | Notes |
|---|---|---|
| Listing schema and discovery filters | Registry operator | Published through `filter-spec.yaml`; storefronts and buyers consume the schema |
| Marketplace principal normalization, proof dispatch, the version 3 request profile, and evidence verification | Identity kit | Roles inject signers, and each authority owns its subject and role bindings |
| Listing, negotiation, deal, and seller policy state | Storefront | Market-facing state, not physical inventory |
| The rates a multiplier-priced compute deal is held to | The seller's signed publication, which the registry retains | The buyer verifies what the acceptance pins against the retained publication, never against a snapshot the seller returns ([negotiation protocol](../../openspec/specs/negotiation-protocol/architecture.md#the-rates-a-negotiation-is-held-to)) |
| Capacity admission and reservation | Site authority | Serialization point for competing reservations |
| Sellable capacity: each Physical Resource's declared shape, quantity, pool, and match attributes | Site authority | Declared explicitly by an operator; no host write declares capacity |
| Host connection identity, enabled state, and membership changes | Compute provisioning host registry | Supplies the execution connection, and reports which hosts take new delivery |
| VM listing shapes a storefront publishes | Storefront, within what the site declares | Feasibility is judged against the site's declarations, and admission remains the site's ([storefront publication](../../openspec/specs/storefront-publication/architecture.md#listing-shapes-and-the-storefronts-authority)) |
| A bare-metal listing's shape | Site authority, through the Physical Resource's declaration | Derived from the declaration; the storefront chooses nothing |
| A Resource Pool's metadata and provider, the offering modes it delivers and may advertise, and its capacity backing | Resource-pool operator and service | Declared explicitly on the pool, never defaulted; each execution layer rechecks what it delivers ([resource-pool management](../../openspec/specs/resource-pool-management/architecture.md)) |
| Settlement-resource selection | Fulfillment scheduler | Placement occurs before provider execution |
| Provider-specific create/status/teardown | Fulfillment provider | Executes against the selected resource and does not substitute placement |
| Asynchronous infrastructure job state | Compute provisioner | Durable job identity with in-process execution queue |
| Lease expiry and physical release | Provisioning lifecycle plus fulfillment convergence | Lease lifecycle owns the release decision; fulfillment convergence owns teardown dispatch/recovery — see "Release" and "Recovery workers" |
| Escrow claims and obligation journal | Settlement-runtime and Alkahest kit | Domain codecs and fulfillment policy |
| Payment transactions, ledger, hold release/extensions, fees and cash movement | External Arkhai payments service | SCM derives mandates and verifies receipt/snapshot records, not provider state |
| Cases, rulings and their payment effects | Agreement's independent dispute authority | SCM files, appends, and observes through the authority's public client; it never decides or applies a case ([deal lifecycle, "External authorities"](../../openspec/specs/deal-lifecycle/architecture.md#external-authorities)) |
| Attributed delivery ends and admission | Storefront end service | One earliest final request and transactional revision/CAS; not a financial-end ledger |
| Seller delivery authorization | Selected domain settlement stage | Revalidates authoritative source evidence; local materialization and buyer progress are not authority |
| API keys, credit balances, grants, consumption, and the provider's routes | Each api-family domain's service root, composing the family's authority library | Receives operator-authenticated neutral issuance intent, not raw settlement evidence or a mechanism allowlist; a route is a capacity declaration carrying the served facts and an endpoint record ([api family](../../openspec/specs/api-family/architecture.md#conceptual-model)) |
| An api-family route's served facts and the address buyers call | The domain's authority, from the operator's registration | Registered by the operator alone; a listing is derived from the route, states no address, and receives the route's address at issuance, which the delivery records |

### Post-commitment counterparts

After commitment each command is answered by one counterpart: the storefront, the payment authority, or the dispute authority the Agreement pins, which is independent of the payment authority ([deal lifecycle, "Package and counterpart boundaries"](../../openspec/specs/deal-lifecycle/architecture.md#package-and-counterpart-boundaries)). The buyer's protection is its own action at an authority and the evidence and case it retains, never the assumption that the seller runs this software ([`adversarial-design.md`, "No party's protection depends on its counterparty"](../guidance/engineering/adversarial-design.md#no-partys-protection-depends-on-its-counterparty)). Alkahest has no lifecycle adapter ([lifecycle authority limits](../../openspec/specs/deal-lifecycle/architecture.md#current-limits)).

### Deciding which party is authoritative

Authority is the party that can make its answer stick
([`adversarial-design.md`, "Authority"](../guidance/engineering/adversarial-design.md#authority)).
Across the storefront–site boundary:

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
  what admission will refuse
  ([`adversarial-design.md`, "A copy of another party's rule only avoids a refusal"](../guidance/engineering/adversarial-design.md#a-copy-of-another-partys-rule-only-avoids-a-refusal)).

A rule that must bind every storefront acting for a site therefore belongs in site
admission, over what a claim carries.

Between buyer and seller, what an Agreement and the listing it was accepted against
determine, each party derives for itself
([`adversarial-design.md`, "A claim is admitted on the first footing that applies"](../guidance/engineering/adversarial-design.md#a-claim-is-admitted-on-the-first-footing-that-applies)).
A counterparty's copy of a derivable input — the seller's settlement plan in an accept
reply, say — is compared with the party's own derivation and never used in its place:
a buyer funds only the escrow it derives from its acceptance and the listing, and only
when that equals the seller's plan, and a seller verifies and settles a deal against
the plan it committed at acceptance rather than against the listing as it now stands.

### Omission states no commitment

A term a declaration leaves out states that nothing is committed on it
([`adversarial-design.md`, "Omission states no commitment"](../guidance/engineering/adversarial-design.md#omission-states-no-commitment)),
and site admission keeps the last word on whether a deal is scheduled and provisioned.
A dimension a VM shape omits is outside the listing's commitment and is supplied by
the pool's defaults or downstream provisioning; a capacity family with no rate is not
charged; a pool that states no asking rate publishes none; an offer stated without a
range commits nothing about whether another value is negotiable; and a field no
constraint bounds is not bounded by admissibility. A term that is present but cannot
be read is not an omission, and asking rates and family rates never treat it as one.

### Storefront capacity boundary

The storefront owns capacity offerings and projections used to publish and negotiate listings. It is not the source of truth for physical resources. A projection may be stale; authoritative admission occurs at the site authority.

A listing's shape, backing, and terms derive only from the site projections the storefront holds and from durable storefront sources — pool declarations, per-pool overrides, and configuration — never from a command's arguments or a published payload. A storefront that cannot derive every term of a listing holds it while a declaration cannot be read and closes it when its own policy can no longer be computed, and a configured site whose projection it does not hold is unknown, not empty ([`adversarial-design.md`, "An authority that cannot be reached has said nothing"](../guidance/engineering/adversarial-design.md#an-authority-that-cannot-be-reached-has-said-nothing)). See storefront publication, ["Holding or closing a listing the storefront cannot fully derive"](../../openspec/specs/storefront-publication/architecture.md#holding-or-closing-a-listing-the-storefront-cannot-fully-derive), and ["Listing shapes and the storefront's authority"](../../openspec/specs/storefront-publication/architecture.md#listing-shapes-and-the-storefronts-authority).

### Site authority

One site authority serializes admission for one failure domain or datacenter: it owns resources, allocations, reservation expiry, capacity versions, and the capacity-event feed ([site capacity, "Admission authority"](../../openspec/specs/site-capacity/architecture.md#admission-authority)). A storefront reaches a site through a connection bound to an operator-configured `site_id`, its authority URL, and exactly one service peer; that trusted binding, never a counterparty's assertion, selects the site ([storefront publication, "Trusted site routing"](../../openspec/specs/storefront-publication/architecture.md#trusted-site-routing)). A storefront's code may aggregate several sites, routing each record to the site that admitted it. That is proven at integration level and is not a deployed topology: every deployment and lane runs one storefront beside one site.

The site tells the owning storefront of a lease's end as two separate facts: a signed lease-end report states the intended end before teardown, and the capacity-released callback states proven capacity return. Neither an intended end nor its acknowledgement frees capacity ([`adversarial-design.md`, "Intent and outcome are separate records"](../guidance/engineering/adversarial-design.md#intent-and-outcome-are-separate-records); [site capacity, "Intended-end evidence"](../../openspec/specs/site-capacity/architecture.md#intended-end-evidence)). Capacity events are anonymous availability changes on a pull feed, and a storefront reconciles its listings for every one, whoever caused it.

The site is the authority on reclaiming a lease the storefront never activated, so it runs that lease's activation deadline on its own clock from an anchor it recorded: its own commit, or the lease start where that is later, plus the delivery deadline the deal accepted, bounded by and else taken from the pool's resolved value. The commit carries no commitment instant, and the signed commit answer states the recorded deadline. The storefront's delivery deadline, which decides whether the deal was delivered, stays the storefront's and the dispute authority's: the site's is the seller's capacity safeguard, and where both deadlines run from the lease start the storefront covers the bound within which the operator keeps the two clocks ([site capacity, "Reservation lifecycle"](../../openspec/specs/site-capacity/architecture.md#reservation-lifecycle); [`adversarial-design.md`, "A deadline runs from an instant its authority recorded"](../guidance/engineering/adversarial-design.md#a-deadline-runs-from-an-instant-its-authority-recorded)).

### Resource pools

A Resource Pool groups the Physical Resources a settlement may be placed on and names the provider used after selection. It fixes its provider and its backing at creation, and declares explicitly the offering modes it delivers and those its listings may advertise; an unbacked pool delivers nothing. The site authority, the fulfillment scheduler, and dispatch each recheck that declaration at their own boundary, and each refuses a declaration with no usable host where the pool's provider needs one, so no layer relies on another having refused. A host sells only through capacity an operator has explicitly declared: a host record is connection identity and placement intent, and nothing that admits, schedules, or sells reads a host's pool. Pool administration is distinct from scheduling policy. A pool states a delivery deadline, nothing (its provider's declared default) or `none`; the value it resolves reaches the site through the pool-facts port and the storefront through the site's projection, and bounds the activation deadline a commit records and the term a compute option publishes, while the site enforces the deadline a deal accepted on every pool ([resource-pool management, "Capacity bounds and listing terms"](../../openspec/specs/resource-pool-management/architecture.md#capacity-bounds-and-listing-terms)). See the [resource-pool management architecture](../../openspec/specs/resource-pool-management/architecture.md), [site capacity, "Declared capacity and connection identity"](../../openspec/specs/site-capacity/architecture.md#declared-capacity-and-connection-identity), and [physical provisioning, "The host registry owns the connection"](../../openspec/specs/physical-provisioning/architecture.md#the-host-registry-owns-the-connection).

## Shared vocabulary and identities

### Authenticated service boundaries

Service-to-service calls follow the engineering rules on messaging, [`messaging.md`](../guidance/engineering/messaging.md), through the version 3 profile and the admission core ("Marketplace identity" above). Here the configured keys a verifier trusts are the public service principals and roles the operator configured for that connection, and the authority bindings an owning authority keeps.

Each signed hop checks the signer's timestamp against the verifier's own instant within a skew, 300 seconds by default, in both directions, so the two parties on a hop must agree on time within it ([`adversarial-design.md`, "Freshness is a tolerance, not an order"](../guidance/engineering/adversarial-design.md#freshness-is-a-tolerance-not-an-order)). Every signer and verifier reads its timestamps from its process's one time source ([injected time](../../openspec/specs/injected-time/architecture.md#one-source-per-process)), and an end-to-end lane runs every party on one lane time, since a party moved alone would break every signed exchange with a party that did not move ([lane time](../../openspec/specs/test-compatibility/architecture.md#lane-time-and-the-doubles-controls)).

The administrator of a service is that service's operator, and reaches what the operator owns ([`adversarial-design.md`, "An administrator acts as its operator, never as another party"](../guidance/engineering/adversarial-design.md#an-administrator-acts-as-its-operator-never-as-another-party)). Every route of the provisioning service and of a site authority admits it, since hosts, leases, capacity, and the ledger are all the operator's; on a storefront's party routes — a buyer's negotiation and settlement routes, a seller acting as counterparty, a service peer's callback — it is never authorized as that party, and acts through administrator operations. Each service states its form in its specification and holds it with a test: the [provisioning service](../../openspec/specs/physical-provisioning/spec.md), a [site authority](../../openspec/specs/site-capacity/spec.md), and a [storefront](../../openspec/specs/storefront-publication/spec.md). How an administrator authenticates is separate from what it reaches.

### Terms

| Term | Definition | Primary authority |
|---|---|---|
| **Marketplace principal** | The complete canonical `{scheme, identifier}` credential identity. The scheme is part of the authorization namespace, so equal identifier text under different schemes implies no equal authority | Identity kit; each owning authority binds principals to roles ([marketplace identity](../../openspec/specs/marketplace-identity/architecture.md#scheme-tagged-principals-and-stable-subjects)) |
| **Account service** | The service outside this repository that signs a person up, holds their Arkhai account, and issues account certificates; until buyers hold their own keys it also holds each account's one key and writes it back at login. The repository publishes its contract as the account service's obligations | The account service; its contract is the identity specification's ([marketplace identity](../../openspec/specs/marketplace-identity/architecture.md#account-login-and-the-account-service)) |
| **Arkhai account** | The identity the account service holds for a person, a UUID: the subject an account certificate names, and to Arkhai payments a payment resource. Never a marketplace principal or a credential | The account service |
| **Account certificate** | A JWT access token the account service issues for the market, binding an Ed25519 principal's key to an Arkhai account until an expiry. It states who signed, never what the signer may do | Issued by the account service; verified by each authority against the issuers it pins ([marketplace identity](../../openspec/specs/marketplace-identity/architecture.md#account-certificates)) |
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
| **Rate card** | The prices an inference listing charges for consumption, as integers in base units of one named asset: per million prompt, completion, and cached prompt tokens, per image unit, and per request | Inference domain |
| **Usage record** | What one inference request consumed: the model and key it ran under, its request identity, its token and image counts, and its outcome, from which the charge is derived | Inference domain |
| **Route** (api-family) | What a provider's operator registers at an api-family domain's authority: a capacity declaration whose resource id is the route's `route_id` and whose `api_resource` carries the served facts, and an endpoint record whose `base_url` is the address buyers call. It is the publication source an api-family listing is derived from, and the same declaration seen as capacity is its quota resource | The domain's authority, from the operator's registration ([api family](../../openspec/specs/api-family/architecture.md#conceptual-model)) |
| **Configured offer** | An api-family storefront's terms for one route's service: an `[[offers]]` entry keyed by the route's service identity, stating its settlement clauses and accepted escrows and the domain's commercial terms (for inference a display name and rate card, for API credits a description), and never a served fact. The storefront derives the route's listing from it and the route's served facts; it is not itself sent or published, and buyers see its terms only in that listing | The storefront's configuration ([api family](../../openspec/specs/api-family/architecture.md#negotiation-publication-and-lifecycle)) |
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
| **RFQ** | A request for quote: a buyer's published demand for compute over a term, stated in the registry's listing vocabulary through a declaration the registry derives from its listing schema. Owned by the principal that created it; never a listing | The registry offering RFQs ([buyer compute RFQs](../../openspec/specs/buyer-compute-rfqs/architecture.md)) |
| **Respondent** | A principal that responds to another's RFQ, with a contact it consents to share if selected. Any principal but the RFQ's owner, with or without a listing | The registry |
| **Buyer reference** | The opaque reference a registry gives an RFQ's owner, scoped to that one RFQ, which a respondent's consent names; it links nothing across RFQs. A respondent reference is its counterpart for a response | The registry |
| **Region** | Where compute is: an ISO 3166-1 alpha-2 country, a UN M49 area, or an opaque region token such as a provider's own region name, written as a bare string whose form gives its kind. Countries and areas match by containment, a token only itself | The registry's packaged code tables ([registry discovery](../../openspec/specs/registry-discovery/architecture.md#query-semantic-concurrency)) |

A bare "candidate" is never said, nor a bare "release" where a Helm release could be
meant. Nor is "buyer account service": the account is a person's, whatever role they
take.

### One name per concept

Eight concepts sit close enough together to have been conflated, and each has
exactly one name.

| Concept | Name |
|---|---|
| What the seller is offering: `vm`, `bare_metal`, `container`, `api_credits`, `inference` | `offering_mode` |
| The machine and its connection identity | `host`, identified by `host_id` |
| The fulfillment implementation selected for a pool | `provider` |
| The component that validates, submits, and polls an execution action | `executor` |
| One listing a publication pass could publish, derived from a source declaration before anything is decided about it | `publication candidate` |
| Where compute is: a country, an area, or a provider's region | `region` |
| A reservation at a site that excludes other buyers from capacity and is not yet committed to a lease | `capacity hold` |
| How long the payment authority keeps what a deal has earned reversible and uncollectable by the seller, which the payments contract calls a part's `hold` | `payout hold` |

The offering mode carries one name on every surface that names it: the capacity
claim, the Resource Pool's deliverable and advertisable declarations, the durable
listing binding, and the published listing. So does the pool's identifier,
`pool_id`, including in the site's resource-pool and capacity-bucket projections. It is a separate axis from the
site-inventory `resource_kind`/`resource_type` discriminator, and naming it
consistently does not merge the two.

A capacity hold is the site's, over capacity; a payout hold is the payment
authority's, over money a deal has earned. Neither is shortened to "hold" where the
other could be meant.

The host is named `host_id` on every interface that names it ([physical provisioning](../../openspec/specs/physical-provisioning/spec.md)). `physical_host_id` is a different concept and keeps its own name: the
stable identity of a physical machine across hosts. A host belongs to at most one
Resource Pool, so one machine offered both as VM slices and as a whole host is
registered as two hosts, and `physical_host_id` is what lets cross-mode accounting
see one machine.

A seller's published shape is a **listing**, never an offer. `offer` alone names a
negotiation message either party sends; within a VM shape's bounds, `offer` is the
stated value beside `min` and `max`. An api-family storefront's `[[offers]]` entry
is its **configured offer**, never a bare offer. For a domain using capability-shaped
publication, what one listing offers, in its family-grouped vocabulary, is its
**listing shape**; VM publication states its shapes, from an override or a pool's
`listing_shapes` hint, and bare-metal publication derives each one from a Physical
Resource's declaration. A buyer's family-grouped statement of what it needs
is a capability shape, not a listing shape. How many publication candidates a pool yields
is its `listing_cardinality_mode`, which carries cardinality only — not what is
offered, how a deal settles, or whether an admission authority backs the listing.

`executor` names the action-dispatch abstraction **as a head noun** and nothing
else: not the offering mode, not the machine, not the delivery handler.
`executor_`-prefixed compounds such as `executor_ref` keep the name, because
`executor` carries its action-dispatch sense in them
([physical provisioning](../../openspec/specs/physical-provisioning/spec.md)).

A **publication candidate** is what a storefront's publication pass derives from a
source declaration — a site's projected pool, Physical Resource, or an api-family
route, the quota resource its authority registers it as —
before deciding anything: a candidate with no listing is published, one matching an
existing listing refreshes or reopens it, and an open listing no candidate matches
closes. It is not a scheduling candidate, a Physical Resource considered for placement
of an admitted reservation, which is chosen after a deal and never becomes a listing.

Where compute is has one name, **region**, never `locations` or a second field beside
it: a listing states one `region`, still free text, and an RFQ states `regions`, the
alternatives it accepts, each a country, an M49 area or an opaque token
([buyer compute RFQs, "Regions"](../../openspec/specs/buyer-compute-rfqs/architecture.md#regions)).

### Identifiers

Fulfillment lifecycle identifiers are opaque UUIDv7 strings. They are not encoded composite keys and callers must not derive routing data from them.

| Identifier | Meaning |
|---|---|
| `capacity_reservation_id` | Admitted capacity and idempotency boundary for scheduling/begin fulfillment |
| `fulfillment_id` | Durable post-acceptance fulfillment aggregate |
| `settlement_resource_id` | Selected underlying supply resource |
| `provisioned_resource_id` | One provider-created output; one fulfillment may create several |
| `result_id` | One durable settlement/fulfillment result |
| `site_id` | Explicit authority/routing identity, bound at the storefront to a configured provisioning connection; never encoded into another ID or asserted by a counterparty |
| `pool_id` | Site-local operator slug for a pool; every durable or public reference keys on `(site_id, pool_id)`, never `pool_id` alone |

Accepted deal identity is the negotiation ID and the exact Agreement. Each mechanism correlates its own records to it — the obligation runtime through `obligation_ref`, Arkhai payments through the mandate stored beside the Agreement — and seller settlement evidence is keyed by negotiation and bound to the exact Agreement digest ([settlement servicing](../../openspec/specs/settlement-servicing/architecture.md)).

`fulfillment_uid` is a distinct identifier: the on-chain settlement-claim identity a storefront's settlement mechanism, Alkahest, issues for escrow arbitration. It is owned by the settlement mechanism rather than the fulfillment capability and is not one of the fulfillment-lifecycle identifiers above; a storefront workflow row may carry both for the same deal, meaning two different things.

Commercial agreement identity does not cross the generic provisioning boundary merely for correlation. Storefronts retain commercial context and translate it into fulfillment requirements. The capacity reservation is the generic physical-lifecycle identity.

## Major lifecycle flows

### Discovery and negotiation

The buyer reads listings from a registry: one resource query, typed by the registry's filter specification, is pushed to the registry, and settlement clauses are then applied locally to the options each listing advertises ([CLI query language](../../openspec/specs/cli-query-language/architecture.md)). The buyer then drives signed synchronous request and response rounds against the listing's storefront. Every storefront runs those rounds through one kit runtime, which takes each listing and its domain's hooks from a resolver the storefront injects, checks the listing against the declaration it was published from before each seller decision and each acceptance, and leaves provision terms, pricing, and policy to the domain; the VM and bare-metal resolvers hold a negotiation to the binding recorded for its listing, and API credits' reads none ([negotiation protocol](../../openspec/specs/negotiation-protocol/architecture.md); [market composition](../../openspec/specs/market-composition/architecture.md)).

The parties negotiate a capacity shape and a price, never a specific physical resource: a round may revise the shape, and which host serves the deal is decided after it ("Layered placement ownership" below). Acceptance yields one Agreement, whose exact bytes both parties retain beside the mechanism's opaque `settlement_data`. A thread is recorded successful only after its agreed terms, any hold, and its settlement plan are recorded, and settlement reads only successful threads.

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

The settlement stage the Agreement's selected option names consumes the exact Agreement and produces its own evidence, and delivery starts only on evidence that stage verified:

- **Alkahest.** The acceptance carries a plan whose obligations the storefront's one settlement-runtime worker services through condition checks, collection, and expiry or reclaim.
- **Arkhai payments**, which charges first. The seller derives a mandate at acceptance, the buyer approves it at the payments service, and the seller verifies the service's signed receipt against the mandate before any protected effect. The payments service owns the money; the dispute authority the Agreement names owns cases and rulings.
- **Contact exchange.** Settlement and delivery are one stage: the introduction is revealed, and nothing is provisioned.

While a deal runs, the storefront's end service records one attributed delivery end and orders delivery admission against it. Its journals are evidence, not financial authority. See [settlement servicing](../../openspec/specs/settlement-servicing/architecture.md), [deal lifecycle](../../openspec/specs/deal-lifecycle/architecture.md), and [contact-exchange settlement](../../openspec/specs/contact-exchange-settlement/spec.md).

### Capacity reservation

Negotiation-time availability is advisory. Authoritative reservation occurs at a site authority
([`adversarial-design.md`, "A copy of another party's rule only avoids a refusal"](../guidance/engineering/adversarial-design.md#a-copy-of-another-partys-rule-only-avoids-a-refusal)).

1. The storefront reads snapshots for listing and policy decisions.
2. Accepted terms place a TTL hold only where a storefront's operator configures one; none ships configured, and the bare-metal and inference storefronts place none.
3. Settlement commits the deal's hold, or reserves and commits a settlement placement, for the Agreement's window before physical execution.
4. Fulfillment runs against the committed reservation.
5. Lease expiry or early termination invokes physical teardown before capacity release.

A reserve is idempotent under the deal's placement key, a shape change supersedes a reservation rather than mutating it, and the site records a delivered lease's activation once, from its own clock ([site capacity, "Reservation lifecycle"](../../openspec/specs/site-capacity/architecture.md#reservation-lifecycle)).

#### Layered placement ownership

Which physical resource serves a deal is decided up to three separate times, by two processes, and the decisions are not interchangeable:

| Decision | Owned by | When | Mechanism |
|---|---|---|---|
| Which pool or resource a listing represents | Storefront | Publication | Recorded in the listing's `listing_resource` when the listing is created |
| Which site a reserve or probe that names no site is routed to | Storefront (`AggregateCapacityClient`) | Reservation | The `fill_first` or `most_available` ranking policy over a live per-request snapshot ([site capacity, "Site ranking"](../../openspec/specs/site-capacity/architecture.md#site-ranking)) |
| Which host within the pool fulfills the reservation | Provisioning service (`PhysicalSettlementScheduler`) | Scheduling | Deterministic round-robin, or a replaceable fairness policy |

Ranking a seller's sites is a commercial judgment the seller makes about its own supply, so it stays in the storefront process; the provisioning service picks the host within the site that admitted the reservation. The two choose among different things — sites, and hosts within one already-chosen site — and are separated by a process boundary, not by convention.

### Fulfillment

Both compute domains enter delivery through core's `fulfill_domain` hook, which runs the compute delivery path in one fixed order: commit the Agreement's window, wait for the Agreement's start, dispatch, poll to ready, activate the lease at the site, start billing through end service, then record the deal available ([compute delivery](../../openspec/specs/compute-delivery/architecture.md#the-delivery-order)). Verified settlement evidence precedes every protected effect, and end service admits each step, so a due end stops delivery before the next effect.

Within provisioning, the scheduler selects and binds a resource, and the provider executes against it and never substitutes another ([fulfillment, "Capability position"](../../openspec/specs/fulfillment/architecture.md#capability-position)). API credits has no physical delivery: its settlement gates issuance by the quota authority ([API credits](../../openspec/specs/api-credits/architecture.md)).

### Fulfillment status and results

A storefront pulls a fulfillment's status and result from the provisioning service's durable aggregate; provisioning pushes neither. Lease-end reports and capacity-released callbacks are separate facts and carry no result. Credentials are fetched live for each read, and neither the aggregate nor a storefront stores one ([fulfillment, "Fulfillment result ownership"](../../openspec/specs/fulfillment/architecture.md#fulfillment-result-ownership); [compute delivery, "The access check and credential-capable routes"](../../openspec/specs/compute-delivery/architecture.md#the-access-check-and-credential-capable-routes)).

### Release

Physical release is proof-driven and crosses four components:

1. The storefront's end service records one delivery end. A due end terminates the lease at its site; a future one truncates the lease's horizon. A storefront never frees a delivered reservation's capacity itself.
2. The site signs a lease-end report in the ending transaction, and an eventing consumer delivers it to the owning storefront ([Events](#events)).
3. The lease lifecycle marks the lease `releasing` and begins or adopts the teardown of the reservation's fulfillment aggregate. It owns the release decision and dispatches no teardown itself.
4. Fulfillment convergence dispatches, polls, and recovers that teardown ("Recovery workers" below).
5. The site ledger frees capacity only behind a release guard: teardown is proven, nothing was dispatched, or an operator force-releases after verifying.
6. The capacity-released callback tells the storefront, which only then marks its own lifecycle released.

See [physical provisioning, "Proof-driven release"](../../openspec/specs/physical-provisioning/architecture.md#proof-driven-release) and ["Lease-end report delivery"](../../openspec/specs/physical-provisioning/architecture.md#lease-end-report-delivery), [fulfillment, "Durable persistence and recovery"](../../openspec/specs/fulfillment/architecture.md#durable-persistence-and-recovery), and [compute delivery, "The end hand-off"](../../openspec/specs/compute-delivery/architecture.md#the-end-hand-off).

### Requests for compute

A buyer publishes demand to a registry that offers RFQs, and the flow ends at an introduction: no price, payment, reservation or provisioning follows from it, and the parties arrange any contract themselves ([buyer compute RFQs](../../openspec/specs/buyer-compute-rfqs/architecture.md)).

1. The buyer reads the registry's descriptor, which states whether it offers RFQs and the introduction retention it discloses, and the RFQ declaration derived from its listing schema, then posts an RFQ, a write granted to its account or a write key.
2. A seller searches open RFQs with the declaration's filters, written in its own direction, and reads one's detail, the note included.
3. The seller responds with a contact, consenting to share it with the buyer reference and under the disclosure it was shown; the registry holds the contact in introduction custody.
4. The buyer selects any responses it wants, consenting with its own contact; each selection promotes the held contact beside the buyer's into an introduction private to that pair.
5. Each party of an introduction reads the other's contact until either ends it or the retention window redacts it. Unselected contacts are discarded when a response is withdrawn, dismissed, closed or taken down, or its RFQ's deadline passes.

```text
descriptor + RFQ declaration
    ↓
buyer posts RFQ
    ↓
seller searches and responds (contact held in custody)
    ↓
buyer selects (introduction)
    ↓
each party reads the other's contact
```

## Deployment topology

Each market domain has its own Compose stack over one shared development chain, and one umbrella chart whose registries, storefronts, and provisioning service are independently selectable; no stack needs a long-running buyer. The supported topology is several storefronts per registry, each storefront in its own release of the umbrella with its own provisioning service: a provisioning service trusts one storefront principal and calls back one storefront, so several storefronts per site is not supported. Several sites per storefront are handled in code and proven at integration level, and no deployment or lane runs that topology. The stacks, the charts, the release topology, persistence, and migrations at startup are described in [`DEPLOYMENT_AND_CONFIG.md`](DEPLOYMENT_AND_CONFIG.md#release-topology) and required by [the deployment and state specification](../../openspec/specs/deployment-state/spec.md).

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

Internal Python packages are consumed as built wheels from the repository's `.dist` directory, and an image installs the lock the tests ran against ([deployment state, "Artifact and package boundary"](../../openspec/specs/deployment-state/architecture.md#artifact-and-package-boundary)). The rules of those mechanics are [`wheelhouse.md`](../guidance/repository/wheelhouse.md), [`locks.md`](../guidance/repository/locks.md), and [`images.md`](../guidance/repository/images.md), which [`packaging-checks.md`](../guidance/repository/packaging-checks.md) holds.

Nothing reaches a public channel except bytes a deployment validated. A marketplace release is a release candidate the deployment promoted, recorded by a bill of materials that holds content identities only ([`published-packages.md`](../guidance/repository/published-packages.md); the [release handbook](../release-handbook.md)).

Each stateful service's migration chain begins at a supported baseline and declares its floor release ([`DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup"](DEPLOYMENT_AND_CONFIG.md#migrations-at-startup)), and what a service accepts of a stored representation is [`accepted-representations.md`](../guidance/repository/accepted-representations.md). See the [deployment and state specification](../../openspec/specs/deployment-state/spec.md).

## Recovery workers

The compute provisioner runs four independent timer-driven workers, composed once at startup alongside the request-serving app, each owning a distinct slice of durable recovery:

| Worker | Owns |
|---|---|
| `CapacityReservationWatchdog` | Expiring stale and unconfirmed capacity holds ([site capacity](../../openspec/specs/site-capacity/architecture.md#reservation-lifecycle)) |
| `FulfillmentConvergenceWatchdog` | Create and teardown dispatch and status convergence for the fulfillment aggregate ([fulfillment](../../openspec/specs/fulfillment/architecture.md#durable-persistence-and-recovery)) |
| `LeaseWatchdog` | Detecting a lease due at its agreed end, or at its activation deadline while unactivated, and claiming it for release on the values the due read observed, so an activation or truncation in between refuses the claim ([physical provisioning](../../openspec/specs/physical-provisioning/architecture.md#proof-driven-release)) |
| `EventDeliveryWorker` | Every consumer's cycle of the service's eventing system — the operator sinks, the lease-end reports, and the capacity-released callbacks — then pruning ([physical provisioning](../../openspec/specs/physical-provisioning/architecture.md#lease-end-report-delivery)) |

## Operator lifecycle controls

Long-running lifecycle workers follow [`implementation.md`, "Operator lifecycle controls"](../guidance/engineering/implementation.md#operator-lifecycle-controls). Each storefront holds its timer loops in one loop controller from `kit/storefront`, and has a separate trading pause that refuses new negotiations and leaves the loops running; both are process-local ([market composition, "Storefront composition kit"](../../openspec/specs/market-composition/architecture.md#storefront-composition-kit)). The provisioning service's workers have their own pause, resume, and run-cycle controls ([physical provisioning](../../openspec/specs/physical-provisioning/architecture.md)). A site tells a storefront of its leases only through its event delivery worker, whose pause holds the reports and callbacks a lease command or lease-watchdog cycle would send before returning as well as its timer, until a cycle is run ([physical provisioning, "Lease-end report delivery"](../../openspec/specs/physical-provisioning/architecture.md#lease-end-report-delivery)). An instance configured for injected time adds a time-setting control, and a wall-time instance mounts none ([injected time, "No live change"](../../openspec/specs/injected-time/architecture.md#no-live-change)).
