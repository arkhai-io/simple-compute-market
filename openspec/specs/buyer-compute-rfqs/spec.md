# Buyer Compute RFQs

## Purpose

A registry offering RFQs lets a buyer publish structured demand for compute — stated in the registry's listing vocabulary through a declaration derived from its listing schema — lets sellers search it in their own direction and respond, and introduces each pair the buyer selects by revealing each side's contact, held in introduction custody, under consent bound to what each party was shown. It covers the RFQ's declaration, reads, search, writes and their grants, responses, selection, introductions, takedown, records, exact retries, bounds and purge, the registry's composition of introduction custody, its switch, and the buyer CLI's RFQ commands. The flow ends at the introduction. Its [configuration](configuration.md) is the registry's RFQ settings, its [testing](testing.md) where each proof sits, and the [architecture companion](architecture.md) explains why.

## Requirements

### Requirement: RFQ operations are signed by the caller's own principal

Every RFQ operation MUST be a version 3 request signed by the caller's own marketplace principal and admitted by the registry's admission core. The principal that creates an RFQ or a response MUST be its owner, and only its owner may act on it as owner. The registry MUST NOT accept a delegated signer acting for another principal.

#### Scenario: A buyer creates an RFQ

- **WHEN** a buyer signs an RFQ creation with its own key
- **THEN** the registry records that principal as the RFQ's owner

#### Scenario: Another principal acts as owner

- **WHEN** a principal other than an RFQ's owner signs a close of that RFQ
- **THEN** the registry refuses it and the RFQ is unchanged

### Requirement: RFQ writes grant to accounts under fixed roles

Every RFQ write MUST be admitted by the registry's write rule with accounts granted, so on a gated registry an authenticated account admits it as a write key does. Create, the deadline move, close, dismiss and select MUST be signed under the role `buyer`; respond and withdraw under `seller`; introduction read and end under either; reads under the read roles. Any principal other than an RFQ's owner MAY respond, with no publisher record or listing.

#### Scenario: A logged-in buyer creates an RFQ on a gated registry

- **WHEN** the write gate is on and an RFQ creation carries an authenticated account and no write key
- **THEN** the registry admits it, granted by `account`

#### Scenario: A gated RFQ write presents no grant

- **WHEN** the write gate is on and an RFQ response carries neither a key nor an account
- **THEN** the registry refuses it with a signed 403 `admission_required` whose `accepts` is `["write_key", "account"]`

#### Scenario: A respondent with no listing responds

- **WHEN** a principal that has never published a listing responds to another's open RFQ
- **THEN** the registry accepts the response

### Requirement: RFQs are served only when switched on

`REGISTRY_RFQS_ENABLED` MUST default to false. With it off, every RFQ route MUST answer the signed 404 `operation_not_served`, `GET /rfqs/filter-spec` MUST NOT be served, and the registry MUST need no keyset and no RFQ setting. With it on, the registry MUST serve the RFQ routes and MUST refuse to start, naming the setting, without a usable introduction custody keyset.

#### Scenario: RFQs are off

- **WHEN** a client signs an RFQ search to a registry with RFQs off
- **THEN** the registry answers the signed 404 `operation_not_served`

#### Scenario: RFQs are on without a keyset

- **WHEN** a registry starts with RFQs on and no `REGISTRY_INTRODUCTION_CUSTODY_KEYSET`
- **THEN** it refuses to start, naming the setting

### Requirement: A registry with RFQs off winds down

A registry with RFQs off MUST start whatever introduction custody still holds and MUST keep running the retention sweep and the RFQ deadline worker, with their controls, without a keyset; it MUST NOT run re-encryption. Turning RFQs on MUST run the retention sweep until nothing is eligible before any RFQ route is served.

#### Scenario: RFQs are switched off while contacts are held

- **WHEN** a registry holding introductions restarts with RFQs off and no keyset
- **THEN** it starts, and redacts each introduction when its retention window passes

#### Scenario: RFQs are switched back on after the window passed

