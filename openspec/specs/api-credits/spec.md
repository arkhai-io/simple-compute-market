# API Credits Specification

## Purpose

Define the authority, negotiation, quota, issuance, settlement, and online-consumption contract for prepaid access to a named API service.

## Requirements

### Requirement: Versioned API-credits vocabulary
The API-credits domain MUST validate listings, round-zero provision intent, negotiated terms, and fulfillment results against the `api_credits.v1` domain contract. Provision intent MUST use version `1`, request a positive integer quantity, and select either a new key or an existing key identified by `key_id`.

#### Scenario: Invalid provision intent is received
- **WHEN** provision intent has another kind or version, a quantity below one, or existing-key mode without `key_id`
- **THEN** the domain rejects it before policy or settlement processing

### Requirement: Quota-backed publication
An API-credits listing MUST identify a named service and an authoritative quota resource. Publication from quota MUST require that resource to exist with available capacity, and MUST resolve the backing the resource's pool declares from the credits service's resource-pool projection, which carries each pool's declarations. Listing creation MUST record the listing's immutable durable binding — site, offering mode, quota resource, pool, domain identity and version, and backing — and every capacity effect, reconciliation, and recheck MUST build the listing's binding from that record, never from the published listing. Listing creation MUST resolve the listing's settlement options from the settlement clauses the operator submits, or from the storefront's configured defaults when none are submitted, and a pool whose backing leaves none of them for the domain to publish MUST yield no listing. Reconciliation MUST close an open capacity-backed listing when authoritative availability reaches zero and MAY reopen it when availability later becomes positive, but only while its quota resource is still in its bound pool and that pool declares the listing's bound backing; an unavailable authority MUST preserve the last complete listing state rather than be interpreted as zero. Every reconciliation pass, whatever capacity event triggered it, MUST also close any open listing, backed or not, whose quota resource is no longer in its bound pool, or whose bound pool is unresolvable, disabled, no longer advertises `api_credits`, or declares a backing other than the listing's bound backing; a site whose pools cannot be read MUST close nothing. A pool declaration changed without a capacity event closes its listings on the next reconciliation pass, and the listing-source check refuses them until then. The storefront MUST refuse to start against a database holding a listing with no durable binding, naming the listing and that no binding can be derived for it.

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
- **WHEN** an operator creates a listing for a quota resource in a backed pool
- **THEN** the listing and its durable binding, recording the pool's declared backing, are stored together before registry publication

#### Scenario: Two listings share a quota resource
- **WHEN** an operator creates a second listing over a quota resource that already has an open listing
- **THEN** each listing records its own durable binding, both naming that quota resource as their source

#### Scenario: A listing is created with settlement clauses
- **WHEN** an operator creates a listing and names its settlement clauses
- **THEN** the listing's settlement options are resolved from those clauses rather than the configured defaults

#### Scenario: A database predates listing bindings
- **WHEN** the storefront starts against a database holding a listing with no durable binding
- **THEN** it refuses to start, naming the listing and that its binding cannot be derived

### Requirement: Quantity-scaled pricing
API-credits negotiation MUST interpret an advertised escrow rate as a per-credit-unit rate and compute the scalar reference payment as quantity multiplied by that rate in payment base units. Seller policy MUST evaluate offers against the same quantity-scaled reference amount. A hidden-reserve listing MUST have an operator-configured minimum price before it can accept an offer.

#### Scenario: Buyer requests several credits
- **WHEN** a buyer requests three credits from a listing whose accepted unit rate is 100 base units
- **THEN** buyer and seller policy use 300 base units as the scalar reference payment

