# Design: add-buyer-compute-rfqs

## Context

The registry serves supply through seller listings and the filter specification it
loads. Buyer compute RFQs let a buyer publish compute demand and find available
providers, including providers who can supply part of a request. The marketplace
introduces the parties. The parties negotiate and arrange any deal separately.

The buyer CLI already resolves a signer through the selected buyer profile's
credential provider. The registry already verifies signed discovery requests and
has a write admission gate. Contact-exchange settlement already holds and expires
contact details for introductions. The buyer account login and shared introduction
custody changes extend these surfaces for RFQs.

The implementation on the draft pull request #401 predates this design. Its November
27 review identified duplicated custody, a separate signing authority, schema
divergence, and terms revision overhead. The revised design reuses the registry's
existing authority boundaries and adds the owner's follow-up decisions about
optional terms, location search and agent use.

## Decisions

### D1 — Principal ownership and one client contract

The marketplace principal signs every private RFQ read and every party write using
the registry's shared signed request and response contract. The principal owns its
RFQs and responses. Use the exact registry, operation, resource, request ID and
inputs in the checked exchange. Signed refusals use the shared response framing.

The CLI resolves the selected buyer profile for the complete terminal flow. A
browser integration uses the same typed RFQ operation and signed registry exchange.
Its buyer account session authorizes the account service to sign the exact operation
under that buyer's principal. The account service must authenticate the current
browser session, verify origin and write intent, and bind the previewed recipient
and affirmative consent before using the buyer-authorized signer. The signer must
be inaccessible to service administrators acting alone, as buyer account login's
key custody requires. The session and key-bound admission proof refresh through the
account service. A signing or refresh refusal stops the mutation. This RFQ contract
requires the browser signer from the account service before hosted qualification.
Browser key export would introduce another credential lifecycle.

An authorized agent uses the user's configured buyer profile in their workspace.
Its environment enforces the user's explicit permission to submit contact sharing.
The CLI accepts noninteractive consent and recipient inputs that match the
interactive preview and returns machine-readable results. A browser client uses a
session-authorized signer, and CLI and workspace callers use the profile credential
provider. The registry validates the same principal proof and affirmative contact
action in either case.

A separate RFQ account authority, agent credential, agent-only API and browser
handoff each add an authorization path. The shared profile and request contract serve
the chosen launch workflow. Principal recovery across key changes remains with
`rotate-registry-account-principals`.

### D2 — RFQ writes use the configured registry admission gate

The registry applies its configured write gate to every party mutation. Open mode
admits a valid marketplace principal. Operator-issued key mode also requires that
key. Account mode also checks the key-bound admission certificate from the configured
buyer account issuer. Buyer account admission is scoped to RFQ party writes.
The RFQ write gate checks both the key binding and operation scope before dispatch.
Seller publication and other registry writes keep their own gates, which refuse the
buyer RFQ certificate as a write credential. Registry administration checks its
administrator credential. The login dependency must support this separation in its
operation scopes and gate behavior. An account-gated launch registry uses ordinary
account sign-in. Any admitted principal other than the RFQ
owner can respond, including one without a seller role or listing.

Write admission and public read visibility are independent. Operators choose their
deployment's write posture and callers use the ordinary login and signing flow.

### D3 — Open discovery follows supply visibility

An open RFQ is browsable and addressable by registry and RFQ ID. Unsigned search and
lookup use the same read-key rule as supply discovery, independently of listing
publication's signer rules. A public result contains the
published terms and optional note, registry identity, RFQ ID and response deadline.
Party references, responses, introductions and contacts are private. A supplied
invalid proof is refused. An anonymous lookup of an expired, closed or taken-down RFQ
returns the ordinary unknown result. Authorized participants can inspect their own
terminal history.

Public RFQ search, exact lookup and query declaration requests carry a client
request ID. Reuse the registry response-context proof already used by the draft
public RFQ client. For each request whose context can be bound, sign both results
and refusals under the active registry signer. Bind the HTTP method, operation,
resource, request ID, response status and canonical body. A request without a
usable ID receives an unsigned refusal. The client checks the exact pinned
registry authority and its own request context before accepting the response.
A registry identity label in the body is descriptive. The proof establishes its
authority for the exchange.

Supply and demand use distinct routes and records. Each has its own query results.

### D4 — Structured fields reuse the listing vocabulary

Every buyer-entered field is optional. An empty create object is valid. Empty
`requirements`, an empty `locations` array and a blank note are treated as omitted
after authenticating and binding the supplied body to its request ID. Explicit
nulls, unknown fields, wrong kinds and incomplete supplied structures such as an
empty price object are refused. The registry assigns the RFQ ID, owner, creation time
and response deadline. A request may include
GPU model and other supported hardware properties, requested node count, acceptable
locations, start window, rental tenor and a target price. The start window, tenor and
response deadline have independent meanings.

