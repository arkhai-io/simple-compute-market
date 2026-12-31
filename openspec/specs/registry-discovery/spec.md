# Registry Discovery Specification

## Purpose

Define listing publication, schema-driven discovery, publisher identity, and filter-spec consistency.

## Requirements

### Requirement: Schema-driven listing validation

A registry MUST validate publication and dry-run candidates against its configured
filter-spec listing shape and compile discovery filters from that specification,
without hardcoding a concrete market schema into route signatures. Authentication
MUST precede publication validation. A schema-invalid publication MUST be refused
before changing listing content or publisher state.

#### Scenario: Publisher submits a listing

- **WHEN** a signed listing candidate is published
- **THEN** the registry validates the complete body against the filter-spec listing shape before storing it

#### Scenario: A schema-invalid publication is submitted

- **WHEN** an authenticated publication violates the configured listing shape
- **THEN** it fails with field-path errors and leaves prior listing content unchanged

#### Scenario: Packaged compute vocabulary accepts canonical GPU models

- **WHEN** an otherwise valid signed compute listing names B300, A30 or RTX PRO 6000 Blackwell
- **THEN** the packaged compute schema accepts its model, the registry retains it unchanged, and exact-model discovery finds it
- **AND** other model names in the packaged vocabulary are accepted and unknown names are invalid

### Requirement: Opaque market payload storage
The registry MUST treat domain offer payloads as opaque data except for declarative filter paths and validation rules supplied by the filter-spec.

#### Scenario: Registry serves a different schema
- **WHEN** an operator replaces the configured filter-spec and restarts the registry
- **THEN** discovery and validation use the replacement schema without domain-specific registry code

### Requirement: Canonical publisher ownership
The registry MUST authorize listing ownership through complete canonical `{scheme, identifier}` principals bound to a stable publisher subject. A first valid publication MAY lazily create the publisher and its initial Ed25519 or EIP-191 binding without a wallet or chain lookup. Authorization MUST compare both scheme and identifier; a listing identifier, bare address, embedded proof, or body claim MUST NOT confer publisher authority.

#### Scenario: Non-owner mutates a listing
- **WHEN** a valid signature is produced by a principal that is not active for the owning publisher
- **THEN** the registry rejects the mutation

#### Scenario: Publisher uses Ed25519
- **WHEN** a valid Ed25519 principal first publishes a schema-valid listing
- **THEN** the registry lazily creates or resolves the stable publisher and binds listing ownership without requiring an EVM wallet

### Requirement: Stable publisher-chosen listing identity
Every publication MUST carry a non-empty publisher-chosen `listing_id` inside the signed canonical body. The registry MUST retain that value unchanged as the listing resource identity; a repeated publication by the same publisher MAY update the existing listing, while another publisher MUST NOT claim it. Publisher credential rotation MUST preserve publisher and listing identifiers.

#### Scenario: Publisher republishes a known listing
- **WHEN** the owning publisher publishes a changed schema-valid body with an existing `listing_id`
- **THEN** the registry updates the listing under the same listing and publisher identifiers rather than allocating a replacement

#### Scenario: Another publisher reuses a listing identifier
- **WHEN** a different publisher submits an otherwise valid publication carrying an existing `listing_id`
- **THEN** the registry rejects the ownership conflict

### Requirement: Buyer discovery preserves registry authority identity

Production buyer fan-in MUST deduplicate records by `(registry authority,
listing_id)` and retain the first record's source URL and authority. Equal
listing IDs from independent registry authorities MUST remain separate records;
a publisher-chosen ID alone does not establish cross-authority equivalence.

#### Scenario: Multiple endpoints represent one authority

- **WHEN** two configured endpoints of the same registry authority return the same listing ID
- **THEN** buyer discovery retains one record with the first endpoint's provenance

#### Scenario: Independent authorities return the same listing ID

- **WHEN** two independent registry authorities return the same listing ID
- **THEN** buyer discovery retains both authority-scoped records and their respective provenance

#### Scenario: An endpoint is unavailable during ordinary discovery

- **WHEN** discovery without a resource query or explain request encounters an unreachable configured endpoint
- **THEN** it reports the read failure and retains results from reachable registries

#### Scenario: Query preparation cannot complete

- **WHEN** a resource query or explain request cannot prepare an authenticated query for every configured registry
- **THEN** discovery fails rather than silently selecting a subset of registries

### Requirement: Filter-spec consistency

The registry MUST identify a filter-spec version with an ETag and MUST reject a listing query whose `filter_spec_etag` query parameter is stale with HTTP 412 rather than evaluate it under different filter semantics. The ETag MUST travel as that query parameter, which the request's signature covers, and the registry MUST refuse a listing query carrying an `If-Match` header as malformed, naming the header.

#### Scenario: Cached filter spec is stale

- **WHEN** a client queries listings with a `filter_spec_etag` that does not match the active filter-spec
- **THEN** the registry returns HTTP 412

#### Scenario: A listing query sends the ETag as `If-Match`

- **WHEN** a client queries listings with the filter-spec ETag in an `If-Match` header
- **THEN** the registry refuses the query as malformed, naming `If-Match`, rather than evaluating it unchecked

### Requirement: Body-bound registry authentication

The registry client MUST receive an injected scheme-neutral signer and MUST NOT accept or derive publisher authority from a private-key string or address-only credential. Publication, update, close, publisher-identity rotation, and authenticated discovery MUST use the shared `arkhai.market-request-signature.v3` profile, whose signature binds the body bytes' digest together with the caller role, exact principal, method, query, semantic operation, resource where the operation has one, audience, request ID, origin and signing time before validation, dispatch, or persistence. Behavior-affecting query values MUST travel in the query, which the signature covers.

Every completed authenticated registry response MUST use the shared version 3 response profile to bind the registry authority, status, originating request, signing time, and response body. A client MUST verify that proof and the exact configured registry authority before accepting the result.

#### Scenario: Listing body changes after signing

- **WHEN** any listing payload field changes after the publisher creates its proof
- **THEN** the registry rejects the publication before validation or persistence

#### Scenario: Response comes from an unexpected authority

- **WHEN** a cryptographically valid response is signed by a principal outside the client's configured registry trust set
- **THEN** the client rejects the response

### Requirement: Durable replay reservation

The registry MUST durably reserve `(principal, request_id)` before dispatch. Reuse with different canonical request content MUST be rejected, an exact retry MUST be resolved as its route's declared exact-retry resolution says, and a concurrent retry while the first attempt holds its lease MUST NOT dispatch a second operation ([`adversarial-design.md`, "A retry is the same request"](../../../docs/guidance/engineering/adversarial-design.md#a-retry-is-the-same-request)). On a `RERUN` route an expired unfinished lease MAY be reclaimed by one attempt. Listing publication, update and deletion MUST be declared `RECORDED`: each is an absolute setter or a delete that a later write may supersede, so an exact retry MUST be answered with the recorded outcome and MUST NOT run again.

#### Scenario: Completed publication is retried

- **WHEN** a publisher repeats the exact authenticated publication after losing its acknowledgement, within the retention
- **THEN** the registry answers the publication's recorded outcome under a fresh signed response without running the publication again

#### Scenario: A deletion is retried after the listing was republished

- **WHEN** a publisher deletes a listing and loses the acknowledgement, the listing is published again, and the deletion's exact retry arrives within the retention
- **THEN** the registry answers the deletion's recorded outcome under a fresh signed response, and the republished listing remains

#### Scenario: Request ID is reused with a changed body

- **WHEN** the same principal reuses a request ID for different canonical request content
- **THEN** the registry rejects the request as changed reuse before dispatch

### Requirement: Publisher principal rotation

The registry MUST rotate a stable publisher only from a canonical intent that names the current and replacement principals, `publisher:<publisher_id>` subject, registry authority, nonce, bounded overlap, and expiry and is proven by both principals. The authenticated caller MUST be the active current primary. Applying the same nonce and intent MUST be idempotent: an exact repetition of an applied intent, from the principal it names as current, MUST be answered with the rotation's state before the intent's expiry, the caller's primary status and any active overlap are checked, since those checks govern only applying an intent. Reusing the nonce for another intent, binding an already-owned replacement, or starting a second active overlap MUST fail. The replacement becomes primary, the current principal remains active only for the requested bounded overlap, and only the active replacement primary MAY retire it early; a repeated retirement of an already retired rotation, from that replacement, MUST be answered with the retired rotation whether or not the replacement is still primary. Rotation MUST preserve the publisher and all owned listing identifiers and history.

#### Scenario: Replacement principal lacks its proof

- **WHEN** the current publisher submits a replacement identifier without a valid replacement proof
- **THEN** the registry does not bind or promote the replacement

#### Scenario: Rotation is retried

- **WHEN** the same valid rotation intent is submitted again with its publisher nonce
- **THEN** the registry returns the recorded rotation state without creating another binding

#### Scenario: A rotation is retried after its intent expired