- **WHEN** a registry restarts with RFQs on after an introduction's window passed while it was down
- **THEN** the introduction is redacted before any RFQ route answers

### Requirement: The RFQ declaration is derived from the listing schema

With RFQs on, the registry MUST derive an RFQ declaration from the active filter specification at startup; with RFQs off it MUST NOT derive one, so a listing schema the derivation cannot read never stops a registry that offers no RFQ. `requirements` MUST hold each property of `listing_shape.properties.listing_resource` whose schema is `integer`, `number`, `boolean`, or `string` with `enum`, other than `region`, and MUST admit no other property. A construct the derivation cannot read in an eligible property, such as `$ref` or `anyOf`, MUST refuse startup naming the property. A property `requirements` would hold whose name is longer than 64 characters MUST refuse startup naming the property.

#### Scenario: A listing field is typed

- **WHEN** the listing schema declares `gpu_count` as an integer and `cpu_type` as an open string
- **THEN** `requirements` admits `gpu_count` and refuses `cpu_type`

#### Scenario: The listing schema uses a reference

- **WHEN** an eligible listing property is declared through `$ref` and the registry starts with RFQs on
- **THEN** the registry refuses to start, naming the property

#### Scenario: A requirement's name is too long

- **WHEN** the listing schema declares an integer property whose name is 65 characters and the registry starts with RFQs on
- **THEN** the registry refuses to start, naming the property

#### Scenario: RFQs are off

- **WHEN** an eligible listing property is declared through `$ref` and the registry starts with RFQs off
- **THEN** the registry starts, deriving no declaration

### Requirement: The registry serves the RFQ declaration

The registry MUST serve the declaration at `GET /rfqs/filter-spec` as a signed read carrying its own `version` and ETag, `derived_from` naming the listing schema's `id`, `version` and ETag, `rfq_shape` as the JSON Schema of an RFQ body, and its filters. The registry MUST read a search's declaration ETag from the query parameter `filter_spec_etag`, which the request's signature covers, as listing search does: a search carrying a stale one MUST be answered 412, a search carrying none is evaluated under the current declaration, and a search carrying an `If-Match` header MUST be refused. A client compiling an RFQ search's filters MUST send the ETag of the declaration it compiled them under, and the registry's typed client MUST require it.

#### Scenario: A client reads the declaration

- **WHEN** a client signs a read of `/rfqs/filter-spec`
- **THEN** the answer names the listing schema it was derived from and the JSON Schema of an RFQ body

#### Scenario: The declaration changed

- **WHEN** an RFQ search carries the ETag of an earlier declaration as `filter_spec_etag`
- **THEN** the registry answers 412 without evaluating it

#### Scenario: A search sends its ETag as If-Match

- **WHEN** an RFQ search carries the declaration's ETag in an `If-Match` header
- **THEN** the registry refuses it, naming `filter_spec_etag`, without evaluating it

### Requirement: An RFQ document is closed and every field is optional

An RFQ body MUST validate against `rfq_shape`: `requirements`, `node_count`, `regions`, `start_window`, `term_seconds`, `target_rate`, `respond_by` and `note`, each optional. Unknown fields and explicit nulls MUST be refused. An object reused from the listing schema MUST be whole when present. No body key may contain `listing`. A quantity in `requirements` is a per-node minimum, a categorical value one exact value, and an omitted field states no requirement. Every text the body holds, a key or a value, MUST be encodable as UTF-8; a body holding a lone surrogate, which JSON's escapes admit, MUST be refused.

#### Scenario: An empty RFQ

- **WHEN** a buyer creates an RFQ with the body `{}`
- **THEN** the registry creates it with a default deadline

#### Scenario: A partial target rate

- **WHEN** an RFQ's `target_rate` carries an amount and an asset and no period
- **THEN** the registry refuses it, naming the missing field

#### Scenario: A region holds a lone surrogate

- **WHEN** an RFQ states `regions` `["\ud800", "DE"]`
- **THEN** the registry refuses it and stores nothing

