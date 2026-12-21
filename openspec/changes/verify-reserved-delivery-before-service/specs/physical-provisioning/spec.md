## ADDED Requirements

### Requirement: A VM guest's host key is generated at create and only its public half reported

A VM create from the scratch cloud image, the image market fulfillment creates guests from, MUST generate an ed25519 host key pair for the guest on its execution host, write it into the guest's cloud-init `ssh_keys`, and report only its public half in the create fact, recorded as the fulfillment's endpoint identity with the source `guest_generated_at_create`. The private half MUST stay on the execution host, only in the guest's seed, which MUST be detached and removed after the guest's first boot; it MUST NOT enter a job's result, a credential, a log or any case evidence. The guest's identity MUST be kept apart from the execution host's pin. A create from a golden or other prebuilt image, which boots with no seed, MUST report no host key and record no endpoint identity, so no paid-term service rests on an identity nothing verified.

#### Scenario: A VM guest is created

- **WHEN** a VM create from the scratch cloud image succeeds
- **THEN** the guest presents the generated host key, the fulfillment's endpoint identity carries its public half, and no job result, credential or log carries the private half

#### Scenario: A VM guest is created from a golden image

- **WHEN** a VM create from a golden image succeeds
- **THEN** its create fact carries no host key and the fulfillment has no endpoint identity, so its identity read answers not found

#### Scenario: The guest has booted

- **WHEN** the guest's first boot has completed
- **THEN** its seed is detached and removed from the execution host

### Requirement: A bare-metal grant records its host's pin as the endpoint identity

A bare-metal grant MUST record its host connection's `host_keys` as the fulfillment's endpoint identity, with the source `host_connection_pin`, copied when access is granted, so a later change to the pin does not change the deal's record. A grant to a host with no pin MUST record no endpoint identity, as MUST a grant the mock executor runs, which reads no pin.

#### Scenario: A pinned host is granted

- **WHEN** access is granted on a bare-metal host whose connection states `host_keys`
- **THEN** the fulfillment's endpoint identity carries those keys with the source `host_connection_pin`

#### Scenario: The pin changes after the grant

- **WHEN** the host's pin is replaced after a deal's grant
- **THEN** that deal's endpoint identity still carries the keys copied at its grant

#### Scenario: A pinned host is granted under the mock executor

- **WHEN** the mock executor runs a grant on a bare-metal host whose connection states `host_keys`
- **THEN** the fulfillment records no endpoint identity

### Requirement: A scheduled deal's access gate is installed while arming

For a fulfillment whose request carries a scheduled deal's access gate — the storefront's origin and the deal's identity, and no secret — the create or grant MUST generate a per-deal gate key pair on the host, its private half readable only by the gate's command and its public half reported in the create or grant fact for the fulfillment's endpoint identity, and MUST install, for the tenant user alone, an sshd `AuthorizedKeysCommand` that asks the storefront named in the request, each question signed with the gate key, returns the buyer's key only on an answer received over TLS from that origin saying the deal is open, caches an open answer, and stays closed while the storefront cannot be reached. It MUST NOT write the buyer's key to `authorized_keys`, and on bare metal the tenant's `AuthorizedKeysFile` MUST be left empty. The gate key's private half MUST NOT enter a job's result, a log or an export. A gated request MUST take a form a service that predates the gate refuses: in the VM domain a requirements field its strict model refuses, and in the bare-metal domain a materialization kind its adapter does not accept.

#### Scenario: A scheduled VM deal is armed

- **WHEN** a VM create carries a scheduled deal's access gate
- **THEN** the guest's tenant user has the gate's `AuthorizedKeysCommand`, no buyer key in `authorized_keys`, the create fact carries the gate key's public half, and no job result or log carries its private half

#### Scenario: An older bare-metal service receives a gated grant

- **WHEN** a bare-metal provisioning service that predates the gate receives a gated grant
- **THEN** it refuses the materialization's kind and installs no key

#### Scenario: A grant without a gate

- **WHEN** a bare-metal grant carries no access gate
- **THEN** the buyer's key is installed as it is today
