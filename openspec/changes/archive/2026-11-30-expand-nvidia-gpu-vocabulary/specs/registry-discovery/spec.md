## MODIFIED Requirements

### Requirement: Schema-driven listing validation

A registry MUST validate publication and dry-run candidates against its configured
filter-spec listing shape and compile discovery filters from that specification,
without hardcoding a concrete market schema into route signatures. Authentication
MUST precede publication validation. A schema-invalid publication MUST be refused
before changing listing content or publisher state.

#### Scenario: Publisher submits a listing

- **WHEN** a signed listing candidate is published
- **THEN** the registry validates the complete body against the filter-spec listing shape before storing it

#### Scenario: A schema-invalid publication is submitted

- **WHEN** an authenticated publication violates the configured listing shape
- **THEN** it fails with field-path errors and leaves prior listing content unchanged

#### Scenario: Packaged compute vocabulary accepts the omitted canonical GPU models

- **WHEN** an otherwise valid signed compute listing names B300, A30 or RTX PRO 6000 Blackwell
- **THEN** the packaged compute schema accepts its model, the registry retains it unchanged, and exact-model discovery finds it
- **AND** every previously accepted model remains accepted and an unknown model remains invalid
