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

### Requirement: RFQ discovery publishes its versioned query contract

The registry SHALL serve the RFQ filter declaration under the RFQ read gate,
with its allowed fields and operators and an ETag identifying its active
semantics and location data. RFQ search MUST refuse a stale supplied ETag
with HTTP 412. Unknown fields, invalid operators and malformed or empty
operands MUST be refused. The declaration and its version are independent of
the listing declaration's public contract. The registry MUST sign the
declaration with the active ETag in its response body. A typed client MUST
verify its pinned registry authority and request context and check that the
transport ETag agrees before caching the declaration.

#### Scenario: An unsigned client discovers valid filters

- **WHEN** an unsigned client requests the RFQ filter declaration from a registry with public discovery
- **THEN** it receives the RFQ filter vocabulary and its active ETag

#### Scenario: An unsigned client holds a stale declaration

- **WHEN** an unsigned client filters RFQs using an ETag from a previous RFQ declaration
- **THEN** the registry returns HTTP 412 and serves no page under that stale declaration

### Requirement: Public RFQ exchanges prove their registry authority

Public RFQ search, exact lookup and filter declaration SHALL accept a client
request ID without requiring a caller signature on a public registry. The
registry MUST sign the response status and body for a bindable request using
its active signer. The proof MUST bind the method, operation, resource and
request ID. The public client MUST check the pinned authority and expected
request context before accepting a result or refusal.

#### Scenario: A cached declaration has a substituted ETag

- **WHEN** a registry's response body is otherwise valid but its transport ETag disagrees with the signed declaration body
- **THEN** the client rejects it and caches neither the declaration nor its version

#### Scenario: A public request supplies no usable request ID

- **WHEN** the registry receives an unsigned RFQ request with a missing or unbindable ID
- **THEN** it refuses the request without a response proof

### Requirement: RFQ account admission has an operation scope

The configured registry write gate SHALL authorize signed RFQ party mutations.
In account mode an admission certificate MUST bind the signing principal and
RFQ write scope. Seller publication, other registry writes and administrative
operations SHALL continue to require their own corresponding authorities.

#### Scenario: A buyer account is admitted for RFQ activity

- **WHEN** a principal proves RFQ admission using the configured buyer account issuer
- **THEN** the registry can authorize an RFQ write under that principal
- **AND** an attempt to publish a listing using that proof as its write credential is refused

#### Scenario: A caller has only RFQ admission

- **WHEN** an admitted RFQ caller attempts an administrator operation without the administrator credential
- **THEN** the registry refuses the operation

## MODIFIED Requirements

### Requirement: Durable replay reservation

The registry MUST durably reserve `(principal, request_id)` before dispatch.
Reuse with different canonical request content MUST be rejected. A concurrent
retry while the first attempt holds its lease MUST NOT dispatch a second
operation. An expired unfinished lease MAY be reclaimed by one attempt.

For ordinary completed operations the exact retry MUST return the recorded
status and body under a fresh signed response. A credential-capable route
MUST persist only a contact-free outcome. Its exact read retry MUST
reauthorize and obtain the current body, and can be refused. Its exact
mutation retry MUST resume or return the outcome of the same logical
operation without making another mutation.

#### Scenario: Completed publication is retried

- **WHEN** a publisher repeats the exact authenticated publication after losing its acknowledgement
- **THEN** the registry returns the recorded outcome without creating or mutating the listing again

#### Scenario: Request ID is reused with a changed body

- **WHEN** the same principal reuses a request ID for different canonical request content
- **THEN** the registry rejects the request as changed reuse before dispatch

#### Scenario: A credential-capable read is retried after access ends

- **WHEN** a participant exactly retries a contact read after its authorization ends
- **THEN** the registry refuses access under the current policy
- **AND** its durable replay record holds no contact
