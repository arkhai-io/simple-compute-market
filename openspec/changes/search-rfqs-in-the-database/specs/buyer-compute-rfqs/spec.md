## ADDED Requirements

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

The registry MUST store an RFQ's search values in the transaction creating it: for each path the declaration's filters read, the values the filter evaluator's path resolution yields from the RFQ's published body. The search values MUST be held in one table whose schema names no field and no domain, so a requirement, a field or a listing schema needs no schema migration, and MUST be removed with their RFQ. With RFQs on, at startup and before any RFQ route is served, the registry MUST rebuild every stored RFQ's search values when they were built under a declaration other than the current one, in one transaction, recording the declaration they were built under. The migration creating the table MUST compute no search value.

#### Scenario: RFQs stored before the upgrade

- **WHEN** a registry holding open RFQs is migrated to the revision adding the search values and started with RFQs on
- **THEN** before any RFQ route answers, every stored RFQ has search values, and a filtered search finds each RFQ it matches

#### Scenario: The filter specification is replaced

- **WHEN** an operator replaces the filter specification with one adding an integer listing property and restarts the registry with RFQs on
- **THEN** the registry rebuilds the search values under the new declaration before any RFQ route answers, and no schema migration is needed

#### Scenario: An RFQ is purged

- **WHEN** the deadline worker purges an ended RFQ
- **THEN** no search value of that RFQ remains