- **WHEN** a publisher's rotation applied, its acknowledgement was lost, and its exact retry arrives after the intent's expiry and after the replacement became primary
- **THEN** the registry answers the applied rotation's state rather than refusing the retry for expiry or primary status, and binds nothing new

#### Scenario: A retirement is retried after a later rotation

- **WHEN** a replacement retired its predecessor, lost the acknowledgement, and rotated again, and the retirement's exact retry arrives
- **THEN** the registry answers the retired rotation rather than refusing the retry because the replacement is no longer primary

### Requirement: Resource query compilation preserves filter-spec authority

A buyer resource-query compiler MUST resolve every field, operator, type, alias, and missing-value rule from the active registry filter specification and MUST compile only declared filters into the registry's query. The compiled request MUST carry the matching filter-spec ETag as its `filter_spec_etag` query parameter and all behavior-affecting values in its query, which the request's signature covers. The compiler MUST NOT add domain fields, reinterpret missing values, or weaken strict filtering.

#### Scenario: Filter specification changes during query construction

- **WHEN** the buyer compiles a resource query under one filter-spec ETag and the registry activates another before execution
- **THEN** the registry rejects the request with HTTP 412 rather than evaluating it under changed semantics

#### Scenario: DSL operator is not declared for a field

- **WHEN** the user applies a range operator to a field whose filter declaration accepts only set membership
- **THEN** the buyer rejects compilation before sending the listing query

### Requirement: Pushdown remains semantic rather than physical

Resource-query explanation MUST identify which canonical predicates are evaluated by the registry and which settlement constraints remain buyer-local. Declaring or compiling a predicate MUST NOT activate database indexing, change the registry HTTP route, or promise a physical execution plan. Any future indexed execution of listing filters MUST remain semantically equivalent under the separate measured activation contract. RFQ search, whose filters are narrowed in the database and decided by the filter evaluator as the buyer compute RFQs capability requires, is not indexed execution of listing filters and needs no measured activation.

#### Scenario: Query uses an unindexed filter

- **WHEN** a valid DSL comparison compiles to a declared filter whose `indexed` marker is absent or behaviorally inert
- **THEN** the registry evaluates it with current filter semantics and explanation makes no indexing claim

#### Scenario: RFQ search is narrowed without activation

- **WHEN** a seller searches RFQs with a filter while no measured activation of listing indexing exists
- **THEN** the registry narrows the search in the database and decides it with the filter evaluator, and listing queries are evaluated as before

### Requirement: Registry self-description is authority-authenticated

A registry MUST publish one strict descriptor containing its public base URL,
display name, operator identity, stable authority name and active principal set,
listing schema identity and version, access posture, account issuers, and write
admission. It MUST
return the descriptor at `/.well-known/arkhai/registry-descriptor.json` as a public
operation: the request carries only its request identity, and the registry answers it
with the shared version 3 signed response bound over that identity.

The authority principal MUST come from the active registry signer, the schema
identity MUST come from the active filter specification, the access posture
MUST come from the active read gate, the account issuers MUST come from
`REGISTRY_ACCOUNT_ISSUERS`, and the write admission MUST come from the active write
gate: `accountIssuers` MUST always be present, listing the issuers the registry
authenticates accounts from, an empty list when it trusts none, and `writeAdmission`
MUST always be present, stating `gated`, apart from the issuers.
Operator-authored public fields MUST remain ordinary configuration. Signer credentials
and read keys MUST NOT enter the descriptor. A bootstrap client, which needs no key of
its own, MUST verify the signed response, bound to its fresh request ID, against the
principal set carried in the validated descriptor before returning it; a client
configured with the registry's principals MUST verify it against them. A bootstrap
client MUST refuse a URL whose scheme is not `https`, with certificate verification,
unless its caller explicitly opts into plain HTTP for local or test use, and MUST
refuse a descriptor whose base URL is not the URL it bootstrapped from.

#### Scenario: Client inspects a public registry

- **WHEN** any client requests the well-known descriptor with a fresh request identity
- **THEN** the registry returns the complete descriptor under a response proof from the principal named in that descriptor, bound to that request identity

#### Scenario: Registry reads require a key

- **WHEN** the registry requires a read key
- **THEN** the descriptor remains readable without that key and declares `key-gated` posture with an acquisition pointer

#### Scenario: Descriptor configuration contradicts access policy

- **WHEN** a key-gated registry has no acquisition pointer or a public registry configures one
- **THEN** startup fails before the registry serves a contradictory descriptor

#### Scenario: Descriptor is used as a trust bootstrap

- **WHEN** a client verifies the signed response against the principal carried in the descriptor
- **THEN** the proof establishes credential possession but does not by itself establish third-party endorsement of the operator or URL

#### Scenario: A replayed descriptor is offered to a bootstrap

- **WHEN** a bootstrap client receives a descriptor whose signed response binds a request ID other than the one it sent
- **THEN** the client rejects the descriptor

#### Scenario: A bootstrap is given a plain-HTTP URL

- **WHEN** a client bootstraps a registry from an `http` URL without opting into plain HTTP
- **THEN** the client refuses before sending any request, naming the scheme

#### Scenario: A descriptor claims another base URL

- **WHEN** a bootstrap client reads a correctly signed descriptor whose base URL differs from the URL it bootstrapped from
- **THEN** the client rejects the descriptor rather than pinning its principal under the claimed URL

#### Scenario: A gated registry trusts an issuer

- **WHEN** the write gate is on and `REGISTRY_ACCOUNT_ISSUERS` names `https://accounts.example.net`
- **THEN** the descriptor carries `accountIssuers` listing that issuer and `writeAdmission` with `gated` true

#### Scenario: A registry trusts no issuer

- **WHEN** the write gate is off and no account issuer is configured
- **THEN** the descriptor carries an empty `accountIssuers` list and `writeAdmission` with `gated` false

### Requirement: The compute schema names its family, not one domain

The compute-family filter specification MUST declare a schema identity naming the
family rather than a single domain within it, since the schema carries bare-metal,
virtual-machine, and container listings alike. Buyer commands declare compatibility
with a schema identity, so changing it is backwards-incompatible and MUST bump the
specification version and the schema version together.

#### Scenario: A buyer declares schema compatibility

- **WHEN** a buyer command declares the compute-family schema identity it understands
- **THEN** it queries only registries declaring that identity
- **AND** a registry serving the retired identity is not queried

### Requirement: The published listing shape is named for the seller's listing

A registry's published listing shape MUST be named `listing_resource`, and the
offering-mode field within it MUST be named `offering_mode`. A registry MUST NOT
accept a second spelling of either, and `offer` MUST NOT name a published shape —
including as a client-side attribute or request field holding that shape, since a
second spelling in a client is the same collision as a second spelling on the wire.
A registry's own responses MUST NOT report a derived tag named for the retired shape
key.

Renaming a required field of the listing shape and its filter is
backwards-incompatible and MUST bump the specification version.

#### Scenario: A listing is published under the retired shape key

- **WHEN** a publisher submits a listing carrying its shape under `offer_resource` or `offer`
- **THEN** the submission is rejected rather than accepted under a second spelling

#### Scenario: A validation response reports the shape it checked

- **WHEN** a publisher dry-runs a listing against the registry's listing shape
- **THEN** the response reports validity and the listing identity without a resource-type tag naming the retired shape key

#### Scenario: A buyer filters on the offering mode

- **WHEN** a buyer filters listings by offering mode
- **THEN** the filter reads `listing_resource.offering_mode`
- **AND** a listing publishing no offering mode is excluded rather than matching

### Requirement: Compute listings publish their capacity backing

A compute listing MUST publish whether an admission authority stands behind it.
The value is part of the compute listing shape rather than an optional annotation,
because a buyer cannot otherwise tell a listing they can reserve capacity against
from one where reservation is a no-op and any number of buyers may settle against
the same supply.

This value describes what the marketplace will do with the listing, not how far a
buyer should trust it. Every field a listing publishes is a seller assertion, and
no requirement in this capability verifies any of them for either kind of
listing.

A registry filter on backing MUST match exactly and MUST exclude a listing that
does not publish the field. A permissive match would return listings a buyer
specifically excluded: a listing predating the field would satisfy a query for
unbacked supply while being backed.

Listings published before this field existed MUST be republished carrying an
explicit capacity-backed value. They are semantically known to be backed and MUST
NOT depend on an absent field to be classified.

Every compute-family domain publishing into the compute listing shape MUST publish
the value its listing binding records. The value belongs to the compute listing
shape; a registry profile with a different schema identity is not required to carry
it.

#### Scenario: A buyer queries for unbacked supply

- **WHEN** a buyer filters for listings with no admission authority behind them
- **THEN** only listings publishing that value are returned

#### Scenario: A listing does not publish backing

- **WHEN** a listing publishes no backing value and a buyer filters on backing
- **THEN** that listing is excluded from the result rather than matching either value

