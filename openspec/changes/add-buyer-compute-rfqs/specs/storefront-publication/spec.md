## ADDED Requirements

### Requirement: A storefront publishes only assets the registry admits

A storefront MUST check every asset it would publish — each asking rate, each rate-structure entry and each settlement option price — against the asset pattern the asking-rate contract declares, `^[A-Za-z0-9:._-]{1,66}$`, the registry's own, before publishing. An asking-rate declaration or override naming an asset outside it MUST be unreadable and hold its pool, and no listing carrying such an asset may be published.

#### Scenario: A declared asset carries a space

- **WHEN** a pool's asking-rate entry names the asset `US dollar`
- **THEN** that pool's listings are held and the storefront reports the declaration unreadable

#### Scenario: A declared asset is a currency code

- **WHEN** a pool's asking-rate entry names the asset `USD`
- **THEN** the storefront publishes the listing with that rate
