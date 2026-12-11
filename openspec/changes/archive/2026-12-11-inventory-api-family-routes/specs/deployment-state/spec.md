## ADDED Requirements

### Requirement: Api-family stacks register routes by document

Each development stack and end-to-end lane that runs an api-family authority MUST
register its routes through a route-definitions document mounted at the path the
authority's configuration names, and its storefront MUST state its offers in
configuration; a stack MUST NOT register a route or publish a listing through a seller's
request. Each stack MUST order its storefront's start after its authority reports
healthy, which the authority does only after applying its route-definitions document; a
storefront started while its authority is unreachable still starts, as it does today.

#### Scenario: The inference stack is brought up

- **WHEN** a contributor brings up the inference stack with its mounted route-definitions
  document and its storefront's offers
- **THEN** the storefront publishes one listing per route an offer names, with no
  request made on the seller's behalf

#### Scenario: A route-definitions document cannot be applied

- **WHEN** an api-family authority starts with a route-definitions document it cannot
  apply
- **THEN** the authority stops without reporting healthy, and the stack does not start
  its storefront

### Requirement: A deployed API-credit pair is upgraded to routes

An upgrade of a Compose deployment holding an API-credit storefront and service that a
release without routes ran MUST keep the service's keys, grants, balances, and quota
declarations and the storefront's listings and bindings. The service's route-definitions
document MUST be able to name an existing quota resource as a route, whatever identity the
earlier release admitted for it, which adopts its declaration and adds its address. A
storefront of the earlier release that requests an issuance from the upgraded service MUST
be answered as the earlier service answered it.

#### Scenario: The operator names existing quota resources as routes

- **WHEN** the upgraded credits service starts with a route-definitions document naming
  each quota resource the earlier release declared
- **THEN** each becomes a route with its address, and every key, grant, and balance is as
  it was

#### Scenario: The route document names another service than the grants record

- **WHEN** the upgraded credits service starts with a route-definitions document naming,
  for an existing quota resource, a service none of its grants records
- **THEN** the service stops naming the services recorded, and every key, grant, and
  balance is as it was

#### Scenario: The earlier storefront meets the upgraded service

- **WHEN** a storefront of the earlier release requests an issuance from the upgraded
  credits service before it is itself upgraded
- **THEN** the key is issued and the answer is one that storefront accepts

#### Scenario: A purchase granted before the upgrade is repeated after it

- **WHEN** the upgraded storefront repeats an issuance the earlier service granted, whose
  answer was lost
- **THEN** the purchase is delivered with its route's address

#### Scenario: The storefront is upgraded after the service

- **WHEN** the upgraded storefront starts with offers for the services those routes
  register
- **THEN** each listing the earlier release published closes with its row kept, and a
  listing derived from each route is published