#### Scenario: A listing published before the field existed

- **WHEN** a listing published before backing was part of the compute listing shape is republished
- **THEN** it carries an explicit capacity-backed value under its existing listing identity

#### Scenario: Backed and unbacked listings share one catalogue

- **WHEN** a buyer queries without filtering on backing
- **THEN** both capacity-backed and unbacked listings are returned together, each carrying its published backing value

#### Scenario: A bare-metal listing is published

- **WHEN** a bare-metal storefront publishes a listing into the compute listing shape
- **THEN** the listing carries the backing its listing binding records, backed or
  unbacked, and is returned by an exact filter for that backing alone

### Requirement: The filter grammar can compare exact decimal values

The filter specification MUST support a declared value type whose wire and stored
representation is a decimal-text string and whose comparison domain is finite
exact decimal. Range bounds declared under it MUST be parsed as exact decimals,
resolved listing values MUST be accepted when they are decimal text, and comparison
MUST NOT pass through a binary floating-point representation at any point.

Only finite values are decimal values of this type. A query bound that parses as a
non-number or an infinity MUST be refused as an invalid parameter, never evaluated.
A listing value that does MUST be treated as no value, so `on_missing` decides it:
a listing rebuilt from its legacy carriers was never validated against the full
listing shape, and a malformed stored listing must not be able to fail a query.

The type is domain-neutral: it names no market, field, or unit, and any
specification may declare it for any decimal quantity.

The existing JSON-number value type MUST be left unchanged. Retyping its
comparison domain would alter the meaning of filters that other deployments'
specifications already declare, so exact decimal comparison MUST be a distinct
declared type that a specification opts into.

A registry MUST refuse to load a filter specification declaring a value type it
does not implement, rather than ignoring the declaration. A specification whose
comparison semantics the engine cannot honour MUST NOT be served, because a
silently-ignored type would evaluate every query under semantics the operator did
not declare.

A buyer resource-query compiler MUST render a bound of this type without loss and
MUST resolve its type from the specification like any other.

#### Scenario: A bound compares against a high-precision listing value

- **WHEN** a buyer bounds a query against a decimal-text field and a listing's
  value carries more significant digits than a binary double represents exactly
- **THEN** the comparison is exact and the listing matches or is excluded on its
  true value

#### Scenario: A decimal-text value is compared at the bound

- **WHEN** a listing's decimal-text value equals an inclusive bound exactly
- **THEN** it matches, and it does not match an exclusive bound of the same value

#### Scenario: A query bound is not finite

- **WHEN** a request bounds a decimal-text filter by a non-number or an infinity
- **THEN** the registry refuses the parameter rather than evaluating the query

#### Scenario: A stored listing value is not finite

- **WHEN** a listing's decimal-text value is a non-number or an infinity and a query
  bounds that field
- **THEN** the listing is treated as publishing no value, and the query completes

#### Scenario: A registry is given a specification it cannot honour

- **WHEN** a registry configured with an engine that does not implement a declared
  value type loads that filter specification
- **THEN** it refuses the specification rather than serving queries under
  substituted semantics

#### Scenario: The existing number type is unaffected

- **WHEN** a filter declared under the JSON-number value type is evaluated
- **THEN** its behaviour is unchanged by the presence of the decimal type

### Requirement: A filter may declare co-required filters

A filter declaration MAY name other declared filters that MUST be supplied
alongside it. A query supplying a filter without every filter it co-requires MUST
be refused rather than evaluated, because a constraint missing a dimension it
depends on has no interpretation.

The dependency MUST be one-directional: a co-required filter supplied on its own
remains a valid constraint in its own right.

Both the registry and the buyer resource-query compiler MUST resolve
co-requirements from the active filter specification. Neither may encode a
specific field's dependency in code, consistent with the requirement that every
field, operator, type, alias, and missing-value rule is resolved from the
specification and that no domain field is added. The registry's refusal is
authoritative: a buyer that does not understand co-requirements is still refused.

Specification validation MUST reject a co-requirement naming an undeclared filter,
naming its own declaration, or participating in a cycle. Each is a specification
defect that would otherwise surface as a query that can never be satisfied.

A filter declaring no co-requirement MUST serialize, in the served specification
and in the input to its etag, exactly as it would under an engine without this
capability. The etag signals that the semantics a buyer compiled against have
changed; an engine upgrade that changes no specification's semantics MUST NOT
rotate any specification's etag.

#### Scenario: A co-required filter is missing from a query

- **WHEN** a buyer supplies a filter whose declaration co-requires another and
  omits it
- **THEN** the query is refused rather than evaluated against an unstated dimension

#### Scenario: A co-required filter is supplied alone

- **WHEN** a buyer supplies only a filter that others co-require
- **THEN** the query is evaluated normally as a constraint on that field

#### Scenario: A client bypasses compiler validation

- **WHEN** a request reaches the registry supplying a filter without its
  co-requirements, without having been compiled by the buyer client
- **THEN** the registry refuses it

#### Scenario: A specification declares a cyclic co-requirement

- **WHEN** a filter specification declares co-requirements that form a cycle, name
  an undeclared filter, or name their own declaration
- **THEN** specification validation fails rather than the registry serving it

#### Scenario: A specification declares no co-requirement

- **WHEN** a registry whose engine supports co-requirements loads a specification
  that declares none
- **THEN** the served specification and its etag are identical to those an engine
  without the capability produces

### Requirement: The compute schema carries a listing's asking rate

The compute filter specification MUST describe an optional top-level `pricing` object
holding a listing's listing-level prices: an optional `asking_rate` and an optional
`rate_structure`. `pricing` MUST admit no other property. A settlement option's price
stays with the option it prices, and the capacity description carries no price.

`asking_rate` carries `amount`, `asset`, and `period`, all required when the object is
present. `amount` is exact decimal text; `asset` is an opaque identifier matching
`^[A-Za-z0-9:._-]{1,66}$` — a currency code, a ticker or a `0x` address — requiring no
contract address, token decimals, or chain identity, from version 10 of the compute
specification; `period` is the time unit the amount is quoted per, `hour` in this version.
`rate_structure` maps a family name to a list of entries, each carrying exactly `asset`, a
decimal-text `rate`, and `per`; the specification names no family. A rate-structure
entry's asset and a settlement option's price asset are a settlement mechanism's assets,
such as the scaled code `USD/6`, and MUST admit any non-empty string, so the pattern
binds no mechanism's asset form. A listing retained under an earlier version MUST still
be served; its next publication MUST fit.

The object is declared in the compute specification, which is data the generic registry
serves, and not in registry engine code. The registry validates it wherever it validates
the listing shape: at publication and in the dry run. No registry surface may interpret an
asset beyond comparing it for equality, or interpret a rate structure at all.

A price at its earlier location — `asking_rate` in the capacity description, or a
top-level `rate_structure` — MUST be refused at publication, naming the field and its
place in `pricing`, as the specification refuses its other retired names: stored, it
would match no rate bound and its seller would get no signal.

#### Scenario: A listing is dry-run with a partial asking rate

- **WHEN** a publisher dry-runs a compute listing whose `pricing.asking_rate` omits its
  asset or its period
- **THEN** the dry run reports the listing invalid, naming the asking rate

#### Scenario: A listing misspells a pricing term

- **WHEN** a publisher publishes a compute listing whose `pricing` carries a property the
  specification does not name
- **THEN** publication is refused naming `pricing`, and no listing content changes

#### Scenario: A shape-priced listing publishes its rate structure

- **WHEN** a listing publishes `pricing.rate_structure` beside its asking rate
- **THEN** the registry stores and serves both unchanged and rate filters read only the
  asking rate

#### Scenario: A rate is quoted in an off-chain asset

- **WHEN** a listing publishes an asking rate in an asset that has no contract
  address, decimals, or chain identity
- **THEN** the registry stores and serves the asset identifier opaquely

#### Scenario: An asking-rate asset carries free text

- **WHEN** a seller publishes a listing whose asking-rate asset is `US dollars, negotiable`
- **THEN** the registry refuses it, naming the field

#### Scenario: An asking-rate asset is a token address

- **WHEN** a seller publishes a listing whose asking-rate asset is `0x` followed by 40
  hexadecimal digits
- **THEN** the registry accepts it

#### Scenario: Mechanism assets keep their own form

- **WHEN** a seller publishes a listing whose `pricing.rate_structure` entries and
  settlement option price are in the asset `USD/6`
- **THEN** the registry accepts it and serves both assets unchanged

#### Scenario: A rate is published inside the capacity description

- **WHEN** a publisher publishes a compute listing carrying an asking rate in its
  capacity description
- **THEN** publication is refused naming `listing_resource.asking_rate` and
  `pricing.asking_rate`, and no listing content changes

#### Scenario: A rate structure is published at the top level

- **WHEN** a publisher publishes a compute listing carrying `rate_structure` beside
  `pricing` rather than inside it
