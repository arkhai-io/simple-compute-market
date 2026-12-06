## ADDED Requirements

### Requirement: Api-family listing derivation waits for an unreachable authority or mechanism

An API-credit storefront's derived listings, and an inference storefront's, MUST
be created by a lifecycle loop step, never during startup: the step MUST wait while the
storefront's authority — the credits service, or the inference service — cannot be
reached or a mechanism an offer's clauses use is unknown, and MUST log once and derive
nothing for an offer whose configuration fails. Neither storefront may serve such a route: each MUST NOT
create a listing from a request's arguments.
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

#### Scenario: An offer's configuration fails

- **WHEN** an offer names a settlement asset the storefront's configuration cannot resolve
- **THEN** the step logs the failure once and derives no listing for that offer

#### Scenario: An operator lists through the CLI

- **WHEN** an operator runs the storefront CLI's listings command
- **THEN** the listings are read from the running storefront through its routes, and
  the command fails naming the storefront when it cannot be reached

#### Scenario: An inference storefront starts before its authority answers

- **WHEN** an inference storefront with a configured offer starts while the inference
  service cannot be reached, and the service later answers
- **THEN** the storefront starts, no listing is created while the service is
  unreachable, and it is published once the service answers, without a restart

## MODIFIED Requirements

### Requirement: An Alkahest listing advertises its release conditions

A listing that publishes an Alkahest settlement option MUST advertise, per chain it
publishes on, the release condition its escrow will use: the arbiter and its demand data,
derived by the Alkahest mechanism from the seller's `[Settlement.alkahest]` policy, the
seller wallet, and the chain's address book, identically for every domain that composes
Alkahest. Release conditions MUST be derived only for Alkahest clauses whose mechanism is
ready. A domain MUST declare which release models it can deliver, and a storefront whose
Alkahest section, enabled or not, lists a release model its domain cannot deliver MUST
refuse to start, naming the model.

#### Scenario: A bare-metal listing offers Alkahest settlement

- **WHEN** a bare-metal storefront publishes a listing with an Alkahest option on a chain,
  under the default release policy
- **THEN** the listing advertises the recipient arbiter paying the seller's wallet on that
  chain, as a VM listing under the same policy does

#### Scenario: A domain is configured for a release model it cannot deliver

- **WHEN** a bare-metal storefront starts with `[Settlement.alkahest]` configured as
  interruptible
- **THEN** startup is refused naming the release model, and no listing is published

#### Scenario: Alkahest is unready on a VM storefront

- **WHEN** a VM storefront's Alkahest section is oracle-gated with no trusted oracle
- **THEN** no release condition is derived for its clauses, and its candidates publish
  only the options of its ready mechanisms

#### Scenario: An API-credit listing request supplies its escrows

- **WHEN** an API-credit offer supplies accepted escrows and no clauses
  while Alkahest is unready
- **THEN** no release condition is derived for them and no Alkahest option is published;
  no request supplies a listing's escrows

#### Scenario: A VM listing request supplies its escrows

- **WHEN** a VM operator creates a listing with accepted escrows supplied and no clauses
  while Alkahest is ready
- **THEN** the listing advertises the release condition the Alkahest mechanism derives for
  each escrow's chain, as for an escrow its clauses compile

#### Scenario: A listing request supplies release conditions

- **WHEN** a VM operator's create request supplies `demands`
- **THEN** the storefront refuses the request, since the conditions a listing advertises
  are derived from the storefront's own configuration, and creates no listing

## REMOVED Requirements

### Requirement: API-credit listing creation waits for or names an unreachable mechanism

**Reason**: An api-family storefront has no seed listing and no route that creates a
listing from a request; its listings are derived from registered routes.

**Migration**: "Api-family listing derivation waits for an unreachable authority or
mechanism" states the waiting rule for derived listings and keeps the CLI rule. An
operator replaces a configured seed with offers and a route-definitions document.
