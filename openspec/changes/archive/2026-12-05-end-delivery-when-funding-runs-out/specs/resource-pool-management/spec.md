## ADDED Requirements

### Requirement: A pool states its unconfirmed-funding bound or none

A Resource Pool's policy metadata MUST support an `unconfirmed_funding_seconds` tag: a positive whole number of seconds, absent, or a statement of none. It is how long a deal served from the pool outlasts a funded instant no verified payment read has confirmed. A pool stating a number MUST project that number; a pool stating none, and a pool stating nothing, MUST project no bound, and no provider MAY declare a default for it. No service-level or site-wide setting MAY turn a pool's bound on or off. Every surface that persists a pool's policy tags — the pool API and pool-document import — MUST validate the tag through one shared check, admitting only a positive whole number of seconds or the word `none`, and refuse any other value without changing the pool.

#### Scenario: A pool states a number

- **WHEN** an operator writes a pool whose tag states 900 seconds
- **THEN** the pool projects a bound of 900 seconds

#### Scenario: A pool states nothing

- **WHEN** a pool of a provider that declares a default delivery deadline states no unconfirmed-funding bound
- **THEN** the pool projects no bound

#### Scenario: A pool states none

- **WHEN** an operator writes a pool stating `none`
- **THEN** the pool projects no bound

#### Scenario: A malformed value is written

- **WHEN** an operator submits a negative, zero, fractional, boolean or null bound, or any string but `none`, through the pool API or a pool document
- **THEN** the write is refused and the stored pool is unchanged