- **THEN** publication is refused naming `rate_structure` and
  `pricing.rate_structure`, and no listing content changes

### Requirement: Rate filters match the period and asset rather than normalizing across them

The compute filter specification MUST declare exact, fail-on-missing filters over
the asking rate's amount, asset, and period. The amount filters MUST use the exact
decimal comparison type and MUST co-require the asset and period filters, so the
refusal below is declared in the specification rather than encoded in the registry
or the buyer client.

A rate-bounded query MUST name the asset and the period it asks about, and MUST be
refused rather than evaluated when either is absent: a bare bound states neither
what is being counted nor per what.

A listing quoting a different period MUST be excluded rather than converted,
because a period signals the commitment a seller expects: a buyer shopping hourly
is not asking for supply quoted monthly.

A listing quoting a different asset MUST likewise be excluded rather than
converted. Converting between assets requires an external exchange rate that moves
continuously, which would make one query's result depend on when it ran and would
make the registry an authority on relative asset value.

A listing publishing no rate MUST be excluded from a rate-bounded query rather than
matching it, consistent with every other filter over the published listing shape. An
unstated rate has not been shown to satisfy a stated bound.

The upper bound's query name MUST be the bare `asking_rate`, and the lower bound's
`asking_rate_min`, following the bound-naming rule below: a buyer searches a price
from above.

#### Scenario: A buyer bounds a query by rate

- **WHEN** a buyer queries for listings at or below a rate in a named asset and period
- **THEN** only listings quoting that asset and period and satisfying the bound are returned

#### Scenario: A rate bound names no asset or no period

- **WHEN** a buyer submits a rate bound without an asset, or without a period
- **THEN** the query is refused rather than evaluated against an unstated dimension

#### Scenario: A listing quotes a different period

- **WHEN** a listing quotes its rate in a period the query did not name
- **THEN** it is excluded rather than converted into the queried period

#### Scenario: A listing quotes a different asset

- **WHEN** a listing quotes its rate in an asset the query did not name
- **THEN** it is excluded rather than converted into the queried asset

#### Scenario: A listing publishes no rate

- **WHEN** a buyer bounds a query by rate and a listing publishes none
- **THEN** that listing is excluded from the result

#### Scenario: A rate bound compares exactly

- **WHEN** a listing's asking amount carries more significant digits than a binary
  double represents exactly and a buyer bounds a query near it
- **THEN** the listing is matched or excluded on its exact value

### Requirement: A bound filter's bare query name is the bound a buyer searches by

When a filter specification declares a bound over a field, the field's bare query
name MUST name the bound a buyer searching that field would mean by default, and
any other bound over the same field MUST carry a suffixed name. For a field where
more is at least as good for the buyer, such as a capacity dimension, that is the
lower bound; for a field where less is better, such as a price, it is the upper
bound.

This is a rule for filter authors choosing query names, not a behaviour the engine
enforces: each declaration states which bound it carries, so evaluation never
depends on the name. It exists so a buyer reading the vocabulary can predict what
a bare name means from what the field measures, and so the first field where more
is not better does not have to be reasoned about afresh.

#### Scenario: A capacity field declares a lower bound

- **WHEN** a specification declares a lower bound over a capacity field
- **THEN** the bound carries the field's bare query name

#### Scenario: A price field declares both bounds

- **WHEN** a specification declares an upper and a lower bound over a price
- **THEN** the upper bound carries the field's bare query name and the lower bound a
  suffixed one

### Requirement: The compute listing shape does not require GPU fields

The compute filter specification's `listing_resource` MUST require `region` and MUST NOT
require `gpu_model` or `gpu_count`, so a listing whose shape states no GPUs is valid. Its
GPU filters MUST keep failing on a missing value, so a listing stating no GPU is excluded
from every query bounding a GPU field and appears in queries that bound none. Removing a
required field of the listing shape is backwards-incompatible and MUST bump the
specification version; the schema identity and its version are unchanged.

#### Scenario: A listing without GPUs is validated

- **WHEN** a publisher dry-runs a compute listing whose `listing_resource` carries `region`,
  `vcpu_count`, and `ram_gb` and no GPU field
- **THEN** the response reports it valid

#### Scenario: A buyer bounds a GPU field

- **WHEN** a buyer queries with `gpu_count>=1` or `gpu_model=H100`
- **THEN** a listing stating no GPU is not returned

#### Scenario: A buyer bounds only CPU and memory

- **WHEN** a buyer queries with `vcpu_count>=16`
- **THEN** a listing stating no GPU and sixteen or more vCPUs is returned, beside GPU
  listings that state as many vCPUs

### Requirement: A registry may recommend dispute authorities

A registry's descriptor MAY list recommended dispute authorities in preference order, each with its `interface`, `origin`, `account`, `record_key`, `params` and a copy of its advertisement, and optionally the `rule_system`, `dispute_window_seconds` and `case_hold_max_seconds` a role's own entry may state. The registry MUST validate a recommendation as a role's configuration validates its own entry, refusing a malformed one when its configuration loads, and MUST serve only the optional keys its operator stated. The list MUST be operator-authored configuration, like the display name, and MUST NOT be built into registry code. A descriptor without the list MUST remain valid.

#### Scenario: An operator recommends an authority

- **WHEN** a registry operator configures one recommended dispute authority
- **THEN** the signed descriptor lists it with its identity and advertisement

#### Scenario: A registry recommends none

- **WHEN** a registry operator configures no recommended authority
- **THEN** the descriptor omits the list and stays valid

#### Scenario: A recommendation names a rule system

- **WHEN** a registry operator configures a recommended authority with a `rule_system` and a dispute window
- **THEN** the signed descriptor carries both on that authority, and a storefront relying on the recommendation publishes options naming that rule system, with that window where its clause states none

#### Scenario: A recommendation states none of the optional keys

- **WHEN** a recommended authority states no `rule_system`, `dispute_window_seconds` or `case_hold_max_seconds`
- **THEN** the descriptor omits the keys, and it carries no null in their place

### Requirement: Accepted listing content is retained

The registry MUST store and serve the complete schema-admitted publication document,
including unknown admitted properties and explicit nulls. Republication MUST replace
commercial content whole under the same listing and publisher identities. Omitted
terms MUST disappear. Registry-owned metadata names MUST be refused at publication
with an error naming each collision, never silently overwritten.

#### Scenario: A publisher sends an admitted top-level term

- **WHEN** a publisher publishes a schema-valid listing with an additional top-level term
- **THEN** detail and search reads return that term unchanged and filters evaluate it

#### Scenario: A seller withdraws a term by republication

- **WHEN** the owner republishes a complete listing omitting a previous commercial term
- **THEN** reads no longer contain that term and no per-field merge restores it
- **AND** listing identity, publisher identity and creation time remain unchanged

#### Scenario: A seller submits registry-owned metadata

- **WHEN** a publication carries publisher_id, publisher_principals, created_at,
  updated_at, publisher_publication or publisher_updates
- **THEN** publication is refused naming the reserved fields

### Requirement: Legacy listing reads do not invent seller evidence

A row without a publication document MUST remain readable by synthesizing its
existing carriers. Its publication evidence MUST be null until a successful
republication stores the complete document and seller proof atomically. Lost
fields and signatures MUST NOT be fabricated or attributed to the seller.

#### Scenario: A listing predates retained documents

- **WHEN** a buyer reads or filters a legacy listing
- **THEN** the registry serves its existing carriers and explicitly absent publication proof
- **AND** a subsequent valid republication establishes the document and proof together

#### Scenario: A legacy listing is bounded by asking rate

- **WHEN** a buyer bounds a compute query by asking rate and a legacy listing's carriers
  held a rate inside its capacity description
- **THEN** the rebuilt listing carries no `pricing` and is excluded from the bound
- **AND** it matches again once its seller republishes the rate in `pricing`

### Requirement: Seller publication evidence is independently verifiable

The registry MUST retain and return, as a listing's `publication`, the exact publication HTTP body bytes as base64 and the record of the seller's signed request, carrying every value its signature covers, its seller proof included. Its ordinary response signature MUST cover that evidence. Mutable lifecycle/oracle updates MUST retain distinct seller evidence, returned as `updates`, mapping each changed field to its update's body and request record, and MUST NOT rewrite the publication proof. The evidence MUST let a consumer verify the seller's body, context and identity rather than treating the registry's signature as the seller's commitment: the registry attests what it served and which keys belong to the publisher; the seller's proof attests the terms ([`adversarial-design.md`, "An authority speaks for its own records and nothing else"](../../../docs/guidance/engineering/adversarial-design.md#an-authority-speaks-for-its-own-records-and-nothing-else); [`adversarial-design.md`, "Evidence is kept as the exact bytes received, apart from current state"](../../../docs/guidance/engineering/adversarial-design.md#evidence-is-kept-as-the-exact-bytes-received-apart-from-current-state)). Evidence the registry retained under version 2 MUST be returned as it was retained, its record the version 2 request envelope, and MUST remain verifiable. Because the read lays this evidence over the seller's published document, the registry MUST refuse by name, as reserved registry metadata, a publication carrying `publication`, `updates`, `publisher_publication` or `publisher_updates`.

