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

## MODIFIED Requirements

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
