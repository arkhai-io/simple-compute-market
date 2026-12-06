## ADDED Requirements

### Requirement: Api-family listing derivation waits for an unreachable authority or mechanism

An API-credit storefront's derived listings, and an inference storefront's, MUST
be created by a lifecycle loop step, never during startup: the step MUST wait while the
storefront's authority — the credits service, or the inference service — cannot be
reached or a mechanism an offer's clauses use is unknown, and MUST log once and derive
nothing for an offer whose configuration fails. Neither storefront MUST serve a route
that creates a listing from a request's arguments.
The storefront CLI's listing commands MUST act through the running storefront's routes and
MUST NOT build the storefront's services or open its database in their own process.

#### Scenario: A storefront starts with its dependencies up

- **WHEN** an API-credit storefront with a configured offer starts while its chain and its
  credits service answer, and the credits service holds the offer's route
- **THEN** the listing is published once its chain's first probe succeeds

#### Scenario: A storefront starts with its chain down

- **WHEN** an API-credit storefront with a configured offer starts while its chain cannot
  be reached, and the chain later answers
- **THEN** no listing is created while the chain is unreachable, and it is published
  after a probe reaches the chain, without a restart

#### Scenario: An operator lists through the CLI

- **WHEN** an operator runs the storefront CLI's listings command
- **THEN** the listings are read from the running storefront through its routes, and
  the command fails naming the storefront when it cannot be reached

#### Scenario: An inference storefront starts before its authority answers

- **WHEN** an inference storefront with a configured offer starts while the inference
  service cannot be reached, and the service later answers
- **THEN** the storefront starts, no listing is created while the service is
  unreachable, and it is published once the service answers, without a restart

## REMOVED Requirements

### Requirement: API-credit listing creation waits for or names an unreachable mechanism

**Reason**: An api-family storefront has no seed listing and no route that creates a
listing from a request; its listings are derived from registered routes.

**Migration**: "Api-family listing derivation waits for an unreachable authority or
mechanism" states the waiting rule for derived listings and keeps the CLI rule. An
operator replaces a configured seed with offers and a route-definitions document.