Validate shared hardware fields with property definitions and predicates from the
configured listing schema. Compile those definitions at startup and expose the shared
filter declarations for eligible fields. Demand validates the provided fields and any
invariants whose operands it received. Seller publication applies its own required
fields and lifecycle rules. Demand-owned fields are declared together in the registry
RFQ contract. This avoids a parallel GPU vocabulary and lets the existing compute
family and buyer core retain their ownership. Share conformance fixtures through
their producer package. Place B300 support in the shared GPU vocabulary if the
configured compute schema still needs that model.

A target price has an exact decimal amount, currency or asset, and quote unit. Reuse
the asking-rate amount, asset and period conventions. The RFQ quote explicitly
includes the capacity basis when a price is per node or GPU. A price range filter
requires the same asset and unit and uses decimal comparison. A price published on an
RFQ is a negotiating target. Providers and buyers arrange deal terms after contact.

Search reuses the declarative filter evaluator. The registry derives a demand
declaration from its configured listing contract and the demand-owned fields.
It projects eligible shared shape filters from listing paths into RFQ requirement
paths. Only predicates whose fields and comparison semantics are exposed by the RFQ
contract are declared. Demand-owned location alternatives, dates and price
qualifiers use their RFQ fields. Each amount bound co-requires asset, period and
capacity basis. Unknown fields or operators and malformed or empty filter operands
are refused. Missing values fail a specific criterion, including an allowed exclusion
set. An existence operator, when declared, checks for presence. An absence query
would have separate semantics and is outside the launch filter declaration.
General browsing includes an open record even when every optional field is absent.

The registry serves the public query declaration at `GET /rfqs/filter-spec` under
the same gate as RFQ discovery. It names the applicable fields, operators, value and
location types, and version. The registry derives it from the active compiled
RFQ contract and gives it an ETag that includes the location reference snapshot.
Clients using a declaration send its ETag with their search. A stale `If-Match`
produces HTTP 412 and no result page. For signed search, version and filters are
bound inputs to the query proof. A supplied invalid authentication proof is refused. The client reuses registry contract discovery, verifies the public declaration's
response proof, and caches by the pinned authority and ETag. Include the active
ETag in the signed declaration body and require the transport ETag to agree. A registry without
this declaration is reported as lacking RFQ support. Existing listing clients
continue to fetch and version the listing declaration independently.

Example create inputs:

```json
{}
```

```json
{
  "requirements": {"gpu_model": "B300", "gpu_count": 8},
  "node_count": 100,
  "locations": [{"kind": "country", "code": "DE"}, {"kind": "country", "code": "NL"}],
  "start_window": {"earliest": "2027-01-15", "latest": "2027-02-01"},
  "tenor": {"count": 6, "unit": "month"},
  "target_price": {"amount": "20.00", "asset": "USD", "period": "hour", "basis": "node"},
  "note": "30% upfront, balance monthly. Overnight usage is acceptable."
}
```

### D5 — Optional free-form terms and four searchable location types

A buyer can publish one bounded plain-text note alongside the structured fields.
It can describe deposits, payment schedules, restrictions or other terms. The public
projection includes the note wherever the RFQ is public. The typed search uses
structured fields. Client presentation can collapse the note by default. An optional
note serves the cases where the listing vocabulary cannot describe the requirement
and lets a caller complete the entire flow through the CLI and API.

Location alternatives are typed values with `kind` and `code`. Accept ISO 3166-1
alpha-2 countries, UN M49 geographic regions, GeoNames city identifiers and bare
cloud-region codes. Location search accepts the same types. For example,
`{"kind":"cloud_region","code":"eu-central-1"}` can be supplied and filtered by the
code alone. One of the requested location alternatives can satisfy the location
filter. A declared broad area can match a member location and a declared member
location can match a broader geographic search. Two cities in the same country
remain distinct. A cloud-region filter matches an explicitly supplied identical
code.

