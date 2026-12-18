## ADDED Requirements

### Requirement: Provisioning serves each fulfillment's endpoint identity

The compute provisioning contract MUST offer a read of an active job-backed fulfillment's endpoint identity, a `compute.endpoint-identity` envelope at schema version 1, carrying the fulfillment, its capacity reservation, and for each endpoint of its access delivery that endpoint's protocol, host, port and user, its non-empty host keys as OpenSSH public keys, and their source — `guest_generated_at_create` or `host_connection_pin` — with the instant it was recorded, and, for a fulfillment whose request carried a scheduled deal's access gate, the public half of its gate key. It MUST carry no private key and no credential. The `compute.access-delivery` schema version 1 and its read MUST be unchanged. A fulfillment whose delivery has no recorded host keys MUST be answered as not found, never with an empty or inferred key.

#### Scenario: A storefront reads a VM fulfillment's identity

- **WHEN** a storefront reads the endpoint identity of an active VM fulfillment reached through the relay
- **THEN** the answer repeats the delivery's endpoint exactly, with the guest's host key and the source `guest_generated_at_create`

#### Scenario: A deployed storefront reads the delivery

- **WHEN** a `marketplace-v0.5.0` storefront reads an active fulfillment's access delivery from an upgraded provisioning service
- **THEN** it receives schema version 1, unchanged

#### Scenario: No identity was recorded

- **WHEN** a storefront reads the endpoint identity of a fulfillment created before identities were recorded
- **THEN** it is answered as not found

#### Scenario: A gated fulfillment's identity

- **WHEN** a storefront reads the endpoint identity of a scheduled deal's gated VM fulfillment
- **THEN** the answer carries the guest's host key and the public half of the deal's gate key, and no private key

### Requirement: Provisioning's status read states the contracts it serves

The provisioning service's signed status read, beside the contract version and the majors it admits, MUST carry an additive field naming the contracts it supports: `compute.endpoint-identity` schema version 1 and the gated fulfillment, each only where the service serves it. A storefront MUST read a support it requires from that field, and MUST treat a field that is absent, or that does not name the support, as no support. A degraded status MUST carry the field as a healthy one does. The unauthenticated local liveness probe MUST NOT carry it. A reader that predates the field MAY ignore it.

#### Scenario: An older service is read

- **WHEN** a storefront reads the status of a provisioning service that predates the field
- **THEN** it finds no support for the endpoint-identity record or the gated fulfillment

#### Scenario: A degraded service still states its support

- **WHEN** a storefront reads the signed status of a provisioning service that answers 503 as degraded and serves the endpoint-identity record
- **THEN** the body names `compute.endpoint-identity` schema version 1, and the unauthenticated liveness probe's body names no support

### Requirement: A lease view shows a preparation start

The compute contract's lease view MUST carry an optional, nullable `preparation_start_utc`, the preparation start the site recorded for the lease, null where none was recorded, so a reader that predates it may ignore it.

#### Scenario: A prepared lease is read

- **WHEN** a caller reads a lease the site recorded with a preparation start of 08:30
- **THEN** the lease view carries 08:30 beside its lease start
