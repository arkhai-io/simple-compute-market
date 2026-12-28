# Buyer Compute RFQs Architecture

The [normative contract](spec.md) defines what a registry offering RFQs does. This document
explains the shape it takes: why an RFQ borrows the listing vocabulary, what each reader sees,
how consent is bound, how contacts are held, and why the flow stops at an introduction. How a
registry is configured for RFQs is [`configuration.md`](configuration.md), and how they are
tested [`testing.md`](testing.md).

## The flow

A request for quote, an RFQ, is a buyer's published demand: compute it needs for a term,
stated in the registry's listing vocabulary. Sellers find it by search and respond; the buyer
selects the responses it wants, and each selection introduces that pair by revealing each
side's contact to the other. The registry is the party that holds the RFQ, the responses and
the contacts between those steps; it arranges nothing after the introduction.

```text
buyer: market rfq create        ──► registry stores the RFQ (open)
seller: market rfq search       ──► registry narrows open RFQs by their search values, and its
                                    filter evaluator decides each candidate
seller: market rfq respond      ──► registry holds the respondent's contact in custody (pending)
buyer: market rfq select        ──► custody promotes the held contact beside the buyer's into
                                    an introduction (selected)
either: market rfq introduction show
                                ──► custody reveals the other party's contact, with the
                                    retention disclosure
```

