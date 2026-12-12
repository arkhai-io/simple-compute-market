# api-family Specification

## Purpose

The `api` market family: the vocabulary and kit every domain selling prepaid
bearer access to an HTTP API composes — the purchase shape, issuance and its
digests, issuance evidence, the authority's key service and ledger, the
storefront's issuance and settlement composition, the buyer flows, the
mechanism stages, the bearer gate, and the gateway in front of a service — and
the contributions through which a domain composes them. See the [architecture companion](architecture.md).

## Requirements

### Requirement: The api family shares one vocabulary and one kit

The `api` family's vocabulary — the purchase shape and key disposition, the
issuance request and result, the fulfillment identity and request digest, the
signed secret-free issuance evidence and portable fulfillment reference, and the
issuance label type with its label-parameterized operations — MUST live once,
in the family vocabulary package under `domains/api`, and every domain selling
prepaid bearer access MUST bind it rather than define or copy its own. The vocabulary MUST
depend only on foundation kits, never on core, a domain, a role, or a
family-kit distribution, and MUST NOT name a sibling domain's label value. Every
distribution under `domains/api` MUST import no API-selling domain and no
role, except through an edge recorded as an exception row in
`docs/development/ARCHITECTURE.toml`;
`openspec/specs/api-family/architecture.md`, "Current limits", lists those edges.

#### Scenario: Two kind literals bind the purchase shape

- **WHEN** the API-credits binding and a binding under a second kind literal
  each construct provision terms for three credits onto a new key
- **THEN** both validate the payload through the vocabulary's one definition,
  differing only in the kind literal each binds

#### Scenario: A family package imports a domain

- **WHEN** the architecture check reads an import of `arkhai_apicredits`, or of
  any later sibling domain's package, from any project under `domains/api`
- **THEN** the check fails naming the import, and no exception row excuses it

#### Scenario: A label value is sought in the vocabulary

- **WHEN** the vocabulary package is searched for `api-credits` or `inference`
- **THEN** neither appears; each is passed in by its domain

### Requirement: Family kit distributions exist only where a rule forces them

The family kit MUST be split into distributions only where the scope rule, the
route-contract pattern, or dependency weight requires it: a `contracts` package
for wire models and plain-data route declarations, a `client` package for the
typed client, one library per market side — authority, selling, buying — whose
dependencies the other sides do not need, one library for the bearer gate, and
one library per settlement mechanism and market side carrying that mechanism's
name. Dependencies among them MUST be acyclic: a side-and-mechanism library
depends on its side's library and its mechanism kit; the side libraries depend
on the vocabulary and, where they use them, on `contracts`, and only `selling`
and `buying` may depend on `client`;
`client` depends on `contracts`; the gate depends on no family distribution.

#### Scenario: A buyer plugin is installed

- **WHEN** a domain's buyer plugin and its dependencies are installed
- **THEN** the environment contains the buying library and its mechanism
  libraries, and no capacity publication, storefront shell, selling-side stage,
  or SQLAlchemy model from the selling or authority libraries

#### Scenario: An Alkahest-only storefront is installed

- **WHEN** a storefront composes only the `alkahest.v1` stage entry
- **THEN** its environment contains `selling` and the selling-side Alkahest
  library, and neither payments library nor any buying-side library

#### Scenario: The authority's dependencies are read

- **WHEN** the authority library's declared and imported dependencies are read
- **THEN** the family client is not among them

### Requirement: Route declarations are plain data adapted by the authority

The family `contracts` package MUST declare each authority route as plain data —
method, path pattern, signed operation name, admitted roles, and the path
segment naming the bound resource — and MUST NOT depend on the site kit. The
authority library MUST provide the adapter from those declarations to the site
kit's route contracts, each domain's service root MUST invoke it where it
installs the site kit's authentication middleware, and the typed client MUST
sign each request from the same declaration, so client, server, and
authentication cannot disagree.

#### Scenario: A route's roles are read on both sides

- **WHEN** the typed client signs a consume request and the authority's
  authentication admits it
- **THEN** both read the operation name and admitted roles from the one
  declaration, and the contracts package imports no site-kit module

### Requirement: Issuance digests are label-parameterized and byte-identical

The vocabulary's request digest, fulfillment identity, evidence digest, and
portable fulfillment reference MUST take the issuance label as an argument and
MUST produce, for the label `api-credits`, exactly the bytes the API-credits
domain produced before composing the kit. The authority MUST compute those
values through the vocabulary's functions and MUST NOT keep an implementation
of its own.

#### Scenario: The API-credits pins are replayed

- **WHEN** the pinned regression inputs are digested through the vocabulary with
  the label `api-credits`
- **THEN** every recorded request digest, fulfillment identity, evidence digest,
  and attestation shape matches byte for byte

#### Scenario: Two labels digest the same request

- **WHEN** one issuance request is digested under `api-credits` and under
  `inference`
- **THEN** the two digests differ, and each authority accepts only its own

### Requirement: A domain contributes through one typed bundle per side

The selling library MUST define a frozen selling bundle and the buying library
a frozen buying bundle, each typed against the packages its fields reference.
A storefront composition root MUST hand the selling library one bundle naming
the domain's issuance label, kind literals and schema identity, listing schema
and publication mapping, issuance projection, optional publication guards,
optional acceptance hook, optional delivery public-result extension, and
consumption rule; a buyer plugin MUST hand the buying library a bundle naming
its schema identity, filters, rendering, and commands. The kit MUST treat every
optional field's absence as valid and MUST NOT discover or import a domain to
obtain a contribution.

#### Scenario: A domain omits every optional contribution

- **WHEN** the API-credits storefront composes the selling library with no
  guard, no acceptance hook, and no public-result extension
- **THEN** publication, acceptance, and delivery run with the kit's defaults and
  no placeholder implementation is supplied

#### Scenario: A domain extends the public result

- **WHEN** a storefront's bundle supplies a public-result extension and a
  delivery completes
- **THEN** the delivery's public result carries the extension beside the
  connection payload and never the bearer secret

### Requirement: The issuance projection reads the accepted listing

The selling bundle's issuance projection MUST map the listing as accepted and
pinned to the negotiation thread to the authority's issuance command's named
service identity and quota resource, and the selling library MUST combine them
with the accepted terms' quantity and key target into that command; neither
MUST read a listing changed since acceptance. The selling library MUST record
the listing as accepted with the negotiation, immutably, before the
negotiation's success is recorded, and MUST settle and issue from that
record, refusing a negotiation that has none or is asked for
another listing; only a negotiation accepted before recording existed, whose
thread is unbound, MAY issue from the stored listing. For a quota-backed
domain the selling library MUST refuse, before publication and again before
acceptance, a listing that names no quota resource, and before acceptance a
listing whose quota resource differs from the one its durable binding records.
The selling library MUST read no domain field name of its own. The address a
delivery carries is not an accepted term: it is the address the authority
resolves at issuance.

#### Scenario: A listing is republished after acceptance

- **WHEN** a listing is republished with a new service identity after a
  buyer's acceptance against the old one
- **THEN** the issuance command for that acceptance carries the identity the
  buyer accepted

#### Scenario: A listing's service changes in place after acceptance

- **WHEN** a listing's service identity changes after a buyer's acceptance
  while its quota resource stays the same
- **THEN** the issuance command carries the service recorded at acceptance

#### Scenario: An Agreement names another listing than its negotiation

- **WHEN** the accepted Agreement's listing differs from the listing its
  negotiation thread names