#### Scenario: A consumer verifies a listing's commercial term

- **WHEN** a consumer decodes `publication.body_base64` and verifies its request record with the listing's publisher principals
- **THEN** the body digest and seller signature bind the listing's published terms
- **AND** historical verification is distinct from live request freshness and publisher trust

#### Scenario: A seller publishes a term named like the evidence

- **WHEN** a seller's publication carries a field named `updates` or `publication`
- **THEN** the registry refuses it as reserved registry metadata, naming the field, rather than accepting it and overwriting it with evidence on read

#### Scenario: A listing published before the cutover is read

- **WHEN** a consumer reads a listing whose publication the registry retained under version 2
- **THEN** its `publication` record is the version 2 request envelope, which the consumer verifies by its protocol

#### Scenario: A seller changes status or oracle after publication

- **WHEN** an authorized seller updates a supported lifecycle/oracle field
- **THEN** reads retain the original publication proof and, under `updates`, the latest signed update for each changed field
- **AND** unsupported update keys are refused by name rather than discarded

### Requirement: Registry time is configured and set on its administrator surface

The registry MUST install its process time source from `TIME_SOURCE`, `"wall"` by default or `"injected"`. Under injected time it MUST serve `POST /admin/time` behind its administrator bearer key, `REGISTRY_ADMIN_API_KEY`, as its other `/admin` routes are, taking `{"now": <Unix seconds>}`, answering `{"source": "injected", "now": <Unix seconds>}`, refusing an earlier instant with `409 time_moves_forward` and an invalid body with `422 invalid_time`. It MUST serve `GET /admin/status` behind the same key, carrying the time section, in either mode. Publisher authentication and listing decisions MUST read the process time source. The registry client MUST offer the setting call and the status read, sending the administrator key.

#### Scenario: A storefront publishes after an advance

- **WHEN** the lane sets the registry and a storefront to the same instant, 1800 s past their previous one, and the storefront publishes
- **THEN** the registry accepts the publication's signed timestamp

#### Scenario: The time is set without the administrator key

- **WHEN** a request to `POST /admin/time` carries no bearer key or a wrong one
- **THEN** it is refused `401` and the registry's time is unchanged

### Requirement: Registry writes are admitted by a fixed rule over write keys and authenticated accounts

The registry MUST admit every signed write by one rule, `admit_write`, with no admission mode, and each write route MUST declare whether it grants to accounts; listing publication, update and deletion and publisher rotation and retirement MUST NOT grant to accounts. When `REGISTRY_REQUIRE_WRITE_API_KEY` is false, every signed write MUST be admitted as open, whatever key or account it presents. When it is true: a write presenting a valid write-scoped key MUST be admitted by that key, whether or not it carries an authenticated account; a write presenting an invalid or revoked key, a revoked key of any scope included, MUST be refused with a signed 401, and one presenting a valid key without `write` scope with a signed 403, even where an authenticated account would have granted it; a write presenting no key MUST be admitted by its authenticated account on a route that grants to accounts; and any other write MUST be refused with a signed 403 whose body code is `admission_required` and whose `accepts` lists what the route grants on — `["write_key"]` on a route that does not grant to accounts, `["write_key", "account"]` on one that does. An authenticated account is the one `marketplace-identity`'s "Every authority authenticates the signer's account in its admission core" adds to the admitted request; the rule MUST NOT verify a certificate itself. The rule MUST return what granted the write — `open`, `write_key` or `account` — the key that granted it, by its id and name alone, on a `write_key` grant, and the authenticated account, if any, whatever granted the write, and the registry MUST store nothing per account.

#### Scenario: An open registry admits a signed write

- **WHEN** the write gate is off and a signed write arrives with no key and no account
- **THEN** the registry admits it as open

#### Scenario: A gated route that grants to accounts admits an account

- **WHEN** the write gate is on and a write on a route that grants to accounts carries an authenticated account and no key
- **THEN** the registry admits it, and the rule returns `account` with the account's issuer and subject

#### Scenario: A listing write carries an account and no key

- **WHEN** the write gate is on and a listing publication carries an authenticated account and no write key
- **THEN** the registry refuses it with a signed 403 `admission_required` whose `accepts` is `["write_key"]`, and publishes nothing

#### Scenario: A gated write presents no grant

- **WHEN** the write gate is on and a write on a route that grants to accounts carries neither a key nor an account
- **THEN** the registry refuses it with a signed 403 `admission_required` whose `accepts` is `["write_key", "account"]`

#### Scenario: A revoked key is sent beside an account

- **WHEN** the write gate is on and a write on a route that grants to accounts carries a revoked key and an authenticated account
- **THEN** the registry refuses it with a signed 401 naming the key, and does not fall back to the account

#### Scenario: A key and an account are both valid

- **WHEN** the write gate is on and a write carries a valid write-scoped key and an authenticated account
- **THEN** the registry admits it by the key, and the rule returns `write_key` with the key's id and name and the account

### Requirement: A registry pins the keys of the account issuers it trusts

The registry MUST read `REGISTRY_ACCOUNT_ISSUERS` as a JSON list of entries, each naming an `issuer` whose URL scheme is `https`, the `audience` its certificates carry, its Ed25519 public `keys` as JWKs each with a `kid`, and an optional integer `max_lifetime_seconds` of at least 2100 — the 30-minute issuance plus 300 seconds for an issuer whose clock runs ahead — 3600 when absent, and MUST pass them to its admission core as its account issuers. It MUST verify certificates only against those configured keys, never against keys fetched from the issuer, and MUST treat the list as public configuration carried in its profile and chart values, never in a Secret. Startup MUST refuse, naming the entry, a malformed entry, a duplicate issuer, an issuer whose scheme is not `https`, a key that is not Ed25519, a repeated `kid` within an entry, and a lifetime that is not an integer of at least 2100.

#### Scenario: An issuer rotates its key by overlap

- **WHEN** an operator lists an issuer's current and next keys and the issuer begins signing with the next
- **THEN** certificates signed with either key verify until the operator removes the old one

#### Scenario: An issuer is configured over plain HTTP

- **WHEN** `REGISTRY_ACCOUNT_ISSUERS` names an issuer `http://accounts.example.net`
- **THEN** the registry refuses to start, naming that entry

#### Scenario: An issuer's lifetime bound is below the minimum

- **WHEN** `REGISTRY_ACCOUNT_ISSUERS` names an issuer with `max_lifetime_seconds` 2099
- **THEN** the registry refuses to start, naming that entry

#### Scenario: A fresh certificate verifies at the minimum bound

- **WHEN** an issuer's `max_lifetime_seconds` is 2100 and its clock runs 300 seconds ahead of the registry's, and a request carries a 30-minute certificate it has just issued
- **THEN** the registry's admission core accepts the certificate

#### Scenario: An issuer serves a new key the registry does not list

- **WHEN** a certificate is signed by a key its issuer publishes but the registry's configuration does not list
- **THEN** the registry refuses the certificate

### Requirement: Listings can be searched by a minimum SLA

The compute filter specification at version 10 MUST declare `sla_min`, a range filter whose bound is the lowest `sla` a buyer accepts, beside the exact `sla` filter.

#### Scenario: A buyer searches by minimum SLA

- **WHEN** a buyer searches listings with `sla_min=99.5`
- **THEN** the results are listings whose `sla` is at least 99.5

### Requirement: The filter grammar compares UTC instants

The filter grammar MUST support the value type `utc_instant`, whose values are UTC instant strings compared as parsed instants. A query bound that does not parse MUST be refused as an invalid parameter; a stored value that does not parse MUST be treated as no value, so `on_missing` decides it.

#### Scenario: A malformed instant in a query

- **WHEN** a query bounds a `utc_instant` filter by `next tuesday`
- **THEN** the registry refuses it as an invalid parameter

#### Scenario: Instants compare as instants

- **WHEN** a `utc_instant` filter's lower bound is `2027-01-15T00:00:00Z` and a document's value is `2027-01-15T01:00:00+00:00`
- **THEN** the document passes the filter

### Requirement: The filter grammar matches regions by containment

The filter grammar MUST support the value type `region`, admitting only `in`. Each value MUST be an ISO 3166-1 alpha-2 country, a UN M49 area, or an opaque region token: any other trimmed text of 1 to 64 characters with no control character. A query value MUST match a document region it equals, contains, or is contained by, under the registry's packaged code tables; an opaque region token MUST match only a region exactly equal to it.

#### Scenario: A country query

- **WHEN** a query asks `region=DE` and documents state `DE`, `150`, `001` and `FR`
- **THEN** the first three match and `FR` does not

