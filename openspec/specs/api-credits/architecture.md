# API Credits Architecture

The [normative contract](spec.md) defines API-credit behavior. This document explains why market authorization, bearer usage identity, quota admission, and online request gating remain separate responsibilities.

## Market shape

API credits are prepaid finite units for a named service. A listing advertises a unit rate and available quota. The buyer negotiates a quantity, settles the accepted Agreement, and receives either a new bearer key funded with that quantity or a top-up to an existing key. A market whose buyers compare what is served and what a unit of usage costs, as model inference is, is a domain of its own beside this one, with its own listing vocabulary ([Inference](../inference/architecture.md#market-shape)); the purchase shape is the `api` family's and is shared.

```text
quota-backed listing
      ↓ quantity-priced negotiation
verified settlement
      ↓ idempotent issuance
API key balance
      ↓ online consumption
admit or reject request
```

Credits are not a replenishing liability limit. Issuance commits finite quota through an open-ended reservation; consuming a credit reduces the buyer's balance but does not make that unit sellable again.

## Authority boundaries

API credits is a composition of the [api family](../api-family/architecture.md).
The domain owns its versioned listing schema, its kind bindings of the family's
provision intent, terms, and result carriers, the meaning of `service_name`, and
the values it contributes to the family's bundles, among them its route
resource block, `api_credits.route.v1` (`arkhai_apicredits.routes`): the
`service` that is the route's service identity, and an optional `openapi_url`
describing the interface, a served fact the listing publishes. Pricing, the
negotiation guards, and listing derivation are the family's, in `selling`; the
operator registers each route at the credits service, no quota is seeded, and
a storefront configuration stating `[seed]` is refused at startup, naming its
replacements. The storefront composes derivation, seller
policy, settlement verification, and fulfillment jobs. The credits service is authoritative for API keys, hashed
secrets, balances, grants, consumption idempotency, and quota-ledger mutations.

Only the storefront's selected seller stage verifies settlement sources and
owns delivery authorization. The credits service receives the existing
operator-authenticated issuance command, not raw receipts, mechanism IDs or
escrow/obligation references. It validates negotiation-derived fulfillment
identity, canonical owner, service/resource, quantity, key target and immutable
request digest, then repeats authoritative key and quota checks. Possession of
the operator credential is the issuance trust boundary; a second token or
mechanism-verification protocol is not introduced.

The storefront's quota snapshot is advisory. It can prevent obviously infeasible negotiation and may place a temporary hold, but issuance must commit a live hold or reserve again at the authority. This repeats the same principle used by physical capacity: publication and negotiation views are not admission locks.

## Commercial and usage identity

A canonical marketplace principal authorizes a market purchase or top-up. It
may be an Ed25519 identity in a wallet-free payment deployment or an EVM identity
for Alkahest. A bearer secret authorizes API use. These are deliberately
different identities:

- marketplace signatures prove who may negotiate and authorize the purchase;
- canonical principal ownership determines who may top up an existing key;
- the bearer secret admits an online request without a market signature per call.

An active unowned key can receive an open top-up, while an owned key can be
topped up only by its canonical marketplace owner. The credits service repeats
ownership and status checks during issuance because negotiation views may be
stale and operator controls may bypass ordinary policy.

## Idempotency boundaries

The request digest, fulfillment identity, evidence digest, and portable
fulfillment reference are the family vocabulary's label-parameterized functions
(`arkhai_api.issuance`, `arkhai_api.evidence`). API credits passes its
`api-credits` label (`arkhai_apicredits.label`) with its exact existing schema
strings, so its recorded digests and identities are unchanged, and another
domain's label digests the same request differently.

Every grant uses the same deterministic fulfillment identity derived from its
negotiation ID, irrespective of settlement mechanism. Negotiation and fulfillment
IDs are unique in `credit_grants`. The immutable canonical request digest binds
owner, service/resource, quantity and key target; changed reuse conflicts before
quota, key or balance mutation. An operational quota-hold reference is not part
of that digest: an expired hold can be replaced after authoritative rechecking
without changing purchase intent. Old grant adoption and old issuance payloads
are not accepted. A newly issued but unused key may rotate its secret on an
authorized retry; after use, retries do not reveal a bearer secret.

Online consumption has an independent idempotency boundary scoped to the key and caller-supplied consumption key. This makes middleware retries safe without coupling request admission to settlement identity.

## Secret handling

The credits service stores only a hash of the bearer secret. The storefront persists buyer credentials needed for retrieval, while public fulfillment results omit the secret. A secret is formatted with public key identity plus random secret material so middleware can route verification without storing a plaintext secret index.

A newly issued secret is not guaranteed to be returned exactly once: an unused-key retry may rotate it, and the owning storefront may return persisted credentials through its authenticated status flow. Architecture and clients must therefore distinguish secret confidentiality from one-time-display semantics.

## Middleware role

Python, TypeScript, and Rust gates implement the same observable verification and consumption protocol. The Python gate is the family's `arkhai_api_gate`, configured with the API-credits environment prefix; see [the gate](../api-family/architecture.md#the-gate). A gate parses credentials, asks the service to verify and consume a fixed configured amount, and maps authority results to HTTP admission outcomes.

Caching and batching reduce service calls but do not create another balance authority. Cached verification may delay observation of revocation for its configured TTL. Optional batching uses an optimistic local estimate and flushes to the service; authoritative balance and idempotency remain server-side.

## Failure and compensation

Common issuance consumes verified validated purchase facts and a retry policy
supplied by the selected stage. Alkahest preparation verifies the source once
before reserving the delivery job; delivery reads the saved matching evidence
instead of repeating preparation inside terminal failure handling. That stage
owns signed issuance publication, on-chain attestation and compensation.
Issuance whose outcome is unknown stays open and is re-driven under the same
fulfillment identity. If the attestation is definitely refused or was never
submitted, the stage adjusts the balance and revokes a key created solely for
that operation. An attestation whose outcome is unknown is not compensated: the
obligation parks for an operator, the grant stands, and the buyer's credential
is kept in its private result. Compensation is best-effort recovery across
authorities, not an atomic chain/database transaction.

Failure/rollback context names `settlement_ref` and `negotiation_id`. Capacity
release retains the exact hold identity and correlates by negotiation, not a
payment transaction disguised as an escrow. Genuine Alkahest rows, public
legacy DTOs and the site ledger's existing correlation API retain escrow names.

## Implementation composition

Each API-credits composition root composes the api family's libraries:

- The service root, `domains/apicredits/service` (`apicredits_service`),
  composes `arkhai_api_authority` with the `api-credits` label and its capacity
  profile (`apicredits_service.config`): offering mode, pool provider, and
  deliverable and advertisable modes all `api_credits`, the default pool, and
  the backed label, and `ApiCreditsRouteResource` as the route resource it
  validates a block against. It installs the site kit's authentication over the
  library's adapted route declarations and binds the library's route services
  in its own controllers. Its distribution, image, entry point, and version
  response are the service's own.
- The storefront composes `arkhai_api_selling` and the two selling-side
  mechanism libraries through its `SellingContributions` bundle in
  `domains/apicredits/storefront/src/apicredits_storefront/container.py`,
  which also builds the seller stage table, the listing derivation, the loops,
  authentication, persistence, and the route services once. Its route
  publication derives a listing's `service_name` and `openapi_url` from the
  route and its `description` from the configured offer, and its publication guard
  refuses a listing that states `base_url`: the address is the route's,
  delivered at issuance.
  Its controllers are class-based bindings over `selling`'s route services,
  because the recorded OpenAPI document carries the class in each route's name.
  It talks to the credits service through the family's `AuthorityClient`
  (`arkhai_api_client`), constructed once by
  `get_credits_service_client()` in
  `domains/apicredits/storefront/src/apicredits_storefront/services/credits_service_client.py`
  and reused by every settlement and key-lookup caller.
- The buyer plugin, `arkhai_apicredits_buyer`, is the registration of
  `arkhai_api_buying` with its `BuyingContributions` and the two buyer-side
  mechanism stages.
- The domain library, `arkhai_apicredits`, keeps the listing schema, the kind
  bindings, and the label.

The service tracks its schema evolution in a `schema_migrations` table. Its
packaged command, `apicredits-service-migrate`, applies the authority
library's migration chain before the application starts; the application only
checks the database against the chain, refusing one the command has not
migrated, and then runs the library's initialization of the profile's pool.
The service runs only under Compose, so the command runs before the
application in one container. The chain's floor is this service's, marketplace
0.3.0, declared by its root; the floor and the order in which the storefront
and service upgrade are `deployment-state`'s
["The baseline and adoption"](../deployment-state/architecture.md#the-baseline-and-adoption).
See also `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup".

Every API-credit package resolves its internal dependencies from built wheels,
not repository-relative editable paths or `pythonpath` fallbacks — see
[The wheelhouse](../../../docs/guidance/repository/wheelhouse.md#the-wheelhouse).

### Listing bindings and the bound pool

Each API-credit listing is derived from its route: one listing per route,
whose quota resource is the route's identity, joined with the configured offer the
storefront's configuration states for the route's `service`. A resource is sold
by one listing, its route's, and that listing carries several settlement
options where a buyer is to choose a mechanism. Its durable listing binding is
written with the listing, through the same core write the compute storefronts
use, and records the site, the `api_credits` mode, the quota resource as
source, the pool holding it, the domain identity and version, and the backing
label that pool declares. Every capacity effect, reconciliation, and recheck
builds the listing's capacity binding from this record, never from the
published `listing_resource`.

The pool is read from the credits service's resource-pool projection, which
carries each pool's declarations because the service hands its pool directory
to the site's capacity router, through `read_site_declarations` in the resource-pool
contracts package. Both credit
seller stages declare `fulfils_through_capacity`, since each issues against
quota, so a pool declaring itself unbacked leaves no option to publish and yields
no listing through the delegate rather than an API-credit branch. No listing
publishes its backing label: the API-credit registry schema carries none, every
published credit listing is backed, and adding the field would change the schema
identity buyers match on.

The recorded pool is the listing's provenance, which this domain checks; the
binding's backing delegate decides only whether capacity is admitted and whether
availability is asked. The listing-source check before every seller decision and
acceptance, the reopen path, and reconciliation's source pass all read the quota
resource from the bound pool alone. A resource now in another pool is not the
source the listing was bound to, even when that pool declares the same backing
and advertises API credits; a disabled, unresolvable, or no-longer-advertising
pool, or one now declaring another backing, fails the same way.

Its listings are derived and reconciled by the family's derivation cycle
alone: the `listing_derivation` loop polls the credits service's projections and
runs a cycle at the capacity poll interval, and each capacity event, and the
full reconcile a poller runs when it starts or finds a gap in its feed, runs a
cycle on the event's availability. A cycle closes each open listing whose route
is withdrawn or whose bound pool no longer supports it, then judges
availability. A site whose pools cannot be read closes nothing, so an
unreachable authority is never read as a withdrawn source. A pool's
declarations edited in place emit no capacity event, so its listings close at
the next cycle; the listing-source check refuses them meanwhile.

Negotiation's quota snapshot is read from the bound site alone, through the
aggregate's `site(site_id)`, because the quota guard matches rows by resource and
another site may name its resource the same way. The snapshot is captured only
through the binding's delegate, so for a listing availability does not bound the
guard reports itself not applicable. A hold at acceptance is placed through the
delegate's `place_hold`.

## Current limits

Current metering charges one fixed configured amount per admitted request; route-specific or variable-cost metering is not established. Possession-challenge protocols for existing keys are not implemented. Verification caching means revocation is not globally instantaneous, and optional batching must not be described as a strict zero-overdraft guarantee.

API credits intentionally has no compute-provisioning capability. A non-physical market does not acquire VM, lease-executor, or fulfillment-scheduler dependencies merely to conform to physical delivery architecture.

## Related contracts

- [API family](../api-family/spec.md)
- [Market composition](../market-composition/spec.md)
- [Negotiation protocol](../negotiation-protocol/spec.md)
- [Settlement servicing](../settlement-servicing/spec.md)
- [Site capacity](../site-capacity/spec.md)
- [Storefront publication](../storefront-publication/spec.md)

## Payment composition and recovery

Buyer and seller compose immutable role tables for Alkahest and
`arkhai.payments.v1`. Registration/readiness admits fresh options only when a
matching role entry exists; accepted work dispatches from the exact Agreement,
not current priority, escrow presence or configuration keys. Alkahest and
`arkhai.payments.v1` are peer registrations. The payment path uses Ed25519 marketplace identity and owner-scoped payment credentials without constructing a wallet or chain client. Acceptance stores exact Agreement bytes and the seller-derived mandate in shared negotiation `settlement_data`.

Standalone `market credits negotiate` uses that buyer table for selection
preparation, accepted artifacts, price prerequisites and proposal construction.
Payment prices remain in their advertised asset units and the entry supplies
`payer_account`; no wallet or chain is needed. The entry projects advertised
rate fields into the scalar policy's opening shape; the policy still determines
the bid. The Alkahest entry retains
chain/token constraints, address and policy guards, token-decimal scaling of
explicit prices, and the existing escrow proposal shape. Derived prices use only
the selected option and are already in base units. Interrupted rounds recover
recorded selection, provision terms and scaled bounds, not current admission.

The buyer validates and approves the mandate, polls its deterministic transaction ID, then calls seller settlement with only the negotiation ID. The seller reloads accepted state and verifies the matching signed receipt before credit issuance. A pending transaction returns retryable pending without a grant.

`api_credit_settlement_evidence` stores negotiation-keyed
`api_credits.settlement-evidence.v1`: exact Agreement digest, mechanism, established
source reference and validated delivery inputs. Verified status/source/delivery
is immutable. `api_credit_issuance_progress` separately records delivery phases;
signed issuance evidence proves the later grant, and owner-only private results
retain credentials. A payment creates no escrow progress row.

Repeated settlement returns completed state or re-drives nonterminal issuance.
Recovery revalidates the stored signed receipt against the exact accepted
Agreement/mandate/reference without replacing verified evidence with pending or
requiring another payment poll. Authority lookup and immutable grant digests
reconcile acknowledgement loss under one fulfillment identity. Buyer credentials
remain in the private result channel, not public settlement evidence. Ledger,
fees, hold release/extensions and `reverse` remain payments-service operations;
cases, rulings and their effects belong to the independent dispute authority.

Hosted options carry lifecycle adjudication and derive per-part end/hold from the
Agreement, separate from approval expiry. Publication and buyer selection/mandate
checks validate the full accepted dispute identity and interface params against
registry-specific preferences; matching account text alone is insufficient.
Local preferences/vetoes precede opt-in registry recommendations and credentials
bind separately by full identity. These checks do not introduce lifecycle
servicing: API-credit roles compose no seller evidence/watch/respondent or buyer
case-filing path. Consequences of reversing already-issued credits are unspecified.
See [lifecycle limits](../deal-lifecycle/architecture.md#current-limits).

### Explicit database reset

Quiesce settlement, issuance and recovery before resetting incompatible
disposable storefront and credits-authority databases. Confirm target ownership;
use new owned SQLite paths or delete only the confirmed disposable databases,
bootstrap current migrations, republish and renegotiate. Do not adopt historical
payment escrow rows or grant aliases. Startup rejects missing/current-marker
schema drift and old grant shapes instead of copying/translating them. Rebuild
`.dist` and reinit both producer and authority consumers together.
The storefront also refuses to start against a database holding a listing with
no durable listing binding, naming the listing and saying that no binding can be
derived and that marketplace 0.3.0 refused such a database too. There is no
backfill, because a listing written without a binding records no pool to bind it
to.
`docs/attachments/apicredits-dispatch/first_use.py` creates and cleans fresh
file-backed databases with controlled payment I/O and real typed credits HTTP;
it does not qualify a live payment ledger.
