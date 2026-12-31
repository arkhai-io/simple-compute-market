## ADDED Requirements

### Requirement: The provisioning service's storefront calls fit both compute storefronts

The provisioning service calls the one storefront it is configured with, which may be the VM or the bare-metal storefront, for four operations: capacity released, lease ended, health and system status. It MUST make them through one storefront client, without configuration naming the storefront's kind. A test MUST hold each of the four requests, and the parts of each answer the service reads, to both storefronts' specifications.

#### Scenario: One storefront's callback changes

- **WHEN** a change makes the bare-metal storefront's specification refuse the capacity-released request the provisioning service sends
- **THEN** the provisioning service's tests fail, naming the storefront and the operation

#### Scenario: Provisioning reports a lease's end to a bare-metal storefront

- **WHEN** a lease ends at a provisioning service configured with a bare-metal storefront's address
- **THEN** the storefront admits the report as it admits one from a service beside a VM storefront

## MODIFIED Requirements

### Requirement: Compute-owned caller contract
Shared storefront/provisioner DTOs, the job, host, credential, lease, system-status, worker-control, and mock-rule wire models MUST be owned by compute provisioning rather than the VM domain, in a contracts distribution that depends on no service, persistence, or web-framework package. Routes the provisioning service hosts for another capability, such as resource-pool administration and capacity-definition import, MUST keep that capability's models; hosting a route does not make it compute provisioning's. The provisioning service's specification, which [service-api-contracts](../service-api-contracts/spec.md) governs, MUST declare every route it hosts, whoever contributes the handler: the family's, a domain's, an execution implementation's, another capability's, and the mock mechanism's under each domain's path and operation names. The service's one generated client MUST be a separate client distribution that offers all of them and depends on no service, persistence, or web-framework package; the family kit itself MUST contain no client. A domain, an execution implementation, or another capability MUST contribute the handlers of the routes it serves, and the family's mock mechanism MUST supply its handlers once, over a mount a compute domain names. Direct VM operator APIs MAY retain VM-owned VM action, relay, and VM pool-configuration models; callers import compute-owned models from the contracts distribution.

#### Scenario: Bare-metal storefront installs the shared client
- **WHEN** a bare-metal caller installs the compute-provisioning client without VM execution extras
- **THEN** it can submit and observe bare-metal lifecycle operations without importing VM request models

#### Scenario: A storefront installs the client without the family kit
- **WHEN** a storefront depends on the compute-provisioning client
- **THEN** it installs the contracts and client distributions only, and no persistence, web-framework, or job-authority package arrives with them

#### Scenario: Provisioning service exposes resource-pool administration
- **WHEN** an operator client or the provisioning service creates, validates, imports, or returns a resource-pool model
- **THEN** that offering-mode-neutral model resolves from the resource-pool capability's contracts distribution, not from compute provisioning or a VM-domain package

#### Scenario: A domain's routes are signed and authenticated
- **WHEN** a compute domain mounts routes on the provisioning service
- **THEN** it contributes their handlers and the service's specification declares them, and neither the client nor the service's authentication holds code for them

#### Scenario: An operator reads a lease
- **WHEN** an operator reads a VM or bare-metal lease through the generic lease routes
- **THEN** the response is the neutral lease view, carrying no VM-only field

#### Scenario: A test reads a mock rule through the family client
- **WHEN** a test lists or installs a bare-metal or VM mock rule through the provisioning client
- **THEN** the request is signed with the domain's existing path and operation name, and the test receives the rule as the client's typed class for it

#### Scenario: A compute domain mounts the mock mechanism
- **WHEN** a compute domain mounts the mock mechanism's routes
- **THEN** it names its mount and takes the family's handlers, and the service's specification declares the routes under that domain's path and operation names

#### Scenario: An operator runs a worker control
- **WHEN** an operator checks leases, runs or advances a convergence cycle, or rotates the provisioning identity through the provisioning client
- **THEN** the answer is the client's typed class for it

### Requirement: Every provisioning route admits the administrator

