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
and awaits `migrate-registry-to-postgres`. The design read `marketplace-v0.4.0`, then the
latest release tag, which carried no RFQ table. `marketplace-v0.5.0`, tagged since, carries
the RFQ tables at `20261209_002_registry_introduction_custody`, the revision this change's
follows, and no search values; a 0.5.0 registry holding RFQs gains the empty tables and is
filled by the startup rebuild (D5), so no RFQ storage is owed a compatibility path.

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
at the registry's current scale, a preference to revisit if speed is needed later. The bodies a
filtered search parses and evaluates follow what its filters failing on a missing value match,
never the open RFQs whose stored values fail one; how the database reaches the candidates is its
engine's plan, with the value indexes there for it (D8).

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

`rfq_search_values (rfq_id, path, text_value, text_key, number_value, instant_value)`, created
by one migration and never altered for a field or a domain: a new requirement, a new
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
`(path, text_key)`, `(path, number_value)`, `(path, instant_value)` and `rfq_id`, where
`text_key` is a digest of `text_value` (D10). The deadline worker's purge deletes an RFQ's rows
before the RFQ, as it deletes the RFQ's other children; a declared cascade is not relied on,
since the registry's SQLite connections do not enforce foreign keys (11 F1).

A number, a stored value and a query bound alike, is projected by one map that never
decreases: a value within binary64's range rounds to the nearest float, and one beyond the
largest float becomes `+infinity` or `-infinity`, which both engines store and order in a float
column. An integer is never converted where its conversion would raise, so an RFQ stating a
310-digit `gpu_count`, or a `target_rate.amount` past 1.8e308, is created and rebuilt like any
other. A non-finite value in a body, such as a JSON `NaN`, has no number row: the evaluator never
passes it in a range. Because the map never decreases, a range compared inclusively at the float
column, its exclusive bounds included, keeps every value the evaluator passes; extreme values
become candidates the evaluator rejects (11 F2).

Each criterion's narrowing is generated from its `Criterion`: a region expands in Python to the
query value, its members and the areas containing it, and narrows by `IN`; a range narrows by its
bounds, projected and compared as above. The query narrows from the table, `rfq_id IN (SELECT
rfq_id FROM rfq_search_values WHERE path = ? AND …)` per criterion; which index or scan the
database uses to evaluate it is the engine's plan, which this change does not promise (11 F3). A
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
SQLAlchemy Core; the same SQL runs on both. D2 makes approximation harmless — rounding, and a
magnitude beyond binary64 projected to an infinity (D3) — so neither engine
needs an exact type of its own. The registry's integration suite proves it on both through its
`dialect` fixture and `make test-registry-postgres`. Rejected: per-dialect paths now, which D3
leaves to a later adapter; SQLite alone, leaving PostgreSQL unproven.

### D5 — Search values are filled and rebuilt at startup, under a marker of the declaration