Use a packaged snapshot with source, version and applicable attribution. The
[UN M49 table](https://unstats.un.org/unsd/methodology/m49/overview/) joins country
and region codes. [GeoNames](https://www.geonames.org/export/) supplies city
identifiers and their geography. Provider catalogs supply the cloud-region
geography, for example the [AWS regions list](https://docs.aws.amazon.com/global-infrastructure/latest/regions/aws-regions.html),
[Google Compute regions and zones](https://docs.cloud.google.com/compute/docs/regions-zones)
and [Azure regions list](https://learn.microsoft.com/en-us/azure/reliability/regions-list).
Keep provenance with the reference data and make searches independent of
availability of upstream services. A verified, unambiguous mapping from a declared
cloud code can satisfy the mapped geographic filter and its containing geographic
areas. A country-only mapping carries only country and broader matches. An
ambiguous or unmapped code remains searchable by exact code. A broader geographic
declaration can satisfy a narrower geographic filter only when it explicitly
expresses the buyer's accepted area. This distinguishes a declared area from the
limited geography known for a cloud code. The RFQ and its filters carry the bare
cloud code. Existing listing location values continue through listing discovery.
Seller alignment belongs to `search-rfqs-in-the-database`.

### D6 — Two explicit consents and independent introductions

The respondent's write includes the chosen contact and affirmative conditional
consent to share with this buyer if selected. The buyer's selection includes the
chosen contact and affirmative consent to share with this respondent. Both actions
bind the exact eligible RFQ-scoped counterparty reference in the addressed registry.
The registry validates the acting principal and reference again inside the
transition. The pair can read the exchanged contacts after selection. The buyer can
select several respondents separately. Each introduction belongs to one pair and the
RFQ stays open until a terminal transition or its deadline.

One pending response per respondent is allowed per RFQ. The response may include a
positive node count. If the RFQ states a count, the offer is bounded by that count.
An RFQ with an unspecified count can receive a stated offer or an expression of
interest without a count. The public demand quantity remains as published. A
respondent can withdraw before selection, and the buyer can dismiss an individual
pending response. A competing terminal transition and selection settle exactly once.

### D7 — The registry composes shared introduction custody

Use shared custody's hold, discard and promote operations on the registry
transaction. A held contact uses the response ID. Selection promotes that held
contact into one introduction alongside the buyer's contact. Withdrawal, dismissal,
closure and takedown discard affected held contacts. At the response deadline all
pending responses stop being eligible immediately. The registry uses injected time
and a periodic worker to discard overdue held contacts within one hour during healthy
operation, including recovery of overdue work at startup. The worker integrates
with the registry's authenticated lifecycle controls. Discarding a pending contact
can preserve a contact-free response outcome.

The registry composes custody's SQLite and PostgreSQL schema, keyset, retention and
rekey workers, authorized admin routes and restore-redaction mode. Use custody's
encrypted storage and rotation controls. Disclose the current configurable
contact-access window before a party submits a contact and again at reveal. The
registry defaults to 30 days and admits a finite window. The custody policy
applies to contacts still held when the operator changes it. Either participant
can end access early. A shortened window can immediately end access for a
previously revealed introduction. Increasing the window leaves previously removed
contacts deleted. Operators control the running registry and keyset and are trusted
to operate that boundary.

Reuse its disclosure value in the registry's public descriptor and on private
reveal. In a write preview, distinguish the effect of the RFQ's deadline on pending
consent from the current policy on an introduction after selection. Restore
redaction uses `registry-migrate` before contact reads reopen when eligibility
cannot be reconstructed. Follow the shared custody change's host requirements.

### D8 — Change a deadline in place and repost changed terms

The buyer may move the deadline of an open RFQ within its lifetime cap measured from
creation. The registry fixes that bound at creation from the configured horizon.
The open request keeps its pending responses and consents. The response preview
discloses the current deadline and its latest possible deadline so the respondent
can evaluate the full interval of their conditional consent. For another change, the buyer
can close and repost. Closure may link to a replacement RFQ in the same registry
owned by the same buyer. The replacement receives fresh responses. A deadline that
has passed is terminal. The registry checks version, ownership and the deadline
inside the write transaction so a stale edit or race with closure cannot change the
outcome.

This retains the ability to find a revised request and avoids terms revisions and
a second consent workflow.

### D9 — The registry assigns default deadlines and bounds use

The default response deadline is 30 days from creation. Explicit and moved
deadlines must be in the future and within the absolute lifetime cap fixed at
creation. Use a 90-day default maximum horizon, with the configured maximum at
least 30 days. Repeated extensions keep the original cap. Keep the existing 4,000-character description bound for
the optional note. Allow up to 32 location alternatives and limit cloud codes to
64 ASCII letters, digits, dots, underscores or hyphens. Bound the entire request
body to 64 KiB and reuse the limits of the shared types where possible. Registry
operators can change the horizon and per-principal caps. Start with up to 100
open RFQs and 100 pending responses per principal.

Apply caps with the same transaction as the admission and creation of each
record. The selected deadline is stored in the RFQ. The response deadline and
contact retention duration are separate and use the registry's one time source.

### D10 — Operator takedown closes pending work

An authenticated registry administrator can take down an RFQ. The operation
removes it from public search and lookup, closes all pending responses and discards
their held contacts in the same transaction. Participants can see their own terminal
status. The operator can retain a bounded reason in an administrator-only record.
Completed introductions remain under their ordinary custody policy and each pair
retains its existing right to end access early. A takedown has a repeatable terminal
outcome.

### D11 — Introduction is the marketplace outcome

A response can describe partial capacity and selection produces an introduction.
The parties arrange any agreement directly. The RFQ price and note can express
proposed terms and create no marketplace transaction or capacity allocation.

### D12 — Retry uses the registry's signed exchange and custody's idempotency

Use principal-scoped request reservation and changed-input refusal from the registry's
shared signing boundary. Exact mutation retries return or resume the same logical
operation. Registry response receipts and logs are contact-free. On every contact
read, including exact replay, authorize the current party and check the current
custody policy. Neither read receipts nor mutation receipts retain contact data.
Contact-bearing writes use shared credential-capable replay handling. A completed
selection resumes by its stored RFQ response and introduction identity, with
custody's repeat-safe promotion. Ordinary completed operations keep the registry's recorded-status and recorded-body
replay rule. Credential-capable contact delivery uses a fresh read and a contact-free
outcome under the same reservation. Preserve these signed request rules while
`redesign-authenticated-requests` is pending. Adapt to its successor
contract if that change lands first, preserving these outcomes.

### D13 — Reuse map and implementation cadence

Start with the listing schema and filter evaluator, the existing marketplace signing
boundary, the selected buyer profile and the account login change. Reuse the custody
kit for pending and completed contacts. Compare the draft branch's RFQ request and
response persistence, lifecycle tests, CLI command structure and lane fixtures against
these contracts before replacing anything. Carry over code whose behavior still
holds, including deadline and concurrency cases that exercise the real registry.
Retire the duplicate authority, custody, terms revisions and separately generated
vocabulary as their replacements are connected. Migrations preserve supported
registry records and published listings. Identify supported database starting points
before selecting a migration path.

Round 1 is the contract, storage for requests, discovery, exact lookup, and typed
filters. One implementation session covers this slice. Round 2 is responses, custody,
consent, private reads, administrative transitions, the normal client entry points
and deployed qualification. Split round 2 into a registry lifecycle session and a
client and qualification session, with one review for the round. The existing buyer
account login and custody changes remain the implementation prerequisites. Scope and
cadence follow this design's separate authority and lifecycle boundaries.

## Open Questions

- Release integration rechecks the exact login and shared custody interfaces when their
  changes land. The login interface must provide operation-scoped RFQ admission
  with seller publication separate and the account service must provide the
  browser's authorized signing and refresh seam. Shared custody must promote a
  held contact in the host's transaction. Reopen the design if a prerequisite
  cannot provide the required boundary.
- Broad seller location alignment and database-side search stay with
  `search-rfqs-in-the-database`. Its design rechecks storage and indexes when it
  starts. Buyer key recovery and account-wide moderation have separate changes.

## Verification

Test the real registry application on SQLite and PostgreSQL in a gate that runs both.
Cover empty and populated RFQs, default expiry, typed filters, omitted fields, public
and gated reads, exact bare cloud codes and their unambiguous geographic matches.
Exercise synchronized responses, selection against closing and withdrawal, scheduled
pending cleanup, custody policy changes, restore, retry and private contact access.
Use the registry's normal administrative controls and the shared worker seams.

A deployed lane uses the buyer account service's double and the shipped CLI. A buyer
posts a request, receives two responses including a partial offer, selects both,
and each pair reads the other contact. Qualify the real hosted account path with
synthetic records through browser, interactive CLI and an authorized workspace agent
using the same RFQ operations. Check admission and refusal, exact parties, expiry and
retry. Record the qualification result publicly. Keep service-version evidence, raw
logs and their reference in operator custody.

## Design promotion record

| Accepted decision | Permanent location |
| --- | --- |
| D1–D13 | New `buyer-compute-rfqs` specification and companion, indexed in `openspec/specs/README.md` |
| D2–D5, D12 | `openspec/specs/registry-discovery/spec.md` and its companion |
| D1, D4, D7 | `docs/development/ARCHITECTURE.md`, authority boundaries and shared vocabulary for RFQ, respondent and party reference |
| D5, D7, D9 | Registry capability configuration and `docs/development/DEPLOYMENT_AND_CONFIG.md` |
| D7, D10 | `docs/operator-handbook.md` |
| D1, D3–D8 | `docs/buyer-quickstart.md` |
| D13 | Change's own implementation cadence and review record |
| Goal 9 | `docs/development/ROADMAP.md` and `openspec/changes/README.md` at closeout |