### Requirement: An RFQ states its terms in canonical units

`target_rate` MUST be the listing's asking-rate object, a ceiling per node per hour. `node_count` MUST be 1 to 1,000,000 and `term_seconds` 3,600 to 315,360,000. `start_window` MUST carry optional UTC instant strings `earliest` and `latest`, `earliest` never after `latest`. `respond_by` MUST be a UTC instant string; when omitted the registry MUST set it and MUST always report it.

#### Scenario: A start window is inverted

- **WHEN** an RFQ's `start_window.earliest` is after its `latest`
- **THEN** the registry refuses it, naming the field

#### Scenario: A term is under an hour

- **WHEN** an RFQ states `term_seconds` 1800
- **THEN** the registry refuses it, naming the field

### Requirement: An RFQ names regions by code

`regions`, when present, MUST hold 1 to 32 regions; an empty list MUST be refused. A two-letter value MUST be an ISO 3166-1 alpha-2 country and a three-digit value a UN M49 area, both from the registry's packaged snapshot, and an unknown country or area MUST be refused. Any other value MUST be trimmed text of 1 to 64 characters with no control character, and is an opaque region token the registry validates no further than every text of an RFQ.

#### Scenario: Regions mix kinds

- **WHEN** an RFQ states `regions` `["DE", "150", "eu-central-1", "Northern Virginia"]`
- **THEN** the registry accepts a country, an area and two opaque region tokens

#### Scenario: An unknown area

- **WHEN** an RFQ states the region `999`
- **THEN** the registry refuses it, naming the value

#### Scenario: An empty list of regions

- **WHEN** an RFQ states `regions` `[]`
- **THEN** the registry refuses it, naming the field

### Requirement: An RFQ's note appears only in its detail

An RFQ MAY carry `note`, plain text of at most 1,000 characters with no control character but newline. The RFQ detail MUST carry `note`, `null` when absent; a search result MUST NOT carry it; no filter may read it. The web application and the CLI MUST render it only in an RFQ's detail.

#### Scenario: A seller searches RFQs

- **WHEN** a seller searches RFQs one of which carries a note
- **THEN** no result carries the note, and the RFQ's detail does

#### Scenario: A note carries a control character

- **WHEN** an RFQ's note contains a tab
- **THEN** the registry refuses it, naming the field

### Requirement: Sellers search RFQs in their own direction

Each eligible numeric requirement MUST be a range filter whose bare name is the upper bound, with `_min` and `_max` aliases; each categorical or boolean requirement an `in` filter. `target_rate` MUST be a lower bound with `target_rate_max`, both co-requiring `target_rate_asset` and `target_rate_period`. `node_count` and `term_seconds` MUST be ranges with bare upper bounds, `region` MUST match `regions` by containment, and `start_from` MUST be a lower bound on `start_window.latest`.

#### Scenario: A seller searches by SLA

- **WHEN** a seller searches with `sla_min=90.0`
- **THEN** the results are open RFQs whose `sla` requirement is at least 90.0

#### Scenario: A seller searches by its floor rate

- **WHEN** a seller searches with `target_rate=18.00`, `target_rate_asset=USD` and `target_rate_period=hour`
- **THEN** the results are RFQs whose target rate in USD per hour is at least 18.00

### Requirement: An omitted RFQ field fails a specific filter

An RFQ that does not state a field a filter reads MUST fail that filter, except `start_from`, which MUST pass an RFQ stating no `latest`. A search with no filters MUST return every open RFQ.

#### Scenario: An open-ended RFQ

- **WHEN** a seller searches with `gpu_model=B300` and an RFQ states no `gpu_model`
- **THEN** that RFQ is not a result, and it is a result of a search with no filters

#### Scenario: No latest start

- **WHEN** a seller searches with `start_from` and an RFQ states no `start_window.latest`
- **THEN** that RFQ is a result

### Requirement: RFQ search pages as listing search does

