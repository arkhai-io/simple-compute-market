## MODIFIED Requirements

### Requirement: Cross-cutting storefront runtime is kit-owned

Storefront functionality that differs between market domains only in which
immutable domain hooks it invokes and which configuration values it reads MUST
live in a kit, or in its family's kit where it speaks one market family's
vocabulary, and be composed by a domain, not reimplemented in the domain layer.
A domain MUST supply its validated contract, service lifecycle hooks, route
contribution, the admission core its routes admit through, and configuration
explicitly. The shared runtime MUST NOT discover a contract through
module-global state, import a concrete domain, or depend on a deployed service.

#### Scenario: Two domains need the same storefront mechanism

- **WHEN** two domains require a storefront mechanism that differs only in
  codecs, policy hooks, and configuration
- **THEN** the mechanism lives in kit and both composition roots inject their
  immutable domain contributions

#### Scenario: A new domain composes a storefront

- **WHEN** a domain supplies an app description, service/container lifecycle
  hooks, and its ordered routes with the admission core they admit through,
  around its validated contract
- **THEN** the shared shell carries that exact contract through application
  state and the lifespan-owned container without a global resolver

#### Scenario: Kit runtime would reach for a domain

- **WHEN** a reusable storefront mechanism needs domain semantics
- **THEN** the dependency is inverted through the validated contract or an
  explicit composition hook rather than a domain import