- **THEN** settlement is refused under every mechanism before any evidence is
  recorded or any credit issued

#### Scenario: An issuance result answers another request

- **WHEN** the authority's signed issuance result differs from the submitted
  request in its fulfillment identity, request digest, negotiation, owner,
  service, quota resource, quantity, or key target
- **THEN** no credential is stored and no fulfilled progress is recorded

#### Scenario: A quota-backed listing names no resource

- **WHEN** a domain's publication mapping yields a listing with no quota
  resource under a quota-backed profile
- **THEN** publication is refused naming the listing, and an acceptance against
  such a listing is refused before any issuance

#### Scenario: A listing's quota resource no longer matches its binding

- **WHEN** a listing's stored resource names a quota resource other than the
  one its durable binding recorded at creation
- **THEN** the source check before every seller decision and acceptance
  refuses the listing as a declared mismatch

### Requirement: A delivery's public record is safe and final

The selling library MUST refuse an issuance result that does not answer the
submitted request, recording no credential and no fulfilled progress. A
public-result extension MUST receive the issuance result without its bearer
secret, and the selling library MUST refuse, before any continuation attests or
records the delivery, an extension that is not plain data, that names a field
the delivery already publishes or keeps private, or that carries the bearer
secret anywhere. Issuance progress that reaches `ready` or `failed` MUST NOT
change afterwards.

#### Scenario: An extension carries the secret

- **WHEN** a domain's public-result extension returns the bearer secret nested
  inside another value
- **THEN** the delivery is refused before attestation and no public or private
  result is recorded

#### Scenario: A stale write reaches finished progress

- **WHEN** a delivery whose progress is `ready` receives a `provisioning` or
  `failed` write
- **THEN** the write is refused and the recorded progress is unchanged

### Requirement: A mechanism's selling-side behaviour lives in its distribution

Each selling-side mechanism distribution MUST provide its seller stage with every
collaborator injected, and through that stage its negotiation step, timer loops,
startup steps, health checks, and configuration checks. The selling library and a
domain's storefront composition MUST hold none of these; a storefront MUST register
exactly what the stages its table composes contribute.

#### Scenario: An Alkahest-only storefront starts

- **WHEN** a storefront's seller table composes only the escrow stage
- **THEN** no payment reconciliation loop is registered, and the escrow backfill runs
  at startup

#### Scenario: A payments-only storefront starts

- **WHEN** a storefront's seller table composes only the payment stage
- **THEN** no escrow backfill runs, and payment reconciliation is registered while
  payments is serviced

### Requirement: Escrow delivery is retried without repeating an effect

Under the escrow mechanism, an issuance whose outcome is unknown MUST stay open and be
re-driven under the same fulfillment identity, keeping its capacity hold; an issued
grant MUST be compensated only after a definite refusal or a definite non-submission of
its attestation. The attestation's submission MUST be recorded before it is submitted,
and an unknown outcome, or a recorded submission with no reference, MUST park the
obligation for an operator with the delivered credential stored privately.

#### Scenario: Issuance times out

- **WHEN** an issuance times out, answers a retryable server error, or loses its
  response after the authority committed
- **THEN** no failure policy runs, the hold stays, and the re-drive issues under the
  same fulfillment identity and request digest

#### Scenario: The process stops after submitting the attestation

- **WHEN** the attestation's submission was recorded and submitted, and the process
  stopped before its reference was recorded
- **THEN** the next attempt does not submit, the obligation waits for an operator, and
  the grant stands

#### Scenario: The attestation's outcome is unknown

- **WHEN** the chain's answer to the attestation is lost
- **THEN** the obligation waits for an operator, the buyer's credential is readable
  from its private result, and no re-drive submits again

### Requirement: Accepted deals are serviced after their mechanism stops publishing

A storefront MUST build the servicing client of every mechanism its configuration
names, enabled for publication or not, so obligations accepted under a mechanism are
serviced after it is disabled and the storefront restarts. A disabled section whose
client cannot be built MUST NOT stop startup.

#### Scenario: A mechanism is disabled after acceptance

- **WHEN** an obligation is accepted under the escrow, the escrow is disabled, and the
  storefront restarts
- **THEN** the restarted storefront's servicing worker checks and collects it

### Requirement: Each domain composes the authority kit in its own service root

The authority library MUST own the key service, the prepaid ledger, the
quota-as-capacity composition, the provider's routes and their endpoint
records, the models and migration chain, the
framework-free route services, and the route-declaration adapter, and MUST NOT
construct an application, install authentication, or mount routes. Each
API-selling domain MUST have a service composition root that creates the
application, reads configuration, constructs the authority library's
collaborators, installs the site kit's authentication over the adapted
declarations, mounts the authority's routers and any routes the domain
contributes, and passes the library its issuance label and one validated,
immutable capacity profile — offering mode, seeded pool provider, identity, and
label, deliverable and advertisable modes, and backing.
The authority library MUST read every such value from the profile and MUST name
no domain's value itself. Deployments of different domains MUST NOT share a
database or key namespace.

#### Scenario: The API-credits root composes the kit

- **WHEN** the API-credits service starts
- **THEN** its distribution name, image, entry point, and version response
  are unchanged, and every authority behaviour is served by
  the authority library under the `api-credits` label and the API-credits
  capacity profile

#### Scenario: A reservation under another offering mode

- **WHEN** a root passes a profile whose offering mode is `inference` and a
  reservation names `inference`
- **THEN** the authority admits it, and a reservation naming `api_credits` is
  refused under that profile

#### Scenario: A domain contributes a route

- **WHEN** a domain's service root mounts a router its own package supplies
  beside the authority's routers
- **THEN** the route is served behind the same authentication, resolves to
  exactly one declaration, and the authority library is unchanged

### Requirement: The bearer gate is one published family package

The bearer gate — the framework-neutral gate, its ASGI adapter, its
configuration, its verify-and-consume client, and its optional identity
signing — MUST live in one family library whose runtime dependencies are httpx
alone, with the identity kit as an optional extra, depending on no other family
distribution and parameterized by environment prefix and label. Its local
spelling of the routes it calls — methods, paths, signed operation names,
request and response fields, and error codes — MUST be held equal to the
`contracts` package's declarations by a test that is a development dependency
only. The Python gate MUST remain the reference implementation that replays the
cross-language conformance trace. The gate MUST be published under its own
distribution name, and the repository MUST NOT publish a second distribution
carrying the same code under another name.

#### Scenario: The gate's spelling drifts

- **WHEN** a route's operation name or error code changes in `contracts` and
  not in the gate
- **THEN** the parity test fails naming the route, while the gate's runtime
  dependencies remain httpx alone

#### Scenario: The published packages are listed

- **WHEN** the published-packages table and the publish workflow are read
- **THEN** the gate library appears once, under its own name, and no
  API-credits-named middleware distribution appears

#### Scenario: The conformance trace is replayed

- **WHEN** the Python conformance runner replays the recorded session against
  the relocated gate
- **THEN** every step's decision, error code, purchase pointer, and
  collaborator call counts match the trace

### Requirement: A gate's cached verification answers only for the secret that earned it

Every bearer gate — the Python reference and the TypeScript and Rust gates that
replay the same conformance trace — MAY cache a verification, and a cached
verification MUST authorize only the exact secret that earned it, compared by a
fingerprint of the secret rather than by the key identifier, which any bearer
header carries. A secret the gate has not cached MUST be verified with the
authority. A refusal of a secret other than the cached one MUST NOT evict the
cached credential. Verifications MUST install in the order they started, by a
ticket the gate issues, so an answer from a verification that started earlier
never replaces one that started later.

