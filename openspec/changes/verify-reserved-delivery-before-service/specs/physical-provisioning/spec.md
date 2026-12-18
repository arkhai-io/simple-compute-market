## ADDED Requirements

### Requirement: A VM guest's host key is generated at create and only its public half reported

A VM create MUST generate an ed25519 host key pair for the guest on its execution host, write it into the guest's cloud-init `ssh_keys`, and report only its public half in the create fact, recorded as the fulfillment's endpoint identity with the source `guest_generated_at_create`. The private half MUST stay on the execution host, only in the guest's seed, which MUST be detached and removed after the guest's first boot; it MUST NOT enter a job's result, a credential, a log or any case evidence. The guest's identity MUST be kept apart from the execution host's pin.

#### Scenario: A VM guest is created

- **WHEN** a VM create succeeds
- **THEN** the guest presents the generated host key, the fulfillment's endpoint identity carries its public half, and no job result, credential or log carries the private half

#### Scenario: The guest has booted

- **WHEN** the guest's first boot has completed
- **THEN** its seed is detached and removed from the execution host

### Requirement: A bare-metal grant records its host's pin as the endpoint identity

A bare-metal grant MUST record its host connection's `host_keys` as the fulfillment's endpoint identity, with the source `host_connection_pin`, copied when access is granted, so a later change to the pin does not change the deal's record. A grant to a host with no pin MUST record no endpoint identity.

#### Scenario: A pinned host is granted

- **WHEN** access is granted on a bare-metal host whose connection states `host_keys`
- **THEN** the fulfillment's endpoint identity carries those keys with the source `host_connection_pin`

#### Scenario: The pin changes after the grant

- **WHEN** the host's pin is replaced after a deal's grant
- **THEN** that deal's endpoint identity still carries the keys copied at its grant

### Requirement: A scheduled deal's access gate is installed while arming

For a fulfillment whose request carries a scheduled deal's access gate, the create or grant MUST install, for the tenant user alone, an sshd `AuthorizedKeysCommand` that returns the buyer's key only when the storefront named in the request answers the deal open, authenticated by the per-deal gate credential the request carries as a secret job parameter, caching an open answer and staying closed while the storefront cannot be reached; it MUST NOT write the buyer's key to `authorized_keys`. The gate credential MUST be treated as a connection secret: never in a job's result, a log or an export.

#### Scenario: A scheduled VM deal is armed

- **WHEN** a VM create carries a scheduled deal's access gate
- **THEN** the guest's tenant user has the gate's `AuthorizedKeysCommand`, no buyer key in `authorized_keys`, and no job result or log carries the gate credential

#### Scenario: A grant without a gate

- **WHEN** a bare-metal grant carries no access gate
- **THEN** the buyer's key is installed as it is today