#### Scenario: An opaque region token

- **WHEN** a query asks `region=eu-central-1` and documents state `DE` and `eu-central-1`
- **THEN** only the document stating `eu-central-1` matches

### Requirement: The query compiler carries the new value types

A buyer resource-query compiler MUST compile a `utc_instant` filter's bounds as UTC instant strings, refusing one that does not parse, and a `region` filter's values as `in`, refusing one without a region's form, without expanding containment.

#### Scenario: A region named in words

- **WHEN** a user applies `region=Northern Virginia` to a `region` filter
- **THEN** the compiler sends it unchanged as an `in` value, an opaque region token

#### Scenario: A region with a control character

- **WHEN** a user applies a `region` value containing a tab
- **THEN** the compiler refuses it before sending the query

### Requirement: The descriptor states whether the registry offers RFQs

The registry descriptor MUST always carry `rfqs`. With RFQs off it MUST be `{"offered": false}`; with RFQs on it MUST carry `offered` true and `retention`, introduction custody's disclosure value of the registry's introduction retention. The strict descriptor model MUST carry the field.

#### Scenario: RFQs are on

- **WHEN** a client reads the descriptor of a registry with RFQs on and a 30-day introduction retention
- **THEN** `rfqs` carries `offered` true and `retention` with `window_seconds` 2592000

#### Scenario: RFQs are off

- **WHEN** a client reads the descriptor of a registry with RFQs off
- **THEN** `rfqs` is `{"offered": false}`

### Requirement: Registry writes are attributed to their grant in the registry's logs

For every signed write `admit_write` judges, the registry MUST write one line to its logger `core_registry.writes` once the route has answered: `[WRITE]` and one JSON object carrying `event`, `reason`, `operation`, `resource`, `status`, `principal`, `request_id`, `exact_retry`, `granted_by`, `key` and `account`, each `null` where it does not apply. An admitted write MUST log `admitted` at INFO with its grant, `key` naming a granting write key's id and name only. A line's `account` MUST name the authenticated account's issuer and subject whenever there is one, whatever the judgement. A refused write MUST log `refused` with its reason — `unknown_key`, `revoked_key` or `read_scoped_key` at WARNING, a revoked or read-scoped key named by id and name, or `no_grant` at INFO — and its answer MUST be unchanged. `event` MUST record the rule's judgement, not whether the write was stored: `status` MUST be the status the route answered, a 500 where the route raised, and a route MUST NOT refuse with a 4xx after its write is committed, so a 2xx line is a write that took effect, now or, on a route that answers a write already applied as applied — publisher rotation by its nonce, retirement, a response's selection and an introduction's end — before, its `key` the key presented with the request and not necessarily the key that applied it, a 4xx line, or the 503 a publisher rotation answers while the registry's authority is unset, a write refused before writing, and a 500 line a write whose outcome is unknown. `resource` MUST be the resource the request binds; for a publication, its body's `listing_id` when that is a non-empty string, reported before the rule judges it, so a refused publication names it too; for a creation, the RFQ it created, reported before its commit; and `null` otherwise. A line MUST NOT carry a key's secret or hash. A write answered from its recorded outcome MUST write no line, and an exact retry a re-run route serves MUST log `exact_retry` true. Seeding the bootstrap key MUST log the key's id and name.

#### Scenario: A write key publishes a listing

- **WHEN** the write gate is on and a listing publication presenting a valid write-scoped key is published
- **THEN** the registry logs one INFO line, `admitted` and `write_key`, naming the key's id and name, the signing principal, the request id, the body's listing id as `resource` and status 201, and the line carries neither the key's secret nor its hash

#### Scenario: A key-admitted write is refused by its route

- **WHEN** the write gate is on and a valid write-scoped key admits an update of a listing another publisher owns
- **THEN** the registry answers 403 and logs one line, `admitted` with status 403, naming the key

#### Scenario: An admitted write whose route fails is logged as unknown

- **WHEN** a write is admitted and its route raises after admission
- **THEN** the registry answers the signed 500 and logs one line, `admitted` with status 500

#### Scenario: A refused publication names its listing

- **WHEN** the write gate is on and a listing publication whose body names listing L presents a revoked key
- **THEN** its `refused` line's `resource` is L

#### Scenario: An open registry ignores a presented key

- **WHEN** the write gate is off and a signed write presenting a key is admitted
- **THEN** its line's `granted_by` is `open` and its `key` is `null`

#### Scenario: An account closes an RFQ

- **WHEN** the write gate is on and an RFQ close carrying no key is granted to its authenticated account
- **THEN** its line's `granted_by` is `account`, its `account` names the account's issuer and subject, and its `key` is `null`

#### Scenario: An RFQ creation names the RFQ it created

- **WHEN** an RFQ creation is admitted and creates its RFQ
- **THEN** its line's `resource` is the created RFQ's id

#### Scenario: A revoked key is presented

- **WHEN** the write gate is on and a write presents a key that has been revoked
- **THEN** the registry answers the signed 401 `"Invalid or revoked API key"` an unknown key receives, and logs one WARNING line, `refused` with `revoked_key`, naming the key's id and name and the principal that signed

#### Scenario: An unknown key is presented

- **WHEN** the write gate is on and a write presents a key matching no stored key
- **THEN** the registry answers the signed 401, and logs a WARNING line with `unknown_key` and a `null` key

#### Scenario: A read-scoped key is presented

- **WHEN** the write gate is on and a write presents a valid read-scoped key
- **THEN** the registry answers the signed 403, and logs a WARNING line with `read_scoped_key` naming the key's id and name

#### Scenario: A gated write presents no grant

- **WHEN** the write gate is on and a listing publication presents neither a key nor an account
- **THEN** the registry answers `admission_required`, and logs an INFO line with `no_grant`

#### Scenario: A recorded retry writes no line

- **WHEN** an exact retry of a completed listing publication is answered from its recorded outcome
- **THEN** the registry writes no `[WRITE]` line for the retry

#### Scenario: A re-run retry is marked

- **WHEN** an exact retry of a publisher rotation runs again
- **THEN** its line's `exact_retry` is `true`

#### Scenario: A retry answered as applied names the key it presented

- **WHEN** the write gate is on, a publisher rotation applied with one write key is retried exactly with another
- **THEN** the retry's line is `admitted` with status 200 and `exact_retry` true, naming the second key, and no second rotation is stored

#### Scenario: The bootstrap key is seeded

- **WHEN** the registry starts with `REGISTRY_BOOTSTRAP_API_KEY` set and an empty key table
- **THEN** it logs the seeded key's id and name

### Requirement: Administrator keys are issued, listed and revoked behind the administrator key

The registry MUST serve its key routes only to a request carrying `Authorization: Bearer` with its administrator key, `REGISTRY_ADMIN_API_KEY`, as its other `/admin` routes are, refusing any other with `401` and changing nothing, and answering them unsigned; a request whose body is read as JSON, sent with a JSON content type or with none, and does not parse is refused `422` before the key is checked, the framework parsing such a body ahead of its dependencies, and changes nothing. `POST /admin/api-keys` MUST mint a key from `{"name", "scope"}`, `scope` `read` or `write` and `read` when absent, and answer `201` with the key's id, name, scope, creation time and its secret, `key`. A key's secret MUST be returned only in the answer to the request that minted it, and the registry MUST store only its SHA-256 hash, never the secret. `GET /admin/api-keys` MUST list every key, revoked ones included, by id, name, scope, creation and revocation time, never its secret or hash. `DELETE /admin/api-keys/{key_id}` MUST revoke exactly that key by setting its revocation time only while it has none, in one conditional write in a transaction of its own — on SQLite a bounded `BEGIN IMMEDIATE` on the issuance route's connections over the registry's database, never a connection another session shares — keeping the row, and answer `204` with no body, so that concurrent and repeated revocations of a key answer `204` and keep its first revocation time; it MUST answer `404` for an unknown id. A revocation whose wait for that lock, or for a connection of those the route holds of its own, exceeds its bound MUST roll back only its own transaction, change no row, and be answered `503` with code `revocation_busy` and `Retry-After`, an uncertain outcome its caller resolves by repeating the same revocation. A revocation carrying `Expected-Registry-Authority` that differs from the registry's own authority principal MUST be refused `412` with code `authority_mismatch` and `registry_authority` before any database work, revoking nothing; one without the header MUST be answered as above. Minting MUST log the key's id and name, and only the revocation that set a key's revocation time MUST log its id and name, never a secret or hash.

#### Scenario: A key is minted manually

- **WHEN** an operator posts `{"name": "ops-laptop"}` to `POST /admin/api-keys` with the administrator key
- **THEN** the registry answers `201` with a read-scoped key and its secret, stores only the secret's hash, and no later answer carries that secret

#### Scenario: A key is revoked by its id

- **WHEN** an operator deletes `/admin/api-keys/{key_id}` for a key that exists, and then again
- **THEN** both answer `204`, the key keeps its first revocation time, and the list shows it revoked

