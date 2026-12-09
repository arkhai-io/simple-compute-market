## ADDED Requirements

### Requirement: A storefront publishes only asking-rate assets the registry admits

A storefront MUST check each asking rate it would publish against the asset pattern the asking-rate contract declares, `^[A-Za-z0-9:._-]{1,66}$`, the registry's own, before publishing. An asking-rate declaration or override naming an asset outside it MUST be unreadable and hold its pool, and no listing carrying such an asking rate may be published. A family rate's asset and a settlement option's price asset are its settlement mechanism's, such as `USD/6`, and the pattern MUST NOT be applied to them.

#### Scenario: A declared asset carries a space

- **WHEN** a pool's asking-rate entry names the asset `US dollar`
- **THEN** that pool's listings are held and the storefront reports the declaration unreadable

#### Scenario: A declared asset is a currency code

- **WHEN** a pool's asking-rate entry names the asset `USD`
- **THEN** the storefront publishes the listing with that rate

#### Scenario: Family rates are in a mechanism's scaled asset

- **WHEN** a shape-priced pool settled through the Arkhai payments mechanism states its family rates in `USD/6`
- **THEN** the storefront publishes the listing with its rate structure and option prices in `USD/6`

## MODIFIED Requirements

### Requirement: A listing's asking rate is declared per shape

A compute listing MAY publish the rate its seller is asking for the listing's shape,
as an `asking_rate` object in the listing's published `pricing`, carrying `amount`,
`asset`, and `period`. The rate prices one listing shape: listings of different
shapes from the same pool carry independently declared rates, and a rate MUST NOT be
decomposed per capacity dimension.

The rate MUST resolve through this precedence, highest first:

1. The storefront's site-scoped pool override for the listing's site, pool, and
   offering mode, when it states asking rates.
2. Otherwise, the `asking_rates` declaration on the Resource Pool the listing derives
   from, read from the site's projection.
3. Otherwise, no asking rate.

Each tier states rates as a list of entries, each naming the capability shape it
prices. An entry applies to the listing whose shape has the same canonical digest.
An override's list MUST replace the pool's list as a whole; an empty override list
MUST be accepted and MUST mean that no listing of that pool publishes an asking rate.
An override is available for a pool at any site the storefront publishes for.

No storefront configuration default MAY supply an asking rate. Every published rate
is either the declaration of the listing's origin pool or an explicit override for
that site and pool, so a storefront publishing for several seller sites never
advertises its own blanket price as another site's.

A listing whose shape no applicable entry prices MUST publish normally with no
asking rate. An entry naming a shape the pool does not publish has no effect and MUST
be reported in the storefront's system status.

A storefront MUST publish only a complete rate: all three fields present, `amount`
exact positive decimal text without an exponent, `asset` an opaque identifier matching
the asset pattern the asking-rate contract declares ("A storefront publishes only asking-rate assets
the registry admits"), and `period` a unit this version accepts, which is `hour` alone.

The asking rate MUST NOT participate in any shape digest or derivation identity.

#### Scenario: A pool prices each of its shapes

- **WHEN** a pool publishes a 1-GPU and an 8-GPU shape and declares a rate for each
- **THEN** each listing publishes the rate declared for its own shape

#### Scenario: A shape is priced nowhere

- **WHEN** a pool publishes a shape that neither its declaration nor an override prices
- **THEN** that listing publishes normally with no asking rate

#### Scenario: The storefront overrides a remote site's rate

- **WHEN** the storefront's override for a pool at a site other than its first
  configured site states an asking rate for one of the pool's shapes
- **THEN** that listing publishes the override's rate and not the pool's declaration

#### Scenario: The storefront withholds every rate

- **WHEN** the storefront's override for a pool states an empty asking-rate list
- **THEN** no listing of that pool publishes an asking rate, whatever the pool declares

#### Scenario: A storefront configures pricing defaults

- **WHEN** a pool declares no asking rates, no override states any, and the storefront
  configures negotiation-floor or settlement defaults
- **THEN** no listing of that pool publishes an asking rate
