## ADDED Requirements

### Requirement: The bare-metal storefront chart ships a payments example offering on-demand and spot

The bare-metal storefront chart MUST ship, beside its Alkahest production example, a
payments example values file whose storefront settles in `arkhai.payments.v1` in live
mode, declares rate servicing for `charged` and `returned` with a setup charge, states a
finite default listing horizon, and publishes an on-demand and a spot recurring clause,
each pricing a setup amount, whose payments clause sets `delivery_deadline_seconds` and a
dispute window covering that deadline plus the authority's minimum filing window. The
example MUST render, its rendered storefront configuration MUST pass the bare-metal
storefront's startup check, and it MUST set no injected time.

#### Scenario: The payments example is rendered

- **WHEN** the chart render tests render the bare-metal storefront chart with its
  payments example
- **THEN** the render succeeds and the bare-metal storefront's startup check accepts the
  rendered configuration

#### Scenario: The payments example publishes both recurring options with a setup charge

- **WHEN** the rendered example's configuration is loaded and its recurring clauses are
  derived against a representative dispute authority advertisement under the example's
  own default listing horizon
- **THEN** an on-demand and a spot option are published, each with the clause's setup
  amount, its delivery deadline, a dispute window covering it plus the authority's
  minimum filing window, and the `charged` and `returned` treatments, and no clause is
  refused

#### Scenario: The Alkahest example is unchanged

- **WHEN** the chart render tests render the bare-metal storefront chart with its
  Alkahest production example
- **THEN** it renders and passes the startup check as before, the payments example
  beside it altering none of its values