RFQ search MUST take `limit`, default 50 and at most 200, and `offset`, MUST order open RFQs newest first with the RFQ id breaking ties, and MUST answer `{items, count}`.

#### Scenario: A second page

- **WHEN** a seller searches with `limit=50` and `offset=50`
- **THEN** the answer holds the 51st to 100th open RFQs by that order and the total count

### Requirement: What a reader sees follows its part in the RFQ

RFQ reads MUST be signed reads from any self-generated key under the read roles, and with `REGISTRY_REQUIRE_READ_API_KEY` on MUST also need a read key. A search result MUST carry no party reference. The detail MUST carry the RFQ id, state, `version`, `respond_by`, `latest_respond_by` and `buyer_reference`, opaque and scoped to that RFQ. Only the owner MUST see responses and respondent references; a respondent MUST see only its own response and introduction.

#### Scenario: A non-party reads an RFQ

- **WHEN** a principal that is neither owner nor respondent reads an open RFQ
- **THEN** it sees `buyer_reference` and no response

#### Scenario: Two RFQs by one buyer

- **WHEN** a reader reads two RFQs by the same owner
- **THEN** their `buyer_reference` values differ

### Requirement: An ended RFQ is unknown to non-parties

A closed, expired or taken-down RFQ MUST read as unknown to a non-party and MUST NOT appear in search. Its owner and respondents MUST keep reading their terminal history until it is purged.

#### Scenario: A non-party reads a closed RFQ

- **WHEN** a non-party reads an RFQ its owner closed
- **THEN** the registry answers that the RFQ is unknown

#### Scenario: A respondent reads a closed RFQ

- **WHEN** a respondent reads that RFQ
- **THEN** it sees the state `closed` and its own response

### Requirement: Only an RFQ's deadline is editable

The owner MAY move an open RFQ's deadline to any instant after now and no later than `latest_respond_by`, fixed at creation as creation time plus `REGISTRY_RFQ_MAX_HORIZON_SECONDS`; pending responses MUST keep their consent. No other field may change. A passed deadline MUST be terminal. A deadline move MUST name the RFQ's `version` it read, and version, ownership and deadline MUST be checked within the write transaction. An RFQ's `version` MUST be 1 at creation and MUST be incremented by each deadline move, closure and takedown, and by no write to a response.

#### Scenario: A deadline is moved past the horizon

- **WHEN** the owner moves a deadline later than `latest_respond_by`
- **THEN** the registry refuses it and the deadline is unchanged

#### Scenario: A stale deadline move

- **WHEN** the owner moves a deadline naming a version older than the RFQ's
- **THEN** the registry refuses it as stale

#### Scenario: A response arrives before a deadline move

- **WHEN** the owner reads an RFQ, a respondent then responds to it, and the owner moves the deadline naming the version it read
- **THEN** the registry applies the move

### Requirement: Closing an RFQ may name its replacement

The owner MAY close an open RFQ, naming as its replacement an RFQ the same owner holds in the same registry. A closed RFQ's detail MUST name the replacement to its respondents. Closing MUST close its pending responses and discard their held contacts in the same transaction.

#### Scenario: A buyer reposts with changed terms

- **WHEN** the owner closes an RFQ naming its own newer RFQ as the replacement
- **THEN** each respondent reads the closed RFQ naming the replacement

#### Scenario: A replacement owned by another

- **WHEN** the owner names another principal's RFQ as the replacement
- **THEN** the registry refuses the close

### Requirement: One pending response per respondent

A respondent MUST hold at most one pending response per RFQ, enforced by a unique index over pending responses, so concurrent responses from one respondent create one. A response's `node_count` MUST be at most the RFQ's; to an RFQ stating none it MAY state any count or none. A count MUST reserve nothing. The owner MUST NOT respond to its own RFQ.

#### Scenario: Two responses race

- **WHEN** one respondent sends two responses to one RFQ concurrently
- **THEN** exactly one is created and the other is refused

#### Scenario: A partial response

- **WHEN** a respondent states `node_count` 40 to an RFQ stating 100
- **THEN** the registry accepts it

