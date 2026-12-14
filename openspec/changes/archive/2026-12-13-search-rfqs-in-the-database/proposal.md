# Search RFQs in the database

## Why

RFQ search reads and evaluates every open RFQ: the registry selects open RFQs in SQL and
evaluates the RFQ declaration's filters in Python over each stored body. RFQ writes grant to
any authenticated account on a write-gated registry and to any signed key on an ungated one,
so whoever posts sets what every search pays for, and a flood of RFQs slows search for every
reader. Goal 9 accepts that limitation until this change closes out.

## What Changes

- **RFQ search is narrowed in the database and decided by the evaluator.** One fixed table
  holds each RFQ's search values, written by the evaluator's own path resolution for the paths
  the declaration's filters read. A filtered search asks it for a superset of the matches, and
  the registry's filter evaluator decides each candidate, its count and its page, so the bodies
  a search parses and evaluates follow what matches rather than how many RFQs are open.
- **No migration per field or domain.** A new requirement, field or listing schema adds rows,
  never columns.
- **The values follow the declaration.** A registry rebuilds them at startup, before any RFQ
  route is served, whenever they were built under another declaration, which also fills them for
  RFQs stored before the upgrade.
- **Both databases.** One portable path on SQLite and PostgreSQL.

## Non-Goals

- Listing search, and the indexing `index-registry-filters` keeps deferred.
- Listing regions, which `name-listing-regions-by-code` owns.
- Any change to what a search returns or to its paging; the RFQ wire changes only in refusing a
  create whose body holds a text UTF-8 cannot encode (D11).
- One registry serving several RFQ kinds.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `buyer-compute-rfqs`: RFQ search narrowed in the database and decided by the evaluator; the
  search values and their rebuild; a create refuses a text UTF-8 cannot encode.
- `registry-discovery`: the measured activation contract of indexed execution governs listing
  filters.

## Dependencies and Related Changes

- None gating. `add-buyer-compute-rfqs`, which it followed, was archived on 2026-12-10.
- `name-listing-regions-by-code` was split from this change's design (D6) and is independent.
- `index-registry-filters` keeps listing indexing deferred; this change's narrowing is
  expressed over the evaluator's criteria so it may be reused there.
- `migrate-registry-to-postgres` holds a note on running registry code inside PostgreSQL (D3).

## New paths

The paths this change creates:

- `core/registry/src/core_registry/rfq_search.py`
- `core/registry/src/core_registry/alembic/versions/20261213_001_registry_rfq_search_values.py`
- `core/registry/tests/unit/test_rfq_search_projection.py`
- `core/registry/tests/integration/test_rfq_search.py`

## Permanent documentation impact

- [ ] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

The engineering guidance gains a principle (D2).

### Knowledge to promote

"The companion" below is `openspec/specs/buyer-compute-rfqs/architecture.md`.

- D1: RFQ search apart from listings to `openspec/specs/registry-discovery/spec.md`, "Pushdown
  remains semantic rather than physical", and the companion's "Searching in the seller's
  direction" and "Current limits".
- D2: narrowing in the database and deciding in the evaluator to `buyer-compute-rfqs`' spec and
  the companion; the principle that one interpreter is definitive for data several components
  interpret — a single source of truth, the definitive answer never split between components,
  one party's definition definitive where several process the same data — to
  `docs/guidance/engineering/implementation.md`, a new "One interpreter is definitive"; the owner's preference of
  maintainability over speed at the current scale to the companion, as D2's stated trade-off.
- D3: the search values table and its storage adapter to `buyer-compute-rfqs`' spec and the
  companion, a new "Search in the database".
- D4: one portable path to the companion, "Search in the database".
- D5: the rebuild at startup and its marker to `buyer-compute-rfqs`' spec and the companion,
  "Search in the database".
- D6: the split to `openspec/changes/README.md`, Goal 9's campaign, and
  `docs/development/ROADMAP.md`, Goal 9's gap table.
- D7: no declaration column to the companion, "Search in the database".
- D8: the superset property and the cost count to `openspec/specs/buyer-compute-rfqs/testing.md`,
  a new "Search narrowing".
- D9: the bound on a requirement's name to `buyer-compute-rfqs`' spec, "The RFQ declaration is
  derived from the listing schema", and the companion's "The declaration derived from the
  listing schema".
- D10: the text column indexed by its digest to the companion, "Search in the database".
- D11: a create's refusal of a text UTF-8 cannot encode, and no search value for one, to the
  companion, "Search in the database" and "Current limits",
  `openspec/specs/buyer-compute-rfqs/testing.md`, "Search narrowing", and the change index's
  unowned work.
- Goal 9: the lifted limitation to `docs/development/ROADMAP.md`, "Goal 9 — Let buyers request
  compute and be introduced to sellers who can supply it": its current state, this change's gap
  row and its accepted limitation.
