# Storefront Publication Specification

## Purpose

Define seller storefront ownership, canonical market identity and service trust, listing publication/reconciliation, and domain-runtime composition.

## Requirements

### Requirement: Seller protocol surface
A storefront MUST expose authenticated listing, negotiation, settlement, identity, health, and operator control surfaces while keeping domain-specific behavior behind injected adapters.

A settlement request MUST name the accepted negotiation and carry only what negotiation did not settle, such as the buyer's settlement-effect address. It MUST NOT restate a negotiated term, such as the buyer's access key or the settlement chain; the storefront reads those from the accepted negotiation, and MUST refuse a request that carries one. This holds in every domain.

#### Scenario: Buyer settles accepted terms
- **WHEN** the buyer submits a settlement request for an accepted negotiation
- **THEN** the storefront verifies the agreed terms and settlement evidence before scheduling fulfillment

#### Scenario: A settlement request restates a negotiated term
- **WHEN** a buyer's settlement request carries an SSH public key or a chain name, matching the accepted terms or not
- **THEN** the storefront refuses it before any settlement lookup

### Requirement: Operator-visible acceptance and projection state

The storefront MUST expose enough operator state to distinguish global
negotiation pause from listing state, and a site projection the storefront holds
from one it does not hold, per site and projection family as "Per-site projection
load-state visibility" in the site-capacity specification requires.

System status MUST NOT report a storefront-wide count, such as `resource_count`,
in place of per-site projection state or publication outcome. Whether a site
declares inventory is observed through that site's projection and provisioning's
inventory administration; whether that inventory became sellable is observed
through the storefront's listings and publication diagnostics; an
inventory-import failure is reported by provisioning, which owns the import.
Liveness health MUST remain independent of per-site projection state.

System status MUST report each of the storefront's lifecycle loops by its controller
state, so a loop that has exited or been cancelled is named, and MUST report the outcome
of the most recent publication cycle, whether a timer or an operator's step ran it: when
it finished, whether it completed or failed, and a failure's error. A storefront that
derives listings from site projections MUST report, per site, the latest derivation's
holds and their reasons, including a site whose projection generation its domain refused.

#### Scenario: Storefront is globally paused

- **WHEN** a buyer starts a negotiation while global pause is active
- **THEN** the storefront rejects it with HTTP 503 and a global-pause reason
  until an authenticated operator resumes the process

#### Scenario: A site's projection has not loaded

- **WHEN** a configured site's projection family holds no generation, even if
  another family or site has loaded
- **THEN** system status reports that family's own load state for that site,
  without treating the site as empty

#### Scenario: An operator checks inventory readiness

- **WHEN** an operator reads a storefront's system status
- **THEN** it reports each configured site's projection-family state and
  carries no `resource_count` field

#### Scenario: Publication fails every cycle

- **WHEN** each publication cycle fails, for example because the storefront's database is
  unavailable
- **THEN** system status reports the publication loop as running and its last cycle as
  failed with the error, without waiting for an operator to read the logs

#### Scenario: A bare-metal site serves a generation bare metal refuses

- **WHEN** a site's resource-pool projection is held but bare-metal publication refuses its
  generation
- **THEN** system status reports the projection as loaded and reports, for that site, the
  latest derivation's hold with the refusal as its reason

### Requirement: Registry publication ownership
A storefront MUST publish, update, close, and reconcile its listings against one or more configured registries using its publisher identity.

#### Scenario: Derived capacity disappears
- **WHEN** authoritative capacity no longer supports a derived listing
- **THEN** reconciliation closes that listing in configured registries without treating stale local state as authority

### Requirement: Canonical storefront market identities

A storefront MUST represent listing ownership, negotiation parties and message senders, accepted terms and settlement plans, heartbeat parties, claim actors, settlement parties, administrator subjects, service-peer bindings, replay reservations, and identity-audit actors as complete canonical principals. Listing, negotiation, obligation, fulfillment, service-peer, and operation identifiers MUST remain stable subjects distinct from the principals authorized to act for them. An explicitly named EVM address inside a tagged chain-mechanism payload MAY identify a chain effect, but it MUST NOT authorize a marketplace action or replace a canonical principal.

#### Scenario: A listing enters negotiation

- **WHEN** a buyer negotiates against a storefront listing
- **THEN** the listing retains its stable listing identity while the listing owner, buyer, seller, message senders, accepted terms, and resulting settlement parties carry their exact scheme-tagged principals

#### Scenario: A chain transfer names an EVM recipient

- **WHEN** an Alkahest or token-transfer payload contains an explicit EVM recipient beside the authenticated marketplace principal
- **THEN** the storefront uses that address only for the selected chain effect and authorizes the request with the complete marketplace principal

### Requirement: Commercial mapping identity
A VM or bare-metal listing's commercial mapping between an authoritative capacity identity and the published listing MUST be its immutable common listing binding. VM and bare-metal publication, reconciliation, close, and reopen MUST NOT read or write a domain-owned mapping table (`derived_compute_listings`, `derived_bare_metal_listings`); a closed listing is found again by its candidate's derivation key in the common binding. A bare-metal listing's derivation key MUST include its pool, so a Physical Resource moved to another pool derives a new listing and its old listing closes as a withdrawn source. Pricing, settlement terms, and seller policy MUST continue to live on the generic `listings` table, addressed by `listing_id` — no mapping carries commercial fields of its own. Each derivation key MUST include the owning `site_id`, since a pool or resource identifier is only unique within one site, never globally, and MUST include the offering mode and the exact domain identity and contract version, since one pool may be published under more than one offering mode. A derivation key MUST be collision-resistant by construction against any values its constituent fields (`site_id`, `pool_id`, `resource_id`) may take — these are operator-chosen strings with no character restrictions, so a naive delimiter-joined encoding is not sufficient.

#### Scenario: Two sites name a pool identically
- **WHEN** two different sites each have a pool sharing the same operator-chosen `pool_id`
- **THEN** their listing bindings have distinct derivation keys and neither binding is silently overwritten by the other's

#### Scenario: An operator-chosen identifier contains a delimiter character
- **WHEN** a `site_id`, `pool_id`, or `resource_id` value contains a character that would otherwise separate fields in a naively joined key
- **THEN** the resulting derivation key remains distinct from any other combination of values that could produce the same joined string

#### Scenario: Two specific-resource candidates share a pool
- **WHEN** a multi-member pool publishes more than one `specific_resource` candidate, each naming a different physical resource
- **THEN** each candidate's derivation key is resource-keyed and distinct, and binding one candidate does not overwrite another's

#### Scenario: A closed listing's slice becomes publishable again
- **WHEN** a closed VM listing's candidate is derived again with the same derivation identity
- **THEN** the listing bound under that derivation key reopens, rather than a new listing being bound under a colliding key

#### Scenario: A Physical Resource moves to another pool
- **GIVEN** an open bare-metal listing bound under a Physical Resource's pool
- **WHEN** the site projects that Physical Resource under a different pool that admits bare metal, and the operator runs bare-metal publication
- **THEN** the listing closes as a withdrawn source and a new listing publishes under the new pool's binding

### Requirement: Site-pinned claim routing
A capacity claim for a capacity-backed listing with a known site mapping MUST be routed to exactly that site, with no fallback to a different site on refusal or error — this applies to every such listing, whether the underlying capacity is fungible (pool-derived) or pinned to a specific physical resource, never only to resource-pinned listings. A capacity-backed listing with no recorded site mapping MAY be routed by placement policy across configured sites. An unbacked listing constructs no capacity claim, so it has no claim to route; refusing claim construction for it is a fail-closed guard against a reservation record with no authority behind it, not a control on what a seller may publish.

#### Scenario: A mapped listing's site would lose to placement policy
- **WHEN** a capacity-backed listing is mapped to one site but placement policy would otherwise prefer a different configured site with more available capacity
- **THEN** the claim is routed only to the listing's mapped site, regardless of what placement policy would have chosen for an unmapped claim

#### Scenario: A mapped site refuses or errors
- **WHEN** a capacity-backed listing's mapped site refuses the claim or the request to that site fails
- **THEN** the claim is not retried against a different configured site

#### Scenario: An unbacked listing is queried for a claim route
- **WHEN** claim construction is attempted for an unbacked listing
- **THEN** no claim is constructed and the attempt is refused

### Requirement: Domain-owned publication and hold hints
A storefront domain MAY interpret a projected pool's `listing_cardinality_mode`, `max_reservation_hold_seconds`, `region`, `sla`, and `pricing` policy tags. `listing_cardinality_mode`'s scope is cardinality: how many listing candidates a pool yields and how each is independently identified. A value describing what is offered, how a deal settles, or whether an admission authority backs the listing is out of scope for this hint and MUST NOT be added to it. Each domain MUST own its accepted `listing_cardinality_mode` values and structural default.

A storefront MUST accept the former `listing_mode` key as a deprecated alias on projection ingestion, resolving it to the same cardinality it names and emitting an operator-visible deprecation notice. Accepting the alias is what prevents a projection produced by an unupgraded site from being silently reclassified to the structural default across version skew. The deprecated alias applies to the projected policy tag a site emits, which is the only spelling an unupgraded peer can send; every other surface naming this hint — the resolver, the durable reconciliation rows, and the operator-facing explanation field — MUST use the settled name alone, so an operator reading why a pool fell back to its structural default is not told about a key the projection no longer carries.

A supplied value the selected domain does not recognize MUST fall back to that domain's structural default with an operator-visible explanation, rather than failing projection ingestion or blocking publication. An absent value MUST fall back to the same default; where a pool has no cardinality question to answer, absence is the encoding and the fallback MUST be silent. The operator-visible explanation is owed for supplied-but-unrecognized values, not for absence. A deprecation notice and a fallback explanation are distinct and MUST remain separately identifiable: the first says a declared value was honored under a key that is going away, the second says a declared value was not usable and a default was substituted, and a pool in both conditions is owed both.

A cooperating storefront MUST treat a valid `max_reservation_hold_seconds` as an advisory upper bound on its own requested reservation-hold TTL — it MUST NOT change what the site ledger itself enforces, and an unresolvable or invalid preference MUST leave the caller's requested TTL unchanged rather than block hold placement.

A `fungible` pool's publishable capacity range is bounded by what a single member can satisfy, never by a sum across members: for a capacity-backed pool, what a single member can currently satisfy, sourced from grouped `site_capacity_buckets` data when it is available; for an unbacked pool, what a single member declares. A `specific_resource` pool publishes one independently identified, independently reservable listing candidate per currently enabled member, regardless of member count. No listing/hold hint's projected value may be persisted into storefront-local storage — a consumer reads it live from the current projection each time it is needed.

`region` has no storefront-side override — a storefront overriding where hardware physically sits would misrepresent a fact, not adjust a policy. `sla` and per-family rates (per capacity family and, for a family the domain prices per attribute value, per that value) each resolve through a three-tier precedence, highest to lowest: a storefront-specific override on a specific pool; the pool's own declared hint; the storefront's own configured default. `sla`'s middle tier is additionally gated behind a storefront-wide trust setting — a storefront MAY decline to consult a pool's declared SLA at all, independent of whether any specific pool has an override. The negotiation floor applied to a listing whose settlement option advertises no rate is the storefront's configured default alone: it is not resolved per pool or per model, and it constructs no settlement option. A pool hint or storefront override that still states the retired `min_price` or `token` pricing keys MUST remain readable; neither key is read, and the storefront MUST report them as retired rather than holding the pool. Settlement option assets, rates, units, and mechanism inputs come only from complete typed clause lists, with a pool's clauses — from a storefront override on that pool or the pool's own declared hint — replacing the storefront's configured defaults as whole lists. Every term of sale MUST come from a durable source: no command-line argument may supply or replace a settlement clause or a maximum duration, because reconciliation must be able to re-derive every term a listing publishes.

#### Scenario: Listing cardinality mode is absent or invalid
- **WHEN** a projected pool supplies a `listing_cardinality_mode` value unsupported by the selected domain
- **THEN** publication uses the domain's structural default and exposes an operator-visible explanation without failing projection ingestion
- **AND WHEN** a projected pool instead omits the value because no cardinality question applies to it
- **THEN** publication uses the domain's structural default silently, with no operator-visible explanation for the absence

#### Scenario: A projection carries only the deprecated key
- **GIVEN** a site that has not been upgraded emits `listing_mode`
- **WHEN** a storefront ingests that projection
- **THEN** the pool resolves to the cardinality that key names
- **AND** an operator-visible deprecation notice is emitted
- **AND** the pool does not fall back to the structural default

#### Scenario: A fungible pool's members have unequal availability
- **WHEN** a capacity-backed fungible pool's members currently have different available capacity
- **THEN** the storefront publishes candidate slice sizes no larger than the largest currently available single member, not a sum across members

#### Scenario: An unbacked fungible pool's members declare unequal capacity
- **WHEN** an unbacked fungible pool's members declare different quantities
- **THEN** the storefront publishes candidate slice sizes no larger than the largest single member's declared quantity, not a sum across members

#### Scenario: A specific-resource pool has more than one member
- **WHEN** a pool resolves to `specific_resource` and has multiple currently enabled members
- **THEN** the storefront derives one listing candidate per member rather than one pooled candidate

#### Scenario: Hold preference is shorter than storefront policy
- **WHEN** a valid positive `max_reservation_hold_seconds` is lower than the storefront's configured acceptance-hold TTL
- **THEN** the storefront requests no more than the projected preference while live site admission remains authoritative

#### Scenario: A storefront declines to trust a pool's declared SLA
- **WHEN** a storefront has not enabled its SLA trust setting
- **THEN** publication resolves SLA from a per-pool storefront override or the storefront's own default, never from the pool's own declared hint, regardless of whether that pool has one

#### Scenario: A pool supplies negotiation pricing hints
- **WHEN** a pool's pricing hint or a stored storefront override states `min_price` or `token`
- **THEN** neither value is read, the pool's listings are neither held nor refused for it, and system status reports the retired keys
- **AND** every settlement option derives exclusively from the effective complete typed clause list and, for a shape-priced listing, its resolved family rates

#### Scenario: Terms come only from durable sources
- **WHEN** a publication cycle re-derives an open listing whose pool clauses and configured defaults are unchanged
- **THEN** the listing's settlement options and maximum duration are unchanged, because no term of sale came from a source the cycle cannot re-read

### Requirement: Domain publication capability
A domain that supports seller publication MUST provide its publication source and listing interpretation through the domain contract while registry fan-out remains schema-opaque core orchestration.

#### Scenario: Domain publication plugin is selected
- **WHEN** an operator selects a registered domain source
- **THEN** the core runner invokes it through the publication-source contract and publishes its opaque payloads

#### Scenario: Domain capacity changes
- **WHEN** a domain publication source observes a change in its authoritative inventory or quota
- **THEN** it produces domain listings through its contract and the shared runner publishes or reconciles their opaque payloads

### Requirement: Domain runtime composition
The shared storefront role MUST consume the selected market-domain contract for listing, message, agreed-terms, materialization, receipt, and result codecs plus the lifecycle hooks declared by that domain. A concrete storefront composition MUST supply its implementations explicitly, and generic storefront services MUST NOT import or branch on concrete domains.

#### Scenario: Storefront composition selects a domain
- **WHEN** a VM, bare-metal, or API-credit storefront is assembled
- **THEN** its composition root supplies a validated domain contract used by every shared storefront service that interprets domain behavior

#### Scenario: Domain validation fails
- **WHEN** a domain codec or hook rejects a payload
- **THEN** the storefront surfaces the domain validation failure without coercing it through a different domain or a generic fallback

### Requirement: Complete bare-metal seller lifecycle
A bare-metal storefront MUST validate listing, negotiation-message, agreed-terms, settlement materialization, receipt, and access-result artifacts through its installed domain contract. The listing binding MUST freeze the trusted `site_id`, Physical Resource identity, `bare_metal` offering mode, and contract identity/version; the accepted negotiation MUST copy that binding before persisting domain artifacts. Settlement and fulfillment MUST reload that binding and MUST NOT infer a site, executor, URL, credential, or domain from buyer payload data. Alkahest fulfillment MUST start when settlement verifies the escrow, through the kit settlement-servicing worker's ready hook, which the storefront composes whenever it has a settlement configuration, and MUST NOT wait for a buyer request to begin it or be retried by any other path. Arkhai payments MUST retain receipt-verified delivery and receipt-based reconciliation without creating conditional-escrow obligations. The storefront MUST refuse to start without its settlement configuration, and MUST build a configured mechanism's recovery resources whether or not the mechanism is enabled, wherever its configuration supplies them; a configured mechanism whose section parses but which cannot settle is unready rather than a reason to refuse startup, and the storefront MUST refuse to start when Alkahest inputs are supplied with no Alkahest section. An Alkahest fulfillment MUST publish on chain only its evidence's digest, and MUST NOT submit evidence again once a submission's outcome is unknown.

#### Scenario: Administrator waits while settlement servicing is held
- **WHEN** an accepted bare-metal deal has begun fulfillment and its selected site converges it to active while the storefront's settlement-servicing loop is held
- **THEN** the administrator's settlement wait refreshes that fulfillment through the accepted thread's buyer principal and durable site binding, reports ready, and records its buyer-safe delivery
- **AND** observing the transition to active wakes only the obligation adopted for that escrow, so its next servicing pass can publish evidence without waiting for the pending-fulfillment retry deadline; repeated ready reads do not wake it again
- **AND** the wait starts no fulfillment, creates no reservation, and publishes no settlement evidence

#### Scenario: Buyer accepts a bare-metal listing
- **WHEN** authenticated negotiation accepts valid terms for a trusted listing
- **THEN** the thread records the canonical buyer and seller principals and the exact listing/site/domain binding, and it is recorded as successful only after its agreement payloads and settlement plan are recorded
- **AND** no capacity is reserved or held until settlement starts fulfillment

#### Scenario: An opening leaves its escrow contract unpinned
- **WHEN** a buyer opens, or an administrator previews an opening, with an escrow proposal naming no escrow contract (no address, or the zero address)
- **THEN** the seller refuses the opening, naming the unpinned contract, and the preview reports that refusal
- **AND** a proposal naming a contract the listing does not accept is refused

#### Scenario: Acceptance is interrupted
- **WHEN** the storefront stops after an acceptance began but before the thread was recorded as successful
- **THEN** the thread is never settled, and it cannot be countered, accepted, or force-accepted again; the negotiation watchdog abandons it

#### Scenario: Settlement verifies the accepted plan
- **WHEN** a buyer settles an accepted bare-metal agreement
- **THEN** the storefront verifies and registers the settlement plan committed at acceptance, which the buyer funded, never a plan rebuilt from current configuration

#### Scenario: Accepted bare-metal agreement is fulfilled
- **WHEN** settlement verifies the escrow
- **THEN** the storefront wakes the settlement-servicing worker for that obligation, whose ready hook resolves its continuation from the seller entry the accepted Agreement selected and reaches the bare-metal fulfillment, which reserves at the recorded site, commits the reservation with the agreed lease window, schedules the accepted Physical Resource, invokes the recorded bare-metal executor, and persists its reservation, settlement-resource, fulfillment, receipt, and result correlations
- **AND** the commit begins the lease with the window the site records, which the materialization and the delivered evidence state, and provisioning records the lease's target when the fulfillment becomes active, so lease expiry and termination find it

#### Scenario: Fulfillment start is interrupted
- **WHEN** settlement was verified but fulfillment did not start
- **THEN** the settlement-servicing worker's next cycle for that obligation starts it, without a second reservation or a buyer request

#### Scenario: An Alkahest fulfillment is evidenced and collected
- **WHEN** an Alkahest fulfillment's lease becomes active
- **THEN** the storefront stores the lease-ready evidence, bound to the accepted thread, the committed plan, and the escrow, and submits its digest on chain as a string obligation referencing the escrow, never its body
- **AND** it binds the attestation as the obligation's fulfillment, after which the worker checks the condition and collects the escrow

#### Scenario: An evidence submission's outcome is unknown
- **WHEN** an Alkahest evidence submission may have reached the chain but its attestation was not recorded
- **THEN** no later attempt submits again; the obligation waits for an operator with a reason, and the administrator's system status counts it

#### Scenario: The chain refuses an evidence submission
- **WHEN** the chain rejects an Alkahest evidence submission
- **THEN** the storefront retries it with backoff, and after a bounded number of rejections the obligation waits for an operator with a reason, which the administrator's system status counts

#### Scenario: Evidence is resolved
- **WHEN** a caller requests lease-ready evidence by its digest
- **THEN** the storefront serves it only on a signed request from a principal the evidence names as buyer or claimant, the seller's administrator
- **AND** the buyer's fulfillment status names the evidence digest once the evidence is stored, and the attestation that published it only once settlement has recorded the chain's acceptance of the submission, so a stored digest awaiting a retry never reads as published

#### Scenario: A settlement ends uncollected after delivery started
- **WHEN** an Alkahest obligation reaches a terminal state other than collected after its fulfillment started
- **THEN** the storefront terminates the lease at the recorded site

#### Scenario: The storefront starts without its settlement configuration
- **WHEN** the bare-metal storefront starts with no settlement configuration, or with a
  seller address, chains, or wallet key supplied and no Alkahest section
- **THEN** startup refuses with a clear error, and no mechanism is enabled implicitly

#### Scenario: A configured Alkahest section cannot settle
- **WHEN** the bare-metal storefront starts with a configured Alkahest section, enabled or not, that lacks its seller address, chains, or wallet key
- **THEN** the storefront starts, Alkahest is reported unready with a configuration blocker naming what is missing, and its other mechanisms continue

#### Scenario: Buyer supplies conflicting routing material
- **WHEN** a request or domain artifact asserts a provisioning URL, credential, different site, Physical Resource, machine, or physical-host identity
- **THEN** the storefront rejects the conflict before a state-changing authority call

#### Scenario: Storefront restarts during fulfillment
- **WHEN** a process restarts after reservation, scheduling, begin, result, or teardown acknowledgement
- **THEN** it reloads the same immutable binding and durable lifecycle references rather than reserving, provisioning, or releasing through another site

#### Scenario: Bare-metal result is returned
- **WHEN** the recorded fulfillment succeeds
- **THEN** the storefront records one buyer-safe `BareMetalReceipt` and `BareMetalResult` (the tenant account, when access became ready, and the lease end) without an endpoint, a private key, provider payload, authority URL, or credential
- **AND** where to connect is served only live, through the access route, while the lease is active

#### Scenario: Bare-metal lease is torn down
- **WHEN** the buyer requests teardown for the completed fulfillment
- **THEN** the storefront terminates the lease at the recorded site, the site's lease lifecycle converges teardown through the recorded fulfillment and releases the capacity reservation exactly once after authoritative teardown success, and the storefront records the release only on the site's capacity-released callback

### Requirement: Storefronts hold an exact principal per site authority
A storefront MUST resolve each site authority's site identifier, URL, and scheme-tagged principal through a registry interface. It MUST verify authority-originated version 2 requests and responses against the exact principal selected by site and route context. The registry MUST NOT use an address-only field, derive a principal from private material, or accept a caller-selected expected principal. Routing and ownership MUST come from the trusted registry binding rather than a counterparty-provided site identity.

#### Scenario: An authority-originated request arrives

- **WHEN** a site authority calls a storefront
- **THEN** the storefront verifies the body-bound request against that site's registered role and principal before route dispatch

#### Scenario: A storefront uses several sites

- **WHEN** a storefront aggregates several site authorities
- **THEN** each site has a separate principal and a principal registered for one site does not authenticate another

#### Scenario: The registry source changes

- **WHEN** site records move from configuration to durable storage
- **THEN** consumers of the registry are unchanged

#### Scenario: A wallet-free site is configured

- **WHEN** a site authority uses an Ed25519 principal
- **THEN** the storefront authenticates it without a wallet, RPC endpoint, chain ID, or EVM private key

#### Scenario: Provisioner reports a conflicting site identity
- **WHEN** a configured provisioning connection reports a `site_id` different from the storefront binding
- **THEN** the storefront retains the configured identity and rejects or ignores the conflicting assertion

### Requirement: Storefront clients verify signed authority responses

A storefront client MUST verify the marketplace profile's response signature, configured authority principal, request identity, status, timestamp, and body before accepting a mutation acknowledgement. Unsigned responses, signatures from another principal, body mutations, stale responses, and request-ID mismatches MUST fail closed.

#### Scenario: An authority acknowledges a mutation

- **WHEN** the configured authority returns a valid signed response
- **THEN** the client accepts the response only after every bound field and the exact authority principal verify

#### Scenario: A different authority signs the response

- **WHEN** a valid signer that is not the configured authority signs the same response body
- **THEN** the client rejects the response

### Requirement: Site authority principals rotate with bounded overlap

A storefront MUST require proofs from both the active and replacement principals over the same bounded rotation statement. It MUST accept both only during the recorded overlap and MUST reject the old principal after expiry or explicit retirement.