### Requirement: Consent is bound to what each party was shown

A response and a selection MUST carry `counterparty`, `consent` as the literal `true`, `disclosed` holding the retention disclosure the sender read, and a contact; a response's `disclosed` MUST also carry `latest_respond_by`. A changed counterparty MUST be refused `rfq_counterparty_changed`, and a changed disclosure `stale_disclosure`.

#### Scenario: The retention policy changed

- **WHEN** a respondent's `disclosed.retention` differs from the registry's current disclosure
- **THEN** the registry refuses the response `stale_disclosure` and holds no contact

#### Scenario: A response names another buyer reference

- **WHEN** a response's `counterparty` is not the RFQ's `buyer_reference`
- **THEN** the registry refuses it `rfq_counterparty_changed`

### Requirement: Selection completes a private introduction

The owner MAY select any pending response before the deadline, completing an introduction between that pair with no further step; the owner MAY select several respondents. An introduction MUST be readable only by its pair, and the RFQ MUST stay open.

#### Scenario: Two respondents are selected

- **WHEN** the owner selects two respondents' responses
- **THEN** two introductions exist, each readable only by the owner and that respondent, and the RFQ is open

#### Scenario: A pair reads its introduction

- **WHEN** a selected respondent reads its introduction
- **THEN** it reads the buyer's contact and the retention disclosure

### Requirement: A pending response settles exactly once

Selection, withdrawal by the respondent, dismissal by the owner, closure and takedown MUST each settle a pending response in one transaction, and exactly one of them MUST take effect when they race.

#### Scenario: Selection races withdrawal

- **WHEN** the owner selects a response while its respondent withdraws it
- **THEN** exactly one applies, and the other is refused

#### Scenario: A withdrawn response is selected

- **WHEN** the owner selects a response its respondent withdrew
- **THEN** the registry refuses it and no introduction exists

### Requirement: Response contacts live in introduction custody

A response's contact MUST be held through custody's `hold` under the response id. Withdrawal, dismissal, closure and takedown MUST `discard` it in the transaction settling the response, and selection MUST `promote` it beside the buyer's contact into an introduction. Introduction read and end MUST use custody's read and `end`. No RFQ table may hold a contact.

#### Scenario: A response is dismissed

- **WHEN** the owner dismisses a pending response
- **THEN** custody no longer holds its contact

#### Scenario: A response is selected

- **WHEN** the owner selects a pending response
- **THEN** custody holds an introduction carrying both contacts

### Requirement: The deadline worker discards contacts and purges ended RFQs

A pending response MUST read `expired` once its RFQ's deadline passes by the registry's clock. The `rfq_deadline` worker MUST discard the held contact of every response whose RFQ's deadline passed, every five minutes by default and at startup before any RFQ route is served, and MUST purge each RFQ, its responses and its records once `REGISTRY_RFQ_RETENTION_SECONDS` have passed since it ended and every introduction of the RFQ is redacted or deleted, and not before.

#### Scenario: A deadline passes

- **WHEN** an RFQ's deadline passes with a pending response and the worker runs a cycle
- **THEN** the response reads `expired` and custody no longer holds its contact

#### Scenario: An ended RFQ's retention passes

- **WHEN** an RFQ ended more than the retention ago, its introductions are redacted, and the worker runs a cycle
- **THEN** the RFQ, its responses and its records are gone

#### Scenario: The retention sweep is paused

- **WHEN** `introduction_retention` is paused, an RFQ ended more than the retention ago still has an unredacted introduction, and `rfq_deadline` runs a cycle
- **THEN** the RFQ, its responses and the introduction remain, and the pair still reads the introduction

### Requirement: The registry composes introduction custody

The registry MUST create custody's tables by an Alembic revision from custody's statements, MUST read its keyset as the setting `REGISTRY_INTRODUCTION_CUSTODY_KEYSET` from its secret profile, and MUST refuse to start with RFQs on when a stored contact names a key the keyset lacks, naming the key ids. `REGISTRY_INTRODUCTION_RETENTION_SECONDS` MUST default to 2,592,000, MUST be positive, and MUST refuse `indefinite`.