Every signed operation of the provisioning service's specification MUST admit the `admin` role, in
addition to any other role it admits, since every resource the service holds — hosts,
relays, leases, jobs, and the capacity and pools it hosts — is its operator's. The
service MUST refuse to start over one that does not, naming it.

#### Scenario: An operator calls a storefront route

- **WHEN** a request signed by the provisioning administrator calls a route that also
  admits the seller, such as lease termination or fulfillment begin
- **THEN** it is authorized as it would be for the seller

#### Scenario: A domain contributes a seller-only route

- **WHEN** the specification declares a domain's route whose roles omit `admin`
- **THEN** the provisioning service refuses to start, naming the operation

### Requirement: Host import belongs to the execution implementation that reads its format

A host-import route that reads an implementation's inventory format MUST be contributed by that implementation, with its route service and wire models; the compute family's host routes MUST serve only format-neutral host administration and connectivity.

#### Scenario: Hosts are imported from an Ansible inventory

- **WHEN** an operator imports hosts from an Ansible INI inventory
- **THEN** the Ansible implementation's import route parses it and registers the hosts through the host authority, and the family's host routes name no inventory format

### Requirement: The provisioning service answers an unroutable request by what failed to match

The provisioning service MUST answer a request that matches no operation it serves with
404 when none names its path, 405 naming the allowed methods when one names its path under
another method, and 400 naming the field when its operation's resource cannot be bound from
the body. The answer is signed over the request identity the request states, and unsigned
when it states none, as
[marketplace-identity](../../../../../specs/marketplace-identity/spec.md#requirement-a-public-operation-is-answered-signed-without-request-authentication)
requires of every authority. How paths are written, ordered and refused at startup is
[service-api-contracts](../service-api-contracts/spec.md).

#### Scenario: An unknown path is requested

- **WHEN** a request names a path no operation serves
- **THEN** the service answers 404 and no handler runs

#### Scenario: A known path is requested with another method

- **WHEN** a request uses a method no operation declares on a path the specification names
- **THEN** the service answers 405 whose `Allow` names the declared methods

#### Scenario: A route's body resource is missing

- **WHEN** a request matches an operation whose resource is read from a body field it omits
- **THEN** the service answers 400 naming the field

#### Scenario: Two contributions claim one route

- **WHEN** two contributions name a handler for one operation
- **THEN** composition is refused before the service accepts traffic, naming the operation

#### Scenario: The service's own route table composes

- **WHEN** the provisioning composition root starts with every contribution the service ships
- **THEN** every operation has one handler and the service starts

#### Scenario: A contract's pattern is outside the grammar

- **WHEN** the specification declares a path with a segment that is neither literal text nor
  one parameter
- **THEN** the service refuses to start, naming the path

#### Scenario: One contribution orders overlapping routes

- **WHEN** one contribution serves a literal path and a parameter path that would also match
  it
- **THEN** a request for the literal path reaches the literal path's handler, whatever order
  the contribution names them in

### Requirement: Domain routes are bound through accessors

A provisioning adapter that contributes routes MUST supply their handlers, by operation,
from factories taking zero-argument accessors for its collaborators, and MUST NOT import the deployed
service's composition module to find them. A route whose collaborator is not yet
composed MUST answer 503.

#### Scenario: A route is mounted before composition

- **WHEN** the service binds an adapter's handlers before its lifespan has composed the
  adapter's collaborators
- **THEN** the handlers resolve them through the accessors at request time, and a request
  arriving before composition answers 503

### Requirement: Provisioning adapters import neither each other nor the deployed service

A compute provisioning adapter MUST NOT depend on or import another provisioning
adapter or the deployed provisioning service, including under `TYPE_CHECKING`. It
receives its collaborators from composition. No neutral provisioning module MAY import a
domain's package; compatibility flows from a domain to the neutral contract.

#### Scenario: Package boundaries are checked

- **WHEN** the import-boundary check runs
- **THEN** neither the VM nor the bare-metal provisioning adapter imports
  `compute_provisioning_service` or the other adapter, and no `compute_provisioning`
  module imports an adapter or a domain's vocabulary
