# Design: search-rfqs-in-the-database

## Context

`Rfqs.search` (`core/registry/src/core_registry/rfqs.py`) selects every open RFQ in SQL,
parses each stored body, evaluates the RFQ declaration's filters on it with the registry's
filter evaluator (`core_registry.api.filter_eval.evaluate_all`), and counts and pages in
Python. The only indexes on `rfqs` are by creation time and by owner. Every filtered search
therefore reads and evaluates every open RFQ.

Who posts RFQs is not bounded: RFQ writes grant to any authenticated account on a
write-gated registry and to any signed key on an ungated one, the default
(`REGISTRY_REQUIRE_WRITE_API_KEY=false`). The per-principal cap of 100 open RFQs bounds no
total. So the volume a search pays for is set by whoever posts, not by a workload. Listing
search has the same shape (`api/listing_routes.py`), but listing writes never grant to
accounts, and `index-registry-filters` keeps their indexing deferred behind a measured
PostgreSQL workload.

An RFQ's searchable content never changes after creation: only `respond_by` moves, and no
filter reads it. Its body is kept verbatim as text, the only copy, because it is the evidence
an RFQ's create record verifies against (buyer compute RFQs, "Records for the
administrator"). The declaration is derived from the listing schema at startup, so an
operator replacing the filter specification changes the declaration's filters while stored
RFQs remain.

Deployed registries run SQLite; PostgreSQL is proven in CI (`make test-registry-postgres`)
and awaits `migrate-registry-to-postgres`. The release read for compatibility is
`marketplace-v0.4.0`, the latest release tag: it carried no RFQ table, so no RFQ storage is
owed a migration or compatibility path.

The design was settled with the owner on 2026-12-13. The discussion numbered the
declaration column 3a and the proof 11; they are D7 and D8 below. Listing regions, the
proposal's second item, were split into `name-listing-regions-by-code` (D6), whose
open questions the discussion's decisions 7 to 10 became.

## Decisions

### D1 — RFQ search moves into the database, apart from listings and with no measured activation

RFQ search is narrowed in the database now, specifically for RFQs. Listing evaluation and
`index-registry-filters`, with its measured PostgreSQL activation condition, are unchanged.
`registry-discovery`'s "Pushdown remains semantic rather than physical" is restated so its
measured activation contract governs listing filters, and `buyer-compute-rfqs` states how RFQ
search is narrowed.

No measurement is needed because RFQ volume is adversary-controlled: a p95 trigger would fire
only after a flood had slowed every search. RFQ content is immutable, so its search values are
written once and never kept in step with republication, which makes the work small where
listings' would not be. The narrowing of a criterion is expressed over the evaluator's
`Criterion` and `FilterDecl`, not RFQ field names, so `index-registry-filters` can reuse it
but need not, and none of the listing-only semantics — republication, rows rebuilt from
carriers, per-option correlation of lifecycle predicates, `not_in`, `exists` — is taken on.

Rejected:

- A generic mechanism built now for listings too: it designs listing indexing without its
  measurements and before PostgreSQL is deployed, which `index-registry-filters` declines.
- Folding RFQs into `index-registry-filters`: Goal 9's limitation would wait on
  `migrate-registry-to-postgres` and its external infrastructure.
- Measuring first: a benchmark and an SLO say little about a volume an adversary sets.
- Deferring: the owner settled on 2026-11-27 that RFQs gain database search in this change.

### D2 — The database narrows; the evaluator decides

A filtered RFQ search asks the database for candidates: a superset of the open RFQs the
filters pass, never omitting one. The registry's filter evaluator then decides every
candidate over its published body, and `count` and the page are taken over what it passes. A
search without filters counts and pages in SQL and evaluates nothing.

One interpreter is definitive for a filter's meaning: the Python evaluator. The SQL side is
derived from it and never decides a match, so its values may be approximate — a float for an
oversized integer or an exact decimal, a boolean as 1.0 — and its correctness is one
property, the superset, which is tested where the full filter lives. SQL testing is harder
than testing the evaluator, and the narrowing can be derived again from the Python side at any
time. The cost is evaluating in Python what the database has already narrowed, and a filtered
search reads every matching body to give `count`; the owner values maintainability over speed
at the registry's current scale, a preference to revisit if speed is needed later. Cost follows
what matches, never the open RFQs that fail a narrowing filter.

Rejected:

- Exact SQL translation: two definitions of filter meaning, an exact decimal SQLite lacks,
  integers beyond 64 bits, and the evaluator's quirks (a boolean passing a numeric range; a
  value of the wrong type failing a filter rather than `on_missing` deciding it) to copy.