#### Scenario: A key is missing

- **WHEN** the registry starts with RFQs on and a stored contact names a key absent from the keyset
- **THEN** it refuses to start, naming that key id

#### Scenario: Retention is indefinite

- **WHEN** `REGISTRY_INTRODUCTION_RETENTION_SECONDS` is `indefinite`
- **THEN** the registry refuses to start, naming the setting

### Requirement: The registry's custody workers are operator-controlled

The registry MUST run `introduction_retention`, `introduction_rekey` and `rfq_deadline`, each on its own timer reading the process time source, each with `pause`, `resume`, `run-cycle` and `preview` under `/admin/lifecycle/<loop>/` behind the administrator key and its status in `/admin/status`. `introduction_rekey` MUST run only with RFQs on.

#### Scenario: A test steps the deadline worker

- **WHEN** an administrator pauses `rfq_deadline`, sets registry time past a deadline and runs one cycle
- **THEN** that cycle discards the RFQ's held contacts and `/admin/status` reports it

#### Scenario: A preview

- **WHEN** an administrator previews `introduction_retention`
- **THEN** the registry reports what a cycle would redact and changes nothing

### Requirement: A restored registry's introductions can be redacted

`registry-migrate --redact-restored-introductions` MUST redact every introduction and discard every held contact, closing pending responses as a takedown does, in one transaction, reading no keyset; with `--preview` it MUST report what it would change and change nothing. `DELETE /admin/introductions/{id}` MUST delete one introduction.

#### Scenario: A restored backup

- **WHEN** an operator runs the redaction on a restored database before starting the registry
- **THEN** no introduction carries a contact and no response is pending

### Requirement: An RFQ write's request is kept for the administrator

The registry MUST keep the request record of each create, as the identity capability's evidence record of a signed request, keyed to the RFQ and purged with it. A create's body MUST be stored verbatim as text and be the RFQ's only copy, so the record and the body verify offline. The registry MUST NOT keep a respond or select body or its digest; for each respond and select it MUST keep its own consent record, keyed to the response and purged with it, of the signer's principal and account, the request ID, the signing instant, the counterparty, the disclosure echoed and that consent was given. No party route may serve a record.

#### Scenario: An operator proves authorship

- **WHEN** an administrator reads an RFQ through the administrator's read
- **THEN** the answer carries its create record, against which the stored body verifies

#### Scenario: A respondent reads its response

- **WHEN** a respondent reads its own response
- **THEN** the answer carries no request record and no consent record

#### Scenario: An operator reads what a respondent consented to

- **WHEN** an administrator reads an RFQ with a selected response
- **THEN** the answer carries the response's consent record naming the respondent's principal, the buyer reference it named and the disclosure it echoed, and no contact

### Requirement: An operator can take an RFQ down

`POST /admin/rfqs/{rfq_id}/takedown` behind the administrator key MUST close the RFQ's pending responses and discard their held contacts in one transaction, leaving introductions as they are. Parties MUST see the state `taken_down`; non-parties an unknown RFQ. A takedown MUST be final, a repeat MUST converge, and it MUST free the owner's open-RFQ slot. No reason is recorded.

#### Scenario: An RFQ is taken down

- **WHEN** an administrator takes down an RFQ with one pending response and one introduction
- **THEN** the response is closed without a contact, the introduction is readable by its pair, and the owner reads `taken_down`

#### Scenario: A repeated takedown

- **WHEN** an administrator takes down an RFQ already taken down
- **THEN** the registry answers it as applied and changes nothing

### Requirement: An operator can read an RFQ's state and records

`GET /admin/rfqs/{rfq_id}` behind the administrator key MUST return the RFQ, its responses' states and its request records, and MUST NOT return a contact. The registry client MUST offer it and the takedown.

#### Scenario: An administrator reads an RFQ with responses