#### Scenario: Two revocations of one key overlap

- **WHEN** two requests delete `/admin/api-keys/{key_id}` for one unrevoked key, the second arriving while the first has written and not committed, or a revocation whose answer was lost is repeated
- **THEN** each answers `204`, the key's revocation time is the first one written, every later read shows that time, and one revocation is logged, on SQLite through the registry's served engine and session wiring and on PostgreSQL

#### Scenario: A first revocation rolls back

- **WHEN** a revocation waits while another of the same key has written and not committed, and the first rolls back
- **THEN** the waiting revocation sets the key's revocation time, logs the one revocation line and answers `204`

#### Scenario: A revocation's lock wait expires

- **WHEN** a revocation waits beyond its bound for the lock another revocation of the same key holds
- **THEN** it is answered `503` `revocation_busy`, changes no row, and a repeat after the first commits answers `204` with the first revocation time kept

#### Scenario: A key route is called without the administrator key

- **WHEN** a request to any key route carries no bearer key or a wrong one
- **THEN** it is refused `401` and no key is minted, revoked, issued or withdrawn

#### Scenario: A key route is called with a JSON body that does not parse

- **WHEN** a request to a key route that takes a JSON body carries, with a JSON content type or with none, a body that does not parse as JSON, with or without the administrator key
- **THEN** it is refused `422` and nothing is minted, revoked, issued or withdrawn

### Requirement: A key issuance is recovered by its issuance id without a second key

The registry MUST serve `PUT /admin/api-keys/issuances/{issuance_id}` behind the administrator key, taking `{"name", "scope"}` with `scope` required, `read` or `write`, `name` of 1 to 128 characters after its surrounding whitespace is stripped, and no other field. An issuance id MUST match `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$` and MUST be compared exactly; a request whose issuance id or body is not admitted, or which carries no `Expected-Registry-Authority` header, MUST be refused `422` before any database work. An id holding an encoded `/` (`%2F`) names a path no route serves, and is answered `404` with nothing changed. A request whose `Expected-Registry-Authority` differs from the registry's own authority principal MUST be refused `412` with code `authority_mismatch` and `registry_authority` after it is admitted and before any database work, minting and reading nothing; no other form of the header MUST proceed. A request whose issuance id has no record MUST mint one key, persisting the key and its issuance record in one transaction, and answer `201` with `registry_authority`, `issuance_id`, the key's `id`, `name`, `scope`, `created_at` and `revoked_at`, and its secret, `key`. A request whose issuance id minted a key whose name and scope equal its normalized input MUST be answered `200` with that key's receipt — the same fields without `key`, its current `revoked_at` included — whatever has happened to the key since, its revocation and the issuance's withdrawal included; one whose input differs MUST be answered `409` with code `issuance_conflict`; and one whose issuance id was withdrawn with no key MUST be answered `409` with code `issuance_withdrawn`; none of these MUST mint or change anything. The `201`, the `200` receipt and the `412` refusal MUST carry `registry_authority`, the authority principal the registry's signed descriptor names, derived from the same configured signer; the `401`, `409`, `422` and `503` answers MUST NOT carry it, keeping their shapes. Concurrent requests under one issuance id MUST serialize on that id through the database's own lock — on SQLite a bounded `BEGIN IMMEDIATE` on connections of the route's own over the registry's database, never a connection another session shares — so at most one key is ever minted under it and each other request waits and is answered from the committed record as above, never refused for being in flight. A request whose wait for that lock, or for one of those connections, exceeds its bound MUST roll back only its own transaction and be answered `503` with code `issuance_busy` and `Retry-After`, an uncertain outcome its caller resolves only by repeating it under the same issuance id. A request whose issuance id or body is not admitted MUST be refused `422` before a repeat is recognised, and a repeat MUST be recognised before a conflict is judged. An issuance id MUST stay bound to what it recorded for the life of the registry's records. The issuance record MUST hold no key secret or hash and no copy of the request. The route MUST NOT answer `404` itself. The registry MUST log, never a secret or hash, `[API_KEY] minted key id=… name=… scope=… issuance=…` for a mint, `[API_KEY] issuance repeated issuance=… key id=…` for a receipt, and `[API_KEY] issuance refused issuance=… reason=conflict`, `reason=withdrawn` or `reason=busy` for a refusal.

#### Scenario: An issuance mints once

- **WHEN** a caller puts `{"name": "storefront-a", "scope": "write"}` under issuance id `case-first-01`
- **THEN** the registry answers `201` with a write-scoped key, its id and its secret, and stores one key and one issuance record

#### Scenario: A lost reply is recovered without the secret

- **WHEN** the `201` of an issuance is lost and the caller repeats the same request under the same issuance id
- **THEN** the registry answers `200` with the receipt of the key the first request minted, with no `key` field, and no second key exists

#### Scenario: Concurrent requests resolve to one key

- **WHEN** two requests under one issuance id with the same input reach the registry while the first has inserted and not committed
- **THEN** exactly one key is minted, one request is answered `201` with its secret and the other `200` with its receipt, on SQLite and on PostgreSQL

#### Scenario: A lock wait expires

- **WHEN** an issuance request waits for the lock of an issuance in flight under the same id beyond its bound
- **THEN** it is answered `503` `issuance_busy` and mints nothing, and an exact repeat after the first commits is answered from the one key minted

#### Scenario: An issuance answer names its registry

- **WHEN** two registries of distinct authorities each answer an issuance
- **THEN** each answer's `registry_authority` is the authority principal that registry's signed descriptor names

#### Scenario: A request meant for another registry is refused before effect

- **WHEN** two registries of distinct authorities each hold key 42, and an issuance, a withdrawal and a revocation of key 42 reach one of them stating the other's authority in `Expected-Registry-Authority`
- **THEN** each is refused `412` `authority_mismatch` naming the answering registry's own authority, and no key is minted, no issuance withdrawn and no key revoked

#### Scenario: A repeat after revocation reports it

- **WHEN** the key an issuance minted has been revoked through `DELETE /admin/api-keys/{key_id}` and the issuance is repeated
- **THEN** the registry answers `200` with the receipt carrying the key's `revoked_at`, and mints nothing

#### Scenario: Other input under an issuance id is refused

- **WHEN** a caller repeats an issuance id with a scope or name other than the one it minted
- **THEN** the registry answers `409` `issuance_conflict` and writes nothing

#### Scenario: An issuance request omits its scope

- **WHEN** a caller puts `{"name": "storefront-a"}` under an issuance id
- **THEN** the registry answers `422` and writes nothing

#### Scenario: A repeat after a restart

- **WHEN** the registry restarts between an issuance and its repeat
- **THEN** the repeat is answered `200` with the receipt of the original key

### Requirement: An issuance id is withdrawn without minting

The registry MUST serve `DELETE /admin/api-keys/issuances/{issuance_id}` behind the administrator key, admitting the issuance id and refusing a missing or mismatched `Expected-Registry-Authority` as the issuance route does. It MUST NOT mint and MUST NOT revoke. It MUST serialize against an issuance under the same id as the issuance route does, and a wait beyond its bound, for that lock or for one of the issuance route's connections, MUST be answered `503` `issuance_busy`. Where the id minted a key, it MUST record the withdrawal's time once and answer `200` with `registry_authority`, `issuance_id`, `withdrawn_at` and `key`, the key's exact original id, name, scope and creation time with its current `revoked_at`, leaving the key as it is. Where the id has no record, it MUST record the id withdrawn with no key and answer `200` with `registry_authority`, `issuance_id`, `withdrawn_at` and `key` null, and every later issuance request under that id MUST be refused `409` `issuance_withdrawn`. A repeated withdrawal MUST answer the same record. The route MUST NOT answer `404` itself. The registry MUST log `[API_KEY] issuance withdrawn issuance=… key id=…`, or `key none`, never a secret or hash.

#### Scenario: A withdrawal closes an id with no key

- **WHEN** a caller withdraws an issuance id nothing was minted under, and an issuance request under that id arrives afterwards
- **THEN** the withdrawal answers `200` with `key` null, and the later request is refused `409` `issuance_withdrawn` and mints nothing

#### Scenario: A withdrawal reports a key an earlier issuance minted

- **WHEN** a caller withdraws an issuance id that minted a key
- **THEN** the registry answers `200` with that key's original metadata, the key stays usable until revoked through `DELETE /admin/api-keys/{key_id}`, and a repeat of the original issuance is answered `200` with its receipt

#### Scenario: Two first withdrawals overlap

- **WHEN** two withdrawals of an issuance id that minted a key overlap, the second arriving while the first has written and not committed
- **THEN** both answer `200` with the first withdrawal's `withdrawn_at`, a later repeat answers it too, and the key is left as it is, on SQLite and on PostgreSQL

#### Scenario: A withdrawal races an issuance in flight