`registry-migrate` reads only the database location and log level
([`migrations.md`, "The command reads only the database location and log level"](../../../../docs/guidance/engineering/migrations.md#the-command-reads-only-the-database-location-and-log-level)),
so no migration can compute an RFQ's rows. The migration creates the empty table and a marker
of the declaration ETag the rows were built under, initially none. At startup, with RFQs on, a
registry whose marker differs from the current declaration's ETag rebuilds every stored RFQ's
rows, and sets the marker, in one transaction before any RFQ route is served, as the retention
sweep runs first. One mechanism fills the table after the upgrade, so RFQs stored before it are
found, and follows every later change of the filter specification. Every stored RFQ is
rebuilt, so every RFQ has rows under the current declaration. A create writes its rows in its
own transaction. With RFQs off no declaration is derived and nothing is rebuilt. Planning made
the marker a single row the migration seeds, `rfq_search_state.declaration_etag`, null until the
first rebuild: a deterministic system row
([`persistence.md`, "Schema changes"](../../../../docs/guidance/engineering/persistence.md#schema-changes)),
which reads one value rather than every row's, and which an RFQ-less registry carries too, so a
registry with no RFQ still records the declaration it was last started under.

No compatibility path is owed: `marketplace-v0.4.0` carried no RFQ, and a registry of
`marketplace-v0.5.0`, or one built from `dev`, holding RFQs is filled by the same startup
rebuild, which stays the permanent path rather than one to retire.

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
  64 bits, an integer and a decimal beyond binary64's range both stored and as a bound,
  decimals beside a bound, and values whose type stopped matching after the declaration
  changed; and a create and a startup rebuild over RFQs stating values beyond binary64, and over
  an RFQ stating a text beyond a PostgreSQL index entry (D10).
- **Search behaviour**, application integration through the typed client: the existing RFQ
  search cases keep passing, a registry restarted under a changed filter specification
  rebuilds the rows before any RFQ route answers, and an RFQ the deadline worker purges leaves
  no search value, on SQLite and PostgreSQL.
- **Cost**, a deterministic count rather than a timing: of N open RFQs none of which match, a
  filtered search hands the evaluator no body; with k matching, k and the bound fringe. The
  count proves the cost this change bounds, the bodies parsed and evaluated, not the database's
  access plan.

The evaluator's own tests keep proving filter meaning. No lane changes: `e2e_buyer_rfq`'s
search by region and start keeps covering the flow. Rejected: a random equivalence corpus
through both paths, which proves the evaluator again; benchmarks with an SLO, declined in D1; a
query-plan or rows-visited assertion (11 F3), because a criterion passing on a missing value
admits every open RFQ lacking the path whatever the indexes, PostgreSQL's planner chooses
sequential scans on test-sized tables whatever indexes exist, and SQLite's `EXPLAIN QUERY PLAN`
output changes between versions, so the check would flake or prove nothing about production.

### D9 — A requirement's name is at most 64 characters

A requirement's name is a filter name and a member of the path its search values are stored
under, `$.requirements.<name>`, which `rfq_search_values.path` holds as a 256-character string;
PostgreSQL enforces that length, SQLite does not. The derivation bounded a name only by its
form, so a listing property of more than 241 characters derived a declaration whose creates
failed on PostgreSQL (21 F1). The derivation refuses a requirement name longer than 64 characters,
refusing startup naming the property as it refuses a name that is no identifier, so every
derived path is at most 79 characters and the table keeps D3's form. Rejected: an unbounded
path with a digest column indexed in its place, which admits any name at the cost of a column
and a predicate only that edge needs; and an unbounded path alone, which moves the limit to
PostgreSQL's B-tree entry size, about 2.7 KB, without removing it. A text value is not bounded;
D10 indexes it by a digest instead.

### D10 — Text is indexed by its digest

A PostgreSQL B-tree entry holds about 2.7 KB, and a text value a filter reads has no bound: an
enumerated requirement's values are the listing schema's, and `target_rate.asset` is the
listing's asking-rate asset as its schema declares it, which a forked schema may leave any
string. Indexed as `(path, text_value)`, an RFQ stating a text beyond that size passed its
declaration's check and then failed to be created on PostgreSQL, and a rebuild over one
stored before would stop the registry's startup (28 F1). `rfq_search_values` holds beside
`text_value` its key, `text_key`, the SHA-256 of its UTF-8 bytes in hex, computed in Python
as the row is written, and is indexed on `(path, text_key)` in place of `(path, text_value)`.
A text or region criterion narrows by `text_key IN` its members' keys and `text_value IN` its members,
the same SQL on both databases; two texts sharing a key would only add a candidate, which the
evaluator decides (D2), so the superset holds. Every text an admitted schema allows is stored,
found and rebuilt, and the declaration's contract is unchanged. Rejected: a bound on a text's
length in the declaration, which would push a storage limit into the RFQ's contract, need a
check at the RFQ body for a schema the derivation cannot read a length from, and leave a
rebuild over RFQs stored before exposed; and recording the limit as a fact, which leaves an
admitted schema's RFQs unstorable.

### D11 — A create refuses a text UTF-8 cannot encode, and the projection keeps none

JSON's escapes admit a lone surrogate, such as `"\ud800"`, and the RFQ's stored body keeps it
escaped, but UTF-8 cannot encode it, so neither its key (D10) nor `text_value` can be written on
either database. A region admits one: its form refuses control characters, category `Cc`, and a
lone surrogate is `Cs`. An RFQ stating one in `regions` passed its declaration's check and failed
its create, and a 0.5.0 registry, which accepts the same region, would hold RFQs over which the
startup rebuild stops the upgraded registry (36 F1). No answer can carry such text either: the
registry renders its answers as UTF-8, so an RFQ holding one, once stored, fails its detail, the
administrator's read and every search page holding it until it is purged.

`Rfqs._parse_body` refuses a body holding a lone surrogate anywhere, with `rfq_invalid` and the
problem `<root>: a text holds a lone surrogate`, as it refuses NaN and the infinities, which no
JSON answer can carry; it narrows the accepted contract only by RFQs no reader could be shown.
The projection keeps such a text nowhere, so the rebuild over RFQs stored before completes: no
search can name it, since no member a query parameter carries holds a lone surrogate, its
percent-escapes decoded as UTF-8 with invalid bytes replaced, so no member equals it, the
evaluator never passes it, and keeping no row for it loses no candidate (D2). Such a stored RFQ
still fails every answer serving its body, a defect that predates the change and is an unowned
row in the change index. Rejected: the projection's skip alone, which commits the RFQ whose
create then answers 500 and breaks every search page holding it, where the create failed before
its commit; the refusal alone, which leaves the rebuild over RFQs stored before exposed; and an
escaped form of such text in `text_value`, `text_key` and the query's members, a second
representation in the projection and the narrowing for text no search can name.

### Implementation cadence

One round of everything, in one session, before closeout: the migration with the table, its
indexes and the marker; the storage adapter's projection and narrowing; `Rfqs.create` and
`Rfqs.search` on it; the rebuild at startup; and D8's proofs.

## Open Questions

None. Listing regions' questions are `name-listing-regions-by-code`'s.

## Verification

D8's three proofs, on SQLite and PostgreSQL, with `make test-registry-postgres` running every
PostgreSQL variant and none skipped.

## Implementation notes

What implementation settled beside the decisions, and why, kept from the sections' notes at
closeout.

- **Where the adapter sits.** `RfqSearch(session, declaration)` is built by `Rfqs.__init__`
  from the session and declaration it is given, so the two never disagree. A fresh-context check
  suggested injecting it through the constructor; declined, since no test replaces it (the cost
  count's seam is the evaluator) and a later storage adapter is a change of its own. Because
  `rfqs` imports the adapter, the RFQ's open condition and published body moved to the model
  (`Rfq.open_at`, `Rfq.published_request`, with `wire_instant`), which the same check called
  service rules in the persistence model; declined, since the model's docstring already defines
  the RFQ's state and its published body from its columns.
- **The rebuild.** It takes the declaration from the adapter's constructor, answers how many
  RFQs it rebuilt or `None`, inserts in batches of 1,000 and commits its own transaction. It runs
  on custody's engine after custody opens: a rebuild before custody's keyset checks would rewrite
  every RFQ's values in a process about to refuse startup, and a third engine was one more than
  the composition needs. It is synchronous, before `/health` answers, so a rebuild longer than the
  chart's liveness probe allows (about 55 seconds) would roll back on every restart; the retention
  sweep before RFQ routes shares that exposure, and D2 accepts the present scale. It is keyed on
  the declaration's ETag alone, so a later change to the projection that alters the rows needs the
  marker changed too.
- **The narrowing.** Which criteria resolve per option is one predicate,
  `filter_eval.resolves_per_option`, and the regions a query finds are `RegionTable.matched_by`,
  held equal to `matches`, so a change to the evaluator's per-option names or its region match
  moves the narrowing with it. Every criterion on an option's path is skipped while a per-option
  criterion is in the search, since the evaluator decides them against one option. A
  pass-on-missing criterion narrows only where every filter reading its path has its value type.
  `Rfqs._open_rfqs` re-checks `open_at(now)` when it reads the candidates' bodies, since the two
  are separate statements. Declined: a floor on generated `strict.` overrides in the superset
  test, since the seed is fixed, both ways occur, and a floor would pin the generator's draws.
- **Tests.** The plan's `_LosesItsRecord` fails after the handler commits, so a create rolled
  back is shown by a session whose commit never lands (`_StopsBeforeCommit`). The startup cases
  seed RFQs through the service module rather than `POST /rfqs`, since the restart case's RFQs
  state a requirement the shipped declaration refuses. The listing case beside RFQ search asserts
  answers only; that search is narrowed is shown by the counts. Running pytest by hand with
  `-p no:logging` breaks `test_migrations.py`'s `caplog` case; the make targets do not pass it.
- **Found beside the change, not fixed.** The replay store's engine the registry's lifespan
  creates is never disposed, which predates the change, an RFQ stored before the refusal of
  D11, holding a lone surrogate, fails every answer serving its body, and a body's number
  literal beyond binary64, such as `1e400`, is stored as an infinity no answer can carry; all
  three are unowned rows in the change index.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 | `openspec/specs/registry-discovery/spec.md`, "Pushdown remains semantic rather than physical", by the archive's merge; `openspec/specs/registry-discovery/architecture.md`, [Query-semantic concurrency](../../../specs/registry-discovery/architecture.md#query-semantic-concurrency), its pushdown paragraph; `openspec/specs/buyer-compute-rfqs/architecture.md`, [Search in the database](../../../specs/buyer-compute-rfqs/architecture.md#search-in-the-database) (RFQ search apart from listings), [Searching in the seller's direction](../../../specs/buyer-compute-rfqs/architecture.md#searching-in-the-sellers-direction) (its pointer to the new section) and [Current limits](../../../specs/buyer-compute-rfqs/architecture.md#current-limits) (the search limit removed) |
| D2 | `openspec/specs/buyer-compute-rfqs/spec.md`, "RFQ search is narrowed in the database and decided by the evaluator", by the archive's merge; `openspec/specs/buyer-compute-rfqs/architecture.md`, [Search in the database](../../../specs/buyer-compute-rfqs/architecture.md#search-in-the-database), with the preference of maintainability over speed as its stated trade-off; the principle to `docs/guidance/engineering/implementation.md`, [One interpreter is definitive](../../../../docs/guidance/engineering/implementation.md#one-interpreter-is-definitive) |
| D3 | `openspec/specs/buyer-compute-rfqs/spec.md`, "An RFQ's search values follow the current declaration", by the archive's merge; `openspec/specs/buyer-compute-rfqs/architecture.md`, [The search values](../../../specs/buyer-compute-rfqs/architecture.md#the-search-values), [The narrowing](../../../specs/buyer-compute-rfqs/architecture.md#the-narrowing), [One portable path](../../../specs/buyer-compute-rfqs/architecture.md#one-portable-path) (the adapter) and [Writes, the rebuild and the purge](../../../specs/buyer-compute-rfqs/architecture.md#writes-the-rebuild-and-the-purge) (the purge's delete) |
| D4 | `openspec/specs/buyer-compute-rfqs/architecture.md`, [One portable path](../../../specs/buyer-compute-rfqs/architecture.md#one-portable-path) |
| D5 | `openspec/specs/buyer-compute-rfqs/spec.md`, "An RFQ's search values follow the current declaration", by the archive's merge; `openspec/specs/buyer-compute-rfqs/architecture.md`, [Writes, the rebuild and the purge](../../../specs/buyer-compute-rfqs/architecture.md#writes-the-rebuild-and-the-purge) |
| D6 | `docs/development/ROADMAP.md`, Goal 9's gap table, split at the design review's triage (11 F5); `openspec/changes/README.md`, Goal 9's campaign, whose row for `name-listing-regions-by-code` lands with its proposal |
| D7 | `openspec/specs/buyer-compute-rfqs/architecture.md`, [The search values](../../../specs/buyer-compute-rfqs/architecture.md#the-search-values) |
| D8 | `openspec/specs/buyer-compute-rfqs/testing.md`, [Search narrowing](../../../specs/buyer-compute-rfqs/testing.md#search-narrowing) |
| D9 | `openspec/specs/buyer-compute-rfqs/spec.md`, "The RFQ declaration is derived from the listing schema", by the archive's merge of the delta; `openspec/specs/buyer-compute-rfqs/architecture.md`, [The declaration derived from the listing schema](../../../specs/buyer-compute-rfqs/architecture.md#the-declaration-derived-from-the-listing-schema) and [The search values](../../../specs/buyer-compute-rfqs/architecture.md#the-search-values) |
| D10 | `openspec/specs/buyer-compute-rfqs/architecture.md`, [The search values](../../../specs/buyer-compute-rfqs/architecture.md#the-search-values), its account of the table's indexes, and [The narrowing](../../../specs/buyer-compute-rfqs/architecture.md#the-narrowing) |
| D11 | `openspec/specs/buyer-compute-rfqs/architecture.md`, [The search values](../../../specs/buyer-compute-rfqs/architecture.md#the-search-values) and [Current limits](../../../specs/buyer-compute-rfqs/architecture.md#current-limits) (an RFQ stored before the refusal); `openspec/specs/buyer-compute-rfqs/testing.md`, [Search narrowing](../../../specs/buyer-compute-rfqs/testing.md#search-narrowing); `openspec/changes/README.md`, "Unowned work found by `search-rfqs-in-the-database`" |
| Implementation notes | The rebuild's exposure to the liveness probe: `openspec/specs/buyer-compute-rfqs/architecture.md`, [Current limits](../../../specs/buyer-compute-rfqs/architecture.md#current-limits); the marker covering the declaration alone: [Writes, the rebuild and the purge](../../../specs/buyer-compute-rfqs/architecture.md#writes-the-rebuild-and-the-purge); the undisposed replay engine and the RFQ stored before D11's refusal: `openspec/changes/README.md`, "Unowned work found by `search-rfqs-in-the-database`" |
| Goal 9 (roadmap currency) | `docs/development/ROADMAP.md`, [Goal 9](../../../../docs/development/ROADMAP.md#goal-9--let-buyers-request-compute-and-be-introduced-to-sellers-who-can-supply-it): its current state names RFQ search narrowed in the database and decided by the evaluator, this change's gap row removed, leaving `name-listing-regions-by-code`'s, and the accepted limitation on search removed |
| Campaign index currency | `openspec/changes/README.md`, Goal 9's campaign: this change's row `in closeout`, its Notes what it delivered and where it was promoted, its link to the archived directory; the campaign's graph unchanged; a new "Unowned work found by `search-rfqs-in-the-database`" table |
