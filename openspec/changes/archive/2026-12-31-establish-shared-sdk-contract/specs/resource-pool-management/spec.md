## MODIFIED Requirements

### Requirement: The pool wire contract and client are thin distributions

The resource-pool capability MUST own its pool wire models in a contracts distribution
that depends on no persistence or web-framework package. The provisioning service, which
hosts the pool routes, MUST declare them in its specification with their schemas mapped to
those models, and its generated client MUST offer them, installing no pool authority. The
pool authority imports its models from the contracts distribution. The reader of a site's projected pool declarations and the
asking-rate resolution MUST live in the contracts distribution, so a consumer that only
reads a site's pools installs no pool authority.

#### Scenario: An operator administers pools

- **WHEN** an operator creates or updates a pool through the provisioning client
- **THEN** the request is signed as the service's specification declares it, and the
  operator's environment installs neither SQLAlchemy nor the compute provisioning kit

#### Scenario: A compute domain hosts no pool model

- **WHEN** the compute provisioning contracts distribution is inspected
- **THEN** it declares no resource-pool model

#### Scenario: A storefront reads a site's pool declarations

- **WHEN** a storefront resolves a site's projected pool declarations and asking rates
- **THEN** it does so through the contracts distribution, and its runtime dependencies
  include neither the pool authority nor SQLAlchemy through it
