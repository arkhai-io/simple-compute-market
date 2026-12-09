## ADDED Requirements

### Requirement: Every listing asset is bounded to a code's form

The compute filter specification at version 10 MUST require each `pricing.rate_structure` entry's `asset` and each `settlement_options[].price.asset` to match the asking-rate asset's pattern, `^[A-Za-z0-9:._-]{1,66}$` ("The compute schema carries a listing's asking rate"), so every asset a listing carries has a code's form. A listing retained under an earlier version MUST still be served; its next publication MUST fit.

#### Scenario: A settlement option's asset carries free text

- **WHEN** a seller publishes a settlement option priced in the asset `US dollars`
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

## MODIFIED Requirements

### Requirement: The compute schema carries a listing's asking rate

The compute filter specification MUST describe an optional top-level `pricing` object
holding a listing's listing-level prices: an optional `asking_rate` and an optional
`rate_structure`. `pricing` MUST admit no other property. A settlement option's price
stays with the option it prices, and the capacity description carries no price.

`asking_rate` carries `amount`, `asset`, and `period`, all required when the object is
present. `amount` is exact decimal text; `asset` is an opaque identifier matching
`^[A-Za-z0-9:._-]{1,66}$` — a currency code, a ticker or a `0x` address — of the same kind
a settlement option's published asset carries, requiring no contract address, token
decimals, or chain identity; `period` is the time unit the amount is quoted per,
`hour` in this version. `rate_structure` maps a family name to a list of entries, each
carrying exactly `asset`, a decimal-text `rate`, and `per`; the specification names no
family.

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