- **WHEN** an administrator reads an RFQ with a pending and a selected response
- **THEN** the answer carries both states and their records, and no contact

### Requirement: Each party lists its own RFQs and responses

`rfq.list_own` MUST answer the caller's RFQs and `rfq.responses.list_own` the caller's responses, in every state until purge, paged as RFQ search is. Each `rfq.list_own` entry MUST carry the RFQ id, state, `respond_by`, `version`, creation time and `request_id`; each `rfq.responses.list_own` entry the response id, the RFQ id, state, node count, creation time and `request_id`. `request_id` MUST be the `Market-Request-ID` of the write that created the entry, and MUST be served only to the entry's owner.

#### Scenario: An uncertain create is resolved

- **WHEN** a buyer's create is answered `exact_retry_outcome_unknown` after it applied, beside an identical RFQ the buyer created earlier
- **THEN** `rfq.list_own` holds one entry whose `request_id` is the create's request ID

#### Scenario: Another reader lists RFQs

- **WHEN** a principal other than an RFQ's owner searches or reads that RFQ
- **THEN** no answer carries its `request_id`

### Requirement: Each RFQ route declares its exact retry

Create, the deadline move, close, withdraw, dismiss and respond MUST be `RECORDED`, create's read being `rfq.list_own` and respond's `rfq.responses.list_own`; a respond's recorded answer MUST carry no contact. Select, introduction read and end, searches and reads MUST be `RERUN`. A select retry MUST be answered as applied from custody's introduction record before any check governing a new selection, the deadline included. The takedown, an unsigned administrator route, declares no exact retry; a repeat converges on the RFQ's state, as "An operator can take an RFQ down" requires.

#### Scenario: A selection is retried after the deadline

- **WHEN** a buyer's exact retry of an applied selection arrives after the deadline
- **THEN** the registry answers it as applied

#### Scenario: A rerun mutation meets a later write

- **WHEN** a selection applies, the respondent's introduction is ended, and the selection's exact retry arrives
- **THEN** the introduction stays ended

### Requirement: RFQs are bounded and capped per principal

A default deadline MUST be 30 days after creation. `REGISTRY_RFQ_MAX_HORIZON_SECONDS` MUST default to 90 days and be at least 30 days. `REGISTRY_RFQ_MAX_OPEN_PER_PRINCIPAL` and `REGISTRY_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL` MUST default to 100 and be checked in the creating transaction. Contacts MUST pass custody's validator. `REGISTRY_RFQ_RETENTION_SECONDS` MUST default to 90 days and startup MUST refuse a value below the introduction retention.

#### Scenario: Concurrent creations at the cap

- **WHEN** a principal holding 99 open RFQs creates two concurrently under a cap of 100
- **THEN** exactly one is created

#### Scenario: Retention below the introduction window

- **WHEN** `REGISTRY_RFQ_RETENTION_SECONDS` is less than `REGISTRY_INTRODUCTION_RETENTION_SECONDS`
- **THEN** the registry refuses to start, naming both settings

### Requirement: The CLI confirms what a party consents to

The CLI's respond and select commands MUST show the counterparty, the retention disclosure read from the descriptor and the contact, and MUST ask to confirm. Without a terminal they MUST take `--counterparty`, `--contact-file` and `--consent`, echo the disclosure they read, and answer in JSON with `--json`. The CLI's RFQ commands MUST check that the descriptor offers RFQs and that `derived_from.id` is a schema identity the buyer's domain understands before signing.

#### Scenario: A non-interactive response without consent

- **WHEN** an agent runs the respond command without a terminal and without `--consent`
- **THEN** the CLI sends nothing and names the missing input

#### Scenario: A registry not offering RFQs

- **WHEN** a buyer runs an RFQ command against a registry whose descriptor states RFQs are not offered
- **THEN** the CLI signs nothing and says the registry does not offer RFQs

### Requirement: The registry chart enables RFQs

