## ADDED Requirements

### Requirement: RFQ discovery reuses the registry filter specification

The registry SHALL expose buyer RFQ search and exact lookup as a demand
collection beside seller listing discovery. It SHALL reuse the active listing
specification's applicable field validation and declarative filter semantics.
Demand-owned fields MAY have independently optional input, and seller listing
publication SHALL retain the listing schema's required fields.

#### Scenario: A listing field and demand field share a vocabulary

- **WHEN** an RFQ declares a supported GPU model from the configured listing vocabulary
- **THEN** the registry validates and filters that value using the shared definitions

#### Scenario: A blank RFQ is discoverable

- **WHEN** a seller browses open RFQs without a specific filter
- **THEN** an open RFQ with omitted optional fields can be returned
- **AND** its existence and input requirements are independent of the seller listing collection

### Requirement: RFQ requests preserve registry access and replay boundaries

The registry SHALL apply the supply read gate to unsigned open RFQ discovery
and the configured registry write gate to signed party mutations. Registry
controls and publisher ownership retain their separate authorization.
Credential-capable RFQ routes SHALL use principal-scoped replay and current
participant authorization for contact delivery.

#### Scenario: A buyer account is admitted for RFQ activity

- **WHEN** a principal proves admission using the configured buyer account issuer
- **THEN** the registry can authorize an RFQ write under that principal
- **AND** publishing a seller listing or invoking an administrator operation still requires its own authority

#### Scenario: Private contact material appears in a successful operation

- **WHEN** a credential-capable RFQ operation accesses a contact
- **THEN** its replay state retains a contact-free outcome and serves contact access only after current authorization