A storefront MUST verify a site authority's responses and its callbacks against the same
durable, time-bounded set of active principals for that site, read when each is verified, so a
rotation never leaves the two disagreeing. A durable record bound to a site authority, such as a
reservation's selected site, MUST remain bound to it across an authorized rotation.

#### Scenario: Rotation overlap is active

- **WHEN** both principal proofs are valid and the overlap has not ended
- **THEN** either principal authenticates that site authority

#### Scenario: Rotation overlap has ended

- **WHEN** the old principal signs after overlap expiry or retirement
- **THEN** the storefront rejects it

#### Scenario: A site's responses follow its rotation

- **WHEN** a site authority's principal rotates and the overlap ends
- **THEN** the storefront verifies that site's responses, as its callbacks, against the
  replacement principal only, without a configuration change or a restart

#### Scenario: A bare-metal storefront restarts after a rotation

- **WHEN** a bare-metal storefront with a live reservation at a site restarts after that
  site's principal was rotated
- **THEN** it starts and keeps the reservation bound to that site

### Requirement: Projection-backed listing candidate derivation

Individual-resource publication consumes `site_resource_pools`, which carries the physical inventory facts required to create a listing for a specific resource. Capacity-oriented publication consumes vertically grouped `site_capacity_buckets`. Grouped capacity is advisory publication input only and is never an allocation target; authoritative reservation admission remains resource-granular inside the provisioning site authority, which applies each pool provider's host requirement.

A storefront that derives listings from site projections SHALL hold one per-site projection state for its process, holding the resource-pool and capacity-bucket projections of every configured site, and every publication source, listing-source check, override status, and status report in the process SHALL read that one state rather than querying a site per listing type. It SHALL load both projections at startup, poll their independent revision-and-digest identities, and replace each cached generation atomically. Refresh failure SHALL retain the last complete generation and mark it stale, without counting as a confirmation of it, rather than representing an empty projection; this holds for a poll an operator invokes as for a timed one. Topology-sensitive authoritative errors MAY trigger one coalesced drift check of every held family but SHALL NOT automatically retry a state-changing request. A resource-pool generation change observed by a poll, timed or operator-invoked, or by a drift check SHALL wake publication; a refresh an operation runs to reconcile inline SHALL NOT. A capacity event's reconciliation SHALL refresh its site's capacity-bucket projection before judging availability from it, as an inline reconciliation. Operations on one site's projection family SHALL run one at a time, so a failed operation never replaces a confirmation that completed after it began.

Projection-backed candidate derivation SHALL be a storefront's only listing-candidate path. A storefront SHALL NOT retain a local, non-projection physical-inventory table as an alternative source, and SHALL NOT expose a configuration option selecting between projection-backed and local derivation.

#### Scenario: One projection refresh fails
- **WHEN** a storefront cannot refresh one site projection after previously loading a complete generation
- **THEN** it retains that generation as stale without replacing the other independently versioned projection

#### Scenario: An operator refreshes every site during an outage
- **WHEN** an operator invokes a projection poll of every site while one site cannot be reached, with the lifecycle loops held or not
- **THEN** that site keeps its last generation, reported stale, and its listings keep deriving from it rather than becoming unknown
- **AND** a resource-pool change at any other site wakes publication

#### Scenario: A refused reservation reveals drift
- **WHEN** a site refuses a state-changing request with a topology-sensitive error
- **THEN** the storefront checks every projection family of that site once, does not retry the request, and wakes publication if the resource-pool generation changed

#### Scenario: A capacity event arrives before the next poll
- **WHEN** a site reserves the last capacity of a fungible backed listing's pool and the storefront applies that site's capacity event before any projection poll
- **THEN** the storefront refreshes that site's capacity-bucket projection, closes the listing, and does not wake publication
- **AND** the release that follows reopens it the same way

#### Scenario: Listing candidates are derived
- **WHEN** a storefront derives publishable listing candidates
- **THEN** they come from the site projections, with no local-table path available and no configuration option to select one

#### Scenario: Operator seeks to derive from local inventory
- **WHEN** an operator wants a storefront to derive candidates from local inventory
- **THEN** no configuration value produces that behavior

#### Scenario: Grouped capacity is used for publication
- **WHEN** a storefront publishes from the capacity-bucket projection
- **THEN** it treats grouped capacity as advisory publication input and never as an allocation target

### Requirement: Scheme-neutral storefront authorization

A storefront MUST authenticate publisher, buyer, administrator, and configured service-peer requests through the `arkhai.market-request-signature.v3` profile and MUST authorize complete principals against explicit roles and durable subject bindings selected by route, subject, and site context. Each proof MUST bind the caller role and principal, method, semantic operation, resource, audience, request ID, origin, signing instant, and body digest. The storefront MUST reserve `(principal, request_id)` durably and atomically before route dispatch, reject changed reuse, and resolve an exact retry as the route's declared exact-retry resolution says, never executing a conflicting mutation. It MUST NOT fall back from missing or invalid principal headers to an address in the body, configuration, query, listing, negotiation record, administrator key, or private-key field.

#### Scenario: Body claims the expected buyer address

- **WHEN** a request body names the expected buyer but its proof is missing or belongs to another principal
- **THEN** the storefront rejects the request before negotiation, settlement, fulfillment, or operator state changes

#### Scenario: Provisioning peer uses Ed25519

- **WHEN** an allowlisted Ed25519 service principal submits a valid signed response or callback
- **THEN** the storefront authenticates the configured peer and site binding without requiring an EVM identity

#### Scenario: Exact administrator retry follows a lost acknowledgement

- **WHEN** an administrator re-signs the same `admin_force_accept_negotiation` request with the same principal, request ID and origin after losing the response, within the retention
- **THEN** the storefront returns the recorded outcome without dispatching a conflicting mutation

#### Scenario: Exact retry of an administrator setter

- **WHEN** an administrator re-signs the same `admin_pause_listing` request after losing the response, the listing has been resumed since, and the retry arrives within the retention
- **THEN** the storefront answers the pause's recorded outcome under a fresh signed response without running it again, and the listing stays resumed

#### Scenario: A request ID is reused with changed content

- **WHEN** an authenticated caller reuses its request ID with a different body, role, operation, resource, or origin
- **THEN** the storefront rejects the request before handler dispatch and preserves the first reservation

#### Scenario: Storefront acknowledges an authenticated mutation

- **WHEN** an administrator or configured service peer completes an authenticated mutation
- **THEN** the storefront signs the response over its status, the request binding, storefront principal, signing instant, and body digest

### Requirement: Storefront authorization bindings are durable

Each VM-storefront administrator and each service peer MUST be a stable storefront-owned subject with one explicit role and one primary canonical principal. A service-peer subject MUST additionally retain its operator-owned site binding. Public configuration MAY seed an uninitialized subject, but after initialization it MUST cover every durably active principal and MUST NOT replace the durable primary principal, change the subject's role or site, overwrite a rotation overlap, or make one principal active for two subjects under the same authority. A bare-metal or API-credits administrator is configuration alone, as "Every storefront admits a list of administrator subjects" says: it holds no durable state and is admitted as configured.

A configured principal that durable state does not hold as active for its subject MUST NOT be activated by configuration, and MUST NOT prevent startup. The storefront MUST report each one, at startup as a warning and on its signed administrator status read as an entry of `identity.inactive_configured`, never on its unauthenticated liveness probes, naming its authority, its subject, the principal and its cause: `never_bound` when the principal was never bound to that subject, or `not_active` when it was bound and is now retired, disabled, or past its overlap. A subject whose entry is removed from configuration MUST stop being admitted in its role.

#### Scenario: Startup configuration is stale during rotation

- **WHEN** configuration omits a durably active overlap principal or names a different primary principal for an initialized administrator or service peer
- **THEN** storefront startup fails closed instead of overwriting the durable authorization state

#### Scenario: Service peer asserts another site

- **WHEN** an authenticated service peer supplies a `site_id` that differs from its durable subject binding
- **THEN** the storefront rejects the request without changing the peer, routing, capacity, fulfillment, or settlement state

#### Scenario: A second principal is configured under an initialized administrator

- **WHEN** configuration names an initialized administrator subject's durable primary and a second principal never bound to that subject
- **THEN** the storefront starts, the second principal is not admitted as an administrator, a startup warning names the subject and the principal, and the signed status read lists it in `identity.inactive_configured` with cause `never_bound`

#### Scenario: A rotated-out principal is left in configuration

- **WHEN** an administrator's or service peer's rotation has completed, its overlap has passed, and configuration still names the old principal beside the new primary
- **THEN** the storefront starts and reports the old principal with cause `not_active`

#### Scenario: An administrator is removed

- **WHEN** an administrator subject's entry is removed from configuration and the storefront restarts
- **THEN** a request signed by that subject's principal under the `admin` role is refused

### Requirement: Storefront-owned principals rotate with bounded overlap

The VM storefront MUST rotate its administrator subjects, and the VM and bare-metal storefronts their service-peer subjects, only from a registered primary principal through one canonical intent signed by both that principal and its replacement. It MUST apply an identical intent idempotently, bound the overlap duration, preserve primary, overlap, retired, disabled, and audit history, and accept both principals only during the recorded overlap. Retirement MUST name the applied rotation and old principal, and disablement MUST remain distinct from replacement. A bare-metal or API-credits administrator, configuration alone, changes principal by configuration: its subject names the old and the new principal while both are to be admitted, and the old principal stops being admitted when a restart's configuration no longer names it. Bare metal's identity routes MUST refuse a rotation naming one of its administrators as not registered.

#### Scenario: Administrator or service peer begins rotation

- **WHEN** a VM administrator's or a service peer's active and replacement principals provide valid proofs over the same unexpired subject, authority, nonce, and overlap intent
- **THEN** the storefront records the replacement as primary and the old principal as active only for the bounded overlap without changing the stable subject, role, or site

#### Scenario: Retirement names another rotation

- **WHEN** an administrator attempts to retire an old principal with a nonce that does not identify its applied rotation
- **THEN** the storefront rejects retirement and preserves the recorded authorization bindings

#### Scenario: A bare-metal administrator's key is replaced through configuration

- **WHEN** a bare-metal administrator subject names its old and a new principal, and after a restart names only the new
- **THEN** requests signed by either principal under the `admin` role are admitted while both are named, and afterwards a request signed by the old principal is refused

#### Scenario: A rotation names a bare-metal administrator

- **WHEN** a rotation intent names a bare-metal administrator subject
- **THEN** the storefront refuses it as not registered and changes nothing

### Requirement: Storefront principal is reused without exposing its key

Publication and negotiation MAY use one configured seller principal. Each marketplace authority MUST receive only a signer operation or signed proof and enforce its own role binding. Arkhai payment calls use separate owner-scoped account credentials. Storefront persistence and projections MUST NOT contain the seller's private credential or a Stripe provider identity.

#### Scenario: Storefront publishes a payment option

- **WHEN** the seller publishes `arkhai.payments.v1`
- **THEN** the option carries only public payee and payment policy while marketplace proof and payment credentials remain separate

### Requirement: Publication derives all ready settlement options

A storefront MUST preflight every enabled installed settlement registration and derive deterministic listing options from every ready mechanism in configured priority order and the seller's validated settlement publication clauses. A clause MUST NOT make a disabled or unready mechanism publishable. One unready mechanism MUST be suppressed with an operator-visible sanitized blocker while ready peers remain publishable. If no enabled ready mechanism has a valid publication clause, no option is derived: a VM or bare-metal candidate MUST be refused as "A compute candidate with no settlement option yields no listing" requires, and an API-credit listing MUST NOT be created; neither MAY mutate accepted negotiations or active settlement state.

#### Scenario: Arkhai payments is unready and Alkahest is ready

- **WHEN** both have publication clauses but payments configuration is unready
- **THEN** the storefront publishes the Alkahest option, omits the Arkhai payment option, and reports the mechanism blocker without provider detail

#### Scenario: Readiness returns after publication

- **WHEN** a previously suppressed mechanism becomes ready and its publication clause remains valid
- **THEN** reconciliation may add its deterministic option without changing listing identity or any already accepted Terms

#### Scenario: Clause names a disabled mechanism

- **WHEN** seller publication input names a mechanism whose typed configuration is disabled
- **THEN** publication rejects that clause without using it as an implicit enablement override

#### Scenario: No mechanism is ready for one candidate

- **WHEN** one VM pool's override names only an unready mechanism while another pool's clauses name a ready one
- **THEN** the first pool's candidates are refused, the second's publish, and no accepted negotiation or settlement state changes

### Requirement: Storefront owns seller settlement UX

Seller configuration, readiness, mechanism administration, and publication MUST be exposed through the storefront CLI and generated role config surface. Normal publication MUST derive options from mechanism-neutral settlement clauses and MUST NOT expose provider-, chain-, or escrow-specific flags. Mechanism administration MUST remain under `settlement <mechanism>`. The storefront CLI's publication command MUST run or preview a cycle of the storefront's publication loop through the storefront API rather than deriving or publishing listings itself. A mechanism kit MAY supply workflow primitives, but a separate provider-specific seller executable or top-level mechanism-specific publication flow MUST NOT be the normal marketplace entry point.

#### Scenario: Seller inspects all settlement mechanisms

- **WHEN** `market-storefront settlement status --json` runs
- **THEN** it returns the common status schema for every installed mechanism in configured order without a listing or financial side effect

#### Scenario: Seller publishes two mechanisms

- **WHEN** normal publication resolves valid Arkhai payment and Alkahest settlement clauses
- **THEN** the storefront derives both through their ready registrations without invoking a mechanism-specific publication command

#### Scenario: Seller runs the publication command

- **WHEN** a seller runs the storefront CLI's publication command
- **THEN** it runs or previews one cycle of the storefront's publication loop through the storefront API, and it reads no storefront database

### Requirement: Publication pricing is explicit per settlement clause

Every priced settlement publication clause MUST carry one asset-scoped decimal rate and unit: stated on the clause for a flat-priced listing, or composed for a shape-priced listing from the listing's own shape and its family rates in that clause's asset. The owning mechanism MUST normalize the rate to canonical integer minor or base units using authoritative asset scale, with exact arithmetic whatever the rate's number of significant digits, MUST reject a conversion that is not a whole number of units or exceeds `2**256 - 1`, and MUST include the normalized rate in deterministic option identity. A resource-level `min_price` or other untyped scalar MUST NOT be reused as the price of more than one mechanism, and a family rate in one asset MUST NOT price a clause in another.

#### Scenario: Dual listing uses equal human prices

- **WHEN** a seller explicitly publishes USD 2/hour and six-decimal-token 2/hour clauses for one resource
- **THEN** the resulting options carry 200 and 2000000 canonical units respectively and both display as 2 asset units/hour

#### Scenario: Dual listing omits one mechanism rate

- **WHEN** a resource has one valid mechanism clause and another enabled mechanism has no explicit rate-bearing clause
- **THEN** publication does not infer the missing mechanism's price from the first clause

#### Scenario: A rate has more significant digits than a fixed-precision context holds

- **WHEN** a clause's rate, stated or composed, has more than 28 significant digits and is not a whole number of the asset's base units
- **THEN** the mechanism refuses it rather than rounding it into an apparently exact value

#### Scenario: A shape-priced clause's asset has rates for some families only

- **WHEN** a shape-priced listing has a clause in an asset in which only some of the families its shape names have rates
- **THEN** that clause's rate is composed from those families alone, and no rate is taken from another asset's family rates

### Requirement: Settlement input uses the common clause contract

Configured defaults, pool-declared hints, storefront pool overrides, and reconciliation inputs that describe settlement options MUST parse to the same typed settlement-clause model before option derivation. Unknown fields, conflicting duplicate values, role-inapplicable fields, and malformed rates MUST fail the affected candidate without creating a partially interpreted option.

#### Scenario: A pool override's clauses replace settlement defaults

- **WHEN** a storefront pool override for one site's pool supplies complete settlement clauses
- **THEN** those clauses replace the configured defaults for that pool's listings and are validated through the same grammar and registrations

### Requirement: Publication pricing migration is preview-first and atomic

Storefront publication migration MUST support TOML configuration input through
explicit check and write modes. Check mode MUST produce a deterministic preview
without changing the source or creating a backup. Write mode MUST require a
backup, preserve an exact pre-migration copy, validate the complete proposed
document through the current structured clause model and every selected
mechanism's typed publication-input validator, and replace the source
atomically with restrictive permissions. A failed validation or write MUST
leave the source unchanged. Rechecking an already migrated input MUST be
idempotent.

Automatic conversion MUST occur only when one enabled mechanism, its asset
scale, and every legacy pricing input have one complete interpretation.
Dual-mechanism pricing, hidden reserves, per-model legacy pricing, a missing
asset scale, malformed legacy values, and any other ambiguous population MUST
be reported as conflicts without mutation. Migration MUST NOT guess units,
synthesize partial clauses, or reinterpret `min_price` or
`default_token_address` as a settlement rate or asset.

#### Scenario: Operator previews publication migration

- **WHEN** the operator runs check mode against a storefront TOML file
- **THEN** the tool reports the deterministic proposed changes and conflicts while the input bytes and backup set remain unchanged

#### Scenario: Unambiguous publication input is written

- **WHEN** one enabled mechanism and authoritative asset scale make every legacy price unambiguous and the operator requests write with backup
- **THEN** the tool fully validates the typed result, saves the exact original bytes, and atomically installs the restrictive-permission replacement

#### Scenario: Legacy pricing has competing interpretations

- **WHEN** dual mechanisms, hidden reserve pricing, per-model legacy pricing, or a missing scale could produce different clauses
- **THEN** check and write modes report the conflict and neither the source nor any existing backup is changed

#### Scenario: Generated clause fails typed mechanism validation

- **WHEN** a proposed migration contains an unknown field, invalid rate, unsupported asset, or invalid mechanism-owned input
- **THEN** migration fails before backup or mutation rather than persisting a partially validated document

### Requirement: Durable bindings govern multi-domain publication

Every storefront listing MUST have one immutable common mapping binding the listing ID, trusted site, explicit pool or Physical Resource provenance, offering mode, exact domain identity/version, collision-safe derivation identity, and public-safe versioned source envelope. Public `listing_resource.offering_mode` MUST equal the recorded offering mode. The published field, the durable binding, the projected pool declaration, and the capacity claim MUST all name that value `offering_mode`; no surface may use a second name for it. Pricing, settlement clauses, and seller policy remain on the generic listing; secret, provider, credential, SSH, and private result material MUST NOT enter the binding or the published listing.

A seller's published shape is a listing, not an offer. The published shape MUST be named `listing_resource`, and `offer` MUST be reserved for a negotiation message either party sends. No surface may accept a second spelling of the published shape, including a client attribute or a request field that holds it.

#### Scenario: One pool exposes VM and bare-metal modes

- **WHEN** a trusted pool declares both modes and both registered publication sources derive candidates
- **THEN** the storefront creates distinct VM and bare-metal listing/binding identities even when their site-local source identifiers are equal

#### Scenario: One declared mode is withdrawn

- **WHEN** the pool stops declaring one registered offering mode
- **THEN** publication closes only new-work listings for that mode while sibling listings and accepted records retain their original bindings

#### Scenario: Public mode conflicts with the contribution

- **WHEN** a normalized domain listing projects a `offering_mode` different from its registration or durable binding
- **THEN** the listing and binding transaction fails before registry publication or capacity mutation

### Requirement: Trusted listing mappings route to one site

A capacity-backed listing with a durable site mapping MUST route all capacity claims to exactly that configured site and pinned authority. Refusal, outage, missing trust, or mode disagreement at that site MUST fail closed and MUST NOT fan out to another site. An unbacked listing's durable site mapping records its origin and routes no capacity claim.

#### Scenario: A normalized listing disagrees with its binding

- **WHEN** a normalized domain listing projects an `offering_mode` different from its registration or durable binding
- **THEN** publication is refused rather than publishing a listing whose public mode disagrees with its provenance

#### Scenario: A published shape is submitted under the retired key

- **WHEN** a listing is submitted carrying the published shape under `offer_resource` or `offer`
- **THEN** it is rejected rather than accepted under a second spelling

#### Scenario: Another site could satisfy the claim

- **WHEN** the bound site refuses a capacity-backed listing's claim while another configured site has compatible capacity
- **THEN** the storefront reports the bound-site refusal and the other site receives zero calls

#### Scenario: An unbacked listing's origin site is unreachable

- **WHEN** the origin site recorded on an unbacked listing's binding is unreachable
- **THEN** no capacity claim is attempted at it or at any other site

### Requirement: Payment publication discloses mandate policy

VM, bare-metal, and API-credit storefronts supporting `arkhai.payments.v1` MUST publish ready payment clauses as independent `settlement_options` beside supported Alkahest alternatives. Every option MUST bind asset, rates, payee account, approval window, `adjudication` with its dispute window, and agreement-deposit setting. No Stripe funding profile or provider object MAY enter an option.

#### Scenario: A payment clause is ready

- **WHEN** a resource has a complete ready Arkhai payment clause and supported Alkahest terms
- **THEN** publication exposes distinct choices with independent rates and deterministic option IDs

#### Scenario: Payment policy is incomplete

- **WHEN** a clause lacks required payee, asset, approval window, dispute window, or deposit policy
- **THEN** publication rejects it without inferring values from an Alkahest price or mutating accepted deals

### Requirement: Domain payment publication respects domain capacity

Bare-metal payment publication MUST require a non-stale selected-site projection with exclusive allocation and supported SSH access; API-credit publication MUST use sellable quota for the named service. Pending payment MUST NOT renew an accepted capacity hold or select another site.

#### Scenario: A bare-metal site projection is stale

- **WHEN** a bare-metal storefront's selected-site projection is stale
- **THEN** it publishes no payment option for that site until a fresh projection shows exclusive allocation and supported SSH access

### Requirement: A listing's origin site is not its admission authority

Every storefront listing binding MUST record the site the listing originated from
and, separately, whether an admission authority stands behind it. The origin site
is populated for every listing including an unbacked one, because an unbacked
listing is projected from a site like any other.

The durable binding MUST carry an explicit backing discriminator rather than
encoding the category as an absent site or an absent field. The discriminator MUST
be covered by the binding's immutability guarantee so a listing cannot change
category after binding, and a binding written without it MUST be refused rather
than classified by a default.

Publication provenance MUST separate common listing identity — origin site,
offering mode, and source declaration identity — from admission provenance. Every
storefront operation that reserves, commits, activates, releases, or truncates
capacity, or schedules or dispatches against it, MUST pass through the listing's
binding and be refused by the binding's backing delegate before any site call unless
an admission authority stands behind the listing; no such operation MAY reach a site
without that guard. A refused admission MUST be reported as a conflict, distinct from
an identity fault such as an unknown site or a changed binding. Operations that
compare, copy, or carry listing identity MUST accept a binding of either backing.

#### Scenario: An unbacked listing binds

- **WHEN** a storefront publishes a listing derived from a pool declaring no admission authority
- **THEN** the durable binding records the origin site, the offering mode, the source declaration identity, and an explicit unbacked discriminator
- **AND** the binding is otherwise indistinguishable in shape from a capacity-backed listing's

#### Scenario: A binding names no backing

- **WHEN** a writer inserts a listing binding without a backing discriminator
- **THEN** the insert is refused rather than recorded as either value

#### Scenario: A bound listing's backing is changed

- **WHEN** a writer attempts to change a recorded binding's backing discriminator
- **THEN** the change is refused and the binding is unchanged

#### Scenario: An unbacked listing enters a negotiation

- **WHEN** a buyer opens a negotiation against an unbacked listing
- **THEN** the durable listing binding is copied to the negotiation thread with its origin site, offering mode, domain identity, and contract version
- **AND** no step of the negotiation lifecycle refuses the listing for lacking an admission authority

#### Scenario: A capacity operation receives an unbacked listing

- **WHEN** a reservation, commit, lease activation, release, scheduling, or dispatch operation is attempted for an unbacked listing
- **THEN** the operation is refused before any effect, so no reservation record is created with no authority behind it

#### Scenario: Recovery reserves for an accepted deal

- **WHEN** a storefront's fulfillment, fulfillment recovery, or administrator control reserves or commits capacity for a listing
- **THEN** the effect passes the listing binding's admission guard before reaching the listing's site

#### Scenario: An administrator reserves against an unbacked listing

- **WHEN** an administrator requests a reservation for a listing with no admission authority behind it
- **THEN** the request is refused as a conflict, not reported as an unconfigured site or a server error

### Requirement: Backing is declared by the projected pool

A storefront MUST resolve a listing's backing from the declared value on the
projected pool it derives from, reading that projected tag live at each point of
need and never caching it as storefront-local inventory. The backing discriminator
recorded on a listing's durable binding is derived from that value at publication
and is immutable; it is a storefront fact about a bound listing rather than a cached
copy of a site fact, and the two MUST NOT be conflated. Backing MUST NOT be inferred
from absent capacity data, an empty projection, or a stale generation.