The registry chart's default values MUST enable RFQs as a configuration value it passes through, and the custody keyset MUST reach the registry in its secret profile; the chart MUST NOT mount the keyset separately or type it in a values schema. A release enabling RFQs whose secret profile carries no keyset MUST fail to start, naming the setting. The local values, compose stacks and lanes MUST carry a committed public development keyset under `dev-env/registry/`.

#### Scenario: The chart renders RFQs on by default

- **WHEN** the registry chart is rendered with its default values
- **THEN** the registry's profile enables RFQs and the Deployment mounts no keyset of its own

#### Scenario: Enabled without a keyset

- **WHEN** a release enables RFQs and its secret profile carries no keyset
- **THEN** the registry refuses to start, naming `REGISTRY_INTRODUCTION_CUSTODY_KEYSET`

### Requirement: The RFQ flow ends at the introduction

The registry MUST NOT create a price, payment, reservation or provisioning from an RFQ, a response or an introduction; the parties arrange any contract themselves.

#### Scenario: A pair is introduced

- **WHEN** an introduction completes
- **THEN** the registry holds no deal, reservation or payment for it

### Requirement: RFQ search is narrowed in the database and decided by the evaluator

A filtered RFQ search MUST take its candidates from the RFQs' stored search values in the database, and the candidates MUST include every open RFQ that passes the search's filters. The registry's filter evaluator MUST decide each candidate over the RFQ's published body, and the answer's `items` and `count` MUST be taken over the candidates it passes, so a search answers exactly what evaluating every open RFQ answers. No SQL predicate may decide that an RFQ matches. A search without filters MUST count and page open RFQs in the database and evaluate none. A filtered search MUST NOT read or evaluate the body of an open RFQ whose stored values fail a filter that fails on a missing value.

#### Scenario: Results equal the evaluator's

- **WHEN** a seller searches with `gpu_count=8`, `region=DE` and `start_from=2027-01-15T00:00:00Z` over open RFQs stating and omitting each field
- **THEN** the answer's items and count are those the filter evaluator passes over every open RFQ, in the same order

#### Scenario: Non-matching RFQs are not evaluated

- **WHEN** a seller searches with `gpu_model=B300` and no open RFQ states `gpu_model` `B300`
- **THEN** the registry evaluates no RFQ's body and answers no items and a count of 0

#### Scenario: A value beside a bound

- **WHEN** an open RFQ's `target_rate.amount` is `18.000000000000000001` and a seller searches with `target_rate=18.000000000000000001`, `target_rate_asset` and `target_rate_period` matching it
- **THEN** the RFQ is a result

#### Scenario: A filter passing on a missing value

- **WHEN** a seller searches with `start_from` alone and an open RFQ states no `start_window.latest`
- **THEN** that RFQ is a result

### Requirement: An RFQ's search values follow the current declaration

The registry MUST store an RFQ's search values in the transaction creating it: for each path the declaration's filters read, the values the filter evaluator's path resolution yields from the RFQ's published body, each kept as a filter reading the path compares it, a value no such filter could pass kept nowhere. The search values MUST be held in one table whose schema names no field and no domain, so a requirement, a field or a listing schema needs no schema migration, and MUST be removed with their RFQ. With RFQs on, at startup and before any RFQ route is served, the registry MUST rebuild every stored RFQ's search values when they were built under a declaration other than the current one, in one transaction, recording the declaration they were built under. The migration creating the table MUST compute no search value.

#### Scenario: RFQs stored before the upgrade

- **WHEN** a registry holding open RFQs is migrated to the revision adding the search values and started with RFQs on
- **THEN** before any RFQ route answers, every stored RFQ has search values, and a filtered search finds each RFQ it matches

#### Scenario: The filter specification is replaced

- **WHEN** an operator replaces the filter specification with one adding an integer listing property and restarts the registry with RFQs on
- **THEN** the registry rebuilds the search values under the new declaration before any RFQ route answers, and no schema migration is needed

#### Scenario: An RFQ is purged

- **WHEN** the deadline worker purges an ended RFQ
- **THEN** no search value of that RFQ remains