- A hybrid of exact SQL and a recheck: both code paths and a rule for which applies.
- Narrowing the RFQ contract so values fit exact encodings: a requirement's schema would
  stop being the listing's own (`add-buyer-compute-rfqs` D4), and the quirks remain.
- A database stored procedure as the definitive interpreter, which the evaluator would call:
  admissible in another case, not taken here; SQLite has none, and the evaluator already is
  the definitive interpreter for listings.

### D3 — One fixed table of search values, written and narrowed by Python

`rfq_search_values (rfq_id, path, text_value, number_value, instant_value)`, created by one
migration and never altered for a field or a domain: a new requirement, a new
registry-owned field, or another domain's listing schema adds rows, never columns or tables.
For each distinct path among the declaration's filters, the registry stores the values the
evaluator's own path resolution yields from the RFQ's published body, each typed as that
path's filter narrows it. For the RFQ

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

`start_window.earliest`, which no filter reads, has no row. The table is indexed on
`(path, text_value)`, `(path, number_value)`, `(path, instant_value)` and `rfq_id`, and its rows
cascade with their RFQ. Each criterion's narrowing is generated from its `Criterion`: a region
expands in Python to the query value, its members and the areas containing it, and narrows by
`IN`; a range narrows by its bounds, widened at a float column so no exact match is lost. The
query drives from the table, `rfq_id IN (SELECT rfq_id FROM rfq_search_values WHERE path = ?
AND …)` per criterion, so it reads what it narrows to rather than probing every open RFQ. A
criterion passing on a missing value — `start_from`, or a `strict.<name>=false` override —
admits RFQs with no usable value for the path or a matching one, which keeps every RFQ the
evaluator passes.

Storage sits behind an adapter: `project` writes an RFQ's rows, `rebuild_if_stale` keeps
them under the current declaration (D5), and `candidates` returns the candidate RFQ ids among
open RFQs, newest first with the RFQ id breaking ties. A storage engine with other means, such
as a PostgreSQL adapter after `migrate-registry-to-postgres`, implements the same operations
without the evaluator changing.

Rejected:

- A row per scalar leaf of the body, independent of the declaration: a second reader of the
  body beside the evaluator's resolution, typed columns guessed for any value that happens to
  parse, and rows no filter reads.
- Typed columns on `rfqs` for the registry's own fields beside a side table: a migration per
  field and filter knowledge in SQL.
- A queryable JSON copy beside the evidence bytes, as listings keep `published_document`
  beside `publication.body_base64`: on SQLite, which production runs, a JSON column has no
  general index, so a search scans every open RFQ; on PostgreSQL a GIN index serves
  containment but no range, and a range needs an expression index per path, a migration per
  field.
- JSON functions over the stored body: an unindexed scan inside the database and a dialect
  branch.
- Running the registry's Python inside the database — a SQLite application function in
  `WHERE`, or PL/Python on PostgreSQL: it runs once per open row, so the cost this change
  removes remains; an index needs values the database orders itself. PL/Python is an untrusted
  language needing a superuser, which managed services may not offer, and couples each release
  to database functions; the note is in `migrate-registry-to-postgres`.

### D4 — One portable path on SQLite and PostgreSQL

The table uses text, a float (`REAL` on SQLite, `double precision` on PostgreSQL), and the
naive UTC `DateTime` the registry stores every time as, with B-tree indexes, through
SQLAlchemy Core; the same SQL runs on both. D2 makes approximation harmless, so neither engine
needs an exact type of its own. The registry's integration suite proves it on both through its
`dialect` fixture and `make test-registry-postgres`. Rejected: per-dialect paths now, which D3
leaves to a later adapter; SQLite alone, leaving PostgreSQL unproven.

### D5 — Search values are filled and rebuilt at startup, under a marker of the declaration

