# API Family Architecture

The [normative contract](spec.md) defines what the api family's packages own
and guarantee. This document explains how a domain selling prepaid bearer
access composes them, and why the family is cut where it is.

## Conceptual model

A domain of the api family sells access to a named service: a route the
provider registers at the domain's authority, a listing derived from it, a
negotiated quantity, a settled Agreement, and an issued or topped-up bearer key
that a gate admits requests against. Everything in that flow that does not
depend on what the service is lives once, in the family; a domain contributes
its listing schema, its route's resource block, its label, and a handful of
values.

The domain's authority holds the provider's routes. It is already the
provider's site: it serializes admission for the quota a route caps, and
[`ARCHITECTURE.md`, "Authority boundaries"](../../../docs/development/ARCHITECTURE.md#authority-boundaries)
gives sellable capacity to the site authority, so a route is a resource of
that site, and resolving one at issuance is a local read. No separate
inventory service exists, which would put a route and the quota it caps in two
sites, and the compute provisioning service holds none of it.

A route is one document written as two records in one transaction
(`arkhai_api_authority.routes`). Its capacity declaration, in the site ledger,
takes the route id as the resource, the domain's offering mode as the type, its
`units`, pool and `enabled`, and the domain's resource block — the served
facts, validated by `kind` — as the single attribute `api_resource`, which
`site-capacity` makes the declaration's domain view configuration. The served
facts therefore have one authoritative record. Its endpoint record, in the
authority's `route_endpoints`, holds the `base_url` buyers call, which
`site-capacity` keeps out of every projection. The authority's resource-inventory
hook (`arkhai_api_authority.resource_inventory`) publishes the block as the
row's publication view under its `kind`, and only for a declaration that has an
endpoint record: a resource registered some other way projects with no view and
yields no listing. A claim names no `api_resource`, so the served facts
constrain no admission, and `kit/site` is unchanged.

The operator registers routes, by a route-definitions document the service
root applies at startup, once per document digest, and by operator-only HTTP
routes (`PUT /api/v1/routes/{route_id}`, `POST /api/v1/routes/definitions/import` with
a validate-only mode, and an export that imports unchanged). A document is
authoritative when it is submitted, as
[`definition-documents.md`](../../../docs/guidance/engineering/definition-documents.md)
holds: it replaces every route it names whose stored form differs, keeps a route
it does not name, and is refused whole for one refused entry. A route is
withdrawn by registering it `enabled: false` and is never deleted, since grants
name its resource. The storefront registers nothing.

`domains/api` (`arkhai_api`) is the vocabulary: the purchase shape and key
disposition, the issuance request and result, the fulfillment identity and
request digest, the signed secret-free issuance evidence and portable
fulfillment reference, and the issuance label those are spelled under. It
depends on pydantic and the identity kit alone, so it names no sibling's label;
each domain passes its own.

The family's kit is eleven distributions beneath it, each installed only by the
side that needs it and each split off for a rule of
[`family-kits.md`](../../../docs/guidance/repository/family-kits.md) rather than
for tidiness. The family is named among the repository's family kits in
[`ARCHITECTURE.md`, "Family kits"](../../../docs/development/ARCHITECTURE.md#family-kits).

| Distribution | Holds | Installed by | Exists because |
|---|---|---|---|
| `domains/api/contracts` | the authority's wire models, its route declarations as plain data, and the negotiation and delivery carriers each domain binds | every side: the authority, the storefront, and the buyer through its domain's codecs | the route-contract pattern, and the carriers below |
| `domains/api/client` | the typed authority client, signing from the declarations | the storefront, to call the authority | a thin client, so the server never depends on its own client |
| `domains/api/authority` | the key service, the prepaid ledger, quota as capacity over the site and pool kits, the provider's routes and their publication views, migrations, route services, the admission core a service root installs, and the adapter from the declarations to the site kit's contracts | a domain's service root | dependency weight: SQLAlchemy and the site kits |
| `domains/api/selling` | issuance and settlement composition, negotiation, listing derivation from routes and configured offers, lifecycle, route services, the storefront's route admission and persistence, and `SellingContributions` | a domain's storefront | dependency weight: the storefront runtimes |
| `domains/api/selling-alkahest`, `selling-arkhai-payments` | each mechanism's seller stage | a storefront whose seller table composes that mechanism | a specialization that knows a mechanism carries it in its name, split by side so a buyer installs no selling code |
| `domains/api/buying` | the buy, negotiate, settle, and listing flows and `BuyingContributions` | a domain's buyer plugin | dependency weight: the buyer's orchestration |
| `domains/api/buying-alkahest`, `buying-arkhai-payments` | each mechanism's buyer stage | a buyer plugin whose stage table composes that mechanism | the same, for the buyer side |
| `domains/api/gate` | the bearer gate third-party applications embed | an application that admits requests with a bearer key | its contract is httpx alone, so it depends on no family package |
| `domains/api/gateway` | the reverse proxy in front of an OpenAI-style service: the model check, the verification hook, the charge through the gate, and the forward | a domain's gateway executable, in front of a service the seller does not modify | a domain's gateway executable composes it, and a second domain's would copy it otherwise |

Dependencies among them point one way: `contracts` on the vocabulary, `client`
on `contracts`, `authority` on the vocabulary and `contracts` but never
`client`, `selling` on the vocabulary and `client`, `buying` on the vocabulary
alone among the family's packages, each mechanism distribution on its side's
library and its mechanism kit, and `gateway` on `gate`.

The negotiation and delivery carriers — message, terms, materialization,
receipt, and result — extend core schemas, so they cannot be vocabulary, and a
domain's codecs bind them to its kind literal. They live in `contracts`
(`arkhai_api_contracts.carriers`) rather than in `selling` because the buyer
plugin installs those codecs: placed in `selling`, they would bring the
storefront machinery onto every buyer's machine.

## Contribution bundles

A family kit never discovers or imports its domains, so each side takes one
frozen bundle from its composition root. `SellingContributions`
(`arkhai_api_selling.contributions`) is filled by a storefront and
`BuyingContributions` (`arkhai_api_buying.contributions`) by a buyer plugin.
Each lives in the library whose types it is written against, so neither is
typed as `Any` and neither is vocabulary. Every optional field's absence is
valid, so a domain supplies no placeholder.

| Field | API credits supplies | Inference supplies |
|---|---|---|
| `label` | `api-credits`, with the grant prefix `api-credit-fulfillment.v1` | `inference`, with the grant prefix `inference-fulfillment.v1` |
| `kind` | `api_credits.v1` | `inference.v1` |
| `offering_mode`, `contribution_id`, `table_prefix` | `api_credits`, `apicredits`, `api_credit` | `inference`, `inference`, `inference` |
| `listing_schema`, `route_publication` | the named-service listing; its route's view is `api_credits.route.v1`, keyed by `service`, whose served fact `openapi_url` it carries beside the configured offer's description | the model-card listing; its route's view is `inference.route.v1`, keyed by `served_model_name`, whose served facts fill the card beside the configured offer's display name and rate card |
| `issuance_projection` | service from `service_name`, resource from `resource_id` | service from the card's `served_model_name`, resource from `resource_id`, with the accepted terms, their digest, and the request charge |
| `publication_guards`, `acceptance_hook`, `public_result_extension` | one guard refusing a listing that states `base_url`; no acceptance hook; no extension | one guard refusing a card that is not request-priced; no acceptance hook; an extension placing the contract's materialization in the public result |
| `consumption_rule` | a fixed amount per request, configured at the gate | the accepted card's `request_credits` per request, charged by the gateway |
| `refusal_noun` | `API-credit` | `inference` |
| buying `schema_id`, `command`, `noun` | `api_credits`, `credits`, `API-credit` | `inference`, `inference`, `inference` |
| buying `rendering` | the service name, description, and OpenAPI URL | the model identity, with quantization, context length, provenance, and the request charge |

The envelope kinds, the opening guard's name, and the private-credentials
reference are spelled from the kind's stem and the table prefix, which
reproduces the names API credits' recorded tables and envelopes carry. The
buyer's resource filters are the registry schema's, so the buying bundle
carries no filter vocabulary of its own.

`route_publication` (`RoutePublication` in `arkhai_api_selling.contributions`)
names the view kind a route's served facts are published under, the field that
is the service identity in the view and in a configured offer, the view's other fields as
the served facts a configured offer may not state, and the mapping that fills a listing
resource from the route's view, the configured offer's terms, and the route's site, pool,
resource and offering mode. A listing is a route publication: the served facts
are the route's, the commercial terms the storefront's configured offer, and no field of
it is taken from a request.

Another domain supplies the same fields: its label and kind, a listing schema,
its route publication, a projection naming the service and resource it issues,
and any publication guard, acceptance hook, or public extension its product
needs. Its values are its own design's.

The public-result extension takes a third argument, a frozen delivery context
naming the agreed settlement mechanism and the stage's settlement reference,
because the issuance result carries neither and a domain's public record may
need both. API credits supplies no extension, and its delivery carries no
such record.

## The accepted listing and the issuance projection

The projection maps a listing's resource to an `IssuanceSubject` — the
service identity and quota resource the authority's issuance command digests.
Neither domain's projection states an address. `selling` adds the
quantity and key target from the accepted terms, which are the vocabulary's
purchase shape and the same for every domain. Publication uses the same
projection without terms, so `selling` reads a listing only through it and
names no domain field itself.

What a settled purchase issues must be what the buyer accepted. Before the
negotiation runtime records success, `selling` copies the listing's durable
binding to the thread and writes the listing, narrowed to the listing schema,
to core's per-negotiation artifact table under the `listing` slot
(`record_accepted_listing` in `arkhai_api_selling.quota_listing`). Settlement
verifies and issues from that record, so a listing republished or edited in
place after acceptance still issues the service and resource the buyer
accepted. A bound thread with no record, or one asked for another listing, is
refused. The record uses the existing artifact table because a new table would
change the schema baseline, and the Agreement's listing hash cannot stand in
for it: it covers the stored row's status and timestamps, which change after
acceptance.

The address a buyer calls is resolved at issuance. A key is scoped by its first
grant, which names a service and a resource; with the route id as the resource
and the route's service identity as the service, that grant binds the key to
the route, and no field is added to a key. Issuance judges the route after it
has answered a repeat from a recorded fulfillment and before it judges the key,
so a storefront's mistake is never named as a fault of the buyer's key:
`route_not_registered` (503, retried, the hold kept) for a declaration with no
endpoint record, which a resource declared before routes awaits;
`route_unavailable` (409, final) for no declaration, or a route not enabled with
no live hold for the purchase, since a hold placed while the route was enabled
commits; and `route_service_mismatch` (409, final) for a service other than the
route's. The result carrying the address is `issuance-result.v2`; a caller names
the versions it accepts outside the request digest, and the authority answers
the highest it supports among them, from the names alone, or refuses
`result_version_unsupported` before writing anything.

The authority records the address it returned beside the grant, in
`grant_addresses`, and a repeat answers from that record whatever the route
says now. A repeat is never judged as a route, since its grant stands; one of a
grant with no recorded address records and returns the address of the
resource's endpoint record, or is refused `route_not_registered`, nothing
written, while there is none. The storefront stores the address its issuance
result carried in the delivery's public record and serves it from there, as a
VM storefront records a delivery's SSH endpoint, so the record is what was
issued: a key outliving an address change holds the old address and still
admits. Its own signed issuance evidence does not state the address, which is
the authority's fact.

## Negotiation, publication, and lifecycle

`selling` owns negotiation, publication, and the storefront's lifecycle, and
reads every domain-specific choice from the bundle:

- **Guards.** The opening guard registers under a name spelled from the kind's
  stem (`api_credits_round_zero_guard`); the quota and key guards keep their
  family names (`credit_quota_guard`, `key_owned_by_buyer_principal`), so a
  configured chain resolves as before. Refusal codes are the family's, shared
  with the authority's issuance re-check, except the one that names what is
  sold, which the table prefix spells (`api_credit_quantity_unavailable`).
  Messages name it through `refusal_noun`.
- **Configuration.** `selling` reads no configuration, so a refusal for a
  missing pricing floor or capacity site names the key the storefront passed
  in its own spelling.
- **Escrow handling.** `selling` knows no mechanism, so escrow
  canonicalization at opening, the `EscrowAcceptance` that offers and accepts
  an escrow, and the mechanism a listing's accepted escrows publish under are
  injected by the escrow stage.
- **Derivation.** A storefront holds its authority's site projections in the
  publication kit's per-process state and runs the family's own reconcile cycle
  (`ListingDerivation` in `arkhai_api_selling.derivation`) over the kit's
  candidate, binding and reconcile types. For each enabled route the
  resource-pool projection carries, it joins the route's publication view with
  the storefront's configured offer for the route's service identity
  (`[[offers]]`, `arkhai_api_selling.offers`) into one listing candidate. A
  route with no configured offer, and a configured offer with no route, publish
  nothing; a second configured offer naming one service identity is refused and
  derives nothing; a configured offer that cannot be read
  holds its listing, and one that cannot be attributed to a service holds every
  listing. The library reads only a configured offer's service identity and settlement
  terms; the settlement builder comes from the storefront's settlement
  composition. A site never loaded decides nothing, and one whose refresh fails
  keeps deriving from its last complete generation.
- **Withdrawn source.** Where a storefront derives its listings, the cycle
  alone closes and reopens them; quota publication's reconciliation passes
  decide nothing there. A route not enabled, or no longer projected, closes its
  listing as a withdrawn source, backed or not, read from the route's own
  `enabled` apart from its pool's declarations; enabled again, it reopens under
  the same identity unless its seller closed it. The cycle judges exhaustion
  before the reasons it holds a listing for, so a held listing whose route has
  no unit left closes, except one whose pool's declarations do not resolve,
  which is held, since an unknown declaration is not a withdrawn one. An
  authority that cannot be reached closes and reopens nothing. A storefront runs
  one derivation pass at a time, under an event-loop lock not held across the
  poll; a seller's resume first runs the source check an acceptance runs, and
  is refused `listing_source_unavailable` (503) or `listing_source_unsupported`
  (409) with nothing written where the source does not support the listing.
- **Earlier listings.** A listing bound before routes is never adopted, since a
  binding is immutable, and a new listing source envelope version marks a
  derived one. At the head of every cycle, `arkhai_api_selling.carryover`
  carries seller state to each route's derived listing from the earlier
  listings on its resource and service, only as that successor is first bound:
  closed by its seller only when every predecessor was, paused when an open
  predecessor — or, with none open, one its seller did not close — was paused.
  An earlier listing with no successor closes, one whose pool does not resolve
  is held, and each cycle that reads the authority reports every earlier
  listing whose successor it does not find, as `successor_unknown` or
  `no_successor`, under `publication_derivation`. While a site is held, the
  entries of its previous derivation stand beside the hold, so one listing can
  show a `successor_unknown` from the held cycle beside a `no_successor`
  reported before the hold.
- **Publication.** Publication guards run wherever a listing publishes:
  derivation, resume, a reopen, and a registry divergence repair.
  Reconciliation pages every listing by the core store's keyset cursor,
  `(created_at, listing_id)`, over an order no write changes — `created_at`,
  then the order listings were first written — so a pass visits each listing
  once.
- **Opening.** A thread takes its listing's binding when it opens. The opening
  is one transaction: the negotiation runtime's `open_negotiation` hook hands
  the thread, its opening message, and the binding to `selling`, which writes
  them with the purchase terms through the core client in one commit.
- **Lifecycle.** A mechanism's timer loops (`ContributedLoop`) and startup
  steps are contributed by its stage and registered by the storefront, so
  `selling`'s lifecycle names no mechanism.
- **Schema.** `selling` owns the storefront's migration chain
  (`arkhai_api_selling.migrations`): core storefront's baseline, the
  settlement runtime's, and the family's own tables under the domain's table
  prefix. A storefront root builds the chain from constants alone — its prefix,
  its baseline identifier, and its floor — named for itself and its migration
  command, which applies it before the application
  starts; startup only checks the database against it, and no client or store
  issues DDL when opened.

## Service roots and the capacity profile

`authority` is a library: the key service, the prepaid ledger, quota as
capacity over the site and resource-pool kits, the models and in-process
migration chain, framework-free route services, the adapter from `contracts`'
plain route declarations to the site kit's route contracts
(`site_route_contracts`), and the runtime initialization that seeds the
profile's pool. It builds no application. Creating the app, installing the
site kit's authentication over the adapted declarations, and mounting routers
are composition, so each domain has its own service root; two domains never
share a process, so a shared family service would buy nothing and would need
a plugin group to reach its domains.

A root passes the authority an `AuthorityConfig` holding its issuance label
and one validated, immutable `CapacityProfile` (`arkhai_api_authority.profile`):
the offering mode, the seeded pool's provider, identity, and label, its
deliverable and advertisable modes, and its backing. The authority reads every
such value from the profile, so two domains' deployments differ only in what
their roots pass. The profile carries no resource type: the ledger does not
filter reservations by type, and a resource's type is what its registration
states. The root's migration command applies the authority's chain, named for
that root, before the application starts. At startup the root only checks the
database against the chain, refusing one the command has not migrated, then
`initialize` seeds the profile's pool when absent and refuses any stored pool
without valid declarations, and the route registry applies the configured
route-definitions document; a document that cannot be applied stops startup, and
the root reports healthy only once it has run. The profile carries the domain's
route resource model, which the registry validates a block against.

The root admits the operator alone on the site's capacity resource declaration,
in the family's own route table (`capacity_route_contracts` in
`arkhai_api_authority.admission`), so a storefront holding the seller role
cannot declare capacity at its provider's site; `kit/site`'s contracts, which
the compute provisioning service shares, are unchanged. The site's declaration
replaces a declaration whole, so the ledger a root composes
(`arkhai_api_authority.route_ledger`) refuses it, as a conflict, for a resource
that has an endpoint record, under the lock a registration holds. Registration
holds one enabled route per service identity in a pool, judged of the routes
as a whole document leaves them, and a route's service identity does not change
under its id: where a declaration written before routes states none, it must
be one an issuance grant on that resource records. `GET /api/v1/routes` answers
the `seller` and `service` roles.

## Mechanism stages

Each selling-side mechanism stage takes every collaborator as a constructor
argument — the bundle, the capacity runtime, providers of the storefront's
settlement composition and persistence, its chain configuration and wallet,
its stage-event log — and supplies its negotiation step, loops, startup steps,
health checks, configuration checks, and servicing. A storefront's seller table
selects the stages; the storefront then registers exactly what those stages
contribute, so an Alkahest-only storefront registers no payment reconciliation
and a payments-only one runs no escrow backfill.

The Alkahest stage's attestation is a string obligation the chain does not
deduplicate, so the stage uses the settlement runtime's journal: the
submission is recorded before it is submitted, and the attestation's reference
before the obligation completes. An attempt that finds
a recorded submission with no reference, or an attestation whose outcome is
lost, cannot tell whether the chain holds one, so it parks the obligation for
an operator; the delivered credential is stored privately before the park
commits, and the grant stands. Only a definite refusal or non-submission
withdraws the submission and compensates the grant. Issuance whose outcome is
unknown is a `deferred` outcome, re-driven under the same fulfillment identity
with its hold kept. The rule is
[A fulfillment submission with an unknown outcome is never repeated](../settlement-servicing/spec.md#requirement-a-fulfillment-submission-with-an-unknown-outcome-is-never-repeated).

A storefront's settlement composition is assembled once, by `selling`
(`build_selling_settlement_composition` in
`arkhai_api_selling.settlement_composition`). The storefront builds the
resources its mechanisms need — its chain clients, chains, the Alkahest stage's
resources, and the chain probe — and passes them with its signer, authority
client, failure policy, worker identity, and event recorder. `selling` resolves
and validates the settlement configuration against the stages before it builds
any client, then opens the repository and assembles the settlement runtime, the
issuance evidence service, the private-result repository, and the servicing
worker. The evidence service trusts issuance evidence only from the signer the
storefront passed, so that rule and the order of assembly are the family's,
stated once. A storefront that reads a dispute authority passes its dispute
policy and the mediation interface; one that passes none gets the empty policy.
Each storefront keeps the function that builds its resources and a thin
builder over the library's; its `services/fulfillment_service.py` only binds
the storefront's process-wide objects to the library's functions, which is
wiring and belongs in its composition root.

On the buyer side, every step that differs by mechanism is a method of the
stage the selected or accepted option names (`BuyerStage` in
`arkhai_api_buying.stages`): selection and negotiation pricing, the acceptance
check, a deal's enrichment, a listing's settlement rows, the buy session, resume
from a run log, the command-line options it reads, and the per-chain
configuration the negotiation guards read. A command's options are the union of
its stages' and reach only the stages. At most one stage supplies the escrow
codec core's negotiation client carries. A delivered bearer key is kept in the
buyer's private credential store (`arkhai_api_buying.credentials`), and the run
log records only a non-secret reference to it.

The Alkahest buyer stage takes no option of its own, so a normal command
carries no wallet, chain, token, or escrow override; it derives each input. The
wallet is the buyer's `[wallet]` configuration, read through the core buyer's
`resolve_buyer_wallet`. A listing's chain is chosen among the configured chains
named by the accepted escrows the buyer's policy can negotiate: one is taken,
several prompt, and under `--yes` several refuse, naming the listing and the
chains. The token is the selected escrow's, and its decimals are read on that
chain, so explicit display prices are scaled after selection, from the
selected matches, and refused when their tokens' decimals differ or the
selected listings settle through more than one mechanism. A resumed settlement
reads its chain from the accepted proposal or the run log, and its escrow from
the run log's recorded `escrow_created`; a run whose last creation recorded no
escrow may already have funded one, so unless `settle` recorded that creation
ending before funding — no escrow it could derive, or none to create — it
creates none and refuses before any chain call.

## The gate

`domains/api/gate` (`arkhai_api_gate`) is embedded in third-party applications,
so its runtime dependency is httpx alone, with the identity kit as an optional
extra for signed requests. It therefore keeps a local spelling of the verify
and consume routes it calls; a development-only parity test
(`domains/api/gate/tests/test_contract_parity.py`) holds that spelling equal to
`contracts`' declarations, and the published gate gains no dependency from it.

Its verify cache has three invariants:

- a cached verification authorizes only the exact secret that earned it,
  compared by fingerprint, because the key ID is public;
- a refused secret other than the cached one does not evict the cached
  credential;
- verifications install in the order they started, by ticket, so a late answer
  never replaces a newer one.

The Python, TypeScript, and Rust gates implement all three. The shared
conformance trace under `domains/api/gate-ports/conformance/` pins the
first two for every gate, and each gate's own tests pin the ordering.

The Python gate verifies and charges in separable steps beside `authorize`, so
a caller that must decide something between the two — the gateway's model
check and its verification hook — charges only what it admitted. The split
makes the same exchanges with the authority as `authorize` does, so the
conformance trace holds for both.

The authority is the one party holding both a key's pinned charge and its
ledger, so it, not the gate, secures that a balance is spent at the charge each
grant was bought at. It refuses a `consume`, or a batched item, whose amount
differs from the request charge the key's first grant pins, as
`charge_mismatch`: `409` for a single consume, an outcome in its place for a
batched item that leaves the others applied, nothing debited either way, with
the key's balance in the refusal. A key whose first grant pins none is charged
the amount sent. The authority judges each consume in one order: an unknown
key; a key out of scope; a repeat under an idempotency key already recorded for
the key, at the recorded amount or on an unpinned key, answered as a duplicate;
a revoked key; `charge_mismatch`, a pinned key's repeat at another amount
included; then the balance. A caller thus learns a refusal of its key before a
mismatch, a retry after its key was revoked still learns it applied, and no
request reaches the ledger under an idempotency key already recorded.

`charge_mismatch` is declared in `contracts` beside the other reasons and
outside `CONSUME_REFUSALS`, which holds the refusals of a key or its credit, so
the gate's refusal set is unchanged. The Python gate charges a verified key its
pinned charge, so it never sends a mismatch; were it refused one, it would
answer `502` naming the reason as a refusal of its own call, touching neither
the key's balance nor its credit, and a batched item so refused is neither
resent nor charged, its request having been served unpaid.

## The gateway

`domains/api/gateway` (`arkhai_api_gateway`) is a reverse proxy in front of a
service that speaks an OpenAI-style API. It parses the request body, refuses a
service name the deployment does not serve before anything is charged, verifies
the key, runs a verification hook, charges, replaces the buyer's
`Authorization` with the deployment's own upstream credential, and forwards,
streaming the response through when the request asks for a stream. It lists
only the service it serves and leaves its health route ungated. The gate's
middleware cannot stand in for it: the middleware authorizes on headers alone,
so an unserved name would be charged before it was refused.

The library understands one value, `GatewayOffering`: the service name it
admits, the key scope it enforces, the default charge, the purchase pointer a
refusal names, the upstream address and credential reference, and the current
terms it hands the verification hook. A domain's executable validates its own
listing and projects it to an offering, so the library imports no domain.

The gateway sends its offering's service and resource with every verify and
consume, and the authority refuses, uncharged, a key whose first grant names
another scope. Enforcement at the authority means a gateway cannot forget the
check and no scope leaves the authority. The charge a request pays is the one
the key's first grant pinned, which verification returns; the offering's
default applies only to a key that pins none.

The verification hook receives the offering's current terms, the key's
accepted terms, and their digest, after the key is verified and before it is
charged, so a refusal costs the buyer nothing. It admits everything; it is the
place a proof format attaches.

## Current limits

- The family's composability claim is scoped to prepaid bearer access. The
  purchase shape buys a quantity of credits, and `authority` keeps issuance and
  the prepaid ledger together. Splitting it into a ledger-free issuance half is
  deferred until a sibling domain sells access without a prepaid balance — by
  subscription, invoice, or rate limit alone; that domain's proposal is the
  trigger.
- A domain's issuance projection values — which identity enters the digested
  service — are that domain's design's; the address delivered is always the
  route's.
- One enabled route serves a service identity in a pool. A provider with
  several model servers for one served name puts them behind one address with
  its own ingress; several routes may share an address. Several routes per
  service identity, with the authority choosing one at issuance, are declined: a
  prepaid key is bound to its route at purchase, not per request, so placement
  at issuance would balance nothing a provider's ingress does not.
- A buyer has no record by which to check that a delivered address is the
  authority's: the storefront keeps no copy of the authority's signed answer,
  and its own signed evidence does not state the address.
- A key whose route is withdrawn, or replaced under a new route identity, keeps
  its balance with nowhere to be served, and a top-up from the successor listing
  is refused as out of scope.
- A grant's accepted terms, their digest, and its request charge are kept in
  `grant_terms`, a table beside `credit_grants` that the authority chain's
  `20261109_001_grant_terms` creates. A key's pinned values are its first
  grant's row; a grant with no row is unpinned, and a key whose first grant is
  unpinned accepts only unpinned top-ups and is charged the offering's default,
  which is every API-credits key. The fields are omitted from the wire when
  unset, so API credits' issuance digests and verify responses carry none.
- A key holds one balance under one scope and one set of terms. A key meant to
  span services or prices needs balances per grant, which changes the ledger,
  the verify response, and the gate's pinned conformance contract.
- A retried request is a second charge: the gateway passes no idempotency key
  to the gate.
- The authority's baseline migration is identified
  `v0_3_0_baseline_apicredits_service` in every domain's database: the chain
  is one, and each domain's deployment runs it on its own database. Each
  service root declares the chain's floor: API credits, which marketplace
  0.3.0 shipped, names that release and the IDs it recorded, and adopts a
  database that release ran on; inference, which no release has shipped,
  declares `0.0.0` and adopts none.
- Each family storefront names its own identifier for the storefront chain's
  family baseline: `v0_3_0_baseline_apicredits_storefront` for API credits and
  `v0_3_0_baseline_inference_storefront` for inference. Compatibility is the
  exact set of recorded migration identifiers, and each storefront's baseline
  creates tables under its own prefix, so a database one family storefront's
  chain built is refused by the other's. Each storefront root declares its
  floor as its service root does. The authorities share one baseline
  identifier because their tables are identical.
- `selling` depends on the core storefront, and `buying`, `buying-alkahest`,
  and `buying-arkhai-payments` on the core buyer, both role compositions. Each
  edge is an exception row in
  [`ARCHITECTURE.toml`](../../../docs/development/ARCHITECTURE.toml), which
  names the work that removes it. The stage-event emitter is not among
  `selling`'s imports from the core storefront: `ListingService`,
  `StorefrontLoops`, and `build_negotiation_runtime` take it as a required
  keyword, as the library's issuance and failure-policy code does, and each
  storefront passes its own.

## Related contracts

- [API family](spec.md)
- [API credits](../api-credits/spec.md)
- [Market composition](../market-composition/spec.md)
- [Buyer orchestration](../buyer-orchestration/spec.md)
- [Settlement configuration](../settlement-configuration/spec.md)