### Requirement: Advisory negotiation checks and authoritative issuance
Negotiation-time quota and key checks MUST be advisory guards over captured views ([`adversarial-design.md`, "A copy of another party's rule only avoids a refusal"](../../../docs/guidance/engineering/adversarial-design.md#a-copy-of-another-partys-rule-only-avoids-a-refusal)). The quota check MUST compare a requested quantity with captured availability only for a listing whose backing is bounded by availability, and MUST report itself not applicable otherwise. Existing-key negotiation MUST reject known revoked keys, keys owned by another wallet, and unavailable keys while allowing an active unowned key to receive an open top-up. Issuance MUST recheck key status and ownership at the credits service and MUST commit a live quota hold or atomically reserve fresh quota before granting credits.

#### Scenario: Captured quota cannot satisfy the request
- **WHEN** the captured availability is two units and the buyer requests three
- **THEN** negotiation rejects the request without placing a quota hold

#### Scenario: Negotiation view is stale at issuance
- **WHEN** accepted terms reach issuance after their hold expired or key state changed
- **THEN** the credits service repeats authoritative quota and key checks before changing the balance

### Requirement: Idempotent credit issuance

The credits service MUST own API-key hashes, balances, grants and consumption records. A new key MUST be derived through issuance, store only a hash of its bearer secret and bind the canonical owner. A grant MUST be unique by deterministic fulfillment identity derived uniformly from negotiation ID; exact issuance retries MUST NOT grant or reserve quota twice. An unused new-key retry MAY rotate its secret; a retry after use MUST NOT reveal one.

#### Scenario: Issuance is retried

- **WHEN** the same deterministic fulfillment identity and immutable authorization are issued more than once
- **THEN** balance and quota change only once while any replacement secret follows the unused-key rule

### Requirement: Finite quota commitment
Issued credits MUST commit finite authoritative quota through an open-ended reservation whose lease end is absent. Consuming credits MUST reduce the key balance without returning units to sellable quota. Capacity becomes sellable again only when the authoritative quota resource is explicitly increased or otherwise released by an owning operation.

#### Scenario: Buyer consumes purchased credits
- **WHEN** requests consume units from an issued key
- **THEN** the key balance decreases while the committed quota remains unavailable for another sale

### Requirement: Verified settlement fulfillment

The storefront MUST authorize issuance only after its selected settlement stage produces verified SettlementEvidence. Pending progress MUST authorize no grant. Successful delivery MUST persist fulfillment identity and private buyer credentials; public results MUST omit bearer secrets. If a stage's downstream attestation fails after issuance, that stage MUST attempt compensating balance adjustment and revoke a key newly created by the failed operation.

#### Scenario: Settlement evidence is invalid

- **WHEN** accepted escrow or payment evidence fails its stage's verification
- **THEN** the storefront authorizes no issuance and creates no credit grant

#### Scenario: New-key issuance succeeds

- **WHEN** verified settlement produces a successful issuance job
- **THEN** the storefront persists credentials for buyer retrieval and exposes a secret-free public fulfillment result

#### Scenario: Attestation fails after issuance

- **WHEN** the selected Alkahest stage fails its post-issuance on-chain fulfillment
- **THEN** its continuation attempts balance compensation and new-key revocation without making common issuance compare mechanism IDs

### Requirement: Online bearer consumption
An API gate MUST parse bearer credentials as `<key_id>.<secret>`, verify them through the credits service, and consume a configured fixed amount for each admitted request. Missing or invalid credentials MUST return unauthenticated status, revoked credentials MUST return forbidden status, and exhausted credentials MUST return payment-required status with purchase guidance. Every consumption request MUST carry an idempotency key, and service-side consumption MUST be idempotent per key and idempotency key, so an exact retry of a consume runs again and charges once; a consume whose idempotency key is already recorded for its key MUST be answered as a duplicate before the key's status is checked, so its retry after a revocation still tells the caller it applied. Optional middleware caching or batching MUST remain subordinate to the credits service as balance authority.

#### Scenario: Key balance is exhausted
- **WHEN** admitted requests consume the final available units and another request arrives
- **THEN** the next request is rejected as payment required without creating a negative authoritative balance

#### Scenario: Consumption request is retried
- **WHEN** a middleware repeats consumption for one key with the same idempotency key
- **THEN** the credits service charges the balance at most once

#### Scenario: A consume is retried after its key was revoked
- **WHEN** a consume applies, its acknowledgement is lost, the key is then revoked, and the consume's exact retry arrives
- **THEN** the credits service answers it as a duplicate, charging nothing, rather than refusing it as revoked

#### Scenario: Consumption omits its idempotency key
- **WHEN** a consumption request carries no idempotency key
- **THEN** the credits service refuses it before charging any balance

### Requirement: Payment grants are principal-bound and exact once

The accepted Agreement MUST bind service, positive quantity, key mode and optional key ID, canonical parties, amount, asset and selected policy. The storefront's stage MUST verify authoritative settlement evidence before creating an immutable issuance authorization. The credits authority MUST key grants by negotiation-derived fulfillment identity and reject changed reuse against its request digest without recognizing settlement mechanisms. Key ownership, balance and quota remain authority-owned.

#### Scenario: Issuance acknowledgement is lost

- **WHEN** the authority commits a grant but the storefront did not record its response
- **THEN** retry retrieves or resumes the same grant without creating another key or increasing balance again

#### Scenario: Existing key belongs to another principal

- **WHEN** a top-up targets a key owned by a different canonical principal
- **THEN** the authority rejects issuance without changing quota or balance

### Requirement: Payment progress and credentials remain separate

The storefront MUST re-drive nonterminal issuance using accepted negotiation, verified evidence and deterministic grant identity. Public progress MUST omit bearer secrets; credentials MUST use authenticated private results. Pending or unverified settlement MUST authorize no issuance. Progress and re-drive MUST read evidence and domain state rather than compare mechanism IDs or treat an escrow-shaped row as authorization.

#### Scenario: Buyer retries provisioning state

- **WHEN** seller state is nonterminal after verified settlement
- **THEN** settlement resumes or retrieves the same issuance instead of returning pending forever

### Requirement: API-credit role tables own settlement dispatch

The API-credit buyer and seller MUST each compose one supported-mechanism table. Buy, standalone negotiation (including `--from`), accepted-run settlement, seller acceptance hooks and seller settlement MUST use the corresponding entry. Mechanism-specific option, mandate, expiry and post-issuance behavior MUST stay inside entries rather than controllers, negotiation orchestration or common credit issuance.

#### Scenario: Both payment and Alkahest are supported

- **WHEN** accepted API-credit Agreements select either supported mechanism
- **THEN** the same role declaration selects its stage and common issuance receives verified evidence without a mechanism switch

#### Scenario: Payment-only standalone negotiation

- **WHEN** `market credits negotiate` selects an advertised payment option
- **THEN** its buyer entry supplies the payer account and unscaled payment prices without requiring wallet, chain or token inputs
- **AND** the run retains exact Agreement bytes and settlement data for accepted-run settlement

#### Scenario: Standalone negotiation resumes

- **WHEN** an interrupted round loop resumes after fresh mechanism admission changes
- **THEN** it retains the recorded selection, provision terms and scaled opening/ceiling without reselecting a mechanism or scaling prices again

### Requirement: Credits service consumes issuance authorization only

The credits service MUST receive the storefront's existing authenticated immutable issuance command, not raw settlement evidence, a mechanism ID or an escrow reference. The command MUST bind negotiation-derived fulfillment identity, canonical owner, service, quota resource, quantity, key target and request digest. The service MUST validate identity/digest and repeat authoritative quota and key checks before granting.

#### Scenario: A new settlement mechanism authorizes the same purchase

- **WHEN** its storefront stage produces verified evidence and constructs a valid authorized issuance command
- **THEN** the credits service commits the grant without importing that mechanism, parsing its evidence or updating a mechanism allowlist

#### Scenario: Authorization is changed on replay

- **WHEN** an existing fulfillment identity is reused with changed owner, service, resource, quantity or key target
- **THEN** the authority rejects the conflict before key, balance or quota mutation

#### Scenario: Operational quota hold changes

- **WHEN** an expired negotiation hold is replaced while the immutable authorization intent is unchanged
- **THEN** issuance rechecks authoritative capacity and retains the same grant identity and intent digest

### Requirement: API-credit settlement evidence has independent persistence

The storefront MUST persist accepted-Agreement-bound SettlementEvidence and negotiation-scoped issuance progress independently of escrow rows, signed issuance evidence and private credentials. Mechanism, Agreement digest and an established reference MUST be conflict-protected; verified status and source/delivery payload MUST NOT be downgraded or replaced. Incompatible evidence/grant schemas MUST require explicit database reset; startup MUST NOT adopt old grants or translate old issuance payloads.

#### Scenario: Pending evidence exists

- **WHEN** a pending settlement record exists without verified authoritative source evidence
- **THEN** it authorizes no grant and its progress remains retryable without creating a payment escrow

#### Scenario: A verified grant is published as issuance evidence

- **WHEN** delivery produces signed issuance evidence for an Alkahest condition
- **THEN** it is stored separately from the pre-issuance settlement gate and contains no bearer secret

#### Scenario: A fresh credits schema is created

- **WHEN** the introducing storefront and service migrations bootstrap empty databases
- **THEN** evidence/progress and negotiation-derived grant identities exist without copying legacy escrow/grant populations

#### Scenario: Verified receipt recovery survives unavailable polling

- **WHEN** a payment grant acknowledgement is lost after verified evidence was persisted and payment polling is unavailable
- **THEN** the stage revalidates the stored signed receipt and resumes the same issuance without replacing verified evidence with pending state

#### Scenario: Prepared Alkahest delivery is issued

- **WHEN** preparation has verified the authoritative escrow and saved matching delivery facts
- **THEN** delivery consumes those facts without a second preparation inside terminal failure handling

### Requirement: An API-credit listing is rechecked against its source

Before every seller decision in a negotiation round, and before a buyer's or an
administrator's acceptance, the API-credit storefront MUST recheck the listing
against its source: that its quota resource is still declared in the pool its
durable binding records, that the pool is enabled and advertises `api_credits`, and that the pool's backing equals the
listing's bound backing. For a capacity-backed listing it MUST also require at least
one available unit. A source it cannot confirm MUST be refused as retryable. A
buyer's exit MUST NOT be rechecked.

#### Scenario: The pool stops advertising API credits

- **WHEN** a buyer negotiates against a listing whose pool no longer advertises `api_credits`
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

### Requirement: API-credit system status is the administrator's signed read

The API-credit storefront's system status MUST be read only by its administrator,
through the same signed request and signed response every other administrator route
uses (operation `admin_system_status`, resource `system/status`), so the
storefront's client reads it and an unsigned request is refused. Beside its checks,
system status MUST report every lifecycle loop the storefront's loop controller holds,
by name: the loop's state and the outcome of its last cycle, in the shape the other
storefronts report.

#### Scenario: An unsigned status read is refused

- **WHEN** a caller requests the API-credit storefront's system status without the
  administrator's signature
- **THEN** the request is refused as unauthenticated and no status is returned

#### Scenario: The administrator reads every loop's state

- **WHEN** the administrator reads system status through the canonical storefront
  client
- **THEN** the signed response reports every lifecycle loop, the capacity-event
  pollers' sites among them, with its state and its last cycle's outcome

### Requirement: Credits service time is configured and set by its administrator

The API-credits service MUST install its process time source from `time.source`, `"wall"` by default or `"injected"`. It MUST serve `GET /api/v1/system/status`, a signed route admitting the `admin` role, carrying the time section, in either mode. Under injected time it MUST serve `POST /api/v1/system/time`, a signed route admitting only the `admin` role, taking `{"now": <Unix seconds>}`, answering `{"source": "injected", "now": <Unix seconds>}`, refusing an earlier instant with `409 time_moves_forward` and an invalid body with `422 invalid_time`. Both MUST be operations of the service's specification. Its key consumption, verification, issuance and the site ledger it hosts MUST read the process time source for every instant they record or compare. The credits service's client MUST offer the setting call and the status read.

#### Scenario: The lane sets the credits service's time

- **WHEN** the administrator sets an injected credits service at 1794822300 to 1794823200
- **THEN** it answers source `injected` and now 1794823200, signed at 1794823200, and its status reports the same

#### Scenario: A gated service tries to set the time

- **WHEN** a request signed in the `service` role reaches `POST /api/v1/system/time`
- **THEN** it is refused as unauthorized and the service's time is unchanged

### Requirement: The credits service's site authority admits the administrator on every route

The API-credits service's site authority, serving the credits ledger and capacity routes, MUST admit the `admin` role on every signed operation beside any other role it admits, as every site authority does, since the keys, balances, grants and ledger it holds are its operator's. Its system status and time routes MUST admit the `admin` role alone.

#### Scenario: The administrator reads a credits route

- **WHEN** a request signed under the `admin` role by an active administrator principal calls a credits route that admits another role too
- **THEN** it is authorized

#### Scenario: Another role reads system status

- **WHEN** a request signed under a role other than `admin` calls the credits service's system status
- **THEN** it is refused

### Requirement: The credits service without an identity admits by its shared key

The API-credits service MUST admit requests through the admission core when it has a site signing credential and at least one trusted principal. Without either, it MUST build the same routes from its specification, install no admission core, and gate them by its shared admin key: with a key configured, a request without that key in `X-Admin-Key` MUST be refused `401`, `/health` and the pages documenting the API excepted; with none configured, the gate is open. The service MUST log at startup that it runs in this mode. The declarations of its specification MUST describe the signed mode alone, and the specification's introduction MUST state this one: when it applies, the header it takes, what is open with a key configured and with none, and that its answers are unsigned. An answer to a request this mode admits MUST have a status and a body its operation declares.

#### Scenario: A middleware that does not sign calls a service with no identity

- **WHEN** a credits service holding a shared key and no signing credential receives a key verification carrying that key in `X-Admin-Key`
- **THEN** it answers it, unsigned, with a status and a body the operation's specification declares

#### Scenario: A request without the key reaches a service with no identity

- **WHEN** a credits service holding a shared key and no signing credential receives, without `X-Admin-Key`, a key verification, a request for `/api/v1/system/version` and one for `/health`
- **THEN** the first two are refused `401`, and `/health` is answered

#### Scenario: The shared key is sent to a service with an identity

- **WHEN** a credits service with a signing credential and a trusted principal receives an unsigned request carrying its shared key
- **THEN** it is refused, and no handler runs

### Requirement: The API-credit storefront signs every request to its credits service

The API-credit storefront MUST sign every request it sends its credits service and verify every answer against the principals `credits.expected_authorities` names. It MUST refuse to start without them, naming the setting, and MUST NOT send a shared key.

#### Scenario: No authority is configured

- **WHEN** an API-credit storefront starts with `credits.service_url` stated and `credits.expected_authorities` unset
- **THEN** it refuses to start, naming `credits.expected_authorities`

#### Scenario: The credits service answers unsigned

- **WHEN** a credits service with no identity answers the storefront's issuance request
- **THEN** the storefront refuses the answer as unauthenticated