A storefront MUST judge a projection's declarations jointly, per site and per
projection generation. A generation that projects pools, none of which carries either
the backing or the advertisement declaration, comes from a producer that predates them:
every pool in it MUST resolve as capacity-backed with delivery authorization serving
as advertisement authorization, reproducing the contract that applied before the
declarations existed, under one compatibility rule that is logged and reported in
the storefront's system status. That rule is retained until a future change acquires
a reliable signal that no producer relies on it; self-hosted sites may lag without
bound, so no release count is a meaningful removal condition.

In any other generation, a pool whose declarations are absent, malformed, or
violate a cross-declaration rule is unresolvable. An unresolvable pool MUST yield no
new listing candidates, and its existing listings MUST be neither closed nor
refreshed until it resolves, because an unknown declaration is not a withdrawn one.
Each unresolvable pool MUST be reported in the storefront's system status with the
reasons it could not be resolved.

#### Scenario: A producer predates the declarations

- **WHEN** a storefront ingests a site's projection generation in which no pool declares backing or advertisement authorization
- **THEN** every pool resolves as capacity-backed with delivery authorization serving as advertisement authorization
- **AND** the compatibility rule is logged and reported in system status
- **AND** listings previously derived from that site continue to publish unchanged

#### Scenario: A generation projects no pools

- **WHEN** a site's projection generation contains no pools
- **THEN** it is not read under the compatibility rule, and system status does not report the site as an older producer

#### Scenario: A producer omits a declaration for one pool

- **WHEN** a projection generation declares backing and advertisement for some pools and omits them for another it projects
- **THEN** the omitting pool is unresolvable rather than resolving to either value

#### Scenario: A producer emits only one of the two declarations

- **WHEN** a projection generation carries a backing declaration on some pool but no advertisement declaration on any
- **THEN** the generation is not read as an older producer's, and every pool lacking either declaration is unresolvable

#### Scenario: A declared backing value is unrecognized

- **WHEN** a projected pool declares a backing value outside the accepted set
- **THEN** that pool is unresolvable rather than falling back to a structural default

#### Scenario: An unresolvable pool has published listings

- **WHEN** a pool with open listings becomes unresolvable
- **THEN** no new listing is derived from it, its existing listings stay as they are, and system status names the pool and its problems
- **AND** when the pool resolves again its listings are reconciled against the resolved declarations

### Requirement: A listing advertises only a mode its pool authorizes

A listing a storefront derives from a site's resource-pool projection MUST offer only
an offering mode its Resource Pool declares advertisable, whether the listing is
capacity-backed or unbacked. The listing's offering mode continues to resolve from
the frozen contribution registration, and the public offer's mode MUST continue to
equal the recorded offering mode. VM and bare-metal publication both derive their
listings from that projection, and each resolves every pool it derives from through
the shared site declaration reader: a pool that does not declare the listing's mode
advertisable, or that declares itself disabled, yields no listing, and a pool whose
declarations do not resolve holds the listings derived from it — neither published,
closed, nor refreshed.

The pool's delivery authorization MUST continue to be rechecked at reservation,
scheduling, and provider dispatch, and those rechecks apply only to capacity-backed
listings because only they reach those layers.

#### Scenario: A pool authorizes advertisement but not delivery

- **WHEN** an unbacked pool declares a mode advertisable that its provider configuration does not prove deliverable
- **THEN** a listing derived from that pool may offer that mode
- **AND** no reservation, scheduling, or dispatch path is reachable for that listing

#### Scenario: A listing offers a mode its pool does not authorize

- **WHEN** candidate derivation would produce a listing offering a mode its pool does not declare advertisable
- **THEN** the candidate is refused rather than published

#### Scenario: A pool stops advertising bare metal

- **GIVEN** an open bare-metal listing derived from a pool
- **WHEN** that pool no longer declares `bare_metal` advertisable, or declares itself
  disabled, and the operator runs bare-metal publication
- **THEN** the listing closes as a withdrawn source

#### Scenario: A bare-metal pool's declarations do not resolve

- **GIVEN** a bare-metal listing derived from a pool
- **WHEN** a later projection generation leaves that pool unresolvable
- **THEN** the listing is neither closed nor refreshed until the pool resolves

### Requirement: A listing's identity is the physical resource it offers

A listing's identity MUST be the physical resource it offers: the supply it draws
from (site, and pool or Physical Resource), what the resource is (offering mode,
resource type and subtype, and categorical attributes), where it is (region), and how
much of it one listing offers (the enumerated quantity and every other declared
dimension the listing publishes). Every other published field — price and pricing
hints, settlement options, maximum duration, and service level — is a term of sale.

A listing commits only to the fields it publishes. A field a listing does not publish
is no commitment. Reconciliation MUST NOT add an identity field to a listing that did
not publish one, because that would make a new commitment under an existing listing
identity.

A change to a term of sale MUST update the listing in place and retain its identity. A
change to an identity field MUST NOT be applied to an existing listing in place. Where
the listing's derivation identity captures the changed field, the existing listing
closes and a newly derived listing is published. Where it does not, the existing
listing MUST close and MUST NOT reopen while its published value differs from its
source, and the refusal MUST be logged naming the source and the differing fields.

Capacity backing is not an identity field under this requirement: it is recorded on
the binding at creation and governed by the backing requirements.

#### Scenario: A term of sale changes

- **WHEN** the price or settlement options behind an open listing change
- **THEN** the listing is updated in place at the storefront and every registry, and retains its listing identity and derivation key

#### Scenario: An identity field outside derivation identity changes

- **WHEN** a declaration behind an open listing changes a published categorical attribute that the listing's derivation identity does not capture
- **THEN** the listing closes and is not reopened while the published value differs from the declaration
- **AND** the refusal is logged naming the declaration and the differing attribute

#### Scenario: A newly published field is absent from an existing listing

- **WHEN** publication begins emitting an identity field that an existing listing did not publish
- **THEN** the existing listing is neither closed nor updated to carry the field, because it made no commitment about it
- **AND** listings published afterwards carry the field

#### Scenario: A pool returns with the opposite backing

- **WHEN** a site's pool is recreated under an existing pool ID with backing opposite to the discriminator on listings bound from it
- **THEN** those listings close and are not reopened, and the refusal is logged naming the pool
- **AND** no replacement listing binds under their derivation identity

### Requirement: Source publication and capacity availability reconcile separately

Source-publication reconciliation MUST apply to every listing regardless of backing:
a removed or disabled source declaration MUST close the listings derived from it, and
a changed source declaration MUST be reflected in what is published according to the
listing identity requirement. A projected pool that declares itself disabled is a
disabled source. Source-publication reconciliation MUST re-derive open listings and
compare them with what is published, so that a change to a term of sale reaches an open
listing.

Every path that reopens a listing MUST apply the same comparison first: a listing whose
published identity differs from its source, or whose binding's backing disagrees with
its source's, MUST NOT be reopened by any path, including one driven by a capacity
event.

Capacity-availability reconciliation and its close-before-reopen sequencing MUST
apply only to capacity-backed listings. An unbacked listing's quantity is bounded by
what its source declares, never by availability, which is what its inexhaustibility
means; it is not an exemption from having its published state follow its
declaration.

An unbacked listing, like every listing, MUST be derived only from the site
projection. No storefront-local table may source its shape or capacity; its
storefront-local records are its listing row and its immutable binding. That
prohibition does not exempt it from source-publication reconciliation.

#### Scenario: An unbacked listing's source declaration is removed

- **WHEN** a capacity resource or pool an unbacked listing derives from is removed or disabled
- **THEN** the published listing closes

#### Scenario: An unbacked source is re-enabled

- **WHEN** a disabled declaration behind closed unbacked listings is enabled again with the same declared shape
- **THEN** those listings reopen under their original listing identities

#### Scenario: A declared shape change alters derivation identity

- **WHEN** a source declaration changes a field the derivation source envelope carries
- **THEN** the existing listing closes and a newly derived listing is published with a different derivation key
- **AND** the original binding row is unmodified

#### Scenario: A pool is disabled at its site

- **WHEN** a projected pool that open listings derive from declares itself disabled
- **THEN** those listings close

#### Scenario: A capacity release would reopen a diverged listing

- **WHEN** a capacity event makes a closed listing's slice available again while a published identity field of that listing still differs from its source
- **THEN** the listing is not reopened and the refusal is logged

#### Scenario: Capacity deltas do not reach an unbacked listing

- **WHEN** capacity-availability reconciliation runs, including after a settlement against an unbacked listing
- **THEN** no unbacked listing is closed, reopened, or resized by it

### Requirement: The seller's inventory guard checks a listing against its own source

Before every seller decision in a negotiation round, and before a buyer's or an
administrator's acceptance, the storefront MUST recheck every published field of the
listing that is sourced from its declaration or pool against that source: the listing's
own site and pool or Physical Resource, never a resource elsewhere. A categorical field
MUST equal its source and a quantity MUST fit the declared capacity. Fields whose
authority is the storefront are not rechecked. A buyer's exit MUST NOT be rechecked.

The storefront MUST additionally check that the listing's published quantity is
available only for a capacity-backed listing. For an unbacked listing it MUST NOT
consult availability or contact a site authority.

A declared-match failure MUST be reported with a reason distinct from an availability
failure, so a buyer and an operator can tell a shape the seller no longer declares
from capacity that is temporarily taken. A source the storefront cannot confirm MUST be
refused as retryable, distinct from both, for a seller decision that would counter or
accept and for any acceptance; a seller decision that independently rejects or exits
keeps its own reason.

A source the storefront derives from site projections is confirmed only when every projection
family the check reads is freshly confirmed — its most recent poll succeeded, within the
storefront's source-confirmation window, which defaults to three of its poll intervals — and is
accepted by the listing's domain. A family that is not held, whose latest poll failed, whose
confirmation is older than the window, or whose generation the domain refuses cannot confirm the
listing, and the check refuses as retryable. Publication may still derive from such a
generation, holding listings through an outage; a source check may not.

#### Scenario: An unbacked listing matches its declaration

- **WHEN** a buyer negotiates against an unbacked listing whose published fields match its enabled source declaration
- **THEN** the declared match passes without any availability read or site call

#### Scenario: A declaration no longer supports its listing

- **WHEN** a buyer negotiates against a listing whose source declaration has shrunk below, or been disabled beneath, its published shape
- **THEN** seller policy rejects with a declared-match reason rather than an availability reason

#### Scenario: Matching capacity exists only elsewhere

- **WHEN** a listing's own source no longer supports it but another pool or site holds matching available capacity
- **THEN** seller policy rejects the listing

#### Scenario: A backed listing matches but capacity is taken

- **WHEN** a capacity-backed listing matches its declaration but its published quantity is not available
- **THEN** seller policy rejects with the availability reason

#### Scenario: A fungible listing matches one member

- **WHEN** a buyer negotiates against a listing derived from a fungible pool whose enabled members declare different counts
- **THEN** the declared match passes only if some single enabled member has equal categorical attributes and declares at least the published quantity

#### Scenario: A dry-run evaluation applies the same checks

- **WHEN** a seller evaluates a proposal against a listing without opening a negotiation
- **THEN** the evaluation applies the same declared match and, for a capacity-backed listing only, the same availability check as a negotiation round

#### Scenario: An acceptance follows a change at the source

- **WHEN** a buyer accepts a seller's counter, or an administrator force-accepts, after the listing's source stopped supporting it or its capacity was taken
- **THEN** the acceptance is refused with the declared-match or availability reason and nothing is recorded

#### Scenario: The source cannot be confirmed

- **WHEN** the listing's site cannot be reached, does not verify, or has not supplied the projection the storefront reads
- **THEN** an opening or round the seller would counter or accept, and any acceptance, is refused as retryable and nothing is recorded

#### Scenario: A buyer exits while the source cannot be confirmed

- **WHEN** a buyer exits a negotiation whose listing's site cannot be reached
- **THEN** the exit is recorded without a site call

#### Scenario: One family a check reads is stale

- **WHEN** a buyer negotiates against a fungible VM listing whose site's resource-pool family is
  freshly confirmed while its capacity-bucket family's latest poll failed
- **THEN** the round is refused as retryable, rather than judged on the stale bucket counts

#### Scenario: The loops are held past the confirmation window

- **WHEN** an operator holds the lifecycle loops, trading stays enabled, and a buyer negotiates
  after the source-confirmation window has passed since the last poll
- **THEN** the round is refused as retryable, and succeeds once the operator steps the
  site-projection loop

#### Scenario: An unbacked listing's site is stale

- **WHEN** a buyer negotiates against an unbacked listing whose site's most recent projection poll failed
- **THEN** the round is refused as retryable, although the retained generation still declares the listing's source

### Requirement: A listing's published shape comes from its source declaration

A listing's published compute shape is derived from the shape its source declaration carries,
and a VM listing's is its listing shape; whether it is published is decided against its source
declaration, for capacity-backed and unbacked listings alike.
Nothing in publication verifies that shape against hardware, and this requirement makes no
claim that it does.

Derivation MUST NOT substitute a value for a quantity a declaration does not carry. A
declaration that omits the quantity a domain's default shapes are enumerated by (for VM, the
GPU count) MUST yield no default shape, and a declaration that declares that quantity as zero
likewise yields none; neither is reported on its own account. A VM member that declares no
GPUs remains a member: it is judged for every shape its pool states, like any other member.
A pool that states no listing shapes, has at least one enabled member, and none of whose
enabled members declares a positive GPU count MUST yield no listing and MUST be reported once
in the storefront's system status, naming the site and pool and saying that the VM default
generates GPU shapes only and that the pool must state its listing shapes. A pool with no
enabled member is not reported on this account, since stating shapes would not change what it
publishes. A declaration whose quantity is malformed, or a projected
member that does not state its resource kind, MUST be treated as unresolvable and reported:
it yields no new listing and its existing listings are held. In a fungible pool one
unresolvable member holds every listing derived from the pool, because which shapes its
members are feasible for cannot be decided without it; in a specific-resource pool it holds
only its own.

Where a listing is capacity-backed, whether its shape is published additionally follows the
availability its site projects, so a pool's published set moves as capacity is reserved and
released. An unbacked fungible pool's default shapes range up to the largest single
member's declared quantity, never a sum across members, because a reservation would land on
one member. A listing's own quantities never move: availability decides only whether it is
published. An unbacked listing has no availability to bound it and no reservation consumes
it; that difference is carried by the listing's published backing and MUST NOT be encoded a
second time in a separate published field.

#### Scenario: A declaration omits the enumerated quantity

- **WHEN** a pool states no listing shapes and one of its enabled members declares a GPU
  count and model while another carries no GPU count
- **THEN** the default shapes come from the GPU member, and nothing is reported about the
  member that carries no GPU count

#### Scenario: A pool whose members declare no GPUs states no shapes

- **WHEN** a pool states no listing shapes and has enabled members, none of which declares a
  GPU count
- **THEN** no VM listing is derived from it, listings previously derived from its default
  shapes close, and system status reports the pool once, saying it must state its listing
  shapes

#### Scenario: A declaration declares zero

- **WHEN** a source declaration declares a GPU count of zero
- **THEN** it yields no default shape and no report is made about it

#### Scenario: An unbacked listing's published quantity does not move

- **WHEN** any number of buyers settle against an unbacked listing
- **THEN** its published quantity is unchanged, because no reservation consumes it

#### Scenario: A listing's quantities do not follow availability

- **WHEN** reservations consume part of a capacity-backed member from which a listing is
  published, and the member is still feasible for its shape
- **THEN** the listing stays open with its quantities unchanged

### Requirement: A backing change closes and republishes

A listing's backing is fixed for the life of its durable binding. Where the supply
behind a listing moves between backed and unbacked, the existing listing MUST close
and a new listing MUST bind with its own durable identity and its own backing
discriminator.

An implementation MUST NOT attempt an in-place update of a listing's backing, in
either the durable binding or the published payload. Every domain MUST compare a
listing's bound backing with the backing its source now declares before any other
comparison, on every refresh, every reopen, and every source check, and a mismatch
MUST close an open listing and refuse any reopen or refresh. Backing MUST be neither
an identity field nor a term of sale, because a pool re-created under the same
identifier with the opposite backing yields a candidate under the same derivation
identity.

#### Scenario: Supply moves from unbacked to backed

- **WHEN** the supply behind an unbacked listing is moved to a pool declaring capacity backing
- **THEN** the unbacked listing closes and a new listing binds with a distinct durable identity and a capacity-backed discriminator
- **AND** the original binding row is unmodified

#### Scenario: A pool is re-created with the opposite backing

- **WHEN** a pool is removed and re-created under the same identifier with the opposite backing, and publication derives a candidate under an open listing's derivation identity
- **THEN** that listing closes rather than refreshing in place, and it is reopened by no path

#### Scenario: A source check finds the backing changed

- **WHEN** a seller decision rechecks a listing whose source now declares the opposite backing
- **THEN** the check reports a declared mismatch

### Requirement: An unbacked listing publishes only settlement options its domain does not fulfil through capacity

Every domain whose listings are admitted against capacity MUST declare, on each
settlement stage it composes, whether settling through that stage's mechanism delivers
through the domain's capacity-backed fulfillment. The declaration MUST be required of
every stage, so a stage that does not make it cannot be composed, and MUST NOT
default.

Publication MUST NOT give an unbacked listing a settlement option whose mechanism its
domain fulfils through capacity. Such options MUST be dropped from an unbacked
candidate with an operator-visible notice naming the pool and the dropped mechanisms.
An unbacked candidate left with no settlement option MUST yield no listing, with the
same notice. Capacity-backed candidates are unaffected.

This is decided by how the domain composes each mechanism, so no pool-level or
listing-level field names a settlement mechanism.

#### Scenario: Every composed mechanism fulfils through capacity

- **WHEN** an unbacked candidate's resolved settlement clauses name only mechanisms its domain fulfils through capacity
- **THEN** no listing is derived from it and an operator notice names the pool and the dropped mechanisms

#### Scenario: One mechanism settles without fulfillment

- **WHEN** an unbacked candidate's resolved clauses name one mechanism its domain fulfils through capacity and one it does not
- **THEN** the listing publishes only the option whose mechanism does not reach capacity-backed fulfillment, and the notice names the dropped mechanism

#### Scenario: A backed candidate names the same mechanisms

- **WHEN** a capacity-backed candidate's resolved clauses name mechanisms its domain fulfils through capacity
- **THEN** every ready option publishes as before

#### Scenario: A stage omits the declaration

- **WHEN** a domain composes a settlement stage that does not declare whether it delivers through capacity
- **THEN** the stage cannot be constructed, and the storefront does not start

### Requirement: Publication runs as a controllable storefront lifecycle loop

The VM storefront, alone or within the combined compute-family storefront, and the
bare-metal storefront MUST each run their domain's publication in their own process as a
timer-driven lifecycle loop on the storefront's lifecycle controller. Each cycle derives
candidates from its configured sources, publishes new listings, refreshes open listings,
closes listings whose source no longer supports them, holds listings whose source is
unresolvable, and reopens listings reconciliation closed, subject to the listing identity
comparison. A change in a site's resource-pool projection generation, observed by the
storefront's per-site projection state, MUST wake the loop.

The loop MUST be held by the storefront's lifecycle pause like every other storefront
loop, without affecting trading. While held, an operator MUST be able to run exactly one
cycle — the cycle the timer runs, not an alternate transition — and to preview one: a
preview MUST report every publish, refresh, close, reopen, and hold the cycle would
perform with its reason, MUST apply none of them, and MUST report the same result when
repeated.

The loop MUST publish through the storefront's own services. A publication command
MUST reach the loop only through the storefront's API and MUST NOT read or write the
storefront's database directly.

The loop MUST build only the publication sources of the domains it publishes. A
storefront may register several domains whose publication runs in different places;
each publisher names the domains it builds, and naming one no registration carries
MUST fail before any source is built.

#### Scenario: A site declares new supply

- **WHEN** a site's projection gains an advertisable pool with enabled declarations and the loop is not held
- **THEN** the storefront publishes the derived listings without any operator command

#### Scenario: The loop is held

- **WHEN** the lifecycle loops are held and a site's projection changes
- **THEN** no listing is published, refreshed, closed, or reopened until an operator runs a cycle or resumes the loops

#### Scenario: An operator previews a cycle

- **WHEN** an operator previews a publication cycle twice without an intervening change
- **THEN** both previews report the same planned actions and reasons, and no listing, binding, or registry publication changed

#### Scenario: A storefront registers another domain beside the one its loop publishes

- **WHEN** a storefront registers both the domain its loop publishes and another whose publication runs elsewhere
- **THEN** each cycle builds only the loop's own domain's sources and completes

#### Scenario: An operator runs one cycle while held

- **WHEN** an operator runs one publication cycle while the loops are held
- **THEN** exactly the actions a preview reported are applied and the loops remain held

#### Scenario: A bare-metal site declares new supply

- **WHEN** a site's projection gains a pool advertising `bare_metal` with an enabled declaration and the bare-metal storefront's loop is not held
- **THEN** the storefront publishes the derived listing without any operator command

#### Scenario: An operator runs the bare-metal publication command

- **WHEN** an operator runs `bare-metal-storefront publish` against a running storefront
- **THEN** the command runs one cycle through the storefront's administrator API and reports it, and opens no database itself

### Requirement: A seller's close is durable

Every close of a listing MUST record whether its seller or reconciliation closed it,
and a closed listing MUST NOT be recorded without that reason. Reopening a listing
MUST clear it. A later close of a listing its seller closed, by any write, MUST keep
the seller as its reason.

No reconciliation path — a capacity event, the publication loop, or any other — MUST
reopen a listing its seller closed, and publication MUST NOT bind a replacement listing
under that listing's derivation identity. A seller MUST be able to reopen a listing
they closed, after which it is reconciled like any open listing. A seller request to
reopen a listing reconciliation closed MUST be refused with a conflict naming the
reason, because its source does not currently support it.

#### Scenario: A seller closes a listing

- **WHEN** a seller closes an open listing and a later capacity event or publication cycle finds its slice available
- **THEN** the listing stays closed and no replacement listing is published for that slice

#### Scenario: A seller reopens a listing they closed

- **WHEN** a seller resumes a listing they closed
- **THEN** it reopens, its closure reason is cleared, and it is published and reconciled like any open listing

#### Scenario: A seller tries to reopen a reconciliation close

- **WHEN** a seller resumes a listing that reconciliation closed
- **THEN** the request is refused with a conflict naming the closure reason and the listing is unchanged

#### Scenario: Reconciliation closes a listing its seller already closed

- **WHEN** reconciliation writes a close for a listing its seller closed
- **THEN** the listing's closure reason remains the seller, and no later reconciliation reopens it

#### Scenario: A close names no reason

- **WHEN** a writer closes a listing without recording who closed it
- **THEN** the write is refused

### Requirement: Registries converge on each listing's local status

This requirement governs VM, API-credit, and bare-metal publication.

For those, a listing's local status is the publication decision and its registries
follow it. A new listing MUST be recorded locally, with its durable binding, before any
registry is told of it, so no registry can hold a listing the storefront has no record
of. A close or reopen MUST change the local listing before any registry is told, and a
local change that fails MUST be reported to its caller with no registry told — a
seller's close is reported as retryable. Each registry's outcome for every publish,
close, and reopen MUST be recorded durably. Every publication pass — each VM
publication cycle, each API-credit capacity reconciliation, and each run of the
bare-metal publication command — MUST then resend, to each configured registry whose
recorded outcome disagrees with its listing's local status, exactly what that status
implies — a close for a closed listing, and for an open one the listing republished and
reopened — and to no other registry. A registry still unreachable stays recorded as
diverged for the next pass.

#### Scenario: A registry misses a close

- **WHEN** a listing closes locally and one of its registries fails the close
- **THEN** the next publication pass sends the close to that registry alone

#### Scenario: A registry misses a reopen

- **WHEN** a listing reopens locally and one registry fails to reopen it
- **THEN** the next publication pass republishes and reopens the listing at that registry alone

#### Scenario: A local close fails

- **WHEN** the local close of a listing fails
- **THEN** no registry is told, and a seller's close is reported as retryable with the listing unchanged

#### Scenario: A new listing's local record fails

- **WHEN** publication derives a new listing and recording it locally fails
- **THEN** no registry is told of the listing

#### Scenario: A bare-metal registry that missed a close is repaired by the next run

- **GIVEN** a bare-metal listing closed locally whose registry close failed
- **WHEN** the operator runs bare-metal publication again
- **THEN** the close is resent to that registry, and to no other

### Requirement: Every VM listing is a listing shape

Every VM listing MUST be a listing shape: a family-grouped capability shape in the compute
family's vocabulary. A bare-metal listing's shape is derived from its Physical Resource's
declaration rather than chosen, and is governed by the bare-metal requirements below. API-credit
listings are not listing shapes. A pool's VM
shapes MUST come from exactly one source, in this precedence:

