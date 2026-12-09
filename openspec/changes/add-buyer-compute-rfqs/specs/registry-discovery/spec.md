## ADDED Requirements

### Requirement: Every listing asset is bounded to a code's form

The compute filter specification at version 10 MUST require every listing asset — `pricing.asking_rate.asset`, each `pricing.rate_structure` entry's `asset`, and each `settlement_options[].price.asset` — to match `^[A-Za-z0-9:._-]{1,66}$`. A listing retained under an earlier version MUST still be served; its next publication MUST fit.

#### Scenario: An asset carries free text

- **WHEN** a seller publishes a listing whose asking-rate asset is `US dollars, negotiable`
- **THEN** the registry refuses it, naming the field

#### Scenario: An asset is a token address

- **WHEN** a seller publishes a settlement option priced in an asset `0x` followed by 40 hexadecimal digits
- **THEN** the registry accepts it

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

The filter grammar MUST support the value type `region`, admitting only `in`. Each value MUST be an ISO 3166-1 alpha-2 country, a UN M49 area, or a cloud-region code matching `[A-Za-z0-9._-]{1,64}`. A query value MUST match a document region it equals, contains, or is contained by, under the registry's packaged code tables; a cloud-region code MUST match only itself.

#### Scenario: A country query

- **WHEN** a query asks `region=DE` and documents state `DE`, `150`, `001` and `FR`
- **THEN** the first three match and `FR` does not

#### Scenario: A cloud-region code

- **WHEN** a query asks `region=eu-central-1` and a document states `DE`
- **THEN** the document does not match

### Requirement: The query compiler carries the new value types

A buyer resource-query compiler MUST compile a `utc_instant` filter's bounds as UTC instant strings, refusing one that does not parse, and a `region` filter's values as `in`, refusing one without a region code's form, without expanding containment.

#### Scenario: A region with no code's form

- **WHEN** a user applies `region=Germany` to a `region` filter
- **THEN** the compiler refuses it before sending the query

### Requirement: The descriptor states whether the registry offers RFQs

The registry descriptor MUST always carry `rfqs`. With RFQs off it MUST be `{"offered": false}`; with RFQs on it MUST carry `offered` true and `retention`, introduction custody's disclosure value of the registry's introduction retention. The strict descriptor model MUST carry the field.

#### Scenario: RFQs are on

- **WHEN** a client reads the descriptor of a registry with RFQs on and a 30-day introduction retention
- **THEN** `rfqs` carries `offered` true and `retention` with `window_seconds` 2592000

#### Scenario: RFQs are off

- **WHEN** a client reads the descriptor of a registry with RFQs off
- **THEN** `rfqs` is `{"offered": false}`