- **WHEN** a withdrawal arrives while an issuance under the same id has inserted and not committed
- **THEN** the withdrawal waits for it and answers with the key it minted

#### Scenario: An issuance races a withdrawal in flight

- **WHEN** an issuance request arrives while a withdrawal of the same id with no key has inserted and not committed
- **THEN** the issuance is refused `409` `issuance_withdrawn` and no key is minted

### Requirement: The key issuance contract is recorded in versioned artifacts

The registry's specification, which [service-api-contracts](../service-api-contracts/spec.md) governs, MUST state for the recovery operations — the issuance route, the withdrawal route and `DELETE /admin/api-keys/{key_id}` — each operation's bearer authorization, its `Expected-Registry-Authority` header, and every answer with its schema, the `401`, `409`, `412`, `422` and `503` refusals and the revocation's bodyless `204` and its `404` included, `registry_authority` on the `201`, the `200` answers and the `412` alone. The registry package MUST carry `api-key-issuance.v1.cases.json`, recorded cases of requests each with its expected answer or a lost response, covering a first issue, an exact replay, a conflict, a withdrawn id with no key, an issuance minted then withdrawn, a lost response, an unauthorized request on each operation, a malformed issuance id, a malformed request under an id that minted, a revocation and its repeat after a lost answer, a revocation of an unknown key, a request without the authority header on each operation, and two registries holding the same key id, each operation stating the other's authority refused `412`. Each recorded request MUST state its headers, `Expected-Registry-Authority` included wherever its operation requires it; a value the replayer supplies — the administrator key, and the authority principal of the registry under test or of the other registry — MUST be a named binding the replayer resolves, never a recorded value. Every value in them MUST be synthetic, and no secret or real administrator credential MUST be recorded. Each version the registry serves MUST have a cases file of its own, named by its version, and no separate list of versions is kept. The registry's tests MUST replay every cases file the package carries over HTTP against the registry on SQLite and PostgreSQL, failing for a case whose operation the specification does not declare, holding each answer to the specification, checking generated values by type and pattern, and checking that no repeat answer carries a secret field. A change that breaks the contract MUST add a new version on a path of its own beside the earlier one rather than change it, and the earlier version's routes and behaviour MUST stay served while it is supported.

#### Scenario: The served contract drifts

- **WHEN** a change makes an issuance route answer a status or a body the registry's specification does not state for it
- **THEN** the replay of the recorded cases fails, naming the operation and the difference

#### Scenario: The recorded cases replay

- **WHEN** the registry's tests replay `api-key-issuance.v1.cases.json`
- **THEN** every step answers as recorded, a lost response's repeat answering the receipt of the key its first step minted

#### Scenario: A breaking version is added

- **WHEN** a change breaks the issuance contract
- **THEN** it adds a new version's operations on a path beside v1's in the specification, with a cases file of their own beside v1's, and the tests replay both files

#### Scenario: A version loses a route while its cases remain

- **WHEN** a change removes an issuance operation from the specification and leaves its version's cases file in the package
- **THEN** the replay of that file fails, naming the operation

### Requirement: Discovery's behaviour is recorded in examples

The registry package MUST carry, beside its specification, examples of what the specification cannot express about reading listings, each stating the exact request a client sends and the verified answer or refusal it receives. They MUST cover an omitted and an empty status, an empty filter value, an unknown filter and a `strict.` override of one, a filter-specification ETag, a page shorter than its total, one listing ID at two registries and at two addresses of one registry, and inputs refused before signing. Every value in them MUST be synthetic. The registry's tests MUST replay them through its client.

#### Scenario: A search omits its status, then empties it

- **WHEN** the examples search with `status` omitted and then with `status=`
- **THEN** the first answer holds open listings alone and the second holds listings of every status

#### Scenario: A filter the registry does not know

- **WHEN** an example sends a filter, or a `strict.` override of one, that the registry's filter specification does not name
- **THEN** the answer is a verified 400

#### Scenario: Two registries hold one listing ID

- **WHEN** two registries of different authorities answer with the same listing ID
- **THEN** the example expects both publications, each with the authority that signed it and the address it was read from

#### Scenario: An input cannot form the request

- **WHEN** an example supplies a publisher scheme with no identifier, or a listing ID that is not one path segment
- **THEN** the expected outcome is a refusal before anything is signed or sent

### Requirement: The filter specification's ETag is its body's

The registry's answer to a filter-specification read MUST carry an `ETag` header whose value is the body's `etag`.

#### Scenario: A client caches the filter specification

- **WHEN** a client reads the filter specification
- **THEN** the `ETag` header and the body's `etag` name the same version, which a search sent under it accepts

## Evidence

- Schema loading, validation, and ETag behavior: `core/registry/tests/unit/test_filter_spec.py`, `core/registry/tests/integration/test_filter_spec.py`, and `core/registry/tests/integration/test_validate_publish.py`.
- Declarative filtering and stale `If-Match`: `core/registry/tests/unit/test_filter_eval.py` and `core/registry/tests/integration/test_listings_filtering.py`.
- Injected dual-scheme publisher identity, stable listing ownership, body-bound requests, signed responses, and replay behavior: `core/registry/tests/integration/test_identity_publish.py`, `core/registry/tests/integration/test_listings.py`, `core/registry/tests/unit/test_publisher_auth.py`, and `core/registry-client/tests/test_signed_client.py`.
- Publisher rotation and stable-subject ownership: `core/registry/tests/integration/test_publisher_rotation.py`.
- Strict descriptor carriers, startup derivation, access posture, signed reads, and durable replay: `core/tests/unit/test_registry_descriptor.py`, `core/registry/tests/unit/test_registry_descriptor.py`, and `core/registry/tests/integration/test_registry_descriptor.py`.
- Helm descriptor configuration and Secret separation: `helm/scripts/test-render.sh`.
- Published capacity backing and its filter: `core/registry/tests/integration/test_capacity_backing_filter.py` and `core/registry/tests/unit/test_filter_eval.py`.
- Finite exact decimal comparison, refused non-finite bounds, and non-finite listing values read as no value: `core/registry/tests/unit/test_filter_eval.py` and `core/registry/tests/unit/test_filter_spec.py`.
- Declared co-requirements, their specification validation, and an undeclaring specification's unchanged etag: `core/registry/tests/unit/test_filter_spec.py` and `core/registry/tests/unit/test_filter_eval.py`; on the buyer side: `core/tests/unit/test_query_dsl.py` and `core/registry-client/tests/test_query.py`.
- The compute schema's asking rate and its filters through the canonical client and the real registry — exact bounds by both names, asset and period exclusion, a rateless-introduction listing found by its rate, and the registry's own refusal of a bound without its co-requirements: `core/registry/tests/integration/test_asking_rate_filter.py`; across running services: `e2e-tests/tests/e2e/roles/scenarios/bare_metal/test_bare_metal_publication.py` (stages 05b–05d).
- Retained publication documents through the canonical client and the real registry — unknown terms and nulls kept, whole-document replacement, reserved names refused, `PUT` refusing other keys, a schema refusal leaving stored content unchanged, a legacy row rebuilt with null evidence and excluded from a rate bound until republished in `pricing`, update evidence and its reset on republication, and a seller proof verified at its signed timestamp while a forged body fails: `core/registry/tests/integration/test_retained_publications.py`; the reserved list, the `pricing` object's admission and refusals, and the retired price locations with their replacements: `core/registry/tests/unit/test_listing_validation.py` and `core/registry/tests/integration/test_asking_rate_filter.py`; the publication revision on fresh and upgraded databases: `core/registry/tests/integration/test_migrations.py`.
- The API-credit schema's settlement option admitted at publication: `core/registry/tests/integration/test_settled_envelope_across_specs.py`.
- Write admission and its attribution in the registry's logs — each grant's and each refusal's line, an admitted write its route refuses or fails, a publication's and an RFQ creation's resource, recorded and re-run retries, no key secret or hash in a line, and the bootstrap seed's line: `core/registry/tests/integration/test_write_admission.py`.
- The administrator key routes, on SQLite and PostgreSQL where the suite is an integration one: minting, listing and the exact-key revoke with its first time kept, `core/registry/tests/integration/test_api_keys.py`, and the conditional revocation write, `core/registry/tests/integration/test_key_revocation.py`; issuance, repeats, refusals, withdrawal, the authority precondition across two registries and their log lines, `core/registry/tests/integration/test_api_key_issuance.py`; concurrent issuances, withdrawals and revocations, expired lock and connection waits, and two first withdrawals of a minted id overlapping, `core/registry/tests/integration/test_api_key_issuance_races.py`; the served OpenAPI against the committed documents and the replay of the recorded cases, `core/registry/tests/integration/test_api_key_issuance_contract.py`; the request model and the issuance id's form, `core/registry/tests/unit/test_key_issuance_request.py`; the issuance revision on fresh and upgraded databases, `core/registry/tests/integration/test_migrations.py`.