The routes live in `core/registry` (`api/rfq_routes.py`, thin, over the service modules
`rfqs.py`, `rfq_responses.py`, `rfq_records.py`, `rfq_administration.py` and
`rfq_declaration.py`); the typed client (`core/registry-client`) carries a method for each,
and the buyer CLI's `market rfq` group (`core/buyer/src/core_buyer/rfq_cli.py`) drives them.
The flow appears in the system's map as
[`ARCHITECTURE.md`, "Requests for compute"](../../../docs/development/ARCHITECTURE.md#requests-for-compute).

## Owners and grants

Every RFQ operation is a version 3 request signed by the caller's own marketplace principal
and admitted by the registry's admission core, as its other signed routes are. The principal
that creates an RFQ or a response owns it. A buyer's key pair already identifies the buyer,
so there is no delegated signer, account namespace or permission flag; a person who knows only
an email login signs with the key the account service writes back at `market login`. A
changed key cannot carry its RFQs, so a buyer whose key is compromised closes and reposts
until principal rotation reaches the registry's RFQs.

Every RFQ write passes the registry's one write rule, `admit_write`, with accounts granted
([registry discovery, "Write admission"](../registry-discovery/architecture.md#write-admission)):
on a registry whose write gate is on, an authenticated account grants it as a write key does,
and on an open registry every signed write is admitted. The roles are fixed by the operation —
create, the deadline move, close, dismiss and select under `buyer`; respond and withdraw under
`seller`; an introduction's read and end under either; the searches and reads under the read
roles — so no admission mode or RFQ-scoped certificate exists. Any principal but the RFQ's
owner may respond, with no publisher record or listing: demand is answered by whoever can
supply it, not only by sellers already publishing to that registry.

## What each reader sees

RFQ search, the RFQ read and the declaration are signed reads from any self-generated key,
exactly as listing discovery is, with a read key too where the read gate is on. A web visitor
who is not signed in browses through an ephemeral key, or through the web application's
server signing for it. Unsigned public reads would make RFQs more open than listings and give
the identity specification public operations with a target; public reads for listings and
RFQs alike are an unowned gap in the [change index](../../changes/README.md).

What a reader sees follows its part in the RFQ, never whether it signed:

- **A search result** carries the published request without the note and without any party
  reference, so a list is safe to show.
- **The detail** carries the published request, the note (`null` when absent), the registry's
  identity, the RFQ id, its state (`open`, `closed`, `expired`, `taken_down`, derived from
  columns and the registry's clock), `version`, `respond_by`, `latest_respond_by` and
  `buyer_reference`. The buyer reference is opaque and scoped to that one RFQ, so a reader
  cannot link a buyer's RFQs, while a respondent can still bind its consent to the buyer it
  read.
- **The owner** also sees every response with its respondent's reference; **a respondent**
  sees its own response and introduction. A respondent reference is likewise opaque and
  scoped, and it is the one handle both parties hold, so withdraw and dismiss address a
  response by it.
- **A closed, expired or taken-down RFQ** reads as unknown to a non-party and leaves search;
  its parties keep their terminal history until the RFQ is purged.

The note is free text of at most 1,000 characters, so a request is not limited to what
listings can state — deposits, settlement preferences, anything the vocabulary lacks. Free
text in every list invites unrelated or offensive spam, so the note is in no search result and
no filter, the web application and the CLI render it only in an RFQ's detail, and reaching it
takes a read per RFQ. The detail's kind always carries the field, and the result's kind never
does ([`messaging.md`, "A message's kind fixes which fields it carries"](../../../docs/guidance/engineering/messaging.md#a-messages-kind-fixes-which-fields-it-carries)).

## The declaration derived from the listing schema

An RFQ states its need in the listing's own vocabulary, so supply and demand evolve together.
At startup a registry with RFQs on derives an RFQ declaration from its active filter
specification (`core_registry.rfq_declaration`) and serves it at `GET /rfqs/filter-spec`:

- **`requirements`** holds each property of `listing_shape.properties.listing_resource` whose
  schema is `integer`, `number`, `boolean`, or a `string` with an `enum`, but `region`, with
  the listing's own schema for it; the shape is closed. Open strings such as `cpu_type` are not
  requirements, since they compare with nothing; their substance goes in the note. A construct
  the derivation cannot read in an eligible property (`$ref`, `anyOf`, `oneOf`, `allOf`)
  refuses startup naming it, as does a requirement whose name contains `listing`, is no
  JSONPath member name, or is longer than 64 characters (`MAX_REQUIREMENT_NAME_LENGTH`): a
  requirement's name is a member of the path its search values are stored under, and the bound
  keeps every derived path within that column ([Search in the database](#search-in-the-database)). A list of types is refused only where it admits a requirement's type,
  so a nullable free-text string stays an open value.
- **`target_rate`** is the listing's `pricing.asking_rate` schema unchanged, present only where
  the listing schema declares it; the introductions profile declares none, so its declaration
  has no target rate and empty `requirements`.
- **The demand's own fields** are the registry's: `node_count`, `regions`, `start_window`,
  `term_seconds`, `respond_by` and `note`.

Every field is optional, so `{}` is an RFQ, and an object reused from the listing is whole
when present, as on a listing. Unknown fields and explicit nulls are refused, and no key names
the RFQ a listing. A quantity is a per-node minimum, a categorical value one exact value, and
an omitted field states no requirement. The checks JSON Schema cannot state — UTC instants,
`earliest` not after `latest`, region codes the snapshot knows — are the declaration's own
validator beside the schema, each problem naming its field as listing validation words them.

The declaration carries its own `version` and an ETag over its content, `derived_from: {id,
version, etag}` naming the listing specification, `rfq_shape` — the JSON Schema of an RFQ
body, so a typed client validates before sending — and its filters. The CLI's RFQ commands
compare `derived_from.id` with the schema identities the installed buyer domains declare
(`BuyerCapability.listing_schema_ids` in `market_core`), as buyer domain commands match a
registry's schema identity, and refuse a registry none of them reads.

The registry derives the declaration only with RFQs on, so a listing schema it cannot read
never stops a registry that serves no RFQ. A separate RFQ schema would drift from the listing
vocabulary, an operator-declared RFQ section beside the listing shape would be a second schema
to keep in step, and a family-grouped shape would make the registry load a domain's code; the
derivation needs none of them. The listing's own paths and filters are not reused as they
stand, since they read backwards for a seller and would name the RFQ a listing.

The terms are stated in canonical units
([`messaging.md`, "Values travel in canonical units"](../../../docs/guidance/engineering/messaging.md#values-travel-in-canonical-units)):
`target_rate` is a ceiling for one node's whole shape per hour, on the basis a listing's rate
has; `term_seconds` is in the listing's unit, so a seller compares it with its own maximum
duration, and the months or weeks a person thinks in are the clients' presentation; the start
window and `respond_by` are UTC instant strings, the form the listing's times take. Settlement
mechanism, dispute authority, deposits and payment schedules are not structured, since no
marketplace deal follows; a buyer states a preference in the note.

## Regions

A region is one concept with one name: an ISO 3166-1 alpha-2 country, a UN M49 area, or an
opaque region token, written as a bare string whose form gives its kind — two letters a
country, three digits an area, any other trimmed text of 1 to 64 characters with no control
character a token, such as a provider's `eu-central-1` or `Northern Virginia`. A two-letter or
three-digit value the packaged snapshot does not know is refused, since its form claims a
country or an area. An RFQ carries `regions`, 1 to 32 alternatives it would accept; an empty
list is refused, since an omitted one already states no requirement. A listing keeps its single
`region`, free text, so the RFQ's bare strings keep the listing field's type and aligning
listings changes values, not shape; typed `{kind, code}` objects would have changed it, and a
second name beside `region` would be two names for one concept
([`ARCHITECTURE.md`, "One name per concept"](../../../docs/development/ARCHITECTURE.md#one-name-per-concept)).

Countries and areas match by containment and a token only itself
([registry discovery, "Query-semantic concurrency"](../registry-discovery/architecture.md#query-semantic-concurrency)).
Most sellers are independent operators with no standard region codes, so the registry does not
tell a provider's code from a word: `Germany` is a token, not a refusal. Provider-qualified
codes, a separator-or-digit rule or a packaged list of cloud codes would each be engineering
for the major clouds, whose codes few sellers here use. The code tables are a snapshot of
CLDR's territory list and containment (`core/registry/src/core_registry/regions.json`, its
release and its Unicode License v3 notice beside it, regenerated byte for byte by
`core/registry/regions/generate.py` from the committed inputs), so search never depends on an
upstream service; CLDR's two-letter groupings that are not countries (`EU`, `EZ`, `UN`, `QO`)
are not regions.

## Searching in the seller's direction

Listing filters are written in a buyer's direction, so the declaration's filters are projected
into a seller's:

| Listing filter | RFQ filter |
|---|---|
| `in` over a categorical or boolean requirement | The same name and op over `requirements` |
| Any filter over a numeric requirement, whatever its op | A range, its bare name the upper bound — requests a seller's capacity covers — with `_min` and `_max` aliases, so `sla_min=90.0` finds RFQs requiring at least 90.0 |
| The asking-rate range | `target_rate` over `$.target_rate.amount`, a lower bound — buyers paying at least the seller's floor — with `target_rate_max`, both co-requiring `target_rate_asset` and `target_rate_period` |
| Settlement, escrow and oracle filters | Not projected |

The registry adds `node_count` and `term_seconds` as ranges with bare upper bounds, `region`
over `$.regions[*]` by containment, and `start_from` over `$.start_window.latest`, a lower
bound: "I can start on X" finds RFQs whose latest start is at or after X. Keeping each listing
filter's op would have left a numeric field such as `sla` exact; every numeric requirement is a
range instead.

An omitted field fails a specific filter (`on_missing: fail`), so a specific search returns
RFQs that state what it asks for, rather than flooding it with blank RFQs, and a seller finds
open-ended RFQs by browsing without that filter. `start_from` passes an RFQ with no `latest`,
which states no limit. The search evaluates the declaration's filters with the registry's own
evaluator over open RFQs, pages as listing search does — `limit` (50, at most 200) and
`offset`, newest first with the RFQ id breaking ties, `{items, count}` — and carries the
declaration's ETag as the signed `filter_spec_etag`, a stale one answered 412. How a filtered
search reaches its results is [Search in the database](#search-in-the-database).

## Search in the database

A filtered search asks the database for its candidates: a superset of the open RFQs its
filters pass, never omitting one. The registry's filter evaluator then decides every candidate
over its published body, and `count` and the page are taken over what it passes, in the
candidates' order, so a search answers exactly what evaluating every open RFQ would. A search
without filters counts and pages open RFQs in SQL and evaluates nothing. The search is
`Rfqs.search` (`core_registry.rfqs`) over its storage adapter, `RfqSearch`
(`core_registry.rfq_search`).

The evaluator is the one definition of what a filter means
([`implementation.md`, "One interpreter is definitive"](../../../docs/guidance/engineering/implementation.md#one-interpreter-is-definitive)).
The values the database narrows by are derived from it and never decide a match, so they may
be approximate — a float for an oversized integer or an exact decimal, a boolean as 1.0 — and
the one property they owe is the superset, which is tested where the whole filter lives. The
bodies a filtered search reads follow what its filters failing on a missing value match, never
the open RFQs whose stored values fail one. The cost is evaluating in Python what the database
has already narrowed, and reading every matching body to give `count`: maintainability is
preferred to speed at the registry's current scale, a preference to revisit if speed is needed.
An exact translation of filters into SQL would be a second definition of their meaning, needing
an exact decimal SQLite lacks, integers beyond 64 bits, and the evaluator's own rules copied — a
boolean passing a numeric range, a value of the wrong type failing a filter rather than
`on_missing` deciding it; exact SQL with a recheck would keep both paths and a rule for which
applies; and narrowing the RFQ contract to values with exact encodings would stop a
requirement's schema being the listing's own. A stored procedure could be the definitive
interpreter in another case; SQLite has none, and the evaluator is already the definitive
interpreter for listings.

RFQ search is narrowed in the database with no measured activation, apart from listing filters,
whose indexing waits on its own measured contract
([registry discovery, "Query-semantic concurrency"](../registry-discovery/architecture.md#query-semantic-concurrency)):
whoever may post sets the volume a search pays for, so a measured trigger would fire only after
a flood had slowed every search, and an RFQ's searchable content never changes after creation,
so its values are written once and never kept in step with republication. The narrowing is
expressed over the evaluator's `Criterion` and `FilterDecl`, not over RFQ fields, so listing
indexing may reuse it but need not, and none of listing search's own semantics — republication,
per-option lifecycle predicates, `not_in`, `exists` — is taken on.

### The search values

`rfq_search_values` (`rfq_id`, `path`, `text_value`, `text_key`, `number_value`,
`instant_value`) holds, for each distinct path the declaration's filters read, the values the
evaluator's own path resolution (`filter_eval.path_values`, JSON nulls dropped) yields from the
RFQ's published body, each in the column its filter's value type compares it in: text for a
string, an address or a region; a number for an integer, a number, or the decimal text the
evaluator parses (never a JSON number at a decimal path, which the evaluator drops); a naive UTC
instant for a `utc_instant`; and for a boolean its JSON spelling with its number. A path read
under several value types keeps each type's rows. For the RFQ

```json
{"requirements": {"gpu_model": "H100", "gpu_count": 8, "sla": 99.5, "static_ip": true},
 "node_count": 100, "regions": ["DE", "150", "eu-central-1"],
 "start_window": {"earliest": "2027-01-01T00:00:00Z", "latest": "2027-02-01T00:00:00Z"},
 "term_seconds": 15552000,
 "target_rate": {"amount": "18.50", "asset": "USD", "period": "hour"},
 "note": "Deposits by arrangement."}
```

the rows are:

| path | text_value | number_value | instant_value |
|---|---|---|---|
| `$.requirements.gpu_model` | `H100` | | |
| `$.requirements.gpu_count` | | 8.0 | |
| `$.requirements.sla` | | 99.5 | |
| `$.requirements.static_ip` | `true` | 1.0 | |
| `$.node_count` | | 100.0 | |
| `$.regions[*]` | `DE` | | |
| `$.regions[*]` | `150` | | |
| `$.regions[*]` | `eu-central-1` | | |
| `$.start_window.latest` | | | 2027-02-01 00:00:00 |
| `$.term_seconds` | | 15552000.0 | |
| `$.target_rate.amount` | | 18.5 | |
| `$.target_rate.asset` | `USD` | | |
| `$.target_rate.period` | `hour` | | |

`start_window.earliest`, which no filter reads, has no row, and neither has the note. The table
names no field and no domain, so a new requirement, a registry-owned field or another domain's
listing schema adds rows, never columns or tables. It names no declaration either: a registry
serves one filter specification and one schema identity
([registry discovery, "Discovery-schema authority"](../registry-discovery/architecture.md#discovery-schema-authority)), and
`rfq_search_state` records the declaration the rows belong to; a registry serving several RFQ
kinds at once would add the column in an additive migration. `path` holds 256 characters, which
PostgreSQL enforces, so a requirement's name is bounded at 64 and every derived path is at most
79 characters ([The declaration derived from the listing schema](#the-declaration-derived-from-the-listing-schema)).

A number, a stored value and a query bound alike, is projected by one map that never decreases
(`project_number`): a value within binary64's range rounds to the nearest float, one beyond the
largest float becomes `+infinity` or `-infinity`, which both engines store and order in a float
column, and an integer is compared before it is converted, since converting one past the largest
float raises — so an RFQ stating a 310-digit `gpu_count` is created and rebuilt like any other. A
boolean is 1.0 or 0.0, as Python compares it, so the evaluator's equality of `True`, `1` and
`1.0` and a numeric range passing a boolean both keep their candidates. A NaN has no number row,
since the evaluator never passes it in a range. Because the map never decreases, a range compared
inclusively at the float column, its exclusive bounds included, keeps every value the evaluator
passes, and extreme values become candidates the evaluator rejects.

Text is indexed by its key, not by itself: `text_key` is the SHA-256 of the text's UTF-8 bytes
in hex, written with each row, and the table is indexed on `(path, text_key)`,
`(path, number_value)`, `(path, instant_value)` and `rfq_id`. A PostgreSQL B-tree entry holds
about 2.7 KB, and a text a filter reads has no bound — an enumerated requirement's values are the
listing schema's, and the asking-rate asset is whatever the listing schema admits — so an index on
the text would refuse a long value's row at create and stop a rebuild over one stored before. Two
texts sharing a key would only add a candidate, which the evaluator decides. A bound on a text's
length in the declaration would push a storage limit into the RFQ's contract, and leave the
rebuild over RFQs stored before exposed.

A create refuses a body holding a text UTF-8 cannot encode — one holding a lone surrogate, such
as a region `"\ud800"`, which JSON's escapes and the region form admit — with `rfq_invalid`, as
it refuses NaN and the infinities, since no answer serving the RFQ could carry it. A stored RFQ
may still hold one, so the projection keeps such a text nowhere: neither database can store it,
and no search can name it, since no member a query parameter carries holds a lone surrogate, its
percent-escapes decoded as UTF-8 with invalid bytes replaced. The rebuild over stored RFQs
completes, and such an RFQ's other values are kept.

Other shapes were weighed. A row per scalar leaf of the body would be a second reader of the
body beside the evaluator's resolution, guessing a type for any value that parses and keeping
rows no filter reads. Typed columns on `rfqs` would need a migration per field. A queryable JSON
copy beside the evidence bytes, as listings keep `published_document`, has no general index on
SQLite, and on PostgreSQL a GIN index serves containment but no range, which needs an expression
index per path. JSON functions over the stored body scan inside the database with a branch per
dialect. Running the registry's Python inside the database — a SQLite application function in
`WHERE`, or PL/Python on PostgreSQL — runs once per open row, so the cost remains, and an index
needs values the database orders itself.

### The narrowing

`RfqSearch.candidates(criteria, now)` answers the ids of the RFQs open at `now`, newest first
with the RFQ id breaking ties, narrowed per criterion by `rfq_id IN (SELECT rfq_id FROM
rfq_search_values WHERE path = ? AND …)` through SQLAlchemy Core:

- an `in` over text, an address or a region by `text_key IN` its members' keys and `text_value
  IN` its members, a region first expanded in Python to the query value, its members and the
  areas containing it (`RegionTable.matched_by`, held equal to the evaluator's `matches`);
- an `in` over a boolean or a number by `number_value IN` its members' projections, and over an
  instant by `instant_value IN`;
- a range by its bounds projected as stored values are and compared inclusively, over
  `number_value`, or `instant_value` for a `utc_instant`; a bound projecting to no number, a NaN
  the evaluator's comparison passes, bounds nothing;
- a criterion passing on a missing value — `start_from`, or a `strict.<name>=false` override —
  admits, beside the RFQs holding a matching row, those holding no row at its path, and narrows
  only where every filter reading the path has its value type, since a row of another type
  would hide a value the evaluator finds missing; a `strict.<name>=true` override narrows as
  `fail`.

A criterion the values keep nothing for — `not_in`, `exists`, a range over text — narrows
nothing, and neither does a settlement option's lifecycle or asset criterion, which resolves
per option (`filter_eval.resolves_per_option`), nor, while such a criterion is in the search,
any criterion on an option's path, since the evaluator decides those against one and the same
option. The evaluator alone decides what is not narrowed. The search reads the candidates'
bodies 500 at a time, still open, since an RFQ may close between the two statements. Which
index or scan the database uses is its engine's plan, which nothing promises.

### One portable path

The table uses text, a binary64 float (SQLAlchemy's `Double`: `DOUBLE` on SQLite, `double
precision` on PostgreSQL) and the naive UTC `DateTime` the registry stores every time as, with
B-tree indexes, through SQLAlchemy Core, so the same SQL runs on SQLite and PostgreSQL;
approximation is harmless, so neither engine needs an exact type of its own. The registry's
integration suite runs on both. A storage engine with other means, such as a PostgreSQL adapter,
would implement `RfqSearch`'s three operations — `project`, `rebuild_if_stale`, `candidates` —
without the evaluator changing. `Rfqs` builds its `RfqSearch` from the session and declaration
it is given, so the two never disagree; since `rfqs` imports the adapter, an RFQ's open condition
and its published body are the model's (`Rfq.open_at`, `Rfq.published_request`), which both read.

### Writes, the rebuild and the purge

`Rfqs.create` writes an RFQ's search values in its creating transaction, and its searchable
content never changes after that: only `respond_by` moves, and no filter reads it. No migration
can compute an RFQ's rows, since `registry-migrate` reads only the database location and log
level
([`migrations.md`, "The command reads only the database location and log level"](../../../docs/guidance/engineering/migrations.md#the-command-reads-only-the-database-location-and-log-level)).
The revision creating the table seeds `rfq_search_state`, one row whose `declaration_etag` names
the declaration ETag the values were built under, null until they are first built. At startup,
with RFQs on, once custody has accepted its keyset and before `before_rfqs()` and any route,
`RfqSearch.rebuild_if_stale` compares the marker with the current declaration's ETag; when they
differ it deletes every value, projects every stored RFQ in every state, inserting 1,000 rows a
statement, and sets the marker, in one transaction on custody's engine, logging how many RFQs it
rebuilt under which ETag, or that the values are current. A failing rebuild rolls back and
refuses startup. One mechanism fills the values for RFQs stored before the table existed and
follows every later change of the filter specification; with RFQs off no declaration is derived
and nothing is rebuilt. Filling in the migration would need the filter specification and freeze
registry code into a migration; filling on the first search would make that search pay for every
RFQ; projecting only new RFQs would drop older ones from filtered results.

The marker covers the declaration alone: a change to how values are projected
(`project_value`, `search_rows`) that alters the rows needs the marker to change too, by a
revision clearing it or a marker covering the projection.

The deadline worker's purge deletes an RFQ's search values before the RFQ, beside its other
children. The foreign key from `rfq_search_values.rfq_id` declares no cascade, and none would
apply: the registry's SQLite connections enforce no foreign key.

## Only the deadline moves

A buyer may move an open RFQ's deadline within `latest_respond_by`, fixed at creation as the
creation time plus the configured horizon. Pending responses keep their consent, since a
respondent's preview showed the current and the latest deadline, so its consent covers the
whole interval. Any other change is a close and a repost: editing fields with terms revisions
and reconfirmation made every revision a new response anyway, so revisions bought only a
stable identifier. Closing may name a replacement — the same owner's RFQ in the same registry —
which each respondent then reads, so a repost is found. A passed deadline is terminal.

`version` is 1 at creation and is incremented by each write to the RFQ itself — a deadline
move, closure and takedown — and by no write to a response, so a respondent's activity never
makes the buyer's move stale. A move names the version it read. Version, ownership and the
deadline are checked inside the write transaction, which locks the RFQ's row first, so a stale
move or a race with closure cannot change the outcome.

## Consent bound to what was shown

A respondent submits a chosen contact and consents to share it with the buyer if selected; the
buyer submits its own and consents when it selects that response, which completes the
introduction with no further step. Each consenting write names what its sender was shown, and
the registry refuses it when that is no longer current:

```json
{"counterparty": "rp_9c41e0a7",
 "consent": true,
 "disclosed": {"retention": {"window_seconds": 2592000, "basis": "current_policy",
                             "scope": "introduction_record"},
               "latest_respond_by": "2027-02-25T00:00:00Z"},
 "contact": {"email": "capacity@provider.example"},
 "node_count": 40}
```

A changed counterparty is refused `rfq_counterparty_changed`; a changed retention disclosure,
or for a response a changed `latest_respond_by`, `stale_disclosure`. `consent` is the literal
`true`. A selection names the respondent's reference and the retention disclosure. A bare
consent flag would let a consent outlive what it consented to; binding it to the counterparty
and the disclosure makes the registry the check that what each party agreed to is what
happens.

The buyer may select several respondents; each introduction is private to its pair, and the
RFQ stays open until closed, expired or taken down. One response per respondent is pending per
RFQ, held by a partial unique index over pending responses (`ux_rfq_responses_one_pending`), an
insert's conflict refused, never by a check before the insert, which two concurrent requests
would both pass. A response may state a node count up to the RFQ's, or to an RFQ stating none
any count or none, an expression of interest; a count reserves nothing. Selection, withdrawal,
dismissal, closure and takedown each settle a pending response in one transaction under the
RFQ's lock, so exactly one applies when they race.

An agent acts through the CLI on its user's profile, which the registry cannot tell from the
user; what authorizes it is the workspace's permission, so an agent credential the registry
checks would need keys each device holds and protect nothing more. The CLI previews the
counterparty, the disclosure read from the descriptor and the contact, and asks to confirm;
without a terminal it takes them as explicit inputs (`--counterparty`, `--contact-file`,
`--consent`), echoes the disclosure it read, refuses sending anything when an input is missing,
and answers in JSON with `--json`, since refusing contact sharing without a terminal would
protect nothing. A stale-consent refusal is explained naming the part of the disclosure that
changed.

## Contacts in custody

A respondent's contact is held through introduction custody's `hold`, under the response id;
withdrawal, dismissal, closure and takedown `discard` it in the transaction settling the
response; selection `promote`s it beside the buyer's contact into a new introduction whose id
is the RFQ introduction's id; an introduction's read and end are custody's read and `end`
([introduction custody, "Held contacts"](../introduction-custody/architecture.md#held-contacts)).
No RFQ table holds a contact, and a respond's recorded answer carries none.

A third worker, `rfq_deadline`, discards the held contact of every pending response whose RFQ
has reached its deadline, every five minutes by default and at startup before any RFQ route is
served, so a contact is gone well within an hour of the deadline while the registry is healthy;
a pending response reads `expired` the moment the deadline passes, by the registry's clock.
Discarding contacts only when an RFQ is next read would keep them for an RFQ nobody reads again.
Close and the deadline worker settle pending responses through one step,
`rfq_deadline.settle_responses`. The same worker purges ended RFQs (below).

## The registry as custody's host

The registry implements custody's host contract, as the storefronts do, rather than running a
custody stack of its own (`core_registry.custody`):

- **Schema.** An Alembic revision creates custody's tables from custody's own statements, on
  SQLite and PostgreSQL ([introduction custody, "The schema and the store"](../introduction-custody/architecture.md#the-schema-and-the-store)),
  and the registry's integration suite runs on both databases through its PostgreSQL gate.
- **Keyset.** `REGISTRY_INTRODUCTION_CUSTODY_KEYSET`, the keyset's Tink JSON text, is a setting
  in the registry's secret profile beside its administrator key, as the storefronts take theirs
  in their Secret overlay. The settings validate it: with RFQs on, a missing or unusable keyset
  refuses the settings, naming the setting and never the keyset, and the composition receives
  the loaded keyset; a keyset lacking a key a stored contact names refuses startup naming the
  key ids. The keyset is no file mounted from a Secret of its own, as the registry's identity
  credential is: that credential is mounted because the identity specification keeps it from
  the configuration loader, which nothing asks of the keyset.
- **Retention.** `REGISTRY_INTRODUCTION_RETENTION_SECONDS`, 30 days by default, positive; the
  registry holds contacts as a party to neither side, so it offers no indefinite window.
- **Workers.** `introduction_retention`, `introduction_rekey` and `rfq_deadline`, each on its
  own timer reading the process time source, each with
  `/admin/lifecycle/<loop>/pause|resume|run-cycle|preview` behind the administrator key and its
  status in `/admin/status`. The registry's injected time (`TIME_SOURCE`, `POST /admin/time`)
  lets tests move the clock and step them. `RfqDeadline` repeats custody's lifecycle gate,
  lock, preview and status, since custody's own worker base is private to it.
- **Startup.** With RFQs on, the retention sweep runs until nothing is eligible, then one
  deadline cycle, before any RFQ route is served.
- **Restore redaction.** `registry-migrate --redact-restored-introductions [--preview]`, refusing
  a database not at the head, redacts every introduction and discards every held contact,
  closing every pending response as a takedown does, in one transaction, reading no keyset.
- **Operator deletion.** `DELETE /admin/introductions/{id}` redacts one introduction through
  custody, as on the storefronts, and converges on a repeat.

## The switch and wind-down

`REGISTRY_RFQS_ENABLED` is false by default in the service and true in the registry chart's
default values, an ordinary configuration value the chart passes through. Every registry hosting
RFQs would make every operator provision a keyset and hold contacts, and enabling RFQs from the
filter specification would join a vocabulary to a decision about holding contacts, so the switch
is its own setting. The keyset travels in the secret profile the chart already mounts; the chart
neither mounts it separately nor types it, since the service refuses a missing keyset at startup
([`helm.md`, "A chart's values schema types the chart's own values"](../../../docs/guidance/engineering/helm.md#a-charts-values-schema-types-the-charts-own-values)).

With RFQs on, the registry serves the RFQ routes and runs all three workers. With them off it
needs no keyset and no RFQ setting: the RFQ router is not mounted, so the admission core answers
every RFQ path with its signed 404 `operation_not_served`, `/rfqs/filter-spec` included, and the
descriptor states `{"offered": false}`
([registry discovery, "Self-description boundary"](../registry-discovery/architecture.md#self-description-boundary)).
A registry switched off winds down rather than refusing anything
([`implementation.md`, "Operator lifecycle controls"](../../../docs/guidance/engineering/implementation.md#operator-lifecycle-controls)):
it starts whatever custody still holds and keeps running the retention sweep and the deadline
worker, which need no keyset, with their controls, so no contact outlives the window its parties
were shown; re-encryption, which needs the keyset, does not run. Refusing to start over the
contacts it holds would need more guidance and administrator functions for a wind-down, and
running nothing would let contacts outlive their window. Turning RFQs back on sweeps before any
RFQ route is served. The administrator's RFQ routes stay served either way, since an RFQ and its
records remain until purged.

## Records for the administrator

The registry keeps the request record of each create — every value the signature covered, the
certificate included when the request carried one, the identity specification's evidence record
— in `rfq_write_records`, keyed to the RFQ and purged with it. The create's body is stored
verbatim as text and is the RFQ's only copy, parsed when served with the registry's fields laid
over it from columns; it is text, not a JSON column, because PostgreSQL's `jsonb` would reformat
the bytes the signature covers. The record and the body verify offline, so authorship of what was
published, the note included, never rests on the registry's word. Clients need no canonical JSON,
which would pin a canonicalizer for every record kept.

A respond or select body carries a contact and is never kept, so its signed message cannot be
evidence: the evidence record needs the exact body, and a digest proves only that some bytes were
signed. For each respond and select the registry keeps its own consent record instead, in
`rfq_consent_records`, keyed by the response and its kind and purged with it: the signer's
principal and account, the request ID, the signing instant, the counterparty named, the
disclosure echoed and that consent was given — the values it validated before acting. It is the
registry's attestation, not an offline-verifiable proof; the registry is the party that shares
the contact, so it trusts no one new. Keeping the signed bodies encrypted in custody beside the
contact would buy operator-independent proof of consent at the cost of custody's interface and a
reveal policy for bodies holding contacts. Close, the deadline move, withdrawal and dismissal
publish and disclose nothing, so they keep no record.

No party route serves a record: served to every reader, as listings serve theirs, a record would
disclose the buyer's principal and account and undo the opaque references. The administrator's
RFQ read returns them.

## Takedown

`POST /admin/rfqs/{rfq_id}/takedown`, behind the administrator key, settles the RFQ's pending
responses — `closed`, or `expired` once the deadline has passed — discarding their held contacts,
sets the state `taken_down`, increments `version`, ends the RFQ and frees the owner's open-RFQ
slot, in one transaction. Completed introductions stay: ending every introduction of an RFQ taken
down for its note would end honest pairs' access, and custody's operator deletion removes one
introduction where that is wanted. Parties see `taken_down`, distinct from `closed`; non-parties
see an unknown RFQ. No reason is recorded or shown. A takedown is final; no restore exists.
`GET /admin/rfqs/{rfq_id}` returns the RFQ, its stored body, its responses' states and the
records, never a contact. The procedure is the operator handbook's
["Taking an RFQ down"](../../../docs/operator-handbook.md#taking-an-rfq-down).

## Exact retries

| Route | Exact retry | Why |
|---|---|---|
| create | `RECORDED` | A create keyed by nothing has a read showing it applied: `rfq.list_own` |
| deadline move, close, withdraw, dismiss | `RECORDED` | Absolute setters are never rerun |
| respond | `RECORDED` | Its answer carries no contact; `rfq.responses.list_own` is its read |
| select | `RERUN` | A repeat is recognised by custody's introduction record, which `promote` answers; no contact is recorded |
| introduction read and end | `RERUN` | As on the storefronts |
| searches and reads | `RERUN` | |

The takedown is an administrator route behind the bearer administrator key: it is not signed,
carries no request ID and is not admitted by the admission core, so it declares no exact retry. It
converges on the RFQ's state instead, as custody's operator deletion does: a repeat locks the RFQ,
finds it taken down, answers the administrator's read and writes nothing. A signed operator route
could be recorded, but no administrator route has an operator identity to sign with.

After an answer of `exact_retry_outcome_unknown`, each party's own list shows whether its write
applied: `rfq.list_own` (the RFQ id, state, `respond_by`, `version`, creation time and
`request_id`) and `rfq.responses.list_own` (the response id, the RFQ id, state, node count,
creation time and `request_id`), each paged as search is and holding the caller's items in every
state until purge. `request_id` is the `Market-Request-ID` of the write that created the entry,
read from the create's request record or the respond's consent record, and only the entry's owner
sees it, so a caller knows exactly whether its write applied even beside an identical RFQ it
posted earlier. The CLI reports a create's request ID for that reason and offers no exact retry
of its own.

A selection's retry is answered as applied from custody's record before any check that governs
only whether a new selection may apply, the deadline and the current disclosure included. Each
`RERUN` mutation is proven by the identity specification's test: the request, a later write to the
same resource, then the request's exact retry, finding the later write intact.

## Bounds, caps and the purge

| Setting | Default | Bound |
|---|---|---|
| Default deadline | 30 days after creation | Within the horizon |
| `REGISTRY_RFQ_MAX_HORIZON_SECONDS` | 90 days | At least the default deadline; fixes `latest_respond_by` at creation |
| `REGISTRY_RFQ_MAX_OPEN_PER_PRINCIPAL` | 100 | Checked in the creating transaction |
| `REGISTRY_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL` | 100 | Checked in the creating transaction |
| `REGISTRY_RFQ_RETENTION_SECONDS` | 90 days after an RFQ ends | At least the introduction window |

Field bounds: the note at most 1,000 characters; `regions` 1 to 32; `node_count` 1 to 1,000,000;
`term_seconds` 3,600 to 315,360,000; requirements typed and closed; `target_rate`'s asset by the
listing schema's pattern; contacts by custody's validator. The caps catch runaway agents;
admission is what makes abuse costly.

Each cap is counted after the write locks the principal's stripe of `rfq_principal_locks`, a fixed
set of 1,024 rows the migration seeds, the principal mapped to one by the first eight bytes of its
SHA-256 digest (`lock_stripe`): one principal's writes serialize, so two creates racing at the cap
create one, the table never grows, and it holds no principal, so nothing of a principal outlives
the purge. A row per principal would outlive every purge, pruning it in the purge would keep the
identifier until then and need a deletion proven safe against a concurrent write, and PostgreSQL's
advisory locks would be a dialect branch.

`rfq_deadline` purges a closed, expired or taken-down RFQ, its responses and its records once the
retention has passed since it ended, no response is pending, and every introduction it authorizes
is redacted or deleted — read through custody's keyless predicate `is_unredacted`, so the registry
names no custody table. State kept for audit is retained by time and never leaves a reference
dangling ([`persistence.md`, "State kept for notification or audit is retained by time"](../../../docs/guidance/engineering/persistence.md#state-kept-for-notification-or-audit-is-retained-by-time)):
`replacement_rfq_id` carries no foreign key, since a replacement may be purged first, and the purge
clears a retained RFQ's replacement naming one it deletes. The introductions condition holds while
`introduction_retention` is paused, so an RFQ is never purged while custody holds a live
introduction the registry authorizes; the purge catches up when the sweep resumes. The startup
check that the RFQ retention is at least the introduction retention means that with both workers
running the condition never delays a purge. The purge leaves custody's tombstones, which custody's
own retention removes.

## The flow ends at the introduction

No price, payment, reservation or provisioning follows from an RFQ, a response or an introduction,
and the registry's tables hold none. The parties arrange any contract themselves, possibly through
a listing and a marketplace deal of their own.

## Current limits

- A listing's `region` is still free text, so listings and RFQs do not yet share region codes.
- Principal-owned RFQs do not survive a key rotation.
- A takedown records no reason; whether and how one is shown is an open question.
- Matching several known region formats, cities and cloud-region geography are unowned gaps.
- The registry's routes declare their operation, roles and exact retry in `RouteAdmission` and again
  in the typed client's `request_route`, with no route contract both sides read.
- The lanes grant their RFQ writes with the stack's write-scoped key, the parties' account
  certificates carried beside it, since every lane registry gates reads or leaves writes open;
  account-granted RFQ writes are proven in the registry's integration suite
  ([`testing.md`](testing.md)).
- The startup rebuild of the search values runs in one transaction before `/health` answers, so
  a rebuild longer than the registry chart's liveness probe allows, about a minute, would roll
  back on every restart; the present scale is far from it, as is the retention sweep's run before
  RFQ routes, which shares the exposure.
- A stored RFQ holding a lone surrogate, which a create refuses, fails every answer that serves
  its body — its detail, the administrator's read, and any search page holding it while it is
  open — since the registry renders its answers as UTF-8, until it is purged.

The roadmap's "Goal 9" names the changes that own the first two
([`ROADMAP.md`](../../../docs/development/ROADMAP.md)); the others are rows in the
[change index](../../changes/README.md).

## Related contracts

- [Registry discovery](../registry-discovery/spec.md)
- [Introduction custody](../introduction-custody/spec.md)
- [Marketplace identity](../marketplace-identity/spec.md)
- [Buyer orchestration](../buyer-orchestration/spec.md)
- [Test compatibility](../test-compatibility/spec.md)