1. The storefront's override for that site and pool, when it states shapes.
2. Otherwise, the pool's own `listing_shapes` hint for the listing's offering mode.
3. Otherwise, the VM domain's default shape generator.

A stated list MUST replace the lower sources as a whole, together with any constraints its
shapes carry. A stated shape MAY carry constraints inline on its quantity fields; the
listing's shape is the stated shape's base shape, which holds each field's offer, and its
constraints govern only admissibility (see "A VM listing's admissibility resolves per
listing"). How many of a shape a pool can serve MUST be derived from its capacity
declarations, and MUST NOT be declared or published.

**The VM default.** The VM domain's default generator MUST yield, for each GPU model among a
pool's enabled members, one shape per GPU count from one to the largest declared GPU count
among that model's members that the storefront's configured default admits for that model,
choosing those counts from the admissibility kit's admissible values rather than generating
and filtering. With no configured default every such count is admitted. Each such shape MUST
declare the GPU family only, and a member declaring no GPU count and model yields none. A VM
shape MAY state no GPUs; a shape stating no GPUs is published only from a stated list. A
fungible VM pool MUST publish one listing per feasible shape. A specific-resource VM pool MUST
publish one listing per member per shape that member is feasible for.

**Commitment.** A VM listing MUST publish every quantity and attribute its shape declares,
flattened through the domain's schema, and MUST NOT publish a quantity its shape does not
declare. The capacity claim built from a VM listing MUST request exactly its shape's
quantities. A VM listing commits only to what its shape declares. For a dimension its shape
omits it makes no commitment, and what is provisioned for that dimension is the site's to
decide. A constraint on a dimension its shape omits commits nothing on that dimension. A
bare-metal listing commits differently: it sells one whole unit held exclusively,
and its shape describes what that unit contains (see "A bare-metal listing sells one whole
unit").

#### Scenario: A site declares shapes for a pool

- **WHEN** a pool's projected `listing_shapes` hint lists two VM shapes and the storefront
  has no override for that site and pool
- **THEN** the storefront publishes one listing per feasible shape, each carrying its shape's
  GPU count, GPU model, and every other declared quantity, and publishes no default shapes
  for the pool

#### Scenario: The storefront replaces a pool's shapes

- **WHEN** the storefront's override for a site and pool states one shape while the pool's
  hint states two
- **THEN** only the override's shape is published for that pool

#### Scenario: A pool states no shapes

- **WHEN** neither the storefront's override nor the pool's hint states shapes for a pool
  whose enabled members all declare one GPU model, and the storefront configures no
  default constraint
- **THEN** the pool publishes one listing per GPU count its members make feasible, each
  carrying GPU count and model and no other dimension, as its listings did before shapes

#### Scenario: The default generator meets a configured default

- **WHEN** a pool states no listing shapes, its members hold 8 GPUs, and the storefront's
  configured default bounds `gpu.count` to at most 4
- **THEN** the default generator yields shapes of 1 to 4 GPUs and nothing is reported

#### Scenario: A pool's members declare different GPU models

- **WHEN** a fungible pool without stated shapes holds members declaring two different GPU
  models
- **THEN** the default generator yields each model's GPU counts as separate shapes, and each
  listing names the model of the members that are feasible for it

#### Scenario: A shape omits memory

- **WHEN** a VM shape declares GPU count, GPU model, and vCPU count but no memory family
- **THEN** its listing publishes no `ram_gb`, its capacity claim requests no memory, and any
  memory provisioned for the resulting VM is the site's to decide

#### Scenario: A pool states a shape with no GPUs

- **WHEN** a pool's hint states `{cpu: {count: 16}, memory: {gib: 64}}` and a member without
  GPUs is feasible for it
- **THEN** its listing publishes `vcpu_count: 16` and `ram_gb: 64` and no GPU field, and its
  capacity claim requests vCPUs and memory and no GPU

#### Scenario: A GPU host's spare capacity sells as a VM without GPUs

- **WHEN** a pool states a shape with no GPUs and its only member is a GPU host whose
  declared vCPU and memory fit the shape
- **THEN** the shape is published from that member, and its reservations consume the host's
  vCPU and memory and none of its GPUs

#### Scenario: A stated shape carries constraints

- **WHEN** a pool's hint states a shape with `gpu.count` `{offer: 1, max: 4}` and
  `memory.gib` `{max: 512}`
- **THEN** its listing publishes a GPU count of 1 and no `ram_gb`, and its capacity claim
  requests one GPU and no memory

#### Scenario: Eight single-GPU VMs from one host

- **WHEN** a fungible pool whose one member declares eight GPUs lists a one-GPU shape
- **THEN** the storefront publishes one listing for that shape, and successive reservations
  against it each reserve one GPU and the shape's other quantities until the member cannot
  admit another

### Requirement: A listing shape is published only where a source member is feasible for it

A shape MUST be publishable only where a member of its source satisfies the capacity claim
its listing would produce under the site authority's exported resource-feasibility
predicate:

- for a fungible pool, some single enabled member;
- for a specific-resource pool, that member.

**Declared and available capacity.**
- Feasibility MUST be judged against the member's declared capacity.
- For a capacity-backed listing the shape MUST additionally be feasible against current
  availability. For a fungible pool that availability is sourced from grouped capacity data
  when it has loaded for the site, and otherwise from the member's own projected
  availability.
- A member whose availability is not reported is unknown rather than empty and MUST be judged
  on its declared capacity.
- An unbacked listing MUST be judged on declared capacity alone.

**Feasibility is not admission.** Publication does not establish that a reservation will be
admitted; the site authority's reservation remains the final admission boundary. A published
listing MAY be refused at reservation for a reason the resource-feasibility predicate does not
evaluate, such as the pool provider's host requirement, holds over the requested lease
window, or a physical-host conflict.

**When no member is feasible.**
- A stated shape that no member is feasible for MUST yield no listing and MUST be reported in
  the storefront's system status, naming the site, the pool, the shape, and what was not
  feasible.
- A default shape that no member is feasible for against declared capacity MUST be reported
  once per pool, naming the claim attribute that no enabled member declares. A default shape
  that fails only against current availability MUST NOT be reported.
- Publication MUST NOT shrink a shape to make it feasible, and MUST NOT substitute another
  source's shapes for a stated list with an infeasible shape.
- A pool whose shape hint the domain cannot read MUST yield no new listing, MUST be reported,
  and its existing listings MUST be held rather than closed.

The seller's inventory guard MUST apply the same feasibility check to a listing's declared
match.

#### Scenario: An override names a model the pool does not have

- **WHEN** a storefront override lists a shape whose GPU model no enabled member of the pool
  declares
- **THEN** no listing is published for that shape and system status reports it, naming the
  model as what was not feasible

#### Scenario: A declaration shrinks beneath a published shape

- **WHEN** a member's declared memory falls below the memory of a shape published from it
  and no other member is feasible for the shape
- **THEN** the listing closes through source reconciliation and the infeasible shape is
  reported

#### Scenario: A backed shape's memory is taken

- **WHEN** a capacity-backed shape's GPUs are free on a member but the member's available
  memory is below the shape's
- **THEN** the shape is not publishable from that member

#### Scenario: A pool's region exists only as a pool hint

- **WHEN** a pool's `region` is stated only in its `region` hint and none of its enabled
  members declares a `region` attribute
- **THEN** the pool publishes no listing, and system status reports once for the pool that no
  member declares the claimed region

#### Scenario: A published listing is refused at reservation

- **WHEN** a listing is published because a member is feasible for its shape, and the site
  refuses the reservation for a reason feasibility does not evaluate
- **THEN** the refusal stands, and publication is not treated as having guaranteed admission

#### Scenario: A pool's shape hint cannot be read

- **WHEN** a pool's `listing_shapes` hint for the VM mode contains a family or field outside
  the VM vocabulary
- **THEN** no new listing is derived from the pool, its existing listings are held, the pool
  does not fall back to the default generator, and system status reports the problem

### Requirement: A VM pool that states no region holds its listings

Every VM listing MUST publish `region` from its pool's `region` hint, which is the only
source: no storefront override states it and nothing stands in for an absent hint. A
pool whose `region` hint is absent or is not a non-empty string MUST be held by
publication: it yields no new listing, publication neither refreshes nor closes its
existing listings, and both the publication run and system status report the pool. A
missing region is a declaration to repair, not a withdrawn source. Region does not bear
on capacity, so availability reconciliation MUST continue to close such a pool's
capacity-backed listing when its slice is no longer available.

#### Scenario: A pool states no region

- **WHEN** a pool advertising the VM mode carries no region hint
- **THEN** no VM listing is derived from it, and the publication run and system status name
  the pool

#### Scenario: A pool with published listings loses its region

- **GIVEN** an open VM listing derived from a pool
- **WHEN** a later projection generation carries no region hint for that pool
- **THEN** publication neither closes nor refreshes the listing until the pool states a region

#### Scenario: A regionless pool's capacity is taken

- **GIVEN** an open capacity-backed VM listing whose pool carries no region hint
- **WHEN** its slice is no longer available
- **THEN** availability reconciliation closes the listing

### Requirement: A VM listing's derivation identity includes its shape

**Identity.**
- Every VM listing's derivation identity MUST include a canonical digest of its shape, taken
  over the family-grouped form rather than the flattened field names, whichever source
  produced the shape.
- Its durable binding MUST record the shape in the current source envelope version.
- A stored listing's derivation identity MUST be read from its binding rather than
  recomputed from its published fields.
- A change to a pool's shapes MUST therefore close listings under a withdrawn shape and
  publish listings under a new one.

**Listings bound before shapes.** A listing bound under the earlier envelope, which carries
no shape, MUST NOT be reopened, and while open MUST close through source reconciliation.

**Seller state carries across.** Before any lifecycle loop runs, the storefront MUST carry a
seller's close and a seller's pause from each such listing to the listing bound for its
equivalent default shape:
- a listing its seller closed MUST have its successor bound closed by its seller and
  unpublished;
- a paused listing MUST have its successor bound paused.

The carry-over MUST be idempotent.

#### Scenario: A shape is edited

- **WHEN** a pool's only listed shape changes its memory from 64 to 96 GiB
- **THEN** the listing for the 64 GiB shape closes and a listing with a distinct derivation
  key is published for the 96 GiB shape, leaving the original binding row unmodified

#### Scenario: A site declares the shape its pool published by default

- **WHEN** a pool publishing a default one-GPU shape gains a `listing_shapes` hint stating
  exactly that shape
- **THEN** the listing keeps its derivation key and is neither closed nor republished

#### Scenario: A storefront upgrades

- **WHEN** a storefront whose listings were bound before shapes starts for the first time
  with shapes
- **THEN** each open earlier listing closes once and a listing for its equivalent shape
  publishes under a shape-bearing derivation key

#### Scenario: A seller-closed listing crosses the upgrade

- **WHEN** a listing its seller closed was bound before shapes
- **THEN** after upgrade the listing for its equivalent default shape is closed by its
  seller, is not published, and no reconciliation reopens it until the seller does

#### Scenario: A paused listing crosses the upgrade

- **WHEN** an open, paused listing was bound before shapes
- **THEN** after upgrade the listing for its equivalent default shape is paused and withheld
  from registries until the seller resumes it

### Requirement: Storefront pool overrides are the only override tier

A storefront's per-pool overrides MUST be stored durably, keyed by site, pool, and offering
mode. Each override belongs to exactly one offering mode and MUST be validated by the market
that serves that mode; a write for a mode no market serves MUST be refused. An override MAY
state its market's commercial terms, settlement clauses, and listing shapes. An override
MUST NOT state region or capacity backing, and its offering mode MUST NOT be defaulted. A field an override leaves unset MUST fall
through to the next precedence tier. Listing shapes and settlement clauses MUST each replace
the lower tier's list as a whole, and an empty shape list or an empty settlement-clause list
MUST be refused.

The site-scoped store is the storefront's only override tier: a storefront MUST NOT hold a
second, pool-keyed commercial override record beneath it, and a value the store does not
state resolves from the pool's own projected hint and then the storefront's configured
default.

Every listing-derivation path that computes a listing's derivation identity, including
source reconciliation and the inventory guard, MUST resolve the override tier, so that
publication and reconciliation derive the same listings.

An override MUST outlive the projection of its pool. The storefront's system status MUST
report every stored override in exactly one state, judged against the projection its
listings are derived from:

- `site_unconfigured` when the storefront does not configure the override's site;
- `unknown` when the site is configured but no projection of it is held;
- `orphaned` when the projection derived from holds no such pool;
- `applied` otherwise.

A site with no projection held MUST NOT make an override `orphaned`, because the pool's
absence is not known. An orphaned override has no effect. When its pool returns, the
override MUST apply again.

#### Scenario: One pool is overridden for two offering modes

- **WHEN** overrides are stored for the same site and pool under two offering modes
- **THEN** each applies only to that mode's listings and is validated by that mode's market

#### Scenario: No market serves the override's mode

- **WHEN** an administrator writes an override for an offering mode no installed market
  serves
- **THEN** the write is refused without contacting the site and nothing is stored

#### Scenario: Two sites name a pool identically

- **WHEN** overrides are stored for pool `gpu` at site `a` and at site `b`
- **THEN** each applies only to listings derived from its own site's pool

#### Scenario: A pool at a non-home site is overridden

- **WHEN** an override states an SLA for a pool at a site other than the storefront's first
  configured site
- **THEN** listings derived from that pool publish the overridden SLA

#### Scenario: A pool disappears and returns

- **WHEN** a pool with an override leaves its site's projection and later reappears
- **THEN** the override is retained and reported as orphaned while the pool is absent, and
  applies again once the pool is projected

#### Scenario: A site's projection has not loaded

- **WHEN** an override names a configured site whose projection the storefront has never
  loaded
- **THEN** system status reports the override as unknown rather than orphaned, and nothing
  is closed or published for it

#### Scenario: An override shapes a pool's listings

- **WHEN** an override states a shape for a pool and a publication cycle has published it
- **THEN** a later capacity reconciliation derives the same listing and does not close it

#### Scenario: A home-site pool has no override

- **WHEN** a home-site pool has no site-scoped override and the storefront was upgraded from a
  version that held a pool-keyed legacy override record for it
- **THEN** each commercial field resolves from the pool's hint and then the configured
  default, no legacy value is applied, and system status reports no legacy value in effect

### Requirement: Storefront pool overrides are written against the site's live projection

A storefront MUST expose authenticated administrator operations to replace, read, list, and
delete a pool override. They MUST address the site, pool, and offering mode in the request
body or query rather than the path, and MUST bind them into the signed resource with an
unambiguous encoding. Replacement MUST replace the whole record. Deletion MUST be idempotent.

Before accepting a replacement, the storefront MUST refuse:

- a site it has not configured;
- a structurally invalid record, including a shape outside the domain's vocabulary;
- asking rates its domain cannot read, judged exactly as publication reads them, so an
  accepted write never later holds the pool.

It MUST then fetch that site's resource-pool projection live through the site's
authenticated client, not from its cache:

- a pool absent from the live projection MUST be refused;
- an unreachable site, or a response that does not verify, MUST be refused as retryable,
  with a reason distinct from an absent pool;
- a pool present in the live projection MUST be accepted even when its declarations are
  unresolvable.

A shape no member of the live projection is feasible for MUST NOT cause refusal. The
response MUST report feasibility per shape against that live projection and identify the projection generation it
used. After accepting a write, the storefront MUST cause its held projection of that site to
refresh, without writing the live result into the held state itself, and MUST cause its
publication loop to run. A failed refresh MUST NOT fail the accepted write.

#### Scenario: The pool is unknown to the site

- **WHEN** an administrator writes an override for a pool the site's live projection does
  not contain, while the storefront's cached projection still lists it
- **THEN** the write is refused and nothing is stored

#### Scenario: The site is unreachable

- **WHEN** an administrator writes an override while the named site cannot be reached
- **THEN** the write is refused as retryable, naming the site as unavailable rather than the
  pool as unknown

#### Scenario: An override's shape is feasible nowhere

- **WHEN** an administrator writes an override whose only shape no member of the live
  projection is feasible for
- **THEN** the override is stored, the response reports the shape as infeasible, and
  the next publication cycle publishes no listing for it

#### Scenario: A shape outside the vocabulary

- **WHEN** an administrator writes an override whose shape names a family or field the
  domain does not define
- **THEN** the write is refused without contacting the site

#### Scenario: An override states a rate its domain cannot read

- **WHEN** an administrator writes an override whose asking rate names a shape outside
  the domain's vocabulary, a period this version does not accept, or a shape another
  entry already prices
- **THEN** the write is refused without contacting the site

#### Scenario: A bare-metal override is accepted between runs

- **WHEN** an administrator writes an override for a bare-metal pool while the loops are
  not held
- **THEN** the write is stored and reported, the site's held projection is refreshed,
  and the woken publication loop publishes under it

### Requirement: A site whose projection is not held holds its listings

A storefront MUST treat a configured site whose resource-pool projection holds no value as
unknown, not empty: every listing derived from that site MUST be held, neither closed nor
refreshed, until the site's projection holds a value. A site whose projection is not held
MUST NOT yield listings from any other source in its place.

#### Scenario: The storefront starts while a site is unreachable

- **WHEN** a storefront with open listings from a site restarts while that site cannot be
  reached, and a publication cycle runs
- **THEN** those listings stay open, and none is closed as having lost its source

#### Scenario: No site's projection is held

- **WHEN** no configured site's projection holds a value and a publication cycle runs
- **THEN** no listing is derived and no listing is closed

#### Scenario: The site returns

- **WHEN** the unknown site's projection loads
- **THEN** its listings are reconciled against it as usual

#### Scenario: A bare-metal site is unreachable during a publication run

- **GIVEN** open bare-metal listings derived from a site
- **WHEN** a bare-metal publication cycle runs while that site's projection holds no value
- **THEN** those listings stay open and unchanged, and the cycle reports the site as unknown
- **AND** every other configured site is reconciled as usual

### Requirement: An operation that changes a site's capacity reconciles against that site's current projection

A storefront operation that changes a site's capacity and reconciles listings inline (an
administrator reservation, a fulfillment event, or a failure action that releases capacity)
MUST refresh its cached projection of that site before reconciling. It MUST reconcile
against the same projection publication derives from. Its response MUST report the
listings its own change closed or reopened.

The refresh belongs to the operation: it MUST NOT start or advance any background loop. A
failed refresh MUST NOT fail the operation; reconciliation then uses the last generation
the storefront holds.

#### Scenario: A reservation makes a larger listing infeasible

- **WHEN** an administrator reserves two of a member's four GPUs while the storefront's
  loops are paused
- **THEN** the reservation's response reports the listings whose shapes no longer fit as
  closed, and keeps open those that still fit

#### Scenario: A later reservation does not report an earlier one's closes

- **WHEN** a second reservation at the same site follows the first
- **THEN** its response reports only listings its own reservation made infeasible, and none
  the first reservation already closed

### Requirement: A bare-metal listing's shape is derived from its declaration

Every bare-metal listing MUST carry a family-grouped capability shape derived from the
capacity declaration of the Physical Resource it offers, through the compute-family schema
and the shared capability-shape utility:

- its quantities MUST be the declared capacity dimensions other than `units`;
- its attributes MUST be the declared attributes the schema names;
- no other declared attribute is shape input.

A machine without GPUs declares no GPU count and no GPU model, and its shape states no GPUs.

A declaration that cannot be read this way MUST be treated as unresolvable: it yields no new
listing, its existing listing is held, and the publication run reports it naming the
declaration. That covers:

- a capacity dimension outside the schema;
- a quantity that is not a positive integer, including a GPU count of zero;
- a GPU count without a GPU model, or a GPU model without a GPU count;
- a declaration stating no dimension other than `units`;
- a `units` dimension other than exactly one.

Publication-only data the site copies into the bare-metal view MUST NOT be a source of shape
fields.

A bare-metal listing MUST NOT read a pool's `listing_shapes` hint. A pool stating one for
bare metal MUST be reported as not applicable.

#### Scenario: A Physical Resource declares its hardware

- **WHEN** a Physical Resource declares capacity `{units: 1, gpu_count: 8, ram_gb: 2048}` and
  the attribute `gpu_model: H200`
- **THEN** its listing's shape is `{gpu: {count: 8, model: H200}, memory: {gib: 2048}}`

#### Scenario: A Physical Resource declares no GPUs

- **WHEN** a Physical Resource declares capacity `{units: 1, vcpu_count: 64, ram_gb: 512}` and
  no GPU model
- **THEN** its listing's shape is `{cpu: {count: 64}, memory: {gib: 512}}`, and the listing
  publishes no GPU field

#### Scenario: Two Physical Resources declare the same dimensions

- **WHEN** two Physical Resources in one pool declare identical dimensions
- **THEN** each publishes its own listing, and both listings carry the same shape

#### Scenario: A declaration names no GPU model

- **WHEN** a Physical Resource declares a GPU count but no `gpu_model` attribute
- **THEN** no listing is derived from it, any listing previously derived from it is held,
  and the run names the declaration and the missing field

#### Scenario: A declaration states only the machine

- **WHEN** a Physical Resource declares capacity `{units: 1}` and nothing else
- **THEN** no listing is derived from it, and the run names the declaration

#### Scenario: Hardware stated only for publication

- **WHEN** a declaration states its GPU model only inside its bare-metal publication
  configuration
- **THEN** that value is not published, the declaration is unresolvable for its missing
  model, and the run reports the ignored publication field

### Requirement: A bare-metal listing publishes its shape where the compute schema reads it

A bare-metal listing MUST publish its shape's quantities and attributes as top-level fields
of the listing resource under the compute family's flat names, so that the compute
registry schema's dimension filters evaluate bare-metal listings as they evaluate VM
listings.

It MUST publish `region` from its pool's `region` hint. A pool with no non-empty string
region hint MUST be held: its resources yield no new listing, its existing listings are
neither closed nor refreshed, and the run reports the pool.

A bare-metal listing MUST NOT publish its hardware in a nested mapping beside the top-level
fields.

#### Scenario: A buyer filters compute supply by GPU model

- **WHEN** a buyer queries a compute registry for a GPU model that a published bare-metal
  listing's Physical Resource declares
- **THEN** the bare-metal listing is returned

#### Scenario: A buyer filters by GPU count

- **WHEN** a buyer queries a compute registry for listings with at least eight GPUs
- **THEN** a bare-metal listing whose Physical Resource declares eight GPUs is returned

#### Scenario: A pool states no region

- **WHEN** a pool advertising bare metal carries no region hint
- **THEN** no bare-metal listing is published from it and the run reports the pool

### Requirement: A bare-metal listing's derivation identity includes its shape

A bare-metal listing's derivation identity MUST be its site, pool, Physical Resource, and a
canonical digest of its shape taken over the family-grouped form, and its durable binding
MUST record the shape digest. A Physical Resource anchors at most one open listing at a time.
A change to its declared shape MUST close its listing and publish a listing under a new
derivation key, leaving the original binding unmodified.

A listing bound under a derivation identity that carries no shape digest matches no
candidate, and MUST close through source reconciliation. It MUST NOT be reopened.

#### Scenario: A declared dimension is corrected

- **WHEN** a Physical Resource behind an open listing changes its declared memory from
  1024 to 2048
- **THEN** that listing closes and a listing with a distinct derivation key publishes for
  the new shape

#### Scenario: A storefront upgrades

- **WHEN** a bare-metal storefront whose listings were bound without a shape digest runs
  publication
- **THEN** each such open listing closes as a withdrawn source and a listing for the same
  Physical Resource publishes under a shape-bearing derivation key in the same run

### Requirement: A bare-metal listing sells one whole unit

A capacity-backed bare-metal listing MUST be held by exclusive allocation of one unit
of its Physical Resource. Its capacity claim MUST request exactly one `units` and MUST
carry exactly the attributes its shape states, so that admission matches the published
attributes; a shape stating no attribute yields a claim carrying none, which still selects
its Physical Resource. Its shape's quantities describe what that unit contains, and MUST NOT
be requested dimension by dimension. An unbacked bare-metal listing constructs no capacity
claim.

The claimed attributes MUST come from the storefront's trusted record of the accepted
listing, never from buyer input. A trusted record that carries no claimed attributes at all,
rather than an empty set of them, MUST refuse the claim.

An administrator's reservation of a capacity-backed bare-metal listing MUST construct the
same claim, pinned to the listing's Physical Resource. Each attribute the administrator
requires MUST equal the value that claim carries under the same name, its `resource_id`
and its `dimensions` included: scalar values in the string form the claim holds them in,
structured values exactly, in type as well as value. A reservation requiring anything the
claim does not carry MUST be refused as a conflict without asking the site, and MUST NOT
change the claim the site receives. A reservation requiring no attribute reserves the
listing's claim as constructed.

#### Scenario: A declaration changes model after acceptance

- **WHEN** a buyer accepts a capacity-backed bare-metal listing published with
  `gpu_model: H200`, and its Physical Resource's declaration is changed to another model
  before reservation
- **THEN** the site refuses the reservation

#### Scenario: A machine without GPUs is reserved

- **WHEN** a buyer accepts a capacity-backed bare-metal listing whose shape states no
  attribute
- **THEN** its claim requests one `units` of its Physical Resource with no attribute, and the
  site admits it

#### Scenario: An unbacked listing is accepted

- **WHEN** a buyer accepts an unbacked bare-metal listing
- **THEN** no capacity claim is constructed

#### Scenario: An administrator re-reserves a released machine by its resource

- **WHEN** an administrator reserves a capacity-backed bare-metal listing whose Physical
  Resource has been released, requiring that listing's `resource_id` and
  `dimensions: {units: 1}`
- **THEN** the site receives the listing's claim pinned to that Physical Resource and
  returns a reservation

#### Scenario: An administrator requires what the claim does not carry

- **WHEN** an administrator reserves a capacity-backed bare-metal listing requiring another
  `resource_id`, `dimensions: {units: 2}`, or `dimensions: {units: true}`
- **THEN** the reservation is refused as a conflict and the site is not asked

### Requirement: Bare-metal opening rechecks its listing against its source

Whenever a bare-metal storefront rechecks a listing against its source, it MUST re-derive
the listing's shape and region from the resource-pool projection it holds for the
listing's own site, at its bound pool and Physical Resource, after accepting that
generation's bare-metal views as publication accepts them, and MUST NOT fetch that
projection from the site to do so. It MUST refuse with a declared-match reason when any of
these hold:

- the shape digest differs from the binding's;
- the region differs from the published region;
- the Physical Resource is absent, disabled, or no longer projected under its bound pool;
- the site projects the Physical Resource, enabled in a pool admitting bare metal, with the
  problems that kept it from building a bare-metal view, which the storefront's record of
  the refusal names.

For a capacity-backed listing it MUST refuse with the availability reason when the held
projection's bare-metal view shows the Physical Resource unavailable; an unbacked listing
is never refused for availability. It MUST refuse as retryable, for either backing, when
the projection it holds for the site has no value, is not freshly confirmed, or has a
generation whose bare-metal views are refused, or when no site authority is configured. A
generation is freshly confirmed when its most recent poll succeeded within the storefront's
source-confirmation window, so the availability and declarations a recheck relies on lag
the site by at most that window; admission at the site remains authoritative.

#### Scenario: A declaration shrinks beneath its listing

- **WHEN** a buyer opens a negotiation on a bare-metal listing whose Physical Resource now
  declares fewer GPUs than it published
- **THEN** the opening is refused with a declared-match reason

#### Scenario: The Physical Resource is taken

- **WHEN** a buyer opens a negotiation on a capacity-backed bare-metal listing whose
  Physical Resource is reserved by another deal, as the held projection shows
- **THEN** the opening is refused with the availability reason

#### Scenario: The site builds no view for the listing's resource

- **WHEN** a buyer opens a negotiation on a bare-metal listing whose Physical Resource the
  held projection carries with a `publication_view_problems` entry for the bare-metal view
- **THEN** the opening is refused with a declared-match reason, and the storefront's record
  of the refusal names the site's problem

#### Scenario: An unbacked listing's resource reads as unavailable

- **WHEN** a buyer opens a negotiation on an unbacked bare-metal listing whose resource's
  capacity reads as consumed
- **THEN** the opening is not refused for availability

#### Scenario: An unbacked listing's resource moves to another pool

- **WHEN** a buyer opens a negotiation on an unbacked bare-metal listing whose Physical
  Resource the held projection now places in a pool other than its bound pool
- **THEN** the opening is refused with a declared-match reason

#### Scenario: The site's projection is not held

- **WHEN** a buyer opens a negotiation on a bare-metal listing whose site's projection the
  storefront does not hold
- **THEN** the opening is refused as retryable, and the site is not called

#### Scenario: The held generation is stale

- **WHEN** a buyer opens a negotiation on a bare-metal listing whose site's most recent
  projection poll failed, so the storefront holds only an earlier generation
- **THEN** the opening is refused as retryable, and the earlier generation confirms nothing

#### Scenario: The held generation's confirmation has expired

- **WHEN** a buyer opens a negotiation on a bare-metal listing whose site's generation is still
  `loaded` but was last confirmed longer ago than the source-confirmation window, because no
  poll has run since
- **THEN** the opening is refused as retryable, until a poll confirms the site again

#### Scenario: The held generation is refused

- **WHEN** a buyer opens a negotiation on a bare-metal listing whose site's held generation
  carries a bare-metal view naming a different pool than its container
- **THEN** the opening is refused as retryable

### Requirement: A listing's asking rate is declared per shape

A compute listing MAY publish the rate its seller is asking for the listing's shape,
as an `asking_rate` object in the listing's published `pricing`, carrying `amount`,
`asset`, and `period`. The rate prices one listing shape: listings of different
shapes from the same pool carry independently declared rates, and a rate MUST NOT be
decomposed per capacity dimension.

The rate MUST resolve through this precedence, highest first:

1. The storefront's site-scoped pool override for the listing's site, pool, and
   offering mode, when it states asking rates.
2. Otherwise, the `asking_rates` declaration on the Resource Pool the listing derives
   from, read from the site's projection.
3. Otherwise, no asking rate.

Each tier states rates as a list of entries, each naming the capability shape it
prices. An entry applies to the listing whose shape has the same canonical digest.
An override's list MUST replace the pool's list as a whole; an empty override list
MUST be accepted and MUST mean that no listing of that pool publishes an asking rate.
An override is available for a pool at any site the storefront publishes for.

No storefront configuration default MAY supply an asking rate. Every published rate
is either the declaration of the listing's origin pool or an explicit override for
that site and pool, so a storefront publishing for several seller sites never
advertises its own blanket price as another site's.

A listing whose shape no applicable entry prices MUST publish normally with no
asking rate. An entry naming a shape the pool does not publish has no effect and MUST
be reported in the storefront's system status.

A storefront MUST publish only a complete rate: all three fields present, `amount`
exact positive decimal text without an exponent, `asset` an opaque identifier matching
the asset pattern the asking-rate contract declares ("A storefront publishes only asking-rate assets
the registry admits"), and `period` a unit this version accepts, which is `hour` alone.

The asking rate MUST NOT participate in any shape digest or derivation identity.

#### Scenario: A pool prices each of its shapes

- **WHEN** a pool publishes a 1-GPU and an 8-GPU shape and declares a rate for each
- **THEN** each listing publishes the rate declared for its own shape

#### Scenario: A shape is priced nowhere

- **WHEN** a pool publishes a shape that neither its declaration nor an override prices
- **THEN** that listing publishes normally with no asking rate

#### Scenario: The storefront overrides a remote site's rate

- **WHEN** the storefront's override for a pool at a site other than its first
  configured site states an asking rate for one of the pool's shapes
- **THEN** that listing publishes the override's rate and not the pool's declaration

#### Scenario: The storefront withholds every rate

- **WHEN** the storefront's override for a pool states an empty asking-rate list
- **THEN** no listing of that pool publishes an asking rate, whatever the pool declares

#### Scenario: A storefront configures pricing defaults

- **WHEN** a pool declares no asking rates, no override states any, and the storefront
  configures negotiation-floor or settlement defaults
- **THEN** no listing of that pool publishes an asking rate

### Requirement: A malformed asking-rate declaration holds its pool

A pool `asking_rates` declaration or an override's asking rates that the storefront
cannot read MUST hold every listing of that pool — neither published, closed, nor
refreshed — and MUST be reported in the storefront's system status. It is unreadable
when an entry's shape is outside the offering mode's vocabulary, when two entries
price the same shape, or when any entry's amount, asset, or period is invalid.

An unreadable declaration MUST NOT fall through to a lower tier or to no rate. An
absent declaration and a malformed one are different: falling through would silently
drop a price the seller believes they advertised ([`adversarial-design.md`, "Omission states no commitment"](../../../docs/guidance/engineering/adversarial-design.md#omission-states-no-commitment)). A declaration stated as `null`,
for the whole `asking_rates` key or for one offering mode, is malformed, not absent.

#### Scenario: A declaration names an unknown shape field

- **WHEN** a pool's asking-rate entry names a shape field the offering mode does not
  define
- **THEN** that pool's listings are held and the storefront reports the declaration
  unreadable

#### Scenario: A rate uses an unsupported period

- **WHEN** a declaration or override quotes a rate per a period other than `hour`
- **THEN** that pool's listings are held rather than published with or without the rate

#### Scenario: A declaration is stated as null

- **WHEN** a pool states `asking_rates` as `null`, or states `null` for the listing's
  offering mode
- **THEN** that pool's listings are held rather than published without a rate

#### Scenario: Two entries price one shape

- **WHEN** two entries in one list name shapes with the same canonical digest
- **THEN** that pool's listings are held rather than either rate being chosen

### Requirement: The asking rate is a listing attribute, not a settlement option rate

No settlement option, escrow term, or accepted obligation MAY be constructed from a
published asking rate, and an agreed amount MUST remain absent rather than zero until
one is negotiated. This constrains what the system builds from the number, not how
far a buyer should trust it: like every published field, an asking rate is a seller
assertion, and nothing in the marketplace verifies any of them.

A listing MAY publish an asking rate and also advertise a rate inside a settlement
carrier — an accepted escrow's rate slots or a settlement option's rates. The two
MUST be treated as independent carriers: a mechanism rate governs what the runtime
constructs for that mechanism, and the asking rate governs nothing. They MUST NOT be
required to agree, and where they disagree neither corrects the other.

Neither may be derived from the other. A storefront MUST NOT populate an asking rate
from a rate advertised in a settlement carrier, and MUST NOT write an asking rate
into a settlement option, escrow term, or obligation. Deriving it in either direction
would make the field's provenance unreadable, and it is undefinable for a listing
advertising escrows in several assets.

A storefront MAY derive an asking rate from a seller's negotiation-side rate
structure where the seller's declared policy says so, once such a structure exists;
the structure does not replace, subsume, or reinterpret the published asking rate.

A listing whose only settlement option is under a mechanism declining scalar
participation carries no mechanism rate. Such a listing MUST still be able to publish
an asking rate. Asking rates MUST be available to backed and unbacked listings alike.

#### Scenario: A deal is agreed against a listing carrying an asking rate

- **WHEN** a negotiation concludes against a listing publishing an asking rate
- **THEN** the agreed amount comes from the negotiation
- **AND** the published asking rate does not constrain or supply it

#### Scenario: A listing carries both an asking rate and an escrow rate

- **WHEN** publication builds a candidate whose shape has an asking rate and whose
  settlement configuration advertises escrow rates
- **THEN** both appear in the published listing
- **AND** the asking rate is not populated from, reconciled against, or written into
  any settlement carrier

#### Scenario: The two published rates disagree

- **WHEN** a listing's asking rate differs from the rate advertised in its settlement
  carrier
- **THEN** publication is not refused on that ground

#### Scenario: A rateless mechanism carries a declared asking rate

- **WHEN** a listing's only settlement option is under a mechanism declining scalar
  participation and its shape has an asking rate
- **THEN** the listing publishes the asking rate and the option remains rateless

### Requirement: An asking-rate change refreshes the listing in place

An asking rate is a term of sale under the requirement that a listing's identity is
the physical resource it offers. Changing the amount, asset, or period that applies
to a listing MUST refresh the listing in place at the storefront and every registry,
retaining its identity and derivation key. Removing the rate that applies to a
listing MUST refresh it without an asking rate; it remains discoverable and becomes
absent from rate-bounded queries.

A rate change MUST NOT close a listing and publish it under a new identity.

#### Scenario: A seller changes a declared rate

- **WHEN** the rate declared for a published shape changes
- **THEN** the listing is refreshed carrying the new rate under its existing identity

#### Scenario: A seller removes a declared rate

- **WHEN** the entry pricing a published shape is removed
- **THEN** the listing is refreshed without an asking rate
- **AND** it remains discoverable while absent from rate-bounded queries

#### Scenario: The storefront overrides a declared rate

- **WHEN** an override starts stating a different rate for a shape the pool already
  prices
- **THEN** the listing is refreshed carrying the override's rate under its existing
  identity

### Requirement: Bare metal joins the site-scoped pool-override store

A bare-metal storefront MUST contribute a market vocabulary for the `bare_metal` offering
mode to the site-scoped pool-override store, and MUST serve the same authenticated
administrator operations, under the same signed operations and resources, as every
storefront that serves overrides.

The bare-metal vocabulary is:

- settlement clauses;
- the terms `min_duration_seconds` and `max_duration_seconds`;
- asking rates, resolved as every compute listing's asking rate is.

A bare-metal override MUST NOT state listing shapes. An override's settlement clauses
replace the storefront's configured publication clauses for that site's pool as a
whole. Each of its duration bounds replaces its configured counterpart independently,
as configuration overlays do, and the effective pair a listing would publish MUST be
ordered. A write whose minimum exceeds the effective maximum MUST be refused. Because
configuration can change after a write, publication MUST also check the effective
pair, holding the pool's listings and reporting the conflict rather than publishing
an unordered pair or failing the cycle.

A bare-metal storefront's command line MUST offer the same replace, read, list, and delete
operations through its administrator API, with the offering mode never defaulted, and MUST
NOT read or write its database to do so.

A stored bare-metal override that cannot be read MUST hold its pool's listings, neither
publishing, closing, nor refreshing them, and MUST be reported; configuration MUST NOT speak
for a pool whose override exists but cannot be read.

A bare-metal storefront's override status MUST be judged against the resource-pool projection
it holds for the override's site. A site whose projection the storefront does not hold is
`unknown`. The storefront MUST NOT persist a projection generation for override status.

#### Scenario: A bare-metal override is written

- **WHEN** an operator writes an override for a pool at a configured site in the
  `bare_metal` offering mode
- **THEN** bare metal validates it, and it applies only to that site's pool's bare-metal
  listings

#### Scenario: A bare-metal override states a shape

- **WHEN** an operator writes a `bare_metal` override that states listing shapes
- **THEN** the write is refused without contacting the site

#### Scenario: An operator writes a bare-metal override from the command line

- **WHEN** an operator runs the bare-metal storefront's override command with a record for
  the `bare_metal` mode
- **THEN** the command sends it through the administrator API, which checks it against
  the site's live projection, and prints the stored override

#### Scenario: An override minimum exceeds the configured maximum

- **WHEN** an operator writes a bare-metal override stating only a minimum duration
  above the storefront's configured maximum
- **THEN** the write is refused, naming the effective maximum

#### Scenario: Configuration falls below an accepted override

- **WHEN** an override's minimum was accepted and the configured maximum is later set
  below it
- **THEN** the next publication cycle holds that pool's listings and reports the
  conflict

#### Scenario: A stored bare-metal override cannot be read

- **WHEN** a publication cycle finds a stored override for a pool that cannot be decoded
  or read in the bare-metal vocabulary
- **THEN** the pool's listings are held rather than published under configured terms,
  and the cycle reports why

#### Scenario: Status while a site's projection is held

- **WHEN** a bare-metal storefront holds a projection of the override's site that contains
  the override's pool
- **THEN** the override is reported as applied, and as orphaned once a held generation no
  longer contains the pool

#### Scenario: Publication runs from the command

- **WHEN** an operator runs `bare-metal-storefront publish`, which runs one cycle through the
  storefront's administrator API, while the storefront holds a projection of the override's
  site containing its pool
- **THEN** the running storefront reports the override as applied, with no generation
  recorded for the purpose

#### Scenario: Status before the first run

- **WHEN** a bare-metal storefront reports override status before it holds a projection of
  the override's site, including just after a restart
- **THEN** the override is reported as unknown

### Requirement: Shape-resolvable commercial rates

A storefront MUST let a seller state a rate per unit per time unit for each capacity family
its domain's pricing projection names, in an asset, under the family it prices, in one nesting
shared by the configured default, the pool's pricing hint, and the storefront's pool override.
The domain's pricing projection MUST name, for each priced family, the one quantity it is priced
by and, where the family is priced per attribute value, that attribute; which families are keyed
MUST NOT be inferred from the schema. Within one family, a tier's rate list MUST replace lower
tiers' lists as a whole, and each family MUST resolve independently of the others. A family rate
MUST be positive decimal text; a zero rate MUST be refused.

A VM listing for which any family resolves a non-empty rate list is **shape-priced**: each of its
settlement clauses names mechanism, asset, and mechanism input, and for each clause whose
mechanism negotiates a scalar amount the storefront composes the clause's rate by evaluating the
listing's own shape against the family rates in that clause's asset. A clause whose mechanism
declines the scalar is published rateless in either mode. Otherwise the listing is
**flat-priced**: a clause's own rate is the listing's rate whatever its shape, and a stated flat
rate MUST NOT be reinterpreted as a rate for any one family.

A family the listing's shape does not name MUST NOT contribute to its price. A family its shape
names with no rate in a clause's asset MUST contribute nothing to that clause's price, and the
storefront MUST report it as included without a rate; no family is required to have a rate. A
candidate MUST be refused, with a reason naming the asset, when a scalar-negotiating clause's
composed rate is zero, so that no listing is published or negotiated free; and, with a reason, when
a shape-priced clause also states its own rate.

#### Scenario: A configuration states no family rates

- **WHEN** a storefront's tiers resolve no family rates for any listing and every clause rate
  converts exactly
- **THEN** every listing is flat-priced and publishes the same settlement options, with the same
  option identities, as a storefront without family-rate support

#### Scenario: A shape-priced listing composes its rate

- **WHEN** a listing of two H100 GPUs, sixteen vCPUs, and 128 GiB of memory resolves rates of 80 per
  card-hour, 0.5 per vCPU-hour, and 0.05 per GiB-hour in one asset
- **THEN** its clause in that asset publishes a rate of 174.4 per hour

#### Scenario: A family without a rate is not charged

- **WHEN** a shape-priced listing's shape names 64 GiB of memory and no tier states a memory rate in
  a clause's asset
- **THEN** that clause's rate is composed from the other families' rates, the listing publishes,
  and the storefront reports memory as included without a rate in that asset

#### Scenario: A listing would be free in an asset

- **WHEN** no family a shape-priced listing's shape names has a rate in a scalar clause's asset
- **THEN** the candidate is refused with a reason naming the asset, and nothing is posted to a
  registry

#### Scenario: Rates resolve from different tiers per family

- **WHEN** one family's rates are stated by a storefront override and another's are available only
  as a configured default
- **THEN** each family resolves independently from its own highest available tier

#### Scenario: A shape omits a family the seller prices

- **WHEN** a shape-priced listing's shape omits a family for which rates resolve
- **THEN** that family contributes nothing to the listing's price

#### Scenario: A shape-priced clause states its own rate

- **WHEN** a shape-priced listing's clause also states a rate
- **THEN** the candidate is refused with a reason, and neither source is chosen silently

#### Scenario: A published asking rate is present

- **WHEN** a listing also publishes a listing-level asking rate
- **THEN** that asking rate is neither read as a family rate nor reinterpreted as one, and no
  family rate is read as the asking rate

### Requirement: An unreadable family rate holds its pool

A family rate list that a tier states and the storefront cannot read MUST NOT be treated as absent:
the pool MUST be held, so its listings keep their last-published terms and nothing is published or
refreshed from it until the rate is readable. The storefront MUST report, per held pool, the tier,
family, and problem in the derivation report its system status serves. A malformed family rate in
the storefront's own configured defaults MUST prevent the storefront from starting.

#### Scenario: A pool hint states an unreadable rate

- **WHEN** a pool's hint states a memory rate the storefront cannot read and the storefront's
  configured default states a memory rate
- **THEN** the pool is held rather than priced from the configured default, its open listings keep
  their last-published terms, and system status names the hint, the family, and the problem

#### Scenario: A configured default states an unreadable rate

- **WHEN** the storefront's configured defaults state a family rate that cannot be read
- **THEN** the storefront refuses to start, naming the setting

### Requirement: Price aggregation is replaceable

Deriving a price from a shape and one asset's family rates MUST occur behind a replaceable
aggregation interface that the domain selects; operator configuration MUST NOT select it. The
interface MUST return an exact price in the asset's display units per time unit, computed without
binary floating point and without rounding. Converting that price to base units is the consumer's
step, under the consumer's stated rule. No consumer of a price MAY reconstruct or assume a total by
combining individual family rates and quantities directly, and evaluation MUST be callable outside
the negotiation path.

#### Scenario: A domain selects a different aggregation

- **WHEN** a domain selects a different price aggregation
- **THEN** prices change accordingly with no change to negotiation, publication, or settlement
  code paths

#### Scenario: A consumer needs a shape's price

- **WHEN** any component needs the price of a shape
- **THEN** it obtains it through the aggregation interface rather than by multiplying a family's
  rate by its quantity

#### Scenario: A price has more significant digits than a fixed-precision context holds

- **WHEN** family rates and quantities produce a price with more than 28 significant digits
- **THEN** the aggregation returns that price exactly

### Requirement: A shape-priced listing records the rates that could price a revised shape

A shape-priced listing MUST record, on the storefront's generic listing record, every family's
resolved rate list for the listing — including families its own shape omits — and the storefront's
listing read MUST return it; a flat-priced listing records none. The record is a term of sale: a
change MUST refresh the listing in place, and the record MUST NOT be hashed into the listing's
identity, its shape digest, or any settlement option's identity. A settlement option's identity
MUST continue to cover its rates, so a change that alters a listing's composed rate changes that
option's identity while the listing's identity is unchanged. Publication to a registry MUST carry
each settlement option's composed rate for the listing's own shape in its option, and the recorded
rates as the listing's `pricing.rate_structure`, under the requirement that a listing's
listing-level prices are published in one pricing object.

#### Scenario: A family rate changes

- **WHEN** a shape-priced listing's composed rate changes while its shape and source do not
- **THEN** the listing keeps its identity, its options carry the new composed rate under new
  option identities, and its storefront listing read returns the new rates

#### Scenario: A rate changes for a family the listing's shape omits

- **WHEN** a GPU-only shape-priced listing's resolved memory rate changes
- **THEN** the listing is refreshed in place with the new recorded rate, and its composed rate and
  option identities are unchanged

#### Scenario: A listing is published to a registry

- **WHEN** a shape-priced listing is published
- **THEN** the registry receives the listing's settlement options with their composed rates in the
  existing option fields, and every recorded family's rates in `pricing.rate_structure`

### Requirement: A VM listing's admissibility resolves per listing

The VM storefront SHALL resolve each listing's admissibility policy from two tiers, highest
first: the constraints its stated shape carries, from whichever source stated it, and the
storefront's configured default for the VM mode, `[admissibility.defaults.vm]` in the
listing shape's family nesting and field syntax, which states no offer. Absent and empty
both mean no default. It SHALL split each
stated shape and resolve the tiers through the admissibility kit with the VM domain's
schema, labelling each tier, and SHALL NOT read a constraint itself. Under the `min`/`max`
merge a listing MAY replace a configured default's value, including with a wider one, and
SHALL NOT remove it. A generated shape's policy SHALL be the configured default alone. A
field no tier constrains SHALL NOT be constrained by admissibility. An override's shapes
SHALL NOT merge with the hint's constraints. The resolved policy is the storefront's own;
site admission is not changed by it. A malformed configured default SHALL prevent the
storefront from starting. The storefront SHALL parse the configured default once and
supply the same declaration to publication, the default generator, and the override
write check.

#### Scenario: A listing narrows the configured default

- **WHEN** the configured default bounds `gpu.count` from 1 to 16 and a stated shape gives
  `gpu.count` `{offer: 1, max: 4}`
- **THEN** that listing's resolved range for `gpu.count` is 1 to 4

#### Scenario: A listing widens the configured default

- **WHEN** a stated shape states a larger maximum for a field than the configured default
- **THEN** the stated shape's maximum applies

#### Scenario: The configured default fills a field the listing leaves unconstrained

- **WHEN** a stated shape does not constrain `memory.gib` and the configured default does
- **THEN** the configured default's bound applies to `memory.gib` for that listing

#### Scenario: An override's shape does not inherit the hint's constraints

- **WHEN** the pool's hint constrains `gpu.count` on its shapes and the storefront's
  override states a shape that constrains nothing
- **THEN** the override's listing is constrained only by the configured default

#### Scenario: No tier constrains a field

- **WHEN** no tier states a constraint for a field
- **THEN** admissibility does not constrain that field

### Requirement: A VM listing whose admissibility cannot be computed closes

The storefront SHALL read a stated list's base shapes before its constraints. Where any
entry's base shape cannot be read with the VM domain's schema, including because a
constraint mapping without an offer removed a required field, the list is unreadable and
the pool SHALL keep the existing hold. Where every base shape can be read but a listing's
constraints cannot — a constraint on an attribute or an undefined field, or a key the
storefront's kit does not define — or its tiers resolve to an empty range, or its base
shape is stated twice with different constraints, the storefront cannot compute its own policy for that
listing and SHALL fail closed for it alone: it SHALL NOT publish the listing, SHALL close
an open listing for it, and SHALL continue to publish the pool's other listings. A pool
whose base shapes cannot be read SHALL keep the existing hold. The storefront SHALL report
the tier, the path, and the problem, each tier's conflicting value, or each conflicting
entry, per site in its derivation report served by system status. Entries identical in
base shape and constraints SHALL collapse to one listing and SHALL NOT be reported.

#### Scenario: A listing's range merges empty

- **WHEN** a stated shape gives `gpu.count` a maximum of 2 and the configured default a
  minimum of 4
- **THEN** that listing closes, the pool's other listings are published, and the report
  names both tiers and values

#### Scenario: A listing carries a constraint key the storefront does not know

- **WHEN** a stated shape's constraint mapping holds a key the storefront's kit does not
  define
- **THEN** that listing closes, the pool's other listings are published, and the report
  names the path and the key

#### Scenario: A listing constrains a required attribute

- **WHEN** a stated shape gives `gpu.model` a constraint mapping
- **THEN** the base shape lacks its required model, no new listing is derived from the
  pool, its existing listings are held, and the report names `gpu.model`

#### Scenario: A listing constrains a required quantity without offering it

- **WHEN** a stated shape gives `gpu.count` `{min: 2, max: 8}` with no `offer`
- **THEN** no new listing is derived from the pool, its existing listings are held, and
  the report names `gpu.count` as required

#### Scenario: A listing constrains a field the VM domain does not define

- **WHEN** a stated shape with a readable base shape gives `memory.foo` a constraint
  mapping with no `offer`
- **THEN** that listing closes, the pool's other listings are published, and the report
  names `memory.foo`

#### Scenario: A list states one base shape with different constraints

- **WHEN** a stored list holds `gpu.count` `{offer: 1, max: 4}` and `{offer: 1, max: 8}`
  for the same model
- **THEN** that listing closes, the pool's other listings are published, and the report
  names both entries

#### Scenario: A pool's base shapes cannot be read

- **WHEN** a pool's `listing_shapes` hint for the VM mode names a family outside the VM
  vocabulary
- **THEN** no new listing is derived from the pool and its existing listings are held

### Requirement: VM publication never advertises an inadmissible offer

A stated shape whose base shape is inadmissible under its resolved policy SHALL NOT be
published, an open listing for it SHALL close, and the storefront SHALL report it per site
with its source tier and problems. Generated shapes SHALL NOT be reported. A listing's
derivation identity SHALL be taken over its base shape, so a change to its constraints
alone SHALL NOT change its identity; reconciliation SHALL re-evaluate the listing against
its current policy. Asking rates SHALL be matched against the base shape. A storefront pool
override write for the VM mode SHALL be refused, before the site is called and without
changing the stored override, when one of its shapes' base shape or constraints cannot be
read with the VM domain's schema, its list states one base shape twice with different
constraints, or one of its shapes resolves to an empty range against the configured
default or leaves its offer inadmissible.

#### Scenario: A configured default excludes a stated offer

- **WHEN** a pool's hint states a shape offering 8 GPUs and the configured default bounds
  `gpu.count` to at most 4
- **THEN** that shape is not published, an open listing for it closes, and it is reported
  with its tier and problems

#### Scenario: Constraints change after publication

- **WHEN** a published listing's constraints change and its offer stays admissible
- **THEN** the listing keeps its identity and stays open

#### Scenario: Constraints tighten past a published offer

- **WHEN** a pool's constraints change so that a published listing's offer is inadmissible
- **THEN** the next reconciliation closes that listing

#### Scenario: An override's constraint merges empty

- **WHEN** a storefront administrator writes an override whose shape gives `gpu.count` a
  maximum below the configured default's minimum
- **THEN** the write is refused, the site is not called, and the stored override is
  unchanged

#### Scenario: An override states one base shape with different constraints

- **WHEN** a storefront administrator writes an override whose list states one base shape
  twice with different constraints
- **THEN** the write is refused naming both entries, and the stored override is
  unchanged

#### Scenario: An override states a shape with an unreadable constraint

- **WHEN** a storefront administrator writes an override whose shape constrains
  `gpu.model`
- **THEN** the write is refused naming the path, and the stored override is unchanged

### Requirement: The bare-metal storefront reports its deal readiness

The bare-metal storefront's administrator status MUST report its registry's reachability, its seller chain's viability, its configured Alkahest chains, and the provisioning contract version it speaks, and MUST admit a configured site authority under the `service` role. When it records a site's capacity release, it MUST record a `fulfillment/capacity_released` stage event.

#### Scenario: A site checks its link to the storefront

- **WHEN** a configured site authority reads the storefront's status under the `service` role
- **THEN** the storefront answers, signed, with its readiness checks and provisioning contract version, and without its pool overrides or the count of obligations waiting for an operator, which only an administrator reads; any other service principal is refused

#### Scenario: Readiness is read before a deal

- **WHEN** an administrator reads the storefront's status
- **THEN** it reports `registry`, `negotiation_strategy`, and `alkahest` checks, judged per key as VM's are, and `provisioning_contract_version`, while the `/health` probe makes no registry call

#### Scenario: A site releases a deal's capacity

- **WHEN** the storefront records a capacity release from the reservation's site
- **THEN** its stage-event log carries a `fulfillment/capacity_released` event for the deal

### Requirement: A storefront that cannot publish refuses to start

A storefront that derives listings from site projections MUST refuse to start, naming each
problem, when publishing is impossible for the whole storefront: it has no registry to publish
to, or a registry without its authority pin; it has no enabled settlement mechanism; or it has
no configured site, a site not bound to exactly one service peer, or a site whose authority URL
is not an HTTP(S) origin: a URL the WHATWG URL standard parses, with an `http` or `https`
scheme and no credentials, path, query, or fragment. A refusal names the site and never echoes
its URL. A storefront that only
services deals already accepted is not a supported deployment. Settlement clauses and a lease
bound MAY come from a pool's override or hint instead of the storefront's defaults, so missing
defaults MUST NOT refuse startup; a pool that resolves no lease bound from any tier MUST publish
with no relative limit, and a candidate whose pool resolves no settlement
clause from any tier MUST be refused as "A compute candidate with no settlement option yields no
listing" requires.
A bare-metal storefront MUST also refuse to start when a registry pin or a `[registry.auth]`
token names no configured registry, or when two `[registry.auth]` entries name one registry
after URL normalization; the refusal names that registry's URL and the table, and never
echoes a token.

#### Scenario: A bare-metal storefront has no registry

- **WHEN** a bare-metal storefront starts with no `[registry].urls`
- **THEN** it refuses to start, naming the missing registry, and starts no loop

#### Scenario: A bare-metal registry pin or token names no configured registry

- **WHEN** a bare-metal storefront starts with a `[registry.authorities]` pin or a
  `[registry.auth]` token naming a URL that is not one of its `[registry].urls`, or with two
  `[registry.auth]` entries that name one registry once normalized
- **THEN** it refuses to start, naming the table and the registry's URL, and the refusal
  carries no token

#### Scenario: A site's authority URL is not an origin

- **WHEN** a VM or bare-metal storefront starts with a `[capacity.sites]` URL that states a
  path, credentials, a query, a fragment, or a port that is not a number
- **THEN** it refuses to start, naming the site, without echoing the URL

#### Scenario: No settlement mechanism is enabled

- **WHEN** a VM storefront starts with no enabled settlement mechanism
- **THEN** it refuses to start, naming the missing mechanism

#### Scenario: A storefront's terms live in its pools

- **WHEN** a VM storefront starts with an empty `[pricing].settlements` while its pools'
  overrides or hints state settlement clauses
- **THEN** it starts and publishes those pools' listings

#### Scenario: A bare-metal pool resolves no lease bound

- **WHEN** a bare-metal storefront has no `[pricing].default_max_duration_seconds` and one
  pool's override states no maximum duration
- **THEN** that pool's listings publish with no relative maximum, and every other pool publishes

#### Scenario: A pool resolves no settlement clause

- **WHEN** a storefront has no `[pricing].settlements` and one pool's override and hint state
  no settlement clause
- **THEN** it starts, that pool's candidates are refused as having no settlement option, and
  an open listing among them closes as `no_settlement_option`

### Requirement: An Alkahest listing advertises its release conditions

A listing that publishes an Alkahest settlement option MUST advertise, per chain it
publishes on, the release condition its escrow will use: the arbiter and its demand data,
derived by the Alkahest mechanism from the seller's `[Settlement.alkahest]` policy, the
seller wallet, and the chain's address book, identically for every domain that composes
Alkahest. Release conditions MUST be derived only for Alkahest clauses whose mechanism is
ready. A domain MUST declare which release models it can deliver, and a storefront whose
Alkahest section, enabled or not, lists a release model its domain cannot deliver MUST
refuse to start, naming the model.

#### Scenario: A bare-metal listing offers Alkahest settlement

- **WHEN** a bare-metal storefront publishes a listing with an Alkahest option on a chain,
  under the default release policy
- **THEN** the listing advertises the recipient arbiter paying the seller's wallet on that
  chain, as a VM listing under the same policy does

#### Scenario: A domain is configured for a release model it cannot deliver

- **WHEN** a bare-metal storefront starts with `[Settlement.alkahest]` configured as
  interruptible
- **THEN** startup is refused naming the release model, and no listing is published

#### Scenario: Alkahest is unready on a VM storefront

- **WHEN** a VM storefront's Alkahest section is oracle-gated with no trusted oracle
- **THEN** no release condition is derived for its clauses, and its candidates publish
  only the options of its ready mechanisms

#### Scenario: An API-credit listing request supplies its escrows

- **WHEN** an API-credit listing is created with accepted escrows supplied and no clauses
  while Alkahest is unready
- **THEN** no release condition is derived for them and no Alkahest option is published

#### Scenario: A VM listing request supplies its escrows

- **WHEN** a VM operator creates a listing with accepted escrows supplied and no clauses
  while Alkahest is ready
- **THEN** the listing advertises the release condition the Alkahest mechanism derives for
  each escrow's chain, as for an escrow its clauses compile

#### Scenario: A listing request supplies release conditions

- **WHEN** a VM operator's create request supplies `demands`
- **THEN** the storefront refuses the request, since the conditions a listing advertises
  are derived from the storefront's own configuration, and creates no listing

### Requirement: Bare-metal publication derives unbacked listings

Bare-metal publication MUST derive a listing from every enabled Physical Resource
that enables bare-metal publication in an enabled pool advertising `bare_metal`,
whatever the pool's backing, and bind it with the backing its pool declares. An
unbacked candidate MUST come from the site's bare-metal view of the resource, MUST
NOT be judged against availability, and MUST follow the region, asking-rate,
override, and shape rules every bare-metal candidate follows. An unbacked
bare-metal listing MUST never be reserved, held, scheduled, or fulfilled. No consumer
MAY compare the backing label to make a backing decision; each is asked of the
delegate the binding carries.

#### Scenario: An unbacked pool advertises bare metal

- **WHEN** a pool advertising `bare_metal` declares itself unbacked, and one of its
  enabled Physical Resources enables bare-metal publication with no host named
- **THEN** bare-metal publication derives a listing for that resource and publishes it
  with `capacity_backing: unbacked`

#### Scenario: A resource in an unbacked pool does not opt in

- **WHEN** a Physical Resource in an unbacked pool advertising `bare_metal` does not
  enable bare-metal publication
- **THEN** no bare-metal listing is derived from it

#### Scenario: An unbacked resource's capacity is consumed

- **WHEN** availability for an unbacked resource's capacity reads as consumed
- **THEN** its listing stays open, because an unbacked listing is not judged against
  availability

#### Scenario: An unbacked bare-metal listing is accepted

- **WHEN** a negotiation against an unbacked bare-metal listing is accepted
- **THEN** no capacity is reserved and the deal settles by introduction, revealing the
  contact of the listing's origin seller

### Requirement: A bare-metal listing carries delivery terms only when backed

A bare-metal listing's delivery terms — its host identity, physical host identity,
and access methods, and on its site view its availability — MUST be present when the
listing is capacity-backed, each string or collection non-empty, and absent when it is
unbacked, as its backing delegate decides. No delivery term MAY be given a default value. The site's
bare-metal view carries no backing label: the storefront MUST validate each view's
delivery terms against the backing its containing pool declares, through that
backing's delegate, and MUST treat a view whose terms the delegate refuses as a
malformed view, refusing the site's generation as it refuses any malformed view. A
pool whose declarations do not resolve is held, and its views' terms are not judged.
The storefront MUST report each resource the site projects with a
`publication_view_problems` entry for the bare-metal view as a
`publication_view_unbuildable` report in that site's derivation. Such a declaration
is unreadable, not withdrawn: an open listing of the resource MUST be held, neither
closed nor refreshed, unless the declaration is disabled or its pool no longer admits
bare metal, which still closes it as a withdrawn source.

#### Scenario: An unbacked declaration names a host

- **WHEN** a Physical Resource in an unbacked pool names a host and declares access
  methods
- **THEN** its listing publishes neither the host identity nor the access methods

#### Scenario: A backed view omits a delivery term

- **WHEN** a site's generation carries a bare-metal view in a capacity-backed pool with
  no host identity or no access methods
- **THEN** the storefront refuses that generation as malformed, and the site's listings
  are held as `site_projection_refused`

#### Scenario: An unbacked view carries a delivery term

- **WHEN** a site's generation carries a bare-metal view in an unbacked pool that names a
  host
- **THEN** the storefront refuses that generation as malformed, and the site's listings
  are held as `site_projection_refused`

#### Scenario: The site cannot build a resource's view

- **WHEN** a site projects a resource with a `publication_view_problems` entry for the
  bare-metal view
- **THEN** no listing is derived from it, and the site's derivation reports
  `publication_view_unbuildable` with the problem

#### Scenario: An open listing's resource loses its view

- **WHEN** the site projects the Physical Resource behind an open bare-metal listing with
  a `publication_view_problems` entry for the bare-metal view, its declaration enabled
  and its pool still admitting bare metal
- **THEN** the listing keeps its identity and its last-published terms, nothing is sent to
  a registry, and the site's derivation reports `publication_view_unbuildable`
- **AND** once the site builds the view again, the listing is reconciled as usual

### Requirement: A compute candidate with no settlement option yields no listing

VM and bare-metal publication MUST refuse a candidate, whatever its backing, whose
payload carries no settlement option and no accepted escrow, through a typed refusal
recorded with the candidate's site, pool, and source resource; a candidate left with no
admissible clause MUST be refused the same way. When the candidate's listing is open, each
mechanism of the candidate's admissible clauses — its pool's override, or the configured
clauses where it has none, after admissibility for its backing — MUST be classified from
the refusal's readiness blockers, and a mechanism outside them MUST NOT be classified:
ruled out by configuration when the storefront's configuration excludes it or it reports
any configuration blocker, and unknown when every blocker it reports is a reachability
blocker. When every mechanism is ruled out by configuration, or no clause is configured,
the listing MUST be closed through reconciliation as `no_settlement_option` and MUST
reopen under the same identity on the first cycle whose payload builds again; when any
mechanism is unknown, the listing MUST be held, keeping its last-published terms. A
payload failure other than this refusal MUST leave an open listing as it is.

#### Scenario: An unbacked candidate's origin has no contact

- **WHEN** an unbacked candidate's only admissible mechanism is contact exchange and its
  origin site has no configured contact
- **THEN** no listing is derived, and the site's derivation records a refusal naming the
  candidate's pool and resource

#### Scenario: An open listing loses its last option to configuration

- **WHEN** an open bare-metal listing's only configured mechanism becomes unready for a
  configuration blocker
- **THEN** the listing is closed as `no_settlement_option`, and it reopens under the same
  listing identity once a cycle builds its payload again

#### Scenario: An open listing's mechanism is unreachable

- **WHEN** an open VM listing's only mechanism is unready because its chain cannot be
  reached
- **THEN** the listing stays open on its last-published terms and the site's derivation
  records a hold

#### Scenario: An unreachable mechanism beside one ruled out by configuration

- **WHEN** an open listing published with only an Alkahest option loses it because its
  chain cannot be reached, while a contact-exchange section is configured with no contact
  for the listing's origin
- **THEN** the listing is held on its last-published terms, not closed

#### Scenario: A mechanism with both kinds of blocker

- **WHEN** an open listing's only mechanism is unready for a missing oracle and its chain
  cannot be reached
- **THEN** the listing is closed as `no_settlement_option`

#### Scenario: An unreachable mechanism the candidate could never publish

- **WHEN** an open unbacked bare-metal listing's only admissible mechanism, contact
  exchange, is configured away while Alkahest's chain cannot be reached
- **THEN** the listing is closed as `no_settlement_option`, not held

#### Scenario: A pool override leaves no admissible clause

- **WHEN** an open unbacked bare-metal listing's pool override names only a mechanism
  bare metal fulfils through capacity
- **THEN** the candidate is refused as having no settlement option, and the listing is
  closed as `no_settlement_option`

#### Scenario: A payload fails for another reason

- **WHEN** building an open listing's payload raises an error that is not the
  no-settlement-option refusal
- **THEN** the failure is reported and the listing is left as it is

### Requirement: A deal settled by introduction has no settlement or fulfillment

Every compute domain's seller stage-table entry MUST declare whether its mechanism
completes outside settlement and fulfillment, so that it has no settle, delivery, or
refund operation, and a stage that does not declare it MUST NOT be constructible. Settle
and fulfillment requests MUST be answered from that declaration on the stage the deal's
accepted Agreement selected, through one shared refusal, and MUST NOT compare a
mechanism identifier or the listing's backing, or read whether the stage fulfils
through capacity: a settle request MUST be refused with
409, and a fulfillment status, access, or result read or a teardown MUST be refused
with 404, each naming that the deal settled by introduction. A fulfillment route MUST
check the caller's ownership against the accepted negotiation before resolving the
stage, and MUST resolve the stage before loading a fulfillment context or building the
fulfillment service. A stage without delivery MUST NOT record settlement evidence.

#### Scenario: A buyer asks for an introduction deal's fulfillment

- **WHEN** a buyer requests fulfillment status, access, result, or teardown for a
  bare-metal deal settled by introduction
- **THEN** the storefront answers 404, naming that the deal has no fulfillment

#### Scenario: A buyer settles an introduction deal

- **WHEN** a buyer submits a settle request for a VM or bare-metal deal settled by
  introduction
- **THEN** the storefront answers 409, naming that a contact exchange completes by
  introduction, not settlement

#### Scenario: Another buyer asks about an introduction deal

- **WHEN** a principal other than the deal's buyer requests its fulfillment status
- **THEN** the storefront refuses it as it refuses any other buyer's request, without
  revealing the deal's mechanism

#### Scenario: An unbacked introduction deal's fulfillment is requested

- **WHEN** a buyer requests fulfillment status for a deal accepted on an unbacked
  bare-metal listing, whose binding names no host
- **THEN** the storefront answers 404 without loading a fulfillment context

#### Scenario: An introduction is revealed

- **WHEN** a bare-metal introduction is revealed
- **THEN** the storefront records no settlement evidence for it

### Requirement: A compute storefront reports and logs its site derivation

The VM and bare-metal storefronts MUST keep each configured site's publication
derivation — every hold, refusal, and report a publication cycle made, each a reason
code with its pool or Physical Resource and any detail — in one kit-owned site
derivation log, keyed by publication source and site. Only a real publication cycle
MUST record it; a preview, a listing-source check, and capacity-event reconciliation
MUST NOT. Each storefront's system status MUST report `publication_derivation` from it,
per site, as `holds`, `refusals`, and `reports`: a site that derived cleanly present with
empty lists, and a configured site no publication cycle has derived since start absent.
The log MUST record each entry as a warning when it first appears in a site's derivation
and at info when it clears, and MUST NOT log a standing entry again or log a preview. A
cycle that cannot read a site at all holds the site, and the site's other entries from
the last cycle that read it MUST stand beside that hold until a cycle reads the site
again.

#### Scenario: A site's projection becomes unknown

- **WHEN** a site whose pool is held for a missing region becomes unreachable, and later
  answers again with the pool unchanged
- **THEN** status reports the site's hold beside the pool's while it is unreachable, and
  the log records only the site's hold appearing and clearing

#### Scenario: A pool states no region for many cycles

- **WHEN** a bare-metal pool states no region across several publication cycles
- **THEN** its hold is logged once when it first appears, and status reports it in every
  cycle until it clears

#### Scenario: A held pool recovers

- **WHEN** a pool held for a missing region states one
- **THEN** the next cycle logs the hold's clearing at info and status no longer reports it

#### Scenario: A preview runs

- **WHEN** an administrator previews a publication cycle
- **THEN** the site derivation and its log are unchanged

#### Scenario: A site before its first cycle

- **WHEN** an administrator reads system status after a restart, before any publication
  cycle has derived a configured site
- **THEN** that site is absent from `publication_derivation`

#### Scenario: VM and bare metal report alike

- **WHEN** an administrator reads the system status of a VM and of a bare-metal storefront
  each with a pool that states no region
- **THEN** both report it under the site's `holds` with the reason `pool_region_missing`

### Requirement: API-credit listing creation waits for or names an unreachable mechanism

An API-credit storefront's configured seed listing MUST be created by a lifecycle loop
step, never during startup: the step MUST wait while the credits service cannot be
reached or a mechanism the seed's clauses use is unknown, MUST stop after logging once on
a configuration failure, and MUST stop once the listing exists. A create request refused
only because a mechanism's readiness is unknown MUST answer 503 naming the unreached
mechanism, and a create refused for configuration MUST answer 400 with its blocker codes.
The storefront CLI's listing commands MUST act through the running storefront's routes and
MUST NOT build the storefront's services or open its database in their own process.

#### Scenario: A storefront starts with its dependencies up

- **WHEN** an API-credit storefront with a configured seed starts while its chain and its
  credits service answer
- **THEN** the seed listing is published once its chain's first probe succeeds

#### Scenario: A storefront starts with its chain down

- **WHEN** an API-credit storefront with a configured seed starts while its chain cannot
  be reached, and the chain later answers
- **THEN** no seed listing is created while the chain is unreachable, and it is published
  after a probe reaches the chain, without a restart

#### Scenario: An operator creates a listing before the chain is reached

- **WHEN** an operator creates an API-credit listing whose only mechanism is Alkahest
  before any probe has reached its chain
- **THEN** the storefront answers 503 naming Alkahest's unreached chain, and the same
  request succeeds once a probe reaches it

#### Scenario: An operator publishes through the CLI

- **WHEN** an operator runs the storefront CLI's publish command
- **THEN** the listing is created by the running storefront through its create route, and
  the command fails naming the storefront when it cannot be reached

### Requirement: A bare-metal delivery that conflicts with its recorded result is refused

When the site reports, for an active bare-metal fulfillment, a delivery other than the
result the storefront recorded, the buyer's status, result, and access reads MUST answer a
typed 409 `delivery_conflict`, and the recorded result MUST stand. The storefront MUST NOT
answer such a read with an unhandled error. A buyer's end of the deal MUST NOT be refused
for the conflict: it MUST terminate the lease through the lifecycle `end`, and the recorded
result MUST stand. Once the lease is ending, the buyer's reads MUST report the ending as for
any ended lease, not the conflict.

#### Scenario: The site reports a different delivery

- **WHEN** a buyer reads the status of a fulfillment whose site now reports a delivery that
  differs from the recorded result
- **THEN** the read answers 409 `delivery_conflict` and the recorded result is unchanged

#### Scenario: A buyer ends a deal while the site reports a different delivery

- **WHEN** a buyer ends a bare-metal deal whose site reports a delivery that differs from the
  recorded result
- **THEN** the end is not refused and the lease is terminated through the lifecycle `end`;
  afterwards the status read reports the lease ending, the result read answers the recorded
  result unchanged, and the access read is refused as outside an active lease, none of them
  answering `delivery_conflict`

### Requirement: Bare-metal begin reads the scheduled resource's own identity

Bare-metal fulfillment MUST begin only when the scheduled resource's host and physical
machine, as the schedule response names them, equal the accepted terms'. A schedule
response that names no host conflicts with the terms. It MUST NOT require the
declaration's publication settings to repeat them.

#### Scenario: A declaration names its machine once

- **WHEN** a deal is settled on a Physical Resource whose declaration names its host and
  physical machine and whose publication settings repeat neither
- **THEN** fulfillment begins

#### Scenario: The scheduled resource is another machine

- **WHEN** the schedule response names a physical machine other than the accepted terms'
- **THEN** fulfillment does not begin, and the deal reports the conflict

#### Scenario: The scheduled resource names no host

- **WHEN** the schedule response for a bare-metal deal names no host
- **THEN** fulfillment does not begin, and the deal reports the conflict

### Requirement: Lifecycle terms are published per option

A listing MUST publish lifecycle terms, including the dispute window, only inside its settlement options. The VM admin interrupt route MUST identify an Alkahest interruptible deal by its accepted option's release condition, not by a listing field.

#### Scenario: An administrator interrupts an Alkahest deal

- **WHEN** an administrator interrupts a deal whose accepted Alkahest option uses the splitter release condition
- **THEN** the route accepts it, without reading a listing-level marker

### Requirement: Bare-metal evidence retains its proof representation

The bare-metal domain MUST provide an immutable evidence document containing
original canonical UTF-8 bytes, their verified digest, and a separate validated
view. It MUST verify the outer digest against the expected digest and the nested
result digest from original result JSON before view conversion. Strict v1 schema
validation MUST remain; a current-model dump MUST NOT replace proof input.

#### Scenario: The application view changes

- **WHEN** stored v1 evidence decodes into a view with a new default
- **THEN** its retained bytes and outer and nested digests remain unchanged

#### Scenario: The nested result is changed

- **WHEN** original result JSON does not match its evidence's result digest
- **THEN** validation fails before yielding a usable view or publication

### Requirement: Evidence persistence verifies and preserves the first document

Persistence MUST hash retrieved canonical TEXT against the expected digest before
returning a document. Save MUST preserve first-write-wins and return the verified
document actually stored. Corruption MUST fail explicitly without normalization,
replacement, or a new digest. Alkahest recovery MUST journal and publish the
retained verified digest under existing submission rules.

#### Scenario: Save is retried with another candidate

- **WHEN** a negotiation already has a valid stored evidence document
- **THEN** save returns the original document without changing its bytes or digest

#### Scenario: Stored outer content is corrupted

- **WHEN** evidence TEXT does not hash to the requested digest even though its
  nested result remains valid
- **THEN** load refuses it and the worker neither republishes it nor replaces its digest

#### Scenario: The worker restarts before publication

- **WHEN** the worker resumes a deal with previously stored valid evidence
- **THEN** its submission intent and publication use the retained verified digest
  rather than a digest of its current application view

### Requirement: Resolution preserves the existing signed evidence wire contract

The route MUST authorize through validated party facts and existing roles, sign
retained canonical evidence bytes, and emit the original evidence object inside
the existing signed envelope. A reader MUST take the evidence from an answer through
the bare-metal vocabulary's one check, `signed_lease_ready_evidence`, which MUST compare
the received evidence's canonical digest with the requested digest before returning its
validated document; the storefront's client gives the answer as it was signed, and does
not compare the two. Existing kinds, fields, routes, proof protocol, and
authorization MUST remain unchanged.

#### Scenario: A party resolves historical evidence

- **WHEN** an authorized buyer, claimant, or administrator resolves valid stored v1 evidence
- **THEN** the proof covers retained bytes and the evidence object gains no fields
  from current-view defaults

#### Scenario: A client receives another valid document

- **WHEN** a reader requested one digest and gives the check an answer holding otherwise
  valid evidence with another digest
- **THEN** the check refuses the mismatch before returning its view

#### Scenario: An unrelated principal requests evidence

- **WHEN** a principal without existing evidence-reader authorization requests a document
- **THEN** the route refuses it without expanding access privileges

### Requirement: Evidence clients retain field-style Python usability

The check a reader takes the evidence through MUST return it in the named
signed-response carrier. Its evidence document MUST expose read-only properties for existing
evidence and nested result fields, with digest and canonical JSON operations from
retained content. The nominal type change MUST take a minor domain-distribution
release under the pre-1.0 policy; consumers requiring the document API MUST
declare its new minimum version.

#### Scenario: An existing caller reads evidence attributes

- **WHEN** a caller reads `signed.evidence.condition_anchor`,
  `signed.evidence.result.access_ready_at`, or `signed.evidence.evidence_digest`
- **THEN** those reads remain usable and the digest names the retained document

#### Scenario: A document is serialized for the route

- **WHEN** the named signed-response carrier is emitted as JSON
- **THEN** fields remain `protocol`, `seller_principal`, `evidence`, and `proof`,
  with no new bytes field or wire wrapper

### Requirement: A storefront retires registry listings it does not hold open

This requirement governs VM, API-credit, and bare-metal publication, beside the convergence of the listings a storefront records.

Every publication pass MUST list, at each configured registry it can reach, the open listings published under the storefront's own publisher principal for the offering modes it serves, and MUST close at that registry each one the storefront does not hold open locally, whether it is closed locally or unknown to the storefront. Listings of an offering mode the storefront does not serve MUST be left as they are. The pass MUST read every page of a registry's listings before closing any listing there, and MUST treat a registry it cannot reach, or whose read fails on any page, as unreachable: it closes nothing there and a later pass sweeps it. A listing the storefront holds open locally, including one held while its site's projection is unavailable, MUST NOT be closed. A preview pass MUST report each such close without making it.

#### Scenario: A registry holds an open listing the storefront has no record of

- **WHEN** a registry holds an open listing published under the storefront's principal, for an offering mode it serves, that the storefront does not record
- **THEN** the next publication pass closes it at that registry and reports the close with the reason that the storefront does not hold it

#### Scenario: A listing closed locally is still open at a registry the storefront no longer records

- **WHEN** a listing the storefront closed locally is open at a configured registry for which the storefront holds no publication record
- **THEN** the next publication pass closes it at that registry

#### Scenario: Another storefront's offering mode under the same principal

- **WHEN** the VM storefront and the bare-metal storefront publish under one principal and the VM storefront's pass finds an open bare-metal listing it does not record
- **THEN** it leaves that listing open

#### Scenario: A preview pass finds a listing it does not hold

- **WHEN** a preview publication pass finds an open registry listing the storefront does not hold open
- **THEN** it reports the close it would make and changes nothing at the registry

#### Scenario: A registry is unreachable during the sweep

- **WHEN** a configured registry cannot be reached during a publication pass
- **THEN** the pass sweeps the other registries and that registry is swept by a later pass

#### Scenario: A registry holds more open listings than one page

- **WHEN** a registry holds more open listings under the storefront's principal than one page of its listing query returns
- **THEN** the pass reads every page before closing, and closes each listing on any page that the storefront does not hold open

#### Scenario: A registry's listing read fails partway through

- **WHEN** a registry answers the first page of the sweep's listing read and fails on a later one
- **THEN** the pass closes nothing at that registry, and a later pass sweeps it

#### Scenario: A listing is held open during a site outage

- **WHEN** the storefront holds a listing open while its site's projection is unavailable, and a registry holds that listing open
- **THEN** the sweep leaves it open at that registry

### Requirement: Storefront holds no physical-resource authority or inventory

A storefront MUST NOT actively maintain physical-resource inventory, host
inventory, or physical-allocation state. Authoritative physical state belongs to the site
authority and the provisioning service, and a storefront obtains it only through
projections. A storefront MAY persist commercial state — pricing, accepted
settlement terms, seller policy, and listing derivation records — including
per-pool commercial values keyed by a projected pool identity.

Fresh storefront databases MUST NOT create the retired local inventory or
physical-allocation tables, columns, triggers, or indexes. The VM storefront's
migration chain MUST drop the retired inventory tables — `compute_allocations`,
`resources`, `hosts`, `resource_transition_events`, `compute_pool_members`,
`compute_capacity_pools`, and `compute_inventory_pools` — with their rows from a
database it adopts that holds them, so that a storefront's database holds no
physical-resource tables. Storefront code MUST NOT read or write any retired table,
including during startup, publication, negotiation, diagnostics, or reservation
cleanup.

#### Scenario: A fresh storefront database is initialized

- **WHEN** a storefront bootstraps a new database
- **THEN** it creates no retired local physical-inventory or allocation schema,
  while commercial and listing-derivation persistence remains

#### Scenario: An adopted VM storefront database holds the retired inventory tables

- **WHEN** the VM storefront's migration command runs against a database it adopts
  that holds retired inventory tables and their rows
- **THEN** those tables and their rows are gone, and the storefront reads and writes
  no physical-resource state

#### Scenario: Provisioning reports a physical lifecycle transition

- **WHEN** a physical resource is released or its lifecycle state changes
- **THEN** the authoritative record changes at the site authority and the
  storefront does not maintain a parallel physical state record to be updated

#### Scenario: Publication needs physical facts

- **WHEN** a storefront derives publishable listing candidates
- **THEN** the physical facts come from site projections, and no local physical
  inventory is consulted or retained as an alternative source

### Requirement: A listing's listing-level prices are published in one pricing object

A compute storefront MUST publish a listing's listing-level prices in one top-level
`pricing` object, on creation, refresh, reopen and registry repair: the listing's asking
rate as `pricing.asking_rate`, and, for a VM listing whose prices derive from resolved
family rates, that structure as `pricing.rate_structure`. Neither MUST be placed in the
listing's capacity description, and a listing stating neither MUST publish no `pricing`.
A settlement option's price stays with the option it prices.
The published structure MUST match the durable rates the storefront serves and uses to
derive shape prices. The registry engine MUST NOT interpret either. The storefront's own
view of a listing keeps the asking rate beside the shape it prices.

#### Scenario: A shape-priced listing is published

- **WHEN** a storefront derives a listing with resolved family rates and an asking rate
- **THEN** the registry publication carries both in `pricing`, and its capacity
  description carries neither
- **AND** buyers can verify them against retained seller publication evidence

#### Scenario: Family rates or an asking rate change or are withdrawn

- **WHEN** reconciliation refreshes a listing with changed or absent prices
- **THEN** the complete republication replaces the previous `pricing` accordingly, and a
  listing left with no price publishes none

#### Scenario: A listing reopens

- **WHEN** the storefront reopens a previously closed listing
- **THEN** it republishes its current durable prices before reopening discovery

### Requirement: Registry repair republishes the domain's candidate

When a publication pass republishes an open listing to a registry whose recorded outcome
disagrees with it, the storefront MUST send the publication candidate its domain builds
for that listing, as first publication and reopen do, and never the stored row as it is
held. It MUST first check the candidate's binding against the listing's durable binding
and validate the candidate as publication does; a listing that fails either stays
unrepaired at that registry and is reported, rather than republished.

#### Scenario: A registry missed a VM listing's publication

- **WHEN** the next publication pass repairs a VM listing at a registry that missed it
- **THEN** that registry receives the same document first publication sent, its prices in
  `pricing` and no null capacity attribute

#### Scenario: A repaired listing's binding disagrees

- **WHEN** a listing's candidate carries a binding other than the listing's durable
  binding
- **THEN** no registry is sent the listing and it remains diverged

### Requirement: The storefront keeps each registry's last successful publication

A storefront MUST keep, for each listing and each registry it publishes to, the
listing payload of its most recent successful publication there, recorded only when
an attempt succeeds. A failed publication attempt MUST NOT clear or replace it. A
seller prices and pins a negotiation from that payload, which is what a buyer read at
the registry, not from its own stored listing record.

#### Scenario: A failed republication keeps the last successful payload

- **WHEN** a storefront republishes a listing and the registry refuses or cannot be
  reached
- **THEN** the storefront still holds the payload of its last successful publication
  to that registry

#### Scenario: A listing with no successful publication

- **WHEN** a shape-priced listing has no successful publication recorded, as after an
  upgrade from a release that did not record one
- **THEN** the seller takes no new negotiation on it until a publication succeeds

### Requirement: Compute listings carry two capacity bounds

Compute listings MUST carry resolved `max_duration_seconds` and MAY carry
`available_until_utc` as listing-level capacity facts. Resolution MUST prefer
storefront override, then pool hint, then configured default per offering mode.
The relative bound limits any deal's lifetime; the absolute UTC bound limits every
lease end. A later publication MUST NOT extend an accepted Agreement.

#### Scenario: Absolute date overrides a hint

- **WHEN** the pool and storefront override state different availability dates
- **THEN** the published listing uses the override while retaining the independently resolved relative bound

### Requirement: Compute product classes are derived options

Publication MUST retain existing capacity/shape listing identity while offering
separately priced billing/entitlement combinations. Reserved, on-demand and spot
MUST NOT be stored class fields. Recurring options MUST use shared early-termination
and adjudication terms; an on-demand option MUST grant no payee stop entitlement.
Unsupported lifecycle promises MUST NOT be synthesized for the Alkahest splitter.

#### Scenario: Three hosted products share capacity

- **WHEN** a pool offers prepaid, payer-only recurring and payer/payee recurring presets
- **THEN** one listing offers separately priced reserved, on-demand and spot options
- **AND** none creates independent capacity

#### Scenario: Existing splitter option

- **WHEN** an existing Alkahest splitter option is published
- **THEN** its accepted release condition and current service terms remain authoritative
- **AND** no unsupported lifecycle terms are invented to label it

### Requirement: Recurring presets expose the premature-stop penalty

Terms publication MUST resolve the penalty preset default and seller override before invoking the helper. An on-demand preset with no stated penalty MUST default to the quoted per-period price times the storefront setting `[pricing].default_premature_stop_penalty_periods`, which defaults to 24 and which the storefront MUST refuse at startup unless it is a positive integer; a penalty stated on the clause, including an explicit `"0"`, MUST win, and spot carries none by default. The injected helper MUST encode only the supplied early_termination.premature_stop_penalty through the foundation codec into candidate identity. A missing helper MUST omit recurring candidates with a named refusal rather than reconstruct mechanism params; reserved candidates MUST remain independent.

#### Scenario: A default on-demand preset is emitted

- **WHEN** the seller supplies no penalty override and the hosted preset helper is composed
- **THEN** its candidate carries 24 periods' price as the penalty, not a bond requirement

#### Scenario: A seller configures the penalty multiple

- **WHEN** `[pricing].default_premature_stop_penalty_periods` is 12 and an on-demand clause states no penalty
- **THEN** its candidate carries 12 periods' price, while a clause stating its own penalty keeps it

#### Scenario: A penalty multiple that is not a positive integer is refused

- **WHEN** `[pricing].default_premature_stop_penalty_periods` is 0, negative or fractional
- **THEN** the storefront refuses to start, naming the key

### Requirement: Unbounded recurring candidates close independently

A recurring candidate with no positive finite seller bound MUST yield no recurring
option and a derivation diagnostic. This absence alone MUST NOT hold a readable
pool or suppress a valid reserved candidate. In both domains no positive relative
maximum means no relative limit, so a reserved candidate MUST NOT be held for
lacking one; every reserved deal carries the buyer's explicit duration, checked at
acceptance against both bounds. When the buyer names no horizon and the limiting
bound is a fractional-second `available_until_utc`, the default horizon MUST be
floored to whole seconds at publication as at acceptance.

#### Scenario: Unbounded VM pool retains reserved sales

- **WHEN** a readable VM pool has no finite bound and has a valid reserved candidate
- **THEN** recurring options are omitted with a close reason and the reserved option remains

#### Scenario: A bare-metal pool states no maximum duration

- **WHEN** a bare-metal pool resolves no positive `max_duration_seconds` from any tier and has a valid reserved candidate
- **THEN** its reserved option publishes with no relative maximum, and a reserved deal's explicit duration is still checked against `available_until_utc` at acceptance

### Requirement: Recurring publication checks servicing

Publication MUST omit recurring candidates when composition does not declare
compatible rate servicing. It MUST derive the declaration from composition, not
listing terms; if no option remains it MUST use existing no-settlement-option
diagnostics. There MUST NOT be a bare-metal minimum-spend publication gate. A setup amount is
the seller's choice; a setup-bearing preset MUST publish only when the mechanism's helper declares
support for setup delivery end and the composition's declaration sets `setup` for that mechanism.

#### Scenario: Dark recurring product

- **WHEN** rate servicing is undeclared but a pool offers recurring and valid reserved candidates
- **THEN** only the reserved option publishes

#### Scenario: Bare-metal preset without minimum spend

- **WHEN** a bounded bare-metal recurring candidate has compatible servicing and no minimum-spend term
- **THEN** minimum-spend absence alone does not block publication

#### Scenario: A setup-bearing preset where setup is not declared

- **WHEN** a recurring clause states a setup amount and the composition's declaration for its mechanism has `setup = false`
- **THEN** that option is omitted with a diagnostic and the listing's other options publish

### Requirement: A compute option's delivery deadline is its clause's, capped at its pool's

A compute option whose mechanism has a lifecycle adapter MUST publish
`lifecycle.delivery_deadline_seconds`: the payments clause's configured
`delivery_deadline_seconds`, however the clause was resolved, never above the value the
composition's pool port gives for the candidate's site and pool; where the clause configures
none, the pool port's value. Both compute compositions MUST supply the port with the
delivery deadline the site projects for the pool, and MUST apply this rule through one shared
function on the once and the recurring path. The projected deadline's reader MUST distinguish
a positive whole number of seconds, absence, and a present value it cannot read — zero, a
negative, a string, a boolean or any other kind — which is not an omission: it MUST make the
pool unresolvable as an unreadable pool declaration does, so the storefront holds what it
derived for that pool, neither withdrawing nor refreshing it, and reports the problem through
publication's diagnostics, while the site's other pools publish. Where a clause's value is lowered to the pool's,
publication MUST report it through its diagnostics, naming the site, the pool, the mechanism,
the configured value and the value published. A compute option with neither MUST publish
without the term and with the diagnostic "a default buyer refuses this option: no delivery
deadline". On an option that publishes a delivery deadline, the adjudication's
`dispute_window_seconds` MUST be at least that deadline plus the authority's advertised
minimum window, and derivation MUST refuse such an option whose window is shorter, on either
path, by omitting that option alone, with a diagnostic, while the candidate's other options
publish.

#### Scenario: A clause states a deadline and the pool port gives none

- **WHEN** a payments clause configures `delivery_deadline_seconds` 1200 and the composition's pool port returns none
- **THEN** the published compute option carries `lifecycle.delivery_deadline_seconds` 1200

#### Scenario: The pool's value is above the clause's

- **WHEN** the pool port returns 1800 and the clause configures 1200
- **THEN** the published option carries 1200 and nothing is reported

#### Scenario: The pool port gives a deadline

- **WHEN** the pool port returns 900 and the clause configures 1200
- **THEN** the published option carries 900, so no commit is refused for asking more than the pool gives, and publication reports that the clause's 1200 was lowered to 900

#### Scenario: The clause states no deadline

- **WHEN** the pool port returns 1800 and the clause configures no deadline
- **THEN** the published option carries 1800

#### Scenario: The projected deadline cannot be read

- **WHEN** a site's projection carries `delivery_deadline_seconds` `"1800"`, a string, for one pool, and valid metadata for another
- **THEN** the first pool is unresolvable: its listing is held as last derived, and the cycle's diagnostics name the pool and its unreadable deadline, never publishing the clause's deadline uncapped
- **AND** the other pool's listing publishes

#### Scenario: The dispute window ends before the deadline can be filed on

- **WHEN** a compute option's deadline is 1200 seconds, the authority's minimum window 3600 and its `dispute_window_seconds` 4000
- **THEN** derivation refuses the option with "the dispute window ends before the delivery deadline can be filed on"

#### Scenario: A once-only option's window cannot cover the pool's deadline

- **WHEN** a candidate's once-only payments clause configures no deadline, the pool port returns 7200 and the clause's dispute window is shorter than 7200 seconds plus the authority's minimum
- **THEN** that option is omitted with `dispute_window_before_delivery_deadline` in the cycle's report, and the candidate's options under its other mechanisms still publish

#### Scenario: A once option with no deadline and a window short of the authority's minimum

- **WHEN** a candidate's once-only payments clause configures no deadline, the pool port returns none and the clause's dispute window is shorter than the authority's minimum
- **THEN** the whole candidate is refused as `payload_unbuildable`, since an option is refused alone only where its window is stated nowhere or falls short of its published deadline

### Requirement: Compute settlement clauses resolve from one shared source

Both compute domains MUST resolve settlement clauses and listing terms field by field through
one shared resolver: storefront override, then the pool hint per GPU model
(`pricing.gpu.<model>`), then the pool hint for the pool (`pricing.settlements`), then the
configuration per model (`[pricing.defaults.gpu.<model>]`), then the flat configuration
(`[pricing]`). Each field resolves whole from the highest tier that states it: a settlement
clause list still replaces lower tiers' lists whole and is never merged across tiers. Capacity
bounds keep their own order, with `capacity_bounds.<mode>` ahead of the model hint. A
configuration or hint an earlier release accepted MUST keep its meaning.

#### Scenario: A pool-level hint below a model hint

- **WHEN** a pool's hint states `pricing.settlements` and, for one GPU model, `pricing.gpu.<model>` settlement clauses
- **THEN** that model's listings use the model hint's clauses and the pool's other listings use the pool-level clauses

#### Scenario: A bare-metal pool states pool-level clauses

- **WHEN** a bare-metal pool's hint states `pricing.settlements`
- **THEN** its listings publish those clauses, as a VM pool's would

### Requirement: Compute rate preset helpers disclose setup pricing
The hosted preset helper for both compute domains MUST construct presets from parts and lifecycle terms, not runtime classes. A setup amount MUST be the seller's explicit choice in both domains, with no minimum-spend gate and no domain-specific default. Both compute compositions MUST install the payments preset helper and its timing projection through one payments-kit function, dark until the composition declares rate servicing. The helper MUST return its clause's own delivery deadline for the composition to override with the pool's, and MUST convert the clause's rate to minor units through one conversion that refuses a rate finer than the asset's precision.

#### Scenario: The compute publication adapter consumes presets
- **WHEN** either compute publication adapter requests on-demand and spot preset parts
- **THEN** the helper supplies setup/rate and the corresponding accepted terms without emitting listings or creating a second publication path

#### Scenario: A setup price is incomplete
- **WHEN** a seller configures a setup-bearing preset without a setup price
- **THEN** the builder refuses the incomplete preset rather than inventing a charge
- **AND** omitting setup permits a valid rate-only option in either domain

#### Scenario: The helper is installed but dark
- **GIVEN** a VM or bare-metal composition with no rate servicing declared
- **WHEN** a recurring clause is published
- **THEN** the installed helper is reached only after the declaration check, which refuses the clause as undeclared
- **AND** both compositions take the helper and timing projection from the same payments-kit function

#### Scenario: A clause's rate is finer than its asset
- **WHEN** an hourly clause rate has more decimal places than the asset's precision
- **THEN** pricing and encoding both refuse it rather than round

#### Scenario: Setup is disclosed
- **WHEN** a declared setup-bearing preset is built
- **THEN** the helper discloses that the setup charge is owed from approval, kept when delivered=true and returned in full when delivered=false for either cause under the delivery_end ruling
- **AND** it does not spread setup over the maximum compute term

#### Scenario: Accepted pricing survives publication changes
- **GIVEN** an accepted spot option and its signed-acceptance-bound rate structure
- **WHEN** its pool is repriced or removes the payee entitlement before materialization or recovery
- **THEN** derivation and buyer checking use the bound rate structure, and notice admission uses the accepted entitlement
- **AND** an unavailable bound structure refuses instead of falling back to the current listing

#### Scenario: Another domain uses a once option
- **WHEN** a reserved compute or API-credit option uses only once parts
- **THEN** the helper does not convert it to rate servicing

### Requirement: A bare-metal result read answers the recorded result while its lease ends

Once a bare-metal lease is ending — from `terminating`, before the site reports a teardown
state, through its release — a buyer's result read MUST answer the recorded result and
receipt when both are recorded, and MUST answer that the result is not ready while either
is not. While the lease is active, a result read under a delivery conflict is refused as
"A bare-metal delivery that conflicts with its recorded result is refused" requires.

#### Scenario: A buyer reads the result of a deal whose lease is ending

- **WHEN** a buyer reads the result of a delivered bare-metal deal whose lease the buyer has
  ended and whose site has not yet begun the teardown
- **THEN** the read answers the recorded result and receipt

#### Scenario: A lease ends before delivery

- **WHEN** a buyer reads the result of a bare-metal deal whose lease ended before any result
  was recorded
- **THEN** the read answers that the result is not ready

### Requirement: A storefront's administrator never authenticates as a party and acts through its own operations

A storefront — VM, bare metal, or API credits — MUST refuse a request signed under the `admin` role on every route whose authorization binds the caller to a deal as a party: a buyer's negotiation, settlement, heartbeat and delivery routes, a route the storefront's own seller principal calls as counterparty, and a service peer's callback. The storefront's seller MUST be its own principal, established by the request's authentication and never by its body. Its administrator MUST act on the storefront's listings, negotiations and deals only through administrator operations, which the storefront carries out as itself and records as the administrator's, so a party's history holds only what that party sent. Every storefront MUST serve a listing's negotiation list and a negotiation's detail, `GET /api/v1/listings/{listing_id}/negotiations` and `GET /api/v1/listings/{listing_id}/negotiations/{neg_id}`, to its administrator alone, through the signed request and response its other administrator routes use, and MUST refuse an unsigned request to either. A storefront's own records of its deals, such as bare-metal lease-ready evidence, MAY admit its administrator as a reader.

#### Scenario: The administrator opens a negotiation as a buyer

- **WHEN** a request signed under the `admin` role by an active administrator principal calls a storefront's negotiation-opening route
- **THEN** it is refused, and no negotiation is opened

#### Scenario: The administrator advances a negotiation

- **WHEN** the administrator advances a negotiation through the advance route
- **THEN** the round is recorded as the administrator's, not the buyer's

#### Scenario: The administrator calls a seller route

- **WHEN** a request signed by an active administrator principal that is not the storefront's own calls a route the storefront's seller principal calls, such as closing a listing
- **THEN** it is refused, and the listing is unchanged

#### Scenario: The administrator interrupts a deal

- **WHEN** the administrator interrupts a deal through the administrator interrupt route
- **THEN** the storefront carries out the interruption as itself and records it as the administrator's

#### Scenario: The API-credits storefront's negotiations are read unsigned

- **WHEN** a caller requests the API-credits storefront's negotiation list or a negotiation's detail without the administrator's signature
- **THEN** the request is refused as unauthenticated and nothing is returned

#### Scenario: The administrator reads a listing's negotiations

- **WHEN** the administrator reads a listing's negotiations on any storefront through that storefront's client
- **THEN** the signed response lists them

### Requirement: A storefront publishes only asking-rate assets the registry admits

A storefront MUST check each asking rate it would publish against the asset pattern the asking-rate contract declares, `^[A-Za-z0-9:._-]{1,66}$`, the registry's own, before publishing. An asking-rate declaration or override naming an asset outside it MUST be unreadable and hold its pool, and no listing carrying such an asking rate may be published. A family rate's asset and a settlement option's price asset are its settlement mechanism's, such as `USD/6`, and the pattern MUST NOT be applied to them.

#### Scenario: A declared asset carries a space

- **WHEN** a pool's asking-rate entry names the asset `US dollar`
- **THEN** that pool's listings are held and the storefront reports the declaration unreadable

#### Scenario: A declared asset is a currency code

- **WHEN** a pool's asking-rate entry names the asset `USD`
- **THEN** the storefront publishes the listing with that rate

#### Scenario: Family rates are in a mechanism's scaled asset

- **WHEN** a shape-priced pool settled through the Arkhai payments mechanism states its family rates in `USD/6`
- **THEN** the storefront publishes the listing with its rate structure and option prices in `USD/6`

### Requirement: Every storefront admits a list of administrator subjects

Every storefront — VM, bare metal, and API credits — MUST admit any number of administrator subjects configured under `[Identity.administrators.<subject>]` (`[identity.administrators.<subject>]` on the API-credits storefront), each naming one principal, or two during a rotation's overlap. A request under the `admin` role MUST be admitted when its signing principal is an active principal of any configured administrator subject: on the VM storefront, as durable state holds it; on the bare-metal and API-credits storefronts, whose administrators are configuration alone, as configured. A subject naming no principal, or more than two, MUST be refused at startup, and so MUST a principal named under two administrator subjects, naming both, before the storefront's trust is built. The API-credits storefront MUST refuse to start when it names no administrator subject. Its flat list `[identity.admin_principals]` is a renamed setting: a configuration stating it in any layer MUST be refused at startup, naming `[identity.administrators]`.

#### Scenario: Three administrators on a bare-metal storefront

- **WHEN** a bare-metal storefront's configuration names three administrator subjects, the storefront's own principal and two operators', each with one principal
- **THEN** it starts, and an administrator read signed by any of the three principals is admitted

#### Scenario: An API-credits storefront admits a second operator

- **WHEN** an API-credits storefront's configuration names its own principal and two operators' principals, each under a subject of its own
- **THEN** an administrator read signed by either operator's principal is admitted

#### Scenario: A subject names three principals

- **WHEN** one administrator subject names three principals
- **THEN** the storefront refuses to start, naming the subject

#### Scenario: One principal under two subjects

- **WHEN** a storefront's configuration names the same principal under two administrator subjects
- **THEN** the storefront refuses to start, naming both subjects

#### Scenario: An API-credits storefront states the retired administrator list

- **WHEN** an API-credits storefront's configuration states `[identity.admin_principals]` in any layer
- **THEN** the storefront refuses to start, naming `[identity.administrators]`

### Requirement: A compute storefront's administrator commands sign with an operator's credential

The VM and bare-metal storefront CLIs MUST resolve their administrator commands' signer through one resolution. When the CLI's configuration names `[Administrator.credential]`, an exact credential reference through the identity kit's providers (`secret_file.v1`, `keyring.v1` or `environment.v1`), administrator commands MUST sign with that credential in the scheme `[Administrator] scheme` states, `ed25519` or `eip191`, without matching it against `[Identity.principal]`; a reference named without a scheme, or a scheme without a reference, MUST be refused before any request. Otherwise they MUST sign as the storefront from its configured credential file. In both cases a command MUST address its request to, and verify its answer against, the storefront's configured `[Identity.principal]`, and MUST NOT learn that principal from an answer. A credential that cannot be loaded MUST be refused before any request, naming the reference's fingerprint and never the secret. A command that signs as the storefront's seller MUST refuse before any request when an operator credential is configured, naming the command and that it runs in the storefront's pod. Each CLI MUST serve `status`, which prints the storefront's signed system status through the administrator client, every field the storefront sent, its `identity.inactive_configured` read through the canonical client's typed `identity` field, and, when the storefront omits that field, that the storefront does not report inactive principals rather than an empty list. The client MUST read the field as absent only when the key is absent; a present `identity` that is not an object whose `inactive_configured` is a list of entries each naming an authority, a subject, a principal and a cause of `never_bound` or `not_active`, `null` included, MUST be refused as a malformed status, and `status` MUST exit with an error naming the field. Each storefront's signed status MUST carry `identity.inactive_configured`, an empty list when none is inactive. Each CLI MUST also serve `administrator create-key --reference <provider>:<locator>`, which generates an Ed25519 key through a provider that can write one, `secret_file.v1` or `keyring.v1`, refuses `environment.v1` before generating anything, naming the provider as read-only, refuses a reference already holding a secret, and prints only the key's principal and the administrator entry naming it.

#### Scenario: An operator's pinned key administers from its own machine

- **WHEN** an operator's configuration names the storefront's URL, its principal, and an `[Administrator.credential]` holding a key pinned under an administrator subject of its own, and the operator runs `pool-override list`
- **THEN** the request is signed by the operator's principal with the storefront's principal as its audience, the storefront admits it, and its answer verifies against the storefront's principal

#### Scenario: An operator's EIP-191 key administers

- **WHEN** an operator's configuration names `[Administrator] scheme = "eip191"` and an `[Administrator.credential]` holding an EIP-191 key pinned under an administrator subject of its own
- **THEN** administrator commands sign as that key's EIP-191 principal, and the storefront admits them

#### Scenario: An operator's key is not pinned

- **WHEN** the operator's key is not an active principal of any configured administrator subject
- **THEN** the storefront refuses the request with a signed 403, and the command exits 1 with the storefront's refusal

#### Scenario: The configuration names another storefront's principal

- **WHEN** the operator's configuration names one storefront's principal and its URL reaches another storefront
- **THEN** the reached storefront refuses the request with a signed 421 `audience_mismatch`, and nothing is changed

#### Scenario: In-pod use is unchanged

- **WHEN** a storefront's own configuration names no `[Administrator]` and its principal is a configured administrator
- **THEN** an administrator command signs as the storefront from its configured credential file and is admitted

#### Scenario: A seller command runs in operator mode

- **WHEN** an operator's configuration names an `[Administrator.credential]` and the operator runs `escrow claim`
- **THEN** the command refuses before sending any request, naming the command and that it runs in the storefront's pod

#### Scenario: An operator generates a key

- **WHEN** an operator runs `administrator create-key --reference secret_file.v1:<absolute path>` for a path holding no file
- **THEN** an owner-only key file is created there, and the command prints its principal and the administrator entry naming it, and nothing secret

#### Scenario: An operator generates a key over an existing one

- **WHEN** the reference already holds a secret
- **THEN** the command refuses and the existing secret is unchanged

#### Scenario: An operator generates a key into an environment variable

- **WHEN** an operator runs `administrator create-key --reference environment.v1:<name>`
- **THEN** the command refuses, naming the provider as read-only, and creates nothing

#### Scenario: An operator reads an inactive configured principal

- **WHEN** an operator runs `status` against a storefront whose configuration names a principal never bound to its subject
- **THEN** the printed status lists it under `identity.inactive_configured` with cause `never_bound`

#### Scenario: An operator reads the whole status

- **WHEN** an operator runs `status` against a storefront whose signed status reports its lifecycle loops and its time source
- **THEN** the printed status carries both, beside `identity`

#### Scenario: An operator reads status from a storefront that does not report inactive principals

- **WHEN** an operator runs `status` against a storefront whose signed status omits `identity`
- **THEN** the printed status says the storefront does not report inactive principals, rather than showing an empty list

#### Scenario: A storefront sends a malformed `identity`

- **WHEN** an operator runs `status` against a storefront whose signed status carries `identity` as `null`, or as a value that is not an object holding a valid `inactive_configured` list
- **THEN** the command exits with an error naming the malformed `identity` field, and does not print that the storefront does not report inactive principals

### Requirement: One pool override is read by an operation of its own

A storefront that serves pool overrides MUST serve the read of one override as `GET /api/v1/admin/pool-overrides/entry`, taking `site_id`, `pool_id` and `offering_mode` in the query and binding all three into the signed resource, apart from the list at `GET /api/v1/admin/pool-overrides`. An override that does not exist MUST be answered 404.

#### Scenario: An administrator reads one override

- **WHEN** the administrator requests the entry for one site, pool and offering mode
- **THEN** the storefront answers that override alone, under a signed resource naming the three

#### Scenario: The list is given an override's identifiers

- **WHEN** the administrator requests the list with `site_id`, `pool_id` and `offering_mode` in its query
- **THEN** it is not answered as the read of one override

## Evidence

- Canonical listing, negotiation, settlement, fulfillment, and stage-log principals: `core/storefront/tests/unit/test_settle_identity_models.py`, `test_sqlite_client_escrow_fulfillment_identity.py`, and `test_stage_log_identity.py`.
- Body binding, durable replay classification, exact-retry outcome recovery, and signed responses: `kit/authenticated-requests/tests/integration/test_admission.py`, `core/storefront/tests/integration/test_admission.py`, and `domains/vms/storefront/tests/integration/test_admin_api.py`.
- Durable administrator/service-peer ownership and two-proof rotation lifecycle: `core/storefront/tests/integration/test_identity_authority.py`, `test_identity_lifecycle.py`, and `core/storefront/tests/integration/test_service_peers.py`.
- Projection-backed candidate derivation is the only path, with no setting that selects another: `domains/vms/storefront/tests/unit/test_config_loader.py::test_settings_toml_provides_baseline_defaults`, `domains/vms/storefront/tests/integration/test_reconciler_projection.py`, and `test_reconciler_derivation.py`.
- The storefront holds no physical-resource authority — no physical-resource route, no local inventory read by status or publication, and the retired inventory tables dropped by the chain: `domains/vms/storefront/tests/unit/test_server_app_composition.py::test_the_storefront_mounts_no_physical_resource_route` and `domains/vms/storefront/tests/integration/test_migration_chain.py`; retired settings refused at render and edit: `helm/charts/storefront/tests/test_render.py` and `domains/vms/storefront/tests/unit/cli/test_config.py`.
- Generic publication source, runner, and plugin discovery: `core/storefront/tests/unit/test_publication_sources.py`, `test_publication_runner.py`, and `test_publication_plugins.py`.
- Registry fan-out and publication persistence: `core/storefront/tests/unit/test_registry_publication.py` and `domains/vms/storefront/tests/unit/test_publications_wiring.py`.
- Domain-runtime bundle and VM wiring: `domains/vms/storefront/tests/unit/test_domain_runtime_wiring.py`.
- Global pause state: `domains/vms/storefront/tests/unit/test_order_pause_state.py` and `tests/integration/test_admin_api.py`.
- Status reports per-site projection state and no resource count: `domains/vms/storefront/tests/unit/services/test_system_service.py`, `domains/vms/storefront/tests/integration/test_admin_api.py`, `domains/bare_metal/storefront/tests/test_http_system.py`, and `e2e-tests/tests/smoke/test_storefront_smoke.py`.
- Site-scoped derivation keys and collision resistance (VM and bare-metal): `domains/vms/storefront/tests/unit/test_reconciler.py`; a bare-metal listing is keyed by the common binding's derivation key, whose source identity includes the pool: `domains/bare_metal/tests/test_storefront_publication.py` and `domains/bare_metal/storefront/tests/test_publication_cycle.py`.
- Site-pinned claim routing, including the collision case placement policy would otherwise choose wrongly: `core/storefront/tests/unit/test_aggregation.py`. Mapped-listing routing reached through the real admin, negotiation-hold, and settlement/fulfillment entry points: `domains/vms/storefront/tests/integration/test_admin_api.py`, `domains/vms/storefront/tests/integration/test_negotiate_controller.py`, and `domains/vms/storefront/tests/integration/test_vm_delivery_path.py`.
- Domain-owned listing-cardinality resolution, bucket-sourced fungible candidates, multi-member specific-resource derivation, the resource-keyed derivation-key collision fix, and the live (never persisted) hold-preference cap: `domains/vms/storefront/tests/unit/test_reconciler.py`, `domains/vms/storefront/tests/unit/test_listing_cardinality_mode.py`, `domains/vms/storefront/tests/unit/test_sync_negotiation_hold_cap.py`, `domains/vms/storefront/tests/unit/test_remote_capacity_client.py`, and `domains/bare_metal/storefront/tests/test_publication_cycle.py`.
- Region/SLA hint resolution (including SLA's storefront-wide trust gate) and negotiation-floor pricing-policy precedence: `domains/vms/storefront/tests/unit/test_pool_descriptors.py`, `domains/vms/storefront/tests/unit/test_pricing_resolution.py`, and `domains/vms/storefront/tests/unit/test_reconciler.py`.
- Structured publication defaults and preview-first, typed, backed-up atomic migration with ambiguity refusal: `domains/vms/storefront/tests/unit/test_config_loader.py` and `test_publication_migration.py`.
- Complete bare-metal seller composition, immutable listing/thread binding, selected-site lifecycle, result redaction, restart, and contribution wiring: `domains/bare_metal/storefront/tests/test_http_negotiation.py`, `test_persistence.py`, `integration/test_delivery_path.py`, `test_site_clients.py`, `test_domain_runtime.py`, and `test_app_composition.py`.
- Every VM listing is a listing shape — the override, hint, and default-generator sources, per-model default shapes, and publishing exactly the declared quantities: `domains/vms/storefront/tests/unit/test_reconciler.py` (`TestListingShapes`, `TestStorefrontOverrideTier`), `domains/vms/domain/tests/test_shape_generation.py`, `test_storefront_adapter.py`, and `domains/vms/storefront/tests/integration/test_publication_loop.py`. A shape's declared quantities, not pool defaults, size the VM: `domains/vms/provisioning/adapter/tests/unit/test_vm_fulfillment_plan.py` (`TestSizingPrecedence`).
- Shape feasibility agrees with the site ledger on declared and available capacity, members, and buckets: `domains/vms/storefront/tests/integration/test_shape_feasibility.py`.
- Shape-bearing derivation identity and the seller-state carry-over across it, reported through system status: `domains/vms/storefront/tests/integration/test_listing_identity_carryover.py` and `test_publication_loop.py`.
- Storefront pool overrides — the kit's store, reader, write check, status, and route service: `kit/pool-overrides/tests/unit/` and `kit/pool-overrides/tests/integration/`; through the storefront app and its typed clients, including a non-home site, refused writes, and commercial terms reaching a listing: `domains/vms/storefront/tests/integration/test_pool_overrides_api.py`; a home-site pool ignoring a retained legacy record: `domains/vms/storefront/tests/integration/test_reconciler_derivation.py`; the VM vocabulary: `domains/vms/storefront/tests/unit/test_vm_pool_override_contribution.py`; the administrator contract: `domains/vms/storefront/tests/integration/test_administrator_reach.py`.
- A site whose projection is not held holds its listings, and an empty projection derives nothing: `domains/vms/storefront/tests/integration/test_reconciler_projection.py` and `test_pool_overrides_api.py`.
- A VM pool that states no region is held by publication and reported, its published listings stay open, and availability reconciliation still closes a sold-out one: `domains/vms/storefront/tests/integration/test_publication_loop.py` and `test_reconciler_projection.py`.
- An operation that changes a site's capacity refreshes that site before reconciling inline: `domains/vms/storefront/tests/integration/test_pool_overrides_api.py` and `e2e-tests/tests/e2e/roles/scenarios/vms/test_compute_dynamic_listings.py`.
- Asking rates through each storefront app and its typed clients — declared and override rates reaching the listing a buyer reads, an empty override withholding a rate, in-place refresh, independence from settlement rates, each seller site's rate reaching only its own listing, and holds on an unreadable declaration or a bound conflict: `domains/vms/storefront/tests/integration/test_pool_overrides_api.py` and `domains/bare_metal/storefront/tests/test_http_publication_rates.py`; resolution and the edge matrix: `kit/resource-pools-contracts/tests/unit/test_asking_rate_resolution.py`, `domains/vms/storefront/tests/integration/test_reconciler_projection.py`, and `domains/bare_metal/storefront/tests/test_publication_cycle.py`; across running services: `e2e-tests/tests/e2e/roles/scenarios/bare_metal/test_bare_metal_publication.py` (stages 05b–05d).
- Bare metal's pool overrides — the route service, the administrator routes and their refusals, override status read from the site's held resource-pool projection (unknown until a poll holds the site), effective lease bounds, and the command: `kit/pool-overrides/tests/unit/test_route_service.py`; `domains/bare_metal/storefront/tests/test_pool_overrides_api.py`, whose `test_status_follows_the_held_projection_of_the_overrides_site` and `test_status_is_unknown_until_a_poll_holds_the_site` prove the status; `test_pool_override_terms.py` and `test_publication_cycle.py` for the lease bounds; and `test_pool_override_cli.py`.
- Listing shapes end to end — a stated shape discovered by a memory query, reserved at its declared quantities, and replaced through a storefront override; and a pool stating a constrained shape publishing its base shape, with no constraint reaching the storefront's or the registry's listing: `e2e-tests/tests/e2e/roles/scenarios/vms/test_listing_shapes.py` (stage 08 for constraints).
- A VM listing's admissibility per listing — splitting stated shapes, resolving each against the configured default with labelled tiers, an override not inheriting the hint's constraints, and identity over the base shape: `domains/vms/storefront/tests/unit/test_listing_shape_resolution.py`; the generator bounded by the configured default: `domains/vms/domain/tests/test_shape_generation.py`. Withholding an inadmissible offer, closing a listing whose policy cannot be computed while the pool's others publish, holding an unreadable base shape, the reports, and rate holds not reopening an excluded listing: `domains/vms/storefront/tests/integration/test_reconciler_derivation.py` (`TestShapeAdmissibility`, cases in `tests/_reconciler_cases.py`) and `test_reconciler_projection.py`.
- The configured default parsed once and refused at startup when malformed: `domains/vms/storefront/tests/unit/test_startup_admissibility_default.py` and `test_admissibility_default_composition.py`; reaching a publication cycle, withholding and closing listings, and its reports in system status, through the storefront app: `domains/vms/storefront/tests/integration/test_publication_loop.py`.
- The VM override write check: `domains/vms/storefront/tests/unit/test_vm_pool_override_contribution.py`; refusals and a constrained override stored and publishing its base shape, through the typed client: `domains/vms/storefront/tests/integration/test_pool_overrides_api.py`.

- Common multi-domain listing bindings, collision-safe derivation, frozen publication sources, and exact public mode: `core/storefront/tests/integration/test_domain_bindings.py`, `core/storefront/tests/unit/test_publication_runner.py`, `test_publication_plugins.py`, and `domains/vms/storefront/tests/unit/test_publication_wiring.py`.
- Retiring registry listings a storefront does not hold open — the cross-registry client's paged per-registry read and its per-registry failure: `core/storefront/tests/unit/test_multi_registry_publisher_listings.py`; the held set: `core/storefront/tests/integration/test_open_listing_ids.py`; the sweep's decisions, preview, unreachable registry, and refused close: `kit/capacity-publication/tests/unit/test_registry_sweep.py`; each storefront's pass, a held listing and another offering mode's left open: `domains/vms/storefront/tests/integration/test_publication_loop.py` (`test_a_cycle_closes_registry_listings_the_storefront_does_not_hold`, `test_a_listing_held_through_a_site_outage_stays_open_at_the_registry`), `domains/bare_metal/storefront/tests/test_publication_cycle.py`, and `domains/apicredits/storefront/tests/integration/test_publish_reconcile.py`; the registry paging a publisher's open listings by offset, each stating its offering mode: `core/registry/tests/integration/test_listings.py::TestListPublisherListings::test_open_listings_page_by_offset_to_the_end`.
- Publication through the storefront app — the loop's cycle, dry run, and pause; unbacked and backed derivation; refresh, close, hold, and reopen; the two-domain registry; backed-only capacity events; publish-then-negotiate; round zero's inventory guard; and each registry's outcome and convergence: `domains/vms/storefront/tests/integration/test_publication_loop.py`, with the app in `domains/vms/storefront/tests/publication_app.py`.
- Joint per-generation reading of pool declarations, including the older-producer rule and an empty generation: `kit/resource-pools-contracts/tests/unit/test_site_declarations.py`. The projection's shape on both sides of the site boundary: `kit/resource-pools-contracts/src/market_resource_pools_contracts/fixtures/resource_pools.py`, validated in `provisioning/compute/service/tests/integration/test_capacity_api.py` and built by the storefront's publication tests.
- Listing identity, the reconciliation comparison, and availability reconciliation of backed listings only: `domains/vms/storefront/tests/unit/test_listing_comparison.py` and `test_reconciler.py`.
- Unbacked listings publish only options their domain does not fulfil through capacity: `domains/vms/storefront/tests/unit/test_unbacked_settlement_options.py` and `test_settlement_composition.py`.
- Each publisher builds only its named contributions: `core/storefront/tests/unit/test_publication_plugins.py` and `domains/vms/storefront/tests/unit/test_publication_wiring.py`.
- Durable seller close, kept by every later write: `core/storefront/tests/integration/test_listing_closure.py`, `kit/capacity-publication/tests/unit/test_publication.py`, `domains/apicredits/storefront/tests/integration/test_publish_reconcile.py`, and `domains/bare_metal/storefront/tests/test_publication_cycle.py`.
- Registry convergence: `core/storefront/tests/integration/test_listing_closure.py`, `kit/capacity-publication/tests/unit/test_registry_convergence.py`, and `domains/apicredits/storefront/tests/unit/test_capacity_reconcile_converges.py`.
- A listing's prices published in `pricing`, and registry repair through the domain's candidate — each domain's first publication refused by a registry and repaired by the next pass, every body validating against its registry's listing schema and the repair equal to the first publication: VM, shape-priced with an asking rate, `domains/vms/storefront/tests/integration/test_publication_loop.py`; bare metal, `domains/bare_metal/storefront/tests/test_http_publication_rates.py`; API credits, against its own registry schema, `domains/apicredits/storefront/tests/integration/test_publish_reconcile.py`. The kit sending the candidate, not the stored row: `kit/capacity-publication/tests/unit/test_registry_convergence.py`. The publication codecs: `domains/vms/storefront/tests/unit/test_listing_publication_codec.py` and `domains/bare_metal/tests/test_storefront_publication.py`.
- Loop controls through the storefront's client: `domains/vms/storefront/tests/integration/test_publication_loop.py`.
- Bare-metal shape derivation and its holds: `domains/bare_metal/tests/test_shapes.py`, `test_storefront_publication.py`, and `test_publication.py`; the published flat fields against the compute schema, `test_schema.py`.
- Bare-metal publication with shape-bearing identity, successors, region holds, and reports: `domains/bare_metal/storefront/tests/test_publication_cycle.py` and `test_persistence.py`; system evidence in `e2e-tests/tests/e2e/roles/scenarios/bare_metal/test_bare_metal_publication.py`, stages 03b and 06.
- The whole-unit claim and its admission by the site's own matcher: `domains/bare_metal/storefront/tests/test_claims.py`, `integration/test_site_reservation.py`, and `test_http_settlement.py`.
- The bare-metal opening recheck: `domains/bare_metal/tests/test_inventory_guard.py` and `domains/bare_metal/storefront/tests/test_http_negotiation.py`, through the canonical client.
- A settlement request restates no negotiated term: `domains/vms/storefront/tests/unit/test_settlement_start_authority.py`, `domains/vms/buyer/tests/test_vm_settlement_helpers.py`, and `domains/bare_metal/storefront/tests/test_http_settlement.py`.

The installed bare-metal contribution supplies an independently runnable seller composition. Shared shells consume that contribution and the common immutable binding and lifecycle contexts; they do not replace the domain-owned codecs, seller policy, provisioning adapters, or fulfillment hook.