#### Scenario: A second secret presents a cached key identifier

- **WHEN** a request carries a key identifier the gate has cached with a
  different secret
- **THEN** the gate verifies the presented secret with the authority, and a
  refusal leaves the cached credential in place

#### Scenario: Two verifications of one secret overlap

- **WHEN** a verification that started earlier answers after one that started
  later
- **THEN** the gate keeps the later verification's answer

#### Scenario: Every gate replays the trace

- **WHEN** the Python, TypeScript, and Rust conformance runners replay the
  recorded session
- **THEN** each asserts the secret every verification sends, and each gate's
  own tests hold its verifications to ticket order

### Requirement: Route services are kit-owned and bindings are composition-owned

Each route the selling or authority library serves MUST have a framework-free
route service in that library that validates and performs the route and reports
refusals as errors carrying a status code, and an HTTP binding in the
composition that mounts it — a domain's storefront or a domain's service root.
A binding MUST hold no business logic beyond mapping the route to its service
and its error to a response.

#### Scenario: A storefront binds the negotiate route

- **WHEN** the API-credits storefront mounts its negotiate route
- **THEN** the controller delegates every decision to the selling library's
  route service, and the same service would serve any other domain's binding
  unchanged

### Requirement: A storefront's authentication verifies what was sent and records every outcome

The storefront authentication the selling library binds MUST verify each
role's signature over the request body as the caller sent it, never over a
re-serialization that drops or adds fields, and MUST record every
authenticated outcome — administrator, buyer, and seller alike — so an exact
retry of a mutation replays the recorded outcome whether or not its replay
lease has lapsed.

#### Scenario: A client states an optional field as null

- **WHEN** a buyer signs and sends a continuation whose optional fields are
  stated as null, and another sends one leaving them out
- **THEN** both verify, and each is dispatched once

#### Scenario: A seller retries a mutation after its lease

- **WHEN** a seller's close is dispatched and the same signed request is sent
  again after the replay lease has lapsed
- **THEN** the recorded outcome is answered and the close does not run again

### Requirement: A configuration refusal names the composing storefront's key

The selling library MUST read no configuration itself; a refusal for a setting
it needs — the pricing floor, the capacity sites — MUST name the setting as the
composing storefront passed it, in that storefront's own spelling.

#### Scenario: A configuration refusal names the storefront's key

- **WHEN** a negotiation needs the pricing floor and the storefront's
  configuration states none, or states one that is not decimal text
- **THEN** the refusal names the floor setting as that storefront's
  configuration spells it, which the storefront passed to the selling library,
  and the library read no configuration itself

### Requirement: An opening is recorded in one transaction

The selling library MUST record a negotiation's opening — the thread, its
opening message, its listing's binding, and its purchase terms — in one
transaction, through the negotiation runtime's opening unit of work, so a
failure in any of those writes leaves none of them and no continuation finds a
bound thread without the terms it validates against.

#### Scenario: The opening's last write fails

- **WHEN** the thread, its opening message, and its binding have been written
  and the purchase-terms write fails
- **THEN** the opening is refused and the database holds no thread, message,
  binding, or terms for the negotiation

### Requirement: The purchase shape admits two key dispositions and an exact quantity

The family vocabulary's purchase shape MUST admit exactly two key dispositions:
a new key naming no `key_id`, and an existing key naming a non-blank `key_id`.
Its `quantity` MUST be a strict integer of at least one, and constructing a
purchase MUST NOT convert or truncate the quantity it is given. Every domain that
binds the shape inherits these refusals unchanged.

#### Scenario: A malformed key disposition is received

- **WHEN** provision terms under any bound kind carry a new key with a `key_id`,
  or an existing key whose `key_id` is empty or whitespace
- **THEN** validation refuses the terms

#### Scenario: A quantity is not an exact integer

- **WHEN** provision terms carry a quantity of `true`, `"5"`, `1.0`, or `1.5`,
  or a purchase is constructed with a quantity of `1.5`
- **THEN** validation refuses it rather than coercing or truncating it

### Requirement: A gateway in front of a model server is one family library

The family MUST provide one gateway library that fronts an OpenAI-style model
server behind the bearer gate. It consumes one family-owned offering value
— the service name it admits, the key scope it enforces, a default
per-request charge, the purchase pointer, the upstream and its credential
reference, and the current canonical terms as verification input — which the
composing domain's executable projects from its own validated listing; the library MUST import no domain and MUST NOT
read a listing itself. It reads the request's `model` and refuses one the
offering does not serve before any charge; it verifies the key against the
offering's scope, calls a per-request verification hook with the offering's
current canonical terms and the key's accepted terms payload and digest as
verification returned them, which admits everything until a proof format is
configured, and only then charges the key's verified charge, or the
offering's default when verification returns none, and forwards; it replaces
the buyer's credential with the deployment's own upstream credential,
forwards streamed responses as they arrive, and lists only the served model.

#### Scenario: Two domains front model servers

- **WHEN** the inference gateway executable and an API-credits composition each
  wrap a model server with the library
- **THEN** both refuse an unlisted model uncharged, charge an admitted request
  once, and stream, differing only in the values each root supplies

#### Scenario: A domain is imported by the library

- **WHEN** the architecture check reads an import of a domain package from the
  gateway library
- **THEN** the check fails naming the import

#### Scenario: The seller reprices after a sale

- **WHEN** a key was issued under a listing charging one credit per request,
  the seller republishes the listing at ten, and the gateway is restarted
- **THEN** requests on that key are charged one credit, a key issued after the
  republication is charged ten, and a top-up of the first key from the
  repriced listing is refused

### Requirement: The gate verifies and charges in separable steps

The bearer gate MUST expose key verification separately from the charge, with
the same authority exchanges and cached state as its single authorize
operation, so a composition can run a check between a verified key and its
charge without charging a request it then refuses.

#### Scenario: A check between verification and charge refuses

- **WHEN** a composition verifies a key, runs its own check, and refuses
- **THEN** the key's balance is unchanged and the authority saw only the
  verification

### Requirement: The gate settles an authority refusal by what it refused

A refusal of the key itself — revoked, out of scope, or unknown — MUST deny
the key from then on as its verification would, whether it came from a single
charge or a batch, and MUST NOT be reported as exhausted credit. A refusal of
the key's credit MUST be answered `402` by the gate itself only for a
configured recheck window, after which the next request is charged at the
authority, so a key topped up meanwhile is admitted without waiting for its
verification to expire.

