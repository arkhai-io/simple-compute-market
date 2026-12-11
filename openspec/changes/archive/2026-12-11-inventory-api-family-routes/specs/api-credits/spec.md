## MODIFIED Requirements

### Requirement: Quota-backed publication
An API-credits listing MUST identify a named service and an authoritative quota resource, and MUST be derived from a route registered at the credits service, whose identity is that quota resource and whose registered service is the listing's, joined with the offer the storefront's configuration states for that service. An API-credits listing MUST NOT state an address; the interface description a route registers MAY be published with it. Derivation MUST require the route to be enabled with available capacity, and MUST resolve the backing the route's pool declares from the credits service's resource-pool projection, which carries each pool's declarations. Listing derivation MUST record the listing's immutable durable binding — site, offering mode, quota resource, pool, domain identity and version, and backing — and every capacity effect, reconciliation, and recheck MUST build the listing's binding from that record, never from the published listing. Listing derivation MUST resolve the listing's settlement options from the settlement clauses its offer states, or from the storefront's configured defaults when it states none, and a pool whose backing leaves none of them for the domain to publish MUST yield no listing. Reconciliation MUST close an open capacity-backed listing when authoritative availability reaches zero and MAY reopen it when availability later becomes positive, but only while its quota resource is still in its bound pool and that pool declares the listing's bound backing; an unavailable authority MUST preserve the last complete listing state rather than be interpreted as zero. Every reconciliation pass, whatever capacity event triggered it, MUST also close any open listing, backed or not, whose route is not enabled, whose quota resource is no longer in its bound pool, or whose bound pool is disabled, no longer advertises `api_credits`, or declares a backing other than the listing's bound backing; a site whose pools cannot be read MUST close nothing. A listing whose bound pool's declarations do not resolve MUST be held, neither closed nor refreshed, until they resolve, unless its route is not enabled, which closes it, and an acceptance against it MUST be refused as a declared mismatch. A pool declaration changed without a capacity event closes its listings on the next reconciliation pass, and the listing-source check refuses them until then. The storefront MUST refuse to start against a database holding a listing with no durable binding, naming the listing and that no binding can be derived for it.

#### Scenario: Quota is exhausted and later replenished
- **WHEN** reconciliation observes zero available units for an open capacity-backed listing and later observes at least one available unit
- **THEN** it closes the listing and subsequently republishes it from the new authoritative view

#### Scenario: Quota authority is unavailable
- **WHEN** reconciliation cannot obtain an authoritative availability view
- **THEN** it neither closes nor reopens the listing based solely on that failure

#### Scenario: An open listing's source changes while quota remains
- **WHEN** a reconciliation pass finds an open listing's quota resource moved to another pool, even one declaring the same backing, or its bound pool declaring another backing, while the resource still has available units
- **THEN** the listing closes, and it is not reopened while that mismatch holds

#### Scenario: A listing is created
- **WHEN** the credits service holds an enabled route in a backed pool and the storefront's configuration states an offer for its service
- **THEN** the listing and its durable binding, recording the pool's declared backing, are stored together before registry publication

#### Scenario: A route is withdrawn
- **WHEN** the operator registers an open listing's route as not enabled
- **THEN** the listing closes, whether or not its backing bounds availability

#### Scenario: A pool's declarations do not resolve
- **WHEN** a reconciliation pass finds an open listing whose bound pool's declarations are absent, malformed, or contradictory, its quota exhausted or not
- **THEN** the listing is neither closed nor refreshed until the pool resolves, and an acceptance against it is refused as a declared mismatch

#### Scenario: Two listings share a quota resource
- **WHEN** the storefront's configuration states two offers for the service of one route
- **THEN** no two listings share the route's quota resource: one listing is derived, and the second offer is refused naming the route

#### Scenario: A listing states an address
- **WHEN** a listing candidate carries a base URL
- **THEN** it is refused before it is published

#### Scenario: A listing is created with settlement clauses
- **WHEN** an offer names its settlement clauses
- **THEN** the listing's settlement options are resolved from those clauses rather than the configured defaults

#### Scenario: A database predates listing bindings
- **WHEN** the storefront starts against a database holding a listing with no durable binding
- **THEN** it refuses to start, naming the listing and that its binding cannot be derived

### Requirement: An API-credit listing is rechecked against its source

Before every seller decision in a negotiation round, and before a buyer's or an
administrator's acceptance, the API-credit storefront MUST recheck the listing
against its source: that its quota resource is still declared in the pool its
durable binding records, that its route is enabled, that the pool is enabled and advertises `api_credits`, and that the pool's backing equals the
listing's bound backing. For a capacity-backed listing it MUST also require at least
one available unit. A source it cannot confirm MUST be refused as retryable. A
buyer's exit MUST NOT be rechecked.

#### Scenario: The pool stops advertising API credits

- **WHEN** a buyer negotiates against a listing whose pool no longer advertises `api_credits`
- **THEN** the seller rejects with a declared-match reason

#### Scenario: The route is withdrawn

- **WHEN** a buyer negotiates against a listing whose route is registered as not enabled
- **THEN** the seller rejects with a declared-match reason

#### Scenario: The quota resource moves to another pool

- **WHEN** a buyer negotiates against a listing whose quota resource is now declared in a pool other than the one its binding records, even one declaring the same backing
- **THEN** the seller rejects with a declared-match reason

#### Scenario: Quota is exhausted

- **WHEN** a buyer negotiates against a capacity-backed listing whose quota resource has no available unit
- **THEN** the seller rejects with the availability reason

#### Scenario: The credits service cannot be reached

- **WHEN** the listing's source cannot be confirmed
- **THEN** a seller decision that would counter or accept, and any acceptance, is refused as retryable