`registry-migrate` reads only the database location and log level
([`migrations.md`, "The command reads only the database location and log level"](../../../docs/guidance/engineering/migrations.md#the-command-reads-only-the-database-location-and-log-level)),
so no migration can compute an RFQ's rows. The migration creates the empty table and a marker
of the declaration ETag the rows were built under, initially none. At startup, with RFQs on, a
registry whose marker differs from the current declaration's ETag rebuilds every stored RFQ's
rows, and sets the marker, in one transaction before any RFQ route is served, as the retention
sweep runs first. One mechanism fills the table after the upgrade, so RFQs stored before it are
found, and follows every later change of the filter specification. Every stored RFQ is
rebuilt, so every RFQ has rows under the current declaration. A create writes its rows in its
own transaction. With RFQs off no declaration is derived and nothing is rebuilt. Whether the
marker is a single row the migration seeds
([`persistence.md`, "Schema changes"](../../../docs/guidance/engineering/persistence.md#schema-changes))
or a column on the rows is planning's.

No compatibility path is owed: `marketplace-v0.4.0` carried no RFQ. A registry built from
`dev` or the untagged 0.5.0 holding RFQs is filled by the same startup rebuild.

Rejected: filling in the migration, which needs the filter specification and freezes registry
code into a migration; filling on the first search, which makes that search pay for every RFQ;
projecting only new RFQs, which drops older ones from filtered results.

### D6 — Listing regions are their own change

Naming listing regions by the codes RFQs use moves to `name-listing-regions-by-code`, in Goal
9's campaign, `ready for design`, with no dependency; its orchestrator makes its proposal's
worktree. It spans `registry-discovery`'s listing schema, `storefront-publication`,
`resource-pool-management`, both storefronts and the operator handbook, and carries all the
compatibility owed to `marketplace-v0.4.0`'s free-text regions — retained listings, pool tags
such as `eu`, buyers' existing queries — while this change owes none. Each half closes out on
its own. Its proposal, as approved: the compute filter specification's `region` filter matches
by containment and `listing_resource.region` takes a region's form, as a new schema version;
whether publication refuses a code the table does not know, and where; whether the storefronts
check the pool tag's form; the introductions profile's `region` filter; and the path owed to the
released form. Rejected: keeping it here, which puts a second acceptance boundary and the only
compatibility work into a change that otherwise owes none; dropping it to an unowned gap, which
leaves Goal 9 an unowned gap; keeping only the schema half, which publishes unknown codes with
no signal to their seller.

### D7 — The search values carry no declaration column

A registry serves one filter specification and one schema identity (registry discovery,
"Discovery-schema authority"), and D5's marker records the declaration the rows belong to. A
registry serving several RFQ kinds at once would be its own boundary change, which adds the
column in an additive migration. Rejected: adding it now, unused.

### D8 — The superset property is the proof, and cost is counted

- **The superset property**, library integration over the RFQ service module on SQLite and
  PostgreSQL through the `dialect` fixture: for generated RFQ documents and criteria, every
  RFQ the evaluator passes is a candidate — across every value type, bounds inclusive and
  exclusive, `on_missing` both ways, `strict.` overrides, a boolean in a range, an integer beyond
  64 bits, decimals beside a bound, and values whose type stopped matching after the
  declaration changed.
- **Search behaviour**, application integration through the typed client: the existing RFQ
  search cases keep passing, and a registry restarted under a changed filter specification
  rebuilds the rows before any RFQ route answers.
- **Cost**, a deterministic count rather than a timing: of N open RFQs none of which match, a
  filtered search hands the evaluator no body; with k matching, k and the bound fringe.

The evaluator's own tests keep proving filter meaning. No lane changes: `e2e_buyer_rfq`'s
search by region and start keeps covering the flow. Rejected: a random equivalence corpus
through both paths, which proves the evaluator again; benchmarks with an SLO, declined in D1.

### Implementation cadence

One round of everything, in one session, before closeout: the migration with the table, its
indexes and the marker; the storage adapter's projection and narrowing; `Rfqs.create` and
`Rfqs.search` on it; the rebuild at startup; and D8's proofs.

## Open Questions

None. Listing regions' questions are `name-listing-regions-by-code`'s.

## Verification

D8's three proofs, on SQLite and PostgreSQL, with `make test-registry-postgres` running every
PostgreSQL variant and none skipped.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 | `openspec/specs/registry-discovery/spec.md`, "Pushdown remains semantic rather than physical"; `openspec/specs/buyer-compute-rfqs/architecture.md`, "Searching in the seller's direction" and "Current limits" |
| D2 | `openspec/specs/buyer-compute-rfqs/spec.md` and its `architecture.md`; the single-interpreter principle to `docs/guidance/engineering/implementation.md` |
| D3, D4, D5, D7 | `openspec/specs/buyer-compute-rfqs/spec.md` and its `architecture.md`, a new "Search in the database" |
| D6 | `openspec/changes/README.md`, Goal 9's campaign; `docs/development/ROADMAP.md`, Goal 9's gap table |
| D8 | `openspec/specs/buyer-compute-rfqs/testing.md` |
| Goal 9 | `docs/development/ROADMAP.md`, Goal 9: the accepted limitation on search lifted |