A refusal is an answer naming its reason: a `4xx` with an error code, or a
batch item with a reason. A refusal other than of the key or its credit — such
as `scope_required` — is of the gate's own call: the request MUST be denied
`502` with that code, and neither the key's balance nor its credit touched. A
consume answered with no result and no refusal — a `5xx`, an unreadable body,
or no answer at all — MUST be denied `503 credits_unavailable`, with no purchase
pointer, leaving the key neither exhausted nor its estimate lowered; the key's
charges MUST then be made at the authority until it answers for the key again,
since its balance may already include the unanswered charge.
A verification with no readable answer — a transport error, a `5xx`, an
unreadable body, a field not of its declared type, or an answer that cannot be
authenticated as the authority's — MUST be denied `503
credits_unavailable` and recorded nowhere, so it neither invalidates a good
key nor admits a refused one.

#### Scenario: A batch reports the key revoked

- **WHEN** a batch settles with the authority answering one of its items
  `key_revoked`
- **THEN** the key's next request is denied `403 key_revoked`, not `402`

#### Scenario: A key exhausted and then topped up

- **WHEN** the authority refuses a key for insufficient credit and the key is
  topped up before its verification expires
- **THEN** requests inside the recheck window are denied `402` without an
  authority call, and the first request after it is charged and admitted

#### Scenario: A consume goes unanswered

- **WHEN** the authority answers a consume `503` with no named refusal
- **THEN** the request is denied `503 credits_unavailable` without a purchase
  pointer, and the key's next request is charged at the authority even though
  its estimate would admit it optimistically

### Requirement: The gate charges a key in the order it admitted the key's requests

A charge the gate sends to the authority synchronously MUST reach it after
every charge of the same key admitted before it and still queued, so a request
already served is never refused for credit a later charge took. When those
older charges go unanswered, or the authority cannot be reached, the
synchronous charge MUST be refused `503 batch_unavailable` without being
consumed. Closing the gate MUST wait for every charge in progress, batched or
synchronous, including another close; offer the queued charges in each key's
admission order, draining no further a key whose answer is lost; and raise the
charges left unsettled rather than return as though they were settled. Once
closed,
the gate MUST refuse verification and charging `503 gate_closed` without
calling the authority.

#### Scenario: A queued charge and a later synchronous charge share the last credit

- **WHEN** a key with 10 credits has a 6-credit charge queued and a second
  6-credit request falls below the low-balance threshold
- **THEN** the queued charge is settled first, and the second request is
  denied `402`

#### Scenario: A synchronous charge arrives while the gate closes

- **WHEN** a charge is being consumed synchronously while the gate closes
- **THEN** closing returns only after the authority has answered it

#### Scenario: A batch answer is lost while the gate closes

- **WHEN** the authority's answer to a batch offered while closing is lost
- **THEN** closing sends no later charge of that key and raises the key's
  charges as unsettled, each with its idempotency key

#### Scenario: A request finishes verifying after the gate has closed

- **WHEN** a request's verification completes after closing has returned
- **THEN** its charge is refused `503 gate_closed` and the authority is not
  called

### Requirement: The public-result extension receives the delivery's settlement context

The selling library MUST call a domain's public-result extension with the
accepted listing resource, the secret-free issuance result, and a delivery
context naming the agreed settlement mechanism and the settlement stage's
reference, so a domain whose public record is the family's materialization can
build it from the extension's inputs alone. A domain that supplies no
extension MUST see no change to its delivery.

#### Scenario: A domain builds its materialization in the extension

- **WHEN** a storefront's bundle supplies a public-result extension and a
  delivery completes from verified Alkahest evidence
- **THEN** the extension receives the mechanism and the escrow uid beside the
  listing and the result, and the public result carries what it returns

#### Scenario: API credits delivers without an extension

- **WHEN** the API-credits storefront, which supplies no extension, completes
  a delivery
- **THEN** its public result is byte-identical to the result before the
  context existed

### Requirement: The issuance subject may carry accepted terms

The family issuance subject MAY carry the accepted terms as canonical JSON,
their digest, and a per-request charge, which the domain's projection reads
from the accepted listing; the charge is an integer from one to `2^53 - 1`,
the canonical JSON integer domain, within the range the authority can
consume. When present, the digest and charge MUST enter the issuance request
digest and the signed evidence, the authority MUST verify the
digest against the payload and record all three in a table of its own beside
the grant, leaving the grant table's columns unchanged, and `verify` MUST
return the key's pinned terms, digest, and charge; when absent, they MUST be
omitted rather than serialised as null, so digests, evidence, and `verify`
are byte-identical to their form before the fields existed.

#### Scenario: API credits issues without terms

- **WHEN** an API-credits issuance request, which sets neither value, is
  digested and its key verified
- **THEN** the digest, the evidence, and the verify response match the
  recorded pins byte for byte

#### Scenario: The migrate command creates the terms table

- **WHEN** an authority's migrate command runs against a database its chain
  built before the terms table's migration was appended
- **THEN** the appended migration creates the terms table and is recorded, the
  grant table's columns are unchanged, and existing grants read as unpinned

#### Scenario: The application start only checks

- **WHEN** an authority application starts against a database that lacks the
  terms table's migration
- **THEN** it issues no DDL and refuses the database as behind, naming its
  migrate command and the pending migration

#### Scenario: An image without the terms migration meets a migrated database

- **WHEN** an authority image whose chain lacks the terms table's migration is
  started, or its migrate command run, against a database recording it
- **THEN** the database is refused as ahead, naming the unknown migration, and
  nothing is applied

#### Scenario: Metering reads the accepted card

- **WHEN** a later consumer prices a request against a grant issued with
  accepted terms
- **THEN** the authority supplies the grant's full accepted terms, verified
  against their digest, without consulting the storefront

### Requirement: A key is scoped to its first grant

The authority MUST bind a key to the service, resource, and accepted terms
digest of the grant that created it and MUST refuse an existing-key issuance
whose service, resource, or terms differ, naming the refusal, so a key's one
balance is only ever spent on what every one of its grants bought, at the
charge each was bought at. `verify`, `consume`, and each batched consume item
MAY carry the caller's expected service and resource; when present, the
authority MUST refuse a key whose first grant's scope differs, uncharged, with
a named status, and when absent it MUST NOT refuse the call or item by scope. A
gate with a configured scope MUST send it on every one of these calls, and
MUST NOT admit a charge on a verification the authority has since refused. The
authority MUST refuse, uncharged and naming the refusal `charge_mismatch`, a
`consume` or a batched consume item whose amount differs from the request
charge pinned on the key's first grant; a key whose first grant pins none MUST
be charged the amount sent. The authority MUST answer a consume whose
idempotency key is already recorded for its key as a duplicate, charging
nothing, when its amount is the amount recorded under it or its key's first
grant pins none, after refusing an unknown or out-of-scope key and before judging the
key's status. It MUST apply the `charge_mismatch` refusal after the refusals
of the key itself — unknown, out of scope, or revoked — and before weighing
the balance, to a repeat at another amount under a recorded idempotency key
as to any other consume, and the refusal MUST carry the key's balance.

#### Scenario: A key is topped up from another listing

- **WHEN** a buyer who holds a key issued for one listing purchases onto that
  key from a listing with a different service or resource
- **THEN** issuance is refused naming the key's scope, no grant is recorded,
  and the key's balance is unchanged

#### Scenario: A key is presented at another offering's gateway

- **WHEN** a funded key issued for one service and resource is presented to a
  gateway whose offering names another, under the same authority
- **THEN** the authority refuses the verification by scope, the gateway
  answers `403`, the model server receives nothing, and the key's balance is
  unchanged

#### Scenario: A pinned key is charged another amount

- **WHEN** a trusted caller consumes two credits from a key whose first grant
  pins a request charge of one
- **THEN** the authority answers `409 charge_mismatch` carrying the key's
  balance, which is unchanged

#### Scenario: A revoked pinned key is charged another amount

- **WHEN** a trusted caller consumes two credits from a revoked key whose
  first grant pins a request charge of one
- **THEN** the authority refuses it as revoked, not as a mismatch

#### Scenario: A request is repeated at another amount

- **WHEN** a trusted caller repeats an applied consume under the same
  idempotency key at an amount other than the key's pinned charge
- **THEN** the authority refuses it as `charge_mismatch`, not as a duplicate

#### Scenario: A pinned key's consume is retried after its key was revoked

- **WHEN** a consume at a key's pinned charge applies, its acknowledgement is
  lost, the key is then revoked, and the consume's exact retry arrives
- **THEN** the authority answers it as a duplicate, charging nothing, rather
  than refusing it as revoked

#### Scenario: A batch carries one mismatched item

- **WHEN** a batched consume carries an item whose amount differs from its
  key's pinned charge among items that match theirs
- **THEN** that item's outcome is the refusal `charge_mismatch` in its place,
  and every other item is applied

#### Scenario: An unpinned key is charged the amount sent

- **WHEN** a trusted caller consumes any amount within its balance from a key
  whose first grant pins no charge
- **THEN** the amount sent is debited

### Requirement: A delivered credential names the service it was bought for

The buying library MUST show a delivered credential's service name, taken from
the delivery's connection details, beside its key and base URL under the
domain's own label, and MUST record it with the credential's other non-secret
fields.

#### Scenario: A purchase delivers a key

- **WHEN** a settlement delivers a key whose connection details name its
  service
- **THEN** the buyer is shown the key, the base URL, and the service name under
  the domain's label, and the run log records the name but not the secret

### Requirement: The buying library keeps a delivered credential private

The api family's buying library MUST write every run-log event of its buy, negotiate, and settle flows through a log that removes a delivered credential's secret wherever it appears, MUST save a delivered secret through the credential store its settlement composition holds, and MUST register the command that retrieves a run's credential in every domain's command group. A mechanism stage MUST NOT write or print a delivered secret.

#### Scenario: A mechanism stage records a seller status

- **WHEN** a mechanism stage records a seller status body that carries the delivered credential
- **THEN** the run log holds the body without the secret

#### Scenario: A domain registers its buyer commands

- **WHEN** a buyer plugin registers the buying library's command group
- **THEN** the group carries the `credentials show` command

### Requirement: A buyer stage adds no mechanism override to a normal command

A buyer stage of the api family MUST NOT contribute an option that overrides a mechanism input — wallet, signing key, chain, token, decimals, or settlement identity — to the buying library's `buy`, `negotiate`, or `settle` command. The buying library MUST hand a stage the selected matches when it scales explicit prices, so a stage derives the price scale from what was selected.

#### Scenario: The Alkahest buyer stage is composed

- **WHEN** a buyer plugin composes the buyer-side Alkahest stage
- **THEN** the stage contributes no option to any command

#### Scenario: A stage scales explicit prices

- **WHEN** a buy has explicit prices and has selected its matches
- **THEN** each stage scales them from the selected matches it proposed for

### Requirement: The authority holds the provider's routes

The family's authority library MUST hold each route its provider serves as one
record its operator registers whole: the route's identity, its pool, its
capacity in units, whether it is enabled, the address buyers call, and its
domain's resource block naming what is served. Registering a route MUST write,
in one transaction, a capacity declaration in the site ledger — the route's
identity as the resource identity, the domain's offering mode as the resource
type, and the resource block as one declaration attribute that is the
declaration's domain view configuration — and an endpoint record holding the
address. A route's identity MUST be admitted wherever a release could have
declared a resource under it — one to 255 characters with no `/` and no
ASCII control character, and not `.` or `..` — and the family's client MUST refuse,
naming it, an identity a signed request cannot carry, which is registered by
document alone. The address MUST be an
absolute `http` or `https` URL with a host, MUST hold no whitespace or control
character, no credentials, no query, and no fragment, and any port it states
MUST be in range; it MUST be stored and delivered as given, MUST NOT be
probed, and MUST NOT appear in the declaration or in any projection. Each
domain MUST validate its own resource block at registration, by a kind that
names the block's own contract and not the listing's.

The authority MUST refuse a registration that would give a pool two enabled
routes with one service identity, judging a single request against the routes
as stored and a route-definitions document against the routes as the whole
document leaves them, whatever the order of its entries. A service identity
MUST be one to 255 characters, and one no grant already records MUST have no
surrounding whitespace and no control character. The authority MUST refuse a registration whose service
identity differs from the one its stored declaration states; where the stored
declaration states none, it MUST refuse a service identity that no issuance
grant recorded under that resource names, naming the services recorded, MUST
admit any one of the services those grants name, and MUST check nothing where
no grant is recorded. The authority MUST refuse, writing nothing, the site's
capacity resource declaration for a resource that has an endpoint record, so
that a route's declaration is written only by registering the route. A route
MUST NOT be deleted: it is withdrawn by registering it not enabled, and its
records stay.

Registration — one route, or a route-definitions document, with a mode that
validates a document without applying it — and the site's capacity resource
declaration MUST admit the operator alone. A read of the registered routes
with their addresses MUST admit the seller and service roles, and an export
of them as a route-definitions document that applies unchanged MUST admit the
operator alone. A
route-definitions document is authoritative when submitted: applying one MUST
replace each route it names whose stored form differs, MUST keep each route it
does not name, MUST apply nothing when any entry is refused, and MUST answer
with each route it created, updated, or left unchanged, as its validating mode
does without applying. At startup the authority MUST apply a
route-definitions document from a configured path once per document digest,
MUST stop when the document cannot be applied, and MUST NOT report healthy
before it has done so.

#### Scenario: A route is registered

- **WHEN** the operator registers a route naming a pool, a capacity, an
  address, and a resource block
- **THEN** the site ledger holds its declaration and the authority its
  endpoint record, both or neither

#### Scenario: A route states an address that is not a URL

- **WHEN** the operator registers a route whose address is not an absolute
  `http` or `https` URL
- **THEN** the registration is refused and nothing is written

#### Scenario: A route is named as an existing resource is

- **WHEN** the operator registers a route whose identity is one the site
  already holds a declaration under, with characters a narrower pattern would
  refuse
- **THEN** the route is registered under that identity

#### Scenario: A route states an address with a query or credentials

- **WHEN** the operator registers a route whose address carries a query,
  credentials, a fragment, whitespace, or a port out of range
- **THEN** the registration is refused and nothing is written

#### Scenario: A resource block is of another domain's kind

- **WHEN** the operator registers at one domain's authority a route whose
  resource block names another domain's kind
- **THEN** the registration is refused and nothing is written

#### Scenario: A second route serves the same identity

- **WHEN** the operator registers an enabled route whose service identity an
  enabled route in the same pool already has
- **THEN** the registration is refused naming the route that holds it

#### Scenario: A route's service identity is changed

- **WHEN** the operator registers an existing route identity with another
  service identity
- **THEN** the registration is refused and the stored route is unchanged

#### Scenario: A route names a service no grant on its resource records

- **WHEN** the operator registers, over a resource whose stored declaration
  states no service identity, a route naming a service that none of the
  resource's issuance grants names
- **THEN** the registration is refused naming the services recorded, and
  nothing is written

#### Scenario: A resource's grants name several services

- **WHEN** the operator registers, over a resource whose issuance grants name
  two services, a route naming one of them
- **THEN** the route is registered, and every key scoped to the other service
  keeps its balance

#### Scenario: A document moves an identity between routes

- **WHEN** a route-definitions document withdraws one route and enables
  another with the same service identity, in either order
- **THEN** the document is applied

#### Scenario: A document leaves two routes one identity

- **WHEN** a route-definitions document, as a whole, leaves two enabled routes
  of one pool with one service identity
- **THEN** it is refused naming both entries, and nothing is applied

#### Scenario: A route's resource is declared as capacity

- **WHEN** the operator declares, through the site's capacity resource
  declaration, a resource that has an endpoint record
- **THEN** the declaration is refused as a conflict and the route is unchanged

#### Scenario: A resource that is no route is declared as capacity

- **WHEN** a capacity resource with no endpoint record is declared
- **THEN** it is declared as the site declares any

#### Scenario: The routes are exported

- **WHEN** the operator exports the registered routes and applies the export
  as a route-definitions document
- **THEN** every route is left unchanged

#### Scenario: A storefront declares a capacity resource

- **WHEN** a caller holding the seller role declares a capacity resource at
  the authority
- **THEN** the request is refused as one only the operator may make

#### Scenario: A storefront registers a route

- **WHEN** a caller holding the seller role registers a route or submits a
  route-definitions document
- **THEN** the request is refused as one only the operator may make

#### Scenario: A service reads the routes

- **WHEN** a caller holding the seller or the service role reads the
  registered routes
- **THEN** it receives each route with its address

#### Scenario: A later document omits a route

- **WHEN** the authority starts with a route-definitions document that does
  not name a route an earlier document registered
- **THEN** the route is kept as it was

#### Scenario: A route changed by request survives a restart

- **GIVEN** a route the operator changed by request after the document
  registered it
- **WHEN** the authority restarts with the same document
- **THEN** the route is as the request left it

#### Scenario: A changed document replaces a route changed by request

- **GIVEN** a route the operator changed by request after the document
  registered it
- **WHEN** the authority starts with a changed document that still names the
  route
- **THEN** the route is as the document states it

#### Scenario: A document is validated without applying it

- **WHEN** the operator submits a route-definitions document in the
  validating mode
- **THEN** the answer names each route the document would create, update, or
  leave unchanged, and no route is changed

#### Scenario: A document holds a refused entry

- **WHEN** a route-definitions document holds one entry the authority refuses
- **THEN** no entry of the document is applied, and at startup the authority
  stops without reporting healthy

#### Scenario: A route is withdrawn

- **WHEN** the operator registers a route as not enabled
- **THEN** its declaration, its endpoint record, and every grant naming it
  remain

### Requirement: A route's served facts reach the storefront as a publication view

The authority MUST publish each route's resource block as the domain
publication view of its resource-pool projection entry, built from the route's
declaration, MUST withhold the attribute holding the block from the entry's
attributes, and MUST publish that view only for a declaration that has an
endpoint record. A declaration with no endpoint record MUST project as the
site projects any declaration, with its own enabled state and no view of the
domain.

#### Scenario: A storefront reads the projection

- **WHEN** a storefront reads the resource-pool projection of an authority
  holding one enabled route
- **THEN** the route's entry carries its served facts under its domain's view,
  no attribute repeating them, and no address

#### Scenario: A resource has no endpoint record

- **WHEN** the site ledger holds a declaration no route registered
- **THEN** its projected entry carries its own enabled state and no view of
  the domain, and a storefront derives no listing from it

### Requirement: Api-family listings are derived from registered routes

An api-family storefront MUST derive its listings from the site projections it
holds of its authority, joined with the configured offers its configuration states, and
MUST NOT create a listing from a request's arguments. For each enabled route —
a projected entry carrying its domain's publication view — whose service
identity a configured offer names it MUST derive one listing: what is served from the
route's publication view, and the display name, price, and settlement options
from the configured offer. A configured offer MUST NOT state a served fact. The storefront MUST
derive at most one open listing per route: it MUST refuse, naming the route, a
second configured offer naming a service identity an earlier one names. It MUST publish
nothing for a route no configured offer names or a configured offer no route serves. An open
listing whose configured offer is removed MUST close through reconciliation and reopen
under the same identity when it is stated again, unless its seller
closed it. The storefront MUST hold, neither refreshing nor closing it, a
listing whose configured offer it cannot read, whose derived listing the domain refuses
to build, or whose route's pool declarations do not resolve, and MUST hold every listing while a configured offer cannot be
attributed to a service identity. It MUST NOT publish a listing its seller
closed, MUST NOT republish an open paused one, and MUST NOT publish by any
path a listing that records neither a settlement option nor an accepted
escrow. A site whose projection refresh fails MUST keep deriving from its
last complete generation, and a site never loaded MUST decide nothing.

Where a storefront derives its listings, the derivation cycle alone MUST
close and reopen them, one pass at a time: it MUST close an exhausted backed
listing whatever else holds it, but MUST hold one whose route's pool
declarations do not resolve while its route is enabled, against which an acceptance is refused as a
declared mismatch, and a failed delivery's release MUST reopen
only through an entry that closes and then reopens existing listings on the
availability it is given.

A route the projection carries with a problem building its view MUST hold its
listing unless the route is not enabled, and an acceptance against it MUST be
refused as a declared mismatch naming the site's problem. A route that is not
enabled, or that the projection carries with neither its view nor a problem
building it, MUST close its listing as a withdrawn source whether or not the
listing's backing bounds availability and whether or not its pool's
declarations resolve, and an acceptance against such a
listing MUST be refused as a declared mismatch; the storefront MUST read the
route's own enabled state from the projection. A listing so closed MUST reopen
under the same identity when its route is enabled again, unless its seller
closed it. A storefront that cannot reach its authority MUST close and reopen
nothing. A seller MUST be able to reopen, through the storefront's resume
route, a listing they closed whose source supports it. The resume MUST run
the source check an acceptance runs before it writes anything: where the
check supports the listing, it MUST clear the seller's close and the pause
and publish it; where the check cannot confirm the source, it MUST be
refused as unavailable for a new request, writing nothing; where the check
answers a declared mismatch or unavailable, or the route's view cannot be
built, it MUST be refused as a conflict naming the reason, writing nothing,
and the listing MUST NOT reopen by itself when its source returns. A resume
of a listing that records neither a settlement option nor an accepted escrow
MUST open it and clear its pause without the check and withhold it from
every registry. A resume of a listing reconciliation closed MUST be refused
as a conflict, leaving it as it was. A seller's close and pause bind the
listing: a route moved to another pool or registered under another identity
derives a listing they do not bind.

#### Scenario: Two routes serve two models

- **WHEN** an authority holds two enabled routes with different service
  identities and the storefront's configuration states a configured offer for each
- **THEN** the storefront publishes two listings, neither stating an address

#### Scenario: A route has no configured offer

- **WHEN** an authority holds an enabled route whose service identity no configured
  offer names
- **THEN** no listing is published for it

#### Scenario: A configured offer has no route

- **WHEN** the storefront's configuration states a configured offer for a service
  identity no enabled route has
- **THEN** no listing is published for it

#### Scenario: Two configured offers name one service identity

- **WHEN** the storefront's configuration states two configured offers for the
  service identity of one route
- **THEN** one listing is derived for the route, and the second configured
  offer is refused naming the route

#### Scenario: A configured offer states a served fact

- **WHEN** a configured offer states a field its route's publication view states
- **THEN** the configured offer is refused and no listing is derived from it

#### Scenario: A configured offer cannot be read

- **WHEN** a published listing's configured offer can no longer be read
- **THEN** the listing is held, neither refreshed nor closed

#### Scenario: A request asks for a listing

- **WHEN** a seller's request asks the storefront to create a listing from its
  arguments
- **THEN** the storefront serves no such route and no listing is created

#### Scenario: A configured offer is removed and stated again

- **WHEN** an open listing's configured offer is removed from the storefront's
  configuration, and later stated again
- **THEN** the listing closes through reconciliation, and the same listing
  reopens

#### Scenario: The site could not build a route's view

- **WHEN** the projection carries an enabled route with a problem building its
  view, and a buyer accepts against its listing
- **THEN** the listing is held, neither refreshed nor closed, and the
  acceptance is refused as a declared mismatch naming the site's problem

#### Scenario: A held listing's route is exhausted

- **WHEN** a backed listing is held because its configured offer cannot be read, and its
  route has no unit left
- **THEN** the listing closes as unavailable

#### Scenario: A site's refresh fails

- **WHEN** the storefront cannot refresh a site's projection it had loaded
- **THEN** that site's listings keep deriving from its last complete
  generation

#### Scenario: A seller resumes a listing whose route is withdrawn

- **WHEN** a seller resumes a listing they closed whose route is registered as
  not enabled
- **THEN** the resume is refused as a conflict naming the withdrawn route, the
  listing stays closed by its seller with its pause as it was, and it
  does not reopen when the route is enabled again until its seller resumes it

#### Scenario: A seller resumes a listing whose source cannot be confirmed

- **WHEN** a seller resumes a listing they closed while its site cannot be
  read
- **THEN** the resume is refused as unavailable, nothing is written, and a
  new resume once the site is read publishes it where its source supports it

#### Scenario: A seller resumes a listing with no terms yet

- **WHEN** a seller resumes a successor that records neither a settlement
  option nor an accepted escrow
- **THEN** the listing is open and withheld from every registry, and a later
  cycle that writes its terms publishes it

#### Scenario: A route is moved to another pool

- **WHEN** the operator registers a route, whose listing its seller closed, in
  another pool
- **THEN** a new listing is derived for it, open, and the earlier listing
  stays closed by its seller

#### Scenario: An unbacked route is withdrawn

- **WHEN** the operator registers as not enabled a route in a pool whose
  backing does not bound availability
- **THEN** the route's open listing closes, and an acceptance against it is
  refused as a declared mismatch

#### Scenario: A route leaves the projection

- **WHEN** the projection the storefront holds no longer carries an open
  listing's route with its view
- **THEN** the listing closes as a withdrawn source

#### Scenario: A withdrawn route is enabled again

- **WHEN** a route whose listing reconciliation closed is registered enabled
  again
- **THEN** the same listing reopens

#### Scenario: A seller-closed listing's route is enabled again

- **WHEN** a route is registered enabled again while its listing is closed by
  its seller
- **THEN** the listing stays closed

#### Scenario: The authority cannot be reached

- **WHEN** the storefront cannot read its authority's projections
- **THEN** it closes and reopens no listing

#### Scenario: A seller reopens their own close

- **WHEN** a seller resumes a listing they closed whose source supports it
- **THEN** the listing is open, published, and reconciled like any other

### Requirement: Issuance resolves and records the route's address

An issuance result that carries an address MUST be a version of the result of
its own, and the request MUST keep its version and its digest. A request MAY
name, outside its digest, the result versions its caller accepts, and a read
of an issuance MAY name them too; a request naming none is a caller of the
earlier release. The authority MUST answer the highest version it supports
among those named, choosing from the names alone, and MUST refuse, naming the
versions it supports and before writing anything, a request or read that
names none it supports. To a caller that names none the authority MUST issue
as it did before routes and answer the earlier version, with no address and
none of the refusals below. The family's client MUST read both versions and
MUST name the versions its composer gives it, and none where it gives none.
The authority's administrator system status MUST report, as
`last_unaddressed_issuance_at`, when the latest grant made by issuance that
records no address was granted, as an ISO 8601 UTC time, or null where no such
grant exists, grants made before routes included.

To a caller that accepts the version carrying an address, the authority MUST
answer a repeated issuance from its recorded fulfillment
before judging the route, and MUST judge the route before the key. For a
fulfillment it has not recorded it MUST refuse, naming the refusal:

- as a route not registered, with a status its callers retry, a resource that
  has a declaration and no endpoint record, keeping any capacity hold placed for
  the purchase;
- as an unavailable route, finally, a resource with no declaration, and a
  route that is not enabled unless a live capacity hold exists for the purchase;
- as a service mismatch, finally, a request whose service identity differs
  from the route's.

A hold placed while its route was enabled MUST commit after the route is
withdrawn. The selling library MUST retry an issuance refused as a route not
registered, running no failure action, for as long as the purchase is
re-driven.

Such a result MUST carry the route's address, outside the request digest.
The authority MUST record the address it returned with the grant and MUST
return that recorded address on every repeat, whatever the route's address or
enabled state has become. A repeat MUST NOT be judged as a route: on a repeat
of a grant with no recorded address the authority MUST record and return the
address of the resource's endpoint record, whatever the route's enabled state
or service, and where the resource has none MUST refuse the repeat as a route
not registered, writing nothing. A read MUST record nothing: it answers the
version carrying an address only where the grant records one. Comparing a
result with its request MUST NOT compare the address.

#### Scenario: A resource awaits its route

- **WHEN** a purchase accepted before routes existed is settled while its
  resource has a declaration and no endpoint record
- **THEN** issuance is refused as a route not registered, no failure action
  runs, the purchase's hold stands, and the re-driven issuance grants under
  the same fulfillment identity once the operator registers the route

#### Scenario: A resource has no declaration

- **WHEN** issuance is requested over a resource the site ledger does not hold
- **THEN** it is refused finally as an unavailable route and nothing is
  granted

#### Scenario: A withdrawn route has no hold

- **WHEN** issuance is requested over a route that is not enabled, with no
  live capacity hold for the purchase
- **THEN** it is refused finally as an unavailable route and nothing is
  granted

#### Scenario: A route is withdrawn after acceptance

- **WHEN** a route is registered as not enabled after a purchase's capacity hold
  was placed, and that purchase's issuance is requested
- **THEN** the hold commits and the key is issued with the route's address

#### Scenario: The storefront names another service

- **WHEN** an issuance request's service identity differs from the registered
  identity of the route it names
- **THEN** it is refused finally as a service mismatch, nothing is granted,
  and no key is changed

#### Scenario: A top-up names another service

- **WHEN** a top-up request onto an existing key names a service that differs
  both from its route's and from the key's scope
- **THEN** it is refused as a service mismatch, not as a key out of scope

#### Scenario: A caller of the earlier release requests an issuance

- **WHEN** a request naming no accepted result version asks for an issuance
  over a resource, whether or not it is a route
- **THEN** the authority issues as it did before routes and answers the
  earlier result version, with no address

#### Scenario: A grant made before routes is repeated

- **WHEN** an issuance granted before its resource was a route is requested
  again, by a caller accepting the version carrying an address, after the
  route is registered
- **THEN** the recorded grant is returned with the route's address, which is
  recorded with it

#### Scenario: A caller names a version the authority does not support

- **WHEN** a request or a read names only result versions the authority does
  not support
- **THEN** it is refused naming the versions supported, and nothing is granted
  or changed

#### Scenario: A caller names both versions

- **WHEN** a request names the earlier version and the version carrying an
  address
- **THEN** it is judged and answered as one naming the later alone

#### Scenario: A grant with no recorded address is repeated before its route is registered

- **WHEN** a caller accepting the version carrying an address repeats an
  issuance whose grant records no address, over a resource with no endpoint
  record
- **THEN** the repeat is refused as a route not registered, the grant and its
  key are unchanged, and a later repeat, once the route is registered, is
  answered with its address

#### Scenario: A grant with no recorded address is repeated after its route was withdrawn

- **WHEN** such a repeat is made over a route registered as not enabled
- **THEN** it is answered with the route's address, which is recorded

#### Scenario: An issuance is read by a caller accepting the address

- **WHEN** a grant with no recorded address is read by a caller naming the
  version carrying an address, after its route is registered
- **THEN** the earlier version is returned and no address is recorded

#### Scenario: A route identity cannot be carried by a request

- **WHEN** the family's client is asked to register a route whose identity is
  not ASCII
- **THEN** it refuses, naming the identity, and a route-definitions document
  naming that identity is applied

#### Scenario: An issuance is repeated after the address changed

- **WHEN** a route's address is changed and an issuance already granted over
  it is requested again
- **THEN** the result carries the address the first answer carried

#### Scenario: An issuance is repeated after the route was withdrawn

- **WHEN** a route is registered as not enabled and an issuance already
  granted over it is requested again
- **THEN** the recorded result is returned

#### Scenario: A grant made before routes is reported

- **WHEN** the administrator reads the status of an upgraded authority whose
  latest issuance grant was made before routes and records no address
- **THEN** `last_unaddressed_issuance_at` is that grant's time in ISO 8601 UTC

### Requirement: A delivery records the address its issuance returned

The selling library MUST deliver, as a credential's base URL, the address the
authority's issuance result carried, MUST record it in the delivery's public
result as the address issued, and MUST serve it from that record. It MUST
deliver and record only the address the issuance result carried, as the
client accepted it, and MUST NOT state the address in the issuance evidence it
signs. It keeps no copy of the authority's signed answer. An issuance subject
MUST NOT carry an address.

#### Scenario: A delivery is read after the route's address changed

- **WHEN** a buyer reads a delivery again after its route's address was
  changed
- **THEN** the delivery shows the address issued with the key

#### Scenario: A purchase accepted before routes existed is settled

- **WHEN** a purchase accepted against a listing that stated an address is
  settled after its resource's route is registered
- **THEN** the delivered base URL is the route's, resolved at issuance

#### Scenario: Issuance evidence is signed

- **WHEN** the selling library signs the issuance evidence of a delivery
- **THEN** the evidence states no address

#### Scenario: A domain's projection names an address

- **WHEN** a domain's issuance projection returns a subject carrying an
  address
- **THEN** the subject is refused before any issuance is requested

### Requirement: A listing bound before routes is closed and succeeded

A storefront MUST NOT reopen a listing bound under the listing source envelope
that preceded routes, MUST close such a listing by reconciliation while it is
open, in the derivation cycle and only after its seller's state is carried,
and MUST keep its row and binding. While its authority cannot be reached, or
its route's view or its configured offer cannot be read, or the domain refuses to build
its derived listing, it MUST hold such listings.

At the head of every derivation cycle the storefront MUST carry seller state to each
route's derived listing from its predecessors: the earlier listings whose
bound resource is the route's and whose recorded service name is the route's
service identity. It MUST bind the successor closed by its seller, and
unpublished, only when every predecessor was closed by its seller, and MUST
bind it paused when any open predecessor was paused or, where no predecessor
is open, when any predecessor its seller did not close was paused. It MUST
carry state only
as it first binds the successor and MUST NOT alter a successor that exists. An
earlier listing with no enabled route for its resource, another service name,
no configured offer, or a route whose pool is disabled or no longer advertises the mode MUST
carry nothing. At every derivation cycle that reads the authority, the
storefront MUST report each earlier listing, open or closed, whose successor
that cycle does not find, in its system status under `publication_derivation`,
among the `reports` of the listing's site: as `successor_unknown` while its
successor cannot yet be known, or `no_successor` once the cycle finds none,
each with its reason in `detail`, and its `closed_by` and `paused` as the
cycle found it, before any close that cycle makes. A cycle that cannot read
the authority MUST leave the last such reports standing. One whose route's
pool cannot be resolved MUST be held until the pool resolves, as a derived listing is, because an unknown
declaration is not a withdrawn one.

The storefront MUST refuse to start on a configuration that states a seed
listing, naming the configured offers and the route-definitions document that replace it.

#### Scenario: A deployed storefront is upgraded

- **WHEN** a storefront holding open listings bound before routes starts
  against an authority that registers a route for each one's resource
- **THEN** each earlier listing closes and stays closed, and a listing derived
  from its route is published

#### Scenario: Every earlier listing of a route was closed by its seller

- **WHEN** a storefront starts holding earlier listings of one resource and
  service, all closed by their seller
- **THEN** the listing derived for that route is bound closed by its seller
  and is not published

#### Scenario: One earlier listing of a route was left open

- **WHEN** a storefront starts holding two earlier listings of one resource
  and service, one closed by its seller and one open
- **THEN** the listing derived for that route is published

#### Scenario: An earlier listing was paused

- **WHEN** a storefront starts holding an open earlier listing that was paused
- **THEN** the listing derived for its route is bound paused

#### Scenario: An earlier listing without a successor is reported at every cycle

- **WHEN** successive derivation cycles read an authority that registers no
  route for an earlier listing's resource
- **THEN** each cycle's system status reports the listing under its site's
  `publication_derivation` `reports` as `no_successor`, with its reason in
  `detail`, and its `closed_by` and `paused` as that cycle found it, before
  any close it makes

#### Scenario: An earlier listing names another service

- **WHEN** a storefront starts holding an earlier listing whose service name
  differs from its resource's route's
- **THEN** the listing closes, nothing is carried from it, and the cycle
  reports it as `no_successor` with its reason

#### Scenario: A seller resumed a carried successor

- **GIVEN** a successor bound closed by its seller that its seller has resumed
- **WHEN** the storefront restarts
- **THEN** the successor stays open

#### Scenario: An open, unpaused predecessor outweighs a closed, paused one

- **WHEN** a route's predecessors are an open, unpaused earlier listing and a
  paused one reconciliation closed
- **THEN** the successor is bound open and unpaused

#### Scenario: Only reconciliation-closed predecessors

- **WHEN** a route's predecessors were all closed by reconciliation, one of
  them paused
- **THEN** the successor is bound paused

#### Scenario: A withdrawn route's pool cannot be resolved

- **WHEN** a cycle reads an open derived listing whose route is registered as
  not enabled and whose pool declarations do not resolve
- **THEN** the listing closes as a withdrawn source

#### Scenario: A derived listing's pool cannot be resolved

- **WHEN** a cycle reads an open derived listing whose route's pool
  declarations do not resolve, its route exhausted or not
- **THEN** the listing is held, neither closed nor refreshed, and an
  acceptance against it is refused as a declared mismatch

#### Scenario: An earlier listing's pool cannot be resolved

- **WHEN** a cycle reads an open, paused earlier listing whose route's pool
  declarations do not resolve
- **THEN** the listing is held, and once the pool resolves its successor is
  bound paused

#### Scenario: An earlier listing's pool is disabled

- **WHEN** a cycle reads an earlier listing whose route's pool is disabled
- **THEN** the listing closes, nothing is carried from it, and the cycle
  reports it as `no_successor` with its reason

#### Scenario: The authority cannot be reached at upgrade

- **WHEN** a storefront holding open listings bound before routes starts
  while its authority cannot be reached
- **THEN** it holds them, closing none

#### Scenario: A configuration still states a seed

- **WHEN** a storefront starts with a configuration stating a seed listing
- **THEN** it refuses to start, naming the configured offers and the route-definitions
  document
